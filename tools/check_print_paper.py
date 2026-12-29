# -*- coding: utf-8 -*-
"""الورقة المطبوعة: لا رقم صفحةٍ أسفلها، وإطارٌ كامل، وفاتورةُ ثلاثة عشر
طقماً في صفحةٍ واحدة — على A4 وعلى Letter (5.12.129).

    python3 tools/check_print_paper.py

شكوى المستخدم: «اصبحت تظهر برقم اسفل ونا اخذت الصفحه كامله مثل قبل».
"""
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="print_paper_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from PIL import Image  # noqa: E402

import config  # noqa: E402
from database.database import db  # noqa: E402
from models import (entities, inventory as inv, invoices,  # noqa: E402
                    models_catalog as mc)
from services import browser_print as bp  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:400]}]"))


# شعارٌ مربّع كشعار المستخدم: الترويسة أطول منها بلا شعار
_logo = pathlib.Path(T) / "logo.png"
Image.new("RGB", (300, 300), "#444").save(_logo)
config.LOGO_PATH = str(_logo)
_pic = pathlib.Path(T) / "m.png"
Image.new("RGB", (400, 300), "#c08020").save(_pic)
mc.set_image("K1", _pic)

D = datetime.date.today().isoformat()
OUT = pathlib.Path(T) / "out"
OUT.mkdir()
with db() as c:
    inv.create_work_orders_batch(c, [
        {"wo_no": str(20000 + i), "model_no": "K1", "gold": 9 + i % 9,
         "small_stones": .2, "big_stones": 0, "wage_per_gram": 23}
        for i in range(90)], D, "t")
    A = entities.add_entity(c, "محل الياسمين", "customer", username="t")
    W = [r[0] for r in c.execute("SELECT id FROM work_orders ORDER BY id")]
    ids, at = {}, 0
    for n in (1, 13, 14, 30):
        ids[n] = invoices.create_sale(
            c, A, [{"work_order_id": w} for w in W[at:at + n]], D, "t",
            apply_vat=False)["id"]
        at += n
pages = {n: bp.build_page("invoices", i, viewer=True, auto_print=False)
         for n, i in ids.items()}
pages["stmt"] = bp.build_page("journal", 1, viewer=True, auto_print=False)

print("── 1) الصفحة نفسها")
h = pages[13]
check("خانةُ هامشٍ لنا تمنع رقم نافذة الطباعة",
      '@bottom-right { content: ""; }' in h)
check("إطارٌ لكل صفحة", "<div class='jv-frame'></div>" in h
      and "position: fixed" in h)
check("صور السطور معلَّمة لتصغر عند الحاجة", h.count('class="jv-ph"') == 13,
      h.count('class="jv-ph"'))

print("── 2) الطباعة الفعلية")
probe = subprocess.run(["node", "-e", "require('playwright')"],
                       capture_output=True, text=True) \
    if shutil.which("node") else None
if probe is None or probe.returncode:
    print("  — المتصفح غير مثبّت هنا: تُخطّى خطواته")
else:
    for n, html in pages.items():
        (OUT / f"{n}.html").write_text(html, encoding="utf-8")
    # صفحةُ مقارنةٍ بلا الإصلاح: يثبت أن الفحص يرى الرقم إن طُبع
    (OUT / "old.html").write_text(
        pages[30].replace('@bottom-right { content: ""; }', ""),
        encoding="utf-8")
    code = """
const {chromium}=require('playwright'),fs=require('fs');(async()=>{
const D=process.argv[1],b=await chromium.launch(),o={};
for(const n of JSON.parse(process.argv[2])){const p=await b.newPage();
 await p.goto('file://'+D+'/'+n+'.html');
 await p.evaluate(()=>window.jvLayout&&window.jvLayout('f'));
 await p.waitForTimeout(250);
 o[n]=await p.evaluate(()=>{const i=[...document.querySelectorAll(
  'img.jv-ph')].find(e=>e.offsetParent);
  return i?parseFloat(getComputedStyle(i).height):0;});
 const s=await p.context().newCDPSession(p),m=.315;
 for(const [k,q] of [['a4',{preferCSSPageSize:true,paperWidth:8.27,
  paperHeight:11.69}],['let',{preferCSSPageSize:false,paperWidth:8.5,
  paperHeight:11,marginTop:m,marginBottom:m,marginLeft:m,marginRight:m}]]){
  const r=await s.send('Page.printToPDF',{displayHeaderFooter:true,
   printBackground:true,...q});
  fs.writeFileSync(D+'/'+n+'-'+k+'.pdf',Buffer.from(r.data,'base64'));}
 await p.close();}
console.log(JSON.stringify(o));await b.close();})()"""
    names = [str(n) for n in pages] + ["old"]
    r = subprocess.run(["node", "-e", code, str(OUT), json.dumps(names)],
                       capture_output=True, text=True, timeout=100)
    try:
        px = json.loads(r.stdout)
    except ValueError:
        px = {}
        check("طُبعت الصفحات", False, r.stderr[-300:])

    def count(name):
        raw = (OUT / f"{name}.pdf").read_bytes()
        return len(re.findall(rb"/Type\s*/Page\b", raw))

    if px:
        for k, paper in (("a4", "A4"), ("let", "Letter")):
            got = {n: count(f"{n}-{k}") for n in (1, 13, 14, 30)}
            check(f"{paper}: طقمٌ وثلاثة عشر وأربعة عشر — كلٌّ في صفحةٍ "
                  "واحدة، وثلاثون في أكثر", got[1] == got[13] == got[14] == 1
                  and got[30] >= 2, got)
        check("صورةُ الطقم الواحد بمقاسها، وصور الثلاثة عشر أصغر قليلاً",
              px["1"] == 44 and 28 <= px["13"] < 44 and px["30"] == 44, px)
        if shutil.which("pdftotext"):
            num = re.compile(r"^\s*\d+/\d+\s*$", re.M)

            def text(name):
                # بلا علامات الاتجاه الخفية حول الرقم
                return re.sub("[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "",
                              subprocess.run(
                                  ["pdftotext", str(OUT / f"{name}.pdf"), "-"],
                                  capture_output=True, text=True).stdout)
            check("الفحص يرى الرقم حين يُطبع (بلا الإصلاح)",
                  bool(num.search(text("old-let"))))
            seen = [f"{n}-{k}" for n in pages for k in ("a4", "let")
                    if num.search(text(f"{n}-{k}"))]
            check("ولا رقم أسفل أي صفحةٍ بعده", not seen, seen)
        if shutil.which("pdftoppm"):
            # الإطار: خطٌّ أفقي قرب أسفل الورقة في كل صفحة
            bad = []
            for name in ("1-a4", "13-a4", "30-a4", "30-let", "stmt-a4"):
                subprocess.run(["pdftoppm", "-r", "72", "-png",
                                str(OUT / f"{name}.pdf"),
                                str(OUT / f"p-{name}")], check=True)
                for f in sorted(OUT.glob(f"p-{name}-*.png")):
                    im = Image.open(f).convert("L")
                    w, hh = im.size
                    low = [y for y in range(int(hh * .93), hh)
                           if sum(im.getpixel((x, y)) < 246 for x in range(
                               int(w * .15), int(w * .85), 4))
                           > .9 * len(range(int(w * .15), int(w * .85), 4))]
                    if not low:
                        bad.append(f.name)
            check("الإطار مغلقٌ أسفل كل صفحة، وبطول الورقة", not bad, bad)

shutil.rmtree(T, ignore_errors=True)
print(f"\n{'✅' if not BAD else '❌'} {len(OK)} ناجح · {len(BAD)} فشل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
