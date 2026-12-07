# -*- coding: utf-8 -*-
"""نافذة «تصفير الكسور» — تصفير الذهب · تصفير النقد (5.12.22).

من كشف الحساب ومن الأرصدة المساعدة: تُعرض أرصدة الحسابات المعنية بعيار
العرض، ويُختار **الذهب** أو **النقد** فيُصفَّر رصيده **تماماً** (0.00) بقيدٍ
مقابل «فروقات التقريب». والحدود بعيار العرض:

* الكسر (أقل من 0.10 جم · أقل من ريال): تأكيدٌ واحد.
* الأكبر منه حتى السقف (10 جم · 1000 ريال): تحذيرٌ صريح بأنه أكبر من كسر.
* ما فوق السقف رصيدٌ حقيقي — لا يُصفَّر، ويُسوّى بسندٍ أو قيد.

الحساب الواحد، والمجموعة بحساباتها، وسطر الأستاذ المساعد بكل حساباته
(الجاري · السلف · المستحقات · رأس المال) — كلٌّ يُصفَّر حتى 0.00.
"""
from PyQt5 import QtCore, QtWidgets

from database.database import db
from models import fractions as fr
from services import karat_view as kv
from services import numfmt as _nf
from ui import kit
from ui.widgets.common import ask, err, info, make_table


def _view(g18):
    return kv.g(float(g18 or 0))


def _cls_gold(g18):
    v = abs(_view(g18))
    if v < 0.005:
        return None
    if v < fr.FRACTION_GOLD_VIEW + 0.005:
        return "fraction"
    if v <= fr.LIMIT_GOLD_VIEW + 0.005:
        return "small"
    return "over"


def _cls_cash(c):
    v = abs(float(c or 0))
    if v < 0.005:
        return None
    if v < fr.FRACTION_CASH:
        return "fraction"
    if v <= fr.LIMIT_CASH:
        return "small"
    return "over"


class ZeroFractionsDialog(QtWidgets.QDialog):
    """أرصدة الحسابات المعنية وزرّا «تصفير الذهب» و«تصفير النقد»."""

    def __init__(self, parent, user, account_ids, title=""):
        super().__init__(parent)
        self.user = user or {}
        self.account_ids = list(account_ids or [])
        self.changed = False
        self.setWindowTitle("تصفير الكسور")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(720, 460)
        head = QtWidgets.QLabel(f"<b>{title}</b>" if title else "")
        head.setWordWrap(True)
        self.table = make_table()
        self.total = QtWidgets.QLabel("")
        self.total.setAlignment(QtCore.Qt.AlignCenter)
        note = QtWidgets.QLabel(
            "يُصفَّر الرصيد المختار تماماً (0.00) بقيدٍ مقابل «فروقات"
            f" التقريب». الكسر أقل من {fr.FRACTION_GOLD_VIEW:.2f} جم وأقل من"
            f" ريال؛ وما فوق {fr.LIMIT_GOLD_VIEW:g} جم أو"
            f" {fr.LIMIT_CASH:,.0f} ريال رصيدٌ حقيقي يُسوّى بسندٍ لا بتصفير.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        self.b_gold = kit.PushButton("⚖ تصفير الذهب")
        self.b_gold.setObjectName("homeBtn")
        self.b_gold.clicked.connect(lambda: self.zero("gold"))
        self.b_cash = kit.PushButton("⚖ تصفير النقد")
        self.b_cash.setObjectName("homeBtn")
        self.b_cash.clicked.connect(lambda: self.zero("cash"))
        close = kit.PushButton("إغلاق")
        close.setObjectName("ghost")
        close.clicked.connect(self.accept)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.b_gold)
        row.addWidget(self.b_cash)
        row.addStretch(1)
        row.addWidget(close)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(head)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.total)
        lay.addWidget(note)
        lay.addLayout(row)
        self.load()

    # ══ العرض ══
    def load(self):
        try:
            with db(readonly=True) as conn:
                self.rows = fr.balances(conn, self.account_ids)
        except Exception as e:
            err(self, e)
            self.rows = []
        from ui.widgets.common import fill
        fill(self.table, ["الحساب", f"الذهب ({kv.unit()})", "النقد (ريال)"],
             [(f"{r['code']} — {r['name']}", _nf.f2(_view(r["gold"])),
               _nf.f2(r["cash"])) for r in self.rows])
        tg = round(sum(r["gold"] for r in self.rows), 3)
        tc = round(sum(r["cash"] for r in self.rows), 2)
        self.total.setText(
            f"الإجمالي — ذهب: {_nf.f2(_view(tg))} {kv.unit()} · "
            f"نقد: {_nf.f2(tc)} ريال" if self.rows else
            "✔ كل الأرصدة صفرٌ تماماً (0.00)")
        self.b_gold.setEnabled(any(_cls_gold(r["gold"]) for r in self.rows))
        self.b_cash.setEnabled(any(_cls_cash(r["cash"]) for r in self.rows))

    # ══ التصفير ══
    def zero(self, dim):
        try:
            gold = dim == "gold"
            cls = _cls_gold if gold else _cls_cash
            key = "gold" if gold else "cash"
            unit = kv.unit() if gold else "ريال"
            fmt = (lambda v: _nf.f2(_view(v))) if gold else _nf.f2
            todo = [r for r in self.rows if cls(r[key]) in ("fraction",
                                                            "small")]
            big = [r for r in todo if cls(r[key]) == "small"]
            over = [r for r in self.rows if cls(r[key]) == "over"]
            if not todo:
                info(self, "لا رصيد " + ("ذهبٍ" if gold else "نقدٍ")
                     + " يُصفَّر هنا" + (" — ما بقي فوق السقف، يُسوّى بسند"
                                         if over else "") + ".")
                return
            label = "الذهب" if gold else "النقد"
            lines = "\n".join(f"• {r['name']}: {fmt(r[key])} {unit}"
                              for r in todo[:10])
            more = f"\n… و{len(todo) - 10} غيرها" if len(todo) > 10 else ""
            msg = (f"تصفير رصيد {label} في {len(todo)} حساباً حتى 0.00؟"
                   f"\n\n{lines}{more}")
            if big:
                msg += (f"\n\n⚠ {len(big)} منها أكبر من كسر — سيُحمَّل"
                        " الفرق كله على «فروقات التقريب».")
            if over:
                msg += (f"\n\nولن يُمسّ {len(over)} رصيداً فوق السقف — "
                        "يُسوّى بسندٍ أو قيد.")
            if not ask(self, msg):
                return
            mx_g = kv.store(fr.LIMIT_GOLD_VIEW + 0.005)
            with db() as conn:
                res = fr.zero_balances(
                    conn, [r["account_id"] for r in todo],
                    self.user.get("username"), gold=gold, cash=not gold,
                    max_gold=mx_g, max_cash=fr.LIMIT_CASH)
            self.changed = True
            self.load()
            info(self, f"✔ صار رصيد {label} 0.00 في {len(res['done'])}"
                       " حساباً.")
        except Exception as e:
            err(self, e)


def open_dialog(parent, user, account_ids, title=""):
    """يفتح النافذة ويعيد True إن صُفِّر شيء (فتُحدَّث الشاشة)."""
    dlg = ZeroFractionsDialog(parent, user, account_ids, title)
    dlg.exec_()
    return dlg.changed
