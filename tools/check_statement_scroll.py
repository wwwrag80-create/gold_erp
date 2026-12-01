"""كشوف الحساب تُفتح على آخر العمليات بشريط سحبٍ ظاهر (5.11.3).

    python3 tools/check_statement_scroll.py

* الكشف زمنيٌّ: الأقدم أعلى والأحدث أسفل.
* عند فتح حساب أي جهة: ينزل إلى آخر عملياته ويحدّد آخر صف — بعد أن يُرسم.
* شريط سحبٍ ظاهرٌ دائماً داخل الكشف (لا الشريط الرفيع الذي يختفي)،
  وأدنى ارتفاعٍ له فتمرَّر الصفحة كلها إن قصرت الشاشة.
* ونافذة «تفصيل حركة حساب» كذلك.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="stmt_scroll_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
today = datetime.date.today()
N = 120
with db() as c:
    E = add_entity(c, "جهة الكشف الطويل", "customer", username="t")
    ACC = c.execute("SELECT a.code, a.id FROM entities e JOIN accounts a"
                    " ON a.id=e.account_id WHERE e.id=?", (E,)).fetchone()
    for i in range(N):
        d = (today - datetime.timedelta(days=N - i)).isoformat()
        post_entry(c, d, f"عملية رقم {i + 1}",
                   [{"account_id": ACC["id"], "cash_debit": 10 + i},
                    {"account_id": acc_id(c, "1400"), "cash_credit": 10 + i}],
                   username="t")


def pump(ms=700):
    end = QtCore.QTime.currentTime().addMSecs(ms)
    while QtCore.QTime.currentTime() < end:
        app.processEvents(QtCore.QEventLoop.AllEvents, 30)


print("── 1) كشف حساب الجهة")
from ui.general_ledger_screen import GeneralLedgerScreen  # noqa: E402
host = QtWidgets.QScrollArea()                 # كما تغلّف النافذة الشاشات
host.setWidgetResizable(True)
gl = GeneralLedgerScreen({"username": "t", "role_local": "accountant"})
host.setWidget(gl)
host.resize(1280, 760)
host.show()
gl.refresh()
gl.d_from.setDate(today - datetime.timedelta(days=400)) if hasattr(gl, "d_from") else None
gl.open_for_code(ACC["code"])
pump()
t = gl.table
n = t.rowCount()
last = " ".join((t.item(n - 1, c).text() if t.item(n - 1, c) else "")
                for c in range(t.columnCount()))
first = " ".join((t.item(0, c).text() if t.item(0, c) else "")
                 for c in range(t.columnCount()))
check(f"كل العمليات ظاهرة ({N})", n >= N, n)
dates = [t.item(i, 0).text() for i in range(n)
         if t.item(i, 0) and t.item(i, 0).text()[:4].isdigit()]
latest = (today - datetime.timedelta(days=1)).isoformat()
check("الأقدم أعلى والأحدث أسفل (ثم صفّ الإجمالي)",
      dates == sorted(dates) and dates[-1] == latest
      and "الإجمالي" in last, (dates[:2], dates[-2:], last[:30]))
sb = t.verticalScrollBar()
check("يُفتح على آخر العمليات (الشريط في آخره)", sb.maximum() > 0
      and sb.value() == sb.maximum(), (sb.value(), sb.maximum()))
check("وآخر صفٍّ محدّد", t.currentRow() == n - 1, t.currentRow())
check("شريط السحب داخل الكشف ظاهرٌ دائماً",
      t.verticalScrollBarPolicy() == QtCore.Qt.ScrollBarAlwaysOn and sb.isVisible())
d = getattr(t, "scrollDelagate", None)
fluent = getattr(d, "vScrollBar", None)
check("والشريط الرفيع المختفي مُخفى", fluent is None or not fluent.isVisible())
check("للكشف أدنى ارتفاع (فتمرَّر الصفحة إن قصرت الشاشة)",
      t.minimumHeight() >= 300, t.minimumHeight())
host.resize(1280, 420)
pump(300)
check("شاشةٌ قصيرة: يظهر شريط سحبٍ للصفحة كلها",
      host.verticalScrollBar().maximum() > 0, host.verticalScrollBar().maximum())
check("ويبقى الكشف بارتفاعه لا ينضغط", t.height() >= 300, t.height())

print("── 2) فتح جهةٍ أخرى ثم العودة")
gl.open_for_code("1400")
pump(400)
gl.open_for_code(ACC["code"])
pump()
sb = t.verticalScrollBar()
check("كل فتحٍ لحسابٍ ينزل إلى آخر عملياته", sb.value() == sb.maximum()
      and t.currentRow() == t.rowCount() - 1, (sb.value(), sb.maximum()))

print("── 3) نافذة تفصيل حركة حساب")
from ui.widgets.account_movement import AccountMovementDialog  # noqa: E402
dlg = AccountMovementDialog(None, ACC["code"], "جهة الكشف الطويل",
                            (today - datetime.timedelta(days=400)).isoformat(),
                            today.isoformat())
dlg.resize(1100, 600)
dlg.show()
pump()
sb = dlg.table.verticalScrollBar()
check("تُفتح على آخر العمليات بشريط سحبٍ ظاهر",
      sb.maximum() > 0 and sb.value() == sb.maximum()
      and dlg.table.verticalScrollBarPolicy() == QtCore.Qt.ScrollBarAlwaysOn,
      (sb.value(), sb.maximum()))
dlg.close()

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
