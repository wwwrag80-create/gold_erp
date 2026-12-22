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


def _cols(before=False):
    """أعمدة الجدول — بلا تفصيل الأجور بطلب صاحب النظام.

    حُذفت ثلاثة أعمدة (صافي الأجور · متوسط أجرة الجرام · حصته من
    الأجور): الجدول صار يقرأ **الحركة** — كم خرج وكم رجع وكم بقي
    وزناً وحجراً. وإجماليات الأجور للمصنع كله باقيةٌ في اللوحات
    أعلاه. 5.12.9: صورة الموديل بجانبه.
    5.12.88 بطلب صاحب النظام: **الموديل وجنبه العدد، والعدد = الوارد +
    المرتجع − المبيعات** — والثلاثة ظاهرةٌ بجانبه فيُعرف من أين جاء
    (`model_profit.by_stock`). و«قبل الفترة» عمودٌ لا يظهر إلا إن بدأت
    الفترة بعد أول حركة، وإلا لم يصحّ الجمع في السطر.
    """
    u = kv.unit()
    return (["الصورة", "الموديل", "العدد"]
            + (["قبل الفترة"] if before else [])
            + ["الوارد (+)", "المرتجع (+)", "المبيعات (−)",
               f"وزن المباع ({u})", "فصوص", "أحجار"])


def _counts(r, before=False):
    """(العدد، [قبل الفترة]، الوارد، المرتجع، المبيعات) — والرقم التجميعي
    رصيدٌ بالوزن لا قطع."""
    if r.get("by_weight"):
        return ("بالوزن",) + ("—",) * (4 if before else 3)
    return ((r["count"],) + ((r["before"],) if before else ())
            + (r["supply"], r["back"], r["out"]))


def _cols_unsold():
    return ["الموديل", "أطقم في المخزن", f"الوزن ({kv.unit()})",
            "متوسط أجرة الجرام", "أجرة لم تُحصَّل بعد (ريال)"]


class ModelProfitScreen(QtWidgets.QWidget):
    def __init__(self, user, embedded=False):
        super().__init__()
        self.user = user
        self.rows = []
        self._before = False                 # عمود «قبل الفترة» معروض؟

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

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("من:"))
        top.addWidget(self.d_from)
        top.addWidget(QtWidgets.QLabel("إلى:"))
        top.addWidget(self.d_to)
        top.addWidget(self.btn_all)
        top.addWidget(btn)
        top.addWidget(btn_copy)
        top.addStretch(1)

        self.c_models = Card("موديلات بِيع منها", "خلال الفترة")
        self.c_count = Card("العدد في الخزنة",
                            "الوارد + المرتجع − المبيعات")
        self.c_wages = Card("صافي الأجور", "بعد طرح المرتجع")
        self.c_avg = Card("متوسط أجرة الجرام", "للمصنع كله")
        # 5.12.9: الأعلى مبيعاً بالصافي — بصورته بجانب اسمه
        self.c_top = TopModel("الأكثر مبيعاً")
        tiles = QtWidgets.QHBoxLayout()
        for c in (self.c_models, self.c_count, self.c_wages, self.c_avg):
            tiles.addWidget(c)
        tiles.addWidget(self.c_top, 2)

        self.table = make_table()
        _enhance(self.table, key="model_profit_v5")
        self.table_unsold = make_table()
        _enhance(self.table_unsold, key="model_unsold")
        self.state = big_label("اضغط «إعداد التقرير» — كل الفترات، أو اختر"
                               " فترةً قبله.")

        tabs = tab_widget()
        tabs.addTab(self.table, "الموديلات: العدد · الوارد · المرتجع ·"
                                " المبيعات")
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
            "«العدد» ما في الخزنة من الموديل: يزيد بالوارد (التوريد) "
            "وبالمرتجع، وينقص بالمبيعات — العدد = الوارد + المرتجع − "
            "المبيعات في كل صف. وعند بدء سنةٍ جديدة يبقى كما هو: الطقم "
            "الذي تُدخله رصيداً افتتاحياً برقم تشغيله لا يُعدّ وارداً "
            "ثانياً.\n"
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
                return (mp.by_stock(conn, a, d2), mp.unsold(conn), a,
                        bool(first) and a > first)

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
        self.rows, unsold, a, later = out
        if every:
            self.d_from.blockSignals(True)
            self.d_from.setDate(QtCore.QDate.fromString(a, "yyyy-MM-dd"))
            self.d_from.blockSignals(False)
        t = mp.totals(self.rows)
        before = self._before = later and any(r["before"] for r in self.rows)
        data = [("", r["model"], *_counts(r, before),
                 f"{_nf.f2(kv.g(r['net_weight']))}",
                 f"{_nf.f2(kv.g(r['small_stones']))}",
                 f"{_nf.f2(kv.g(r['big_stones']))}") for r in self.rows]
        if data:
            data.append(("", "الإجمالي", *_counts(t, before),
                         f"{_nf.f2(kv.g(t['net_weight']))}",
                         f"{_nf.f2(kv.g(t['small_stones']))}",
                         f"{_nf.f2(kv.g(t['big_stones']))}"))
        cols = _cols(before)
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
        self.c_count.set_value(f"{t['count']:,}",
                               (f"قبل الفترة {t['before']:,} · " if before
                                else "")
                               + f"وارد {t['supply']:,} + مرتجع "
                                 f"{t['back']:,} − مبيعات {t['out']:,}")
        self.c_wages.set_value(f"{_nf.f2(t['wages'])}", "ريال")
        self.c_avg.set_value(f"{_nf.f2(t['avg_wage'])}",
                             f"ريال لكل {kv.unit()}")
        best = next((r for r in self.rows if r["out"] > r["back"]), None)
        self.c_top.set_model(
            best["model"] if best else "",
            (f"مبيعات {best['out']:,} · مرتجع {best['back']:,} · في الخزنة "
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

    def copy_table(self):
        """ينسخ الجدول نصّاً مفصولاً بجدولات — يُلصق في أي جدول بيانات."""
        if not self.rows:
            return
        out = ["\t".join(_cols(self._before)[1:])]
        for r in self.rows:
            out.append("\t".join(str(x) for x in (
                r["model"], *_counts(r, self._before),
                round(kv.g(r["net_weight"]), 3),
                round(kv.g(r["small_stones"]), 2),
                round(kv.g(r["big_stones"]), 2))))
        QtWidgets.QApplication.clipboard().setText("\n".join(out))
        self.state.setText("نُسخ الجدول — الصقه في أي جدول بيانات.")

    def refresh(self):
        self.load()
