# -*- coding: utf-8 -*-
"""النسخة السحابية لرابط المدير: يختارها المدير العام لكل حساب (5.12.141).

    python3 tools/check_cloud_choice.py [مجلد_الصور]

طلب صاحب النظام: «أبغى أحدد تفعيل أو إلغاء نسخة الرابط سحابياً أو لا. مثل العملاء
الجدد: ممكن ما أبغى لهم شيء سحابة، يكون كالعادة عبر مباشر».
(والحذف من السحابة نفسها: check_link_cloud · والمرور بالخادم: check_admin_cloud)
"""
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="cchoice_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
from ui import styles  # noqa: E402

styles.apply(app)
from services import cloud_auth, licensing, link_cloud as lc, plan  # noqa: E402
from services import models_web as mw  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


def shot(w, name):
    app.processEvents()
    if OUT:
        w.grab().save(f"{OUT}/{name}.png")


ALL, SUBS = plan.ALL_SCREENS, plan.ALL_SUBS
print("── 1) الحفظ مع خطة الحساب")
raw = plan.pack_screens(ALL, SUBS, no_cloud=True)
p = plan.normalize({"type": plan.FACTORY, "screens": raw})
check("«مباشر فقط» مع كل الشاشات: يُقرأ «الكل» — فالشاشة الجديدة تظهر له",
      p["no_cloud"] and p["screens"] == [] and not p["no_delete"]
      and plan.allows(p, "شاشةٌ تُضاف غداً"), p)
check("ونسخةٌ أقدم على جهازه ترى كل شاشاته (العلامات تُتجاهل)",
      all(s in raw for s in ALL) and plan.STRICT in raw)
check("والمحفوظ على الجهاز يُقرأ ثانيةً كما هو", plan.normalize(p) == p)
check("بلا علامة أو بلا خطة ⇒ السحابة كما كانت", plan.cloud_ok({})
      and plan.cloud_ok(plan.normalize({"type": "shop", "screens": []})))
few = ["كشف حساب", "مبيعات/مرتجعات"]
sub = [k for k in SUBS if k.startswith("العملاء — المبيعات والسداد")][:1]
CASES = {
    "كل الشاشات": [],
    "شاشات مختارة": plan.pack_screens(few, ()),
    "شاشة وقسمٌ منها": plan.pack_screens(
        few + ["العملاء — المبيعات والسداد"], sub),
    "زرّ الحذف مخفي": plan.pack_screens(few, (), no_delete=True),
    "الكل وزرّ الحذف مخفي": plan.pack_screens(ALL, SUBS, no_delete=True),
    "خطةٌ قديمة بلا علامة": ["كشف حساب"],
}
bad = []
for name, scr in CASES.items():
    a = plan.normalize({"type": "shop", "screens": scr})
    off = plan.normalize({"type": "shop", "screens": plan.with_cloud(a, False)})
    on = plan.normalize({"type": "shop", "screens": plan.with_cloud(off, True)})
    same = all(plan.allows(a, s) == plan.allows(off, s) == plan.allows(on, s)
               for s in ALL) and a["no_delete"] == off["no_delete"] \
        == on["no_delete"] and all(
            plan.chosen_subs(a, x) == plan.chosen_subs(off, x)
            == plan.chosen_subs(on, x) for x in plan.SUB_SCREENS)
    if not (same and off["no_cloud"] and not on["no_cloud"]):
        bad.append((name, a, off, on))
check(f"الإلغاء ثم الإعادة لا يغيّران غيرها ({len(CASES)} خطط)", not bad, bad)

print("── 2) نافذة الحساب عند المدير العام")
from ui.plan_dialog import PlanDialog  # noqa: E402

d = PlanDialog(None, "الحساب الجديد «محل الواحة»")
check("حسابٌ جديد: «مباشر فقط» ما لم يُختر غيره",
      not d.cloud_ok() and d.values()["no_cloud"] and d.cloud.count() == 2)
d.show()
d.resize(d.sizeHint())
shot(d, "plan_new")
d.cloud.setCurrentIndex(1)
check("و«مباشر + نسخة سحابية» يُحفظ بلا علامة", d.values()["screens"] == []
      and not d.values()["no_cloud"])
d.close()
d = PlanDialog(None, "قائم", current=plan.normalize(
    {"type": "shop", "screens": CASES["شاشات مختارة"], "max_devices": 1}))
check("حسابٌ قائم: يبقى كما كان (معه سحابة) حتى تغيّره", d.cloud_ok())
d.cloud.setCurrentIndex(0)
v = d.values()
d = PlanDialog(None, "قائم", current=v)
check("وما اختير يظهر حين تُفتح ثانيةً", not d.cloud_ok()
      and sorted(d.checked()) == sorted(few))
from ui.super_admin_screen import _plan_text  # noqa: E402

check("ورسالة الحفظ تقوله", "رابط المدير: مباشر فقط" in _plan_text(v)
      and "نسخة سحابية" in _plan_text(dict(v, no_cloud=False)))
from ui import account_link_dialog as ald  # noqa: E402

LINKS = [{"url": "https://fac.tail1.ts.net/m/abcdefgh12345", "mode": "funnel",
          "name": "PC", "at": "2026-12-30 10:00"}]
SET = []
dlg = ald.AccountLinkDialog(None, "محل الواحة", lambda: (LINKS, False),
                            links=LINKS, probe=lambda *a, **k: True,
                            cloud=False,
                            on_cloud=lambda on: SET.append(on) or True)
dlg.show()
end = time.time() + 1
while time.time() < end:
    app.processEvents()
    time.sleep(.01)
shot(dlg, "account_link")
check("«رابط المدير لهذا الحساب» فيه الاختيار بحاله", dlg.cloud.isVisible()
      and not dlg.cloud.isChecked() and not dlg.cloud_note.isVisible())
dlg.cloud.click()
check("نقرةٌ تحفظه في الحال وتقول متى يبدأ", SET == [True]
      and dlg.cloud_note.isVisible() and "حُفظ" in dlg.cloud_note.text())
shot(dlg, "account_link_on")
from PyQt5 import QtGui  # noqa: E402

WENT, _open = [], QtGui.QDesktopServices.openUrl
QtGui.QDesktopServices.openUrl = lambda u: WENT.append(u.toString())
b_open = next(b for b in dlg.findChildren(QtWidgets.QPushButton)
              if "فتح" in b.text())
b_open.click()
dlg.cloud.click()
b_open.click()
dlg.cloud.click()
QtGui.QDesktopServices.openUrl = _open
check("و«فتح»: بالسحابة رابطٌ يفتح والجهاز مطفأ، وبلاها رابط الجهاز نفسه",
      WENT == [lc.share_url(LINKS[0]["url"], False), LINKS[0]["url"]]
      and WENT[0] != WENT[1] and SET == [True, False, True], (WENT, SET))


from ui import super_admin_screen as sas  # noqa: E402

SAID, KEPT = [], {}
sas.err = lambda _p, e: SAID.append(str(e))
_lp, _sp = cloud_auth.list_plans, cloud_auth.set_plan


class Screen(sas.SuperAdminScreen):
    def __init__(self):
        self.plans = {}

    def _admin(self, fn):
        return fn()


def no_net(*a):
    raise ValueError("لا اتصال")


sc = Screen.__new__(Screen)
QtWidgets.QWidget.__init__(sc)
sc.plans = {}
one = plan.normalize({"type": "shop", "screens": CASES["زرّ الحذف مخفي"],
                      "expires_at": "2027-05-05", "max_devices": 2})
dlg._on_cloud = lambda on: sc._set_cloud("F-1", on)
now = dlg.cloud.isChecked()
cloud_auth.list_plans = no_net
dlg.cloud.click()
cloud_auth.list_plans = lambda: {}
dlg.cloud.click()
check("وإن تعذّر الحفظ تعود العلامة كما كانت ويُقال السبب",
      dlg.cloud.isChecked() == now and SAID[:1] == ["لا اتصال"]
      and len(SAID) == 2 and "لا خطة" in SAID[1], SAID)
cloud_auth.list_plans = lambda: {"F-1": one}
cloud_auth.set_plan = lambda *a: KEPT.update(a=a)
_nc, cloud_auth.note_cloud = cloud_auth.note_cloud, no_net
dlg.cloud.click()
cloud_auth.note_cloud = _nc
cloud_auth.list_plans, cloud_auth.set_plan = _lp, _sp
check("وما حفظه الخادم لا يُقال «فشل» وإن تعذّر حفظه على هذا الجهاز",
      dlg.cloud.isChecked() != now and len(SAID) == 2
      and KEPT["a"][0] == "F-1" and KEPT["a"][3:] == ("2027-05-05", 2)
      and plan.normalize({"screens": KEPT["a"][2]})["no_delete"], (SAID, KEPT))
dlg.close()

print("── 3) جهاز العميل")
TID = "F-TEST-1"


def device(**users):
    cloud_auth._cache_write({"users": users})
    licensing.forget_block_memo()
    return licensing.cloud_denied(TID)


def user(scr, at=1, role="factory", tid=TID):
    return {"tenant_id": tid, "role": role, "cached_at": at,
            "plan": plan.normalize({"type": "shop", "screens": scr})}


NO, YES = plan.pack_screens(few, (), no_cloud=True), plan.pack_screens(few, ())
check("خطته «مباشر فقط» ⇒ لا سحابة", device(a=user(NO)))
check("وخطته معها سحابة ⇒ تعمل", not device(a=user(YES)))
check("مستخدمان: تُتبع آخر خطةٍ وصلت", device(a=user(YES, 1), b=user(NO, 2))
      and not device(a=user(NO, 1), b=user(YES, 2)))
check("وحسابٌ آخر أو المدير العام على الجهاز نفسه لا يغيّره",
      not device(a=user(YES, 1), b=user(NO, 5, tid="F-2"),
                 c=user(NO, 9, role="super_admin")))
check("وبلا حسابٍ سحابي: كما كان", not device()
      and not licensing.cloud_denied(None))
device(a=user(YES))
check("والمدير العام على جهازه: اختياره ينطبق في الحال",
      cloud_auth.note_cloud(TID, False) and licensing.cloud_denied(TID)
      and cloud_auth.note_cloud(TID, True) and not licensing.cloud_denied(TID)
      and not cloud_auth.note_cloud("F-9", False))
from database.database import db  # noqa: E402

with db() as c:
    tok = mw.ensure_token(c)
    mw.set_enabled(c, True)
URL = f"https://fac.tail1.ts.net/m/{tok}"
mw.peek = lambda: {"settings": {"mode": "funnel"}, "running": True, "url": URL,
                   "lan": "http://192.168.1.2/m/x"}
from ui.models_link_dialog import ModelsLinkDialog  # noqa: E402

lc.tick = lambda *a, **k: False


def window():
    w = ModelsLinkDialog(None, {"username": "amal", "role": "factory"})
    w.show()
    end = time.time() + 1.2
    while time.time() < end:
        app.processEvents()
        time.sleep(.01)
    words = [x.text() for x in w.findChildren(QtWidgets.QWidget)
             if x.isVisible() and hasattr(x, "text") and callable(x.text)
             and "سحاب" in str(x.text())]
    parts = [x.isVisible() for x in (w.cloud, w.cloud_state, w.cloud_bar,
                                     w.btn_now, w.btn_perm)]
    return w, words, parts


w, words, parts = window()
check("نافذته ومعه السحابة: كما كانت", parts[0] and parts[1] and words, parts)
w.close()
_cd = licensing.cloud_denied                # القاعدة هنا بلا منشأة: خطة TID لها
licensing.cloud_denied = lambda _t: _cd(TID)
device(a=user(NO))
with db(readonly=True) as c:
    check("«مباشر فقط»: لا يُرفع شيء ولا يصل الجوالَ مفتاحُ نسخة",
          not lc.cloud_on(c) and lc._who(c) is None
          and lc.phone_config(c) is None)
check("والرابط نفسه يعمل كما هو", mw.handle(
    "GET", [tok], {}, {"Host": "fac.tail1.ts.net"}, None)["code"] == 200)
w, words, parts = window()
shot(w, "customer_link")
check("ونافذته لا تذكر السحابة ولا تعرض أزرارها", not any(parts) and not words,
      (parts, words))
check("ورابطه المباشر فيها كاملاً", w.url.text() == URL, w.url.text())
w.close()
print(f"\n{len(OK)} ✔  ·  {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
