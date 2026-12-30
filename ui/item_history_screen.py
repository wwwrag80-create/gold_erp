# -*- coding: utf-8 -*-
"""شاشة حركة الطقم (Item History Movement) — رقابية.

بحث بالباركود، تعرض جدولاً زمنياً لكل حركات الطقم (توريد، مبيعات،
مرتجع، تسوية) مع نوع الحركة والتاريخ والجهة المقابلة والأوزان التفصيلية
ونوع الطقم — وبطاقة تفاصيله (المقيد والقائم والذهب والفصوص والأحجار ومكانه
الآن). أو بحثٌ بالوزن المقيد أو القائم: الأطقم الأقرب إليه أولاً (5.2.4).
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import karat_view as kv
from models import inventory

from ui.widgets.common import (big_label, date_edit, dstr, err, fill,
                               make_table, title_label)
from services import numfmt as _nf

COLS = ["نوع الحركة", "التاريخ", "الجهة المقابلة", "الذهب", "الفصوص",
        "الأحجار", "الوزن المقيد", "في الخزنة بعدها", "نوع الطقم"]
# البحث بالوزن (5.2.4): الأطقم الأقرب إلى الوزن المكتوب
NEAR_COLS = ["الباركود", "الموديل", "الوزن المقيد", "الوزن القائم",
             "الذهب", "الفصوص", "الأحجار", "الفرق", "مكانه الآن"]
MODES = [("no", "الباركود"), ("reg", "الوزن المقيد"),
         ("standing", "الوزن القائم")]
# بطاقة تفاصيل الطقم: (المفتاح، العنوان)
CARD = [("reg", "الوزن المقيد"), ("standing", "الوزن القائم"),
        ("gold", "الذهب"), ("small", "الفصوص"), ("big", "الأحجار"),
        ("model_no", "الموديل"), ("where", "مكانه الآن")]
# 5.11.3: سطرٌ ثانٍ في البطاقة — دفعة التوريد ومرجعها (كانا مدفونين في عمود
# «الجهة المقابلة» الضيّق فيُقصّان)
CARD2 = [("batch", "دفعة التوريد"), ("bdate", "تاريخ التوريد"),
         ("ref", "اسم المرجع")]
PHOTO_PX = 150


class TurnoverPanel(QtWidgets.QFrame):
    """لوحة تحليل دوران — تعرض أطقمها وعدد مرات حركتها."""

    """لوحة دوران: مربع بارز أعلاه وجدول تفصيلي أسفله."""

    def __init__(self, title, hint):
        self.title_text = title
        super().__init__()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(4)

        box = QtWidgets.QFrame()
        box.setObjectName("statPanel")
        # (5.12.19) أدنى ارتفاعٍ لا ارتفاعٌ ثابت: العنوان والوصف يلتفّان
        # سطرين على الشاشة الضيّقة، والثابت كان يقصّهما مع الرقم
        box.setMinimumHeight(104)
        box.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                          QtWidgets.QSizePolicy.Minimum)
        bl = QtWidgets.QVBoxLayout(box)
        t = QtWidgets.QLabel(title)
        t.setObjectName("panelTitle")
        t.setAlignment(QtCore.Qt.AlignCenter)
        t.setWordWrap(True)
        self.value = QtWidgets.QLabel("—")
        self.value.setObjectName("panelValue")
        self.value.setAlignment(QtCore.Qt.AlignCenter)
        self.sub = QtWidgets.QLabel(hint)
        self.sub.setObjectName("panelSub")
        self.sub.setAlignment(QtCore.Qt.AlignCenter)
        self.sub.setWordWrap(True)
        bl.addWidget(t)
        bl.addWidget(self.value)
        bl.addWidget(self.sub)
        lay.addWidget(box)

        self.toggle = kit.PushButton("إخفاء الجدول")
        self.toggle.setObjectName("ghost")
        self.toggle.clicked.connect(self._toggle)
        lay.addWidget(self.toggle)

        self.table = make_table()
        lay.addWidget(self.table, 1)

    def _toggle(self):
        vis = not self.table.isVisible()
        self.table.setVisible(vis)
        self.toggle.setText("إخفاء الجدول" if vis else "إظهار الجدول")

    def fill_panel(self, data):
        self.value.setText(
            f"{data['count']} طقم  ·  "
            f"{_nf.f2(kv.g(data['total_reg']))} {kv.unit()}")
        # لوحات الصادر تعرض «البائع» (من أخذ الطقم)، ولوحات الوارد
        # تعرض «المُرجِع» (من أعاده) — كلٌّ بما يناسب طبيعته.
        ret = "مرتجعة" in (self.title_text or "")
        key = "returner" if ret else "buyer"
        fill(self.table,
             ["الباركود", "المُرجِع" if ret else "البائع",
              "الوزن المقيد", "الوزن القائم"],
             [(i["wo"], i.get(key) or "—",
               f"{_nf.f2(kv.g(i['reg']))}", f"{_nf.f2(kv.g(i['standing']))}")
              for i in data["items"]])


class ItemHistoryScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user

        # نوع البحث (5.2.4): بالباركود كالعادة، أو بالوزن المقيد أو
        # القائم — فتظهر أرقام الباركود الأقرب إلى الوزن المكتوب
        self.mode = kit.ComboBox()
        for key, label in MODES:
            self.mode.addItem(label, key)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.search = kit.LineEdit()
        self.search.setPlaceholderText("أدخل الباركود (مثال: 1)…")
        self.search.returnPressed.connect(self.load)
        btn = kit.PushButton("بحث")
        btn.clicked.connect(self.load)
        # 5.12.27: بطاقة الطقم للطباعة — صورته كبيرةً وتحتها لوحة بياناته
        self.btn_print = kit.PushButton("🖨 طباعة بطاقة الطقم")
        self.btn_print.setToolTip(
            "ورقةٌ واحدة: صورة الطقم كبيرةً بارزة، وتحتها لوحة بياناته")
        self.btn_print.clicked.connect(self.print_card)
        self.btn_print.setEnabled(False)
        self._wo_id = None

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("البحث بـ:"))
        top.addWidget(self.mode)
        top.addWidget(self.search, 1)
        top.addWidget(btn)
        top.addWidget(self.btn_print)

        self.info = big_label()
        # بطاقة تفاصيل الطقم: أوزانه وذهبه وفصوصه وأحجاره ومكانه الآن
        self.card = QtWidgets.QFrame()
        self.card.setObjectName("card")
        cg = QtWidgets.QGridLayout(self.card)
        cg.setContentsMargins(10, 6, 10, 6)
        cg.setHorizontalSpacing(18)
        cg.setVerticalSpacing(2)
        self.card_vals = {}
        for c, (key, title) in enumerate(CARD):
            t = QtWidgets.QLabel(title)
            t.setObjectName("cardSub")
            v = QtWidgets.QLabel("—")
            v.setObjectName("big" if key != "where" else "")
            v.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            cg.addWidget(t, 0, c)
            cg.addWidget(v, 1, c)
            self.card_vals[key] = v
        for c, (key, title) in enumerate(CARD2):
            t = QtWidgets.QLabel(title)
            t.setObjectName("cardSub")
            v = QtWidgets.QLabel("—")
            v.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            v.setWordWrap(True)
            span = 3 if key == "ref" else 2
            col = {"batch": 0, "bdate": 2, "ref": 4}[key]
            cg.addWidget(t, 2, col, 1, span)
            cg.addWidget(v, 3, col, 1, span)
            self.card_vals[key] = v
        f = self.card_vals["ref"].font()
        f.setBold(True)
        self.card_vals["ref"].setFont(f)
        cg.setColumnStretch(len(CARD) - 1, 1)
        # 5.11.3: صورة الموديل بجوار البطاقة — النقر يكبّرها
        self.photo = QtWidgets.QLabel()
        self.photo.setFixedSize(PHOTO_PX, PHOTO_PX)
        self.photo.setAlignment(QtCore.Qt.AlignCenter)
        self.photo.setObjectName("card")
        self.photo.setCursor(QtCore.Qt.PointingHandCursor)
        self.photo.setToolTip("انقر لتكبير صورة الموديل")
        self.photo.mousePressEvent = lambda _e: self._open_photo()
        self._photo_model = ""
        cg.addWidget(self.photo, 0, len(CARD), 4, 1)
        self.card.hide()
        self.table = make_table()
        self.table.setProperty(
            "emptyText", "اكتب الباركود ثم اضغط «بحث» أو Enter — تظهر "
            "حركة الطقم كاملةً")
        self.table.cellDoubleClicked.connect(self._open_near)
        self._near = []

        hist = QtWidgets.QWidget()
        hl = QtWidgets.QVBoxLayout(hist)
        hl.addLayout(top)
        hl.addWidget(self.info)
        hl.addWidget(self.card)
        hl.addWidget(self.table, 1)

        # ── تبويب تحليلات دوران المخزون ──
        self.d_from = date_edit()
        self.d_from.setDate(QtCore.QDate.currentDate().addYears(-1))
        self.d_to = date_edit()
        btn_run = kit.PushButton("تحديث اللوحات")
        btn_run.clicked.connect(self.load_turnover)
        btn_print = kit.PushButton("🖨 طباعة تقرير الدوران")
        btn_print.clicked.connect(self.print_turnover)
        filt = QtWidgets.QHBoxLayout()
        filt.addWidget(QtWidgets.QLabel("من:"))
        filt.addWidget(self.d_from)
        filt.addWidget(QtWidgets.QLabel("إلى:"))
        filt.addWidget(self.d_to)
        filt.addWidget(btn_run)
        filt.addWidget(btn_print)
        filt.addStretch(1)

        # ست لوحات في شبكة **لوحتين بكل سطر** — فيتسع جدول كل لوحة
        # لعرض تفاصيلها بدل انكماشها إلى عمود ضيق.
        self.panels = {}
        sec1 = QtWidgets.QGroupBox("القسم الأول — الأطقم المباعة (الصادر)")
        g1 = QtWidgets.QGridLayout(sec1)
        g1.setHorizontalSpacing(8)
        g1.setVerticalSpacing(8)
        sec2 = QtWidgets.QGroupBox(
            "القسم الثاني — المرتجعة والمخزون المتاح (الوارد)")
        g2 = QtWidgets.QGridLayout(sec2)
        g2.setHorizontalSpacing(8)
        g2.setVerticalSpacing(8)

        OUT_KEYS = ("first_sale", "resold_few", "resold_many")
        i_out = i_in = 0
        for key, title, hint in inventory.TURNOVER_PANELS:
            pnl = TurnoverPanel(title, hint)
            self.panels[key] = pnl
            if key in OUT_KEYS:
                g1.addWidget(pnl, i_out // 2, i_out % 2)
                i_out += 1
            else:
                g2.addWidget(pnl, i_in // 2, i_in % 2)
                i_in += 1
        for g in (g1, g2):
            g.setColumnStretch(0, 1)
            g.setColumnStretch(1, 1)

        turn = QtWidgets.QWidget()
        tl = QtWidgets.QVBoxLayout(turn)
        tl.addLayout(filt)
        tl.addWidget(sec1, 1)
        tl.addWidget(sec2, 1)

        tabs = QtWidgets.QTabWidget()
        tabs.addTab(hist, "سجل حركة الطقم")
        tabs.addTab(turn, "تحليلات دوران المخزون")
        # لوحات الدوران آلاف الأسطر — تُقرأ حين يُفتح تبويبها لا مع فتح
        # الشاشة (4.80: كانت نصف ثانيةٍ تُدفع قبل ظهور الشاشة كل مرة)
        self.tabs = tabs
        self._turn_stale = True
        from ui.widgets import plan_tabs
        plan_tabs.inner(tabs, "حركة الطقم")
        tabs.currentChanged.connect(self._tab_changed)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label(
            "حركة الطقم — السجل الزمني وتحليلات الدوران"))
        lay.addWidget(tabs, 1)

    def _w(self, v):
        """وزن مخزَّن بمكافئ 18 ← معروضاً بعيار المصنع."""
        if v == "" or v is None:
            return ""
        try:
            return _nf.f2(kv.g(float(v)))
        except (TypeError, ValueError):
            return str(v)

    def open_for_wo(self, wo_no):
        """يفتح تاريخ باركودٍ بعينه — من شريط الأوامر الموحّد."""
        self.mode.setCurrentIndex(0)
        self.search.setText(str(wo_no or "").strip())
        self.load()

    def _mode_changed(self, _i=0):
        key = self.mode.currentData()
        self.search.setPlaceholderText(
            "أدخل الباركود (مثال: 1)…" if key == "no" else
            f"أدخل {self.mode.currentText()} ({kv.unit()}) — تظهر الأطقم"
            " الأقرب إليه…")
        self.search.setFocus()

    def _set_photo(self, model_no):
        """صورة الموديل مصغّرةً في البطاقة — أو «لا صورة»."""
        self._photo_model = str(model_no or "").strip()
        pm = None
        if self._photo_model:
            try:
                from models import models_catalog as mc
                path = mc.image_path(self._photo_model)
                if path:
                    from PyQt5 import QtGui
                    pm = QtGui.QPixmap()
                    data = b""
                    try:
                        from services import models_web
                        data, _ct = models_web.thumb(str(path), 320)
                    except Exception:
                        data = b""
                    if not (data and pm.loadFromData(data)):
                        pm = QtGui.QPixmap(str(path))
                    if pm.isNull():
                        pm = None
            except Exception:
                pm = None
        if pm is None:
            self.photo.clear()
            self.photo.setText("لا صورة\nلهذا الموديل" if self._photo_model
                               else "بلا موديل")
            self.photo.setCursor(QtCore.Qt.ArrowCursor)
            return
        self.photo.setText("")
        self.photo.setPixmap(pm.scaled(
            PHOTO_PX - 8, PHOTO_PX - 8, QtCore.Qt.KeepAspectRatio,
            QtCore.Qt.SmoothTransformation))
        self.photo.setCursor(QtCore.Qt.PointingHandCursor)

    def _open_photo(self):
        if not self._photo_model:
            return
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self, self._photo_model)
        except Exception as e:
            err(self, e)

    def _fill_batch(self, rows):
        """دفعة التوريد ومرجعها من سطر «توريد» في السجل (5.11.3)."""
        b = next((r.get("batch") for r in rows
                  if r.get("kind") == "توريد" and r.get("batch")), None)
        supply = next((r for r in rows if r.get("kind") == "توريد"), None)
        if b:
            from models import supply_docs as _sd
            name = f"{_sd.NAME} {b['no']}" if b.get("no") else "دفعة توريد"
            self.card_vals["batch"].setText(f"{name} · {b.get('count', 0)} طقم")
            self.card_vals["bdate"].setText(b.get("date") or "—")
            self.card_vals["ref"].setText(b.get("ref") or "— بلا مرجع —")
        else:
            self.card_vals["batch"].setText(
                (supply or {}).get("party") or "—")
            self.card_vals["bdate"].setText((supply or {}).get("date") or "—")
            self.card_vals["ref"].setText("—")

    def _fill_card(self, d):
        """بطاقة التفاصيل من `models.set_lookup.details`."""
        self._set_photo(d.get("model_no"))
        for key, v in self.card_vals.items():
            if key in ("batch", "bdate", "ref"):
                continue
            if key == "where":
                w = d["where"]
                txt = w["label"]
                if w.get("invoice_no"):
                    txt += f" · {w['invoice_no']}"
                v.setText(txt)
            elif key == "model_no":
                v.setText(d["model_no"] or "—")
            else:
                v.setText(f"{_nf.f2(kv.g(d[key]))}")
        self.card.show()

    def _set_printable(self, wo_id=None):
        self._wo_id = wo_id
        self.btn_print.setEnabled(bool(wo_id))

    def print_card(self):
        """بطاقة الطقم المعروض: صورته كبيرةً ثم لوحة بياناته (5.12.27)."""
        if not self._wo_id:
            return
        try:
            from services import print_manager
            print_manager.preview_document(self, "set_card", self._wo_id)
        except Exception as e:
            err(self, e)

    def load(self):
        self._set_printable(None)
        if self.mode.currentData() != "no":
            return self.load_near()
        no = self.search.text().strip()
        if not no:
            return
        # 5.11.18: الطقم في السنوات السابقة — حركته هناك تُلحق بحركته هنا،
        # وإن لم يكن في هذه السنة تُعرض حركته السابقة وحدها
        try:
            from services import year_db
            prev = year_db.prev_years_history(no)
        except Exception:
            prev = []
        try:
            with db(readonly=True) as conn:
                try:
                    wo, rows = inventory.item_history(conn, no)
                except ValueError:
                    if not prev:
                        raise
                    return self._show_prev_only(no, prev)
                st = None
                if not wo["is_bulk"]:
                    from models import wo_moves
                    st = wo_moves.state(conn, wo)
                from models import set_lookup
                det = set_lookup.details(conn, wo)
            self._near = []
            self._fill_card(det)
            self._fill_batch(rows)
            self._set_printable(wo["id"])
            where = ""
            if st is not None:
                # 4.82: كم منه في الخزنة وكم عند الجهات — بيعُ جزءٍ يُرى
                where = (f"  ·  في الخزنة {_nf.f2(kv.g(st['rem']))} · عند الجهات"
                         f" {_nf.f2(kv.g(st['out']))} {kv.unit()}")
            self.info.setText(
                f"الطقم {wo['work_order_no']}  ·  النوع: {wo['item_type'] or '—'}"
                f"  ·  الوزن المقيد: "
                f"{_nf.f2(kv.g(wo['registered_weight']))} {kv.unit()}"
                f"  ·  الحالة: {'بالمخزون' if wo['status'] == 'in_stock' else 'خارج/مباع'}"
                + where)
            # 4.85: رقم الفاتورة بجانب الجهة، والحركة التي لا تسمح بها
            # حالتها مُعلَّمة — رسالة الرفض تُحيل إليها بأرقام فواتيرها
            data = [(r["kind"] + (" ⚠ غير منتظمة" if r.get("bad") else ""),
                     r["date"],
                     r["party"] + (f" · {r['inv']}" if r.get("inv") else ""),
                     self._w(r["gold"]),
                     self._w(r["small"]), self._w(r["big"]), self._w(r["reg"]),
                     self._w(r.get("left", "")), r["type"]) for r in rows]
            data = self._prev_rows(prev) + data
            fill(self.table, COLS, data)
            # 5.11.3: التاريخ والأرقام بقدر نصّها، و«الجهة المقابلة» (وفيها
            # فاتورة الوارد ومرجعها) تأخذ الباقي — فلا يُقصّ شيء
            hh = self.table.horizontalHeader()
            for c in range(self.table.columnCount()):
                hh.setSectionResizeMode(
                    c, QtWidgets.QHeaderView.Stretch if c == 2
                    else QtWidgets.QHeaderView.ResizeToContents)
        except Exception as e:
            self.info.setText("")
            self.card.hide()
            self.table.setRowCount(0)
            err(self, e)

    def _prev_rows(self, prev):
        """صفوف الطقم في السنوات السابقة (الأقدم أولاً) — بعلامة سنتها."""
        out = []
        for h in reversed(prev or []):
            for r in h["rows"]:
                out.append((f"[{h['label']}] " + r["kind"], r["date"],
                            r["party"] + (f" · {r['inv']}" if r.get("inv") else ""),
                            self._w(r["gold"]), self._w(r["small"]),
                            self._w(r["big"]), self._w(r["reg"]),
                            self._w(r.get("left", "")), r["type"]))
        return out

    def _show_prev_only(self, no, prev):
        """رقمٌ ليس في هذه السنة: حركته في السنوات السابقة وحدها."""
        last = prev[0]
        wo = last["wo"]
        self.card.hide()
        self.info.setText(
            f"الطقم {no} — ليس في سنة العمل هذه؛ حركته في {last['label']}"
            f"  ·  الموديل: {wo.get('model_no') or '—'}  ·  الوزن المقيد: "
            f"{_nf.f2(kv.g(float(wo.get('registered_weight') or 0)))} {kv.unit()}"
            "  ·  يُدخل هذه السنة من «الأرصدة الافتتاحية» برقمه فتظهر بياناته")
        fill(self.table, COLS, self._prev_rows(prev))

    def load_near(self):
        """الأطقم الأقرب إلى الوزن المكتوب — الأقرب أولاً. نقرةٌ مزدوجة
        على طقمٍ تفتح حركته."""
        txt = self.search.text().strip().replace("٫", ".").replace(",", ".")
        if not txt:
            return
        try:
            v = float(txt.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩",
                                                  "0123456789")))
        except ValueError:
            err(self, ValueError("اكتب الوزن رقماً (مثال: 12.5)"))
            return
        try:
            from models import set_lookup
            with db(readonly=True) as conn:
                rows = set_lookup.near_weight(
                    conn, kv.store(v), self.mode.currentData(), limit=40)
            self._near = [r["work_order_no"] for r in rows]
            self.card.hide()
            self.info.setText(
                f"أقرب {len(rows)} طقماً إلى {self.mode.currentText()} "
                f"{_nf.f2(v)} {kv.unit()} — الأقرب أولاً · نقرةٌ مزدوجة على"
                " طقمٍ تفتح حركته وتفاصيله")
            data = [(r["work_order_no"], r["model_no"] or "—",
                     self._w(r["reg"]), self._w(r["standing"]),
                     self._w(r["gold"]), self._w(r["small"]),
                     self._w(r["big"]), self._w(r["diff"]),
                     r["where"]["label"]) for r in rows]
            fill(self.table, NEAR_COLS, data)
            # «مكانه الآن» يأخذ باقي العرض فيُقرأ اسم الجهة كاملاً
            self.table.horizontalHeader().setSectionResizeMode(
                len(NEAR_COLS) - 1, QtWidgets.QHeaderView.Stretch)
        except Exception as e:
            self.info.setText("")
            self.table.setRowCount(0)
            err(self, e)

    def _open_near(self, row, _col=0):
        if not self._near or not (0 <= row < len(self._near)):
            return
        self.open_for_wo(self._near[row])

    def load_turnover(self):
        """يحدّث اللوحات الأربع من التتبّع الفردي لأرقام الباركود."""
        try:
            with db(readonly=True) as conn:
                data = inventory.turnover_all(
                    conn, dstr(self.d_from), dstr(self.d_to))
            for key, pnl in self.panels.items():
                pnl.fill_panel(data[key])
            self._turn_stale = False
        except Exception as e:
            err(self, e)

    def print_turnover(self):
        from services import print_manager
        """تقرير رسمي بأربعة جداول مستقلة وإجمالياتها."""
        try:
                        print_manager.preview_document(
                self, "turnover", 0,
                date_from=dstr(self.d_from), date_to=dstr(self.d_to))
        except Exception as e:
            err(self, e)

    def _tab_changed(self, i):
        if i == 1 and self._turn_stale:
            self.load_turnover()

    def refresh(self):
        if self.tabs.currentIndex() == 1:
            self.load_turnover()
        else:
            self._turn_stale = True
