# -*- coding: utf-8 -*-
"""نافذة «إقفال السنة وبدء الجديدة» (5.9) — من زرّ «السنة» في أعلى البرنامج.

تعرض نتيجة السنة قبل الإقفال وما سيحدث بالضبط، ثم تُقفلها بنقرة
(`models.fiscal_years.close_year`): نسخةٌ احتياطية، قيد الإقفال، قفل السنة.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit
from database.database import db
from models import closing, fiscal_years
from services import karat_view as kv
from services import numfmt as _nf
from ui.widgets.common import err, info


class YearCloseDialog(QtWidgets.QDialog):
    def __init__(self, parent, user, year):
        super().__init__(parent)
        self.user = user or {}
        self.year = int(year)
        self.result_data = None
        self.setWindowTitle(f"إقفال سنة {self.year} وبدء سنة {self.year + 1}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(560)
        lay = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel(
            f"<h2 style='margin:0'>📅 إقفال سنة {self.year} وبدء سنة "
            f"{self.year + 1}</h2>")
        lay.addWidget(head)
        with db(readonly=True) as conn:
            why = fiscal_years.check_close(conn, self.year)
            prev = closing.year_end_preview(conn, self.year)
        net_c, net_g = prev["net_cash"], prev["net_gold"]
        word = "ربح" if net_c >= 0 else "خسارة"
        summary = QtWidgets.QLabel(
            f"<b>نتيجة سنة {self.year}:</b> {word} نقدي "
            f"<b>{_nf.f2(abs(net_c))}</b> ريال · ذهب "
            f"<b>{_nf.f2(kv.g(net_g))}</b> {kv.unit()} — من "
            f"{len(prev['items'])} حساب إيرادٍ ومصروف.")
        summary.setWordWrap(True)
        lay.addWidget(summary)
        steps = QtWidgets.QLabel(
            "<b>ما سيحدث:</b><ol style='margin-top:4px'>"
            "<li>نسخةٌ احتياطية كاملة قبل أي تغيير.</li>"
            f"<li>قيد الإقفال بتاريخ 31-12-{self.year}: تُصفَّر الإيرادات "
            "والمصروفات ويُرحَّل صافي النتيجة إلى الأرباح المحتجزة (أو جاري "
            "الشركاء).</li>"
            f"<li>تُقفل سنة {self.year}: لا يُضاف فيها قيدٌ ولا يُعدَّل ولا "
            "يُحذف — وتبقى محفوظةً كاملة، تفتحها من زرّ «السنة» متى شئت.</li>"
            f"<li>تبدأ سنة {self.year + 1}: أرصدة العملاء والمصانع والصناديق "
            "والبنوك والذهب والمخزون تنتقل كما هي («رصيدٌ سابق» في كل كشف)، "
            "والإيرادات والمصروفات تبدأ من صفر.</li></ol>")
        steps.setWordWrap(True)
        steps.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(steps)
        self.to_partners = kit.CheckBox(
            "ترحيل صافي النتيجة إلى جاري الشركاء بدل الأرباح المحتجزة")
        lay.addWidget(self.to_partners)
        self.warn = QtWidgets.QLabel(why)
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#9A1414;font-weight:bold")
        self.warn.setVisible(bool(why))
        lay.addWidget(self.warn)
        row = QtWidgets.QHBoxLayout()
        self.btn = kit.PushButton(f"🔒 إقفال {self.year} وبدء {self.year + 1}")
        self.btn.setObjectName("primary")
        self.btn.setEnabled(not why)
        self.btn.clicked.connect(self.run)
        cancel = kit.PushButton("إلغاء")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.btn)
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)

    def run(self):
        try:
            with db() as conn:
                self.result_data = fiscal_years.close_year(
                    conn, self.year, self.user.get("username"),
                    to_partners=self.to_partners.isChecked())
        except Exception as e:
            err(self, e)
            return
        r = self.result_data
        info(self, f"أُقفلت سنة {r['year']} وبدأت سنة {r['next']}.\n\n"
                   "• الأرصدة انتقلت كما هي، والإيرادات والمصروفات بدأت من صفر.\n"
                   f"• سنة {r['year']} محفوظة: تفتحها من زرّ «السنة» متى شئت.\n"
                   + ("• أُخذت نسخةٌ احتياطية قبل الإقفال." if r.get("backup")
                      else ""))
        self.accept()


class YearStartDialog(QtWidgets.QDialog):
    """«بدء سنة جديدة مستقلة» (5.11): السنة تبدأ ببياناتٍ جديدة — لا قيود ولا
    فواتير ولا أرصدة — وينتقل إليها التعريف وحده (`services.year_db`). ثم
    يُدخل صاحبها أرصدته الافتتاحية بنفسه."""

    CARRIED = ("شجرة الحسابات", "العملاء والمصانع والجهات وأنواعها",
               "الموظفون واتفاقات الأجور", "المستخدمون وصلاحياتهم",
               "الإعدادات وهوية المصنع ورابط المدير ورموزه",
               "صور الموديلات والبحث بالصورة (مشتركة بين السنوات)",
               "دليل الموديلات وأعمارها وربحيتها — محفوظةٌ كما هي",
               "بيانات كل طقم: تظهر وحدها عند كتابة رقم تشغيله")
    NOT_CARRIED = ("القيود والسندات", "الفواتير والمشتريات والتوريدات",
                   "أرصدة النقد والذهب والمخزون — ومنها الأطقم حتى تُدخلها",
                   "أرقام الفواتير والسندات — تبدأ من 1")

    def __init__(self, parent, user, year):
        super().__init__(parent)
        self.user = user or {}
        self.year = int(year)
        self.started = None
        self.setWindowTitle(f"بدء سنة {self.year} جديدة مستقلة")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(640)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(QtWidgets.QLabel(
            f"<h2 style='margin:0'>✦ بدء سنة {self.year} — سنةٌ مستقلة "
            "ببياناتٍ جديدة</h2>"))
        intro = QtWidgets.QLabel(
            f"تبدأ سنة {self.year} <b>فارغةً من كل حركةٍ ورصيد</b>، ثم تُدخل "
            "أرصدتها الافتتاحية بنفسك. والسنوات السابقة تبقى كما هي، تعود "
            "إليها من زرّ «📅» متى شئت — كل سنةٍ بأرقامها وحدها.")
        intro.setWordWrap(True)
        intro.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(intro)
        two = QtWidgets.QHBoxLayout()
        two.setSpacing(12)
        for title, items, color in (
                ("✔ ينتقل إلى السنة الجديدة", self.CARRIED, "#1E7B45"),
                ("✖ لا ينتقل (تبدأ من صفر)", self.NOT_CARRIED, "#A33131")):
            box = QtWidgets.QLabel(
                f"<b style='color:{color}'>{title}</b><ul style='margin:4px 0'>"
                + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
            box.setWordWrap(True)
            box.setTextFormat(QtCore.Qt.RichText)
            box.setAlignment(QtCore.Qt.AlignTop)
            box.setStyleSheet("QLabel{border:1px solid palette(mid);"
                              "border-radius:8px;padding:8px;}")
            # 5.12.55: القائمة كاملةً لا مقصوصة — ارتفاعها بعرض نصف النافذة
            box.setMinimumHeight(box.heightForWidth(290) + 24)
            two.addWidget(box, 1)
        lay.addLayout(two)
        nxt = QtWidgets.QLabel(
            "<b>بعد البدء:</b><ol style='margin-top:4px'>"
            "<li>النقدية والحسابات: من شاشة «الأرصدة الافتتاحية».</li>"
            "<li>الذهب والمخزون: من «أرصدة المخزون الافتتاحية» — اختر الجهة ثم "
            "الطريقة: وزن وأجور · أرقام تشغيل · عيارات.</li></ol>"
            "ونسخةٌ احتياطية كاملة تُؤخذ قبل البدء.")
        nxt.setWordWrap(True)
        nxt.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(nxt)
        # 5.12.55: السنة تبدأ من تاريخٍ تختاره — لا بالضرورة 1 يناير: ما قبله
        # يبقى في السنة السابقة، ومنه يبدأ تسجيل الجديدة ورابط المدير عليها
        srow = QtWidgets.QHBoxLayout()
        srow.addWidget(QtWidgets.QLabel(f"<b>تبدأ سنة {self.year} من تاريخ:</b>"))
        self.start = QtWidgets.QDateEdit()
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat("yyyy-MM-dd")
        self.start.setDateRange(QtCore.QDate(self.year, 1, 1),
                                QtCore.QDate(self.year, 12, 31))
        today = QtCore.QDate.currentDate()
        self.start.setDate(today if today.year() == self.year
                           else QtCore.QDate(self.year, 1, 1))
        srow.addWidget(self.start)
        srow.addStretch(1)
        lay.addLayout(srow)
        snote = QtWidgets.QLabel(
            f"ما قبل هذا التاريخ يبقى في سنة {self.year - 1} (ولو كان في يناير)،"
            f" ومنه تُسجَّل سنة {self.year} بأرصدتها الافتتاحية — ورابط المدير"
            " ينتقل إليها من هذا اليوم.")
        snote.setWordWrap(True)
        snote.setObjectName("cardSub")
        lay.addWidget(snote)
        row = QtWidgets.QHBoxLayout()
        self.btn = kit.PushButton(f"✦ بدء سنة {self.year}")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(self.run)
        cancel = kit.PushButton("إلغاء")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.btn)
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)
        # النافذة بقدر محتواها — فلا يتراكب نصٌّ على نص (5.12.55)
        self.setMinimumHeight(lay.totalHeightForWidth(640))
        self.adjustSize()

    def run(self):
        from services import storage, year_db
        from ui.widgets.common import run_bg
        y, user = self.year, self.user.get("username")
        from ui.widgets.common import qdstr
        start = qdstr(self.start.date())

        def work():
            try:
                storage.make_backup(f"before_year_{y}", force=True)
            except Exception:
                pass
            year_db.start_fresh_year(y, user, start=start)
            return y
        self.btn.setEnabled(False)
        try:
            ok, res, e = run_bg(work, self, f"جارٍ تجهيز سنة {y}…", timeout=300)
            if e is not None:
                raise e
            if not ok:
                raise TimeoutError("تجهيز السنة يستغرق وقتاً — حاول بعد قليل")
        except Exception as ex:
            self.btn.setEnabled(True)
            err(self, ex)
            return
        self.started = res
        info(self, f"بدأت سنة {y} مستقلةً ببياناتٍ جديدة — من {start}.\n\n"
                   "• أدخل الأرصدة الافتتاحية: النقدية من «الأرصدة الافتتاحية»، "
                   "والذهب والمخزون من «أرصدة المخزون الافتتاحية».\n"
                   f"• السنوات السابقة باقيةٌ كما هي — تعود إليها من زرّ «📅».")
        self.accept()
