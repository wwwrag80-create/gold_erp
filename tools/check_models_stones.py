"""دليل الموديلات — «💎 أحجار فقط» وأرقام الباركود في ورقة الطلب (5.12.39–5.12.46).

    python3 tools/check_models_stones.py

الباركود «أحجار» = خانة الأحجار **و**خانة الأحجار بعد الخصم بوزنٍ حقيقي.
ذهبٌ فقط، أو ذهبٌ وفصوص، أو أحجارٌ بلا «بعد الخصم» — لا. والموديل يظهر في
«أحجار فقط» إذا كانت **كل** أطقمه أحجاراً. ويُفحص ذلك في الدليل وفي ورقة
صور الموديلات **بالطريق الذي تطبع به الشاشة** (كان الخيار يسقط في الطريق).
وورقة الطلب: تحت كل موديل أرقام باركوده بالخزنة بعدد المطلوب.
ورابط المدير (5.12.49): الخيار نفسه في فرز الدليل — يُفرز على الجوال نفسه
(ولو الجهاز مطفأ) والملخّص من الظاهر، وفي «الوارد بالتاريخ» على الجهاز.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="models_stones_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["GOLD_ERP_DATA_DIR"] = str(T)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import config  # noqa: E402

config.DB_PATH = T / "data" / "gold_erp.db"
config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
from database.database import create_tables, db, migrate_schema  # noqa: E402

create_tables()
migrate_schema()

from models import models_catalog as mc  # noqa: E402

# (الباركود، الموديل، الحالة، الذهب، الفصوص، الأحجار، الأحجار بعد الخصم)
WOS = [
    ("W1", "ST", "in_stock", 10, 0, 2.0, 1.0),
    ("W2", "ST", "in_stock", 8, 0.5, 1.0, 0.5),     # فصوص مع أحجار: أحجار
    ("W3", "ST", "sold", 9, 0, 1.2, 0.6),
    ("W4", "MIX", "in_stock", 10, 0, 2.0, 1.0),
    ("W5", "MIX", "in_stock", 12, 0, 0, 0),          # ذهبٌ فقط يُخرج الموديل
    ("W6", "SMALL", "in_stock", 10, 0.8, 0, 0),      # ذهب وفصوص فقط
    ("W7", "GOLD", "in_stock", 15, 0, 0, 0),         # ذهبٌ فقط
    ("W8", "NOSAD", "in_stock", 10, 0, 1.0, 0),      # أحجار بلا «بعد الخصم»
    ("W9", "TINY", "in_stock", 10, 0, 0.001, 0.001),  # كسرٌ من التقريب
]
with db() as conn:
    for wo, m, st, g, sm, big, sad in WOS:
        reg = g + sm + sad
        conn.execute(
            "INSERT INTO work_orders(work_order_no, model_no, status,"
            " gross_weight, gold_weight, small_stones, big_stones,"
            " stones_after_discount, registered_weight, remaining_weight)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (wo, m, st, g + sm + big, g, sm, big, sad, reg, reg))

print("── 1) الطقم والموديل")
with db() as conn:
    cat = mc.full_catalog(conn)
flags = {i["wo"]: i["stones"] for m in cat.values()
         for br in ("in_stock", "sold") for i in m[br]}
check("أحجار + بعد الخصم (ولو معها فصوص) = أحجار",
      flags["W1"] and flags["W2"] and flags["W3"] and flags["W4"], flags)
check("ذهبٌ فقط · ذهب وفصوص · بلا «بعد الخصم» · كسرُ تقريب = ليست أحجاراً",
      not any(flags[w] for w in ("W5", "W6", "W7", "W8", "W9")), flags)
allst = {m: mc.all_stones(c["in_stock"] + c["sold"]) for m, c in cat.items()}
check("الموديل أحجار إذا كانت كل أطقمه أحجاراً — وطقمٌ ذهبٌ فقط يُخرجه",
      allst == {"ST": True, "MIX": False, "SMALL": False, "GOLD": False,
                "NOSAD": False, "TINY": False}, allst)

print("── 2) شاشة دليل الموديلات")
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
# صورٌ للموديلات (ورقة الصور لا تطبع موديلاً بلا صورة)
d = mc.images_dir()
for m in ("ST", "MIX", "SMALL", "GOLD", "NOSAD", "TINY"):
    img = QtGui.QImage(40, 40, QtGui.QImage.Format_RGB32)
    img.fill(0xffc8a040)
    img.save(str(d / f"{mc._safe_name(m)}.png"), "PNG")
mc._IDX["key"] = None
import ui.models_screen as ms  # noqa: E402

scr = ms.ModelsScreen({"username": "t", "role": "admin"})
scr.sort_mode.setCurrentIndex(scr.sort_mode.findData("stones"))
scr.refresh(force=True)
root = scr.model.invisibleRootItem()
shown = [root.child(i).data(QtCore.Qt.UserRole)[1]
         for i in range(root.rowCount())]
check("«💎 أحجار فقط» في «الفرز» (لا في «عرض»)",
      scr.sort_mode.findData("stones") >= 0
      and scr.view_mode.findData("stones") < 0)
check("الدليل: موديل ST وحده", shown == ["ST"], shown)
scr.view_mode.setCurrentIndex(scr.view_mode.findData("in_stock"))
scr.refresh(force=True)
shown2 = [root.child(i).data(QtCore.Qt.UserRole)[1]
          for i in range(scr.model.invisibleRootItem().rowCount())]
check("مع «المتاح للبيع»: ST وحده أيضاً", shown2 == ["ST"], shown2)

print("── 3) ورقة الصور — بالطريق الذي تطبع به الشاشة")
from services import print_manager as pm  # noqa: E402

GOT = {}
pm.preview_document = lambda parent, doc, did, **kw: GOT.update(doc=doc, kw=kw)
ms.ModelsScreen._ask_photo_options = lambda self, received=False: (1, 4, False)
scr.print_photos()
check("زرّ الصور يمرّر «أحجار فقط»", GOT.get("doc") == "model_photos"
      and GOT["kw"].get("stones") is True, GOT)
html = pm.build_html("model_photos", 0, **GOT["kw"])
check("الورقة (build_html — طريق الطباعة الفعلي): ST وحده",
      ">ST<" in html and ">MIX<" not in html and ">GOLD<" not in html
      and ">SMALL<" not in html and ">NOSAD<" not in html,
      [m for m in ("ST", "MIX", "GOLD", "SMALL", "NOSAD") if f">{m}<" in html])
check("وعدّها من أطقم الأحجار: بالخزنة 2 · عند المناديب 0 (مع «المتاح»)",
      "بالخزنة: <b>2</b>" in html, html[html.find(">ST<"):][:300])
plain = pm.build_html("model_photos", 0, min_count=1, mode="all")
check("بلا «أحجار فقط»: كل الموديلات", all(f">{m}<" in plain for m in
                                          ("ST", "MIX", "GOLD", "SMALL")))

print("── 4) ورقة الطلب: أرقام الباركود بعدد المطلوب")
from models import model_orders as mo  # noqa: E402

with db() as conn:
    oid = mo.save_order(conn, "عميل", [
        {"model": "ST", "qty": 1, "note": ""},
        {"model": "MIX", "qty": 5, "note": ""},
        {"model": "NONE", "qty": 2, "note": ""}], "t")
    oid = oid["id"] if isinstance(oid, dict) else oid
o_html = pm.build_html("model_order", oid)
seg = o_html[o_html.find(">ST<"):][:400]
check("طلب 1 من ST: باركودٍ واحد من الخزنة", "أرقام الباركود" in seg
      and seg.count("<b>W") == 1, seg)
seg2 = o_html[o_html.find(">MIX<"):][:400]
check("طلب 5 من MIX وبالخزنة 2: الرقمان المتاحان فقط", "W4" in seg2
      and "W5" in seg2 and seg2.count("<b>W") == 2, seg2)
check("موديل ليس بالخزنة: «لا يوجد بالخزنة»", "لا يوجد بالخزنة" in o_html)

print("── 5) رابط المدير: «💎 أحجار فقط» في فرز الدليل (5.12.49)")
import re  # noqa: E402

from services import models_web as mw  # noqa: E402

BASE = "/m/tok"
with db() as conn:
    g_html = mw.page_html(conn, {"tab": "guide"}, BASE)
    gs_html = mw.page_html(conn, {"tab": "guide", "sort": "stones"}, BASE)
check("الخيار في فرز الدليل بالرابط",
      '<option value="stones">💎 أحجار فقط</option>' in g_html)
check("ومختارٌ حين يُفتح الرابط به",
      '<option value="stones" selected>' in gs_html)
cards = dict(re.findall(r'<article class="card"[^>]*data-m="([^"]+)"'
                        r'([^>]*)>', g_html))
st_cards = sorted(m for m, a in cards.items() if 'data-st="1"' in a)
check("البطاقة تحمل «أحجار» لـST وحده (كل أطقمه أحجار)",
      st_cards == ["st"], st_cards)
check("وأعدادها لملخّص الجوال: ST بالخزنة 2 · عند المناديب 1",
      'data-ni="2"' in cards.get("st", "") and
      'data-no="1"' in cards.get("st", ""), cards.get("st"))
check("الملخّص يحمل علاماته (يُعاد حسابه على الجوال)",
      'data-sum="n"' in g_html and 'data-sum="in"' in g_html)
check("ورسالة «لا موديلات كل أطقمها أحجار» جاهزة",
      'id="nost"' in g_html)
# 5.12.115: «🚫 بدون أحجار» في الرابط — بنتيجة شاشة البرنامج نفسها
scr.view_mode.setCurrentIndex(scr.view_mode.findData("all"))
scr.sort_mode.setCurrentIndex(scr.sort_mode.findData("nostones"))
scr.refresh(force=True)
root = scr.model.invisibleRootItem()
P_NS = sorted(root.child(i).data(QtCore.Qt.UserRole)[1].lower()
              for i in range(root.rowCount()))
check("البرنامج: «بدون أحجار» = GOLD · SMALL · TINY",
      P_NS == ["gold", "small", "tiny"], P_NS)
ns_cards = sorted(m for m, a in cards.items() if 'data-ns="1"' in a)
check("والرابط: الخيار في الفرز وبطاقاته هي نفسها",
      '<option value="nostones">🚫 بدون أحجار</option>' in g_html
      and ns_cards == P_NS, (ns_cards, P_NS))
day = __import__("datetime").date.today().isoformat()
with db() as conn:
    # «الوارد» = قيد توريدٍ من شاشة الوارد لكل طقم (كما يُسجَّل فعلاً)
    for (wid,) in conn.execute("SELECT id FROM work_orders").fetchall():
        eid = conn.execute(
            "INSERT INTO journal_entries(entry_date, description,"
            " source_table, source_id) VALUES(?,?,?,?)",
            (day, "توريد", "work_orders", wid)).lastrowid
        conn.execute("UPDATE work_orders SET entry_id=? WHERE id=?",
                     (eid, wid))
with db() as conn:
    r_all = mw.page_html(conn, {"tab": "received", "from": "2000-01-01",
                                "to": "2100-01-01"}, BASE)
    r_st = mw.page_html(conn, {"tab": "received", "from": "2000-01-01",
                               "to": "2100-01-01", "sort": "stones"}, BASE)
    r_ns = mw.page_html(conn, {"tab": "received", "from": "2000-01-01",
                               "to": "2100-01-01", "sort": "nostones"}, BASE)
rn = sorted(x.lower() for x in re.findall(r'<h2>الموديل ([^<]+)</h2>', r_ns))
check("الوارد بالتاريخ + «بدون أحجار»: النتيجة نفسها", rn == P_NS, rn)
rm = re.findall(r'<h2>الموديل ([^<]+)</h2>', r_st)
check("الوارد بالتاريخ + «أحجار فقط»: ST وحده", rm == ["ST"], rm)
check("وبلا الخيار: كل الموديلات",
      len(re.findall(r'<h2>الموديل ', r_all)) == 6)

# الجوال نفسه: الفرز يجري في الصفحة (ويعمل والجهاز مطفأ) — في متصفحٍ
# حقيقي حيث يوجد (Playwright)، ويُتخطّى بإعلانٍ حيث لا يوجد
def _has_browser():
    import shutil
    import subprocess as _sp
    if not shutil.which("node") or not shutil.which("npm"):
        return False
    root = _sp.run(["npm", "root", "-g"], capture_output=True,
                   text=True).stdout.strip()
    return _sp.run(["node", "-e", "require('playwright')"], capture_output=True,
                   env=dict(os.environ, NODE_PATH=root)).returncode == 0


if not _has_browser():
    print("  · تخطّي فحص المتصفح: لا يوجد Playwright على هذا الجهاز")
else:
    try:
        import json as _json
        import subprocess as _sp
        pg = T / "guide.html"
        pg.write_text(g_html, encoding="utf-8")
        js = r"""
    const {chromium}=require('playwright');(async()=>{
     const b=await chromium.launch();const p=await b.newPage();
     await p.goto('file://'+process.argv[2]);
     const vis=()=>p.$$eval('article.card',cs=>cs.filter(c=>getComputedStyle(c).display!=='none').map(c=>c.getAttribute('data-m')));
     const sum=()=>p.$$eval('[data-sum]',bs=>bs.map(b=>b.textContent));
     const r={all:await vis(),sum0:await sum()};
     await p.selectOption('select[name=sort]','stones');
     r.st=await vis();r.sum1=await sum();
     await p.fill('#q','w1');await p.dispatchEvent('#q','input');
     r.search=await vis();await p.fill('#q','');await p.dispatchEvent('#q','input');
     await p.fill('#q','w5');await p.dispatchEvent('#q','input');
     r.searchMix=await vis();await p.fill('#q','');await p.dispatchEvent('#q','input');
     await p.selectOption('select[name=sort]','nostones');
     r.ns=(await vis()).sort();r.sumN=await sum();
     await p.selectOption('select[name=sort]','az');
     r.back=await vis();r.sum2=await sum();
     console.log(JSON.stringify(r));await b.close();})();
    """
        jf = T / "t.js"
        jf.write_text(js, encoding="utf-8")
        npm_root = _sp.run(["npm", "root", "-g"], capture_output=True,
                           text=True).stdout.strip()
        out = _sp.run(["node", str(jf), str(pg)], capture_output=True, text=True,
                      timeout=120, env=dict(os.environ, NODE_PATH=npm_root))
        R = _json.loads(out.stdout.strip().splitlines()[-1])
        check("الجوال: الكل ظاهر قبل الفرز", len(R["all"]) == 6, R["all"])
        check("الجوال: «أحجار فقط» يُظهر ST وحده", R["st"] == ["st"], R["st"])
        check("الجوال: الملخّص من الظاهر (1 موديل · 2 بالخزنة · 1 عند المناديب)",
              R["sum1"][0] == "1" and R["sum1"][1].startswith("2 طقم")
              and R["sum1"][2].startswith("1 طقم"), R["sum1"])
        check("الجوال: «بدون أحجار» كالبرنامج، والملخّص من الظاهر",
              R["ns"] == P_NS and R["sumN"][0] == str(len(P_NS)), R)
        check("الجوال: البحث داخل الأحجار لا يُظهر غيرها",
              R["search"] == ["st"] and R["searchMix"] == [], R)
        check("الجوال: العودة إلى أ ← ي تُرجع الكل وملخّصه",
              len(R["back"]) == 6 and R["sum2"] == R["sum0"], R)
    except Exception as e:                       # noqa: BLE001
        check("فحص الجوال (Playwright)", False, repr(e)[:300])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
