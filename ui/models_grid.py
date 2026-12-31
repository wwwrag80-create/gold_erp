# -*- coding: utf-8 -*-
"""دليل الموديلات بالصور (5.12.47) — الوجه الثاني لشاشة الدليل.

زرّا «📋 دليل · 🖼 صور» أعلى الشاشة: «صور» يعرض الموديلات بطاقاتٍ (الصورة،
واسم الموديل، و«بالخزنة n · الوزن»، و«التفاصيل — n قطعة») بعددٍ في الصف
يختاره المستخدم (4 · 5 · 6)، وبالمرشّحات نفسها (العرض · الفرز · أحجار فقط ·
البحث · التاريخ). وتفاصيل الموديل تُفتح بنقرةٍ واحدة على زرّ «التفاصيل»
في البطاقة، أو بنقرتين على الصورة (5.12.50) — والنقرة الواحدة على الصورة
تحدّدها فقط فلا تُفتح نافذةٌ بلمسةٍ عابرة.

الصور تُجهَّز في خيطٍ جانبي (المصغّرات نفسها التي يجهّزها رابط المدير)
فلا تتجمّد الشاشة ولو كانت مئات الموديلات.
"""
import os
import queue
import threading

from PyQt5 import QtCore, QtGui, QtWidgets

from services import karat_view as kv
from services import numfmt as _nf
from ui import theme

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

    @staticmethod
    def details_rect(rect, font, n):
        """مستطيل زرّ «التفاصيل» داخل البطاقة — للرسم وللنقر معاً."""
        r = rect.adjusted(6, 6, -6, -6)
        y0 = r.bottom() - TXT_H + 4
        f = QtGui.QFont(font)
        f.setBold(True)
        txt = f"📋 التفاصيل — {n} قطعة"
        w = min(r.width() - 16,
                QtGui.QFontMetrics(f).horizontalAdvance(txt) + 30)
        return QtCore.QRect(r.center().x() - w // 2, y0 + 53, w, 26), txt, f

    def editorEvent(self, event, model, option, index):
        # نقرةٌ واحدة على زرّ «التفاصيل» تفتح نافذة الموديل
        if (event.type() == QtCore.QEvent.MouseButtonRelease
                and event.button() == QtCore.Qt.LeftButton):
            d = index.data(ROLE) or {}
            br, _t, _f = self.details_rect(option.rect, option.font,
                                           d.get("n", 0))
            if br.contains(event.pos()):
                QtCore.QTimer.singleShot(
                    0, lambda m=str(d.get("model", "")):
                    self.grid.model_clicked.emit(m))
                return True
        return super().editorEvent(event, model, option, index)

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
            "#C9A44C" if (hover or sel) else
            "#FFFFFF" if theme.clear() else "#E7DDC6"), 1.4))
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
            # 5.12.52: البطاقة بلا صورة تدلّ على طريق إضافتها
            txt = ("…" if d.get("model") not in self.grid.pix
                   else "لا صورة\n(الزر الأيمن: ➕ إضافة)")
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
            painter.setBrush(QtGui.QColor(
                "#E6F2E8" if green else
                "#FFF7E0" if theme.clear() else "#F6ECD9"))
            painter.drawRoundedRect(QtCore.QRectF(pr), 11, 11)
            painter.setPen(QtGui.QColor("#1E6B33" if green else "#8B5E1E"))
            painter.drawText(pr, QtCore.Qt.AlignCenter, pill)

        # زرّ «التفاصيل»: يُنقر مرةً واحدة — ويمتلئ ذهباً حين تمرّ عليه
        br, txt, f3 = self.details_rect(option.rect, option.font,
                                        d.get("n", 0))
        on_btn = hover and self.grid.hover_pos is not None and \
            br.contains(self.grid.hover_pos)
        painter.setFont(f3)
        painter.setPen(QtGui.QPen(QtGui.QColor("#C9A44C"), 1.2))
        painter.setBrush(QtGui.QColor("#B8892B" if on_btn else
                                      "#FBF3DF" if hover else "#FFFFFF"))
        painter.drawRoundedRect(QtCore.QRectF(br), 13, 13)
        painter.setPen(QtGui.QColor("#FFFFFF" if on_btn else "#8B5E1E"))
        painter.drawText(br, QtCore.Qt.AlignCenter, txt)
        painter.restore()


class ModelsGrid(QtWidgets.QWidget):
    """بطاقات الموديلات بالصور — تُغذّى من شاشة الدليل بالمرشّحات نفسها."""

    model_clicked = QtCore.pyqtSignal(str)
    # 5.12.52: الزر الأيمن على بطاقة — قائمة الصورة نفسها التي في الدليل
    model_menu = QtCore.pyqtSignal(str, QtCore.QPoint)

    def __init__(self, parent=None, cols=4, on_cols=None):
        super().__init__(parent)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.cols = cols if cols in COLS else 4
        self._on_cols = on_cols
        self.pix = {}                         # الموديل ← QPixmap (أو فارغة)
        # 5.12.52: بصمة ملف الصورة لكل موديل — تغيّرت (أُضيفت صورة من
        # الدليل أو استُبدلت أو حُذفت) ⇒ تُقرأ ثانيةً. كانت «لا صورة»
        # تُحفظ مرةً فلا تظهر الصورة المضافة حتى يُعاد فتح البرنامج
        self._stamps = {}
        self._q = queue.Queue()
        self._gen = 0

        # 5.12.50: «الصور في الصف» وعدّها عنصرٌ مستقل (`top_bar`) — تضعه
        # الشاشة في صفّ مرشّحاتها فلا يأكل سطراً من الصور
        self.top_bar = QtWidgets.QWidget()
        top = QtWidgets.QHBoxLayout(self.top_bar)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)
        top.addWidget(QtWidgets.QLabel("الصور في الصف:"))
        self._grp = QtWidgets.QButtonGroup(self)
        self.col_btns = {}
        for n in COLS:
            b = QtWidgets.QPushButton(str(n))
            b.setCheckable(True)
            b.setFixedWidth(40)
            b.setObjectName("segBtn")
            b.setChecked(n == self.cols)
            self._grp.addButton(b, n)
            self.col_btns[n] = b
            top.addWidget(b)
        self._grp.buttonClicked.connect(
            lambda b: self.set_cols(self._grp.id(b)))
        top.addSpacing(6)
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
        self.dress()
        # نقرتان على البطاقة تفتحان تفاصيلها؛ والواحدة على زرّ «التفاصيل»
        # (`_CardDelegate.editorEvent`) — النقرة الواحدة على الصورة تحدّدها
        self.view.itemDoubleClicked.connect(
            lambda it: self.model_clicked.emit(str(
                (it.data(ROLE) or {}).get("model", ""))))
        self.hover_pos = None
        self.view.viewport().installEventFilter(self)
        self.view.setToolTip("انقر «📋 التفاصيل» أو انقر الصورة نقرتين"
                             " لعرض تفاصيل الموديل — والزر الأيمن لإضافة"
                             " صورته أو تغييرها")
        self.view.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._ctx)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(self.top_bar)
        lay.addWidget(self.view, 1)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._drain)

    def dress(self):
        """أرضية المعرض: بيضاء مع «فنية» وعاجية كما كانت مع «عادية»."""
        ground = theme.CLEAR["bg"] if theme.clear() else "#F7F3EA"
        if ground != getattr(self, "_ground", None):
            self._ground = ground
            self.view.setStyleSheet("QListWidget { background: %s;"
                                    " border: none; }" % ground)

    def eventFilter(self, obj, ev):
        """مؤشّر اليد فوق زرّ «التفاصيل»، والزرّ يمتلئ حين تمرّ عليه."""
        t = ev.type()
        if obj is self.view.viewport() and t in (QtCore.QEvent.MouseMove,
                                                 QtCore.QEvent.Leave):
            pos = ev.pos() if t == QtCore.QEvent.MouseMove else None
            prev, self.hover_pos = self.hover_pos, pos
            on = False
            if pos is not None:
                idx = self.view.indexAt(pos)
                if idx.isValid():
                    d = idx.data(ROLE) or {}
                    br, _t, _f = _CardDelegate.details_rect(
                        self.view.visualRect(idx), self.view.font(),
                        d.get("n", 0))
                    on = br.contains(pos)
            obj.setCursor(QtCore.Qt.PointingHandCursor if on
                          else QtCore.Qt.ArrowCursor)
            if (prev is None) != (pos is None) or on != getattr(
                    self, "_on_btn", False):
                self._on_btn = on
                obj.update()
        return super().eventFilter(obj, ev)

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
        self.dress()
        self.view.setUpdatesEnabled(False)
        try:
            self.view.clear()
            for d in items:
                it = QtWidgets.QListWidgetItem()
                it.setData(ROLE, d)
                it.setToolTip(f"الموديل {d['model']} — نقرتان للتفاصيل ·"
                             " الزر الأيمن: إضافة الصورة أو تغييرها")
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

    def _ctx(self, pos):
        it = self.view.itemAt(pos)
        if it is None:
            return
        m = str((it.data(ROLE) or {}).get("model", ""))
        if m:
            self.model_menu.emit(m, self.view.viewport().mapToGlobal(pos))

    # ── الصور في الخلفية ──
    @staticmethod
    def _stamp(m):
        """بصمة ملف صورة الموديل الآن — أو None إن لم تكن له صورة."""
        from models import models_catalog as mc
        try:
            p = mc.image_path(m)
            if p is None:
                return None
            st = os.stat(p)
            return (str(p), st.st_mtime_ns, st.st_size)
        except (OSError, Exception):             # noqa: BLE001
            return None

    def _load(self, models):
        self._gen += 1
        gen = self._gen
        todo = []
        for m in models:
            st = self._stamp(m)
            if m in self.pix and self._stamps.get(m, "∅") == st:
                continue
            self._stamps[m] = st
            todo.append(m)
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
            self._stamps.clear()
        else:
            self.pix.pop(model, None)
            self._stamps.pop(model, None)

    def reload_images(self):
        """يقرأ ما تغيّرت صورته من البطاقات المعروضة (بلا إعادة بنائها)."""
        self._load(self.models(visible_only=False))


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


class ModelDetailsDialog(QtWidgets.QDialog):
    """تفاصيل الموديل فوق وجه الصور (5.12.48) — بلا مغادرة الصور:
    صورةٌ كبيرة، وما بالخزنة وما عند المناديب، وجدول أرقام الباركود كما في
    «العرض» الحالي. النقر المزدوج على رقمٍ يفتحه في «حركة الطقم»."""

    def __init__(self, parent, model, in_rows, out_rows, on_guide=None,
                 on_wo=None, on_add_image=None):
        super().__init__(parent)
        self.model = str(model)
        self.on_guide = on_guide
        self.on_wo = on_wo
        self.on_add_image = on_add_image
        self.setWindowTitle(f"الموديل {self.model}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(980, 600)
        self.setStyleSheet(
            "QDialog { background: %s; }" % (
                theme.CLEAR["surface"] if theme.clear() else "#F7F3EA") +
            "QLabel#mdTitle { font-size: 20px; font-weight: 800;"
            " color: #3D2B12; }"
            "QLabel#mdIn { background: #E6F2E8; color: #1E6B33;"
            " border-radius: 12px; padding: 4px 14px; font-weight: bold; }"
            "QLabel#mdOut { background: #F6ECD9; color: #8B5E1E;"
            " border-radius: 12px; padding: 4px 14px; font-weight: bold; }"
            "QFrame#mdImg { background: #FFFFFF; border: 1px solid #E7DDC6;"
            " border-radius: 12px; }")
        in_rows, out_rows = list(in_rows or []), list(out_rows or [])

        title = QtWidgets.QLabel(f"الموديل {self.model}")
        title.setObjectName("mdTitle")
        in_w = round(sum(float(r.get("reg") or 0) for r in in_rows), 2)
        out_w = round(sum(float(r.get("reg") or 0) for r in out_rows), 2)
        pill_in = QtWidgets.QLabel(
            f"بالخزنة {len(in_rows)} · {_nf.f2(kv.g(in_w))} {kv.unit()}")
        pill_in.setObjectName("mdIn")
        pill_out = QtWidgets.QLabel(
            f"عند المناديب {len(out_rows)} · {_nf.f2(kv.g(out_w))} {kv.unit()}")
        pill_out.setObjectName("mdOut")
        head = QtWidgets.QHBoxLayout()
        head.addWidget(title)
        head.addSpacing(10)
        head.addWidget(pill_in)
        head.addWidget(pill_out)
        head.addStretch(1)

        # الصورة — تُقرأ بحجم العرض (لا تجمّد)
        box = QtWidgets.QFrame()
        box.setObjectName("mdImg")
        bl = QtWidgets.QVBoxLayout(box)
        self.img = QtWidgets.QLabel("لا صورة لهذا الموديل")
        self.img.setAlignment(QtCore.Qt.AlignCenter)
        self.img.setMinimumSize(360, 320)
        bl.addWidget(self.img, 1)
        self._load_image()

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["الباركود", f"الوزن المقيد ({kv.unit()})", "المكان",
             "التاريخ"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        green, amber = QtGui.QColor("#1E6B33"), QtGui.QColor("#8B5E1E")
        rows = ([(r, True) for r in in_rows] + [(r, False) for r in out_rows])
        self.table.setRowCount(len(rows))
        for i, (r, safe) in enumerate(rows):
            h = str(r.get("holder") or "").strip()
            where = "بالخزنة" if safe else (h if h not in ("", "—")
                                            else "عند المناديب")
            if r.get("year"):         # 5.12.88: من سنةٍ سابقة لم تدخل هذه
                where += f" · سنة {r['year']}"
            vals = [str(r.get("wo") or ""), _nf.f2(kv.g(r.get("reg") or 0)),
                    where, str(r.get("date") or "")]
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                if c == 2:
                    it.setForeground(green if safe else amber)
                self.table.setItem(i, c, it)
        self.table.cellDoubleClicked.connect(self._open_wo)
        if not rows:
            self.table.setRowCount(1)
            self.table.setSpan(0, 0, 1, 4)
            self.table.setItem(0, 0, QtWidgets.QTableWidgetItem(
                "لا أرقام باركود في «العرض» الحالي"))
        tip = QtWidgets.QLabel("انقر مرتين على باركود لفتحه في «حركة الطقم»")
        tip.setObjectName("cardSub")

        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.table, 1)
        right.addWidget(tip)
        body = QtWidgets.QHBoxLayout()
        body.addWidget(box, 5)
        body.addLayout(right, 6)

        btns = QtWidgets.QHBoxLayout()
        self.btn_zoom = QtWidgets.QPushButton("🔍 تكبير الصورة")
        self.btn_zoom.clicked.connect(self._zoom)
        self.btn_guide = QtWidgets.QPushButton("📋 فتح في الدليل")
        self.btn_guide.clicked.connect(self._guide)
        self.btn_zoom.setEnabled(getattr(self, "btn_zoom_enabled", True))
        # 5.12.52: إضافة الصورة من وضع الصور — كما في الدليل
        self.btn_add_img = QtWidgets.QPushButton(
            "🖼 تغيير الصورة" if getattr(self, "btn_zoom_enabled", True)
            else "➕ إضافة صورة", self)        # 5.12.111: بأبٍ قبل إظهاره — بلا أبٍ يومض نافذةً مستقلة (ويندوز)
        self.btn_add_img.clicked.connect(self._add_image)
        self.btn_add_img.setVisible(self.on_add_image is not None)
        close = QtWidgets.QPushButton("إغلاق")
        close.clicked.connect(self.accept)
        btns.addWidget(self.btn_add_img)
        btns.addWidget(self.btn_zoom)
        btns.addWidget(self.btn_guide)
        btns.addStretch(1)
        btns.addWidget(close)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(head)
        lay.addLayout(body, 1)
        lay.addLayout(btns)

    def _load_image(self):
        try:
            from models import models_catalog as mc
            p = mc.image_path(self.model)
        except Exception:
            p = None
        if p is None:
            self.btn_zoom_enabled = False
            return
        rd = QtGui.QImageReader(str(p))
        rd.setAutoTransform(True)
        sz = rd.size()
        if sz.isValid() and (sz.width() > 520 or sz.height() > 460):
            rd.setScaledSize(sz.scaled(520, 460, QtCore.Qt.KeepAspectRatio))
        img = rd.read()
        if not img.isNull():
            self.img.setPixmap(QtGui.QPixmap.fromImage(img))
            self.img.setText("")

    def _add_image(self):
        if not self.on_add_image:
            return
        if self.on_add_image(self.model):
            self.btn_zoom_enabled = True
            self._load_image()
            self.btn_zoom.setEnabled(True)
            self.btn_add_img.setText("🖼 تغيير الصورة")

    def _zoom(self):
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self, self.model)
        except Exception as e:                       # noqa: BLE001
            QtWidgets.QMessageBox.information(self, "الصورة", str(e))

    def _guide(self):
        self.accept()
        if self.on_guide:
            self.on_guide(self.model)

    def _open_wo(self, row, _col=0):
        it = self.table.item(row, 0)
        wo = it.text().strip() if it is not None else ""
        if not wo or not self.on_wo:
            return
        self.accept()
        self.on_wo(wo)
