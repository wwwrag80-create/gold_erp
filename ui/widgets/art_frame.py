# -*- coding: utf-8 -*-
"""الواجهة الفنية كاملةً (5.12.148): بروازٌ واقعي وجداولُ مزخرفة في كل شاشة.

طلب صاحب النظام: «زخرفه ل الجداول واعمده فنيه واطارات عاليه حقيقه واقعيه
وفريم عالي للواجهه كامله بكل شاشه بكل مكان … وعاديه يرجع كل شي مكانه».

* **البرواز** (`frame/mould.webp`) خشبٌ أسود مصقول بخيطٍ ذهبي وغصنٍ منقوش في
  كل ركن — رُسم لنا ثلاثي الأبعاد. حول النافذة كلها وتاجٌ يتوسّط أعلاها،
  وحول كل جدولٍ وكل نافذةٍ تُفتح.
* **الجداول**: رأسٌ من الرخام الداكن بحروفٍ ذهبية، وبين أعمدته قضبانٌ ذهبية
  بتيجانها، وخطوطُ الأعمدة محفورةٌ في الجدول إلى آخره، وأرضيته رخامٌ فاتح
  خافت لا يزاحم الأرقام.
* **جزءٌ من «فنية» وحدها** (`art_strip.art_on`): كل ما هنا يُضاف فوق نمط
  البرنامج (`app_qss` · `root_qss`) أو يُرسم حين تكون `on()` — و«عادية» لا
  تمرّ بشيءٍ منه، فتعود كل شاشةٍ كما كانت بكسلاً ببكسل.
* **خفيف**: الصور تُجهَّز مرةً بمقاس الشاشة نفسها (لا تُصغَّر مع كل رسم)
  ويشترك فيها كل الجداول، ولا يُرسم فوق ما يتحرّك عند التمرير شيءٌ ثابت.
"""
import struct
import weakref

from PyQt5 import QtCore, QtGui, QtWidgets

from ui.widgets import art_strip as A

BAND = 10                        # عرض برواز الجدول
SLICE = 4.5                      # ضلع ركن البرواز بوحدة عرضه (فيه الغصن كله)
WINDOW, WINDOW_SMALL = 15, 10    # برواز النافذة — وعلى الشاشات القصيرة
DIALOG = 9                       # برواز النوافذ التي تُفتح

_ON = [False]


def on():
    """«فنية» مفعّلة والنافذة الرئيسية مفتوحة (`dress`)."""
    return _ON[0]


def set_on(value):
    _ON[0] = bool(value)
    for view, css in list(_styled.items()):
        try:
            _restyle(view, css)
        except RuntimeError:                     # جدولٌ أُغلقت شاشته
            pass
    for view, (h, most) in list(_fitted.items()):
        try:
            fit_height(view, h, most)
        except RuntimeError:
            pass


# ══════════ الصور ══════════
_img = {}


def _dpr():
    """أعلى كثافةٍ بين شاشات الجهاز — الصور تُجهَّز لها فتبقى حادّة."""
    app = QtWidgets.QApplication.instance()
    if app is None:
        return 1.0
    return max([1.0] + [s.devicePixelRatio() for s in app.screens()])


def _asset(name):
    if ("src", name) not in _img:
        im = QtGui.QImage(str(A.ART / "frame" / f"{name}.webp"))
        _img["src", name] = None if im.isNull() else im.convertToFormat(
            QtGui.QImage.Format_ARGB32_Premultiplied)
    return _img["src", name]


def _scaled(im, w, h):
    return im.scaled(max(1, int(w)), max(1, int(h)),
                     QtCore.Qt.IgnoreAspectRatio,
                     QtCore.Qt.SmoothTransformation)


def mould(band, dpr):
    """البرواز بعرض `band` على هذه الكثافة (صورةٌ مربّعة 12 وحدة)."""
    key = ("mould", band, dpr)
    if key not in _img:
        src = _asset("mould")
        n = int(round(12 * band * dpr))
        _img[key] = None if src is None else _scaled(src, n, n)
    return _img[key]


# ══ صورٌ لورقة التنسيق بلا ملفّات ══
# `border-image` تقبل مساراً لا صورة. فتُسجَّل الصور المجهَّزة في موارد Qt من
# الذاكرة: لا كتابة على القرص ولا مسارَ عربيّاً يتعثّر فيه
_held = []
_urls = {}


def _hash(name):
    h = 0
    for ch in name:
        h = ((h << 4) + ord(ch)) & 0xFFFFFFFF
        h ^= (h & 0xF0000000) >> 23
        h &= 0x0FFFFFFF
    return h


def publish(name, im):
    """يسجّل الصورة مورداً ويعيد مسارها لورقة التنسيق."""
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    im.save(buf, "PNG")
    body = bytes(buf.data())
    data = struct.pack(">I", len(body)) + body
    names = struct.pack(">HI", len(name), _hash(name)) + name.encode(
        "utf-16-be")
    tree = (struct.pack(">IHII", 0, 2, 1, 1)
            + struct.pack(">IHHHI", 0, 0, 0, 1, 0))
    QtCore.qRegisterResourceData(1, tree, names, data)
    _held.append((tree, names, data))            # تبقى ما بقي البرنامج
    return ":/" + name


def _url(key, make):
    """مسار الصورة `key` على كثافة الشاشة — تُصنع مرةً واحدة."""
    dpr = _dpr()
    k = (key, dpr)
    if k not in _urls:
        im = make(dpr)
        _urls[k] = "" if im is None else publish(
            f"jadeart_{key}_{int(dpr * 100)}.png", im)
    return _urls[k]


def _canvas(w, h, dpr):
    im = QtGui.QImage(int(round(w * dpr)), int(round(h * dpr)),
                      QtGui.QImage.Format_ARGB32_Premultiplied)
    im.setDevicePixelRatio(dpr)
    im.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(im)
    p.setRenderHints(QtGui.QPainter.Antialiasing
                     | QtGui.QPainter.SmoothPixmapTransform, True)
    return im, p


def _card(top, bottom, line, s, orn, rad=7, gloss=0, edge=None):
    """بطاقةٌ `3s×3s` بأركانها المنقوشة وخيطٍ رفيع — للقصّ `s` من كل جهة."""
    def make(dpr):
        n = 3 * s
        im, p = _canvas(n, n, dpr)
        r = QtCore.QRectF(0, 0, n, n)
        g = QtGui.QLinearGradient(0, 0, 0, n)
        g.setColorAt(0, QtGui.QColor(top))
        g.setColorAt(1, QtGui.QColor(bottom))
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, rad, rad)
        p.setBrush(QtCore.Qt.NoBrush)
        if edge:
            p.setPen(QtGui.QPen(QtGui.QColor(edge), 1))
            p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), rad, rad)
        p.setPen(QtGui.QPen(QtGui.QColor(line), 1))
        d = 1.5 if edge else .5
        p.drawRoundedRect(r.adjusted(d, d, -d, -d), rad - d, rad - d)
        A.corners(p, r, dpr, orn, 2.5)
        p.end()
        return im
    return make


def _strip(dpr, h=60, w=2000):
    """شريط الرأس: رخامٌ داكن بلمعةٍ أعلاه وخيطٍ ذهبي أسفله."""
    im, p = _canvas(w, h, dpr)
    r = QtCore.QRectF(0, 0, w, h)
    A.inlay(p, r, "gold", dpr, .62, .9)
    g = QtGui.QLinearGradient(0, 0, 0, h * .55)
    g.setColorAt(0, QtGui.QColor(255, 255, 255, 26))
    g.setColorAt(1, QtGui.QColor(255, 255, 255, 0))
    p.fillRect(r, g)
    p.fillRect(QtCore.QRectF(0, h - 2, w, 2), A.metal(
        QtCore.QRectF(0, h - 2, w, 2)))
    p.end()
    return im


# ══════════ ورقة التنسيق: ما يُضاف فوق نمط البرنامج ══════════
GOLD_TXT = "#F6DD8E"
_DARKG = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4A3812,"
          " stop:.5 #261C0A, stop:1 #140E06)")
_METAL = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #E3C468,"
          " stop:.10 #B98F2E, stop:.49 #977518, stop:.51 #866610,"
          " stop:.90 #A27E22, stop:1 #C39D3C)")
_METAL_HI = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F2D986,"
             " stop:.10 #CBA03A, stop:.49 #AA861F, stop:.51 #987414,"
             " stop:.90 #B8922E, stop:1 #D8B44E)")
_METAL_LO = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6E530E,"
             " stop:1 #8C6B16)")


def _box(sel, url, s, pad, more=""):
    """`border-image` بضلع `s` وحشوٌ سالب يُبقي المقاس كما كان (`pad`)."""
    c = int(round(s * _dpr()))
    pads = " ".join(f"{q - s}px" for q in pad)
    return (f"{sel} {{ border-width: {s}px; border-radius: 0px;"
            f" border-image: url(\"{url}\") {c} {c} {c} {c} stretch stretch;"
            f" padding: {pads}; background: transparent; {more} }}\n")


def _tone(dark):
    """ألوان البطاقات الفاتحة في المظهرين: (أعلى، أسفل، الخيط، الحافة)."""
    if dark:
        return ("#2C261B", "#1C1811", "#7A6124", None)
    return ("#FFFEFA", "#F8F0DC", "#D2B36A", None)


def _cards(dark):
    top, low, line, edge = _tone(dark)
    d = "d" if dark else "l"
    hi = ("#3A3122", "#262014") if dark else ("#FFFFFF", "#FBF3DF")
    out = {}
    for name, (s, orn) in (("card", (20, 15.0)), ("chip", (13, 9.0))):
        out[name] = _url(f"{name}_{d}", _card(top, low, line, s, orn))
        out[name + "H"] = _url(f"{name}_{d}h", _card(*hi, "#C9A03A", s, orn))
        out[name + "D"] = _url(f"{name}_dark", _card(
            "#46350F", "#150F06", "#8C6A1E", s, orn))
    return out


def app_qss(pal, dark):
    """قواعد «فنية» لمكوّنات البرنامج العادية — تُلحق بورقته (`ui.theme`)."""
    m = mould(BAND, _dpr())
    if m is None:
        return ""
    c = _cards(dark)
    out = [_table_box("QTableWidget, QTreeWidget, QTreeView, QListWidget",
                      pal)]
    # ── الشريط العلوي: رخامٌ داكن وأزرارٌ بحافةٍ ذهبية ──
    strip = _url("strip", _strip)
    cut = int(round(2 * _dpr()))
    out.append(f"""
QFrame#header {{ border-width: 0px 0px 2px 0px; background: #171107;
  border-image: url("{strip}") 0 0 {cut} 0 stretch stretch; }}
QLabel#headerTitle, QLabel#headerUser {{ color: {GOLD_TXT}; }}
QFrame#header QPushButton, QFrame#header QToolButton,
QFrame#header QPushButton#ghost {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4A3812,
    stop:.5 #2A1F0C, stop:1 #1A1208);
  color: #F8E9BE; border: 1px solid #A37F2A; }}
QFrame#header QPushButton:hover, QFrame#header QToolButton:hover {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6B5118,
    stop:1 #2E220D); border-color: #E3C265; }}
QFrame#header QComboBox, QFrame#header QLineEdit {{
  border: 1px solid #C9A03A; }}
QStatusBar#statusbar {{ border-top: 1px solid {pal['goldEdge2']};
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {pal['goldSoft2']}, stop:1 {pal['surface']}); }}
QFrame#statusSep {{ background: {pal['goldEdge']}; }}
""")
    # ── القائمة الجانبية ──
    out.append(f"""
QTreeWidget#sidebar {{ border: none; padding: 8px 0;
  border-left: 3px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #7A5A12, stop:.35 #FFF0BF, stop:.6 #C49A2E, stop:1 #6B4F10);
  border-image: none; border-radius: 0;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 {pal['goldSoft2']}, stop:.5 {pal['surface']},
    stop:1 {pal['goldSoft2']}); }}
QTreeWidget#sidebar::item {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {pal['surface']}, stop:1 {pal['goldSoft2']});
  border: 1px solid {pal['goldEdge']}; }}
QTreeWidget#sidebar::item:hover {{ background: {pal['goldSoft']};
  border: 1px solid {pal['goldBright']}; }}
QTreeWidget#sidebar::item:selected {{ background: {_DARKG};
  border: 1px solid #C9A03A; color: {GOLD_TXT}; }}
""")
    # ── البطاقات واللوحات ──
    one = (9, 9, 9, 9)
    for names, key, s, pad in (
            (("QFrame#card", "QFrame#statPanel", "QFrame#cardSum"), "card",
             20, one),
            (("QFrame#kpi", "QFrame#kpiGood", "QFrame#kpiAlert",
              "QFrame#startCard"), "card", 20, (1, 4, 1, 1)),
            (("QFrame#homeBox", "QFrame#tile"), "card", 20, (1, 1, 1, 1)),
            (("QFrame#chip", "QFrame#chipSum"), "chip", 13, (1, 1, 1, 1))):
        out.append(_box(", ".join(names), c[key], s, pad))
        out.append(_box(", ".join(f"{n}:hover" for n in names),
                        c[key + "H"], s, pad))
    out.append(_box("QPushButton#dashPanel", c["chip"], 13, (9, 13, 9, 13)))
    out.append(_box("QPushButton#dashPanel:hover", c["chipH"], 13,
                    (9, 13, 9, 13)))
    out.append(_box("QPushButton#dashPanel:checked", c["chipD"], 13,
                    (9, 13, 9, 13), f"color: {GOLD_TXT};"))
    # ── التبويبات والأزرار والقوائم المنسدلة وأشرطة التمرير ──
    out.append(f"""
QTabWidget::pane {{ border: 1px solid transparent; border-radius: 0;
  border-top: 1px solid {pal['goldEdge2']}; }}
QTabBar::tab {{ border-bottom: 3px solid {pal['goldEdge']};
  border-top-left-radius: 7px; border-top-right-radius: 7px; }}
QTabBar::tab:hover {{ background: {pal['goldSoft2']}; }}
QTabBar::tab:selected {{ color: {GOLD_TXT}; background: {_DARKG};
  border-bottom: 3px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #8C6714, stop:.3 #E3C265, stop:.5 #FFF0BF, stop:.7 #E3C265,
    stop:1 #8C6714); }}
QPushButton#homeBtn, QPushButton#primary {{ background: {_METAL}; }}
QPushButton#homeBtn:hover, QPushButton#primary:hover {{
  background: {_METAL_HI}; }}
QTreeView::item {{ padding: 7px 8px; }}
QFrame#startCard > .QWidget {{ background: transparent; }}
QPushButton#closeBtn {{ border: 1px solid {pal['goldEdge2']};
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {pal['surface']}, stop:1 {pal['goldSoft']}); }}
QPushButton#closeBtn:hover {{ background: {pal['red']}; color: #FFFFFF; }}
QMenu {{ border: 1px solid #A37F2A; }}
QMenu::item:selected {{ background: {_DARKG}; color: {GOLD_TXT}; }}
QScrollBar::handle:vertical {{ background: qlineargradient(x1:0, y1:0,
    x2:1, y2:0, stop:0 #8C6A1C, stop:.4 #EBD084, stop:1 #8C6A1C); }}
QScrollBar::handle:horizontal {{ background: qlineargradient(x1:0, y1:0,
    x2:0, y2:1, stop:0 #8C6A1C, stop:.4 #EBD084, stop:1 #8C6A1C); }}
QDialog {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {pal['surface']}, stop:1 {pal['goldSoft2']}); }}
""")
    return "\n".join(out)


def _table_box(sels, pal, extra=""):
    """برواز الجدول ورأسه — لجداول البرنامج ولجداول المكتبة معاً."""
    s = int(round(BAND * SLICE))
    url = _url("mould", lambda d: mould(BAND, d))
    names = [q.strip() for q in sels.split(",")]
    box = _box(", ".join(n + extra for n in names), url, s, (BAND,) * 4,
               f"background: {pal['surface']};")
    heads = ", ".join(f"{n} QHeaderView" for n in names)
    sec = ", ".join(f"{n} QHeaderView::section:horizontal" for n in names)
    secv = ", ".join(f"{n} QHeaderView::section:vertical" for n in names)
    hov = ", ".join(f"{n} QHeaderView::section:hover" for n in names)
    return box + f"""
{heads} {{ background: #1C1408; border: none; border-radius: 0; }}
{sec} {{ color: {GOLD_TXT}; background: transparent;
  border: none; border-bottom: 2px solid #C9A03A;
  border-left: 1px solid rgba(201, 160, 58, 110); }}
{secv} {{ color: {GOLD_TXT}; background: #241A09; border: none;
  border-bottom: 1px solid #5A441A; }}
{hov} {{ background: rgba(255, 226, 150, 46); }}
"""


def table_qss(t):
    """جداول المكتبة: تُلحق بورقة رؤوسها (`kit._header_qss`) — فتصل الجدولَ
    من النافذة أو من ورقته هو. وخطّ القسم الأيسر يرسمه القضيب الذهبي."""
    if mould(BAND, _dpr()) is None:
        return ""
    return _table_box("QTableView", t, "[isBorderVisible=true]").replace(
        "QTableView QHeaderView", "QHeaderView") + """
QHeaderView::section:horizontal { border-left: none; }
"""


def root_qss(t):
    """خانات الكتابة بحافةٍ ذهبية — تُلحق بأوراق حاوية الشاشات."""
    return ", ".join(_FIELDS) + f""" {{ border: 1px solid {t['goldEdge']};
  border-bottom: 1px solid {t['goldEdge2']}; }}
"""


_FIELDS = ("LineEdit", "SearchLineEdit", "PasswordLineEdit", "SpinBox",
           "DoubleSpinBox", "DateEdit", "TextEdit", "PlainTextEdit")


# ══════════ الأزرار (تناديها `ui.kit`) ══════════
def button_qss(kind, t, dark):
    if kind == "primary":
        return f"""
        QPushButton {{ color: #FFFFFF; background: {_METAL};
            border: 1px solid #6B5010; }}
        QPushButton:hover {{ background: {_METAL_HI}; }}
        QPushButton:pressed {{ background: {_METAL_LO};
            color: rgba(255,255,255,0.80); }}
        QPushButton:disabled {{ color: {t['disFg']}; background: {t['disBg']};
            border: 1px solid {t['line2']}; }}"""
    if kind == "ghost":
        top, low, line, _e = _tone(dark)
        return f"""
        QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
              stop:0 {top}, stop:1 {t['goldSoft']});
            border: 1px solid {line}; border-bottom: 1px solid #A37F2A; }}
        QPushButton:hover {{ background: {t['goldSoft']};
            border-color: #C9A03A; }}"""
    if kind == "danger":
        return """
        QPushButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
              stop:0 #D96A62, stop:.10 #B23B3B, stop:.49 #982A2A,
              stop:.51 #8A2222, stop:1 #AE3A3A);
            border: 1px solid #5E1717; }
        QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0,
              y2:1, stop:0 #E88178, stop:.10 #C64A4A, stop:1 #B23A3A); }"""
    return ""


# ══════════ رأس الجدول وأعمدته ══════════
ROD_W = 9.0                      # عرض القضيب بين عمودين


def _pix(key, make):
    if key not in _img:
        im = make()
        _img[key] = None if im is None else QtGui.QPixmap.fromImage(im)
    return _img[key]


def _rod(dpr):
    """(التاج، الساق، الحجر، القاعدة) بمقاس هذه الشاشة."""
    key = ("rod", dpr)
    if key not in _img:
        src = _asset("rod")
        if src is None:
            _img[key] = None
            return None
        k = ROD_W * dpr / src.width()
        im = _scaled(src, round(ROD_W * dpr), round(src.height() * k))
        w, h = im.width(), im.height()
        cap, mid = int(round(118 * k)), int(round(96 * k))
        y0 = (h - mid) // 2
        _img[key] = [QtGui.QPixmap.fromImage(q) for q in (
            im.copy(0, 0, w, cap),
            im.copy(0, int(h * .30), w, max(1, int(h * .06))),
            im.copy(0, y0, w, mid),
            im.copy(0, h - cap, w, cap))]
    return _img[key]


def draw_rod(p, x, h, dpr):
    """قضيبٌ ذهبي قائمٌ عند `x` بارتفاع `h` — حجره في وسطه إن اتّسع."""
    parts = _rod(dpr)
    if not parts:
        return
    cap, shaft, stone, base = parts
    w = cap.width() / dpr
    x = round((x - w / 2.0) * dpr) / dpr
    ch, bh = cap.height() / dpr, base.height() / dpr
    room = h - 3.0
    f = min(1.0, room / (ch + bh + 2.0))
    ch, bh, ww = ch * f, bh * f, w * f
    x += (w - ww) / 2.0
    p.drawPixmap(QtCore.QRectF(x, ch - 2, ww, room - ch - bh + 4), shaft,
                 QtCore.QRectF(shaft.rect()))
    p.drawPixmap(QtCore.QRectF(x, 1, ww, ch), cap, QtCore.QRectF(cap.rect()))
    p.drawPixmap(QtCore.QRectF(x, room - bh + 1, ww, bh), base,
                 QtCore.QRectF(base.rect()))
    sh = stone.height() / dpr
    if room - ch - bh > sh + 2:
        p.drawPixmap(QtCore.QRectF(x, (room - sh) / 2 + 1, ww, sh), stone,
                     QtCore.QRectF(stone.rect()))


def _seamless(im, w, h, dpr):
    """يقصّ من `im` (وهي أكبر) قطعةً `w×h` تتكرّر بلا فاصل: طرفها الزائد
    يذوب في أولها — لا مرآةً تجعل العروق وجوهاً متناظرة."""
    im.setDevicePixelRatio(1)
    W, H = int(round(w * dpr)), int(round(h * dpr))
    for across in (True, False):
        a, b = im.width(), im.height()
        n = (a - W) if across else (b - H)
        if n <= 0:
            continue
        tail = im.copy(W, 0, n, b) if across else im.copy(0, H, a, n)
        g = QtGui.QLinearGradient(0, 0, n if across else 0,
                                  0 if across else n)
        g.setColorAt(0, QtGui.QColor(0, 0, 0, 255))
        g.setColorAt(1, QtGui.QColor(0, 0, 0, 0))
        q = QtGui.QPainter(tail)
        q.setCompositionMode(QtGui.QPainter.CompositionMode_DestinationIn)
        q.fillRect(tail.rect(), g)
        q.end()
        im = im.copy(0, 0, W if across else a, b if across else H)
        q = QtGui.QPainter(im)
        q.drawImage(0, 0, tail)
        q.end()
    im.setDevicePixelRatio(dpr)
    return im


def _head_stone(dpr):
    """رخام الرؤوس: شريطٌ واحد تشترك فيه الجداول كلها."""
    def make():
        im, p = _canvas(1780, 96, dpr)
        A.inlay(p, QtCore.QRectF(0, 0, 1780, 96), "gold", dpr, .62, .85)
        p.end()
        return _seamless(im, 1600, 96, dpr)
    return _pix(("head", dpr), make)


def _anchor(head):
    """موضع أول عمود: الرخام يتحرّك مع الأعمدة فلا يُقطع عند سحبها."""
    n = head.count()
    if not n:
        return 0
    i = head.logicalIndex(0)
    return head.sectionViewportPosition(i) + (
        head.sectionSize(i) if head.isRightToLeft() else 0)


class Header(QtWidgets.QHeaderView):
    """رأس الجدول: في «عادية» رأسُ Qt نفسه؛ وفي «فنية» رخامٌ تحت العناوين
    وقضيبٌ ذهبي بين كل عمودين."""

    def __init__(self, view):
        super().__init__(QtCore.Qt.Horizontal, view)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)

    def paintEvent(self, e):
        if not _ON[0]:
            super().paintEvent(e)
            return
        vp = self.viewport()
        dpr = vp.devicePixelRatioF()
        w, h = vp.width(), vp.height()
        p = QtGui.QPainter(vp)
        stone = _head_stone(dpr)
        if stone is not None:
            tw = stone.width() / dpr
            p.drawTiledPixmap(QtCore.QRectF(0, 0, w, h), stone,
                              QtCore.QPointF((-_anchor(self)) % tw, 0))
        g = QtGui.QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QtGui.QColor(255, 244, 214, 34))
        g.setColorAt(.5, QtGui.QColor(255, 255, 255, 6))
        g.setColorAt(1, QtGui.QColor(0, 0, 0, 70))
        p.fillRect(vp.rect(), g)
        p.end()
        super().paintEvent(e)
        p = QtGui.QPainter(vp)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        for x in edges(self, w):
            draw_rod(p, x, h, dpr)
        p.end()


def edges(head, width):
    """مواضع الحدود بين الأعمدة الظاهرة (لا حافتا الجدول)."""
    out = []
    for i in range(head.count()):
        if head.sectionSize(i) <= 0:
            continue
        x = head.sectionViewportPosition(i)
        if 3 < x < width - 3:
            out.append(x)
    return out


def _floor(dpr, dark):
    """أرضية الجدول: رخامٌ خافت معتم (بلا شفافية: لصقُه أسرع) يتكرّر."""
    def make():
        from ui import theme
        w, h, over = 1240, 620, 190
        im, p = _canvas(w + over, h + over, dpr)
        r = QtCore.QRectF(0, 0, w + over, h + over)
        p.fillRect(r, QtGui.QColor(
            theme.palette("dark" if dark else "light")["surface"]))
        if dark:
            A.stone(p, r, dpr, "stone", .2, .5, .26)
        else:
            A.stone(p, r, dpr, "marble", .1, .5, .46)
        p.end()
        return _seamless(im, w, h, dpr).convertToFormat(
            QtGui.QImage.Format_RGB32)
    return _pix(("floor", dpr, dark), make)


def _is_dark():
    try:
        from ui import theme
        return theme.is_dark()
    except Exception:                            # noqa: BLE001
        return False


def table_ground(view, e):
    """تحت الصفوف: الرخام — مربوطٌ بالصفوف فيتحرّك معها."""
    vp = view.viewport()
    dpr = vp.devicePixelRatioF()
    px = _floor(dpr, _is_dark())
    if px is None:
        return
    r = QtCore.QRectF(e.rect())
    tw, th = px.width() / dpr, px.height() / dpr
    if isinstance(view, QtWidgets.QTreeView):
        x0, y0 = _anchor(view.header()), -view.verticalOffset()
    else:
        x0 = _anchor(view.horizontalHeader())
        y0 = view.rowViewportPosition(0) if view.model() is not None \
            and view.model().rowCount() else 0
    p = QtGui.QPainter(vp)
    p.drawTiledPixmap(r, px, QtCore.QPointF((r.left() - x0) % tw,
                                            (r.top() - y0) % th))
    p.end()


def table_columns(view, e):
    """فوق الصفوف: خطّ كل عمودٍ محفورٌ (ظلٌّ وضوء) من الرأس إلى آخر الجدول."""
    vp = view.viewport()
    if view.model() is None or not view.model().rowCount():
        return                       # لا خطَّ يقطع رسالة «لا توجد بيانات»
    dark = _is_dark()
    r = e.rect()
    head = view.header() if isinstance(view, QtWidgets.QTreeView) \
        else view.horizontalHeader()
    if head.isHidden():
        return
    xs = [x for x in edges(head, vp.width())
          if r.left() - 2 <= x <= r.right() + 2]
    if not xs:
        return
    p = QtGui.QPainter(vp)
    a = QtGui.QColor(158, 122, 38, 150 if dark else 140)
    b = QtGui.QColor(255, 236, 178, 34 if dark else 90)
    gaps = _spans(view, r)
    for x in xs:
        y = r.top()
        for lo, hi, left, right in gaps:
            if left < x < right:                 # خليةٌ ممتدّة: لا خطّ فوقها
                if lo > y:
                    p.fillRect(x - 1, y, 1, lo - y, a)
                    p.fillRect(x, y, 1, lo - y, b)
                y = max(y, hi)
        if y <= r.bottom():
            p.fillRect(x - 1, y, 1, r.bottom() - y + 1, a)
            p.fillRect(x, y, 1, r.bottom() - y + 1, b)
    p.end()


class TableArt:
    """الأرضية والرأس لجداول Qt العادية (إنتاج العمال · الملخصات) — ترثه
    قبل `QTableWidget`. وخطوط أعمدتها خطوطُ شبكتها نفسها."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        head = Header(self)
        head.setHighlightSections(True)          # كرأسها الأصلي في «عادية»
        self.setHorizontalHeader(head)

    def paintEvent(self, e):
        if _ON[0]:
            table_ground(self, e)
        super().paintEvent(e)


class PlainTable(TableArt, QtWidgets.QTableWidget):
    """`QTableWidget` كما هو — ويلبس «فنية» حين تُختار."""


class TreeArt:
    """الأشجار (دليل الحسابات · الموديلات …): رأسُ الجداول نفسه وأعمدتها.
    يُستعمل قبل صنف Qt — وفي «عادية» شجرةُ Qt كما هي."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        head = Header(self)                      # بصفات رأس الشجرة الأصلي
        head.setSectionsClickable(False)
        head.setSectionsMovable(True)
        head.setStretchLastSection(True)
        head.setDefaultAlignment(QtCore.Qt.AlignLeft
                                 | QtCore.Qt.AlignVCenter)
        self.setHeader(head)

    def paintEvent(self, e):
        if _ON[0]:
            table_ground(self, e)
        super().paintEvent(e)
        if _ON[0]:
            table_columns(self, e)


class TreeView(TreeArt, QtWidgets.QTreeView):
    pass


class TreeWidget(TreeArt, QtWidgets.QTreeWidget):
    pass


# ══ جداولُ ارتفاعها على قدر صفوفها ══
_fitted = weakref.WeakKeyDictionary()


def fit_height(view, h, most=False):
    """كـ`setFixedHeight` (أو `setMaximumHeight` مع `most`) لجدولٍ حُسب
    ارتفاعه من صفوفه: في «فنية» يُزاد عرضَ البرواز فلا يُقصّ آخرُ صفّ."""
    _fitted[view] = (h, most)
    if _ON[0]:
        h += 2 * BAND
    if most:
        view.setMaximumHeight(h)
    else:
        view.setFixedHeight(h)


# ══ جداولُ وضعت شاشتُها ورقتها عليها مباشرةً ══
# ورقة المكوّن نفسه تغلب كل ما فوقها، فتُلحق بها ألوان «فنية» هنا
_styled = weakref.WeakKeyDictionary()


def own_style(view, css):
    """كـ`setStyleSheet` لجدولٍ له ورقته: كما هي في «عادية»، ويُضاف إليها
    رأسُ الرخام في «فنية» — وتتبدّل مع الاختيار."""
    _styled[view] = css
    _restyle(view, css)


def _restyle(view, css):
    if _ON[0]:
        css += _OWN + _url_box()
    view.__dict__["_kit_own"] = css      # وتبقى بعد تبديل المظهر (`ui.kit`)
    if view.styleSheet() != css:
        view.setStyleSheet(css)


_OWN = f"""
QHeaderView {{ background: #1C1408; border: none; }}
QHeaderView::section:horizontal {{ background: transparent;
  color: {GOLD_TXT}; border: none; border-bottom: 2px solid #C9A03A; }}
"""


def _url_box():
    from ui import theme
    return _table_box("QTableWidget", theme.palette(theme.current_theme()))


def _spans(view, r):
    """الخلايا الممتدّة على أكثر من عمود في المنطقة المرسومة: (من، إلى، يسار،
    يمين) مرتّبةً من أعلى — وجدولٌ لم يمدّ خليةً لا يُسأل عن صفوفه."""
    if not getattr(view, "_kit_spans", False) or view.model() is None:
        return []
    a, b = view.rowAt(r.top()), view.rowAt(r.bottom())
    a = max(0, a)
    if b < 0:
        b = view.model().rowCount() - 1
    out = []
    for row in range(a, b + 1):
        c = 0
        while c < view.model().columnCount():
            n = view.columnSpan(row, c)
            if n > 1:
                q = view.visualRect(view.model().index(row, c))
                out.append((q.top(), q.bottom() + 1, q.left(), q.right()))
            c += max(1, n)
    return out


# ══════════ برواز النافذة والنوافذ التي تُفتح ══════════
class Frame(QtWidgets.QWidget):
    """بروازٌ فوق حافة صاحبه: لا يأخذ نقرةً، ولا يغطّي غير الحافة
    (`setMask`) — فلا يُعاد رسمه مع ما يتحرّك داخله."""

    def __init__(self, host, band, crest=False):
        super().__init__(host)
        self.band, self.crest = band, crest
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setObjectName("artFrame")
        host.installEventFilter(self)
        self.fit()

    def eventFilter(self, obj, e):
        if e.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.fit()
        return False

    def _crest_rect(self):
        """التاج يتوسّط الحافة العليا وينزل قليلاً داخلها."""
        w = min(self.band * 7.8, self.width() * .32)
        h = w * 128.0 / 550.0
        return QtCore.QRectF((self.width() - w) / 2.0,
                             max(0.0, self.band * .62 - h * .60), w, h)

    def fit(self):
        host = self.parentWidget()
        if host is None:
            return
        self.setGeometry(host.rect())
        b = self.band
        ring = QtGui.QRegion(self.rect()) - QtGui.QRegion(
            self.rect().adjusted(b, b, -b, -b))
        if self.crest:
            ring += QtGui.QRegion(self._crest_rect().toAlignedRect())
        self.setMask(ring)
        self.raise_()

    def paintEvent(self, _e):
        dpr = self.devicePixelRatioF()
        px = _pix(("mpx", self.band, dpr), lambda: mould(self.band, dpr))
        if px is None:
            return
        w, h = self.width(), self.height()
        n = px.width()
        c = min(int(round(SLICE * self.band * dpr)), n // 2 - 1)
        k = min(c / dpr, w / 2.0, h / 2.0)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        R = QtCore.QRectF
        mid = n - 2 * c
        for dst, src in (
                (R(k, 0, w - 2 * k, k), R(c, 0, mid, c)),
                (R(k, h - k, w - 2 * k, k), R(c, n - c, mid, c)),
                (R(0, k, k, h - 2 * k), R(0, c, c, mid)),
                (R(w - k, k, k, h - 2 * k), R(n - c, c, c, mid)),
                (R(0, 0, k, k), R(0, 0, c, c)),
                (R(w - k, 0, k, k), R(n - c, 0, c, c)),
                (R(0, h - k, k, k), R(0, n - c, c, c)),
                (R(w - k, h - k, k, k), R(n - c, n - c, c, c))):
            p.drawPixmap(dst, px, src)
        if self.crest:
            r = self._crest_rect()
            top = _pix(("crest", round(r.width(), 1), dpr), lambda: _scaled(
                _asset("crest"), r.width() * dpr, r.height() * dpr))
            if top is not None:
                p.drawPixmap(r, top, R(top.rect()))
        p.end()


def _strip_frame(w):
    f = getattr(w, "_art_frame", None)
    if f is not None:
        w._art_frame = None
        f.parentWidget().removeEventFilter(f)
        f.hide()
        f.deleteLater()


def dress_window(win, want):
    """برواز النافذة الرئيسية — أو نزعه وإعادة هامشها كما كان."""
    have = getattr(win, "_art_frame", None)
    if not want or _asset("mould") is None:
        if have is not None:
            _strip_frame(win)
            win.setContentsMargins(0, 0, 0, 0)
        return
    if have is None:
        band = WINDOW_SMALL if _short(win) else WINDOW
        win._art_frame = Frame(win, band, crest=True)
        win.setContentsMargins(band, band, band, band)
        win._art_frame.show()


def _short(w):
    try:
        return w.screen().availableGeometry().height() < 860
    except Exception:                            # noqa: BLE001
        return False


def _on_dialog(d):
    """كل نافذةٍ تُفتح: بروازها في هامشها — وما ضاق هامشه يُوسَّع قليلاً."""
    has = getattr(d, "_art_frame", None)
    if not _ON[0]:
        if has is not None:
            _strip_frame(d)
            _widen(d, -d.__dict__.pop("_art_need", 0))
        return
    if has is not None or d.property("noArtFrame"):
        return
    card = getattr(d, "widget", None)
    if isinstance(card, QtWidgets.QFrame) \
            and card.objectName() == "centerWidget":
        d._art_frame = Frame(card, DIALOG)       # رسائل البرنامج: بطاقتها
        d._art_frame.show()
        return
    if not d.isWindow():
        return
    if d.testAttribute(QtCore.Qt.WA_TranslucentBackground) \
            or d.windowFlags() & QtCore.Qt.FramelessWindowHint:
        return
    lay = d.layout()
    m = lay.contentsMargins() if lay is not None else QtCore.QMargins()
    need = max(0, DIALOG + 7 - min(m.left(), m.top(), m.right(), m.bottom()))
    d._art_frame = Frame(d, DIALOG)
    d._art_need = need
    _widen(d, need)
    d._art_frame.show()


def _widen(d, by):
    """هامشٌ للبرواز حول المحتوى — والنافذة تكبر به (أو تعود) فلا يضيق."""
    if not by:
        return
    m = max(0, by)
    d.setContentsMargins(m, m, m, m)
    if d.isMaximized() or d.isFullScreen():
        return                                   # تملأ الشاشة: لا تُمسّ
    size = d.size() + QtCore.QSize(2 * by, 2 * by)
    if d.minimumSize() == d.maximumSize():
        d.setFixedSize(size)
        return
    try:                                         # ولا تخرج عن الشاشة
        room = d.screen().availableGeometry().size()
        size = size.boundedTo(room.expandedTo(d.size()))
    except Exception:                            # noqa: BLE001
        pass
    d.resize(size)


def install(app):
    """يُسجَّل مرةً: كل نافذةٍ تُفتح تمرّ بـ`_on_dialog`."""
    from ui.widgets import show_hooks
    show_hooks.register(app, (QtWidgets.QDialog,), _on_dialog)
