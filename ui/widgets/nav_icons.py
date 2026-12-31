# -*- coding: utf-8 -*-
"""أيقونةٌ لكل شاشة (5.1) — مجموعةٌ واحدة أحادية اللون بلون الهوية.

**لماذا أيقونات Fluent لا الرموز التعبيرية**: الرموز (🧾 💎 📊) تُرسم
ملوّنةً بخط ويندوز، فتُدخل على الواجهة ألواناً ليست من هويتها وتختلف من
جهازٍ لجهاز. أيقونات Fluent خطٌّ واحد بسماكةٍ واحدة، وتُلوَّن هنا بالذهب
الداكن (`goldDim`) من لوحة النظام نفسها — فلا لون جديد.

المفتاح **الاسم الافتراضي** للشاشة (`NAV_KEY_ROLE`) لا اسمها الظاهر:
المستخدم يعيد تسمية بنود القائمة، والأيقونة تتبع الشاشة لا النصّ.
"""
from PyQt5 import QtCore, QtGui

ICONS = {
    # ── العمل اليومي ──
    "لوحة التحكم": "TILES",
    "دليل الموديلات": "PHOTO",
    "حركة الطقم": "HISTORY",
    "كشف حساب": "DOCUMENT",
    "الوارد من التصنيع": "DOWNLOAD",
    "مبيعات/مرتجعات": "SHOPPING_CART",
    "المبيعات والمرتجعات": "SHOPPING_CART",
    "المشتريات/مرتجع المشتريات": "MARKET",
    "المبيعات": "CHECKBOX",
    "المبيعات الضريبية": "QRCODE",
    "المشتريات الضريبية": "CERTIFICATE",
    "الحركة اليومية": "CALENDAR",
    "سندات قبض/صرف": "SYNC",
    "العملاء — المبيعات والسداد": "PEOPLE",
    "مجموعات العملاء": "FOLDER",
    "التسكيرات": "PIN",
    "المشتريات": "MARKET",
    "القيود اليومية": "EDIT",
    "تقارير المبيعات والإنتاج": "LAYOUT",
    "التحليل والدراسات": "VIEW",
    # ── الإدارة والتقارير ──
    "الإدارة والتقارير": "SETTING",
    "الإغلاق اليومي": "CALENDAR",
    "دليل الحسابات (شجرة الحسابات)": "DICTIONARY",
    "التكويد الموحّد لجهات التعامل": "TAG",
    "أرصدة الأستاذ المساعد": "BOOK_SHELF",
    "الأرصدة الافتتاحية المخزنية": "FOLDER_ADD",
    "تسوية فواقد الورشة": "BROOM",
    # 5.12.21: يُفتح من سهم «الوارد من التصنيع» وحده
    "ملخص قسم التصنيع": "PIE_SINGLE",
    "حسابات الورشة": "DEVELOPER_TOOLS",
    "الجرد الفعلي": "CHECKBOX",
    "إدارة وتحويل العمليات": "MOVE",
    "سجل العمليات": "SCROLL",
    "سلامة السجل (بصمة القيود)": "FINGERPRINT",
    "صحة النظام": "HEART",
    "مطابقة كشف البنك": "CONNECT",
    "أرشيف المستندات والطباعة": "PRINT",
    "من عدّل ماذا بعد الترحيل": "PENCIL_INK",
    "المستندات المحذوفة": "HISTORY",
    "رواتب العمال والإدارة": "DATE_TIME",
    "الإقرار الضريبي (VAT)": "CERTIFICATE",
    "القوائم المالية": "LIBRARY",
    "تحليل مبيعات العملاء": "PIE_SINGLE",
    "إنتاج خزينة التصنيع (مطابقة)": "ALIGNMENT",
    "تهيئة أرصدة أول المدة (تاريخ القطع)": "FLAG",
    "الإقفال السنوي": "SAVE",
    # ── الإدارة العليا ──
    "الإدارة العليا": "GLOBE",
    "الحسابات والإيقاف": "POWER_BUTTON",
}
GROUP_PREFIX = "::group::"
_CACHE = {}


def _color():
    try:
        from ui import theme
        return theme.palette(theme.current_theme()).get("goldDim", "#5E4A0C")
    except Exception:
        return "#5E4A0C"


def icon_for(key):
    """أيقونة الشاشة باسمها الافتراضي — أو أيقونة فارغة إن لم تُعرف."""
    key = str(key or "")
    if key.startswith(GROUP_PREFIX):
        key = key[len(GROUP_PREFIX):]
    name = ICONS.get(key)
    if not name:
        return QtGui.QIcon()
    color = _color()
    ck = (name, color)
    ic = _CACHE.get(ck)
    if ic is not None:
        return ic
    try:
        from ui import kit
        if not kit.ACTIVE:
            return QtGui.QIcon()
        fi = getattr(kit.qf.FluentIcon, name)
        ic = fi.icon(color=QtGui.QColor(color))
    except Exception:
        ic = QtGui.QIcon()
    _CACHE[ck] = ic
    return ic


# ══ «فنية» (5.12.149) ══ مجسّمُ الشاشة نفسه الذي في لوحة اسمها — بجانب اسمها
ART = QtCore.QSize(48, 32)
SNUG = QtCore.QSize(36, 24)      # في النافذة الضيقة: كما تأخذ «عادية» تماماً
PLAIN = QtCore.QSize(20, 20)


def art():
    """القائمة بمجسّماتها؟ مع «فنية» في الوضع الفاتح والليلي."""
    try:
        from ui.widgets import art_look
        return art_look.on()
    except Exception:
        return False


def size():
    return ART if art() else PLAIN


def art_icon(key, parent=""):
    """مجسّم الشاشة أيقونةً. `parent`: شاشة القسم — فللقسم مجسّم شاشته."""
    from ui.widgets import title_plaque as tp
    key = str(key or "")
    if key.startswith(GROUP_PREFIX):
        key = key[len(GROUP_PREFIX):]
    name = tp.SCREENS.get(key) or tp.SCREENS.get(str(parent or "")) or tp.OTHER
    ck = ("::art::", name)
    ic = _CACHE.get(ck)
    if ic is None:
        ic = QtGui.QIcon()
        for dpr in _ratios():
            px = tp.emblem(name, ART.height(), dpr)
            if px is not None and not px.isNull():
                # الحالات كلها بلونه: المحدَّد لا يُغشّى بلون التحديد
                for mode in (QtGui.QIcon.Normal, QtGui.QIcon.Active,
                             QtGui.QIcon.Selected):
                    ic.addPixmap(px, mode)
        _CACHE[ck] = ic
    return ic


def _ratios():
    app = QtGui.QGuiApplication.instance()
    top = max([s.devicePixelRatio() for s in app.screens()] or [1.0]) \
        if app is not None else 1.0
    return (1.0,) if top <= 1 else (1.0, float(top))


def clear():
    """بعد تبديل المظهر: الأيقونات تُرسم بلون الوضع الجديد."""
    _CACHE.clear()
