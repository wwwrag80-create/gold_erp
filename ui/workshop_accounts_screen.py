# -*- coding: utf-8 -*-
"""شاشة حسابات الورشة — مقارنة أرصدة عدة حسابات في واجهة واحدة.

الغرض: بدل فتح كشف كل حساب على حدة، يُضاف الحساب سطراً في جدول
مقارنة يعرض إجمالي المدين والدائن (ذهباً ونقداً) والرصيد الحالي —
فتُقارَن حسابات الورشة التشغيلية دفعةً واحدة.
"""
import json
from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import karat_view as kv
from ui.widgets.common import (ask, big_label, date_edit, dstr, err, fill,
                               info, make_table, search_combo, title_label)
from services import numfmt as _nf
from services import work_year as _wy
from ui.widgets.wrap_row import WrapRow


class WorkshopAccountsScreen(QtWidgets.QWidget):
    STATE_FILE = "workshop_compare.json"

    def __init__(self, user):
        super().__init__()
        self.user = user
        # المقارنة تُحفظ بين الجلسات: المستخدم يبني مقارنته مرة
        # ويجدها كما تركها — لا يعيد بناءها كل فتح.
        self.rows = self._load_state()

        self.account = search_combo("اكتب رقم الحساب أو اسمه…")
        # (5.12.19) يسع اسم الحساب الطويل كاملاً («1100 — خزينة التصنيع
        # (تشغيل — أوزان ذهب وفصوص)») بأي مقاس خط
        try:
            from ui import theme
            _s = float(theme.current_scale() or 1.0)
        except Exception:
            _s = 1.0
        self.account.setMinimumWidth(int(360 * _s))
        self.account.setMaximumWidth(int(460 * _s))
        self.account.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                                   QtWidgets.QSizePolicy.Fixed)
        self.d_from = date_edit()
        self.d_from.setDate(
            _wy.qstart())
        self.d_to = date_edit()
        # المدة تُختار باسمها فتُحسب تواريخها وتتحدّث الأرصدة فوراً (4.49)
        from models import dash_panels as _dp
        self._dp = _dp
        self.period = kit.ComboBox()
        for k, lbl in _dp.PERIODS:
            self.period.addItem(lbl, k)
        self.period.setCurrentIndex(self.period.findData("year"))
        self.period.currentIndexChanged.connect(self._period_picked)

        btn_add = kit.PushButton("➕ إضافة الحساب للمقارنة")
        btn_add.setObjectName("homeBtn")
        btn_add.clicked.connect(self.add_account)
        btn_del = kit.PushButton("🗑 حذف السطر")
        btn_del.clicked.connect(self.remove_row)
        btn_clear = kit.PushButton("↺ تفريغ الجدول")
        btn_clear.clicked.connect(self.clear_all)
        btn_reload = kit.PushButton("↻ تحديث الأرصدة")
        btn_reload.clicked.connect(self.reload_all)
        btn_print = kit.PushButton("🖨 طباعة المقارنة")
        btn_print.clicked.connect(self.print_cmp)

        head = WrapRow()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("الحساب:"))
        head.addWidget(self.account, 0)
        head.addWidget(QtWidgets.QLabel("المدة:"))
        head.addWidget(self.period, 0)
        head.addWidget(QtWidgets.QLabel("من:"))
        head.addWidget(self.d_from, 0)
        head.addWidget(QtWidgets.QLabel("إلى:"))
        head.addWidget(self.d_to, 0)
        head.addWidget(btn_add, 0)
        head.addStretch(1)

        row2 = WrapRow()
        row2.addWidget(btn_reload)
        row2.addWidget(btn_del)
        row2.addWidget(btn_clear)
        row2.addWidget(btn_print)
        row2.addStretch(1)

        self.table = make_table()
        self.summary = big_label()
        note = QtWidgets.QLabel(
            "اختر حساباً واضغط «إضافة» لينزل سطراً في الجدول، ثم أضف "
            "حساباً آخر — فتقارن أرصدة عدة حسابات في واجهة واحدة.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("حسابات الورشة — مقارنة الأرصدة"))
        lay.addWidget(note)
        lay.addLayout(head)
        lay.addLayout(row2)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.summary)
        self.refresh()

    def _period_picked(self, *_):
        k = self.period.currentData()
        if k == "custom":
            return
        if k == "all":
            self.d_from.setDate(QtCore.QDate(2000, 1, 1))
            self.d_to.setDate(QtCore.QDate.currentDate())
        else:
            d1, d2 = self._dp.period_range(k, _wy.ref_date())
            self.d_from.setDate(QtCore.QDate.fromString(d1, "yyyy-MM-dd"))
            self.d_to.setDate(QtCore.QDate.fromString(d2, "yyyy-MM-dd"))
        if self.rows:
            self.reload_all()

    # ══════════ الحفظ بين الجلسات ══════════
    def _state_path(self, read=False):
        # 5.12.66: بجوار قاعدة المصنع — حساباته هو (معرّفاتها تخصّه)
        try:
            from services.tenant_db import factory_file
            new, legacy = factory_file(self.STATE_FILE)
            new.parent.mkdir(parents=True, exist_ok=True)
            return (legacy or new) if read else new
        except Exception:
            import config
            d = Path(config.BASE_DIR) / "data"
            d.mkdir(parents=True, exist_ok=True)
            return d / self.STATE_FILE

    def _load_state(self):
        try:
            p = self._state_path(read=True)
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                rows = [x for x in data if isinstance(x, dict)
                        and x.get("id")]
                # ما لا يطابق حسابات هذا المصنع (رقماً واسماً) لا يُعرض
                with db(readonly=True) as conn:
                    have = {(r["id"], r["code"]) for r in conn.execute(
                        "SELECT id, code FROM accounts")}
                return [x for x in rows
                        if (x.get("id"), x.get("code")) in have]
        except Exception:
            pass
        return []

    def _save_state(self):
        try:
            self._state_path().write_text(
                json.dumps([{k: r[k] for k in ("id", "code", "name")}
                            for r in self.rows], ensure_ascii=False),
                encoding="utf-8")
        except Exception:
            pass

    # ══════════ البيانات ══════════
    def refresh(self):
        try:
            with db() as conn:
                accs = conn.execute(
                    "SELECT id, code, name FROM accounts WHERE is_postable=1"
                    " ORDER BY code").fetchall()
            cur = self.account.currentData()
            self.account.clear()
            for a in accs:
                self.account.addItem(f"{a['code']} — {a['name']}", a["id"])
            if cur is not None:
                i = self.account.findData(cur)
                if i >= 0:
                    self.account.setCurrentIndex(i)
            if self.rows:
                self.reload_all()      # يحدّث أرصدة المقارنة المحفوظة
            else:
                self.render()
        except Exception as e:
            err(self, e)

    def _totals(self, conn, account_id):
        """إجمالي المدين والدائن والرصيد خلال الفترة."""
        r = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit),0) gd,"
            " COALESCE(SUM(l.gold_credit),0) gc,"
            " COALESCE(SUM(l.cash_debit),0) cd,"
            " COALESCE(SUM(l.cash_credit),0) cc"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " WHERE e.is_deleted=0 AND l.account_id=?"
            " AND e.entry_date BETWEEN ? AND ?",
            (account_id, dstr(self.d_from), dstr(self.d_to))).fetchone()
        return (round(r["gd"], 3), round(r["gc"], 3),
                round(r["cd"], 2), round(r["cc"], 2))

    def add_account(self):
        try:
            aid = self.account.currentData()
            if aid is None:
                raise ValueError("اختر حساباً من القائمة")
            if any(x["id"] == aid for x in self.rows):
                raise ValueError("الحساب مضاف مسبقاً في الجدول")
            with db() as conn:
                a = conn.execute(
                    "SELECT code, name FROM accounts WHERE id=?",
                    (aid,)).fetchone()
                gd, gc, cd, cc = self._totals(conn, aid)
            self.rows.append({
                "id": aid, "code": a["code"], "name": a["name"],
                "gd": gd, "gc": gc, "cd": cd, "cc": cc})
            self.render()
            self._save_state()
        except Exception as e:
            err(self, e)

    def reload_all(self):
        try:
            with db() as conn:
                for x in self.rows:
                    gd, gc, cd, cc = self._totals(conn, x["id"])
                    x.update({"gd": gd, "gc": gc, "cd": cd, "cc": cc})
            self.render()
            self._save_state()
        except Exception as e:
            err(self, e)

    def remove_row(self):
        i = self.table.currentRow()
        if 0 <= i < len(self.rows):
            self.rows.pop(i)
            self.render()
            self._save_state()

    def clear_all(self):
        if self.rows and ask(self, "تفريغ جدول المقارنة؟"):
            self.rows = []
            self.render()
            self._save_state()

    def render(self):
        data = []
        tg = tc = 0.0
        for x in self.rows:
            gbal = round(x["gd"] - x["gc"], 3)
            cbal = round(x["cd"] - x["cc"], 2)
            tg += gbal
            tc += cbal
            data.append((
                f"{x['code']} — {x['name']}",
                f"{_nf.f2(x['gd'])}", f"{_nf.f2(x['gc'])}", _nf.f2(gbal),
                f"{_nf.f2(x['cd'])}", f"{_nf.f2(x['cc'])}", _nf.f2(cbal)))
        fill(self.table,
             ["الحساب", "مدين ذهب", "دائن ذهب", "رصيد الذهب",
              "مدين نقد", "دائن نقد", "رصيد النقد"], data)
        self.summary.setText(
            f"{len(self.rows)} حساب   |   مجموع أرصدة الذهب: "
            f"{_nf.f2(kv.g(tg))} {kv.unit()}   |   "
            f"مجموع أرصدة النقد: {_nf.f2(tc)} ريال")

    def print_cmp(self):
        try:
            from services import print_manager
            print_manager.preview_document(
                self, "workshop_accounts", 0, rows=self.rows,
                date_from=dstr(self.d_from), date_to=dstr(self.d_to))
        except Exception as e:
            err(self, e)
