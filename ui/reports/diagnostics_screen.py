# -*- coding: utf-8 -*-
"""صحة النظام — صفحةٌ واحدة يُطمأنّ بها قبل تسليم الدفتر.

**لماذا شاشة مستقلة**: فحوص السلامة كانت محجوبة خلف حساب الإدارة
العليا، والمحاسب هو من يحتاجها: قبل إقفال شهر، وقبل تسليم كشفٍ
لمراجع، وحين يشكو من بطءٍ لا يعرف سببه.

تجمع أربعة أسئلة لا يجيبها غيرها:

1. **هل الدفتر متوازن؟** قيدٌ غير متوازن خللٌ صامت لا يظهر في كشف.
2. **هل هناك يتامى؟** فاتورةٌ بلا قيد أو قيدٌ بلا مستند.
3. **هل إجماليات الفواتير تطابق بنودها؟**
4. **أين تجمّد النظام؟** مواضع التجمّد التي رصدها الحارس بملفّها
   وسطرها — فالشكوى «شاشة سوداء» تصير سطراً يُقرأ ويُعالَج.

**قراءة محضة**: لا تُصلح ولا تكتب شيئاً. تكشف فتُعالَج الأسباب في
مواضعها.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import health
from ui.widgets.common import big_label, err, fill, info, make_table, \
    title_label
from ui.widgets.table_tools import enhance
from services import numfmt as _nf

COLS = ["الحالة", "الفحص", "النتيجة"]


class DiagnosticsScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user

        self.state = big_label("اضغط «فحص الآن».")
        btn = kit.PushButton("🩺 فحص الآن")
        btn.clicked.connect(self.run_check)
        btn_log = kit.PushButton("📄 آخر الأخطاء والبطء")
        btn_log.setObjectName("ghost")
        btn_log.clicked.connect(self.show_log)
        btn_perf = kit.PushButton("📋 تقرير الأداء للدعم")
        btn_perf.setToolTip("الأرقام التي يحتاجها من يشخّص البطء: حجم البيانات"
                            " والقرص والذاكرة والصور والنسخ، وآخر مواضع"
                            " التجمّد — نصّاً يُنسخ ويُرسل")
        btn_perf.clicked.connect(self.show_perf)
        btn_clear = kit.PushButton("🧹 مسح السجل")
        btn_clear.setObjectName("ghost")
        btn_clear.setToolTip("يمسح ملف الأخطاء والبطء — لا يمسّ أي بيانات")
        btn_clear.clicked.connect(self.clear_log)

        self.table = make_table()
        enhance(self.table, key="diagnostics")
        self.table.setColumnCount(len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(btn)
        top.addWidget(btn_log)
        top.addWidget(btn_perf)
        top.addWidget(btn_clear)
        top.addStretch(1)
        top.addWidget(self.state)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("صحة النظام — توازن الدفتر وسلامته"))
        intro = QtWidgets.QLabel(
            "قراءة محضة: لا تُصلح شيئاً ولا تكتب رقماً — تكشف الخلل "
            "ليُعالَج في موضعه. شغّلها قبل إقفال الشهر وقبل تسليم أي "
            "كشف لمراجع.")
        intro.setObjectName("cardSub")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        note = QtWidgets.QLabel(
            "«مواضع التجمّد» يرصدها حارسٌ يعمل مع النظام: متى توقّفت "
            "الواجهة عن الاستجابة ثوانيَ سجّل الملف والسطر والدالة — "
            "فالشكوى تصير دليلاً بدل تخمين.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

    # ══ الفحص في خيطٍ جانبي (5.12.22) ══
    # كان الفحص كله (سلامة ملف القاعدة `quick_check` وإجماليات الفواتير
    # وسلسلة البصمات) يجري على خيط الواجهة لحظة فتح الشاشة — 3.7 ثانية
    # على قاعدةٍ بحجم 47 م.ب رصدها تقرير الصحة نفسه «تجمّداً». الآن يجري
    # في الخلفية والشاشة حيّة تقول «جارٍ الفحص…» ثم تُملأ بنتيجته.
    def run_check(self):
        if getattr(self, "_checking", False):
            return
        self._checking = True
        self.state.setText("⏳ جارٍ فحص النظام…")
        import threading
        box = {"done": False, "h": None, "st": None, "err": None}

        def work():
            try:
                with db(readonly=True) as conn:
                    box["h"] = health.full_health(conn)
                try:
                    from models import integrity as _ig
                    with db(readonly=True) as conn:
                        box["st"] = _ig.status(conn)
                except Exception:
                    box["st"] = None
            except Exception as e:          # noqa: BLE001
                box["err"] = e
            box["done"] = True

        threading.Thread(target=work, name="health-check",
                         daemon=True).start()
        timer = QtCore.QTimer(self)
        timer.setInterval(80)

        def poll():
            if not box["done"]:
                return
            timer.stop()
            timer.deleteLater()
            self._checking = False
            if box["err"] is not None:
                self.state.setText("")
                err(self, box["err"])
                return
            self._render_check(box["h"], box["st"])
        timer.timeout.connect(poll)
        timer.start()

    def _render_check(self, h, st=None):
        rows = []

        def add(ok, name, detail):
            rows.append(("✔ سليم" if ok else "⛔ خلل", name, detail))

        add(not h["unbalanced"], "توازن القيود المزدوجة",
            "كل القيود متوازنة في البعدين" if not h["unbalanced"]
            else f"{len(h['unbalanced'])} قيداً غير متوازن — "
                 f"الأرقام: {', '.join(str(x) for x in h['unbalanced'][:8])}")
        add(not h["orphans"], "السجلات اليتيمة",
            "لا سجل بلا مستنده" if not h["orphans"]
            else " · ".join(str(x) for x in h["orphans"][:5]))
        add(not h["integrity"], "سلامة ملف قاعدة البيانات",
            "الملف سليم" if not h["integrity"]
            else " · ".join(str(x) for x in h["integrity"][:5]))
        _ib = h["invoice_totals"]
        _ij = [b for b in _ib if b.get("journal")]
        add(not _ib, "إجماليات الفواتير = بنودها وقيدها",
            "متطابقة" if not _ib
            else " · ".join(x for x in (
                f"{len(_ib) - len(_ij)} فاتورة إجماليها يخالف بنودها"
                if len(_ib) > len(_ij) else "",
                ("قيد " + "، ".join(b["invoice"] or str(b["id"])
                                    for b in _ij[:5])
                 + " لا يطابق إجمالي فاتورته") if _ij else "") if x))

        # ══ 5.12.22: ميزان المراجعة · دليل الحسابات · قيود التصفير ══
        _tb = h.get("trial_balance") or []
        add(not _tb, "ميزان المراجعة",
            "متوازن: مجموع المدين = مجموع الدائن ذهباً ونقداً" if not _tb
            else " · ".join(_tb))
        _ch = h.get("chart") or []
        add(not _ch, "دليل الحسابات",
            "لا رقم مكرّر ولا حساب بلا أب" if not _ch
            else " · ".join(_ch[:4]))
        _gp = h.get("group_postings") or []
        if _gp:
            rows.append(("⚠ يُراجَع", "حسابات مجموعة عليها حركة مباشرة",
                         " · ".join(_gp[:3])))
        _rd = h.get("rounding") or []
        add(not _rd, "قيود تصفير الكسور",
            "كلها مقابل «فروقات التقريب»" if not _rd else " · ".join(_rd))
        _fr = h.get("fractions") or []
        if _fr:
            rows.append(("⚠ يُراجَع", "كسورٌ باقية في الأرصدة",
                         f"{len(_fr)} حساباً — مثل "
                         + " · ".join(f"{x['name']}" for x in _fr[:3])
                         + " — تُصفَّر من «⚖ تصفير الكسور» في كشف الحساب"
                         " أو الأرصدة المساعدة"))
        else:
            add(True, "كسور الأرصدة", "لا كسر باقٍ يظهر في أي رصيد")

        # ══ طقمٌ مفردٌ بِيع مرتين ══
        # خللٌ صريح لا مراجعةٌ: الذهب خرج مرة وحُوسب عليه عميلان.
        dbl = h.get("double_sold") or []
        add(not dbl, "أطقم حركتها غير منتظمة",
            "لا طقم مفرد مباعٌ مرتين ولا مرتجعٌ بلا بيع" if not dbl
            else f"{len(dbl)} طقماً — "
                 + " · ".join(f"{d['wo']} ({d['invoices']})"
                              for d in dbl[:3]))

        # ══ الأرصدة المادية السالبة ══
        # بديل الحارس اللحظي الذي أُلغي: السالب لحظةَ البيع حالةٌ
        # واقعية تتكرّر، والتنبيه عليها يُتجاهَل. أما السالب الباقي
        # عند المراجعة فخللٌ حقيقي — توريدٌ لم يُسجَّل أو وزنٌ خرج
        # مرتين — فمكانه هنا: يُقرأ عند الحاجة ولا يقاطع عملاً.
        neg = h.get("negatives") or []
        if neg:
            from services import karat_view as _kv
            bits = []
            for r in neg[:5]:
                p = []
                if r["gold"]:
                    p.append(f"ذهب {_nf.f2(_kv.g(r['gold']))}")
                if r["cash"]:
                    p.append(f"نقد {_nf.f2(r['cash'])}")
                bits.append(f"{r['name']} ({' · '.join(p)})")
            rows.append(("⚠ يُراجَع", "أرصدة مادية سالبة",
                         " · ".join(bits)))
        else:
            add(True, "الأرصدة المادية (خزينة · مشغول · كسر · صندوق)",
                "لا رصيد سالب")

        # سلسلة بصمات القيود (حُسبت مع الفحص في الخلفية)
        try:
            if st is None:
                raise ValueError
            add(st["ok"], "سلسلة بصمات القيود",
                f"{st['sealed']:,} مختوم · {st['unsealed']:,} بلا بصمة"
                + ("" if st["ok"] else f" · {st['breaks']} موضع خلل"))
        except Exception:
            pass

        # مواضع التجمّد التي رُصدت في هذه الجلسة
        try:
            from services import ui_watchdog
            st2 = ui_watchdog.stalls()
            add(st2["count"] == 0, "تجمّد الواجهة (هذه الجلسة)",
                "لم يُرصد تجمّد" if not st2["count"]
                else f"{st2['count']} مرة — " + " · ".join(st2["places"][:3]))
        except Exception:
            pass

        add(h["recent_errors"] == 0, "أخطاء مسجّلة",
            "لا أخطاء" if not h["recent_errors"]
            else f"{h['recent_errors']} سطراً في السجل — افتح «آخر "
                 f"الأخطاء والبطء»")

        fill(self.table, COLS, rows)
        bad = [r for r in rows if r[0].startswith("⛔")]
        rev = [r for r in rows if r[0].startswith("⚠")]
        # السالب يُراجَع ولا يُعدّ خللاً: الدفتر قد يكون متوازناً
        # تماماً ورصيدُه سالب — وهي حالة تُصحَّح بتوريدٍ لا بقيد.
        if bad:
            self.state.setText(f"⛔ {len(bad)} خلل يحتاج مراجعة")
        elif rev:
            self.state.setText(f"✔ الدفتر سليم · {len(rev)} بندٌ يُراجَع")
        else:
            self.state.setText("✔ النظام سليم")

    def show_log(self):
        """آخر ما سُجّل من أخطاء وبطء — نصّاً كما هو."""
        try:
            lines = health.recent_errors(60)
        except Exception as e:
            err(self, e)
            return
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("آخر الأخطاء والبطء")
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setText(f"آخر {len(lines)} سطراً من سجل النظام:")
        box.setDetailedText("\n".join(str(x) for x in lines)
                            or "السجل فارغ — لم يُسجَّل خطأ ولا بطء.")
        box.exec_()

    def show_perf(self):
        """تقرير الأداء نصّاً — وزرّ نسخٍ يضعه في الحافظة ليُرسل كما هو."""
        try:
            from services import perf_report
            from ui.widgets.common import run_bg
            # (5.12.22) في الخلفية: يقيس أحجام مجلدات النسخ والصور
            ok, txt, ex = run_bg(perf_report.build, self,
                                 "جارٍ إعداد تقرير الأداء…")
            if ex is not None:
                raise ex
            if not ok or txt is None:
                return
        except Exception as e:
            err(self, e)
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("تقرير الأداء للدعم")
        dlg.resize(820, 560)
        lay = QtWidgets.QVBoxLayout(dlg)
        view = QtWidgets.QPlainTextEdit(txt)
        view.setReadOnly(True)
        lay.addWidget(view, 1)
        row = QtWidgets.QHBoxLayout()
        b_copy = kit.PushButton("📋 نسخ التقرير")
        done = QtWidgets.QLabel("")

        def _copy():
            QtWidgets.QApplication.clipboard().setText(txt)
            done.setText("✔ نُسخ — الصقه في واتساب وأرسله للدعم")
        b_copy.clicked.connect(_copy)
        b_close = kit.PushButton("إغلاق")
        b_close.setObjectName("ghost")
        b_close.clicked.connect(dlg.accept)
        row.addWidget(b_copy)
        row.addWidget(done, 1)
        row.addWidget(b_close)
        lay.addLayout(row)
        dlg.exec_()

    def clear_log(self):
        try:
            health.clear_errors()
            info(self, "مُسح سجل الأخطاء والبطء.\n\n"
                       "لم تُمسّ أي بيانات محاسبية.")
            self.run_check()
        except Exception as e:
            err(self, e)

    def refresh(self):
        self.run_check()
