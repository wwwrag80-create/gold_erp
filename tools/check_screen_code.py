# -*- coding: utf-8 -*-
"""رمز شاشة «الحسابات والإيقاف»: وضعه وتغييره ونسيانه وإلغاؤه (5.12.143).

    python3 tools/check_screen_code.py [مجلد_الصور]

طلب صاحب النظام: «شاشة إيقاف الحسابات أبغى أغيّر رمز الشاشة هذه»."""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="scode_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
from ui import styles  # noqa: E402

styles.apply(app)
from services import link_backup, screen_code as sc, usb_restore  # noqa: E402
from ui import screen_code_dialog as scd, super_admin_screen as sas  # noqa: E402,E501

OK, BAD = [], []
PW = "Login-Pass-1"


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


def pw_ok(_u, p):
    return p == PW


OPEN = []


def show(d):
    """نافذةٌ واحدة ظاهرة، وكلها محفوظة: المتروكة بلا مرجعٍ قد يجمعها بايثون
    وهي تُرسم فيسقط الفحص (في البرنامج يحفظها `exec_` حتى تُغلق)."""
    for old in OPEN:
        old.hide()
    OPEN.append(d)
    d.show()
    return d


def access(user="admin"):
    return show(scd.AccessDialog(None, user, pw_ok))


def tries(d, text):
    d.edit.setText(text)
    d.go()
    return d.result() == QtWidgets.QDialog.Accepted


def change(cur, new, again=None, user="admin", verified=False):
    d = show(scd.CodeDialog(None, user, pw_ok, verified))
    if d.cur is not None:
        d.cur.setText(cur)
    d.new.setText(new)
    d.again.setText(new if again is None else again)
    d.go()
    return d.result() == QtWidgets.QDialog.Accepted, d.bad.text()


print("① بلا رمزٍ موضوع: كلمة مرور الحساب كما كانت")
d = access()
check("تُطلب كلمة المرور ولا زرّ «نسيت الرمز؟»", "كلمة مرور حسابك (admin)"
      in d.head.text() and d.b_forgot.isHidden())
check("والخاطئة تُقال داخل النافذة", not tries(d, "x")
      and "غير صحيحة" in d.bad.text() and d.bad.isVisible())
check("والصحيحة تفتح", tries(d, PW) and not d.forgot)
check("والفارغة لا تُحسب محاولة", not tries(access(), " ")
      and not sc._row("admin").get("fails"))

print("② وضع الرمز وتغييره")
for args, word in ((("خطأ", "4321"), "غير صحيحة"), ((PW, "123"), "الأقل"),
                   ((PW, "4321", "4322"), "متطابقين"),
                   (("", "4321"), "أولاً")):
    ok, why = change(*args)
    check(f"يُرفض: {word}", not ok and word in why and not sc.is_set("admin"),
          why)
ok, why = change(PW, "٤٣٢١")
check("يُوضع بكلمة مرور الحساب", ok and sc.is_set("admin"), why)
raw = (sc._path()).read_text(encoding="utf-8")
check("ويُحفظ بصمةً لا رمزاً", "4321" not in raw and "٤٣٢١" not in raw
      and "pbkdf2" in raw.lower() or "$" in raw, raw)
d = access()
check("فتُطلب الشاشةُ برمزها", "رمز هذه الشاشة" in d.head.text()
      and not d.b_forgot.isHidden())
check("وكلمة المرور ليست الرمز", not tries(d, PW)
      and "الرمز غير صحيح" in d.bad.text(), d.bad.text())
check("والرمز يفتحها — بالأرقام العربية أو الإنجليزية",
      tries(d, "4321") and tries(access(), "٤٣٢١") and tries(access(), "4321 "))
check("والعدّاد صُفّر بالصحيح", not sc._row("admin").get("fails"))
ok, why = change("4321", "new-55")
check("ويُغيَّر بالرمز الحالي، والقديم لا يفتح", ok
      and sc.check("admin", "new-55") and not sc.check("admin", "4321"), why)
ok, why = change(PW, "9999")
check("وبكلمة مرور الحساب كذلك", ok and sc.check("admin", "9999"), why)
check("ولكل مديرٍ رمزه", not sc.is_set("other") and "كلمة مرور حسابك (other)"
      in access("other").head.text())
check("واسم المستخدم بأي حالة أحرف", sc.is_set("Admin "))

print("③ نسيه أو أراد إلغاءه")
d = access()
d.b_forgot.click()
check("«نسيت الرمز؟» يطلب كلمة المرور", "كلمة مرور حسابك" in d.head.text()
      and d.b_forgot.isHidden())
check("والرمز لا يُقبل مكانها", not tries(d, "9999"))
check("وكلمة المرور تفتح وتُعلَم أنه نسيه", tries(d, PW) and d.forgot)
ok, _w = change(None, "7777", verified=True)
check("فيضع غيره بلا سؤالٍ ثانٍ", ok and sc.check("admin", "7777"))
d = show(scd.CodeDialog(None, "admin", pw_ok))
d.b_off.click()
check("«إلغاء الرمز» لا يعمل بلا الرمز الحالي", sc.is_set("admin")
      and d.bad.text())
d.cur.setText("7777")
d.b_off.click()
check("وبه تعود الشاشة لكلمة المرور", not sc.is_set("admin")
      and "كلمة مرور" in d.done_text and tries(access(), PW))

print("④ التخمين: خمس محاولات ثم دقيقة — ولو أُعيد تشغيل البرنامج")
change(PW, "2468")
now = [1_900_000_000.0]
sc.time = type("T", (), {"time": staticmethod(lambda: now[0])})
d = access()
res = [tries(d, f"000{i}") for i in range(5)]
check("الخامسة تقول كم ينتظر", not any(res) and "ثانية" in d.bad.text(),
      d.bad.text())
check("والرمز الصحيح لا يفتح أثناء الوقفة — ولا من نافذةٍ جديدة",
      not tries(d, "2468") and not tries(access(), "2468"))
check("ولا يُغيَّر الرمز أثناءها", not change("2468", "1357")[0])
now[0] -= 500_000
check("وساعةٌ أُرجعت لا تُطيلها على صاحبها", sc.wait_left("admin") <= 61,
      sc.wait_left("admin"))
now[0] += 500_061
check("وبعد الدقيقة يفتح", tries(access(), "2468"))

print("⑤ الشاشة نفسها")
S_ = sas.SuperAdminScreen
S_._password_ok = classmethod(lambda cls, u, p: p == PW)
S_.load_users = lambda self, *a, **k: None
seen = []


def answer(fill):
    """يكتب في النافذة المفتوحة ثم Enter — كما يفعل المستخدم."""
    def go():
        w = app.activeModalWidget()
        if w is None:
            return QtCore.QTimer.singleShot(30, go)
        seen.append(type(w).__name__)
        fields = [e for e in w.findChildren(QtWidgets.QLineEdit)
                  if e.echoMode() == QtWidgets.QLineEdit.Password]
        if fill is None:
            return w.reject()
        for e, t in zip(fields, fill):
            e.setFocus()
            e.setText(t)
        QtTest.QTest.keyClick(fields[-1], QtCore.Qt.Key_Return)
    QtCore.QTimer.singleShot(30, go)


par = QtWidgets.QWidget()
par.user = {"username": "admin"}
answer(None)
check("إلغاء النافذة لا يفتح الشاشة", S_.request_access(par) is False
      and not S_._unlocked)
answer(["2468"])
check("وبالرمز تُفتح مرةً واحدة لكل تشغيل", S_.request_access(par)
      and S_.request_access(par) and seen == ["AccessDialog"] * 2, seen)
check("ولا تبقى مفتوحةً لمديرٍ آخر دخل بعده", S_._unlocked == "admin")
S_._unlocked = False


def forgot():
    w = app.activeModalWidget()
    if w is None:
        return QtCore.QTimer.singleShot(30, forgot)
    w.b_forgot.click()
    w.edit.setText(PW)
    answer(["8642", "8642"])       # نافذة الرمز الجديد التالية
    w.go()


QtCore.QTimer.singleShot(30, forgot)
check("ومن نسيه يفتحها بكلمة مروره ثم يضع غيره", S_.request_access(par)
      and seen[-1] == "CodeDialog" and sc.check("admin", "8642"), seen)
scr = S_({"username": "admin", "role": "super_admin", "is_super": True,
          "full_name": "المدير"})
told = []
sas.kit.notify = lambda _p, t, *a, **k: told.append(t)
check("وزرّ «تغيير رمز الشاشة» ظاهرٌ بجوار اسمها",
      scr.title_widgets() == [scr.btn_code]
      and "تغيير رمز الشاشة" in scr.btn_code.text())
answer(["8642", "1122", "1122"])
scr.btn_code.click()
check("ويعمل ويؤكّد الحفظ", sc.check("admin", "1122") and told
      and "حُفظ الرمز" in told[-1], told)

from ui import main_window as mw  # noqa: E402

told2 = []
mw.err = lambda _p, e, *a, **k: told2.append(str(e))
S_._unlocked = False
real_, S_.request_access = S_.request_access, classmethod(
    lambda *a, **k: (_ for _ in ()).throw(RuntimeError("تعذّر السؤال")))
fake = type("W", (), {"screens": [scr], "user": {"username": "admin"}})()
check("وخطأٌ في السؤال نفسه لا يفتحها بلا رمز — ويُقال",
      mw.MainWindow._guard_screen(fake, 0) is False and told2, told2)
fake.screens = [QtWidgets.QWidget()]
check("وباقي الشاشات تُفتح بلا سؤال", mw.MainWindow._guard_screen(fake, 0))

print("⑥ الرمز لهذا الجهاز وحده")
check("لا يدخل نسخة الرابط", link_backup._skip(sc.FILE)
      if hasattr(link_backup, "_skip") else sc.FILE in link_backup.SECRET)
check("والاستعادة لا تمسّه", f"data/{sc.FILE}" in usb_restore.KEEP_LOCAL)
if OUT:
    for n, w in (("code_access", access()),
                 ("code_change", scd.CodeDialog(None, "admin", pw_ok))):
        show(w)
        app.processEvents()
        w.grab().save(f"{OUT}/{n}.png")

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
for n in BAD:
    print("   ✘", n)
sys.stdout.flush()
os._exit(1 if BAD else 0)
