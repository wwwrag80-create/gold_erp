# -*- coding: utf-8 -*-
"""صورة الموديل — مشتركةٌ بين الشاشات (4.93).

`ModelPic`: الصورة مصغّرةً بجانب رقم الموديل في سطر الإدخال (التوريد ·
المبيعات والمرتجع) — ونقرةٌ تكبّرها. و`thumb`: مصغّرةٌ للجداول والنوافذ
تُقرأ من القرص مرةً وتُحفظ في الذاكرة.
"""
import os

from PyQt5 import QtCore, QtGui, QtWidgets

from models import models_catalog as mc

# ══ مصغّرات الصور — تُقرأ مصغّرةً من القرص مرةً وتُحفظ في الذاكرة ══
_THUMBS = {}
_MAX_THUMBS = 800


def thumb(model, size=110):
    """صورة الموديل مصغّرة (QPixmap) — أو None إن لم تكن له صورة."""
    p = mc.image_path(model)
    if p is None:
        return None
    try:
        st = os.stat(p)
        key = (str(p), mc.file_stamp(st), st.st_size, int(size))
    except OSError:
        return None
    pm = _THUMBS.get(key)
    if pm is not None:
        return pm
    r = QtGui.QImageReader(str(p))
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid() and sz.width() > 0:
        # تُفكّ الصورة بمقاسها المصغّر مباشرةً — أسرع بكثير من فكّها
        # كاملةً ثم تصغيرها، والدليل قد يحوي مئات الصور
        r.setScaledSize(sz.scaled(size * 2, size * 2,
                                  QtCore.Qt.KeepAspectRatio))
    img = r.read()
    if img.isNull():
        return None
    pm = QtGui.QPixmap.fromImage(img)
    _THUMBS[key] = pm
    if len(_THUMBS) > _MAX_THUMBS:
        _THUMBS.pop(next(iter(_THUMBS)))
    return pm


def thumb_file(path, size=110):
    """مصغّرة صورةٍ من ملفٍّ بعينه (صورة سطر الفاتورة — 5.12.52)."""
    try:
        st = os.stat(str(path))
        key = ("file", str(path), st.st_mtime_ns, st.st_size, int(size))
    except OSError:
        return None
    pm = _THUMBS.get(key)
    if pm is not None:
        return pm
    r = QtGui.QImageReader(str(path))
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid() and sz.width() > 0:
        r.setScaledSize(sz.scaled(size * 2, size * 2,
                                  QtCore.Qt.KeepAspectRatio))
    img = r.read()
    if img.isNull():
        return None
    pm = QtGui.QPixmap.fromImage(img)
    _THUMBS[key] = pm
    if len(_THUMBS) > _MAX_THUMBS:
        _THUMBS.pop(next(iter(_THUMBS)))
    return pm


class ModelPic(QtWidgets.QLabel):
    """صورة الموديل مصغّرةً بجانب رقمه في سطر التوريد — ونقرةٌ تكبّرها.

    تُفكّ الصورة بحجمها الصغير مباشرة (`QImageReader.setScaledSize`) لا
    كاملةً ثم تُصغَّر: صورة الهاتف كاملةً عشرات الملايين من النقاط، وفكّها
    مع كل حرفٍ يُكتب يُبطئ الكتابة. ويُحفظ آخر ما عُرض فلا يُعاد فكّه."""

    clicked = QtCore.pyqtSignal()
    W, H = 64, 48

    def __init__(self, parent=None, size=None):
        super().__init__(parent)
        if size:                      # مقاسٌ أصغر لسطرٍ مدمج (المبيعات)
            self.W, self.H = size
        self.setFixedSize(self.W, self.H)
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setObjectName("modelPic")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        # اللون من ورقة البرنامج (`theme.apply`) فيتبع «فنية» (5.12.148)
        self.setStyleSheet("QLabel#modelPic{border-width:1px;"
                           "border-style:solid;border-radius:4px;"
                           "font-size:8pt}")
        self._key = None
        self.show_model("")

    def show_model(self, model_no):
        from models import models_catalog as mc
        no = str(model_no or "").strip()
        p = mc.image_path(no) if no else None
        try:
            key = (str(p), p.stat().st_mtime) if p else ("", no)
        except OSError:
            key = ("", no)
        if key == self._key:
            return
        self._key = key
        if p is None:
            self.setPixmap(QtGui.QPixmap())
            self.setText("لا صورة" if no else "الصورة")
            self.setToolTip(f"لا صورة محفوظة للموديل {no}" if no else
                            "صورة الموديل تظهر هنا حين يُكتب رقمه")
            return
        r = QtGui.QImageReader(str(p))
        r.setAutoTransform(True)
        sz = r.size()
        if sz.isValid() and sz.width() > 0 and sz.height() > 0:
            r.setScaledSize(sz.scaled(self.W * 2, self.H * 2,
                                      QtCore.Qt.KeepAspectRatio))
        img = r.read()
        if img.isNull():
            self.setText("—")
            return
        pix = QtGui.QPixmap.fromImage(img).scaled(
            self.W - 2, self.H - 2, QtCore.Qt.KeepAspectRatio,
            QtCore.Qt.SmoothTransformation)
        self.setText("")
        self.setPixmap(pix)
        self.setToolTip(f"الموديل {no} — انقر لتكبير الصورة")

    def show_file(self, path, tip="صورة هذا السطر — انقر لعرضها"):
        """صورةٌ من ملف بدل صورة الموديل (صورة سطر الفاتورة — 5.12.52)."""
        pm = thumb_file(path, max(self.W, self.H))
        self._key = ("file", str(path))
        if pm is None:
            self.setPixmap(QtGui.QPixmap())
            self.setText("—")
            return
        self.setText("")
        self.setPixmap(pm.scaled(self.W - 2, self.H - 2,
                                 QtCore.Qt.KeepAspectRatio,
                                 QtCore.Qt.SmoothTransformation))
        self.setToolTip(tip)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


def _warm_files(paths):
    """يقرأ ملفات الصور في خيطٍ جانبي — فتجدها الواجهة في ذاكرة النظام ولا
    تنتظر القرص (5.12.113)."""
    import threading

    def work():
        for p in paths:
            try:
                with open(p, "rb") as f:
                    while f.read(1 << 20):
                        pass
            except OSError:
                pass
    if paths:
        threading.Thread(target=work, daemon=True, name="pics-warm").start()


# أطول ما تأخذه دفعة الصور من الواجهة في المرة (ثانية)
PICS_BUDGET = 0.03


# ══ 5.12.9: صور الموديلات في عمودٍ من جدول ══
def fill_table_pics(table, col, models, size=54, batch=40):
    """يضع صورة كل موديلٍ مصغّرةً في عمود `col` من الجدول — بجانب رقمه.

    `models[i]` رقم موديل الصف i (أو "" لصفٍّ بلا صورة كالإجمالي). تُملأ
    على دفعات عبر حلقة الأحداث: مئات الموديلات لا تُجمّد الشاشة، والصفوف
    الأولى (الأعلى مبيعاً) تظهر صورها فوراً. والنقر على الصورة يكبّرها.
    """
    table.setIconSize(QtCore.QSize(size, size))
    vh = table.verticalHeader()
    vh.setMinimumSectionSize(size + 6)
    vh.setDefaultSectionSize(max(vh.defaultSectionSize(), size + 6))
    for r in range(table.rowCount()):
        table.setRowHeight(r, max(table.rowHeight(r), size + 6))
    try:
        table.setColumnWidth(col, size + 18)
    except Exception:
        pass
    gen = object()
    table._pic_gen = gen
    todo = list(enumerate(models))
    try:
        _warm_files([str(p) for p in (
            mc.image_path(str(m)) for m in dict.fromkeys(models)
            if str(m or "").strip()) if p is not None])
    except Exception:
        pass

    def step():
        import time
        if getattr(table, "_pic_gen", None) is not gen:
            return                       # جدولٌ أُعيد ملؤه — دفعةٌ قديمة
        # 5.12.113: بالوقت لا بالعدد — 40 صورةً من قرصٍ بطيء جمّدت 6 ثوانٍ
        t0 = time.perf_counter()
        for n in range(batch):
            if not todo:
                return
            if n and time.perf_counter() - t0 > PICS_BUDGET:
                break
            r, m = todo.pop(0)
            m = str(m or "").strip()
            if not m or m.startswith("—") or r >= table.rowCount():
                continue
            it = table.item(r, col)
            if it is None:
                it = QtWidgets.QTableWidgetItem("")
                table.setItem(r, col, it)
            pm = thumb(m, size)
            if pm is not None:
                it.setIcon(QtGui.QIcon(pm))
                it.setText("")
                it.setToolTip(f"الموديل {m} — انقر لتكبير الصورة")
            else:
                it.setText("—")
                it.setToolTip(f"لا صورة للموديل {m}")
            it.setData(QtCore.Qt.UserRole + 7, m)
        if todo:
            QtCore.QTimer.singleShot(5, step)
    step()

    if not getattr(table, "_pic_click", False):
        table._pic_click = True

        def _clicked(r, c):
            it = table.item(r, c)
            m = it.data(QtCore.Qt.UserRole + 7) if it is not None else None
            if not m or c != getattr(table, "_pic_col", col):
                return
            try:
                from ui.widgets.common import show_model_image
                show_model_image(table.window(), m)
            except Exception:
                pass
        table.cellClicked.connect(_clicked)
    table._pic_col = col


class TopModel(QtWidgets.QFrame):
    """بطاقة «الأعلى مبيعاً»: صورة الموديل كبيرةً بجانب اسمه وأرقامه —
    ونقرة الصورة تكبّرها (5.12.9)."""

    def __init__(self, title="الأعلى مبيعاً — بالصافي", parent=None):
        super().__init__(parent)
        self.setObjectName("topModel")
        self.setStyleSheet("QFrame#topModel{border:1.5px solid #C9A227;"
                           "border-radius:8px}")
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 6)
        self.pic = ModelPic(size=(120, 90))
        self.pic.clicked.connect(self._big)
        v = QtWidgets.QVBoxLayout()
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("cardSub")
        self.name = QtWidgets.QLabel("—")
        f = self.name.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.35)
        self.name.setFont(f)
        self.sub = QtWidgets.QLabel("")
        self.sub.setObjectName("cardSub")
        self.sub.setWordWrap(True)
        v.addWidget(self.title)
        v.addWidget(self.name)
        v.addWidget(self.sub)
        v.addStretch(1)
        h.addWidget(self.pic)
        h.addLayout(v, 1)
        self._model = ""

    def set_model(self, model, sub=""):
        self._model = str(model or "")
        # علامة الاتجاه: رقم الموديل اللاتيني يُحاذى مع النص العربي لا ضدّه
        self.name.setText("\u200f" + (self._model or "—"))
        self.sub.setText(sub)
        self.pic.show_model(self._model if self._model[:1] != "—" else "")

    def _big(self):
        if not self._model:
            return
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self.window(), self._model)
        except Exception:
            pass
