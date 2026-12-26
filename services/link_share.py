# -*- coding: utf-8 -*-
"""رابط المدير لكل حساب يصل إلى «الحسابات» عند المدير العام (5.12.108).

طلب المدير العام: «عندما أضيف حساباً يظهر رابط المدير الخاص به لكي أنسخه
وأدخله من عندي». والرابط يولد على **جهاز الحساب** (رمزه في قاعدته وعنوانه من
Tailscale عليه) — فلا يعرفه أحدٌ وقت إنشاء الحساب، ولا يُعرض رابطٌ مخمَّن.

لذلك: حين يُفعَّل الرابط من نافذته على جهاز الحساب، وفيها خيارٌ ظاهر
«المدير العام يفتح هذا الرابط من جهازه»، يرسل الجهاز **عنوان الرابط وحده** إلى
الخادم (`cloud_auth.report_link` — لا بيانات)، فيظهر في شاشة الحسابات لنسخه.
وإلغاء الخيار أو إيقاف الرابط يحذفه من هناك. وما لم يُختر الخيار لا يُرسل
شيء — والحسابات المفعَّلة قبل هذا الإصدار كذلك حتى تُفتح نافذتها.

وحسابٌ على جهاز المدير العام نفسه رابطُه معروفٌ هنا بلا خادم (`local_links`).
"""
import json
import threading
import time
from contextlib import contextmanager

K_SHARE = "models_web_share_gm"      # "1" يُرسل · "0" لا · فارغ: لم يُختر بعد
K_SENT = "models_web_share_sent"     # آخر ما قبله الخادم من هذا الجهاز
EVERY = 20                           # ثانية بين كل نظرتين
REFRESH = 24 * 3600                  # تأكيدٌ يومي (آخر ظهور)
RETRY_NET = 5 * 60                   # تعثّر الشبكة
RETRY_HARD = 60 * 60                 # رفضٌ من الخادم (لم تُرقَّ دواله بعد …)

_S = {"next": 0.0, "busy": False, "err": ""}


def choice(conn):
    """True/False كما اختير — أو None إن لم يُختر بعد."""
    from services import models_web as mw
    v = str(mw._get(conn, K_SHARE) or "").strip()
    return None if v not in ("0", "1") else v == "1"


def set_shared(on, username=None):
    from database.database import db
    from services import models_web as mw
    with db() as conn:
        if choice(conn) == bool(on):
            return
        mw._set(conn, K_SHARE, "1" if on else "0", username)
        mw._audit(conn, username, "المدير العام يفتح رابط هذا الحساب من جهازه"
                  if on else "أُوقف فتح المدير العام لرابط هذا الحساب")
    kick()


def kick():
    """بعد التفعيل أو تغيير الخيار: يُنظر الآن لا بعد حين."""
    _S["next"] = 0.0
    try:
        from services import link_keeper
        if link_keeper.started():
            link_keeper._STATE["poke"].set()
        else:
            tick()
    except Exception:                                  # noqa: BLE001
        pass


def _sent(conn):
    from services import models_web as mw, plan
    try:
        d = json.loads(mw._get(conn, K_SENT) or "{}")
    except Exception:                                  # noqa: BLE001
        d = {}
    # قاعدةٌ نُقلت من جهازٍ آخر: ما أرسله ذاك لا يُحسب لهذا
    return d if d.get("device") == plan.device_id() else {}


def _want(conn):
    """(الرابط، نوعه) الذي يجب أن يكون عند المدير العام الآن — أو ("", "")."""
    from services import models_web as mw
    st = mw.settings(conn)
    if not (choice(conn) and st["enabled"] and st["token"]
            and st["mode"] in ("funnel", "serve")):
        return "", ""
    return mw.fixed_url(conn), st["mode"]


def _job(now):
    """ما يلزم إرساله: (الرابط، النوع) — أو None إن كان الخادم على آخر حال."""
    from database.database import db
    with db(readonly=True) as conn:
        url, mode = _want(conn)
        old = _sent(conn)
    if url:
        if old.get("url") == url and old.get("mode") == mode and \
                0 <= now - float(old.get("at") or 0) < REFRESH:
            return None
        return url, mode
    return ("", "") if old.get("url") else None


def _send(tid, job):
    """يرسل ويحفظ ما قُبل — يعيد مهلة المحاولة التالية بالثواني."""
    from database.database import db
    from services import cloud_auth, models_web as mw, plan, tenant_db
    try:
        cloud_auth.report_link(tid, *job)
    except ValueError as e:              # رفضٌ واضح: دوال قديمة · جهاز غير مسجّل
        _S["err"] = str(e)
        return RETRY_HARD
    except Exception as e:               # noqa: BLE001 — الشبكة أو الخادم
        _S["err"] = str(e) or type(e).__name__
        return RETRY_NET
    _S["err"] = ""
    if tenant_db.active_tenant() == tid:
        with db() as conn:
            mw._set(conn, K_SENT, json.dumps({
                "url": job[0], "mode": job[1], "at": int(time.time()),
                "device": plan.device_id()}), "link")
    return EVERY


def tick(now=None):
    """نظرةٌ من حارس الرابط — والإرسال في خيطه فلا يعطّل الحارس."""
    now = time.time() if now is None else now
    if _S["busy"] or now < _S["next"]:
        return False
    _S["next"] = now + EVERY
    from services import tenant_db
    tid = tenant_db.active_tenant()
    if not tid:
        return False
    job = _job(now)
    if job is None:
        return False
    _S["busy"] = True

    def work():
        wait = RETRY_NET
        try:
            wait = _send(tid, job)
        except Exception:                              # noqa: BLE001
            pass
        finally:
            _S["next"] = time.time() + wait
            _S["busy"] = False
    threading.Thread(target=work, daemon=True, name="link-share").start()
    return True


# ══════════════════════════ عند المدير العام ══════════════════════════
@contextmanager
def _on(tid):
    """هذا الخيط يقرأ قاعدة حسابٍ آخر على الجهاز — ثم يعود كما كان."""
    from services import tenant_db, year_db
    tl = tenant_db._tl
    prev = (getattr(tl, "tpinned", False), getattr(tl, "tenant", None),
            getattr(tl, "pinned", False), getattr(tl, "year", None))
    try:
        tenant_db.pin_thread_tenant(tid)
        tenant_db.pin_thread_year(None)
        tenant_db.pin_thread_year(year_db.link_year())
        yield
    finally:
        tl.tpinned, tl.tenant, tl.pinned, tl.year = prev


def local_links(tenant_ids):
    """روابط الحسابات التي تعمل على هذا الجهاز نفسه — {tenant_id: رابط}.

    الرابط المفعَّل وحده، بعنوانٍ نجح فعلاً على هذا الجهاز."""
    import config
    from database.database import db
    from services import models_web as mw, tenant_db
    try:
        here = {t["tenant_id"] for t in
                tenant_db.list_tenant_dbs(config.BASE_DIR)}
    except Exception:                                  # noqa: BLE001
        return {}
    got, dns = {}, ""
    for tid in dict.fromkeys(tenant_ids):
        if not tid or tenant_db._safe_id(tid) not in here:
            continue
        try:
            with _on(tid), db(readonly=True) as conn:
                st = mw.settings(conn)
                name = mw._get(conn, mw.K_TS_DNS).strip()
        except Exception:                              # noqa: BLE001
            continue
        dns = dns or name
        if st["enabled"] and st["token"] and st["mode"] != "lan":
            got[tid] = (name, st["token"], st["mode"])
    # عنوان الجهاز واحدٌ لكل حساباته
    return {tid: {"url": mw.ts_url(name or dns, tok), "mode": mode,
                  "device": "", "at": "", "local": True}
            for tid, (name, tok, mode) in got.items() if name or dns}


def merged(tenant_id, cloud, local):
    """روابط حسابٍ واحد: ما أرسله جهازه، ثم ما على هذا الجهاز — بلا تكرار."""
    out = [dict(x, local=False) for x in (cloud or {}).get(tenant_id) or []
           if x.get("url")]
    mine = (local or {}).get(tenant_id)
    if mine:
        same = [x for x in out if x["url"] == mine["url"]]
        if same:
            same[0]["local"] = True
        else:
            out.append(dict(mine))
    return out


def is_live(url, timeout=12):
    """هل يردّ الرابط الآن؟ True يعمل · False أُلغي · None جهازه لا يردّ."""
    from services.link_keeper import _ours, _probe
    code, h, _err = _probe(url.rstrip("/") + "/manifest.webmanifest", timeout)
    low = {str(k).lower(): str(v) for k, v in (h or {}).items()}
    if low.get("x-mw-gone") == "1":
        return False
    return True if code == 200 and _ours(h) else None
