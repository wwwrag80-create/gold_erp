# -*- coding: utf-8 -*-
"""تبويب «الفواتير العادية» (5.12.83) في شاشتي المبيعات والمشتريات الضريبية.

الفاتورة العادية (بلا ضريبة) تُصدر من تبويب الفاتورة نفسه بعد اختيار
«عادية» في رأسها — وهنا سجلّها: معاينةٌ وطباعة، و**تعديل** (تعود الفاتورة
إلى تبويب الفاتورة بأسطرها، و«حفظ التعديل» يستبدلها برقمها نفسه)،
و**حذف** (يُعكس قيدها وتعود أطقمها ويتحرّر رقمها) — كفواتير شاشة
المبيعات والمرتجعات. والضريبية لا تظهر هنا: لا تُحذف ولا تُعدَّل.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from ui import tax_trade_kit as tk
from ui.widgets.common import (StatChip, ask, err, info, live_search,
                               make_table, num_item, style_total_row,
                               text_item)
from ui.widgets.table_fit import fit_columns

COLS = ["رقم المستند", "النوع", "التاريخ", "", "الأصناف", "الوزن",
        "الإجمالي", ""]
C_PARTY, C_ACT = 3, 7
# 5.12.88: السجل يجمع الفواتير العادية ومرتجعاتها العادية
RET_KIND = {"sale": "sale_return", "purchase": "purchase_return"}


class PlainDocsTab(QtWidgets.QWidget):
    """`kind`: ``sale`` (المبيعات) · ``purchase`` (المشتريات). و`on_edit(id)`
    تفتح الفاتورة في تبويب الفاتورة للتعديل."""

    def __init__(self, user, kind="sale", on_edit=None):
        super().__init__()
        self.user = user or {}
        self.kind = "purchase" if kind == "purchase" else "sale"
        self.on_edit = on_edit
        self._rows = []
        self.period = tk.PeriodBar(f"tax_plain_{self.kind}_period")
        self.period.changed.connect(self.reload)
        self.q = kit.LineEdit()
        self.q.setPlaceholderText("بحث في كل الفترات: رقم الفاتورة · الاسم ·"
                                  " رقم الباركود/الصنف…")
        live_search(self.q, self.reload)
        self.c_n = StatChip("الفواتير العادية", "")
        self.c_total = StatChip("الصافي", "الفواتير − المرتجعات",
                                summary=True)
        note = QtWidgets.QLabel(
            "الفواتير والمرتجعات العادية بلا ضريبة ولا ترفع للهيئة — تُعدَّل"
            " (تعود إلى تبويبها وتُحفظ برقمها) وتُحذف (يُعكس قيدها ويتحرّر"
            " رقمها). اختر «عادية» في رأس الفاتورة أو «عادي» في المرتجع"
            " لتصدر هنا.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        self.empty = QtWidgets.QLabel("")
        self.empty.setObjectName("cardSub")
        self.tbl = make_table()
        self.tbl.setColumnCount(len(COLS))
        hdr = list(COLS)
        hdr[C_PARTY] = "المورد" if self.kind == "purchase" else "العميل"
        self.tbl.setHorizontalHeaderLabels(hdr)
        fit_columns(self.tbl, [10, 8, 9, 21, 7, 9, 11, 22])
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addLayout(tk.hbox(self.period, self.q, stretch=[0, 1],
                              wrap=True))
        lay.addWidget(note)
        lay.addLayout(tk.cards(self.c_n, self.c_total))
        lay.addWidget(self.empty)
        lay.addWidget(self.tbl, 1)

    # ══════════ القراءة ══════════
    def _fetch(self, conn, q, a, b):
        if self.kind == "purchase":
            from models import set_purchases as sp
            return [{"id": r["id"], "no": r["doc_no"], "date": r["doc_date"],
                     "party": r["supplier_name"], "n": r["n_items"],
                     "weight": float(r["total_weight"] or 0),
                     "total": float(r["total"] or 0),
                     "ret": r["kind"] == RET_KIND["purchase"],
                     "entry_id": r["entry_id"]}
                    for r in sp.search(conn, q, a, b, limit=2000,
                                       plain=True)]
        from models import tax_invoices as tx
        return [{"id": r["id"], "no": r["invoice_no"],
                 "date": r["invoice_date"],
                 "party": ((r.get("buyer_name") or "").strip()
                           or r["customer_name"]),
                 "n": r["n_items"],
                 "weight": float(r["total_weight"] or 0),
                 "total": float(r["grand_total"] or 0),
                 "ret": r["kind"] == RET_KIND["sale"],
                 "entry_id": r["entry_id"]}
                for r in tx.search(conn, q, a, b, limit=2000, plain=True)]

    def reload(self, *_):
        q = self.q.text().strip()
        a, b = (("0000-01-01", "9999-12-31") if q else self.period.range())
        with db(readonly=True) as conn:
            rows = self._fetch(conn, q, a, b)
        self._rows = rows
        t = self.tbl
        t.setRowCount(0)
        t.setRowCount(len(rows) + (1 if rows else 0))
        tw = tt = 0.0
        for r, d in enumerate(rows):
            sign = -1 if d["ret"] else 1
            tw += sign * d["weight"]
            tt += sign * d["total"]
            vals = [d["no"], "مرتجع" if d["ret"] else "فاتورة", d["date"],
                    d["party"], str(d["n"] or 0),
                    tk.w(d["weight"]), tk.m(d["total"])]
            for c, v in enumerate(vals):
                t.setItem(r, c, num_item(v) if c >= 4 else text_item(v))
            t.setCellWidget(r, C_ACT, self._actions(r))
        if rows:
            n = len(rows)
            for c, v in enumerate(["الصافي", "", "", f"{n} مستند", "",
                                   tk.w(tw), tk.m(tt), ""]):
                t.setItem(n, c, num_item(v) if c >= 4 else text_item(v))
            style_total_row(t, n)
        tk.fix_rows(t, 4)
        self.c_n.set_value(str(len(rows)), (f"نتائج «{q}» في كل الفترات"
                                            if q else self.period.title()))
        self.c_total.set_value(tk.m(tt))
        self.empty.setText("" if rows else (
            f"لا نتائج لـ«{q}»." if q else
            f"لا فواتير عادية في {self.period.title()}."))
        self.empty.setVisible(not rows)

    def _actions(self, r):
        box = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(4)
        for text, tip, fn in (("عرض", "معاينة المستند وطباعته",
                               self._preview),
                              ("✏ تعديل", "يعود إلى تبويبه بأسطره"
                               " — ويُحفظ برقمه", self._edit),
                              ("🗑 حذف", "يُعكس قيدها وتعود أطقمها ويتحرّر"
                               " رقمها", self._delete)):
            b = QtWidgets.QToolButton()
            b.setObjectName("rowAct")
            b.setText(text)
            b.setToolTip(tip)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, i=r, f=fn: f(i))
            h.addWidget(b)
        return box

    # ══════════ الأفعال ══════════
    def _row(self, r):
        return self._rows[r] if 0 <= r < len(self._rows) else None

    def _preview(self, r):
        d = self._row(r)
        if not d:
            return
        try:
            from services import print_manager
            print_manager.preview_document(
                self, "set_purchase" if self.kind == "purchase"
                else "invoice", d["id"])
        except Exception as e:                       # noqa: BLE001
            err(self, e)

    def _edit(self, r):
        d = self._row(r)
        if d and callable(self.on_edit):
            try:
                self.on_edit(d["id"])
            except Exception as e:                   # noqa: BLE001
                err(self, e)

    def _delete(self, r):
        d = self._row(r)
        if not d:
            return
        what = "المرتجع العادي" if d["ret"] else "الفاتورة العادية"
        if not ask(self, f"حذف {what} {d['no']} — «{d['party']}»"
                         f" — {tk.m(d['total'])} ريال؟\n\n"
                         "يُعكس قيدها كاملاً (الأرصدة والأطقم)، وتختفي من"
                         " الكشوف، وأول مستندٍ جديد من نوعه يأخذ رقمه."):
            return
        try:
            from models import doc_delete
            msg = doc_delete.delete_document(d["entry_id"],
                                             self.user.get("username", ""),
                                             "حذف مرتجع عادي" if d["ret"]
                                             else "حذف فاتورة عادية")
            self.reload()
            info(self, msg)
        except Exception as e:                       # noqa: BLE001
            err(self, e)
