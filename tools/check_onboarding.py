"""قائمة الانطلاق لشركةٍ جديدة (5.12).

    python3 tools/check_onboarding.py
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="onb_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import branding, onboarding  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def st(c):
    return {s["key"]: s["done"] for s in onboarding.status(c)}


print("── 1) شركةٌ جديدة")
with db(readonly=True) as c:
    s0 = st(c)
    show0 = onboarding.should_show(c)
check("خمس خطوات بترتيبها", list(s0) == ["identity", "opening", "first_doc",
                                         "backup", "link"], list(s0))
check("الشركة الجديدة: الهوية وأول عملية ورابط المدير لم تتمّ",
      not s0["identity"] and not s0["first_doc"] and not s0["link"], s0)
check("فتظهر القائمة", show0)

print("── 2) كل خطوةٍ تتمّ بعملها")
with db() as c:
    branding.save(c, dict(branding.blank(), name="مصنع الاختبار للذهب"), "t")
with db(readonly=True) as c:
    check("اعتماد هوية الشركة ← ✔", st(c)["identity"])
from models import entities, inventory, invoices  # noqa: E402
T = datetime.date.today().isoformat()
with db() as c:
    e = entities.add_entity(c, "عميل أول", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "7700", "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], T, "t")
    w = c.execute("SELECT id FROM work_orders WHERE work_order_no='7700'"
                  ).fetchone()[0]
    invoices.create_sale(c, e, [{"work_order_id": w}], T, "t", apply_vat=False)
with db(readonly=True) as c:
    s1 = st(c)
check("أول فاتورة ← ✔", s1["first_doc"], s1)
check("والفاتورة وحدها لا تُتمّ «أرصدة أول المدة»", not s1["opening"], s1)
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402
with db() as c:
    post_entry(c, T, "رصيد افتتاحي للصندوق", [
        {"account_id": acc_id(c, "1400"), "cash_debit": 500},
        {"account_id": acc_id(c, "3900"), "cash_credit": 500}], username="t")
with db(readonly=True) as c:
    check("قيدٌ افتتاحي (حساب الأرصدة الافتتاحية) ← ✔", st(c)["opening"])
from models.fiscal import set_setting  # noqa: E402
with db() as c:
    set_setting(c, "models_web_token", "tok_test_123", "t")
with db(readonly=True) as c:
    check("رابط المدير ← ✔", st(c)["link"])
from services import storage  # noqa: E402
try:
    storage.make_backup("اختبار", force=True)
except Exception as ex:
    print("   (نسخة:", ex, ")")
with db(readonly=True) as c:
    s2 = st(c)
    show2 = onboarding.should_show(c)
check("نسخةٌ احتياطية ← ✔", s2["backup"], s2)
check("اكتملت كلها: تختفي القائمة وحدها", all(s2.values()) and not show2, s2)

print("── 3) الإخفاء والواجهة")
with db() as c:
    set_setting(c, "models_web_token", "", "t")
with db(readonly=True) as c:
    check("خطوةٌ ناقصة: تعود", onboarding.should_show(c))
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.welcome_screen import WelcomeScreen  # noqa: E402
w = WelcomeScreen({"username": "t", "role": "accountant"})
w.refresh_start()
check("شاشة الترحيب تعرضها للمحاسب/المدير", not w.start.isHidden())
check("بعدد ما تمّ (4 / 5) وزر «ابدأ» للخطوة التالية",
      w.start.count.text() == "4 / 5"
      and any(b.text() == "ابدأ" for b in w.start.findChildren(
          QtWidgets.QPushButton)), w.start.count.text())
got = []
w.on_step = got.append
b = next(b for b in w.start.findChildren(QtWidgets.QPushButton)
         if b.text() == "ابدأ")
b.click()
check("زرّ الخطوة يفتح مكانها (رابط المدير)", got == ["link"], got)
s = WelcomeScreen({"username": "s", "role": "sales"})
s.refresh_start()
check("البائع لا يراها", s.start.isHidden())
w._hide_start()
with db(readonly=True) as c:
    check("«إخفاء» يخفيها نهائياً", not onboarding.should_show(c)
          and onboarding.hidden(c))
w.refresh_start()
check("ولا تعود بعد الإخفاء", w.start.isHidden())
src = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
check("النافذة الرئيسية تربط أزرارها بمكان كل خطوة",
      "self.welcome.on_step = self._start_step" in src
      and all(k in src for k in ('"opening"', '"first_doc"', 'key == "link"',
                                 'key == "backup"', 'key == "identity"')))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
