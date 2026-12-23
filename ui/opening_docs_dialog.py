# -*- coding: utf-8 -*-
"""«العمليات المرحّلة» — الأرصدة الافتتاحية التي دخلت هذه السنة وطباعتها.

5.12.90: كل عمليةٍ بورقتها، وكل حسابٍ بورقته (كل ما افتُتح به وأطقمه)،
وكل الحسابات في ورقةٍ واحدة. قراءةٌ وطباعةٌ فقط (`models.opening_docs`).
"""
from PyQt5 import QtCore, QtWidgets

from database.database import db
from models import opening_docs as od
from services import karat_view as kv
from services import numfmt as _nf
from ui import kit
from ui.widgets.common import (err, fill, make_table, reload_combo,
                               search_combo, style_total_row)
from ui.widgets.table_fit import fit_columns

ALL = "all"
WEIGHTS = [11, 14, 16, 26, 7, 10, 10, 11, 11]


def _cols():
    return ["التاريخ", "العملية", "النوع", "الحساب", "الأطقم",
            "ذهب مدين", "ذهب دائن", "نقد مدين", "نقد دائن"]


class OpeningDocsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, account_id=None):
        super().__init__(parent)
        self.setWindowTitle("الأرصدة الافتتاحية — العمليات المرحّلة")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(1180, 600)
        with db(readonly=True) as conn:
            self.ops = od.operations(conn)
            self.accs = od.accounts_summary(conn, self.ops)
        self.shown = []

        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("الحساب:"))
        self.account = search_combo("كل الحسابات — أو اكتب اسم الحساب…")
        self.account.setMinimumWidth(420)
        reload_combo(self.account, [{"id": ALL, "t": "كل الحسابات"}] + [
            {"id": a["account_id"], "t": f"{a['code']} — {a['name']}"}
            for a in self.accs], lambda r: r["t"])
        self.account.currentIndexChanged.connect(self.render)
        top.addWidget(self.account)
        self.count = QtWidgets.QLabel("")
        self.count.setObjectName("cardSub")
        top.addWidget(self.count, 1)
        lay.addLayout(top)
        self.table = make_table()
        self.table.itemDoubleClicked.connect(lambda *_: self.print_op())
        lay.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        self.b_op = kit.PushButton("🖨 طباعة العملية المحددة")
        self.b_op.clicked.connect(self.print_op)
        self.b_acc = kit.PushButton("🖨 طباعة الحساب")
        self.b_acc.clicked.connect(self.print_account)
        close = kit.PushButton("إغلاق")
        close.setObjectName("ghost")
        close.clicked.connect(self.reject)
        row.addWidget(self.b_op)
        row.addWidget(self.b_acc)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        i = self.account.findData(account_id)
        self.account.setCurrentIndex(max(i, 0))
        self.render()

    def account_id(self):
        v = self.account.currentData()
        return None if v in (None, ALL) else int(v)

    def render(self, *_):
        """العمليات — والمصفّاة بحسابٍ بأسطره هو وحدها."""
        aid = self.account_id()
        self.shown = []
        rows, every = [], []
        for o in self.ops:
            ln = [x for x in o["lines"] if aid in (None, x["account_id"])]
            if not ln:
                continue
            st = [s for s in o["sets"] if aid in (None, s["account_id"])
                  and not s["bulk"]]
            names = list(dict.fromkeys(x["name"] for x in ln))
            t = od.totals(ln)
            every += ln
            self.shown.append(o)
            rows.append((o["date"], o["no"], o["label"],
                         "، ".join(names[:3])
                         + (f" (+{len(names) - 3})" if len(names) > 3 else ""),
                         str(len(st)) if o["sets"] else "") + self._money(t))
        n = len(rows)
        if n:
            sets = sum(int(r[4] or 0) for r in rows)
            rows.append(("الإجمالي", f"{n} عملية", "", "",
                         str(sets) if sets else "")
                        + self._money(od.totals(every)))
        fill(self.table, _cols(), rows)
        fit_columns(self.table, WEIGHTS)
        if n:
            style_total_row(self.table, n)
            # لا selectRow: في الجدول العربي قبل ظهوره لا يختار شيئاً
            self.table.setCurrentCell(n - 1, 0)
        self.count.setText(f"الأوزان {kv.unit()} · النقد يشمل الأجور" if n else
                           "لا أرصدة افتتاحية مرحّلة في هذه السنة")
        self.b_op.setEnabled(bool(n))
        self.b_acc.setEnabled(bool(n))
        self.b_acc.setText("🖨 طباعة كل الحسابات" if aid is None
                           else "🖨 طباعة الحساب")

    @staticmethod
    def _money(t):
        g = [_nf.f2(kv.g(t[k])) if t[k] else ""
             for k in ("gold_debit", "gold_credit")]
        c = [_nf.f2(t[k]) if t[k] else "" for k in ("cash_debit",
                                                    "cash_credit")]
        return tuple(g + c)

    def print_op(self):
        i = self.table.currentRow()
        if not 0 <= i < len(self.shown):
            return
        self._print("opening_entry", self.shown[i]["eid"])

    def print_account(self):
        self._print("opening_account", self.account_id() or 0)

    def _print(self, kind, did):
        try:
            from services import print_manager
            print_manager.preview_document(self, kind, did)
        except Exception as e:                   # noqa: BLE001
            err(self, e)
