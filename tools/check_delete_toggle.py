"""5.12.110: زرّ «🗑 حذف» في كشف الحساب — يُفتح أو يُلغى لكل حساب.

    python3 tools/check_delete_toggle.py

من «إدارة حسابات الذهب» عند إضافة حساب (ومن «⚙ النوع والشاشات…» لحسابٍ
قائم): «ظاهر» أو «مخفي». يُحفظ علامةً مع قائمة الشاشات فلا يتغيّر شيءٌ في
الخادم، ولا تتأثر به شاشات الحساب — ولا نسخةٌ أقدم على أجهزته.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="deltog_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from services import plan  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


print("── 1) الحفظ مع الشاشات")
ALL, SUBS = plan.ALL_SCREENS, plan.ALL_SUBS
check("كل الشاشات وزرّ الحذف ظاهر ⇒ «الكل» كما كان (قائمة فارغة)",
      plan.pack_screens(ALL, SUBS) == [] and plan.pack_screens(ALL, SUBS, no_delete=False) == [])
raw = plan.pack_screens(ALL, SUBS, no_delete=True)
check("كل الشاشات وزرّ الحذف مخفي ⇒ قائمةٌ صريحة بكل الشاشات وعلامتها",
      plan.NO_DELETE in raw and plan.STRICT in raw and all(s in raw for s in ALL), raw[-3:])
p = plan.normalize({"type": plan.FACTORY, "screens": raw})
check("المقروء: زرّ الحذف مخفي والعلامة ليست شاشة", p["no_delete"] and plan.NO_DELETE not in p["screens"]
      and not plan.delete_ok(p), p["no_delete"])
check("ولا تنقص شاشةٌ ولا قسم", all(plan.allows(p, s) for s in ALL)
      and all(plan.chosen_subs(p, par) == tuple(subs) for par, subs in plan.SUB_SCREENS.items()))
check("والمحفوظ على الجهاز يُقرأ ثانيةً كما هو", plan.normalize(p)["no_delete"]
      and plan.normalize(p)["screens"] == p["screens"])
q = plan.normalize({"type": plan.FACTORY, "screens": plan.pack_screens(ALL, SUBS)})
check("بلا علامة ⇒ الزرّ ظاهر", plan.delete_ok(q) and not q["no_delete"])
check("بلا خطة (المدير العام · حساب محلي) ⇒ ظاهر", plan.delete_ok({}) and plan.delete_ok(None) is True)
few = ["لوحة التحكم", "كشف حساب", "مبيعات/مرتجعات"]
a = plan.normalize({"type": plan.SHOP, "screens": plan.pack_screens(few, [], no_delete=True)})
b = plan.normalize({"type": plan.SHOP, "screens": plan.pack_screens(few, [])})
check("شاشاتٌ مختارة: الإخفاء لا يغيّر ما يظهر منها", all(plan.allows(a, s) == plan.allows(b, s) for s in ALL)
      and a["no_delete"] and not b["no_delete"])
# نسخةٌ أقدم (بلا معرفة العلامة): القائمة صريحة ⇒ «الشاشة ∈ القائمة» — فلا تختفي شاشة
old_view = [s for s in ALL if s in set(raw)]
check("نسخةٌ أقدم على جهاز الحساب: كل الشاشات باقية (العلامة تُتجاهل)", old_view == list(ALL))

print("── 2) نافذة الخطة (إضافة حساب · ⚙ النوع والشاشات)")
from ui.plan_dialog import PlanDialog  # noqa: E402
d = PlanDialog(None, "حساب جديد")
check("حسابٌ جديد: الخيار ظاهر في النافذة، وافتراضه «ظاهر»",
      d.delete_btn.currentData() is True and not d.values()["no_delete"]
      and d.delete_btn.count() == 2, [d.delete_btn.itemText(i) for i in range(d.delete_btn.count())])
d.delete_btn.setCurrentIndex(1)
v = d.values()
check("«مخفي» ⇒ يُحفظ مع الشاشات", v["no_delete"] and plan.NO_DELETE in v["screens"], v["screens"][-2:])
d2 = PlanDialog(None, "حساب قائم", current=v)
check("فتحُ الحساب ثانيةً: «مخفي» كما حُفظ والشاشات كما هي",
      d2.delete_btn.currentIndex() == 1 and sorted(d2.checked()) == sorted(d.checked()))
d2.delete_btn.setCurrentIndex(0)
v2 = d2.values()
check("ثم «ظاهر» ⇒ تزول العلامة", not v2["no_delete"] and plan.NO_DELETE not in (v2["screens"] or []))
from ui.super_admin_screen import _plan_text  # noqa: E402
check("رسالة الحفظ تقول حال الزرّ", "زر الحذف في كشف الحساب: مخفي" in _plan_text(v)
      and "زر الحذف في كشف الحساب: ظاهر" in _plan_text(v2), _plan_text(v))

print("── 3) كشف الحساب عند الحساب")
import ui.general_ledger_screen as gls  # noqa: E402
SAID = []
gls.err = lambda *a, **k: SAID.append(a[1:])
gls.ask = lambda *a, **k: SAID.append(a[1:]) or True


def dels(user_plan):
    plan.set_current(user_plan)
    gl = gls.GeneralLedgerScreen({"username": "t", "role": "admin", "role_local": "admin"})
    gl.resize(1300, 760)
    gl.show()
    app.processEvents()
    out = [b for b in gl.findChildren(QtWidgets.QPushButton) if b.text().strip() == "🗑 حذف"
           and b.isVisibleTo(gl)]
    return gl, out


gl, got = dels(None)
check("المدير العام / بلا خطة: «🗑 حذف» ظاهر", len(got) == 1)
gl, got = dels({"type": plan.FACTORY, "screens": plan.pack_screens(ALL, SUBS)})
check("حسابٌ زرّه «ظاهر»: «🗑 حذف» ظاهر", len(got) == 1)
gl, got = dels({"type": plan.FACTORY, "screens": raw})
check("حسابٌ زرّه «مخفي»: لا «🗑 حذف» في الكشف", not got)
n = len(SAID)
gl.delete_doc()
check("ولا يحذف شيئاً ولو طُلب", len(SAID) == n)
check("والملاحظة أسفل الكشف بلا ذكر الحذف", not any(
    "الحذف" in w.text() for w in gl.findChildren(QtWidgets.QLabel) if w.isVisibleTo(gl)))
check("وباقي الأزرار كما هي (تعديل · عكس نوع الفاتورة · معاينة)", all(
    any(t in b.text() for b in gl.findChildren(QtWidgets.QPushButton))
    for t in ("تعديل", "عكس نوع الفاتورة", "معاينة")))
plan.set_current(None)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
