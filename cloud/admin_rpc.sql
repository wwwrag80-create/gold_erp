-- ═══════════════════════════════════════════════════════════════
-- إدارة الحسابات بلا شحن مفتاح الخدمة في الملف التنفيذي
-- ───────────────────────────────────────────────────────────────
-- الفكرة: يحصل المدير على رمز إداري (admin_token) عند تسجيل دخوله،
-- ويُرسله مع كل عملية إدارية. الخادم يتحقق منه ثم ينفّذ بصلاحياته.
-- فلا يحمل الـexe أي مفتاح خطير، ولا يستطيع العملاء إنشاء حسابات.
-- شغّل هذا الملف مرة واحدة في: Supabase → SQL Editor
-- ═══════════════════════════════════════════════════════════════

-- 0) حماية على مستوى الجدول: اسم المصنع لا يكون فارغاً أبداً
ALTER TABLE factories ALTER COLUMN name SET DEFAULT 'حساب';
UPDATE factories SET name = 'حساب' WHERE name IS NULL OR TRIM(name) = '';

-- 1) إصلاح البنية
ALTER TABLE factory_users
  ADD COLUMN IF NOT EXISTS full_name TEXT DEFAULT '';
ALTER TABLE factory_users
  ADD COLUMN IF NOT EXISTS admin_token TEXT;
-- 3.0.0: قفلٌ بعد محاولات دخولٍ خاطئة متتالية
ALTER TABLE factory_users
  ADD COLUMN IF NOT EXISTS failed_logins INT NOT NULL DEFAULT 0;
ALTER TABLE factory_users
  ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ;

ALTER TABLE factory_users
  DROP CONSTRAINT IF EXISTS factory_users_tenant_id_username_key;
ALTER TABLE factory_users
  DROP CONSTRAINT IF EXISTS factory_users_tenant_id_key;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'factory_users_username_key') THEN
    ALTER TABLE factory_users
      ADD CONSTRAINT factory_users_username_key UNIQUE (username);
  END IF;
END $$;

-- 2) تسجيل الدخول (3.0.0) — **كلمة المرور تُثبَت للخادم ولا تُرسَل
--    بصمتها إلى أحد**.
--    كانت `auth_login(اسم)` تعيد بصمة كلمة المرور والرمز الإداري لمن
--    يعرف الاسم وحده — والمفتاح العام في كل نسخة من البرنامج. فكان
--    بوسع أي حاملٍ للبرنامج أن يأخذ رمز المدير العام فيوقف المصانع أو
--    يحذف حساباتها أو يمسح بياناتها السحابية. الآن:
--      أ) `auth_salt(اسم)`: الملح وحده (ولاسمٍ غير موجود ملحٌ ثابت
--         مزيّف، فلا يُعرف من الردّ أن الاسم مسجّل).
--      ب) البرنامج يحسب PBKDF2 بكلمة المرور والملح، ويرسل الناتج إلى
--         `auth_login2` فيقارنه الخادم بما عنده. والبيانات والرمز
--         الإداري لا تُعاد إلا لمن طابق.
--      ج) ثماني محاولات خاطئة متتالية تقفل الحساب ربع ساعة.
--    و`auth_login` القديمة تبقى للتوافق بلا أسرار، و`auth_status`
--    لحارس الإيقاف (هل الحساب فعّال؟) بلا أسرار كذلك.
CREATE OR REPLACE FUNCTION auth_salt(p_username TEXT)
RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE h TEXT;
BEGIN
  SELECT u.password_hash INTO h FROM factory_users u
   WHERE u.username = p_username LIMIT 1;
  IF h IS NOT NULL AND position('$' IN h) > 1 THEN
    RETURN split_part(h, '$', 1);
  END IF;
  RETURN substr(encode(digest('jadeite-salt:' || lower(COALESCE(
    p_username, '')), 'sha256'), 'hex'), 1, 32);
END $$;

CREATE OR REPLACE FUNCTION auth_login2(p_username TEXT, p_proof TEXT)
RETURNS TABLE (
  username TEXT, tenant_id TEXT, role TEXT, is_active BOOLEAN,
  full_name TEXT, admin_token TEXT
) LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE u factory_users%ROWTYPE;
BEGIN
  SELECT * INTO u FROM factory_users fu
   WHERE fu.username = p_username LIMIT 1;
  IF NOT FOUND THEN
    RETURN;                  -- لا صفّ = بيانات غير صحيحة (بلا تمييز)
  END IF;
  IF u.locked_until IS NOT NULL AND u.locked_until > now() THEN
    RAISE EXCEPTION 'الحساب مقفل مؤقتاً بعد محاولات خاطئة — حاول بعد ربع ساعة';
  END IF;
  IF COALESCE(p_proof, '') = ''
     OR split_part(u.password_hash, '$', 2) <> lower(p_proof) THEN
    -- العدّاد يُحفظ ثم يُعاد «لا صفّ»: رفع استثناءٍ هنا كان سيُلغي
    -- تحديث العدّاد مع المعاملة فلا يُقفل الحساب أبداً
    UPDATE factory_users fu
       SET failed_logins = COALESCE(fu.failed_logins, 0) + 1,
           locked_until = CASE WHEN COALESCE(fu.failed_logins, 0) + 1 >= 8
                               THEN now() + interval '15 minutes'
                               ELSE fu.locked_until END
     WHERE fu.id = u.id;
    RETURN;
  END IF;
  UPDATE factory_users fu SET failed_logins = 0, locked_until = NULL
   WHERE fu.id = u.id;
  RETURN QUERY SELECT u.username, u.tenant_id, u.role, u.is_active,
         COALESCE(u.full_name, ''),
         CASE WHEN u.role = 'super_admin' THEN u.admin_token ELSE NULL END;
END $$;

CREATE OR REPLACE FUNCTION auth_status(p_username TEXT)
RETURNS TABLE (
  username TEXT, tenant_id TEXT, role TEXT, is_active BOOLEAN,
  full_name TEXT
) LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  RETURN QUERY
  SELECT u.username, u.tenant_id, u.role, u.is_active,
         COALESCE(u.full_name, '')
  FROM factory_users u WHERE u.username = p_username LIMIT 1;
END $$;

-- القديمة بلا أسرار: لا بصمة ولا رمز إداري
DROP FUNCTION IF EXISTS auth_login(TEXT);
CREATE OR REPLACE FUNCTION auth_login(p_username TEXT)
RETURNS TABLE (
  username TEXT, password_hash TEXT, tenant_id TEXT,
  role TEXT, is_active BOOLEAN, full_name TEXT, admin_token TEXT
) LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  RETURN QUERY
  SELECT u.username, NULL::TEXT, u.tenant_id, u.role,
         u.is_active, COALESCE(u.full_name, ''), NULL::TEXT
  FROM factory_users u
  WHERE u.username = p_username
  LIMIT 1;
END $$;

-- الرموز الإدارية القديمة كانت مكشوفة لمن طلبها — تُستبدل كلها مرةً
-- واحدة. (المدير العام يسجّل الخروج والدخول فيأخذ رمزه الجديد.)
DO $$
DECLARE v TEXT := '';
BEGIN
  -- 3.1.0: الرموز تُجدَّد مرةً واحدة عند الانتقال من دوالٍ أقدم من 3.0.0
  --        وحدها — فإعادة تشغيل هذا الملف لا تُخرج المدير من حسابه
  -- 3.2.0: الإصدار يُقرأ ديناميكياً — على خادمٍ جديد لا دالة إصدار بعد،
  --        والاستدعاء المباشر كان يُفشل الملف كله من أوله
  IF EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'rpc_version') THEN
    EXECUTE 'SELECT rpc_version()' INTO v;
  END IF;
  IF COALESCE(v, '') NOT IN ('3.0.0', '3.1.0', '3.2.0', '3.3.0') THEN
    UPDATE factory_users SET admin_token = encode(gen_random_bytes(24), 'hex')
     WHERE role = 'super_admin';
  END IF;
END $$;

-- 2.5) رابط المدير لكل حساب (3.3.0)
-- ───────────────────────────────────────────────────────────────
-- الرابط يولد على جهاز الحساب نفسه (Tailscale) — فلا يعرفه المدير العام
-- وقت إنشاء الحساب. حين يُفعَّل على جهازه ويُترك خيار «المدير العام يفتح
-- هذا الرابط من جهازه» مختاراً يرسل الجهازُ **عنوانَ الرابط وحده** إلى هنا
-- (لا بيانات)، فيظهر في «الحسابات» لنسخه. وإلغاء الخيار أو إيقاف الرابط
-- يحذفه. ولا يكتبه إلا جهازٌ مسجّل للحساب (`factory_devices`)، ولا يقرؤه
-- إلا المدير العام برمزه — ولا وصول مباشر إلى الجدول بالمفتاح العام.
CREATE TABLE IF NOT EXISTS factory_links (
  tenant_id   TEXT NOT NULL,
  device_id   TEXT NOT NULL,
  url         TEXT NOT NULL,
  mode        TEXT NOT NULL DEFAULT 'funnel',
  device_name TEXT DEFAULT '',
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, device_id)
);
ALTER TABLE factory_links ENABLE ROW LEVEL SECURITY;

-- 3) إنشاء حساب (يتحقق من الرمز الإداري أولاً)
CREATE OR REPLACE FUNCTION admin_create_user(
  p_token TEXT, p_username TEXT, p_hash TEXT, p_role TEXT,
  p_tenant TEXT, p_name TEXT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN
    RAISE EXCEPTION 'رمز إداري غير صالح';
  END IF;

  IF EXISTS (SELECT 1 FROM factory_users fu
              WHERE fu.username = p_username) THEN
    RAISE EXCEPTION 'اسم المستخدم مستخدم مسبقاً';
  END IF;

  -- سجل المصنع أولاً (المفتاح الأجنبي يشترط وجوده)
  INSERT INTO factories(tenant_id, name, is_active)
  VALUES (p_tenant,
          COALESCE(NULLIF(TRIM(p_name), ''),
                   NULLIF(TRIM(p_username), ''), 'حساب'),
          TRUE)
  ON CONFLICT (tenant_id) DO NOTHING;

  INSERT INTO factory_users(tenant_id, username, password_hash, role,
                            full_name, is_active, admin_token)
  VALUES (p_tenant, p_username, p_hash, p_role,
          COALESCE(NULLIF(TRIM(p_name), ''), p_username), TRUE,
          CASE WHEN p_role = 'super_admin'
               THEN encode(gen_random_bytes(24), 'hex') ELSE NULL END);
  RETURN 'ok';
END $$;

-- 4) قائمة الحسابات
CREATE OR REPLACE FUNCTION admin_list_users(p_token TEXT)
RETURNS TABLE (
  username TEXT, full_name TEXT, tenant_id TEXT,
  role TEXT, is_active BOOLEAN
) LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  RETURN QUERY
  SELECT u.username, COALESCE(u.full_name, ''), u.tenant_id,
         u.role, u.is_active
  FROM factory_users u ORDER BY u.created_at DESC;
END $$;

-- 5) إيقاف/تفعيل وحذف
CREATE OR REPLACE FUNCTION admin_set_active(
  p_token TEXT, p_username TEXT, p_active BOOLEAN
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  UPDATE factory_users fu SET is_active = p_active
   WHERE fu.username = p_username;
  UPDATE factories SET is_active = p_active
   WHERE tenant_id = (SELECT fu2.tenant_id FROM factory_users fu2
                       WHERE fu2.username = p_username);
  RETURN 'ok';
END $$;

CREATE OR REPLACE FUNCTION admin_delete_user(
  p_token TEXT, p_username TEXT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  DELETE FROM factory_users fu WHERE fu.username = p_username;
  -- 3.3.0: منشأةٌ لم يبقَ لها حساب — لا يبقى رابطها هنا
  DELETE FROM factory_links l WHERE NOT EXISTS (
    SELECT 1 FROM factory_users fu WHERE fu.tenant_id = l.tenant_id);
  RETURN 'ok';
END $$;

-- 6) إنشاء أول مدير (يعمل مرة واحدة فقط، ما دام لا يوجد مدير)
CREATE OR REPLACE FUNCTION bootstrap_admin(
  p_username TEXT, p_hash TEXT, p_tenant TEXT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE n INT; tok TEXT;
BEGIN
  SELECT COUNT(*) INTO n FROM factory_users fu
   WHERE fu.role = 'super_admin';
  IF n > 0 THEN
    RAISE EXCEPTION 'يوجد مدير مسجّل مسبقاً — سجّل الدخول به';
  END IF;
  tok := encode(gen_random_bytes(24), 'hex');
  -- اسم المصنع إلزامي في الجدول، فنضمن قيمة غير فارغة دائماً
  INSERT INTO factories(tenant_id, name, is_active)
  VALUES (p_tenant,
          COALESCE(NULLIF(TRIM(p_username), ''), 'الإدارة العامة'),
          TRUE)
  ON CONFLICT (tenant_id) DO NOTHING;
  INSERT INTO factory_users(tenant_id, username, password_hash, role,
                            full_name, is_active, admin_token)
  VALUES (p_tenant, p_username, p_hash, 'super_admin',
          'المدير العام', TRUE, tok);
  RETURN tok;
END $$;

-- ═══════════════════════════════════════════════════════════════
-- 6.4) الاشتراك (3.1.0): نوع النظام · الشاشات · مدة الاشتراك · الأجهزة
-- ───────────────────────────────────────────────────────────────
-- لكل مصنع (حساب) خطةٌ يحددها المدير العام:
--   plan_type   : factory (مصنع) · shop (محلات) · customer (عميل)
--   screens     : قائمة الشاشات الظاهرة (JSON) — فارغة = كل شاشات النوع
--   expires_at  : آخر يومٍ في الاشتراك — فارغ = بلا نهاية
--   max_devices : عدد الأجهزة المسموح — 0 = بلا حد
-- والأجهزة تُسجَّل عند أول دخولٍ لكل جهاز؛ ولا يُقبل جهازٌ بعد اكتمال
-- العدد إلا إن أفرغ المدير القائمة. والخطة لا تُعطى إلا لمن أثبت
-- كلمة مروره (كـ`auth_login2`) فلا يعبث أحدٌ بأجهزة غيره.
-- ═══════════════════════════════════════════════════════════════
ALTER TABLE factories
  ADD COLUMN IF NOT EXISTS plan_type TEXT NOT NULL DEFAULT 'factory';
ALTER TABLE factories ADD COLUMN IF NOT EXISTS screens TEXT;
ALTER TABLE factories ADD COLUMN IF NOT EXISTS expires_at DATE;
ALTER TABLE factories
  ADD COLUMN IF NOT EXISTS max_devices INT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS factory_devices (
  tenant_id   TEXT NOT NULL,
  device_id   TEXT NOT NULL,
  device_name TEXT DEFAULT '',
  first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, device_id)
);
-- لا قراءة ولا كتابة مباشرة بالمفتاح العام: الدوال وحدها تصل إليه
ALTER TABLE factory_devices ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION auth_plan(
  p_username TEXT, p_proof TEXT, p_device TEXT, p_device_name TEXT
) RETURNS TABLE (
  plan_type TEXT, screens TEXT, expires_at DATE, max_devices INT,
  devices_used INT, device_ok BOOLEAN, server_today DATE
) LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE u factory_users%ROWTYPE; f factories%ROWTYPE; n INT; known BOOLEAN;
BEGIN
  SELECT * INTO u FROM factory_users fu
   WHERE fu.username = p_username LIMIT 1;
  IF NOT FOUND THEN
    RETURN;                                   -- لا خطة لمن لم يثبت هويته
  END IF;
  IF u.locked_until IS NOT NULL AND u.locked_until > now() THEN
    RETURN;                                   -- الحساب مقفل مؤقتاً
  END IF;
  IF COALESCE(p_proof, '') = ''
     OR split_part(u.password_hash, '$', 2) <> lower(p_proof) THEN
    -- المحاولة الخاطئة تُحسب هنا أيضاً: وإلا صارت هذه الدالة باباً
    -- لتجربة كلمات المرور بلا قفل
    UPDATE factory_users fu
       SET failed_logins = COALESCE(fu.failed_logins, 0) + 1,
           locked_until = CASE WHEN COALESCE(fu.failed_logins, 0) + 1 >= 8
                               THEN now() + interval '15 minutes'
                               ELSE fu.locked_until END
     WHERE fu.id = u.id;
    RETURN;
  END IF;
  SELECT * INTO f FROM factories WHERE factories.tenant_id = u.tenant_id;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  known := TRUE;
  IF u.role <> 'super_admin' AND COALESCE(p_device, '') <> '' THEN
    known := EXISTS (SELECT 1 FROM factory_devices d
                      WHERE d.tenant_id = f.tenant_id
                        AND d.device_id = p_device);
    SELECT COUNT(*) INTO n FROM factory_devices d
     WHERE d.tenant_id = f.tenant_id;
    IF known THEN
      UPDATE factory_devices d SET last_seen = now(),
             device_name = COALESCE(NULLIF(p_device_name, ''), d.device_name)
       WHERE d.tenant_id = f.tenant_id AND d.device_id = p_device;
    ELSIF COALESCE(f.max_devices, 0) = 0 OR n < f.max_devices THEN
      INSERT INTO factory_devices(tenant_id, device_id, device_name)
      VALUES (f.tenant_id, p_device, COALESCE(p_device_name, ''));
      known := TRUE;
    END IF;
  END IF;
  SELECT COUNT(*) INTO n FROM factory_devices d
   WHERE d.tenant_id = f.tenant_id;
  RETURN QUERY SELECT COALESCE(f.plan_type, 'factory'), f.screens,
         f.expires_at, COALESCE(f.max_devices, 0), n, known,
         (now() AT TIME ZONE 'Asia/Riyadh')::DATE;
END $$;

CREATE OR REPLACE FUNCTION admin_set_plan(
  p_token TEXT, p_tenant TEXT, p_type TEXT, p_screens TEXT,
  p_expires DATE, p_max_devices INT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  IF COALESCE(p_type, '') NOT IN ('factory', 'shop', 'customer') THEN
    RAISE EXCEPTION 'نوع النظام غير معروف';
  END IF;
  UPDATE factories
     SET plan_type = p_type,
         screens = NULLIF(TRIM(COALESCE(p_screens, '')), ''),
         expires_at = p_expires,
         max_devices = GREATEST(COALESCE(p_max_devices, 0), 0)
   WHERE tenant_id = p_tenant;
  IF NOT FOUND THEN RAISE EXCEPTION 'الحساب غير موجود'; END IF;
  RETURN 'ok';
END $$;

CREATE OR REPLACE FUNCTION admin_list_plans(p_token TEXT)
RETURNS TABLE (
  tenant_id TEXT, name TEXT, plan_type TEXT, screens TEXT,
  expires_at DATE, max_devices INT, devices_used INT
) LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  RETURN QUERY
  SELECT f.tenant_id, f.name, COALESCE(f.plan_type, 'factory'), f.screens,
         f.expires_at, COALESCE(f.max_devices, 0),
         (SELECT COUNT(*)::INT FROM factory_devices d
           WHERE d.tenant_id = f.tenant_id)
  FROM factories f;
END $$;

CREATE OR REPLACE FUNCTION admin_reset_devices(p_token TEXT, p_tenant TEXT)
RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  DELETE FROM factory_devices d WHERE d.tenant_id = p_tenant;
  RETURN 'ok';
END $$;

GRANT EXECUTE ON FUNCTION auth_plan(TEXT,TEXT,TEXT,TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_set_plan(TEXT,TEXT,TEXT,TEXT,DATE,INT)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_list_plans(TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_reset_devices(TEXT,TEXT) TO anon, authenticated;

-- ═══════════════════════════════════════════════════════════════
-- 6.45) تعديل الحساب وملفّه (3.2.0)
-- ───────────────────────────────────────────────────────────────
-- المدير العام يعدّل أي حساب: اسمه الظاهر · كلمة مروره · اسم مصنعه.
-- ولكل مصنعٍ «ملف» يرتّبه المدير مرةً فيصل الحساب جاهزاً:
--   profile     : JSON — ترتيب القائمة وأسماء شاشاتها وتجميعها (nav)
--                 وهوية المنشأة وشعارها (identity)
--   profile_ver : يزيد مع كل حفظ — فيُطبَّق الملف على الجهاز مرةً عند
--                 الدخول التالي، ويبقى للمستخدم ما يعدّله بعدها حتى
--                 يحفظ المدير ملفاً جديداً
-- والملف لا يُعطى إلا لمن أثبت كلمة مروره (كـ`auth_plan`).
-- ═══════════════════════════════════════════════════════════════
ALTER TABLE factories ADD COLUMN IF NOT EXISTS profile TEXT;
ALTER TABLE factories
  ADD COLUMN IF NOT EXISTS profile_ver INT NOT NULL DEFAULT 0;

CREATE OR REPLACE FUNCTION admin_update_user(
  p_token TEXT, p_username TEXT, p_full_name TEXT, p_hash TEXT,
  p_factory_name TEXT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT; tid TEXT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  SELECT fu.tenant_id INTO tid FROM factory_users fu
   WHERE fu.username = p_username LIMIT 1;
  IF NOT FOUND THEN RAISE EXCEPTION 'الحساب غير موجود'; END IF;
  IF COALESCE(p_hash, '') <> '' AND position('$' IN p_hash) < 2 THEN
    RAISE EXCEPTION 'صيغة كلمة المرور غير صحيحة';
  END IF;
  UPDATE factory_users fu
     SET full_name = COALESCE(NULLIF(TRIM(COALESCE(p_full_name, '')), ''),
                              fu.full_name),
         password_hash = COALESCE(NULLIF(COALESCE(p_hash, ''), ''),
                                  fu.password_hash),
         failed_logins = CASE WHEN COALESCE(p_hash, '') <> '' THEN 0
                              ELSE fu.failed_logins END,
         locked_until = CASE WHEN COALESCE(p_hash, '') <> '' THEN NULL
                             ELSE fu.locked_until END
   WHERE fu.username = p_username;
  IF COALESCE(TRIM(p_factory_name), '') <> '' THEN
    UPDATE factories fa SET name = TRIM(p_factory_name)
     WHERE fa.tenant_id = tid;
  END IF;
  RETURN 'ok';
END $$;

CREATE OR REPLACE FUNCTION admin_set_profile(
  p_token TEXT, p_tenant TEXT, p_profile TEXT
) RETURNS INT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT; v INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  IF length(COALESCE(p_profile, '')) > 4000000 THEN
    RAISE EXCEPTION 'ملف الحساب كبير جداً — صغّر الشعار أو الختم';
  END IF;
  UPDATE factories fa
     SET profile = NULLIF(TRIM(COALESCE(p_profile, '')), ''),
         profile_ver = COALESCE(fa.profile_ver, 0) + 1
   WHERE fa.tenant_id = p_tenant
  RETURNING fa.profile_ver INTO v;
  IF v IS NULL THEN RAISE EXCEPTION 'الحساب غير موجود'; END IF;
  RETURN v;
END $$;

CREATE OR REPLACE FUNCTION admin_get_profile(p_token TEXT, p_tenant TEXT)
RETURNS TABLE (ver INT, data TEXT)
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  RETURN QUERY SELECT COALESCE(fa.profile_ver, 0), fa.profile
    FROM factories fa WHERE fa.tenant_id = p_tenant;
END $$;

-- الملف للحساب نفسه بعد إثبات كلمة مروره — ويُرسل كاملاً فقط إن كان
-- أحدث مما على الجهاز (`p_have`)، فلا يُنزَّل الشعار مع كل دخول
CREATE OR REPLACE FUNCTION auth_profile(
  p_username TEXT, p_proof TEXT, p_have INT
) RETURNS TABLE (ver INT, data TEXT)
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE u factory_users%ROWTYPE; f factories%ROWTYPE;
BEGIN
  SELECT * INTO u FROM factory_users fu
   WHERE fu.username = p_username LIMIT 1;
  IF NOT FOUND THEN RETURN; END IF;
  IF u.locked_until IS NOT NULL AND u.locked_until > now() THEN
    RETURN;
  END IF;
  IF COALESCE(p_proof, '') = ''
     OR split_part(u.password_hash, '$', 2) <> lower(p_proof) THEN
    UPDATE factory_users fu
       SET failed_logins = COALESCE(fu.failed_logins, 0) + 1,
           locked_until = CASE WHEN COALESCE(fu.failed_logins, 0) + 1 >= 8
                               THEN now() + interval '15 minutes'
                               ELSE fu.locked_until END
     WHERE fu.id = u.id;
    RETURN;
  END IF;
  SELECT * INTO f FROM factories fa WHERE fa.tenant_id = u.tenant_id;
  IF NOT FOUND THEN RETURN; END IF;
  RETURN QUERY SELECT COALESCE(f.profile_ver, 0),
         CASE WHEN COALESCE(f.profile_ver, 0) > COALESCE(p_have, 0)
              THEN f.profile ELSE NULL END;
END $$;

GRANT EXECUTE ON FUNCTION admin_update_user(TEXT,TEXT,TEXT,TEXT,TEXT)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_set_profile(TEXT,TEXT,TEXT)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_get_profile(TEXT,TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION auth_profile(TEXT,TEXT,INT) TO anon, authenticated;

-- 6.47) رابط المدير لكل حساب (3.3.0) — الجدول في 2.5
CREATE OR REPLACE FUNCTION device_link(
  p_tenant TEXT, p_device TEXT, p_url TEXT, p_mode TEXT, p_name TEXT
) RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM factory_devices d
                  WHERE d.tenant_id = p_tenant AND d.device_id = p_device)
  THEN
    RAISE EXCEPTION 'هذا الجهاز غير مسجّل للحساب — سجّل الخروج ثم ادخل من جديد';
  END IF;
  IF COALESCE(TRIM(p_url), '') = '' THEN
    DELETE FROM factory_links l
     WHERE l.tenant_id = p_tenant AND l.device_id = p_device;
    RETURN 'removed';
  END IF;
  -- عنوان رابط البرنامج وحده: لا يُقبل أي عنوانٍ آخر
  IF length(p_url) > 300
     OR p_url !~ '^https://[a-z0-9][a-z0-9.-]*\.ts\.net/m/[A-Za-z0-9_-]{8,64}$'
  THEN
    RAISE EXCEPTION 'صيغة الرابط غير صحيحة';
  END IF;
  INSERT INTO factory_links(tenant_id, device_id, url, mode, device_name)
  VALUES (p_tenant, p_device, p_url,
          CASE WHEN p_mode = 'serve' THEN 'serve' ELSE 'funnel' END,
          left(COALESCE(p_name, ''), 60))
  ON CONFLICT (tenant_id, device_id) DO UPDATE
     SET url = EXCLUDED.url, mode = EXCLUDED.mode,
         device_name = EXCLUDED.device_name, updated_at = now();
  RETURN 'ok';
END $$;

CREATE OR REPLACE FUNCTION admin_list_links(p_token TEXT)
RETURNS TABLE (
  tenant_id TEXT, url TEXT, mode TEXT, device_name TEXT,
  updated_at TIMESTAMPTZ
) LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;
  RETURN QUERY
  SELECT l.tenant_id, l.url, l.mode, COALESCE(l.device_name, ''),
         l.updated_at
  FROM factory_links l ORDER BY l.updated_at DESC;
END $$;

GRANT EXECUTE ON FUNCTION device_link(TEXT,TEXT,TEXT,TEXT,TEXT)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_list_links(TEXT) TO anon, authenticated;

-- 6.5) إصدار الدوال — يكشف تشغيل نسخة قديمة على الخادم
CREATE OR REPLACE FUNCTION rpc_version()
RETURNS TEXT LANGUAGE sql SECURITY DEFINER AS $$
  SELECT '3.3.0'::TEXT;
$$;
GRANT EXECUTE ON FUNCTION rpc_version() TO anon, authenticated;

-- 7) صلاحيات التنفيذ للمفتاح العام (الدوال تتحقق بنفسها)
GRANT EXECUTE ON FUNCTION auth_login(TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION auth_salt(TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION auth_login2(TEXT,TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION auth_status(TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_create_user(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_list_users(TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_set_active(TEXT,TEXT,BOOLEAN)
  TO anon, authenticated;
GRANT EXECUTE ON FUNCTION admin_delete_user(TEXT,TEXT) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION bootstrap_admin(TEXT,TEXT,TEXT) TO anon, authenticated;

-- ═══════════════════════════════════════════════════════════════
-- مسح بيانات مصنع من السحابة (Danger Zone)
-- يتطلب رمزاً إدارياً، ويُبقي سجل المصنع وحساباته
-- ═══════════════════════════════════════════════════════════════
CREATE OR REPLACE FUNCTION admin_wipe_tenant(p_token TEXT, p_tenant TEXT)
RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE ok INT;
BEGIN
  SELECT COUNT(*) INTO ok FROM factory_users fu
   WHERE fu.admin_token = p_token AND fu.role = 'super_admin'
     AND fu.is_active;
  IF ok = 0 THEN RAISE EXCEPTION 'رمز إداري غير صالح'; END IF;

  DELETE FROM sync_bundles   WHERE tenant_id = p_tenant;
  DELETE FROM journal_lines  WHERE tenant_id = p_tenant;
  DELETE FROM journal_entries WHERE tenant_id = p_tenant;
  DELETE FROM invoice_items  WHERE tenant_id = p_tenant;
  DELETE FROM invoices       WHERE tenant_id = p_tenant;
  DELETE FROM voucher_lines  WHERE tenant_id = p_tenant;
  DELETE FROM vouchers       WHERE tenant_id = p_tenant;
  DELETE FROM work_orders    WHERE tenant_id = p_tenant;
  RETURN 'ok';
END $$;
GRANT EXECUTE ON FUNCTION admin_wipe_tenant(TEXT,TEXT) TO anon, authenticated;
