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


def _lum(ix):
    from PyQt5 import QtGui
    im = t.viewport().grab(t.visualRect(ix)).toImage()
    return [QtGui.QColor(im.pixel(x, y)).lightness()
            for x in range(6, im.width() - 10)
            for y in range(6, im.height() - 6)]


# 5.12.104: كان حبر التحديد الغامق يُفرض على الصفّ الأسود فلا يُقرأ
from ui import theme as _th  # noqa: E402
_was = app.styleSheet()
_th.apply(app)
pump(200)
t.setCurrentCell(n - 1, 0)
pump(200)
check("   (والسطر محدّدٌ فعلاً وقت القياس)",
      [i.row() for i in t.selectionModel().selectedRows()] == [n - 1])
_l = _lum(t.model().index(n - 1, 0))
check("5.12.104: سطر «الإجمالي» مقروءٌ وهو محدّد (أبيض على أسود)",
      max(_l) - min(_l) > 120, (min(_l), max(_l)))
_btns = [b.text() for b in gl.findChildren(QtWidgets.QPushButton)]
check("5.12.104: لا زرّ «عكس بمستند جديد» في الكشف، و«تعديل» باقٍ",
      not any("بمستند" in b for b in _btns)
      and any("تعديل" in b for b in _btns), _btns)
check("5.12.107: و«🗑 حذف» فيه زرٌّ واحد",
      sum("حذف" in b for b in _btns) == 1, _btns)
app.setStyleSheet(_was)
pump(200)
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

host.resize(1130, 700)
pump(400)
from PyQt5 import QtGui as _qg  # noqa: E402
_it = [t.item(i, 2) for i in range(t.rowCount()) if t.item(i, 2)
       and "-0" in t.item(i, 2).text()]
_f = _qg.QFont(t.font())
_f.setBold(True)
_w = max(_qg.QFontMetrics(_f).horizontalAdvance(x.text()) for x in _it)
check("5.12.107: رقم السند كاملاً في عموده ولو ضاقت الشاشة (لا «S-0…»)",
      len(_it) >= N and t.columnWidth(2) >= _w + 14,
      (t.columnWidth(2), _w))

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

print("── 4) رابط المدير: كشف الحساب وكشف صندوق الكسر")
import re  # noqa: E402
from services import manager_web as mweb  # noqa: E402
with db(readonly=True) as c:
    h = mweb.stmt_page(c, "/m/x", "csrf", {"acc": str(ACC["id"])})
h = h if isinstance(h, str) else h["body"]
h = h.decode("utf-8") if isinstance(h, bytes) else h
dates = re.findall(r'<tr data-s="[^"]*"[^>]*><td class="n">(?:<input[^>]*>)?'
                   r'(\d{4}-\d\d-\d\d)', h)
check("الأقدم أعلى والأحدث أسفل", len(dates) >= N and dates == sorted(dates)
      and dates[-1] == (today - datetime.timedelta(days=1)).isoformat(),
      (len(dates), dates[:1], dates[-1:]))
check("الكشف في صندوقٍ بشريط سحبٍ ظاهر وعناوين ثابتة",
      'id="stmtbox"' in h and "::-webkit-scrollbar" in h
      and "scrollbar-width:auto" in h and "position:sticky" in h)
check("يُفتح على آخر العمليات ويحدّد آخر سطر (حتى بعد البحث والفرز)",
      "b.scrollTop=b.scrollHeight" in h and "classList.add('last')" in h
      and "scrollIntoView" in h)
check("الصفحة كلها تُمرَّر إن قصرت الشاشة (للكشف أدنى ارتفاع)",
      "min-height:320px" in h and "max-height:calc(100vh" in h)
check("وعلامته «الأحدث في الأسفل»", "الأحدث في الأسفل" in h and "الأحدث أولاً" not in h)
rows = [{"x": i} for i in range(mweb.LATEST_ROWS + 25)]
shown, hidden = mweb._chrono(rows)
check("الطويل: آخر الحركات بترتيبها، والأقدم المحجوبة تُذكر فوقه",
      hidden == 25 and shown[0]["x"] == 25 and shown[-1]["x"] == len(rows) - 1
      and "أقدم" in mweb._older_note(hidden))
src = (ROOT / "services" / "manager_web.py").read_text(encoding="utf-8")
check("وكشف صندوق الكسر كذلك", "shown, hidden = _chrono(st[\"rows\"])" in src
      and src.count('id="stmtbox"') >= 2)

print("── 5.12.57) لوحة رصيد الذهب: «عرض ▾» ما بقي عند الجهة")
from models import inventory as _inv, invoices as _invs  # noqa: E402
with db() as c:
    H = add_entity(c, "محمد الذهبي", "customer", username="t")
    _inv.create_work_orders_batch(c, [
        {"wo_no": "HB1", "model_no": "HM1", "gold": 50, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5},
        {"wo_no": "HB2", "model_no": "HM2", "gold": 50, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], today.isoformat(), "t")
    _w = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no"
        " IN ('HB1','HB2')")}
    _invs.create_sale(c, H, [{"work_order_id": _w["HB1"]},
                             {"work_order_id": _w["HB2"]}],
                      today.isoformat(), "t", apply_vat=False)
    H_CODE = c.execute("SELECT a.code FROM entities e JOIN accounts a ON"
                       " a.id=e.account_id WHERE e.id=?", (H,)).fetchone()[0]
gl.open_for_code(H_CODE)
pump(300)
check("حساب جهة: زرّ «عرض ▾» في لوحة رصيد الذهب",
      not gl.btn_gview.isHidden() and gl._held and gl._held[0] == H
      and gl.btn_gview.parent() is gl.g_bal)
check("وفيه خياران: صور · تقرير",
      [a.text() for a in gl.btn_gview.menu().actions()]
      == ["🖼 صور ما بقي عنده", "📋 تقرير بأرقام الباركود المتبقية"])
CALLS = []
import ui.widgets.common as _cmn  # noqa: E402
from services import print_manager as _pm  # noqa: E402
_cmn.preview_photos = lambda *a, **k: CALLS.append(("photos", a, k))
_pm.preview_document = lambda *a, **k: CALLS.append(("report", a, k))
gl.show_held_photos()
gl.show_held_report()
ph = [x for x in CALLS if x[0] == "photos"]
rp = [x for x in CALLS if x[0] == "report"]
check("«صور»: قالب لوحة «الصافي» لهذه الجهة — بعنوان «المتبقي عند …»",
      ph and ph[0][1][1] == "panel_photos" and ph[0][1][2] == H
      and ph[0][2]["panel"] == "net_sold" and ph[0][2]["merged"]
      and ph[0][2]["date_from"] is None
      and ph[0][2]["title"] == "المتبقي عند محمد الذهبي", ph)
check("«تقرير»: تحليل المبيعات بلوحة «الصافي» وحدها مفصّلة",
      rp and rp[0][1][1] == "customer_analytics" and rp[0][1][2] == H
      and rp[0][2]["visible"] == ["net_sold"]
      and rp[0][2]["expanded"] == ["net_sold"], rp)
_html_p = _pm.build_html("panel_photos", H, panel="net_sold", merged=True,
                         title="المتبقي عند محمد الذهبي")
_html_r = _pm.build_html("customer_analytics", H, visible=["net_sold"],
                         expanded=["net_sold"], merged=["net_sold"],
                         mode="detail")
check("والقالبان فيهما أرقام الباركود المتبقية (HB1 · HB2)",
      "HB1" in _html_p and "HB2" in _html_p and "HB1" in _html_r
      and "HB2" in _html_r)
gl.open_for_code(H_CODE)
pump(300)
if os.environ.get("SHOT"):
    def _geo(w):
        return QtCore.QRect(w.mapTo(gl, QtCore.QPoint(0, 0)), w.size())
    _r = _geo(gl.g_debit).united(_geo(gl.c_bal))
    gl.grab(_r.adjusted(-4, -4, 4, 4)).save(os.environ["SHOT"])
gl.open_for_code("1100")
pump(200)
check("وحسابٌ ليس لجهة (الصندوق): بلا «عرض»", gl.btn_gview.isHidden())

print("── 5.12.65/66) الكشف لا يتمدّد لليسار · اللوحات صفٌّ واحد صغير")
with db() as c:
    big = add_entity(c, "مؤسسة الذهب الكبرى للمجوهرات والتجارة العامة",
                     "customer", username="t")
    BIG = c.execute("SELECT a.code, a.id FROM entities e JOIN accounts a ON"
                    " a.id=e.account_id WHERE e.id=?", (big,)).fetchone()
    post_entry(c, today.isoformat(), "رصيد كبير",
               [{"account_id": BIG["id"], "cash_debit": 37037471.70,
                 "gold_debit": 123456.789},
                {"account_id": acc_id(c, "1400"), "cash_credit": 37037471.70},
                {"account_id": acc_id(c, "3900"), "gold_credit": 123456.789}],
               username="t")
gl.open_for_code(BIG["code"])


def _top(w):
    return w.mapTo(gl, QtCore.QPoint(0, 0)).y()


CHIPS = (gl.g_debit, gl.g_credit, gl.g_bal, gl.c_debit, gl.c_credit,
         gl.c_bal)


def _x(w):
    return w.mapTo(gl, QtCore.QPoint(0, 0)).x()


for width in (1700, 1000, 820):
    host.resize(width, 760)
    pump(300)
    check(f"عرض {width}: بلا شريطٍ أفقي (لا يُقصّ طرفه الأيسر)",
          host.horizontalScrollBar().maximum() == 0,
          (host.horizontalScrollBar().maximum(), gl.minimumSizeHint()))
    tops = [_top(c) for c in CHIPS]
    t_bot = _top(gl.table) + gl.table.height()
    if width >= 1000:
        check(f"عرض {width}: اللوحات الست صفٌّ واحد تحت الجدول",
              len(set(tops)) == 1 and tops[0] >= t_bot, (tops, t_bot))
    check(f"عرض {width}: لوحاتٌ صغيرة (ارتفاع ≤ 60) والجدول يأخذ الباقي",
          max(c.height() for c in CHIPS) <= 60
          and gl.table.height() >= 300,
          ([c.height() for c in CHIPS], gl.table.height()))
check("عناوين قصيرة: مدين/دائن ذهب بعياره · رصيد الذهب · مدين/دائن نقد",
      [c.title_lbl.text() for c in CHIPS][2:]
      == ["رصيد الذهب", "مدين نقد", "دائن نقد", "الرصيد النقدي"]
      and CHIPS[0].title_lbl.text().startswith("مدين ذهب")
      and CHIPS[1].title_lbl.text().startswith("دائن ذهب"),
      [c.title_lbl.text() for c in CHIPS])
check("أدنى عرضٍ للكشف أقل من 800 (لا مجموع اللوحات والأزرار)",
      gl.minimumSizeHint().width() < 800, gl.minimumSizeHint())
host.resize(1280, 760)
pump(200)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
