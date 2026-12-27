# -*- coding: utf-8 -*-
"""نوع الجهاز ومقاس شاشته — قبل فتح أي نافذة (5.12.97).

البرنامج يعمل على أي جهاز ويندوز: مكتبي، محمول، ولوحي. والفرق بينها ثلاثة:

1. **كثافة الشاشة** (125% · 150% · 200%): مقاسات النظام كلها بالبكسل، وقليلٌ
   منها بالنقطة — فكان هذا القليل يكبر وحده على الشاشات الكثيفة (زر «رجوع»
   ضخم، وعمودٌ يخرج من الجدول) والباقي يبقى صغيراً. الآن كلاهما بمقاسٍ واحد
   على كل كثافة: **الشكل على شاشة 100% كما هو تماماً**، وعلى غيرها مثله.
2. **اللوحي والشاشة الكثيفة جداً** (175% فأكثر): يُكبَّر كل شيء معاً بمعاملٍ
   واحد تتسع له الشاشة — فيُقرأ ويُضغط بالإصبع ولا يخرج شيء عنها.
3. **اللمس ولوحة المفاتيح**: `ui/widgets/touch.py` تعمل فقط حين توجد شاشة لمس.

لا يغيّر شيئاً في إعدادات ويندوز. وأي خطأ هنا ⇒ يعمل البرنامج كما كان.
"""
import os
import sys

MARK = "JADEITE_DEVICE_FACTOR"
# أصغر مساحةٍ تُعرض فيها الشاشات مريحةً (بمقاس 100%)
TAB_W, TAB_H = 1280, 700
TAB_PORTRAIT_W = 800
DESK_W, DESK_H = 1366, 700
DENSE = 1.75                    # من هنا يصير الخط أصغر من أن يُقرأ بلا تكبير


# ══════════════════════════════════════════════════════════════════
#  قراءة الجهاز (ويندوز)
# ══════════════════════════════════════════════════════════════════

def _user32():
    import ctypes
    return ctypes.windll.user32


def _metric(n):
    try:
        return int(_user32().GetSystemMetrics(n))
    except Exception:
        return 0


def has_touch():
    """شاشة لمسٍ جاهزة (مدمجة أو خارجية) — لا قلمٌ وحده."""
    if sys.platform != "win32":
        return bool(os.environ.get("JADEITE_FORCE_TOUCH"))
    d = _metric(94)                                  # SM_DIGITIZER
    return bool(d & 0x80) and bool(d & (0x01 | 0x02))


def _role():
    try:
        import ctypes
        return int(ctypes.windll.powrprof.PowerDeterminePlatformRoleEx(2))
    except Exception:
        return 0


def _auto_rotates():
    """الجهاز يدور مع اليد (لوحي أو محوَّل) — لا شاشة مكتبٍ باللمس."""
    try:
        import ctypes
        st = ctypes.c_int(0)
        if not _user32().GetAutoRotationState(ctypes.byref(st)):
            return False
        # 0x20 غير مدعوم · 0x40 لوحة موصولة… · 0x10 بلا حسّاس
        return not (st.value & (0x10 | 0x20))
    except Exception:
        return False


def is_slate():
    """يُمسك الآن كلوحي (بلا لوحة مفاتيح): لوحيٌّ خالص، أو محوَّلٌ مطويّ."""
    if sys.platform != "win32":
        return bool(os.environ.get("JADEITE_FORCE_TOUCH"))
    if not has_touch():
        return False
    if _role() == 8:                                 # PlatformRoleSlate
        return True
    return _auto_rotates() and _metric(0x2003) == 0  # SM_CONVERTIBLESLATEMODE


def _make_aware():
    """المقاس الحقيقي لا الوهمي: الوضع نفسه الذي يضبطه Qt بعد لحظات."""
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32().SetProcessDPIAware()
        except Exception:
            pass


def aware():
    """أول ما يُنادى عند التشغيل (5.12.116) — بلا أثرٍ على غير ويندوز."""
    if sys.platform == "win32":
        _make_aware()


def screen():
    """(عرض المساحة المتاحة، طولها، الكثافة) بالبكسل الحقيقي — أو None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    _make_aware()
    r = wintypes.RECT()
    ok = _user32().SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    w, h = (r.right - r.left, r.bottom - r.top) if ok else (0, 0)
    if w <= 0 or h <= 0:
        w, h = _metric(0), _metric(1)
    dpi = 96
    gdi = ctypes.windll.gdi32
    u = _user32()
    u.GetDC.restype = wintypes.HDC
    u.GetDC.argtypes = [wintypes.HWND]
    u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    dc = u.GetDC(None)
    if dc:
        dpi = int(gdi.GetDeviceCaps(dc, 88)) or 96    # LOGPIXELSX
        u.ReleaseDC(None, dc)
    return (w, h, dpi / 96.0) if w > 0 and h > 0 else None


# ══════════════════════════════════════════════════════════════════
#  المعامل
# ══════════════════════════════════════════════════════════════════

def factor(w, h, density, slate, user_scale=1.0):
    """كم يُكبَّر كل شيء على هذا الجهاز — و1.0 يعني «كما هو اليوم».

    * جهازٌ عادي بكثافةٍ أقل من 175%: ‎1.0‎ دائماً — لا تمدّد ولا تغيير.
    * لوحيٌّ يُمسك باليد: الكثافة نفسها ما اتسعت لها الشاشة.
    * شاشةٌ كثيفة على مكتبي/محمول: أقل بقليل، ولا يُضاعَف على من كبّر
      الخط بنفسه من «عرض ← حجم الخط».
    لا يصغّر أبداً: الشاشة الصغيرة تُمرَّر ولا تُصغَّر حروفها.
    """
    try:
        w, h, d = float(w), float(h), float(density or 1.0)
    except Exception:
        return 1.0
    if w <= 0 or h <= 0 or d <= 1.0:
        return 1.0
    if slate:
        base = TAB_PORTRAIT_W if h > w else TAB_W
        f = min(d, w / base, h / TAB_H)
    else:
        if d < DENSE or float(user_scale or 1.0) >= 1.2:
            return 1.0
        f = min(d / 1.25, w / DESK_W, h / DESK_H)
    f = int(f * 20 + 1e-6) / 20.0                    # درجاتٌ من 0.05
    return min(3.0, max(1.0, f))


def _user_scale():
    try:
        from ui import theme
        return theme.current_scale()
    except Exception:
        return 1.0


def prepare():
    """يُنادى مرةً قبل `QApplication` — ويعيد المعامل المستعمل.

    من ضبط `QT_SCALE_FACTOR` بنفسه يُترك كما ضبطه. والقيمة التي نضعها
    نحن موسومةٌ باسمٍ يخصّنا: إعادة تشغيل البرنامج ترثها فتُحسب من جديد.
    """
    env = os.environ
    ours = env.get(MARK)
    if env.get("QT_SCALE_FACTOR") and not ours:
        return 1.0
    for k in ("QT_SCALE_FACTOR", "QT_FONT_DPI"):
        if ours:
            env.pop(k, None)
    try:
        s = screen()
        if s is None:
            return 1.0
        w, h, d = s
        slate = is_slate()
        f = factor(w, h, d, slate,
                   _user_scale() if (d >= DENSE and not slate) else 1.0)
        if d != 1.0 or f != 1.0:
            env["QT_FONT_DPI"] = "96"
            env[MARK] = f"{f:g}"
            if f != 1.0:
                env["QT_SCALE_FACTOR"] = f"{f:g}"
        else:
            env.pop(MARK, None)
        return f
    except Exception:
        return 1.0


def describe():
    """سطرٌ واحد للسجل: المعمارية والشاشة واللمس — بلا أي بيانات."""
    import platform
    import struct
    try:
        s = screen() or (0, 0, 1.0)
        return (f"{platform.system()} {platform.release()} · "
                f"{platform.machine()} · {struct.calcsize('P') * 8}-bit · "
                f"{s[0]}x{s[1]} @{int(round(s[2] * 100))}% · "
                f"touch={int(has_touch())} slate={int(is_slate())} · "
                f"x{os.environ.get(MARK, '1')}")
    except Exception as e:
        return f"?: {e}"
