"""نوع الفاتورة «مفصّلة · مختصرة» في شاشتي المبيعات والمشتريات (5.12.96).

    python3 tools/check_invoice_layout.py

يُفحص: الاختيار ظاهرٌ في الشاشتين، وآخر اختيارٍ محفوظٌ لكل شاشةٍ وحدها ويعود
بعد إغلاقها، وتُفتح عليه المعاينة والطباعة (من شاشتها ومن غيرها، والمجمّعة)،
وملف PDF يطبعه وحده، ولا يمسّ القيد ولا شاشة «قبل التعديل وبعده»، ورابط
المدير يبدأ به ويتذكّر اختيار الجوال. وأن الرسم من خيطين معاً (البرنامج
والرابط) لا يخلط أعمدة أحدهما بالآخر.
"""
import datetime
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="inv_lay_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (doc_edits, entities, fiscal, inventory as inv,  # noqa: E402
                    invoices)
from services import browser_print as bp, print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:400]}]"))


D = datetime.date.today().isoformat()
with db() as c:
    inv.create_work_orders_batch(c, [
        {"wo_no": str(700 + i), "model_no": "K1", "gold": 9 + i,
         "small_stones": .2, "big_stones": .3, "wage_per_gram": 12}
        for i in range(6)], D, "t")
    A = entities.add_entity(c, "محل الياسمين", "customer", username="t")
    S = entities.add_entity(c, "مصنع الرياض", "supplier", username="t",
                            vat_number="311111111111113")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    s1 = invoices.create_sale(c, A, [{"work_order_id": W["700"]}], D, "t",
                              apply_vat=False)["id"]
    s2 = invoices.create_sale(c, A, [{"work_order_id": W["701"]}], D, "t",
                              apply_vat=False)["id"]
    st = inv.create_return_stub(c, "9001", 12, 0, 0, 0.5, 15, "t")["id"]
    p1 = invoices.create_sale_return(c, S, [{"work_order_id": st}], D, "t",
                                apply_vat=False, trade="purchase")["id"]

from ui import sales_screen as ss  # noqa: E402
from ui.purchase_invoices_screen import PurchaseInvoicesScreen  # noqa: E402

U = {"username": "t", "role_local": "accountant"}


def opened(kind, did, **kw):
    """النوع الذي تُفتح عليه الصفحة ('s' أو 'f') — من سكربتها نفسه."""
    h = bp.build_page(kind, did, viewer=True, **kw)
    m = re.search(r"var m='([sf])'", h)
    both = 'class="inv-full"' in h and 'class="inv-simple"' in h
    return m.group(1) if m and both and "var own=false" in h else "?"


def heads(html):
    """عناوين جدول البنود في مستند المحرّك الاحتياطي/PDF."""
    t = re.search(r"<table[^>]*class=\"items.*?</table>",
                  html[html.index("التشغيل") - 900:], re.S)
    return re.sub(r"<[^>]+>", " ", t.group(0)) if t else ""


print("── 1) الشاشتان: بلا خانة اختيار (5.12.113) والافتراضي مفصّلة")
sale, pur = ss.SalesScreen(U), PurchaseInvoicesScreen(U)
for nm, scr in (("المبيعات", sale), ("المشتريات", pur)):
    b = scr.inv_layout
    # 5.12.100: الاسمان «عادية · تفصيلية» (عادية أولاً)
    # 5.12.113: والاختيار من «⚙ عرض» وحده — لا يظهران في الشاشة
    check(f"{nm}: خانة النوع لا تظهر في الشاشة، والمختارة تفصيلية",
          not b.isVisibleTo(scr) and not b.b_full.isVisibleTo(scr)
          and b.b_full.isChecked() and not b.b_simple.isChecked()
          and [b.b_simple.text(), b.b_full.text()] == ["عادية", "تفصيلية"])
check("والمعاينة تُفتح مفصّلة كما كانت",
      (opened("invoices", s1), opened("invoices", p1)) == ("f", "f"))

print("── 2) مختصرة في المبيعات وحدها — وتبقى بعد إغلاق الشاشة")
with db(readonly=True) as c:
    n0 = tuple(c.execute("SELECT COUNT(*), SUM(id) FROM journal_entries"
                         ).fetchone())
sale.inv_layout.b_simple.click()
check("فاتورة البيع تُفتح مختصرة، والمشتريات بقيت مفصّلة",
      (opened("invoices", s1), opened("invoices", p1)) == ("s", "f"),
      (opened("invoices", s1), opened("invoices", p1)))
check("والاسم الثاني للقالب مثله (كشف ايطالي · رابط المدير)",
      opened("invoice", s1) == "s")
again = ss.SalesScreen(U)
check("شاشةٌ جديدة تعود بآخر اختيار",
      again.inv_layout.is_simple()
      and not PurchaseInvoicesScreen(U).inv_layout.is_simple())
from ui.widgets import common as cm  # noqa: E402

cm._PREFS["db"] = None                          # كأن البرنامج أُعيد تشغيله
check("وبعد إعادة تشغيل البرنامج",
      ss.SalesScreen(U).inv_layout.is_simple())
pur.inv_layout.b_simple.click()
sale.inv_layout.b_full.click()
check("ولكل شاشةٍ اختيارها",
      (opened("invoices", s1), opened("invoices", p1)) == ("f", "s"))
with db(readonly=True) as c:
    n1 = tuple(c.execute("SELECT COUNT(*), SUM(id) FROM journal_entries"
                         ).fetchone())
check("ولا يمسّ الاختيارُ القيود", n0 == n1, (n0, n1))

print("── 3) المجمّعة وPDF")
check("معاينة عدة فواتير معاً بنوع شاشتها",
      (opened("invoices_combined", 0, invoice_ids=[s1, s2]),
       opened("invoices_combined", 0, invoice_ids=[p1])) == ("f", "s"))
sale.inv_layout.b_simple.click()
check("ومختصرةً حين تُختار",
      opened("invoices_combined", 0, invoice_ids=[s1, s2]) == "s")
h_s, h_f = pm.build_html("invoices", s1), None
sale.inv_layout.b_full.click()
h_f = pm.build_html("invoices", s1)
check("PDF المختصرة: الباركود والوزن والأجر والأجور فقط",
      "الأجور" in h_s and "الأحجار<br/>بعد الخصم" not in h_s
      and "الأحجار<br/>بعد الخصم" in h_f and "inv-simple" not in h_s + h_f,
      (len(h_s), len(h_f)))
check("وإجمالياتهما واحدة",
      re.findall(r"إجمالي الأجور</th>\s*<td>([^<]+)", h_s)
      == re.findall(r"إجمالي الأجور</th>\s*<td>([^<]+)", h_f) != [])
sale.inv_layout.b_simple.click()
with db(readonly=True) as c:
    eid = c.execute("SELECT id FROM journal_entries WHERE source_table="
                    "'invoices' AND source_id=? AND is_deleted=0",
                    (s1,)).fetchone()[0]
    snap = doc_edits.render(c, "invoices", s1, eid)
check("و«قبل التعديل وبعده» مفصّلةٌ دائماً ليُرى كل ما تغيّر",
      "الأحجار<br/>بعد الخصم" in snap and "inv-simple" not in snap)

print("── 4) الصفحة في متصفحٍ حقيقي، ورابط المدير")
page = bp.build_page("invoices", s1, viewer=True)
from services import manager_web as mweb  # noqa: E402

resp = mweb.doc_page(["invoices", str(s1)], "/x", {})
link = resp["body"]
link = link.decode("utf-8") if isinstance(link, bytes) else link
check("الرابط: الزرّان في المستند ويبدأ بنوع البرنامج",
      "var own=true" in link and "var m='s'" in link
      and 'id="jvls"' in link and 'class="inv-simple"' in link,
      (type(resp), link[:200]))
with db(readonly=True) as c:
    vid = c.execute("SELECT id FROM work_orders LIMIT 1").fetchone()[0]
check("ولا يظهران في مستندٍ غير الفاتورة",
      "jvLayout" not in bp.build_page("set_card", vid, viewer=True))

probe = subprocess.run(["node", "-e", "require('playwright')"],
                       capture_output=True, text=True) \
    if shutil.which("node") else None
if probe is None or probe.returncode:
    print("  — المتصفح غير مثبّت هنا: تُخطّى خطواته")
else:
    out = pathlib.Path(tempfile.mkdtemp())
    (out / "v.html").write_text(page, encoding="utf-8")
    (out / "l.html").write_text(link, encoding="utf-8")
    # من خادمٍ كما يفتحها الجوال — ذاكرة صفحات file:// لا تثبت بعد إعادة
    # التحميل متى كان الجهاز مشغولاً
    class _H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=str(out))

        def log_message(self, *a):
            pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    home = f"http://127.0.0.1:{web.server_address[1]}"
    code = """
const {chromium}=require('playwright');(async()=>{
const b=await chromium.launch(),g=await b.newPage(),o=[];
const st=()=>g.evaluate(()=>[getComputedStyle(document.querySelector(
 '.inv-simple')).display,getComputedStyle(document.querySelector(
 '.inv-full')).display,document.querySelector('.jv-lay.on').id].join());
await g.goto('@V@');o.push(await st());await g.click('#jvlf');
o.push(await st());await g.reload();o.push(await st());
await g.goto('@L@');o.push(await st());await g.click('#jvlf');
await g.reload();o.push(await st());
console.log(JSON.stringify(o));await b.close();})()""".replace(
        "@V@", f"{home}/v.html").replace("@L@", f"{home}/l.html")
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True,
                       timeout=60)
    try:
        got = json.loads(r.stdout)
    except ValueError:
        got = [r.stderr[-300:]] * 5
    S1, F1 = "block,none,jvls", "none,block,jvlf"
    check("تُفتح مختصرةً وزرّها مضاء", got[0] == S1, got)
    check("وزرّ «مفصّلة» يبدّلها", got[1] == F1, got)
    check("والفتح التالي على اختيار الشاشة", got[2] == S1, got)
    check("الرابط يبدأ بنوع البرنامج", got[3] == S1, got)
    check("ثم يتذكّر اختيار الجوال", got[4] == F1, got)

print("── 5) خيطان يرسمان معاً — لا يختلطان")
want = {"v": bp.build_page("invoices", s1, viewer=True),
        "q": pm.build_html("invoices", s1)}
with db(readonly=True) as c:
    want["e"] = doc_edits.render(c, "invoices", s1, eid)
bad, stop = [], threading.Event()


def spin(k):
    while not stop.is_set():
        if k == "v":
            got = bp.build_page("invoices", s1, viewer=True)
        elif k == "q":
            got = pm.build_html("invoices", s1)
        else:
            with db(readonly=True) as cc:
                got = doc_edits.render(cc, "invoices", s1, eid)
        if got != want[k]:
            bad.append(k)


th = [threading.Thread(target=spin, args=(k,), daemon=True)
      for k in ("v", "q", "e", "v")]
sw = sys.getswitchinterval()
sys.setswitchinterval(1e-5)
[t.start() for t in th]
stop.wait(4)
stop.set()
[t.join(20) for t in th]
sys.setswitchinterval(sw)
check("كل مستندٍ كما يُرسم وحده", not bad, (len(bad), set(bad)))
with db(readonly=True) as c:
    check("والمفتاحان في إعدادات السنة نفسها",
          fiscal.get_setting(c, "invoice_layout_sale", "") == "simple"
          and fiscal.get_setting(c, "invoice_layout_purchase", "")
          == "simple")

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
