# -*- coding: utf-8 -*-
"""ربحية الموديل — أيّ موديلٍ يكسب المصنع، وأيّه مالٌ راكد.

**السؤال الذي تجيبه**: النظام يعرف كم طقماً أُنتج من كل موديل وكم
بِيع، ولم يكن يعرف **كم كسب** منه. فقرار «أيّ موديلٍ نُكثر منه» كان
يُتّخذ بالانطباع: ما يُرى يخرج كثيراً — وهو قد يكون كثيرَ الخروج
قليلَ الأجرة.

لوحان: **ما كسب** (من الفواتير، والمرتجع مطروح)، و**ما لم يُبَع بعد**
(من المخزون، بأجرته المتوقَّعة) — فالسؤالان مختلفان ولكلٍّ جدوله.

قراءة محضة: لا تكتب رقماً ولا تُنشئ قيداً.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import model_profit as mp
from services import karat_view as kv
from ui.widgets.common import (Card, big_label, date_edit, dstr, err,
                               fill, make_table, run_bg, tab_widget,
                               title_label)
from ui.widgets.table_tools import enhance as _enhance
from ui.widgets.model_pic import TopModel, fill_table_pics
from services import numfmt as _nf


def _cols():
    """أعمدة الجدول — بلا تفصيل الأجور بطلب صاحب النظام.

    حُذفت ثلاثة أعمدة (صافي الأجور · متوسط أجرة الجرام · حصته من
    الأجور): الجدول صار يقرأ **الحركة** — كم خرج وكم رجع وكم بقي
    وزناً وحجراً. وإجماليات الأجور للمصنع كله باقيةٌ في اللوحات
    أعلاه. 5.12.9: صورة الموديل بجانبه.
    5.12.89 بطلب صاحب النظام: **رقم الموديل · العدد (قطعه بلا تكرار) ·
    المباع (كم في الخارج) · المخزون (الموجود حالياً)** — والعدد مجموعهما
    في كل صف (`model_profit.by_stock`).
    """
    u = kv.unit()
    return ["الصورة", "رقم الموديل", "العدد", "المباع (في الخارج)",
            "المخزون (الموجود حالياً)", f"وزن المباع ({u})", "فصوص", "أحجار"]


def _counts(r):
    """(العدد، المباع، المخزون) — والرقم التجميعي رصيدٌ بالوزن لا قطع."""
    if r.get("by_weight"):
        return "بالوزن", "—", "—"
    return r["pieces"], r["outside"], r["count"]


def _cols_unsold():
    return ["الموديل", "أطقم في المخزن", f"الوزن ({kv.unit()})",
            "متوسط أجرة الجرام", "أجرة لم تُحصَّل بعد (ريال)"]


class ModelProfitScreen(QtWidgets.QWidget):
    def __init__(self, user, embedded=False):
        super().__init__()
        self.user = user
        self.rows = []
        self.to = None                   # آخر الفترة المعروضة في الجدول

        self.d_from = date_edit()
        self.d_from.setDate(QtCore.QDate(QtCore.QDate.currentDate().year(),
                                         1, 1))
        self.d_to = date_edit()
        # 5.12.88: الأصل كل الفترات من أول حركة (وفي السنة الجديدة: مع ما
        # قبلها) — حتى يختار المستخدم تاريخاً بنفسه
        self._all = True
        self.d_from.dateChanged.connect(self._picked)
        self.btn_all = kit.PushButton("كل الفترات")
        self.btn_all.setObjectName("ghost")
        self.btn_all.setToolTip("من أول حركةٍ مسجّلة — ومعها السنوات السابقة")
        self.btn_all.clicked.connect(self.load_all)
        btn = kit.PushButton("📊 إعداد التقرير")
        btn.clicked.connect(self.load)
        btn_copy = kit.PushButton("📋 نسخ الجدول")
        btn_copy.setObjectName("ghost")
        btn_copy.clicked.connect(self.copy_table)

        # 5.12.92: كشف ربحية الموديلات — بصورٍ كبيرة وخمسة أعمدة
        btn_print = kit.PushButton("👁 معاينة وطباعة")
        btn_print.setToolTip("كشف «ربحية الموديلات» كما يظهر في الجدول الآن")
        btn_print.clicked.connect(self.print_report)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("من:"))
        top.addWidget(self.d_from)
        top.addWidget(QtWidgets.QLabel("إلى:"))
        top.addWidget(self.d_to)
        top.addWidget(self.btn_all)
        top.addWidget(btn)
        top.addWidget(btn_print)
        top.addWidget(btn_copy)
        top.addStretch(1)

        self.c_models = Card("موديلات بِيع منها", "خلال الفترة")
        self.c_count = Card("عدد القطع", "المباع + المخزون — بلا تكرار")
        self.c_wages = Card("صافي الأجور", "بعد طرح المرتجع")
        self.c_avg = Card("متوسط أجرة الجرام", "للمصنع كله")
        # 5.12.9: الأعلى مبيعاً بالصافي — بصورته بجانب اسمه
        self.c_top = TopModel("الأكثر مبيعاً")
        tiles = QtWidgets.QHBoxLayout()
        for c in (self.c_models, self.c_count, self.c_wages, self.c_avg):
            tiles.addWidget(c)
        tiles.addWidget(self.c_top, 2)

        self.table = make_table()
        _enhance(self.table, key="model_profit_v6")
        self.table_unsold = make_table()
        _enhance(self.table_unsold, key="model_unsold")
        self.state = big_label("اضغط «إعداد التقرير» — كل الفترات، أو اختر"
                               " فترةً قبله.")

        tabs = tab_widget()
        tabs.addTab(self.table, "الموديلات: العدد · المباع · المخزون")
        tabs.addTab(self.table_unsold, "ما لم يُبَع بعد (من المخزن)")

        lay = QtWidgets.QVBoxLayout(self)
        if not embedded:
            lay.addWidget(title_label("ربحية الموديل — أين يكسب المصنع"))
        intro = QtWidgets.QLabel(
            "مصدر الربح في مصنع ذهب هو الأجرة لا الذهب: الذهب يدخل "
            "ويخرج بوزنه (انتقال أصلٍ لا بيع)، والمكسب أجرةُ التصنيع على "
            "كل جرام. فالأجرة هنا مقروءةٌ من بنود الفواتير المباعة فعلاً "
            "— لا المقدَّرة وقت الإنتاج — والمرتجع مطروح.")
        intro.setObjectName("cardSub")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        lay.addLayout(top)
        lay.addLayout(tiles)
        lay.addWidget(self.state)
        lay.addWidget(tabs, 1)
        note = QtWidgets.QLabel(
            "«العدد» قطع الموديل كلها بلا تكرار: الطقم الذي خرج ورجع مراتٍ "
            "يُعدّ مرةً واحدة. و«المباع» كم منها في الخارج الآن، و«المخزون» "
            "الموجود في الخزنة حالياً — العدد = المباع + المخزون في كل صف، "
            "حتى تاريخ «إلى». والطقم الذي تُدخله رصيداً افتتاحياً في سنةٍ "
            "جديدة هو نفسه فلا يُعدّ مرتين.\n"
            "«ما لم يُبَع بعد» أجرةٌ متوقَّعة لا محقَّقة: هي ما كان المصنع "
            "سيكسبه لو بِيع ما في المخزن بأجرته المسجّلة — تُقرأ لقياس "
            "الركود، ولا تدخل في أي قائمة دخل.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

    def load(self):
        """يقرأ في خيطٍ جانبي — والواجهة تبقى حيّة.

        **الخلل الذي عولج**: القراءة كانت تجري داخل `busy` على خيط
        الواجهة. و`busy` يُظهر مؤشر انتظارٍ لكنه لا يُدير حلقة
        الأحداث، فما دام الاستعلام جارياً لا تُرسم النافذة: يراها
        ويندوز معلَّقةً فيرسمها **سوداء** ويقول «لا يستجيب». وهو ما
        وقع عند الضغط على «إعداد التقرير» على دفترٍ حقيقي: الاستعلام
        يمسح كل بنود الفواتير وكل أوامر التشغيل، وعلى مصنعٍ بآلاف
        الموديلات يطول. الآن يجري جانباً وحلقةُ الأحداث تعمل.
        """
        d1, d2 = dstr(self.d_from), dstr(self.d_to)
        every = self._all

        def _read():
            from models import model_years as my
            with db(readonly=True) as conn:
                first = my.first_day(conn)
                a = min(first or d2, d2) if every else d1
                return mp.by_stock(conn, a, d2), mp.unsold(conn), a

        ok, out, ex = run_bg(_read, parent=self,
                             text="جارٍ حساب ربحية الموديلات…",
                             stage="ربحية الموديل", timeout=120.0)
        if ex:
            err(self, ex)
            return
        if not ok:
            self.state.setText(
                "تأخّر الحساب أكثر من دقيقتين — ضيّق الفترة وأعد المحاولة.")
            return
        self.rows, unsold, a = out
        self.to = d2
        if every:
            self.d_from.blockSignals(True)
            self.d_from.setDate(QtCore.QDate.fromString(a, "yyyy-MM-dd"))
            self.d_from.blockSignals(False)
        t = mp.totals(self.rows)
        data = [("", r["model"], *_counts(r),
                 f"{_nf.f2(kv.g(r['net_weight']))}",
                 f"{_nf.f2(kv.g(r['small_stones']))}",
                 f"{_nf.f2(kv.g(r['big_stones']))}") for r in self.rows]
        if data:
            data.append(("", "الإجمالي", *_counts(t),
                         f"{_nf.f2(kv.g(t['net_weight']))}",
                         f"{_nf.f2(kv.g(t['small_stones']))}",
                         f"{_nf.f2(kv.g(t['big_stones']))}"))
        cols = _cols()
        fill(self.table, cols, data)
        self._bold_last(self.table, len(data))
        fill_table_pics(self.table, 0, [r["model"] for r in self.rows] + [""])
        # عناوين الأعداد و«وزن المباع» تُقرأ كاملةً لا مقصوصة
        fm = self.table.horizontalHeader().fontMetrics()
        for c in range(2, len(cols) - 2):
            need = fm.horizontalAdvance(cols[c]) + 40
            self.table.setColumnWidth(c, max(self.table.columnWidth(c), need))
        fill(self.table_unsold, _cols_unsold(),
             [(u["model"], u["count"], f"{_nf.f2(kv.g(u['weight']))}",
               f"{_nf.f2(u['wage_per_gram'])}", f"{_nf.f2(u['potential'])}")
              for u in unsold])

        self.c_models.set_value(f"{t['sold_models']:,}",
                                f"من {t['models']:,} موديلاً")
        self.c_count.set_value(f"{t['pieces']:,}",
                               f"في الخارج {t['outside']:,} + في المخزون "
                               f"{t['count']:,}")
        self.c_wages.set_value(f"{_nf.f2(t['wages'])}", "ريال")
        self.c_avg.set_value(f"{_nf.f2(t['avg_wage'])}",
                             f"ريال لكل {kv.unit()}")
        best = next((r for r in self.rows if r["outside"] > 0), None)
        self.c_top.set_model(
            best["model"] if best else "",
            (f"في الخارج {best['outside']:,} · في المخزون "
             f"{best['count']:,} · {_nf.f2(kv.g(best['net_weight']))}"
             f" {kv.unit()} · أجوره {_nf.f2(best['wages'])} ريال")
            if best else "")
        idle = sum(u["potential"] for u in unsold)
        self.state.setText(
            f"{t['sold_models']:,} موديلاً بِيع منه خلال الفترة · صافي أجوره "
            f"{_nf.f2(t['wages'])} ريال"
            + (f"   |   وفي المخزن أجرةٌ لم تُحصَّل بعد: {_nf.f2(idle)} ريال"
               if idle else ""))

    def _picked(self, *_):
        """اختار المستخدم بداية الفترة بنفسه."""
        self._all = False

    def load_all(self):
        """من أول حركةٍ مسجّلة إلى التاريخ المختار."""
        self._all = True
        self.load()

    def _bold_last(self, table, n):
        """صف الإجمالي يُميَّز: العين تلتقطه قبل أن تقرأ الأرقام."""
        if n < 1:
            return
        for c in range(table.columnCount()):
            it = table.item(n - 1, c)
            if it is None:
                continue
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            try:
                __import__("ui.widgets.common", fromlist=["x"]).style_total_item(it)
            except Exception:
                pass

    def shown_rows(self):
        """صفوف الجدول كما تُرى الآن: ما أبقاه البحث، وبالترتيب المعروض."""
        by = {str(r["model"]): r for r in self.rows}
        out, t = [], self.table
        for v in range(t.rowCount()):
            i = t.verticalHeader().logicalIndex(v)
            it = t.item(i, 1)
            r = by.pop(it.text(), None) if it is not None \
                and not t.isRowHidden(i) else None
            if r is not None:
                out.append(r)
        return out

    def print_report(self):
        """كشف «ربحية الموديلات» — بلا إعدادٍ قبله: يُعدّ أولاً ثم يُطبع."""
        if not self.rows:
            self.load()
        rows = self.shown_rows()
        if not rows:
            err(self, "لا موديلات في الجدول لطباعتها")
            return
        from services import print_manager as pm
        from ui.widgets.common import ask_photo_print
        try:
            # 5.12.93: عدد الصور في الصفحة أولاً — كطباعة صور الموديلات
            o = ask_photo_print(
                self, self.user, key="photos.model_profit",
                sheet="كشف ربحية الموديلات", show_min=False,
                per_default=pm.MODEL_PROFIT_PER, per_max=pm.MODEL_PROFIT_MAX,
                describe=lambda v: "ارتفاع كل صورة نحو "
                                   f"{pm.model_profit_photo_mm(v):.0f} ملم")
            if o:
                pm.preview_document(self, "model_profit", 0, rows=rows,
                                    date_to=self.to, per_page=o["per_page"],
                                    with_bg=o["with_bg"])
        except Exception as e:                   # noqa: BLE001
            err(self, e)

    def copy_table(self):
        """ينسخ الجدول نصّاً مفصولاً بجدولات — يُلصق في أي جدول بيانات."""
        if not self.rows:
            return
        out = ["\t".join(_cols()[1:])]
        for r in self.rows:
            out.append("\t".join(str(x) for x in (
                r["model"], *_counts(r),
                round(kv.g(r["net_weight"]), 3),
                round(kv.g(r["small_stones"]), 2),
                round(kv.g(r["big_stones"]), 2))))
        QtWidgets.QApplication.clipboard().setText("\n".join(out))
        self.state.setText("نُسخ الجدول — الصقه في أي جدول بيانات.")

    def refresh(self):
        self.load()
