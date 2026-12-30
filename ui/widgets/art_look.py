# -*- coding: utf-8 -*-
"""الواجهة «فنية» كاملةً (5.12.148): ألوانٌ صافية فاتحة هادئة — بلا إطارات.

طلب صاحب النظام: «الالوان الواضحه والهاديه والصافيه والفاتحه والشفافيه افضل،
اعتمد كل شي كذا» و«ولا تسوي اي اطارات ع لوحه او جدول او اعمده».

* **لوحةُ ألوانٍ واحدة للبرنامج كله** (`theme.CLEAR`): أبيضُ صافٍ وعاجيٌّ
  خفيف وذهبيٌّ فاتح، والكتابة غامقةٌ عليها — رؤوس الجداول وصفوف الإجمالي
  والقوائم والأزرار والشريط العلوي كلها منها، فلا يبقى موضعٌ داكن ولا لونٌ
  غريب عن غيره.
* **هنا** ما لا تقوله الألوان وحدها: إخفاءُ حدود اللوحات والجداول والأعمدة
  (لونُ الحدّ شفافٌ وسماكته كما هي — فلا يتغيّر مقاسٌ في أي شاشة)، والأزرار
  الذهبية الفاتحة بحروفٍ غامقة.
* **جزءٌ من «فنية» وحدها**: `on()` تصير صادقةً مع النافذة الرئيسية
  (`MainWindow._dress`). و«عادية» لا تمرّ بشيءٍ منه فتعود كما كانت تماماً.
* في المظهر الليلي تبقى ألوانه هو، وترتفع الإطارات عنه أيضاً.
"""

_ON = [False]


def on():
    return _ON[0]


def set_on(value):
    _ON[0] = bool(value)


def _mark():
    """علامة الجهاز: شاشة الدخول تُرسم قبل أن تُفتح القاعدة ويُعرف صاحبها،
    فتتبع آخر اختيارٍ عليه."""
    import pathlib

    import config
    return pathlib.Path(str(config.BASE_DIR)) / ".look_light"


def gate_light():
    try:
        return _mark().exists()
    except Exception:                            # noqa: BLE001
        return False


def remember(on_):
    """يحفظ على الجهاز: أشاشةُ الدخول القادمة فاتحةٌ أم كما كانت."""
    try:
        f = _mark()
        if on_ and not f.exists():
            f.write_text("1", encoding="ascii")
        elif not on_ and f.exists():
            f.unlink()
    except Exception:                            # noqa: BLE001
        pass


def _down(top, low):
    return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {top},"
            f" stop:1 {low})")


def _gold(t):
    """ألوان الزرّ الأساسي: (عادي، تحت المؤشر، مضغوط، الحدّ، الكتابة)."""
    if t["surface"].upper() == "#FFFFFF":
        return (_down("#FBEBBB", "#F3D98E"), _down("#FDF1CC", "#F7E2A3"),
                "#EBCF80", "#EAD08A", "#241A02")
    return (_down("#E2BE55", "#C79F35"), _down("#EDCB69", "#D4AD43"),
            "#B18C2B", "#8F7227", "#1B1505")


def _danger(t):
    if t["surface"].upper() == "#FFFFFF":
        return "#FCEBE9", "#F9DCD9", "#F1CECA", "#8F1414"
    return "#4A2624", "#5A2E2B", "#7A3B37", "#FFD0CC"


# لوحاتٌ وجداولُ يُرفع حدّها — وما له خيطٌ جانبيٌّ ملوّن للدلالة يبقى
PANELS = ("QGroupBox", "QFrame#card", "QFrame#cardSum", "QFrame#chip",
          "QFrame#chipSum", "QFrame#statPanel", "QFrame#tile",
          "QFrame#homeBox", "QFrame#kpi", "QFrame#kpiGood",
          "QFrame#kpiAlert", "QFrame#startCard", "QFrame#ratioBar",
          "QPushButton#dashPanel", "QLabel#karatChip", "QTabWidget::pane")
TABLES = ("QTableWidget", "QTableView", "QTreeWidget", "QTreeView",
          "QListWidget")
_CLEAR_EDGES = " { border-color: transparent; }\n"


def app_qss(t):
    """تُلحق بورقة البرنامج (`ui.theme.apply`) بعد أن تُبنى بألوان «فنية»."""
    base, over, press, edge, ink = _gold(t)
    red, red2, red3, red_ink = _danger(t)
    hover = ", ".join(f"{p}:hover" for p in PANELS if "::" not in p)
    focus = ", ".join(f"{v}:focus" for v in TABLES)
    return (
        ", ".join(PANELS + TABLES) + _CLEAR_EDGES + hover + ", " + focus
        + ", QPushButton#dashPanel:checked" + _CLEAR_EDGES + f"""
QHeaderView::section {{ border-left-color: transparent;
  border-right-color: transparent; }}
QTreeWidget#sidebar::item, QTreeWidget#sidebar::item:hover,
QTreeWidget#sidebar::item:selected {{ border-color: transparent; }}
QPushButton {{ background: {base}; color: {ink}; }}
QPushButton:hover {{ background: {over}; }}
QPushButton:pressed {{ background: {press}; }}
QPushButton:disabled {{ background: {t['disBg']}; color: {t['disFg']}; }}
QPushButton#homeBtn, QPushButton#updateReady,
QFrame#header QPushButton#updateReady, QPushButton#segBtn:checked {{
  background: {base}; color: {ink}; border-color: {edge}; }}
QPushButton#homeBtn:hover, QPushButton#updateReady:hover,
QFrame#header QPushButton#updateReady:hover {{ background: {over}; }}
QPushButton#danger, QPushButton#dangerBtn {{ background: {red};
  color: {red_ink}; }}
QPushButton#danger:hover, QPushButton#dangerBtn:hover,
QPushButton#closeBtn:hover {{ background: {red2}; color: {red_ink}; }}
QLabel#headerUser {{ color: {t['goldDim']}; }}
QFrame#header {{ border-bottom-color: {t['goldEdge']}; }}
QFrame#ratioBar, QFrame#startCard {{
  border-right-color: {t['goldRing']}; }}
QTabBar::tab:selected {{ background: {t['goldSel']}; color: {t['ink']}; }}
QLabel#toast {{ border-color: {t['goldEdge']}; }}
QLabel#karatChip[has="yes"], QLabel#karatChip[has="neg"],
QLabel#karatChip[has="sum"] {{ border-color: transparent; }}
QLabel#karatChip {{ background: {t['goldSoft2']}; }}
QLabel#karatChip[has="yes"] {{ background: {t['goldPale']}; }}
QLabel#karatChip[has="sum"] {{ background: {t['goldSel']}; }}
QLabel#welcomeName, QLabel#startCount {{ color: {t['goldDim']}; }}
QLabel#welcomeHint {{ color: {t['muted']}; }}
QLabel#modelPic {{ color: {t['muted']}; border-color: {t['line2']}; }}
QTreeView {{ background: {t['surface']}; color: {t['ink']};
  alternate-background-color: {t['surface2']};
  border: 1px solid transparent; }}
QCheckBox, QRadioButton, QGroupBox .QWidget, QGroupBox QStackedWidget,
QTabWidget .QWidget, QFrame#startCard .QWidget {{ background: transparent; }}
QFrame[frameShape="4"] {{ border: none; background: transparent;
  border-top: 1px solid {t['goldEdge']}; }}
""")


_FIELDS = ("LineEdit", "SearchLineEdit", "PasswordLineEdit", "SpinBox",
           "DoubleSpinBox", "DateEdit", "TextEdit", "PlainTextEdit",
           "TextBrowser")


def root_qss(t):
    """خانات المكتبة: بيضاء بحدٍّ ذهبيٍّ فاتح بدل الخطّ الرمادي، والمعطّلة
    منها تُقرأ — مع أوراق المكتبة على النافذة (`kit._root_qss`)."""
    if t["surface"].upper() != "#FFFFFF":
        return ""

    def each(state=""):
        return ", ".join(f + state for f in _FIELDS)
    return f"""
        {each()} {{ color: {t['ink']}; background-color: {t['surface']};
            border: 1px solid {t['line2']};
            border-bottom: 1px solid {t['goldEdge2']};
            selection-background-color: {t['goldRing']};
            selection-color: {t['ink']}; }}
        {each(':hover')} {{ background-color: {t['focusBg']};
            border: 1px solid {t['goldEdge2']};
            border-bottom: 1px solid {t['goldEdge2']}; }}
        {each(':focus')} {{ background-color: {t['surface']};
            border: 1px solid {t['goldEdge2']}; }}
        {each(':disabled')} {{ color: {t['disFg']};
            background-color: {t['disField']};
            border: 1px solid {t['line']}; }}
        CheckBox, RadioButton {{ background: transparent; }}
        CheckBox:disabled {{ color: {t['disFg']}; }}"""


def hint_ink(field):
    """نصّ الإرشاد داخل الخانة الفارغة («اكتب اسم الحساب…») بحبرٍ يُقرأ:
    Qt يكتبه بنصف شفافية فيبهت على الأرضية البيضاء."""
    from PyQt5 import QtGui
    from ui import theme
    role = QtGui.QPalette.PlaceholderText
    want = QtGui.QColor(theme.palette(theme.current_theme())["disFg"])
    pal = field.palette()
    if pal.color(role) != want:
        pal.setColor(role, want)
        field.setPalette(pal)


def table_qss():
    """جداول المكتبة: تُلحق بورقة رؤوسها (`kit._header_qss`)."""
    return """
        QTableView[isBorderVisible=true] { border-color: transparent; }
        QHeaderView::section { border-left-color: transparent; }"""


def button_qss(kind, t):
    """أزرار المكتبة بدورها: أساسي · ثانوي · حذف — المقاس كما هو."""
    if kind == "primary":
        base, over, press, edge, ink = _gold(t)
    elif kind == "danger":
        (base, over, press, ink) = _danger(t)
        edge = press
    else:
        base, over, press = t["surface"], t["hover"], t["goldSoft"]
        edge, ink = t["line2"], t["ink"]
    return f"""
        QPushButton {{ background: {base}; color: {ink};
            border: 1px solid {edge}; }}
        QPushButton:hover {{ background: {over}; color: {ink}; }}
        QPushButton:pressed {{ background: {press}; color: {ink}; }}
        QPushButton:disabled {{ background: {t['disBg']};
            color: {t['disFg']}; border: 1px solid {t['line']}; }}"""
