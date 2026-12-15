# -*- coding: utf-8 -*-
"""دليل الموديلات بالصور (5.12.47) — الوجه الثاني لشاشة الدليل.

زرّا «📋 دليل · 🖼 صور» أعلى الشاشة: «صور» يعرض الموديلات بطاقاتٍ (الصورة،
واسم الموديل، و«بالخزنة n · الوزن»، و«التفاصيل — n قطعة») بعددٍ في الصف
يختاره المستخدم (4 · 5 · 6)، وبالمرشّحات نفسها (العرض · الفرز · أحجار فقط ·
البحث · التاريخ). والنقر على بطاقة يفتح الموديل في «الدليل» بأطقمه.

الصور تُجهَّز في خيطٍ جانبي (المصغّرات نفسها التي يجهّزها رابط المدير)
فلا تتجمّد الشاشة ولو كانت مئات الموديلات.
"""
import queue
import threading

from PyQt5 import QtCore, QtGui, QtWidgets

from services import karat_view as kv
from services import numfmt as _nf

COLS = (4, 5, 6)
ROLE = QtCore.Qt.UserRole
TXT_H = 86                       # ارتفاع النصوص تحت الصورة


class _CardDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, grid):
        super().__init__(grid)
        self.grid = grid
        self._scaled = {}

    def sizeHint(self, option, index):
        return self.grid.cell_size()

    def _pix(self, model, w, h):
        src = self.grid.pix.get(model)
        if src is None or src.isNull():
            return None
        key = (model, w, h, src.cacheKey())
        p = self._scaled.get(key)
        if p is None:
            p = src.scaled(w, h, QtCore.Qt.KeepAspectRatio,
                           QtCore.Qt.SmoothTransformation)
            if len(self._scaled) > 600:
                self._scaled.clear()
            self._scaled[key] = p
        return p

    def paint(self, painter, option, index):
        d = index.data(ROLE) or {}
        r = option.rect.adjusted(6, 6, -6, -6)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        hover = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        sel = bool(option.state & QtWidgets.QStyle.State_Selected)
        painter.setPen(QtGui.QPen(QtGui.QColor(
            "#C9A44C" if (hover or sel) else "#E7DDC6"), 1.4))
        painter.setBrush(QtGui.QColor("#FFFFFF"))
        painter.drawRoundedRect(QtCore.QRectF(r), 12, 12)

        img_r = QtCore.QRect(r.left() + 8, r.top() + 8, r.width() - 16,
                             max(20, r.height() - TXT_H - 12))
        p = self._pix(d.get("model"), img_r.width(), img_r.height())
        if p is not None:
            x = img_r.left() + (img_r.width() - p.width()) // 2
            y = img_r.top() + (img_r.height() - p.height()) // 2
            painter.drawPixmap(x, y, p)
        else:
            painter.setPen(QtGui.QColor("#A89C84"))
            txt = ("…" if d.get("model") not in self.grid.pix
                   else "لا صورة")
            painter.drawText(img_r, QtCore.Qt.AlignCenter, txt)

        y0 = r.bottom() - TXT_H + 4
        f = QtGui.QFont(option.font)
        f.setBold(True)
        f.setPointSizeF(max(9.0, f.pointSizeF() + 1.5))
        painter.setFont(f)
        painter.setPen(QtGui.QColor("#3D2B12"))
        painter.drawText(QtCore.QRect(r.left() + 6, y0, r.width() - 12, 24),
                         QtCore.Qt.AlignCenter,
                         f"الموديل {d.get('model', '')}")

        pill = d.get("pill") or ""
        if pill:
            f2 = QtGui.QFont(option.font)
            f2.setPointSizeF(max(8.0, f2.pointSizeF()))
            painter.setFont(f2)
            fm = QtGui.QFontMetrics(f2)
            pw = min(r.width() - 16, fm.horizontalAdvance(pill) + 22)
            pr = QtCore.QRect(r.center().x() - pw // 2, y0 + 27, pw, 22)
            green = d.get("tone") != "out"
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor("#E6F2E8" if green else "#F6ECD9"))
            painter.drawRoundedRect(QtCore.QRectF(pr), 11, 11)
            painter.setPen(QtGui.QColor("#1E6B33" if green else "#8B5E1E"))
            painter.drawText(pr, QtCore.Qt.AlignCenter, pill)

        f3 = QtGui.QFont(option.font)
        f3.setBold(True)
        painter.setFont(f3)
        painter.setPen(QtGui.QColor("#A07A22"))
        painter.drawText(QtCore.QRect(r.left() + 6, y0 + 54, r.width() - 12,
                                      22), QtCore.Qt.AlignCenter,
                         f"◄ التفاصيل — {d.get('n', 0)} قطعة")
        painter.restore()


class ModelsGrid(QtWidgets.QWidget):
    """بطاقات الموديلات بالصور — تُغذّى من شاشة الدليل بالمرشّحات نفسها."""

    model_clicked = QtCore.pyqtSignal(str)

    def __init__(self, parent=None, cols=4, on_cols=None):
        super().__init__(parent)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.cols = cols if cols in COLS else 4
        self._on_cols = on_cols
        self.pix = {}                         # الموديل ← QPixmap (أو فارغة)
        self._q = queue.Queue()
        self._gen = 0

        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        top.addWidget(QtWidgets.QLabel("الصور في الصف:"))
        self._grp = QtWidgets.QButtonGroup(self)
        self.col_btns = {}
        for n in COLS:
            b = QtWidgets.QPushButton(str(n))
            b.setCheckable(True)
            b.setFixedWidth(44)
            b.setObjectName("segBtn")
            b.setChecked(n == self.cols)
            self._grp.addButton(b, n)
            self.col_btns[n] = b
            top.addWidget(b)
        self._grp.buttonClicked.connect(
            lambda b: self.set_cols(self._grp.id(b)))
        top.addStretch(1)
        self.count_lbl = QtWidgets.QLabel("")
        self.count_lbl.setObjectName("cardSub")
        top.addWidget(self.count_lbl)

        self.view = QtWidgets.QListWidget()
        self.view.setViewMode(QtWidgets.QListView.IconMode)
        self.view.setResizeMode(QtWidgets.QListView.Adjust)
        self.view.setMovement(QtWidgets.QListView.Static)
        self.view.setWrapping(True)
        self.view.setUniformItemSizes(True)
        self.view.setSpacing(0)
        self.view.setMouseTracking(True)
        self.view.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.view.setVerticalScrollMode(
            QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.view.verticalScrollBar().setSingleStep(24)
        self.view.setItemDelegate(_CardDelegate(self))
        self.view.setStyleSheet("QListWidget { background: #F7F3EA;"
                                " border: none; }")
        self.view.itemClicked.connect(
            lambda it: self.model_clicked.emit(str(
                (it.data(ROLE) or {}).get("model", ""))))

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addLayout(top)
        lay.addWidget(self.view, 1)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._drain)

    # ── المقاسات ──
    def cell_size(self):
        vw = max(200, self.view.viewport().width() - 4)
        w = max(140, vw // self.cols)
        h = int((w - 16) * 0.78) + TXT_H + 20
        return QtCore.QSize(w, h)

    def _relayout(self):
        self.view.setGridSize(self.cell_size())
        self.view.doItemsLayout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QtCore.QTimer.singleShot(0, self._relayout)

    def showEvent(self, e):
        super().showEvent(e)
        QtCore.QTimer.singleShot(0, self._relayout)

    def set_cols(self, n):
        if n not in COLS:
            return
        self.cols = n
        for k, b in self.col_btns.items():
            b.setChecked(k == n)
        self._relayout()
        if self._on_cols:
            try:
                self._on_cols(n)
            except Exception:
                pass

    # ── البيانات ──
    def set_items(self, items):
        """items: [{"model", "pill", "tone", "n"}] بالترتيب المعروض."""
        self.view.setUpdatesEnabled(False)
        try:
            self.view.clear()
            for d in items:
                it = QtWidgets.QListWidgetItem()
                it.setData(ROLE, d)
                it.setToolTip(f"الموديل {d['model']} — انقر للتفاصيل")
                self.view.addItem(it)
        finally:
            self.view.setUpdatesEnabled(True)
        self.count_lbl.setText(f"{len(items)} موديل")
        self._relayout()
        self._load([d["model"] for d in items])

    def set_filter(self, keep):
        """يُخفي البطاقات غير المطابقة لبحث الدليل (None = الكل)."""
        n = 0
        for i in range(self.view.count()):
            it = self.view.item(i)
            m = str((it.data(ROLE) or {}).get("model", ""))
            hide = keep is not None and m not in keep
            it.setHidden(hide)
            n += 0 if hide else 1
        self.count_lbl.setText(f"{n} موديل")

    def models(self, visible_only=True):
        out = []
        for i in range(self.view.count()):
            it = self.view.item(i)
            if visible_only and it.isHidden():
                continue
            out.append(str((it.data(ROLE) or {}).get("model", "")))
        return out

    # ── الصور في الخلفية ──
    def _load(self, models):
        self._gen += 1
        gen = self._gen
        todo = [m for m in models if m not in self.pix]
        if not todo:
            return

        def work():
            from models import models_catalog as mc
            for m in todo:
                if gen != self._gen:
                    return
                data = b""
                try:
                    p = mc.image_path(m)
                    if p is not None:
                        from services import models_web
                        data, _ct = models_web.thumb(str(p), models_web.THUMB_W)
                except Exception:
                    data = b""
                self._q.put((gen, m, data))

        threading.Thread(target=work, name="models-grid-img",
                         daemon=True).start()
        self._timer.start()

    def _drain(self):
        got = 0
        try:
            while got < 24:
                gen, m, data = self._q.get_nowait()
                got += 1
                pm = QtGui.QPixmap()
                if data:
                    pm.loadFromData(data)
                self.pix[m] = pm
        except queue.Empty:
            pass
        if got:
            self.view.viewport().update()
        elif self._q.empty() and not any(
                t.name == "models-grid-img" and t.is_alive()
                for t in threading.enumerate()):
            self._timer.stop()

    def forget(self, model=None):
        """صورةٌ تغيّرت: تُقرأ ثانيةً عند العرض التالي."""
        if model is None:
            self.pix.clear()
        else:
            self.pix.pop(model, None)


def card(model, mode, in_n, in_w, out_n, out_w):
    """نص البطاقة بحسب «العرض»: المتاح · طرف المناديب · الكل."""
    if mode == "in_stock":
        return {"model": model, "tone": "in", "n": in_n,
                "pill": f"بالخزنة {in_n} · {_nf.f2(kv.g(in_w))}"}
    if mode == "sold":
        return {"model": model, "tone": "out", "n": out_n,
                "pill": f"عند المناديب {out_n} · {_nf.f2(kv.g(out_w))}"}
    return {"model": model, "tone": "in" if in_n else "out",
            "n": in_n + out_n,
            "pill": f"بالخزنة {in_n} · عند المناديب {out_n}"}
