# -*- coding: utf-8 -*-
"""المستندات المحذوفة — من أي عملية — واستعادتها (5.12.73).

كل ما حُذف بزرّ «حذف» يظهر هنا بنوعه ورقمه وطرفه ووزنه ونقده ومن حذفه
ومتى ولماذا. «↺ استعادة» تعيده كما كان (`models.doc_restore`)، وما لا
يصح استعادته يُرفض بسببه ولا يُحفظ منه شيء.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit
from database.database import db
from models import doc_restore as dr
from services import numfmt as _nf
from services import karat_view as kv
from ui.widgets.common import ask, err, fill, info, make_table, title_label
from ui.widgets.table_tools import enhance as _enhance

COLS = ["تاريخ الحذف", "النوع", "الرقم", "تاريخه", "الطرف / الحسابات",
        "البيان", "ذهب", "نقد", "حذفه", "السبب"]


class DeletedDocsScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.rows, self.shown = [], []

        self.kind = kit.ComboBox()
        self.kind.setMaximumWidth(200)
        self.kind.addItem("كل الأنواع", "")
        for k, lbl in dr.KINDS.items():
            self.kind.addItem(lbl, k)
        self.kind.currentIndexChanged.connect(lambda *_: self.apply())
        self.search = kit.LineEdit()
        self.search.setPlaceholderText("بحث بالرقم أو الطرف أو البيان…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self.apply())

        b_restore = kit.PushButton("↺ استعادة المحدد")
        b_restore.setObjectName("homeBtn")
        b_restore.clicked.connect(self.restore)
        b_view = kit.PushButton("👁 عرض")
        b_view.clicked.connect(self.view)
        b_ref = kit.PushButton("⟳ تحديث")
        b_ref.setObjectName("ghost")
        b_ref.clicked.connect(self.load)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("النوع:"))
        head.addWidget(self.kind, 0)
        head.addWidget(self.search, 1)
        head.addWidget(b_restore, 0)
        head.addWidget(b_view, 0)
        head.addWidget(b_ref, 0)

        self.count = QtWidgets.QLabel("")
        self.count.setObjectName("cardSub")

        self.table = make_table()
        _enhance(self.table, key="deleted_docs")
        self.table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectRows)
        self.table.cellDoubleClicked.connect(lambda *_: self.view())

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        lay.addWidget(title_label("المستندات المحذوفة"))
        lay.addLayout(head)
        lay.addWidget(self.count)
        lay.addWidget(self.table, 1)
        QtCore.QTimer.singleShot(0, self.load)

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.rows:
            self.load()

    # ─────────────── بيانات
    def load(self):
        try:
            with db(readonly=True) as c:
                self.rows = dr.deleted_docs(c)
        except Exception as e:                       # noqa: BLE001
            err(self, e)
            self.rows = []
        self.apply()

    def apply(self):
        k = self.kind.currentData() or ""
        q = (self.search.text() or "").strip()
        out = []
        for d in self.rows:
            if k and d["kind"] != k:
                continue
            if q and q not in " ".join(str(d.get(x) or "") for x in (
                    "no", "party", "desc", "deleted_by", "reason", "label")):
                continue
            out.append(d)
        self.shown = out
        fill(self.table, COLS, [[
            (d["deleted_at"] or "")[:16], d["label"], d["no"], d["date"],
            d["party"], d["desc"],
            _nf.f2(kv.g(d["gold"])) if d["gold"] else "",
            _nf.f2(d["cash"]) if d["cash"] else "",
            d["deleted_by"], d["reason"]] for d in out])
        self.count.setText(
            f"{len(out)} مستنداً محذوفاً" if out else
            "لا مستندات محذوفة")

    def _current(self):
        r = self.table.currentRow()
        if not 0 <= r < len(self.shown):
            err(self, "اختر مستنداً من الجدول أولاً", "تنبيه")
            return None
        return self.shown[r]

    # ─────────────── أوامر
    def restore(self):
        d = self._current()
        if not d:
            return
        if not ask(self, f"استعادة {d['label']} {d['no']}"
                         f" ({d['date']})؟\n\nيعود قيده وأثره في الأرصدة "
                         "والكشوف كما كان قبل الحذف."):
            return
        try:
            msg = dr.restore_document(d["eid"], self.user["username"])
        except ValueError as e:
            err(self, e, "لا تُستعاد")
            return
        except Exception as e:                       # noqa: BLE001
            err(self, e)
            return
        info(self, msg)
        self.load()

    def view(self):
        d = self._current()
        if not d:
            return
        from services import print_manager as pm
        try:
            src, sid = d.get("src"), d.get("rec_id")
            if src and sid and src in pm.BUILDERS and src != "manual":
                pm.preview_document(self, src, sid)
            else:
                pm.preview_document(self, "manual", d["eid"])
        except Exception as e:                       # noqa: BLE001
            err(self, e)
