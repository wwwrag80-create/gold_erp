# -*- coding: utf-8 -*-
"""شاشة دليل الموديلات.

شجرة كدليل الحسابات: كل موديل جذر يتفرّع منه فرعان —

    ◄ الموديل 55                    3 أطقم · 75.00 جم
        ├─ المبيعات                 1 طقم · 20.00 جم
        │    └─ A1 — أبو مالك
        └─ الموجود                  2 طقم · 55.00 جم
             └─ A2 · A3

**الطبيعة المحاسبية**: رقم الموديل تصنيف **وصفي** لا مالي — لا يُنشأ
له حساب ولا يدخل في أي قيد. لكنه يجيب سؤالاً إدارياً: أين ذهبت قطع
هذا التصميم وكم بقي منه.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit, theme

from database.database import data_token, db
from services import karat_view as kv
from models import models_catalog as mc
from ui.widgets.common import ask, date_edit, dstr, err, info
from services import numfmt as _nf
from ui.widgets.common import live_search, load_pref, save_pref
from ui.models_grid import card as _mg_card

HEADERS = ["الموديل / الباركود", "العدد", "الوزن المقيد",
           "الجهة / التاريخ"]
# في وضع «الوارد بتاريخ» يتغيّر معنى العمود الأخير: لا تاريخَ بيعٍ
# بل مكانُ القطعة اليوم ويومُ ورودها.
HEADERS_IN = ["الموديل / الباركود", "العدد", "الوزن المقيد",
              "مع من الآن  ·  تاريخ الوارد"]


class SummaryPanel(QtWidgets.QFrame):
    """لوحة الملخص الثابتة أسفل شاشة الموديلات (5.9): بارزةٌ بخطٍّ واضح.

    كانت سطراً نصياً واحداً يضيع تحت الجدول؛ صارت بطاقاتٍ في لوحةٍ ثابتة
    لا تتحرك مع الجدول — لكل رقمٍ بطاقته: عنوانٌ صغير فوق رقمٍ كبير عريض.
    والنص يُعطى كما كان (`setText`) فيُقسَّم عند «|» إلى بطاقات، وكلُّ
    قسمٍ عند أول «:» إلى عنوانه وقيمته — فلا يتغيّر من يكتب الملخص.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("modelsSummary")
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Fixed)
        self._text = ""
        self._lay = QtWidgets.QHBoxLayout(self)
        # 5.12.50: أصغر قليلاً — المساحة للصور (كان ~90 بكسلاً)
        self._lay.setContentsMargins(8, 4, 8, 4)
        self._lay.setSpacing(8)

    def text(self):
        return self._text

    @staticmethod
    def _parts(txt):
        out = []
        for part in [x.strip() for x in str(txt).split("|") if x.strip()]:
            if ":" in part:
                lab, val = part.split(":", 1)
                out.append((lab.strip(), val.strip()))
            else:
                bits = part.split(" ", 1)
                if len(bits) == 2 and bits[0].replace(",", "").isdigit():
                    lab = {"موديل": "الموديلات"}.get(bits[1].strip(),
                                                    bits[1].strip())
                    out.append((lab, bits[0]))                  # «120 موديل»
                else:
                    out.append(("", part))
        return out

    def setText(self, txt):
        self._text = str(txt or "")
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w:
                # تُخفى فوراً: deleteLater وحده يتركها ظاهرةً تحت الجديدة
                # لحظةً (بطاقةٌ قديمة تتداخل مع البطاقات — 5.12.47)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        try:
            p = theme.palette(theme.current_theme())
        except Exception:
            p = {}
        bg, edge = p.get("sumBg", "#FDF3E2"), p.get("sumEdge", "#E6C68A")
        ink, sub = p.get("sumInk", "#5A3806"), p.get("muted", "#4A443A")
        card = p.get("surface", "#FFFFFF")
        if theme.clear():
            edge = "transparent"         # «فنية» بلا إطارات (5.12.148)
        self.setStyleSheet(
            f"QFrame#modelsSummary {{ background: {bg}; border: 2px solid {edge};"
            f" border-radius: 10px; }}"
            f"QFrame#sumCard {{ background: {card}; border: 1px solid {edge};"
            f" border-radius: 8px; }}"
            f"QLabel#sumLab {{ color: {sub}; font-size: 12px; font-weight: bold;"
            f" background: transparent; border: none; }}"
            f"QLabel#sumVal {{ color: {ink}; font-size: 17px; font-weight: 800;"
            f" background: transparent; border: none; }}")
        parts = self._parts(self._text)
        for lab, val in parts:
            c = QtWidgets.QFrame()
            c.setObjectName("sumCard")
            v = QtWidgets.QVBoxLayout(c)
            v.setContentsMargins(10, 2, 10, 3)
            v.setSpacing(0)
            if lab:
                lb = QtWidgets.QLabel(lab)
                lb.setObjectName("sumLab")
                lb.setAlignment(QtCore.Qt.AlignCenter)
                v.addWidget(lb)
            vl = QtWidgets.QLabel(val)
            vl.setObjectName("sumVal")
            vl.setAlignment(QtCore.Qt.AlignCenter)
            vl.setWordWrap(not lab)
            v.addWidget(vl)
            self._lay.addWidget(c, 1)
        self.setToolTip(self._text)


class ModelsScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self._fp = None               # (اختيارات العرض، بصمة القاعدة)
        self._shown = None            # بصمة ما هو معروضٌ الآن
        self._days_loaded = False
        self._sync = False          # يمنع ارتداد الإشارات بين التاريخ والقائمة

        self.search = kit.LineEdit()
        self.search.setPlaceholderText("ابحث برقم الموديل أو الباركود أو اسم الجهة…")
        self.search.setToolTip("بحث برقم الموديل أو الباركود أو اسم الجهة")
        # 4.67: يتّسع ويضيق مع الشاشة — لا يفرض عرضاً يمدّها
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(340)
        self.search.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                  QtWidgets.QSizePolicy.Fixed)
        live_search(self.search, self.apply_filter)

        # مرشّح العرض: يحدّد أي الفروع تُعرض
        self.view_mode = kit.ComboBox()
        self.view_mode.setMaximumWidth(210)
        for lbl, val in (("الكل", "all"),
                         ("المتاح للبيع", "in_stock"),
                         ("طرف المناديب", "sold")):
            self.view_mode.addItem(lbl, val)
        self.view_mode.currentIndexChanged.connect(
            lambda: self.refresh(force=True))

        # الفرز
        self.sort_mode = kit.ComboBox()
        self.sort_mode.setMaximumWidth(180)
        for lbl, val in (("أ ← ي", "az"), ("ي ← أ", "za"),
                         ("الأكثر عدداً", "most"),
                         ("الأقل عدداً", "least"),
                         ("💎 أحجار فقط", "stones"),
                         # 5.12.77: لا طقم فيه أحجار أو أحجار بعد الخصم
                         ("🚫 بدون أحجار", "nostones")):
            self.sort_mode.addItem(lbl, val)
        self.sort_mode.currentIndexChanged.connect(
            lambda: self.refresh(force=True))

        # ── 4.67: شريطٌ مرتّب لا يمدّ الشاشة — أزرارٌ مدموجة ورموز ──
        btn_refresh = self.btn_refresh = kit.PushButton("↻")
        btn_refresh.setToolTip("تحديث")
        btn_refresh.setObjectName("ghost")
        btn_refresh.setFixedWidth(46)
        btn_refresh.clicked.connect(lambda: self.refresh(force=True))
        # طيّ الكل وتوسيع الكل زرٌّ واحد يتبدّل
        btn_fold = self.btn_fold = kit.PushButton("⊞ توسيع الكل")
        btn_fold.setObjectName("ghost")
        btn_fold.setToolTip("توسيع كل الموديلات أو طيّها")
        btn_fold.clicked.connect(self._toggle_fold)
        # الطباعتان في زرٍّ واحد بقائمة
        self.btn_print = QtWidgets.QAction("🖨 طباعة الدليل", self)
        self.btn_print.triggered.connect(self.print_catalog)
        self.btn_photos = QtWidgets.QAction("🖼 طباعة الصور", self)
        self.btn_photos.setToolTip(
            "صور الموديلات بالعدد الذي تختاره في كل صفحة A4 — تحت كل\n"
            "صورة اسم الموديل وكم بالخزنة وكم عند المناديب")
        self.btn_photos.triggered.connect(self.print_photos)
        pmenu = QtWidgets.QMenu(self)
        pmenu.setToolTipsVisible(True)
        pmenu.addAction(self.btn_print)
        pmenu.addAction(self.btn_photos)
        btn_pr = self.btn_print_menu = kit.PushButton("🖨 طباعة")
        btn_pr.setMenu(pmenu)
        # 4.61: الصور بلا خلفية — رمزٌ صغير (4.67): يُستعمل نادراً
        btn_cut = self.btn_cutout = kit.PushButton("🪄")
        btn_cut.setObjectName("ghost")
        btn_cut.setFixedWidth(46)
        btn_cut.setToolTip(
            "🪄 تحسين الصور\n"
            "يحسّن كل صورةٍ لم تُحسَّن بعد: الرسم الممسوح خطٌّ واضحٌ بارز على\n"
            "ورقٍ أبيض ناصع (بلا ظلالٍ ولا بقع)، والصورة الفوتوغرافية بلا\n"
            "خلفية — مقصوصةً على القطعة.\n"
            "والصور الجديدة تُحسَّن تلقائياً عند إضافتها، ولكل صورةٍ\n"
            "«🎨 استوديو الصورة» من الزر الأيمن لضبطها بالعين.")
        btn_cut.clicked.connect(self.cutout_all)
        # 5.12.99: لا زرّ «رابط المدير» هنا — يُفتح بثلاث نقرات على اسم
        # الحساب في الشريط السفلي (`ui.link_quick_dialog`)
        # 4.59: طلبات العملاء — يختار العميل من الصور ويُحفظ طلبه بعدده
        # ويُطبع بصور موديلاته (models.model_orders · بلا أثر محاسبي)
        btn_orders = self.btn_orders = kit.PushButton("📝 الطلبات")
        btn_orders.setToolTip(
            "تسجيل طلب عميل: اسمه والموديلات التي يختارها من الصور وعدد\n"
            "كلٍّ منها — ثم معاينته وطباعته بالصور، والطلبات المحفوظة")
        btn_orders.clicked.connect(lambda: self.open_orders())

        # ── الوارد بتاريخ: ماذا دخل ذلك اليوم وأين هو الآن ──
        self.by_date = kit.CheckBox("البضاعة الواردة بتاريخ")
        self.by_date.setToolTip(
            "يعرض الموديلات التي وردت من التصنيع في اليوم المحدَّد —\n"
            "كل موديل وأرقام باركوده، ومع من كل قطعة اليوم:\n"
            "«الخزنة» إن كانت متاحة، أو اسم الجهة إن خرجت إليها.")
        self.by_date.toggled.connect(self._on_date_mode)

        self.day = kit.ComboBox()
        # يضيق مع الشاشة (والقائمة المنسدلة تُظهر النص كاملاً)
        self.day.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.day.setMinimumContentsLength(18)
        self.day.view().setMinimumWidth(380)
        self.day.setToolTip("أيام التوريد الفعلية — الأحدث أولاً")
        self.day.currentIndexChanged.connect(self._pick_day)

        self.d_from = date_edit()
        self.d_to = date_edit()
        for w in (self.d_from, self.d_to):
            w.setMaximumWidth(130)
            w.dateChanged.connect(self._on_range)

        self.lbl_day = QtWidgets.QLabel("يوم التوريد:")
        self.lbl_from = QtWidgets.QLabel("من:")
        self.lbl_to = QtWidgets.QLabel("إلى:")

        # 5.12.50: الخيار نفسه في صفّ المرشّحات، وحقول التاريخ سطرٌ يظهر
        # حين يُختار وحده — فلا يأكل سطراً من الصور وهو غير مستعمل
        self.date_box = QtWidgets.QWidget()
        drow = QtWidgets.QHBoxLayout(self.date_box)
        drow.setContentsMargins(0, 0, 0, 0)
        drow.setSpacing(6)
        drow.addWidget(self.lbl_day)
        drow.addWidget(self.day, 0)
        drow.addWidget(self.lbl_from)
        drow.addWidget(self.d_from)
        drow.addWidget(self.lbl_to)
        drow.addWidget(self.d_to)
        drow.addStretch(1)
        self.drow = drow

        from ui.models_grid import ModelsGrid
        try:
            _cols = int(load_pref("models_grid_cols", "4") or 4)
        except (TypeError, ValueError):
            _cols = 4
        self.grid = ModelsGrid(self, cols=_cols, on_cols=lambda n: save_pref(
            "models_grid_cols", str(n), self.user.get("username")))
        self.grid.model_clicked.connect(self.open_model_card)
        self.grid.model_menu.connect(self._grid_menu)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("عرض:"))
        head.addWidget(self.view_mode, 0)
        head.addWidget(QtWidgets.QLabel("فرز:"))
        head.addWidget(self.sort_mode, 0)
        head.addWidget(self.search, 3)
        head.addWidget(btn_refresh)
        head.addWidget(btn_fold)
        head.addSpacing(6)
        head.addWidget(self.by_date)
        head.addStretch(1)
        head.addWidget(self.grid.top_bar)        # في وجه الصور وحده
        # 5.12.50: صفّ الأوامر كلّه صعد إلى الشريط العلوي — «دليل · صور»
        # بجوار اسم الشاشة (`title_widgets`)، و«طباعة · الطلبات · رابط
        # المدير · 🪄» بجوار «رجوع» (`toolbar_widgets`) — فتكبر الصور
        # 5.12.47: وجهان للشاشة — «دليل» (الشجرة) و«صور» (بطاقات بالصور)
        self.btn_vguide = QtWidgets.QPushButton("📋 دليل")
        self.btn_vphotos = QtWidgets.QPushButton("🖼 صور")
        self.face_box = QtWidgets.QWidget()
        self.face_box.setObjectName("faceBox")
        self.face_box.setStyleSheet("#faceBox{background:transparent;}")
        fb = QtWidgets.QHBoxLayout(self.face_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.setSpacing(4)
        self._vgrp = QtWidgets.QButtonGroup(self)
        for i, b in enumerate((self.btn_vguide, self.btn_vphotos)):
            b.setCheckable(True)
            b.setObjectName("segBtn")
            b.setCursor(QtCore.Qt.PointingHandCursor)
            self._vgrp.addButton(b, i)
            fb.addWidget(b)
        self.btn_vguide.setToolTip("الدليل: شجرة الموديلات وأرقام باركودها")
        self.btn_vphotos.setToolTip("الصور: بطاقات الموديلات بصورها")
        self._vgrp.buttonClicked.connect(
            lambda b: self.set_face("photos" if b is self.btn_vphotos
                                    else "guide"))
        self._top_tools = [btn_pr, btn_orders, btn_cut]

        self.tree = QtWidgets.QTreeView()
        self.tree.expanded.connect(self._fold_label)
        self.tree.expanded.connect(self._on_expanded)
        self.tree.collapsed.connect(self._fold_label)
        # (5.2.9) ارتفاعٌ واحد لكل الصفوف: بدونه تقيس الشجرة كل صفٍّ على حدة
        # عند كل توسيعٍ وطيّ — آلاف القياسات على دليلٍ كبير
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.setToolTip("انقر بالزر الأيمن على باركود لتغيير موديله"
                             " أو حذفه (أو حدّده واضغط Delete)")
        sc = QtWidgets.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.Delete),
                                 self.tree)
        sc.setContext(QtCore.Qt.WidgetShortcut)
        sc.activated.connect(self._delete_selected)
        self.model = QtGui.QStandardItemModel()
        self.model.setHorizontalHeaderLabels(HEADERS)
        self.tree.setModel(self.model)

        # ملخصٌ بارز في لوحةٍ ثابتة أسفل الشاشة (5.9) — لا يتحرك مع الجدول
        self.summary = SummaryPanel()
        note = QtWidgets.QLabel(
            "رقم الموديل تصنيف وصفي لا مالي — لا يُنشأ له حساب ولا يدخل "
            "في القيود. يُدخَل من شاشة الإنتاج والتوريد قبل الباركود.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        lay.addWidget(note)
        lay.addLayout(head)
        lay.addWidget(self.date_box)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.grid)
        lay.addWidget(self.stack, 1)
        lay.addWidget(self.summary)
        self._grid_src = []
        self._grid_details = {}
        self.set_face(load_pref("models_face", "guide") or "guide",
                      save=False)
        self._date_widgets(False)
        try:                  # بقايا صورٍ مكرّرة من إصداراتٍ سابقة (4.67)
            mc.prune_stale_images()
        except Exception:
            pass
        self.refresh()

    # ══════════ الشريط العلوي (5.12.50) ══════════
    def title_widgets(self):
        """«📋 دليل · 🖼 صور» بجوار اسم الشاشة في الشريط العلوي."""
        return [self.face_box]

    def toolbar_widgets(self):
        """«طباعة · الطلبات · 🪄» بجوار «رجوع»."""
        return list(self._top_tools)

    # ══════════ وجه الصور (5.12.47) ══════════
    def set_face(self, face, save=True):
        """«guide» الشجرة · «photos» البطاقات بالصور — بالمرشّحات نفسها."""
        face = "photos" if face == "photos" else "guide"
        self._face = face
        self.btn_vguide.setChecked(face == "guide")
        self.btn_vphotos.setChecked(face == "photos")
        self.stack.setCurrentIndex(1 if face == "photos" else 0)
        self.btn_fold.setVisible(face == "guide")
        self.grid.top_bar.setVisible(face == "photos")
        if face == "photos":
            self.grid.set_items(self._grid_src)
            self._sync_grid_filter()
        if save:
            save_pref("models_face", face, self.user.get("username"))

    def _feed_grid(self, items):
        self._grid_src = list(items)
        if getattr(self, "_face", "guide") == "photos":
            self.grid.set_items(self._grid_src)
            self._sync_grid_filter()

    def _sync_grid_filter(self):
        """البحث في الدليل يُرشّح البطاقات أيضاً: الموديلات الظاهرة وحدها."""
        if not self.search.text().strip():
            self.grid.set_filter(None)
            return
        keep = set()
        root = self.model.invisibleRootItem()
        for i in range(root.rowCount()):
            if self.tree.isRowHidden(i, root.index()):
                continue
            d = root.child(i).data(QtCore.Qt.UserRole)
            if d:
                keep.add(str(d[1]))
        self.grid.set_filter(keep)

    def open_model_card(self, model):
        """النقر على بطاقة في وجه الصور: نافذة تفاصيل الموديل فوق الصور —
        لا انتقال إلى «الدليل» (5.12.48)."""
        from ui.models_grid import ModelDetailsDialog
        d = self._grid_details.get(model) or {}
        dlg = ModelDetailsDialog(self, model, d.get("in_stock"), d.get("sold"),
                                 on_guide=self.open_model_details,
                                 on_wo=self._open_wo_movement,
                                 on_add_image=self.add_image)
        self._last_card = dlg
        dlg.exec_()
        return dlg

    def _open_wo_movement(self, wo):
        win = self.window()
        fn = getattr(win, "_open_named", None)
        if callable(fn):
            fn("حركة الطقم", "open_for_wo", wo)

    def open_model_details(self, model):
        """النقر على بطاقة: الموديل في «الدليل» موسَّعاً بأطقمه."""
        self.set_face("guide")
        root = self.model.invisibleRootItem()
        for i in range(root.rowCount()):
            it = root.child(i)
            d = it.data(QtCore.Qt.UserRole)
            if d and str(d[1]) == str(model):
                idx = it.index()
                self.tree.setRowHidden(i, root.index(), False)
                self.tree.expand(idx)
                self.tree.setCurrentIndex(idx)
                self.tree.scrollTo(idx,
                                   QtWidgets.QAbstractItemView.PositionAtTop)
                return True
        return False

    # ══════════ البناء ══════════
    def _styles(self):
        st = getattr(self, "_st", None)
        soft = theme.clear()
        if st is None or st["soft"] != soft:
            bold = QtGui.QFont()
            bold.setBold(True)
            head = QtGui.QFont()
            head.setBold(True)
            head.setPointSize(max(9, head.pointSize() + 1))
            st = {"bold": bold, "head": head,
                  "model": QtGui.QBrush(QtGui.QColor("#5A3E1B")),
                  "sold": QtGui.QBrush(QtGui.QColor("#8B5E1E")),
                  "stock": QtGui.QBrush(QtGui.QColor("#1E6B33")),
                  "bg": QtGui.QBrush(QtGui.QColor(
                      theme.CLEAR["surface"] if soft else "#EFE9DC")),
                  "soft": soft}
            self._st = st
        return st

    def _cells(self, vals, bold=False, brush=None, data=None):
        st = self._styles()
        cells = []
        for v in vals:
            it = QtGui.QStandardItem(str(v))
            it.setEditable(False)
            if bold:
                it.setFont(st["bold"])
            if brush is not None:
                it.setForeground(brush)
            cells.append(it)
        if data is not None:
            cells[0].setData(data, QtCore.Qt.UserRole)
        return cells

    # ══════════ الوارد بتاريخ ══════════
    def _any_expanded(self):
        m = self.tree.model()
        return any(self.tree.isExpanded(m.index(r, 0))
                   for r in range(m.rowCount()))

    def _toggle_fold(self):
        """زرٌّ واحد: يطوي الكل إن كان شيءٌ مفتوحاً، وإلا يوسّع الكل."""
        # (5.2.9) إشارات الشجرة تُحجب أثناء الطيّ والتوسيع: «طيّ الكل» كان
        # يطلق إشارةً لكل فرعٍ مفتوح، وكلٌّ منها يعيد فحص الشجرة كلها — ثوانٍ
        # من «لا يستجيب» على دليلٍ كبير. تسميةُ الزرّ تُحدَّث مرةً في الآخر.
        self.tree.blockSignals(True)
        try:
            if self._any_expanded():
                self.tree.collapseAll()
            else:
                # «توسيع الكل» يحتاج كل أرقام الباركود: تُبنى الآن (مرةً واحدة)
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
                self.tree.setUpdatesEnabled(False)
                try:
                    for r in range(self.model.rowCount()):
                        self._build_model(self.model.item(r))
                    self.tree.expandAll()
                finally:
                    self.tree.setUpdatesEnabled(True)
                    QtWidgets.QApplication.restoreOverrideCursor()
        finally:
            self.tree.blockSignals(False)
        self._fold_label()

    # ══ أرقام الباركود تُبنى عند فتح موديلها (5.2.9) ══
    # كانت الشجرة تبني صفاً لكل باركود في المصنع عند كل فتحٍ للشاشة —
    # عشرون ألف طقم = مئة ألف خلية قبل أن يظهر شيء، والموديلات مطويّةٌ أصلاً.
    # الآن يُبنى الموديل وفرعاه (طرف المناديب · الموجود) بأعدادهما وأوزانهما،
    # وأرقام الباركود تحت الفرع تُبنى حين يُفتح أو حين يطابقها البحث.
    _LAZY = QtCore.Qt.UserRole + 8

    @staticmethod
    def _leaf_vals(kind, i):
        tail = (f"{i['holder']}  ·  {i['date']}" if kind == "sold"
                else f"آخر دخول: {i['date']}")
        # 5.12.88: قطعةٌ من سنةٍ سابقة لم تدخل هذه السنة بعد
        if i.get("year"):
            tail += f"  ·  سنة {i['year']}"
        return [i["wo"], "", f"{_nf.f2(kv.g(i['reg']))}", tail]

    def _lazy_branch(self, item, kind, rows):
        if not rows:
            return
        pend = self.__dict__.setdefault("_pending", {})
        key = self.__dict__.get("_pend_seq", 0) + 1
        self._pend_seq = key
        pend[key] = (kind, rows)
        item.setData(key, self._LAZY)
        # صفٌّ نائب: به يظهر سهم الفتح قبل أن تُبنى الأرقام
        item.appendRow(self._cells(["…", "", "", ""]))

    def _build_branch(self, item):
        """يبني أرقام الباركود تحت فرعٍ لم يُفتح بعد — مرةً واحدة."""
        key = item.data(self._LAZY) if item is not None else None
        if key is None:
            return False
        item.setData(None, self._LAZY)
        pend = self.__dict__.get("_pending", {}).pop(key, None)
        if pend is None:
            return False
        kind, rows = pend
        item.removeRows(0, item.rowCount())
        for i in rows:
            item.appendRow(self._cells(self._leaf_vals(kind, i),
                                       data=("wo", i["id"])))
        return True

    def _build_model(self, node):
        if node is None:
            return
        for r in range(node.rowCount()):
            self._build_branch(node.child(r, 0))

    def _on_expanded(self, index):
        try:
            it = self.model.itemFromIndex(index)
            d = it.data(QtCore.Qt.UserRole) if it is not None else None
            if not d:
                return
            if d[0] == "model":
                self._build_model(it)
            elif d[0] == "branch":
                self._build_branch(it)
        except Exception:
            pass

    def _build_hits(self, node, text):
        """يبني من فروع الموديل غير المبنيّة ما فيه مطابقٌ للبحث — وحده."""
        pend = self.__dict__.get("_pending", {})
        for r in range(node.rowCount()):
            b = node.child(r, 0)
            key = b.data(self._LAZY) if b is not None else None
            if key is None or key not in pend:
                continue
            kind, rows = pend[key]
            for i in rows:
                if text in str(i["wo"]) or text in self._leaf_vals(kind, i)[3]:
                    self._build_branch(b)
                    break

    def _fold_label(self, *_):
        self.btn_fold.setText("⊟ طيّ الكل" if self._any_expanded()
                              else "⊞ توسيع الكل")

    def _date_widgets(self, on):
        for w in (self.lbl_day, self.day, self.lbl_from, self.d_from,
                  self.lbl_to, self.d_to):
            w.setEnabled(bool(on))
        # سطر التاريخ يظهر حين يُختار وحده (5.12.50)
        box = self.__dict__.get("date_box")
        if box is not None:
            box.setVisible(bool(on))

    def _load_days(self):
        """يملأ قائمة أيام التوريد — مرةً واحدة عند أول تفعيل.

        قائمةُ أيامٍ فيها وارد أنفعُ من تقويمٍ يفتح على يومٍ فارغ:
        فمن أراد «ماذا ورد آخر مرة» وجده في أول السطر.
        """
        if self._days_loaded:
            return
        try:
            with db() as conn:
                days = mc.received_days(conn)
        except Exception:
            days = []
        self._days_loaded = True
        self._fill_days(days)
        if not days:
            return
        self._sync = True
        try:
            qd = QtCore.QDate.fromString(str(days[0]["date"]), "yyyy-MM-dd")
            if qd.isValid():
                self.d_from.setDate(qd)
                self.d_to.setDate(qd)
        finally:
            self._sync = False

    def _fill_days(self, days):
        """قائمة أيام التوريد — واليوم المختار يبقى مختاراً."""
        items = [(f"{d['date']}   —   {d['count']} طقم · "
                  f"{d['models']} موديل · {_nf.f2(kv.g(d['weight']))}"
                  f" {kv.unit()}", d["date"]) for d in days] \
            or [("لا يوجد وارد مسجَّل", None)]
        if items == [(self.day.itemText(i), self.day.itemData(i))
                     for i in range(self.day.count())]:
            return
        sync, self._sync = self._sync, True
        try:
            cur = self.day.currentData()
            self.day.clear()
            for text, date in items:
                self.day.addItem(text, date)
            self.day.setCurrentIndex(max(self.day.findData(cur), 0))
        finally:
            self._sync = sync

    def _on_date_mode(self, on=None):
        on = self.by_date.isChecked() if on is None else bool(on)
        self._date_widgets(on)
        # الزرّان يقولان ما يطبعانه: في وضع التاريخ ورقةُ الوارد
        # وصورُ وارده، لا الدليل كلَّه
        self.btn_print.setText("🖨 طباعة الوارد" if on
                               else "🖨 طباعة الدليل")
        self.btn_photos.setText("🖼 صور الوارد" if on
                                else "🖼 طباعة الصور")
        self.btn_photos.setToolTip(
            "صورة كل موديلٍ ورد في الفترة، أربع صور في صفحة A4،\n"
            "وتحت كل صورة عددُ قطعه وأرقام باركودها ومع من هي."
            if on else
            "صور الموديلات بالعدد الذي تختاره في كل صفحة A4 — تحت كل\n"
            "صورة اسم الموديل وكم بالخزنة وكم عند المناديب")
        if on:
            self._load_days()
        self.refresh(force=True)

    def _pick_day(self, *_):
        """اختيارُ يومٍ من القائمة يضبط المدى على ذلك اليوم وحده."""
        if self._sync:
            return
        d = self.day.currentData()
        if not d:
            return
        self._sync = True
        try:
            qd = QtCore.QDate.fromString(str(d), "yyyy-MM-dd")
            if qd.isValid():
                self.d_from.setDate(qd)
                self.d_to.setDate(qd)
        finally:
            self._sync = False
        if self.by_date.isChecked():
            self.refresh(force=True)

    def _on_range(self, *_):
        if self._sync or not self.by_date.isChecked():
            return
        self.refresh(force=True)

    def _refresh_received(self, force=False):
        """يبني شجرة الوارد: كل موديلٍ وأرقام باركوده ومع من هي اليوم."""
        d1, d2 = dstr(self.d_from), dstr(self.d_to)
        mode = self._view()
        fp = self._token("date", d1, d2)
        if not force and fp == self._fp:
            return
        with db() as conn:
            res = mc.received(conn, d1, d2)
            days = mc.received_days(conn)
        self._fill_days(days)           # يومٌ ورد فيه جديدٌ أو تغيّر عدده
        if self._same(fp, res, force):
            return
        self._keep_open(lambda: self._render_received(res, mode), force)

    def _token(self, *extra):
        """بصمة ما تُقرأ منه الشاشة: اختياراتُها وحالة البيانات كلها.

        5.12.144: كانت «عدد الأطقم وآخرها وكم بِيع» — وتعديلُ رقم موديلٍ أو
        وزنٍ في دفعةٍ مرحّلة لا يغيّر واحداً منها، فتبقى الشاشة على القديم
        حتى يُعاد فتح البرنامج. الآن أي حفظٍ في القاعدة يُعيد القراءة."""
        import config
        return (extra, self.view_mode.currentData(),
                self.sort_mode.currentData(), kv.active(),
                theme.clear(),       # ألوان الصفوف تتبع «فنية / عادية» فوراً
                str(config.DB_PATH), data_token())

    def _same(self, fp, content, force):
        """قُرئت البيانات: أهي المعروضة نفسها؟ فلا تُرسم الشجرة من جديد
        (حُفظ شيءٌ لا يمسّ الموديلات)."""
        shown = (fp[:-1], hash(repr(content)))
        same = not force and shown == self._shown
        self._fp, self._shown = fp, shown
        return same

    def _keep_open(self, draw, force):
        """يرسم الشجرة من جديد — وما كان مفتوحاً من الموديلات يبقى مفتوحاً
        (تحديثٌ عند الرجوع إلى الشاشة لا بطلب المستخدم)."""
        was = [] if force else self._expanded_models()
        at = self.tree.verticalScrollBar().value()
        draw()
        if not was:
            return
        root = self.model.invisibleRootItem()
        for i in range(root.rowCount()):
            it = root.child(i)
            d = it.data(QtCore.Qt.UserRole)
            if d and d[1] in was:
                self.tree.expand(it.index())
        self.tree.verticalScrollBar().setValue(at)

    def _render_received(self, res, mode):
        """الشجرة في وضع التاريخ: الموديل جذرٌ وأرقام باركوده أوراقُه.

        لا فرعَ وسيطاً هنا: السؤال «ماذا ورد ذلك اليوم وأين هو الآن»
        يُجاب سطراً لكل قطعة، ومكانُها عمودٌ لا مستوى في الشجرة —
        فتُقرأ الدفعة كلُّها بنظرةٍ واحدة.
        """
        st = self._styles()
        # 5.12.41: «💎 أحجار فقط» في عرض الوارد بالتاريخ أيضاً (كان يُتجاهل
        # فيظهر كل طقمٍ فيه ذهب)
        stones = self.sort_mode.currentData() == "stones"
        nost = self.sort_mode.currentData() == "nostones"
        models = []
        for m in res["models"]:
            # 5.12.43: كل أطقم الموديل في الفترة أحجار — وإلا لا يظهر
            if stones and not mc.all_stones(m["items"]):
                continue
            # 5.12.77: «بدون أحجار» — طقمٌ واحد فيه أحجار يُخرج الموديل
            if nost and not mc.no_stones(m["items"]):
                continue
            items = [i for i in m["items"]
                     if (mode == "all"
                         or (mode == "in_stock" and i["safe"])
                         or (mode == "sold" and not i["safe"]))]
            if not items:
                continue
            g = dict(m)
            g["items"] = items
            g["count"] = len(items)
            g["weight"] = round(sum(i["reg"] for i in items), 2)
            g["in_count"] = sum(1 for i in items if i["safe"])
            g["out_count"] = g["count"] - g["in_count"]
            models.append(g)
        models = self._sorted(models)

        self.tree.setUpdatesEnabled(False)
        try:
            self.model.removeRows(0, self.model.rowCount())
            self._pending = {}
            self.model.setHorizontalHeaderLabels(HEADERS_IN)
            root = self.model.invisibleRootItem()
            for m in models:
                _img = "🖼 " if mc.image_path(m["model"]) else ""
                where = []
                if m["in_count"]:
                    where.append(f"بالخزنة {m['in_count']}")
                if m["out_count"]:
                    where.append(f"عند الجهات {m['out_count']}")
                node = self._cells(
                    [f"◄  {_img}الموديل {m['model']}", m["count"],
                     f"{_nf.f2(kv.g(m['weight']))}", "  ·  ".join(where)],
                    bold=True, brush=st["model"], data=("model", m["model"]))
                for it in node:
                    try:
                        it.setFont(st["head"])
                        it.setBackground(st["bg"])
                    except Exception:
                        pass
                root.appendRow(node)
                for i in m["items"]:
                    tail = f"{i['holder']}  ·  {i['date']}"
                    if i["bulk"]:
                        tail += "  ·  رصيد مجمّع"
                    row = self._cells(
                        [i["wo"], "", f"{_nf.f2(kv.g(i['reg']))}", tail],
                        brush=st["stock"] if i["safe"] else st["sold"],
                        data=("wo", i["id"]))
                    node[0].appendRow(row)
            # الوارد يوماً واحداً قصير — يُفتح مباشرةً فلا يُطوى ما
            # جاء المستخدم من أجله.
            self.tree.expandAll()
            self._fold_label()
        finally:
            try:
                self.tree.setUpdatesEnabled(True)
            except Exception:
                pass
        self._size_columns()

        self._grid_details = {
            m["model"]: {"in_stock": [i for i in m["items"] if i["safe"]],
                         "sold": [i for i in m["items"] if not i["safe"]]}
            for m in models}
        self._feed_grid([_mg_card(
            m["model"], mode, m["in_count"],
            round(sum(i["reg"] for i in m["items"] if i["safe"]), 2),
            m["out_count"],
            round(sum(i["reg"] for i in m["items"] if not i["safe"]), 2))
            for m in models])
        span = (res["date_from"] if res["date_from"] == res["date_to"]
                else f"{res['date_from']} ← {res['date_to']}")
        n_in = sum(m["in_count"] for m in models)
        n_out = sum(m["out_count"] for m in models)
        w_tot = round(sum(m["weight"] for m in models), 2)
        if not models:
            self.summary.setText(
                f"لا وارد من التصنيع في {span} — جرّب يوماً من القائمة.")
            self._sum_base = self.summary.text()
            return
        self.summary.setText(
            f"{len(models)} موديل   |   الوارد في {span}: "
            f"{n_in + n_out} طقم · {_nf.f2(kv.g(w_tot))} {kv.unit()}"
            f"   |   بالخزنة: {n_in} طقم   |   عند الجهات: {n_out} طقم")
        self._sum_base = self.summary.text()
        if self.search.text().strip():
            self.apply_filter(self.search.text())

    def _size_columns(self):
        try:
            hh = self.tree.header()
            hh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
            for c, w in enumerate((320, 80, 130, 240)):
                self.tree.setColumnWidth(c, w)
            hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        except Exception:
            pass

    def refresh(self, force=False):
        """يبني الشجرة — فقط إن تغيّر شيءٌ في البيانات (`_token`)."""
        self._orders_badge()
        try:
            if self.by_date.isChecked():
                return self._refresh_received(force)
            fp = self._token("all")
            if not force and fp == self._fp:
                return
            with db() as conn:
                models = mc.list_models(conn)
                # 5.12.40: «أحجار فقط» في الفرز — الموديلات والأطقم التي فيها
                # أحجار وأحجار بعد الخصم (لا الفصوص وحدها)، مع أي «عرض»
                stones = self.sort_mode.currentData() == "stones"
                if stones:
                    models = [dict(m) for m in models if m.get("stones")]
                # 5.12.77: «بدون أحجار» — الموديل الذي في أي طقمٍ منه أحجار
                # أو أحجار بعد الخصم يُستبعد كلّه
                if self.sort_mode.currentData() == "nostones":
                    models = [m for m in models if not m.get("any_stones")]
                mode = self._view()
                # الموديلات التي لا شيء لها في الفرع المطلوب تُستبعد
                if mode == "in_stock":
                    models = [m for m in models if m["in_count"]]
                elif mode == "sold":
                    models = [m for m in models if m["out_count"]]
                models = self._sorted(models)
                # الدليل كلّه بقراءةٍ واحدة (4.80) — لا استعلامين لكل
                # موديل: خمسمئة موديل كانت ألف استعلام عند كل فتح
                cat = mc.full_catalog(conn)
                data = {}
                for m in models:
                    c = (cat.get(m["model"])
                         or cat.get(str(m["model"] or "").strip())
                         or {"sold": [], "in_stock": []})
                    data[m["model"]] = {
                        "sold": (c["sold"] if mode in ("all", "sold")
                                 else []),
                        "in_stock": (c["in_stock"]
                                     if mode in ("all", "in_stock") else []),
                    }
                    if stones:
                        d = data[m["model"]]
                        # 5.12.43: الموديل كلّه أحجار (كل أطقمه) — وإلا يُخرج
                        if not mc.all_stones(c["sold"] + c["in_stock"]):
                            d["sold"], d["in_stock"] = [], []
                        for br in ("sold", "in_stock"):
                            d[br] = [i for i in d[br] if i.get("stones")]
                        m["in_count"] = len(d["in_stock"])
                        m["in_weight"] = round(sum(i["reg"] for i in
                                                   d["in_stock"]), 2)
                        m["out_count"] = len(d["sold"])
                        m["out_weight"] = round(sum(i["reg"] for i in
                                                    d["sold"]), 2)
                if stones:
                    models = [m for m in models if data[m["model"]]["sold"]
                              or data[m["model"]]["in_stock"]]
            if self._same(fp, (models, data), force):
                return
            self._keep_open(lambda: self._render(models, data), force)
        except Exception as e:
            err(self, e)

    def _view(self):
        """وضع العرض للفروع: «أحجار فقط» يعرض الفرعين كـ«الكل»."""
        v = self.view_mode.currentData() or "all"
        return "all" if v == "stones" else v

    def _sort(self):
        """ترتيب الطباعة: «أحجار فقط» يُطبع أ ← ي."""
        v = self.sort_mode.currentData() or "az"
        return "az" if v in ("stones", "nostones") else v

    def _sorted(self, models):
        """يرتّب الموديلات بحسب الاختيار.

        الفرز الأبجدي يعتمد ترتيب Python الطبيعي للنصوص العربية،
        والفرز بالعدد يعتمد عدد الأطقم **المعروضة** في الوضع الحالي
        لا الإجمالي — فيكون الترتيب موافقاً لما يراه المستخدم.
        """
        mode = self.sort_mode.currentData() or "az"
        view = self._view()

        def _count(m):
            if view == "in_stock":
                return m["in_count"]
            if view == "sold":
                return m["out_count"]
            return m["count"]

        # الترتيب الطبيعي: A1 ← A2 ← A10 ← B1 (الأرقام أرقامٌ لا حروف)
        from models.models_catalog import model_key as _k
        if mode in ("az", "stones"):
            return sorted(models, key=lambda m: _k(m["model"]))
        if mode == "za":
            return sorted(models, key=lambda m: _k(m["model"]),
                          reverse=True)
        if mode == "most":
            return sorted(models, key=lambda m: (-_count(m),
                                                 _k(m["model"])))
        return sorted(models, key=lambda m: (_count(m), _k(m["model"])))

    def _render(self, models, data):
        st = self._styles()
        self.tree.setUpdatesEnabled(False)
        try:
            self.model.removeRows(0, self.model.rowCount())
            self._pending = {}
            self.model.setHorizontalHeaderLabels(HEADERS)
            root = self.model.invisibleRootItem()
            mode = self._view()
            for m in models:
                # العدد والوزن في رأس الموديل يتبعان الوضع المعروض:
                # عرض «المتاح» يُظهر عدد المتاح لا الإجمالي — وإلا
                # ظهر رقم في الرأس وآخر في الفرع فيبدو تناقضاً.
                if mode == "in_stock":
                    head_n, head_w = m["in_count"], m["in_weight"]
                elif mode == "sold":
                    head_n, head_w = m["out_count"], m["out_weight"]
                else:
                    head_n = m["count"]
                    head_w = round(m["in_weight"] + m["out_weight"], 2)
                total_w = head_w
                _img = "🖼 " if mc.image_path(m["model"]) else ""
                node = self._cells(
                    [f"◄  {_img}الموديل {m['model']}", head_n,
                     _nf.f2(kv.g(head_w)), ""],
                    bold=True, brush=st["model"],
                    data=("model", m["model"]))
                # إبراز صف الموديل: خط أكبر وخلفية مميّزة
                for it in node:
                    try:
                        it.setFont(st["head"])
                        it.setBackground(st["bg"])
                    except Exception:
                        pass
                root.appendRow(node)

                if mode in ("all", "sold"):
                    sold = self._cells(
                        ["طرف المناديب", m["out_count"],
                         f"{_nf.f2(kv.g(m['out_weight']))}", "عند المناديب"],
                        bold=True, brush=st["sold"],
                        data=("branch", m["model"]))
                    node[0].appendRow(sold)
                    self._lazy_branch(sold[0], "sold",
                                      data[m["model"]]["sold"])

                if mode in ("all", "in_stock"):
                    stock = self._cells(
                        ["الموجود (متاح للبيع)", m["in_count"],
                         f"{_nf.f2(kv.g(m['in_weight']))}",
                         "في الذهب المشغول"],
                        bold=True, brush=st["stock"],
                        data=("branch", m["model"]))
                    node[0].appendRow(stock)
                    self._lazy_branch(stock[0], "in_stock",
                                      data[m["model"]]["in_stock"])
            # مطوية عند الفتح: القائمة قد تطول، والمستخدم يفتح ما
            # يعنيه فقط — أسرع وأوضح.
            self.tree.collapseAll()
            self._fold_label()
        finally:
            try:
                self.tree.setUpdatesEnabled(True)
            except Exception:
                pass
        self._size_columns()

        mode = self._view()
        tot_in = sum(m["in_weight"] for m in models)
        tot_out = sum(m["out_weight"] for m in models)
        n_in = sum(m["in_count"] for m in models)
        n_out = sum(m["out_count"] for m in models)
        if mode == "in_stock":
            txt = (f"{len(models)} موديل   |   المتاح للبيع: "
                   f"{n_in} طقم · {_nf.f2(kv.g(tot_in))} {kv.unit()}")
        elif mode == "sold":
            txt = (f"{len(models)} موديل   |   المباع بالخارج: "
                   f"{n_out} طقم · {_nf.f2(kv.g(tot_out))} {kv.unit()}")
        else:
            txt = (f"{len(models)} موديل   |   المتاح: {n_in} طقم · "
                   f"{_nf.f2(kv.g(tot_in))} {kv.unit()}   |   المباع: "
                   f"{n_out} طقم · {_nf.f2(kv.g(tot_out))} {kv.unit()}")
        self.summary.setText(txt)
        self._sum_base = txt
        self._grid_details = {m["model"]: (data.get(m["model"]) or {})
                              for m in models}
        self._feed_grid([ _mg_card(m["model"], mode, m["in_count"],
                                   m["in_weight"], m["out_count"],
                                   m["out_weight"]) for m in models])
        if self.search.text().strip():
            self.apply_filter(self.search.text())

    # ══════════ الإجراءات ══════════
    def apply_filter(self, text):
        """البحث (4.56): برقم الموديل يُعرض الموديل كاملاً؛ وباسم الجهة
        أو الباركود تُعرض **أرقام الباركود المطابقة وحدها** تحت
        موديلاتها، والعدد والوزن في الرؤوس لها هي.

        كان البحث باسم جهةٍ يُظهر الموديل كاملاً — بقطع الجهات الأخرى
        التي أخذت الموديل نفسه — فيضيع ما عند الجهة المطلوبة بينها.
        """
        text = (text or "").strip()
        root = self.model.invisibleRootItem()
        n_all = w_all = 0
        hits = 0
        for i in range(self.model.rowCount()):
            node = self.model.item(i)
            if not text or text in node.text():
                if text:
                    self._build_model(node)    # يُعرض كاملاً: يُبنى ليُرى ويُطبع
                self._unfilter(root, i)
                show = True
            else:
                self._build_hits(node, text)
                n, w = self._filter_rows(node, text)
                show = n > 0
                if show:
                    self._set_counts(root, i, n, w)
                    self.tree.expand(node.index())
                    n_all += n
                    w_all += w
                    hits += 1
            self.tree.setRowHidden(i, root.index(), not show)
        base = getattr(self, "_sum_base", None)
        if base is not None:
            if text and hits:
                self.summary.setText(
                    f"البحث «{text}»: {hits} موديل · {n_all} طقم · "
                    f"{_nf.f2(w_all)} {kv.unit()}")
            else:
                self.summary.setText(base)
        if getattr(self, "_face", "guide") == "photos":
            self._sync_grid_filter()

    _ORIG = QtCore.Qt.UserRole + 7

    @staticmethod
    def _num(txt):
        try:
            return float(str(txt).replace(",", "").strip() or 0)
        except ValueError:
            return 0.0

    def _set_counts(self, parent, row, n, w):
        """عدد ووزن ما طابق البحث في رأس الموديل أو الفرع (والأصل محفوظ)."""
        for col, val in ((1, n), (2, _nf.f2(w))):
            it = (parent.child(row, col) if parent is not None
                  else self.model.item(row, col))
            if it is None:
                continue
            if it.data(self._ORIG) is None:
                it.setData(it.text(), self._ORIG)
            it.setText(str(val))

    def _unfilter(self, parent, row):
        """يُعيد الصف وما تحته كما رُسم: كل الأبناء ظاهرة والأرقام أصلها."""
        for col in (1, 2):
            it = parent.child(row, col)
            if it is not None and it.data(self._ORIG) is not None:
                it.setText(it.data(self._ORIG))
                it.setData(None, self._ORIG)
        item = parent.child(row, 0)
        if item is None:
            return
        for r in range(item.rowCount()):
            self.tree.setRowHidden(r, item.index(), False)
            self._unfilter(item, r)

    def _filter_rows(self, item, text):
        """يُخفي من أبناء `item` ما لا يطابق — ويعيد (العدد، الوزن)."""
        n = 0
        w = 0.0
        for r in range(item.rowCount()):
            c0 = item.child(r, 0)
            if c0 is None:
                continue
            if c0.rowCount():                      # فرع: طرف المناديب/الموجود
                bn, bw = self._filter_rows(c0, text)
                hide = bn == 0
                if not hide:
                    self._set_counts(item, r, bn, bw)
                    self.tree.expand(c0.index())
                n += bn
                w += bw
            else:                                  # باركود
                c3 = item.child(r, 3)
                hide = not (text in c0.text()
                            or (c3 is not None and text in c3.text()))
                if not hide:
                    n += 1
                    c2 = item.child(r, 2)
                    w += self._num(c2.text() if c2 is not None else 0)
            self.tree.setRowHidden(r, item.index(), hide)
        return n, round(w, 2)

    def _menu(self, pos):
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        item = self.model.itemFromIndex(idx.siblingAtColumn(0))
        if item is None:
            return
        d = item.data(QtCore.Qt.UserRole)
        if not d:
            return
        kind, val = d
        m = QtWidgets.QMenu(self)
        if kind == "model":
            m.addAction("✎ إعادة تسمية الموديل",
                        lambda: self.rename_model(val))
            m.addAction("🗑 حذف الموديل وفروعه",
                        lambda: self.delete_model(val))
            m.addSeparator()
            self._image_actions(m, val)
            m.addSeparator()
            m.addAction("📝 طلب عميل بهذا الموديل",
                        lambda: self.open_orders(preset=[val]))
        elif kind == "wo" and not val:
            # 5.12.88: قطعةٌ من سنةٍ سابقة — تُعرض ولا تُعدَّل من هنا
            m.addAction("محفوظٌ من سنةٍ سابقة — يُعدَّل من سنته (زرّ 📅)",
                        lambda: None).setEnabled(False)
        elif kind == "wo":
            m.addAction("✎ تغيير موديل هذا الطقم",
                        lambda: self.assign_model(val))
            m.addSeparator()
            m.addAction("🗑 حذف الباركود",
                        lambda: self.delete_wo(val))
        m.exec_(self.tree.viewport().mapToGlobal(pos))

    def _grid_menu(self, model, gpos):
        """الزر الأيمن على بطاقةٍ في وضع الصور (5.12.52): قائمة الصورة
        نفسها التي في الدليل — إضافة · استبدال · استوديو · تحسين · حذف."""
        m = QtWidgets.QMenu(self)
        m.addAction("📋 التفاصيل", lambda: self.open_model_card(model))
        m.addSeparator()
        self._image_actions(m, model)
        m.addSeparator()
        m.addAction("📝 طلب عميل بهذا الموديل",
                    lambda: self.open_orders(preset=[model]))
        m.exec_(gpos)

    def _image_actions(self, m, val):
        """أوامر صورة الموديل — مشتركةٌ بين الدليل ووضع الصور (5.12.52)."""
        has = mc.image_path(val) is not None
        m.addAction("🖼 استعراض الصورة" if has else "🖼 لا توجد صورة",
                    lambda: self.view_image(val)).setEnabled(has)
        m.addAction("➕ إضافة/استبدال الصورة",
                    lambda: self.add_image(val))
        act = m.addAction("🗑 حذف الصورة",
                          lambda: self.del_image(val))
        act.setEnabled(has)
        m.addAction("🎨 استوديو الصورة (ضبطٌ بالعين)…",
                    lambda: self.open_studio(val)).setEnabled(has)
        m.addAction("🪄 تحسينٌ تلقائي للصورة",
                    lambda: self.cutout_one(val)).setEnabled(has)
        if mc.original_path(val) is not None:
            m.addAction("↺ الصورة الأصلية بخلفيتها",
                        lambda: self.restore_image(val))

    def delete_wo(self, wo_id):
        """يحذف الباركود (توريده) فيختفي من الدليل ولوحة التحكم."""
        from ui.wo_delete import delete_wo
        if delete_wo(self, wo_id, self.user):
            self.refresh(force=True)

    def _delete_selected(self):
        """زر Delete على باركودٍ محدَّد في الشجرة."""
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return
        item = self.model.itemFromIndex(idx.siblingAtColumn(0))
        d = item.data(QtCore.Qt.UserRole) if item is not None else None
        if d and d[0] == "wo" and d[1]:
            self.delete_wo(d[1])

    # ══════════ صور الموديلات ══════════
    def add_image(self, model_no):
        """يضيف صورة للموديل من جهاز المستخدم — من الدليل أو وضع الصور.
        يعيد True إن أُضيفت."""
        try:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, f"اختر صورة الموديل {model_no}", "",
                "صور (*.png *.jpg *.jpeg *.webp *.bmp)")
            if not path:
                return False
            mc.set_image(model_no, path, self.user["username"])
            # 4.63: كل صورةٍ تُضاف تُحسَّن: الرسم أوضح على ورقٍ شفاف،
            # والصورة الفوتوغرافية بلا خلفية — والأصل محفوظ
            note = self._enhance(model_no)
            info(self, f"أُضيفت صورة الموديل {model_no}.\n\n{note}")
            self._images_changed(model_no)
            return True
        except Exception as e:
            err(self, e)
            return False

    def _images_changed(self, model_no=None):
        """صورةٌ أُضيفت أو تغيّرت أو حُذفت: الدليل والصور معاً (5.12.52)."""
        try:
            self.grid.forget(model_no)
        except Exception:
            pass
        self.refresh(force=True)
        try:
            self.grid.reload_images()
        except Exception:
            pass

    def _enhance(self, model_no):
        """يحسّن صورة الموديل تلقائياً — ويعيد جملةً تقول ما جرى."""
        from services.cutout import CutoutError
        from ui.widgets.common import busy
        try:
            with busy(self, "جارٍ تحسين الصورة…", stage="تحسين صورة"):
                note = mc.enhance_image(model_no)
            return (f"✔ {note}، ومقصوصةٌ على القطعة.\n"
                    "ولضبطها بالعين: الزر الأيمن ← «🎨 استوديو الصورة».\n"
                    "والأصل محفوظ — يُستعاد من القائمة نفسها.")
        except CutoutError as e:
            return (f"الصورة كما أُضيفت: {e}.\n"
                    "ويمكن ضبطها يدوياً من «🎨 استوديو الصورة».")

    def cutout_one(self, model_no):
        info(self, self._enhance(model_no), f"الموديل {model_no}")
        self._images_changed(model_no)

    def open_studio(self, model_no):
        """استوديو الصورة: الأصل والمحسَّنة جنباً إلى جنب وأدوات الضبط."""
        try:
            from ui.image_studio import ImageStudio
            dlg = ImageStudio(self, model_no, self.user)
            self._studio = dlg
            if dlg.exec_() == QtWidgets.QDialog.Accepted:
                info(self, f"حُفظت صورة الموديل {model_no} المحسّنة — "
                           f"{getattr(dlg, 'saved_note', '')}.\n"
                           "و«تحسين الصور» الجماعي يحفظ ضبطك هذا.")
                self._images_changed(model_no)
        except Exception as e:
            err(self, e)
        finally:
            self._studio = None

    def restore_image(self, model_no):
        try:
            if mc.restore_original(model_no):
                info(self, f"أُعيدت صورة الموديل {model_no} الأصلية"
                           " بخلفيتها.")
                self._images_changed(model_no)
        except Exception as e:
            err(self, e)

    def cutout_all(self):
        """يزيل الخلفية من كل صورةٍ لم تُعالَج بعد — مرةً واحدة."""
        try:
            todo = mc.needs_enhance()
            if not todo:
                info(self, "كل صور الموديلات محسّنة — لا شيء يُعالج.")
                return
            if not ask(self, f"تحسين {len(todo)} صورة؟\n\n"
                             "الرسوم الممسوحة: ورقٌ أبيض ناصع بلا ظلالٍ ولا"
                             " بقع، والقطع بخطّها الواضح البارز بلا ظلٍّ"
                             " رمادي (وتُمحى الكتابة الملوّنة وحافّة الماسح"
                             " ونقاط الغبار)، والصور الفوتوغرافية تُزال"
                             " خلفيتها — وكلها مقصوصة على القطعة.\n\n"
                             "ما عولج سابقاً يُعاد من أصله، وما ضبطته في"
                             " الاستوديو يُعاد بضبطك نفسه. وأصل كل صورةٍ"
                             " محفوظ ويُستعاد من الزر الأيمن على موديلها."):
                return
            from services.cutout import CutoutError
            dlg = QtWidgets.QProgressDialog(
                "تحسين الصور…", "إيقاف", 0, len(todo), self)
            dlg.setWindowTitle("تحسين الصور")
            dlg.setWindowModality(QtCore.Qt.WindowModal)
            dlg.setMinimumDuration(0)
            done, kept = 0, []
            for i, stem in enumerate(todo):
                if dlg.wasCanceled():
                    break
                dlg.setLabelText(f"الموديل {stem} ({i + 1} من {len(todo)})")
                dlg.setValue(i)
                QtWidgets.QApplication.processEvents()
                try:
                    mc.refresh_image(stem)
                    done += 1
                except (CutoutError, ValueError) as e:
                    kept.append(f"{stem}: {e}")
            dlg.setValue(len(todo))
            msg = f"حُسّنت {done} صورة."
            if kept:
                msg += (f"\n\nبقيت {len(kept)} كما هي:\n"
                        + "\n".join(kept[:8])
                        + ("\n…" if len(kept) > 8 else ""))
            info(self, msg, "تحسين الصور")
            self._images_changed(None)
        except Exception as e:
            err(self, e)

    def del_image(self, model_no):
        """يحذف صورة الموديل."""
        try:
            if not ask(self, f"حذف صورة الموديل {model_no}؟"):
                return
            if mc.remove_image(model_no):
                info(self, "حُذفت الصورة.")
                self._images_changed(model_no)
        except Exception as e:
            err(self, e)

    def view_image(self, model_no):
        """يعرض صورة الموديل — بالتطبيق المشترك نفسه في كل الشاشات."""
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self, model_no)
        except Exception as e:
            err(self, e)

    def delete_model(self, model_no):
        """يحذف الموديل بكامله — بلا أي أثر محاسبي."""
        try:
            with db() as conn:
                n = next((m["count"] for m in mc.list_models(conn)
                          if str(m["model"]) == str(model_no)), 0)
            if not ask(self,
                       f"حذف الموديل «{model_no}» وفروعه؟\n\n"
                       f"سيُفكّ عن {n} طقم، وتُحذف صورته إن وُجدت.\n\n"
                       f"لا أثر محاسبي إطلاقاً: الأطقم تبقى بأوزانها "
                       f"وحالاتها وفواتيرها، وتنتقل لمجموعة "
                       f"«بلا موديل»."):
                return
            with db() as conn:
                r = mc.delete_model(conn, model_no,
                                    self.user["username"])
            info(self, f"حُذف الموديل «{r['model']}».\n"
                       f"فُكّ عن {r['count']} طقم"
                       + ("\nوحُذفت صورته." if r["image"] else "."))
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def rename_model(self, model_no):
        try:
            new, ok = QtWidgets.QInputDialog.getText(
                self, "إعادة تسمية موديل",
                f"الموديل الحالي: {model_no}\n\nالرقم الجديد:",
                text=str(model_no))
            if not ok or not str(new).strip():
                return
            with db() as conn:
                r = mc.rename_model(conn, model_no, str(new).strip(),
                                    self.user["username"])
            info(self, f"الموديل: {r['old']} ← {r['new']}\n"
                       f"تأثّر {r['count']} طقم.\n\nلا أثر مالي — "
                       f"الموديل تصنيف وصفي.")
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def assign_model(self, wo_id):
        try:
            with db() as conn:
                names = mc.model_names(conn)
                w = conn.execute(
                    "SELECT work_order_no, model_no FROM work_orders"
                    " WHERE id=?", (wo_id,)).fetchone()
            new, ok = QtWidgets.QInputDialog.getItem(
                self, "تغيير موديل الطقم",
                f"الباركود: {w['work_order_no']}\n\nالموديل:",
                names or [""], 0, True)
            if not ok:
                return
            with db() as conn:
                from services import desk_guard
                desk_guard.require(conn, "تغيير موديل الطقم")
                r = mc.assign_model(conn, wo_id, new,
                                    self.user["username"])
            info(self, f"الطقم {r['wo']} ← الموديل {r['model'] or '—'}")
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def _shown_models(self):
        """الموديلات الظاهرة بعد البحث (5.0.1) — None إن لم يكن بحث.

        فالورقة تطبع ما أبقاه البحث على الشاشة، لا الدليل كله."""
        if not self.search.text().strip():
            return None
        out = []
        try:
            root = self.model.invisibleRootItem()
            for i in range(root.rowCount()):
                if self.tree.isRowHidden(i, root.index()):
                    continue
                d = root.child(i).data(QtCore.Qt.UserRole)
                if d:
                    out.append(d[1])
        except Exception:
            pass
        return out

    def _print_as_shown(self, title):
        """البحث فعّال: الشجرة نفسها كما هي على الشاشة."""
        from services import print_manager
        from ui.widgets.common import view_snapshot
        print_manager.preview_document(
            self, "screen_view", 0, view=view_snapshot(self.tree),
            title=title,
            note=f"مرشَّح بالبحث: «{self.search.text().strip()}»")

    def _expanded_models(self):
        """الموديلات الموسّعة حالياً — ليحاكيها قالب الطباعة."""
        out = []
        try:
            root = self.model.invisibleRootItem()
            for i in range(root.rowCount()):
                it = root.child(i)
                d = it.data(QtCore.Qt.UserRole)
                if not d:
                    continue
                if self.tree.isExpanded(it.index()):
                    out.append(d[1])
        except Exception:
            pass
        return out

    def print_photos(self):
        """يطبع صور الموديلات — بالعدد الذي يختاره المستخدم في الصفحة."""
        try:
            from services import print_manager
            if self.by_date.isChecked():
                # في وضع التاريخ: صور وارد الفترة وحدها، وتحت كل
                # صورة عددُ قطعها وأرقام باركودها ومع من هي — وبالخيارات
                # الثلاثة كغيرها (5.12.7)
                opts = self._ask_photo_options(received=True)
                if not opts:
                    return
                # 5.12.77: بقالب صور الدليل نفسه — اسم الموديل وبجانبه
                # (أصغر وزن — أكبر وزن)، وتحته كم بالخزنة وكم عند المناديب
                # — من قطع الوارد في التاريخ المختار
                print_manager.preview_document(
                    self, "model_photos", 0,
                    date_from=dstr(self.d_from), date_to=dstr(self.d_to),
                    mode=self._view(),
                    sort=self._sort(),
                    min_count=int(opts[0]), per_page=int(opts[1]),
                    with_bg=opts[2], only=self._shown_models(),
                    stones=self.sort_mode.currentData() == "stones",
                    nostones=self.sort_mode.currentData() == "nostones")
                return
            opts = self._ask_photo_options()
            if not opts:
                return
            n, per_page, with_bg = opts
            print_manager.preview_document(
                self, "model_photos", 0, min_count=int(n),
                mode=self._view(),
                sort=self._sort(),
                per_page=int(per_page), with_bg=with_bg,
                only=self._shown_models(),
                stones=self.sort_mode.currentData() == "stones",
                nostones=self.sort_mode.currentData() == "nostones")
        except Exception as e:
            err(self, e)

    def _ask_photo_options(self, received=False):
        """الحدّ الأدنى للعدد + **عدد الصور في الصفحة** — يختاره المستخدم.

        العدد يُحفظ فيعود كما تركه: من يطبع ثمانياً في الصفحة لا يعيد
        كتابتها كل مرة. والشبكة تُعرض قبل الطباعة («٢×٤») فيعرف كيف
        ستخرج الصفحة.
        """
        # 5.12.7: النافذة نفسها لكل طباعة صور في النظام (`ask_photo_print`)
        # — وصور الوارد صارت بخياراتها الثلاثة كذلك
        from ui.widgets.common import PHOTO_SHEETS, ask_photo_print
        if received:
            sheet, per_def, cap, hdr = PHOTO_SHEETS["models_received_photos"]
            o = ask_photo_print(
                self, getattr(self, "user", None), title="طباعة صور الوارد",
                min_pref="models.recv_min", per_pref="models.recv_per_page",
                per_default=per_def,
                # 5.12.77: الورقة بقالب صور الدليل نفسه
                caption="اسم الموديل وكم بالخزنة وكم عند المناديب")
        else:
            o = ask_photo_print(
                self, getattr(self, "user", None),
                min_pref="models.photos_min",
                per_pref="models.photos_per_page", min_default=3,
                caption="اسم الموديل وكم بالخزنة وكم عند المناديب")
        if not o:
            return None
        return o["min_count"], o["per_page"], o["with_bg"]

    def _orders_badge(self):
        """عدد الطلبات المفتوحة على الزر — يُرى دون فتح النافذة."""
        try:
            from models import model_orders as mo
            with db(readonly=True) as conn:
                n = mo.count_open(conn)
        except Exception:
            n = 0
        self.btn_orders.setText(f"📝 الطلبات ({n})" if n else "📝 الطلبات")

    def open_orders(self, preset=None, order_id=None):
        """نافذة الطلبات: تسجيل طلب عميل بالصور، والطلبات المحفوظة."""
        try:
            from ui.model_orders_dialog import ModelOrdersDialog
            self._orders_dlg = ModelOrdersDialog(
                self, self.user, order_id=order_id, preset_models=preset)
            self._orders_dlg.exec_()
        except Exception as e:
            err(self, e)
        finally:
            self._orders_dlg = None
            self._orders_badge()

    def open_link(self):
        """نافذة رابط المدير: توليده ونسخه ونوعه ورمز دخوله."""
        try:
            from ui.models_link_dialog import ModelsLinkDialog
            # 5.9: لا تُفتح إلا برمز المدير (إن ضبطه) — فلا يعبث بها المستخدم
            if not ModelsLinkDialog.allowed(self, self.user):
                return
            ModelsLinkDialog(self, self.user).exec_()
        except Exception as e:
            err(self, e)

    def print_catalog(self):
        """يطبع الدليل **كما يظهر على الشاشة**.

        الموديلات المطوية تُطبع سطراً واحداً بإجمالياتها، والموسّعة
        تُطبع بفروعها — فالورقة تطابق ما يراه المستخدم.
        """
        try:
            from services import print_manager
            if self.search.text().strip():
                return self._print_as_shown(
                    "الوارد من التصنيع" if self.by_date.isChecked()
                    else "دليل الموديلات")
            if self.by_date.isChecked():
                # وضع التاريخ يطبع ورقته هو: الوارد ومع من كل قطعة
                print_manager.preview_document(
                    self, "models_received", 0,
                    date_from=dstr(self.d_from), date_to=dstr(self.d_to),
                    mode=self._view(),
                    sort=self._sort())
                return
            print_manager.preview_document(
                self, "models_catalog", 0,
                mode=self._view(),
                sort=self._sort(),
                expanded=self._expanded_models())
        except Exception as e:
            err(self, e)
