"""ما يُسجَّل من رابط المدير = ما يُسجَّل من شاشات البرنامج — خانةً بخانة
(5.12.94).

    python3 tools/check_link_parity.py

قاعدةٌ واحدة تُنسخ نسختين: تُسجَّل العمليات نفسها في الأولى من **شاشات
البرنامج الحقيقية** (المبيعات والمرتجع · السندات · القيد اليومي · الوارد ·
المبيعات والمشتريات الضريبية ومرتجعاتهما · المشتريات النقدية)،
وفي الثانية من الرابط (بطلباته كما يرسلها الجوال)، ثم يُقارَن **كل جدولٍ**
في القاعدتين: المستندات وأرقامها وأسطرها وقيودها والمخزون وصناديق الكسر
وحالة الأطقم. والمسموح اختلافه المستخدم والوقت وسجل التتبع وحدها.

وفيه: «إلى حساب / من حساب» لذهب السند، وكل الصناديق والبنوك، وحساب الجهة إن
اختير من الدليل، والتعديل من الرابط كتعديل الشاشة، وما يفشل لا يترك أثراً.
"""
import base64
import datetime
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIDE = sys.argv[1] if len(sys.argv) > 1 else ""
T = pathlib.Path(sys.argv[2]) if SIDE else pathlib.Path(
    tempfile.mkdtemp(prefix="parity_"))
D0 = datetime.date.today().isoformat()
D1 = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()

if SIDE:
    os.environ["JADEITE_DATA_DIR"] = str(T)
    os.environ["JADEITE_STOCK_GUARD"] = "on"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    import config

    config.DB_PATH = T / "t.db"


# ══════════════════════════ البذرة ══════════════════════════
def seed():
    import main
    for _l, f in main.prepare_steps():
        f()
    from database.database import db
    from models import coa, inventory
    from models.accounts import GOLD_GROUP, acc_id
    from models.entities import add_entity
    from services import models_web as mw
    out = {}
    with db() as c:
        for k, name, typ in (("A", "محل الياسمين", "customer"),
                             ("B", "محل النخبة", "customer"),
                             ("S", "مورد الأحجار", "supplier"),
                             ("V", "شركة الريان", "customer"),
                             ("W", "عاملٌ يُصرف له مباشرة", "worker")):
            out[k] = add_entity(c, name, typ, username="t", **(
                {"vat_number": "311111111111113"} if k in "SV" else
                {"basic_salary": 2000} if k == "W" else {}))
        c.execute("UPDATE entities SET direct_pay=1 WHERE id=?", (out["W"],))
        out["N"] = c.execute("SELECT id FROM entities WHERE"
                             " entity_type='internal'").fetchone()[0]
        out["AMANA"] = coa.add_sub_account(
            c, acc_id(c, GOLD_GROUP), "الأمانات", "t",
            measurement="gold")["id"]
        out["BOX2"] = coa.add_sub_account(
            c, c.execute("SELECT parent_id FROM accounts WHERE code='1500'"
                         ).fetchone()[0], "بنك الراجحي", "t",
            measurement="cash")["code"]
        inventory.create_work_orders_batch(c, [
            {"wo_no": f"{700 + i}", "model_no": ("K1", "K2")[i % 2],
             "gold": 9 + i, "small_stones": .2, "big_stones": .3,
             "wage_per_gram": 12} for i in range(10)]
            + [{"wo_no": "0010", "gold": 500, "small_stones": 0,
                "big_stones": 0, "wage_per_gram": 5}], D1, "t")
        for code in ("1310", "1200", "1230", "1400", "4200", "5600"):
            out[code] = acc_id(c, code)
        out["Aacc"] = c.execute("SELECT account_id FROM entities WHERE id=?",
                                (out["A"],)).fetchone()[0]
        mw.ensure_token(c)
        mw.set_enabled(c, True)
        c.execute("PRAGMA user_version")
    # لا نسخةٌ ناقصة: ما في ملف WAL يدخل الملف قبل نسخه
    k = sqlite3.connect(str(config.DB_PATH))
    k.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    k.close()
    (T / "ids.json").write_text(json.dumps(out))


# ══════════════════════════ من شاشات البرنامج ══════════════════════════
class Desk:
    def __init__(self, ids):
        self.i = ids
        from PyQt5 import QtWidgets
        self.app = QtWidgets.QApplication.instance() \
            or QtWidgets.QApplication([])
        import services.invoice_share as ish
        ish.ensure_published = lambda *a, **k: None
        from ui import journal_screen, production_screen, \
            purchases_screen, sales_screen, tax_purchases_screen, \
            tax_sets_sales, vouchers_screen
        self.err = []
        user = {"id": 1, "username": "admin", "full_name": "م",
                "role": "admin", "role_local": "accountant"}
        for m in (journal_screen, production_screen, sales_screen,
                  vouchers_screen, tax_sets_sales, tax_purchases_screen,
                  purchases_screen):
            for n in ("confirm_post", "ask", "confirm_doc_date"):
                if hasattr(m, n):
                    setattr(m, n, lambda *a, **k: True)
            if hasattr(m, "err"):
                m.err = lambda w, e, *a, **k: self.err.append(str(e))
            for n in ("info", "posted"):
                if hasattr(m, n):
                    setattr(m, n, lambda *a, **k: None)
        sales_screen.QRDialog = lambda *a, **k: type(
            "Q", (), {"exec_": lambda s: 0})()
        self.v = vouchers_screen.VouchersScreen(user)
        self.s = sales_screen.SalesScreen(user)
        self.j = journal_screen.JournalScreen(user)
        self.p = production_screen.ProductionScreen(user)
        self.ts = tax_sets_sales.SetsInvoiceTab(user)
        self.tr = tax_sets_sales.SetsCreditTab(user)
        self.tp = tax_purchases_screen.PurchaseInvoiceTab(user)
        self.tq = tax_purchases_screen.PurchaseReturnTab(user)
        self.tc = purchases_screen.PurchasesScreen(user)

    @staticmethod
    def pick(cb, data):
        i = cb.findData(data)
        assert i >= 0, ("ليس في القائمة", data)
        cb.setCurrentIndex(i)

    def day(self, w, d):
        from PyQt5 import QtCore
        w.setDate(QtCore.QDate.fromString(d, "yyyy-MM-dd"))

    def done(self):
        e, self.err = self.err, []
        return e[0] if e else ""

    def voucher(self, kind, date, rows, party=None, account=None,
                box="1400", gacc=None, notes="", edit=None):
        v = self.v
        if edit:
            v.load_document(edit["id"])
        else:
            v.refresh()
        self.pick(v.kind, kind)
        acc = account
        if party:
            acc = next(a for a, e in v._acc_ent.items() if e == party)
        self.pick(v.account_combo, acc)
        self.day(v.date, date)
        self.pick(v.c_target, box)
        self.pick(v.g_acc, gacc or self.i["1310"])
        v.rows = []
        for r in rows:
            if r["kind"] == "gold":
                self.pick(v.g_karat, r["karat"])
                v.g_weight.setValue(r["weight"])
                v.g_note.setText(r.get("notes", ""))
                v.add_gold_row()
            else:
                v.c_amount.setValue(r["amount"])
                v.c_note.setText(r.get("notes", ""))
                v.add_cash_row()
        v.notes.setText(notes)
        v.save()
        v.notes.clear()
        return self.done()

    def invoice(self, kind, date, party, lines, src=None, karat=None,
                vat=False, notes="", edit=None):
        s = self.s
        if edit:
            s.load_invoice(edit["id"])
            s.items = []
        else:
            s.refresh()
            s.clear_items()
        self.pick(s.kind, kind)
        self.pick(s.customer, party)
        self.pick(s.source, src or self.i["1200"])
        if karat:
            self.pick(s.scrap_karat, karat)
        self.day(s.date, date)
        s.qr_check.setChecked(False)
        s.vat_check.setChecked(vat)
        for li in lines:
            if li.get("wage_only"):
                s._append_wage_only(li["amount"], li.get("note", ""))
                continue
            s._clear_entry()
            s.barcode.setText(li["no"])
            s.on_barcode() if hasattr(s, "on_barcode") else None
            self.pick(s.line_karat, li["karat"])
            if li.get("weight"):
                s.line_reg.setValue(li["weight"])
            s.line_wage.setValue(li["wage"])
            s.add_item()
        s.description.setText(notes)
        s.save()
        return self.done()

    def lines(self, kind, iid, drop=(), wage=None):
        """يفتح الفاتورة للتعديل: يحذف أسطراً ويغيّر أجر أسطرٍ — ثم يحفظ."""
        s = self.s
        s.load_invoice(iid)
        for n, w in (wage or {}).items():
            s.items[n]["wage"] = w
        s.items = [x for n, x in enumerate(s.items) if n not in drop]
        s.save()
        return self.done()

    def delete(self, table, rid):
        from database.database import db
        from models import doc_delete
        with db() as c:
            e = c.execute(f"SELECT entry_id FROM {table} WHERE id=?",
                          (rid,)).fetchone()[0]
            doc_delete.delete(c, e, "admin", "من رابط المدير")
        return ""

    def tax_sale(self, party, lines, pay=None, notes=""):
        t = self.ts
        t.reload()
        self.pick(t.customer, party)
        self.pick(t.acc, self.i["1230"])
        if pay:
            self.pick(t.pay.cb, pay)
        t.notes.setText(notes)
        for li in lines:
            t.e_wo.setText(li["no"])
            t.e_pieces.setValue(li.get("pieces", 1))
            t.e_reg.setValue(li["weight"])
            t.e_rate.setValue(li["rate"])
            t.add_item()
        t.post()
        return self.done()

    def _ret(self, t, doc, weight, reason):
        t.reload()
        self.pick(getattr(t, "doc", None) or t.inv, doc)
        t.reason.setEditText(reason)
        t._spins[0].setValue(weight)
        t.post()
        return self.done()

    def tax_sale_ret(self, doc, weight, reason):
        return self._ret(self.tr, doc, weight, reason)

    def tax_pur_ret(self, doc, weight, reason):
        return self._ret(self.tq, doc, weight, reason)

    def tax_pur(self, party, supinv, lines):
        t = self.tp
        t.reload()
        self.pick(t.supplier, party)
        t.sup_inv.setText(supinv)
        for li in lines:
            t.e_wo.setText(li["no"])
            t.e_pieces.setValue(li.get("pieces", 1))
            t.e_reg.setValue(li["weight"])
            t.e_rate.setValue(li["rate"])
            t.add_item()
        t.post()
        return self.done()

    def cash_pur(self, party, supinv, acc, qty, price, notes):
        t = self.tc
        t.refresh()
        self.pick(t.supplier, party)
        t.inv_no.setText(supinv)
        t.desc.setText(notes)
        self.pick(t.account, acc)
        t.l_qty.setValue(qty)
        t.l_price.setValue(price)
        t.add_line()
        t.save_purchase()
        return self.done()

    def journal(self, date, notes, lines, karat=18):
        j = self.j
        j.refresh()
        j.lines.setRowCount(0)
        j._set_karat(karat)
        self.day(j.date, date)
        j.desc.setText(notes)
        for li in lines:
            r = j.add_row()
            self.pick(j.lines.cellWidget(r, 0), li["account"])
            for c, k in ((1, "gd"), (2, "gc"), (3, "cd"), (4, "cc")):
                j.lines.cellWidget(r, c).setValue(li.get(k, 0))
        j.post()
        return self.done()

    def supply(self, date, rows, dest=None, notes=""):
        p = self.p
        p.refresh()
        p.batch = []
        self.pick(p.dest, dest or self.i["1200"])
        self.day(p.date, date)
        p.reference.setText(notes)
        for r in rows:
            p._clear_entry()
            p.wo_no.setText(r["no"])
            p.model_no.setCurrentText(r.get("model", ""))
            self.pick(p.karat, r["karat"])
            p.gold.setValue(r["gold"])
            p.small.setValue(r.get("small", 0))
            p.big.setValue(r.get("big", 0))
            p.diamond.setValue(r.get("diamond", 0))
            p.notes.setText(r.get("note", ""))
            p.add_row()
        p.post_batch()
        return self.done()


# ══════════════════════════ من رابط المدير ══════════════════════════
class Link:
    def __init__(self, ids):
        self.i, self.n = ids, 0
        from database.database import db
        from services import manager_web, models_web
        self.db, self.m, self.w = db, manager_web, models_web
        with db(readonly=True) as c:
            self.tok = models_web._get(c, models_web.K_TOKEN)
            self.sec = models_web._get(c, models_web.K_SECRET)

    def call(self, path, data):
        self.n += 1
        data = dict(data, nonce=f"parity-{self.n:05d}",
                    csrf=self.w._csrf(self.tok, self.sec))
        r = self.w.handle("POST", [self.tok] + path.split("/"), {}, {},
                          json.dumps(data).encode("utf-8"))
        b = r["body"]
        j = json.loads(b.decode("utf-8") if isinstance(b, bytes) else b)
        return "" if j.get("ok") else (j.get("error") or "?")

    def eid(self, table, rid):
        with self.db(readonly=True) as c:
            return c.execute(f"SELECT entry_id FROM {table} WHERE id=?",
                             (rid,)).fetchone()[0]

    def voucher(self, kind, date, rows, party=None, account=None,
                box="1400", gacc=None, notes="", edit=None):
        d = {"party": party, "account": account, "box": box, "date": date,
             "notes": notes, "rows": rows, "gacc": gacc or self.i["1310"]}
        return self.call(f"api/edit/{kind}/{self.eid('vouchers', edit['id'])}"
                         if edit else f"api/post/{kind}", d)

    def invoice(self, kind, date, party, lines, src=None, karat=None,
                vat=False, notes="", edit=None):
        out = []
        for li in lines:
            if li.get("wage_only"):
                out.append(li)
                continue
            li = dict(li)
            if not li.get("weight"):
                with self.db(readonly=True) as c:
                    a = self.m.wo_info(
                        c, li["no"], "sale" if kind == "sale" else "return",
                        date)
                    # كما تحوّله صفحة الرابط حين يُختار عيارٌ آخر للسطر
                    li["weight"] = a["avail"] if a["ok"] and \
                        a["karat"] == li["karat"] else round(
                            a.get("avail", 1) * a.get("karat", 18)
                            / li["karat"], 2)
            out.append(li)
        d = {"party": party, "src": src or self.i["1200"],
             "scrap_karat": karat, "date": date, "vat": vat,
             "notes": notes, "lines": out}
        return self.call(f"api/edit/{kind}/{self.eid('invoices', edit['id'])}"
                         if edit else f"api/post/{kind}", d)

    def lines(self, kind, iid, drop=(), wage=None):
        e = self.eid("invoices", iid)
        with self.db(readonly=True) as c:
            p = self.m.edit_payload(c, kind, e)
        for n, w in (wage or {}).items():
            p["lines"][n]["wage"] = w
        return self.call(f"api/edit/{kind}/{e}", {
            "party": p["party"]["id"], "src": p["src"],
            "scrap_karat": p["scrap_karat"], "date": p["date"],
            "vat": p["vat"], "notes": p["notes"],
            "lines": [x for n, x in enumerate(p["lines"]) if n not in drop]})

    def delete(self, table, rid):
        return self.call("api/delete", {"eid": self.eid(table, rid)})

    def tax_sale(self, party, lines, pay=None, notes=""):
        return self.call("tax/post/tax_sale", {
            "party": party, "subtype": "standard", "date": D0,
            "pay": pay or "credit", "pricing": "wage", "src": "free",
            "stock": self.i["1230"], "disc": 0, "notes": notes,
            "lines": lines})

    def _ret(self, kind, api, doc, weight, reason):
        r = self.w.handle("GET", [self.tok, "tax", "api", api],
                          {"id": str(doc)}, {}, None)["body"]
        rows = json.loads(r)["rows"]
        return self.call(f"tax/post/{kind}", {
            "orig": doc, "date": D0, "reason": reason,
            "rets": [{"id": rows[0]["id"], "weight": weight}]})

    def tax_sale_ret(self, doc, weight, reason):
        return self._ret("tax_sale_ret", "sret", doc, weight, reason)

    def tax_pur_ret(self, doc, weight, reason):
        return self._ret("tax_pur_ret", "pret", doc, weight, reason)

    def tax_pur(self, party, supinv, lines):
        return self.call("tax/post/tax_pur", {
            "party": party, "supinv": supinv, "date": D0, "pay": "credit",
            "pricing": "wage", "src": "free", "stock": self.i["1230"],
            "lines": lines})

    def cash_pur(self, party, supinv, acc, qty, price, notes):
        return self.call("tax/post/cash_pur", {
            "op": "buy", "party": party, "supinv": supinv, "date": D0,
            "itype": "standard", "pay": "credit", "kind": "expense",
            "treat": "standard", "notes": notes, "lines": [
                {"acc": acc, "qty": qty, "price": price, "disc": 0}]})

    def journal(self, date, notes, lines, karat=18):
        return self.call("api/post/journal", {
            "date": date, "notes": notes, "karat": karat, "lines": lines})

    def supply(self, date, rows, dest=None, notes=""):
        return self.call("api/post/supply", {
            "src": dest or self.i["1200"], "date": date, "notes": notes,
            "lines": rows})


# ══════════════════════════ العمليات نفسها ══════════════════════════
def scenario(x, i, only=None):
    """[(الاسم، ردّ العملية)] — «» = تمّت، وغيره سبب الرفض."""
    G = lambda w, k, n="": {"kind": "gold", "weight": w, "karat": k,  # noqa
                            "notes": n}
    C = lambda a, n="": {"kind": "cash", "amount": a, "notes": n}     # noqa
    L = lambda no, wage, w=0, k=18: {"no": no, "wage": wage,          # noqa
                                     "weight": w, "karat": k}
    steps = [
        ("بيع طقمين وأجر فقط", lambda: x.invoice("sale", D0, i["A"], [
            L("700", 15), L("701", 12.5),
            {"wage_only": True, "amount": 30, "note": "تلميع"}],
            notes="بيع أول")),
        ("بيع من الرقم التجميعي", lambda: x.invoice("sale", D0, i["B"], [
            L("0010", 5, 25.5), L("702", 11)])),
        ("مرتجع طقم", lambda: x.invoice("sale_return", D0, i["A"], [
            L("700", 15)], notes="رجع")),
        ("سند قبض ذهب إلى صندوق الكسر ونقد للبنك", lambda: x.voucher(
            "receipt", D0, [G(6, 21, "كسر"), G(4, 24), C(250, "دفعة")],
            party=i["A"], box="1500", notes="دفعة أولى")),
        ("سند قبض ذهب «إلى حساب» الأمانات", lambda: x.voucher(
            "receipt", D0, [G(10, 21), G(3, 18)], party=i["B"],
            gacc=i["AMANA"])),
        ("سند صرف ذهب «من حساب» الأمانات", lambda: x.voucher(
            "payment", D0, [G(2, 21)], party=i["S"], gacc=i["AMANA"],
            notes="صرف أمانة")),
        ("سند قبض نقد إلى بنكٍ أضافه المستخدم", lambda: x.voucher(
            "receipt", D0, [C(1000)], party=i["A"], box=i["BOX2"])),
        ("سند قبضٍ لجهةٍ اختير حسابها من الدليل", lambda: x.voucher(
            "receipt", D0, [C(75)], account=i["Aacc"])),
        ("سند صرفٍ لحسابٍ من الدليل", lambda: x.voucher(
            "payment", D1, [C(40)], account=i["4200"])),
        ("سند صرفٍ لعاملٍ يُحمَّل مصروفاً", lambda: x.voucher(
            "payment", D0, [C(300, "أسبوع")], party=i["W"])),
        ("قيد يومي نقد", lambda: x.journal(D0, "تسوية نقد", [
            {"account": i["1400"], "cd": 20},
            {"account": i["4200"], "cc": 20}])),
        ("قيد يومي ذهب بعيار 24", lambda: x.journal(D0, "تسوية ذهب", [
            {"account": i["AMANA"], "gd": 1.13},
            {"account": i["Aacc"], "gc": 1.13}], karat=24)),
        ("دفعة توريد بأعيرة", lambda: x.supply(D0, [
            {"no": "801", "model": "K1", "gold": 10.25, "small": .5,
             "big": 1.2, "karat": 18, "diamond": .33, "note": "جديد"},
            {"no": "802", "model": "Z9", "gold": 7.7, "karat": 21}],
            notes="دفعة 1")),
        ("تعديل السند: حساب الذهب والبنك والوزن", lambda: x.voucher(
            "receipt", D0, [G(11, 21), G(3, 18), C(5)], party=i["B"],
            gacc=i["1310"], box=i["BOX2"], edit={"id": 2})),
        ("تعديل السند: يعود إلى الأمانات بتاريخ أمس", lambda: x.voucher(
            "receipt", D1, [G(11, 21)], party=i["A"], gacc=i["AMANA"],
            box=i["BOX2"], notes="صُحِّح", edit={"id": 2})),
        ("تعديل الفاتورة: أجرٌ وطقمٌ يُضاف وآخر يُحذف", lambda: x.invoice(
            "sale", D0, i["A"], [L("700", 20), L("703", 10)],
            notes="بيع أول", edit={"id": 1})),
        ("بيع ضريبي 15% بعيار 21", lambda: x.invoice("sale", D0, i["B"], [
            L("704", 12.55, k=21), L("705", 9)], vat=True, notes="ضريبية")),
        ("بيع سطرين من رقمٍ تجميعي واحد", lambda: x.invoice(
            "sale", D0, i["B"], [L("0010", 5, 20.5), L("0010", 6, 30)])),
        ("تعديلها: حذف أولهما وأجر الثاني", lambda: x.lines(
            "sale", LAST(), drop=(0,), wage={1: 7.25})),
        ("تحويلٌ داخلي", lambda: x.invoice("sale", D0, i["N"], [
            L("706", 0)])),
        ("مرتجعٌ إلى صندوق الكسر بعيار 21", lambda: x.invoice(
            "sale_return", D0, i["B"], [L("705", 9)], src=i["1310"],
            karat=21)),
        ("حذف سند", lambda: x.delete("vouchers", 4)),
        ("حذف فاتورة: يعود طقمها ويتحرّر رقمها", lambda: x.delete(
            "invoices", LAST())),
        ("والمستند التالي يأخذ الرقم المحرَّر", lambda: x.voucher(
            "receipt", D0, [C(12)], party=i["A"])),
        ("فاتورة مبيعات ضريبية", lambda: x.tax_sale(i["V"], [
            {"no": "T-1", "pieces": 1, "weight": 10, "karat": 18,
             "rate": 20},
            {"no": "T-2", "pieces": 2, "weight": 4.5, "karat": 18,
             "rate": 12.5}], notes="ضريبية")),
        ("ومدفوعةٌ من الصندوق", lambda: x.tax_sale(i["V"], [
            {"no": "T-3", "pieces": 1, "weight": 3, "karat": 18,
             "rate": 30}], pay=i["1400"])),
        ("إشعار دائن بجزءٍ منها", lambda: x.tax_sale_ret(
            LAST(1), 4, "إرجاع بضاعة من العميل")),
        ("فاتورة مشتريات ذهب ضريبية", lambda: x.tax_pur(i["S"], "S-77", [
            {"no": "P-1", "pieces": 1, "weight": 20, "karat": 18,
             "rate": 10}])),
        ("ومرتجعٌ منها", lambda: x.tax_pur_ret(1, 5, "إرجاع للمورد")),
        ("مشتريات نقدية", lambda: x.cash_pur(
            i["S"], "E-1", "5500", 2, 100, "صيانة")),
        # ── ما يرفضه البرنامج يرفضه الرابط — ولا يبقى منه أثر
        ("✋ بيع طقمٍ مباع", lambda: x.invoice(
            "sale", D0, i["A"], [L("702", 5)])),
        ("✋ توريد رقمٍ موجود", lambda: x.supply(D0, [
            {"no": "701", "model": "K1", "gold": 1, "karat": 18}])),
        ("✋ قيدٌ غير متوازن", lambda: x.journal(D0, "خطأ", [
            {"account": i["1400"], "cd": 20},
            {"account": i["4200"], "cc": 21}])),
        ("✋ سندٌ بلا أسطر", lambda: x.voucher(
            "receipt", D0, [], party=i["A"])),
        ("✋ مرتجع أكثر من المباع", lambda: x.tax_sale_ret(
            LAST(3), 4000, "كثير")),
        ("ثم سندٌ بعدها كلها: رقمه التالي بلا فجوة", lambda: x.voucher(
            "payment", D0, [C(9)], party=i["B"])),
    ]
    def LAST(back=0):                                             # noqa
        from database.database import db
        with db(readonly=True) as c:
            return c.execute("SELECT id FROM invoices WHERE is_deleted=0"
                             " ORDER BY id DESC LIMIT 1 OFFSET ?",
                             (back,)).fetchone()[0]
    out = []
    for name, fn in steps:
        if only and name not in only:
            continue
        try:
            out.append((name, fn()))
        except Exception as e:                   # noqa: BLE001
            out.append((name, f"{type(e).__name__}: {e}"))
    return out


if SIDE == "seed":
    seed()
    sys.exit(0)
if SIDE in ("desk", "link"):
    ids = json.loads((T / "ids.json").read_text())
    side = Desk(ids) if SIDE == "desk" else Link(ids)
    (T / "res.json").write_text(json.dumps(scenario(side, ids)))
    sys.stdout.flush()
    os._exit(0)          # بلا انتظار نوافذ Qt وخيوطها


# ══════════════════════════ المقارنة ══════════════════════════
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def run(side, folder):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, __file__, side, str(folder)],
                       capture_output=True, text=True, timeout=110, env=env,
                       cwd=str(ROOT))
    if p.returncode:
        print(p.stdout[-1500:], p.stderr[-3000:])
        sys.exit(1)


# جداول لا تخصّ العملية: من فعل ومتى، والإعدادات والمسوّدات وردود الرابط
SKIP = {"audit_log", "web_nonces", "app_settings", "settings", "drafts",
        "sqlite_sequence", "entry_hashes", "integrity", "integrity_chain",
        "ui_prefs", "user_prefs", "doc_edit_snaps"}
WHO = ("created_by", "username", "user", "by", "edited_by", "deleted_by",
       "created_at", "updated_at", "edited_at", "at", "ts", "stamp",
       "posted_at", "barcode_path", "deleted_at", "hash", "prev_hash",
       "row_hash", "uid", "uuid")


def plain(k, v):
    """القيمة للمقارنة: الكسر مقرّباً، ورمز QR بلا ثانية إصداره."""
    if k == "qr_base64" and v:
        return re.sub(rb"\d\d:\d\d:\d\d", b"", base64.b64decode(v))
    return round(v, 6) if isinstance(v, float) else v


def dump(folder):
    c = sqlite3.connect(str(folder / "t.db"))
    c.row_factory = sqlite3.Row
    out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'"
                          " AND name NOT LIKE 'sqlite_%'").fetchall():
        if t in SKIP:
            continue
        rows = []
        for r in c.execute(f'SELECT * FROM "{t}"'):
            rows.append({k: plain(k, r[k]) for k in r.keys()
                         if k not in WHO})
        out[t] = rows
    c.close()
    return out


def diff(a, b):
    """أول فروق جدولين: [(رقم الصف، الخانة، البرنامج، الرابط)]."""
    out = []
    if len(a) != len(b):
        out.append(("عدد الصفوف", "", len(a), len(b)))
    for x, y in zip(a, b):
        for k in x:
            if x[k] != y.get(k) and not (x[k] in (None, "")
                                         and y.get(k) in (None, "")):
                out.append((x.get("id"), k, x[k], y.get(k)))
    return out


print("── العمليات نفسها: من شاشات البرنامج ومن رابط المدير")
run("seed", T)
for s in ("desk", "link"):
    (T / s).mkdir()
    for f in ("t.db", "ids.json"):
        shutil.copy(T / f, T / s / f)
PR = [subprocess.Popen([sys.executable, __file__, s, str(T / s)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, cwd=str(ROOT)) for s in ("desk", "link")]
for s, p in zip(("desk", "link"), PR):
    o, e = p.communicate(timeout=110)
    if not (T / s / "res.json").exists():
        print(o[-1500:], e[-3000:])
        sys.exit(1)
RES = {s: json.loads((T / s / "res.json").read_text())
       for s in ("desk", "link")}
for (n, a), (_n, b) in zip(RES["desk"], RES["link"]):
    if n.startswith("✋"):
        check(f"{n}: يُرفض من الاثنين", a and b, {"البرنامج": a, "الرابط": b})
        continue
    check(f"{n}: تُسجَّل من الاثنين", a == "" and b == "",
          {"البرنامج": a, "الرابط": b})
A, B = dump(T / "desk"), dump(T / "link")
print("── كل جدولٍ في القاعدتين")
same = 0
for t in sorted(A):
    d = diff(A[t], B.get(t, []))
    if d:
        check(f"جدول {t} متطابق", False, d[:6])
    elif A[t]:
        same += 1
check(f"متطابقة تماماً: {same} جدولاً فيها بيانات", same >= 12, same)
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
