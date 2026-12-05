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


def by_net(rows):
    """5.12.9: الأكثر مبيعاً بالصافي أولاً — العدد الصافي (مباع − مرتجع)
    ثم وزنه الصافي — فأوّل صفٍّ هو أكثر ما يخرج فعلاً ويبقى عند المشتري."""
    return sorted(rows, key=lambda r: (-int(r["net_count"]),
                                       -float(r["net_weight"]),
                                       str(r["model"])))


def _cols():
    """أعمدة الجدول — بلا تفصيل الأجور بطلب صاحب النظام.

    حُذفت ثلاثة أعمدة (صافي الأجور · متوسط أجرة الجرام · حصته من
    الأجور): الجدول صار يقرأ **الحركة** — كم خرج وكم رجع وكم بقي
    وزناً وحجراً. وإجماليات الأجور للمصنع كله باقيةٌ في اللوحات
    أعلاه. 5.12.9: الترتيب بالأكثر مبيعاً صافياً، وصورة الموديل بجانبه.
    """
    u = kv.unit()
    # 5.12.10: «الصافي» ما بقي عند المشترين — وبجانبه ما في الخزنة الآن
    # وأين صار المرتجع، فلا يُظنّ الصافي مخزوناً
    return ["الصورة", "الموديل", "مباع", "مرتجع", "الصافي (عند المشترين)",
            "بالمخزن الآن", "المرتجع الآن", f"الوزن الصافي ({u})", "فصوص",
            "أحجار"]


def _ret_now(r):
    """أين صار كل مرتجعٍ في الفترة — بعدد عمليات المرتجع نفسه (5.12.11)،
    فمجموع الجزأين = عمود «مرتجع»."""
    if not r.get("returned"):
        return ""
    if not (r.get("ret_in_stock") or r.get("ret_resold")):
        return "رصيدٌ وزني"          # الرقم التجميعي (ايطالي) لا قطع
    parts = []
    if r.get("ret_in_stock"):
        parts.append(f"{r['ret_in_stock']:,} بالخزنة")
    if r.get("ret_resold"):
        parts.append(f"{r['ret_resold']:,} بِيع ثانيةً")
    return " · ".join(parts) or "—"


def _cols_unsold():
    return ["الموديل", "أطقم في المخزن", f"الوزن ({kv.unit()})",
            "متوسط أجرة الجرام", "أجرة لم تُحصَّل بعد (ريال)"]


class ModelProfitScreen(QtWidgets.QWidget):
    def __init__(self, user, embedded=False):
        super().__init__()
        self.user = user
        self.rows = []

        self.d_from = date_edit()
        self.d_from.setDate(QtCore.QDate(QtCore.QDate.currentDate().year(),
                                         1, 1))
        self.d_to = date_edit()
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
        top.addWidget(btn)
        top.addWidget(btn_copy)
        top.addStretch(1)

        self.c_models = Card("موديلات بِيع منها", "خلال الفترة")
        self.c_wages = Card("صافي الأجور", "بعد طرح المرتجع")
        self.c_avg = Card("متوسط أجرة الجرام", "للمصنع كله")
        # 5.12.9: الأعلى مبيعاً بالصافي — بصورته بجانب اسمه
        self.c_top = TopModel("الأكثر مبيعاً — بالصافي الفعلي")
        tiles = QtWidgets.QHBoxLayout()
        for c in (self.c_models, self.c_wages, self.c_avg):
            tiles.addWidget(c)
        tiles.addWidget(self.c_top, 2)

        self.table = make_table()
        _enhance(self.table, key="model_profit_v3")
        self.table_unsold = make_table()
        _enhance(self.table_unsold, key="model_unsold")
        self.state = big_label("اختر الفترة ثم «إعداد التقرير».")

        tabs = tab_widget()
        tabs.addTab(self.table, "ما كسب (من الفواتير)")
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
            "«الصافي» = المباع − المرتجع: ما بقي عند المشترين، لا ما في "
            "المخزن. والمرتجع يعود إلى الخزنة، فإن بِيع ثانيةً خرج منها "
            "وعُدّ في «مباع» مرةً أخرى — فما في الخزنة فعلاً اليوم هو عمود "
            "«بالمخزن الآن»، و«المرتجع الآن» يقول أين صار كل مرتجعٍ في الفترة"
            " (بعدد المرتجع نفسه: قطعةٌ رجعت مرتين تُعدّ مرتين).\n"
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

        def _read():
            with db(readonly=True) as conn:
                return (mp.by_model(conn, d1, d2), mp.unsold(conn))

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
        self.rows, unsold = out
        self.rows = by_net(self.rows)
        t = mp.totals(self.rows)
        data = [("", r["model"], r["sold"], r["returned"], r["net_count"],
                 r.get("in_stock", 0), _ret_now(r),
                 f"{_nf.f2(kv.g(r['net_weight']))}",
                 f"{_nf.f2(kv.g(r['small_stones']))}",
                 f"{_nf.f2(kv.g(r['big_stones']))}") for r in self.rows]
        if data:
            data.append(("", "الإجمالي", "", "", t["net_count"],
                         t.get("in_stock", 0), "",
                         f"{_nf.f2(kv.g(t['net_weight']))}",
                         f"{_nf.f2(kv.g(t['small_stones']))}",
                         f"{_nf.f2(kv.g(t['big_stones']))}"))
        fill(self.table, _cols(), data)
        self._bold_last(self.table, len(data))
        fill_table_pics(self.table, 0, [r["model"] for r in self.rows] + [""])
        # «المرتجع الآن» يُقرأ كاملاً لا مقصوصاً («2 بالخزنة · 45 بِيع ثانيةً»)
        try:
            fm = self.table.fontMetrics()
            need = max([fm.horizontalAdvance(str(d[6])) for d in data] + [0])
            self.table.setColumnWidth(6, max(self.table.columnWidth(6),
                                             need + 24))
        except Exception:
            pass

        fill(self.table_unsold, _cols_unsold(),
             [(u["model"], u["count"], f"{_nf.f2(kv.g(u['weight']))}",
               f"{_nf.f2(u['wage_per_gram'])}", f"{_nf.f2(u['potential'])}")
              for u in unsold])

        self.c_models.set_value(f"{t['models']:,}",
                                f"{t['net_count']:,} طقماً صافياً")
        self.c_wages.set_value(f"{_nf.f2(t['wages'])}", "ريال")
        self.c_avg.set_value(f"{_nf.f2(t['avg_wage'])}",
                             f"ريال لكل {kv.unit()}")
        best = self.rows[0] if self.rows else None
        self.c_top.set_model(
            best["model"] if best else "",
            (f"صافي {best['net_count']:,} طقماً (مباع {best['sold']:,} · "
             f"مرتجع {best['returned']:,}) · {_nf.f2(kv.g(best['net_weight']))}"
             f" {kv.unit()} · أجوره {_nf.f2(best['wages'])} ريال")
            if best else "")
        idle = sum(u["potential"] for u in unsold)
        self.state.setText(
            f"{t['models']:,} موديلاً بِيع منه خلال الفترة · صافي أجوره "
            f"{_nf.f2(t['wages'])} ريال"
            + (f"   |   وفي المخزن أجرةٌ لم تُحصَّل بعد: {_nf.f2(idle)} ريال"
               if idle else ""))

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
        out = ["\t".join(_cols()[1:])]
        for r in self.rows:
            out.append("\t".join(str(x) for x in (
                r["model"], r["sold"], r["returned"], r["net_count"],
                r.get("in_stock", 0), _ret_now(r),
                round(kv.g(r["net_weight"]), 3),
                round(kv.g(r["small_stones"]), 2),
                round(kv.g(r["big_stones"]), 2))))
        QtWidgets.QApplication.clipboard().setText("\n".join(out))
        self.state.setText("نُسخ الجدول — الصقه في أي جدول بيانات.")

    def refresh(self):
        self.load()
