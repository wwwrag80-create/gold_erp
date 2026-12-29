# -*- coding: utf-8 -*-
"""محرك طباعة مستقل تماماً عن Qt (browser_print).

سبب وجوده: محرك `QTextDocument` في Qt يدعم مجموعة محدودة جداً من CSS،
فيتجاهل عرض الجداول وارتفاعها والاتجاه، وتخرج المستندات منكمشة مهما
ضُبطت. الحل الجذري: توليد صفحة HTML كاملة وفتحها في المتصفح الافتراضي
للجهاز — ومحركات المتصفحات (Edge/Chrome/Firefox) تدعم CSS كاملاً
والاتجاه العربي والطباعة إلى A4 بدقة.

الاستخدام:
    browser_print.open_document("invoices", invoice_id)
    browser_print.save_pdf_html("invoices", invoice_id, path)

لا يحتاج أي مكتبة خارجية — المتصفح موجود على كل جهاز.
"""
import os
import tempfile
import threading
import webbrowser
from pathlib import Path

import config
from services import numfmt as _nf

# ══════════════════════════════════════════════════════════════════
# أنماط الطباعة الكاملة — يدعمها المتصفح بالكامل خلاف محرك Qt
# ══════════════════════════════════════════════════════════════════
PRINT_CSS = """
<style>
  @page {
    size: %(size)s;
    margin: %(margin)s;
    /* 5.12.129: «1/2» كانت نافذة الطباعة تكتبه من عندها أسفل الورقة على
       جهازٍ جديد. خانةُ هامشٍ لنا — ولو فارغة — تلغي ما تضيفه هي */
    @bottom-right { content: ""; }
  }
  * { box-sizing: border-box; }
  html, body {
    direction: rtl;
    margin: 0;
    padding: 0;
    width: 100%%;
    font-family: %(family)s;
    font-size: 11pt;
    /* ارتفاع سطر «Segoe UI» نفسه (1.33): الخط الحديث أطول سطراً
       بطبعه (1.51)، فيبقى المقاس كما هو ولا تزيد الصفحات */
    line-height: 1.33;
    color: #111;
    /* أرقامٌ متساوية العرض: تصطفّ الأعمدة المالية منزلةً تحت منزلة */
    font-variant-numeric: tabular-nums;
    text-rendering: optimizeLegibility;
    -webkit-font-smoothing: antialiased;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }

  /* الإطار الخارجي يملأ الورقة طولاً وعرضاً */
  .sheet {
    width: 100%%;
    min-height: %(minheight)s;
    border: 1px solid #CFC6B2;
    border-radius: 6px;
    padding: 10px;
    display: flex;
    flex-direction: column;
    /* مستندٌ من صفحتين: الإطار وحاشيته في كل صفحة كأنها ورقةٌ مستقلة */
    -webkit-box-decoration-break: clone;
    box-decoration-break: clone;
  }
  .sheet-body { flex: 1 1 auto; }
  /* المعاينة بعرض الورقة نفسه: ما يتّسع على الشاشة يتّسع على الورق،
     ولا يُفاجأ المستخدم بجدولٍ مقصوص عند الطباعة */
  @media screen {
    .sheet { width: %(paper)s; max-width: 100%%; margin: 0 auto; }
  }

  /* بيانات المنشأة والفترة: أعمدة ثابتة وقيمٌ تلتفّ */
  table.meta { table-layout: fixed; }
  table.meta td { word-wrap: break-word; }

  /* كل الجداول بعرض الصفحة كاملاً */
  table { width: 100%%; border-collapse: collapse; direction: rtl;
          table-layout: auto; margin: 6px 0; }
  table.items, table.wide, table.boxes, table.titlebar,
  table.plain, table.sig, table.frame { width: 100%%; }

  table.items th, table.items td,
  table.wide td, table.boxes td, table.titlebar td {
    border: 1px solid #D3CCBC;
    padding: 6px 5px;
    text-align: center;
    vertical-align: middle;
    word-wrap: break-word;
  }
  /* 5.1: رأس الجدول يتكرّر أعلى كل صفحة، والسطر لا ينشطر بين صفحتين */
  thead { display: table-header-group; }
  tr { break-inside: avoid; page-break-inside: avoid; }
  table.items th, table.titlebar td, .lbl, th {
    background: #F7F3EA;
    color: #3B3326;
    font-weight: bold;
    white-space: nowrap;
  }
  table.items td.r, table.wide td.val { text-align: right; }
  table.items tr.total td, table.items td.nw { white-space: nowrap; }
  /* تظليلٌ خفيفٌ لسطرٍ ويُترك سطر: العين لا تقفز إلى السطر المجاور
     في الكشوف الطويلة. يطبع رمادياً باهتاً على الطابعة الأحادية. */
  /* أسطر البيانات وحدها — لا جداول «عنوان: قيمة» الصغيرة (فيها th) */
  table.items tr:nth-child(even):not(:has(th)) td { background: #FCFBF8; }
  tr.total td, table.items tr.total td { background: #F6F1E3;
    font-weight: bold; border-top: 1px solid #D2BD84; }

  /* الترويسة */
  table.lh { border-bottom: 1.5px solid #E0D8C6; }
  table.lh td { border: none; padding: 4px; vertical-align: middle; }
  table.plain td { border: none; padding: 2px; vertical-align: top; }
  table.sig td { border: none; padding: 8px; text-align: center; }
  table.titlebar td { font-size: 15pt; letter-spacing: 0.2px;
                      border-bottom: 2px solid #E2CF95; }

  .co     { font-size: 14pt; font-weight: bold; white-space: nowrap; }
  .co-sub { font-size: 9.5pt; white-space: nowrap; }
  /* عزل اتجاهي آمن: لا يقلب الحروف العربية */
  .num    { unicode-bidi: isolate; }

  /* صف الإجماليات البارز أسفل كشف الأرصدة */
  table.totals th, table.totals td { background: #F9F6EF; font-size: 9pt; }
  table.totals td b { font-size: 10pt; }

  /* جداول قسم التصنيع: كل الأعمدة في صفحة واحدة */
  table.compact { table-layout: fixed; width: 100%%; font-size: 8pt; }
  table.compact th, table.compact td {
      padding: 2px 2px; font-size: 8pt; white-space: nowrap;
      overflow: hidden; text-overflow: clip; word-break: keep-all; }
  table.compact th { font-weight: bold; }
  /* جدول التارجت: أعمدته أقلّ — فخطٌّ كبير واضح وصفوفٌ أرحب. وعرض
     كل عمودٍ على قدر محتواه فلا يُقصّ رقمٌ ولا اسم؛ وإن زاد الجدول على
     الورقة صغّره FIT_SCRIPT كلَّه بالنسبة نفسها */
  table.compact.big { table-layout: auto; }
  table.compact.big th, table.compact.big td {
      font-size: 12pt; padding: 6px 4px; overflow: visible; }
  table.compact.big th { font-size: 11pt; }
  table.compact.big td.nm { text-align: right; padding-right: 6px;
      font-weight: bold; }
  .note   { font-size: 9.5pt; color: #555; }
  img     { max-height: 110px; }

  /* لوحات تحليل المبيعات */
  table.ca-wrap { border-spacing: 6px 0; border-collapse: separate; }
  .ca-head  { width: 25%%; border: 1.5px solid #CDC3AA; padding: 9px 4px;
              text-align: center; }
  .ca-title { font-size: 10pt; white-space: nowrap; }
  .ca-value { font-size: 15pt; font-weight: bold; }
  .ca-detail{ width: 25%%; vertical-align: top; padding-top: 6px; }
  table.ca-tbl th, table.ca-tbl td { border: 1px solid #D3CCBC; padding: 3px;
                                     text-align: center; font-size: 9pt; }

  /* جدولا الرصيد الصغيران أعلى اللوحات (ذهب · نقد) */
  table.ca-bal { border-collapse: collapse; font-size: 9.5pt; }
  table.ca-bal th, table.ca-bal td { border: 1px solid #D3CCBC; padding: 4px;
                                     text-align: center; white-space: nowrap; }
  table.ca-bal th { background: #F7F3EA; font-weight: bold; }

  .jv-frame { display: none; }
  @media print {
    .noprint { display: none !important; }
    /* أقصر الارتفاعين: ورقٌ أقصر من A4 لا يدفع المستند إلى صفحةٍ ثانية */
    .sheet { border: 1px solid #C9C0AC;
             min-height: min(%(minheight)s, calc(100vh - 2mm)); }
    /* 5.12.129: إطارٌ بطول الورقة كلها في **كل** صفحة — كان إطار المستند
       نفسه، فينقطع أسفل الأولى ويقصر في الأخيرة */
    .jv-frame { display: block; position: fixed; inset: 0.3mm;
                border: 1px solid #C9C0AC; border-radius: 6px;
                pointer-events: none; }
    body:has(> .jv-frame) .sheet { border-color: transparent; min-height: 0; }
  }
  /* فاتورةٌ تزيد قليلاً على صفحة: تضيق أسطرها وصورها فتكفيها صفحة
     (`onepage` في FIT_SCRIPT) */
  .jv-tight table.items th, .jv-tight table.items td,
  .jv-tight table.wide td, .jv-tight table.titlebar td {
    padding-top: 3px !important; padding-bottom: 3px !important; }
  .jv-tight table { margin: 4px 0; }
  .jv-tight table.lh img { max-height: 78px; }
  .jv-tight img.jv-ph { height: var(--jvh, 44px) !important;
                        vertical-align: middle; }
  @media print {
    .jv-tight img.jv-ph { height: clamp(28px, calc((100vh - var(--jvo))
      / var(--jvn) - var(--jvx)), 44px) !important; }
  }

  /* شريط الأدوات على الشاشة فقط */
  .toolbar {
    background: linear-gradient(180deg, #A8872A, #7E6317); color: #fff;
    padding: 10px; text-align: center; font-size: 13pt; margin-bottom: 8px;
    border-radius: 0 0 10px 10px;
    box-shadow: 0 2px 10px rgba(0,0,0,.18);
  }
  .toolbar button {
    font-family: inherit;
    font-size: 13pt; padding: 7px 22px; margin: 0 6px; cursor: pointer;
    border: none; border-radius: 8px; background: #fff; color: #7E6317;
    font-weight: bold; box-shadow: 0 1px 3px rgba(0,0,0,.2);
    transition: transform .12s ease, box-shadow .12s ease;
  }
  .toolbar button:hover { transform: translateY(-1px);
    box-shadow: 0 3px 8px rgba(0,0,0,.25); }
</style>
"""


def _page_setup(doc_type):
    """اتجاه الصفحة والهوامش بحسب نوع المستند."""
    # تقرير تحليل المبيعات عمودي (4.72): أربع لوحات بجداول ضيّقة
    wide = doc_type in ("statement", "journal", "manual", "balances",
                        "turnover", "balance_tree",
                        "dash_panel", "aging", "day_close", "customer_board",
                        "mfg_target", "mfg_salary", "tax_sales_register",
                        "worker_production",
                        "purchases_register", "trial_balance",
                        "equity_changes", "doc_edits", "scrap_karat")
    if wide:
        # تقارير التصنيع عريضة الأعمدة — هوامش أضيق لتتسع الصفحة
        margin = ("5mm" if doc_type in ("mfg_target", "mfg_salary",
                                        "worker_production") else "8mm")
        return {"size": "A4 landscape", "margin": margin,
                "minheight": "180mm",
                "paper": "287mm" if margin == "5mm" else "281mm"}
    return {"size": "A4 portrait", "margin": "8mm", "minheight": "265mm",
            "paper": "194mm"}


# ══ شبكة أمان: لا جدول أعرض من الورقة ══
# جدولٌ عناوينه لا تنكسر (`th {white-space: nowrap}`) أو أعمدته كثيرة
# قد يتجاوز عرض الصفحة؛ والمتصفح لا يصغّره بل يمدّه خارج الإطار — وفي
# الاتجاه العربي يخرج من اليسار فيُقصّ آخر أعمدته عند الطباعة. هذا
# النص يقيس كل جدول بعد تحميل الخطوط وقبل الطباعة، ويصغّر الأعرض من
# حاويته بنسبة الفرق فقط؛ فيظهر كاملاً بخطٍّ أصغر قليلاً.
FIT_SCRIPT = """<script>(function(){
function fit(){
  var ts=document.querySelectorAll('.sheet-body table');
  for(var i=0;i<ts.length;i++){ts[i].style.zoom='';}
  for(var j=0;j<ts.length;j++){
    var t=ts[j],p=t.parentElement; if(!p){continue;}
    var need=t.scrollWidth, room=p.clientWidth;
    if(room>0 && need>room+1){
      t.style.zoom=String(Math.floor((room-3)/need*1000)/1000);}
  }
}
/* 5.12.129: فاتورةُ ثلاثة عشر طقماً بصورها كانت تخرج في صفحتين — سطرٌ
   واحد والإجمالي في الثانية. إن كفاها أن تضيق أسطرها وتصغر صورها قليلاً
   ضاقت لصفحةٍ واحدة، وإلا بقيت كما هي على صفحتين. القياس نسبةٌ إلى عرض
   الورقة (194 ملم) فلا يؤثر فيه تكبير الشاشة. ومقاس الصورة على الورق من
   ارتفاع الورقة نفسها (`100vh`): A4 أو Letter، تُملأ أيّهما كانت. */
function onepage(){
  var b=document.querySelector('.sheet-body'), d=document.body;
  if(!b){return;}
  d.classList.remove('jv-tight');
  if(!b.querySelector('.inv-simple,img.jv-ph')){return;}
  /* الجوال (نافذةٌ أضيق من الورقة) والورقة العرضية: كما هي */
  if(b.clientWidth<650||(window.jvLand&&window.jvLand())){return;}
  var s=d.style, k=188.2/b.clientWidth, i, n=0, rows=0;
  function tall(){b.style.flex='none';var h=b.scrollHeight*k;
    b.style.flex='';return h;}
  if(tall()<=256){return;}
  d.classList.add('jv-tight'); s.setProperty('--jvh','28px');
  var h=tall();
  if(h>273){d.classList.remove('jv-tight');return;}
  var ph=b.querySelectorAll('img.jv-ph');
  for(i=0;i<ph.length;i++){var r=ph[i].closest('tr');
    if(r&&r.offsetHeight){n++;rows+=r.offsetHeight*k;}}
  if(!n){return;}
  var rest=h-rows+7, x=rows/n-28*25.4/96;      /* ملم: ما سوى الصور */
  s.setProperty('--jvo',rest.toFixed(1)+'mm');
  s.setProperty('--jvn',String(n));
  s.setProperty('--jvx',x.toFixed(2)+'mm');
  s.setProperty('--jvh',Math.max(28,Math.min(44,
    ((281-rest)/n-x)*96/25.4)).toFixed(1)+'px');
}
function all(){fit();onepage();}
function go(){ if(document.fonts&&document.fonts.ready){
  document.fonts.ready.then(all);} else {all();} }
window.jvFit=go;
window.addEventListener('load',go);
window.addEventListener('beforeprint',all);
if(window.matchMedia){var m=window.matchMedia('print');
  if(m.addListener){m.addListener(function(e){if(e.matches){fit();}});}}
})();</script>"""


# 5.12.74: قالبا الفاتورة — زرّان يبدّلان بينهما. و5.12.96: تُفتح الصفحة على
# «نوع الفاتورة» المختار في شاشة المبيعات أو المشتريات (آخر اختيار)؛ ورابط
# المدير كذلك ما لم يختر الجوالُ لنفسه
INV_LAYOUT_CSS = (
    "<style>.inv-simple{display:none}"
    "body.jv-simple .inv-simple{display:block}"
    "body.jv-simple .inv-full{display:none}"
    ".jv-lay.on{outline:2px solid #B8860B;font-weight:bold}</style>")
# 5.12.100: «عادية · تفصيلية» كاسم الاختيار في الشاشتين
_INV_BAR = (
    '<button id="jvls" class="jv-lay" @S@ onclick="jvLayout(\'s\')"'
    ' title="الباركود والعدد والوزن والعيار والأجر والأجور">📄 عادية'
    '</button>'
    '<button id="jvlf" class="jv-lay on" @S@ onclick="jvLayout(\'f\')"'
    ' title="كل الأعمدة: الموديل والذهب والفصوص والأحجار">📋 تفصيلية'
    '</button>'
    "<script>(function(){"
    "var own=@O@;"
    "window.jvLayout=function(m,init){var s=(m==='s');"
    "document.body.classList.toggle('jv-simple',s);"
    "var a=document.getElementById('jvlf'),b=document.getElementById('jvls');"
    "if(a){a.classList.toggle('on',!s);}if(b){b.classList.toggle('on',s);}"
    "if(own&&!init){try{localStorage.setItem('jv_inv_layout',s?'s':'f');}"
    "catch(e){}}"
    "if(window.jvFit){window.jvFit();}};"
    "function init(){var m='@M@';"
    "if(own){try{m=localStorage.getItem('jv_inv_layout')||m;}catch(e){}}"
    "if(m==='s'){window.jvLayout('s',true);}}"
    "if(document.body){init();}"
    "else{document.addEventListener('DOMContentLoaded',init);}"
    "})();</script>")


def inv_layout_bar(html, own=False, style=""):
    """زرّا «عادية · تفصيلية» لصفحةٍ فيها النوعان — وإلا ''.

    `html` متن الصفحة وفيه النوع المختار في البرنامج؛ و`own` (رابط المدير)
    يتذكّر اختيار الجوال نفسه."""
    if 'class="inv-simple"' not in html:
        return ""
    return (_INV_BAR.replace("@M@", "s" if "<!--inv-lay:s-->" in html
                             else "f")
            .replace("@O@", "true" if own else "false")
            .replace("@S@", f'style="{style}"' if style else ""))


def mp_bar(n, keep=False):
    """«الصور في الصفحة: − 6 +» فوق كشف ربحية الموديلات (5.12.93): تكبر
    الصور وتصغر أمامك قبل الطباعة. `keep` يتذكّر العدد (رابط المدير)؛ وفي
    البرنامج تتذكّره نافذة الخيارات."""
    import json
    from services import print_manager as pm
    btn = ('<button onclick="jvMp(%s)" title="%s" style="padding:6px 14px;'
           'border-radius:8px;cursor:pointer">%s</button>')
    return (
        '<span style="display:inline-flex;align-items:center;gap:8px;'
        'white-space:nowrap;color:#fff">الصور في الصفحة:'
        + btn % ("-1", "صورٌ أقل — أكبر", "−")
        + f'<b id="mpnv" style="min-width:20px;text-align:center">{n}</b>'
        + btn % ("1", "صورٌ أكثر — أصغر", "+") + '</span>'
        "<script>(function(){"
        f"var n={int(n)},keep={'true' if keep else 'false'},K='jv_mp_n',"
        f"P={json.dumps([pm.model_profit_page('@', x) for x in (False, True)])};"
        "function draw(){var o=document.getElementById('jvo'),"
        "s=document.getElementById('mpn');if(!s){return;}"
        "s.textContent=P[o&&o.textContent==='أفقي'?1:0].replace(/@/g,n);"
        "document.getElementById('mpnv').textContent=n;"
        "if(window.jvFit){window.jvFit();}}"
        f"function ok(v){{return Math.max(1,Math.min({pm.MODEL_PROFIT_MAX},v));}}"
        "window.jvMp=function(d){n=ok(n+d);draw();"
        "if(keep){try{localStorage.setItem(K,n);}catch(e){}}};"
        "if(keep){try{n=ok(parseInt(localStorage.getItem(K),10)||n);}"
        "catch(e){}}"
        "window.addEventListener('load',draw);})();</script>")


_TITLES = {"panel_photos": "صور اللوحة",
           "opening_entry": "الأرصدة الافتتاحية",
           "model_profit": "ربحية الموديلات",
           "opening_account": "الأرصدة الافتتاحية — الحساب",
           "worker_production": "إنتاج العمال",
           "mfg_dept_summary": "ملخص قسم التصنيع",
           "invoice": "فاتورة", "invoices": "فاتورة", "voucher": "سند",
           "vouchers": "سند", "statement": "كشف حساب",
           "income_statement": "قائمة الدخل", "customer_board":
           "العملاء — المبيعات والسداد", "aging": "أعمار الديون",
           "dash_panel": "لوحة التحكم", "invoice_models": "موديلات الفاتورة",
           "set_purchase_models": "موديلات فاتورة المشتريات",
           "tax_line_photos": "صور أسطر الفاتورة",
           "set_purchase_line_photos": "صور أسطر فاتورة المشتريات"}


def _title(doc_type):
    co = str(getattr(config, "COMPANY_NAME", "") or "").strip()
    t = _TITLES.get(doc_type, "معاينة الطباعة")
    return f"{t} — {co}" if co else t


def build_page(doc_type, doc_id, auto_print=True, viewer=False, **kw):
    """يبني صفحة HTML كاملة جاهزة للطباعة من المتصفح.

    `viewer` (4.96): صفحة «عارض الطباعة» — شريط أدواتٍ عربي ثابت أعلاها
    (طباعة · PDF · عمودي/أفقي · تكبير · إغلاق) والورقة على خلفيةٍ رمادية.
    و`auto_print` يفتح نافذة الطباعة عند التحميل (الطباعة المباشرة)."""
    from services import print_manager
    # المتصفح يطبّق RTL صحيحاً، فتُكتب الأعمدة بترتيبها الطبيعي
    with print_manager.drawing(rtl=True, layouts="both"):
        inner = print_manager.build_body(doc_type, doc_id, **kw)
    # 5.1: عناوين أعمدة كل جدول تتكرّر أعلى كل صفحة مطبوعة
    inner = print_manager.mark_table_heads(inner)
    setup = _page_setup(doc_type)
    if doc_type == "screen_view":
        # صورة الشاشة (5.0.1): الجدول العريض أفقيٌّ كما على الشاشة
        if len((kw.get("view") or {}).get("headers") or []) > 6:
            setup = _page_setup("statement")
    from services import print_fonts
    setup["family"] = print_fonts.family_css()
    toolbar = ""
    script = ""
    extra_css = ""
    # 5.12.74: الفاتورة بقالبين — مفصّلة (كما كانت) ومختصرة (الباركود
    # والعدد والوزن والعيار والأجر والأجور). وتُفتح على نوعها المختار في شاشتها
    inv_bar = inv_layout_bar(inner)
    if inv_bar:
        extra_css += INV_LAYOUT_CSS
    if viewer:
        from services import print_viewer
        extra_css = print_viewer.VIEWER_CSS + extra_css
        toolbar = print_viewer.toolbar(
            (kw.get("title") if doc_type == "screen_view" else None)
            or _title(doc_type), landscape="landscape" in setup["size"],
            extra=mp_bar(print_manager.model_profit_per(kw.get("per_page")))
            if doc_type == "model_profit" else inv_bar)
        if auto_print:
            script = ("<script>window.addEventListener('load',function(){"
                      "setTimeout(function(){window.print();},450);});"
                      "</script>")
    elif auto_print:
        toolbar = (
            '<div class="toolbar noprint">'
            '<button onclick="window.print()">🖨 طباعة</button>'
            '<button onclick="window.close()">إغلاق</button>'
            + inv_bar +
            ' &nbsp; اضغط «طباعة» ثم اختر الطابعة أو «حفظ بصيغة PDF»'
            '</div>')
        script = ("<script>window.addEventListener('load',function(){"
                  "setTimeout(function(){window.print();},350);});</script>")
    title = _title(doc_type) if viewer else config.COMPANY_NAME
    return (
        "<!DOCTYPE html>\n"
        "<html dir='rtl' lang='ar' translate='no'><head><meta charset='utf-8'>"
        "<meta name='google' content='notranslate'>"
        f"<title>{title}</title>"
        + print_fonts.style_block()
        + (PRINT_CSS % setup) + extra_css +
        f"</head><body dir='rtl'>{toolbar}"
        f"<div class='sheet'><div class='sheet-body'>{inner}</div></div>"
        "<div class='jv-frame'></div>"
        f"{FIT_SCRIPT}{script}</body></html>")


def write_page(doc_type, doc_id, auto_print=False, **kw):
    """5.12.46: يبني صفحة عارض الطباعة ويحفظها — بلا أي عنصر واجهة، فيصلح
    للخيط الجانبي (صفحات الصور الثقيلة لا تجمّد الشاشة). يعيد المسار."""
    html = build_page(doc_type, doc_id, auto_print=auto_print, viewer=True,
                      **kw)
    out_dir = Path(tempfile.gettempdir()) / "jadeite_print"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{doc_type}_{doc_id}.html"
    path.write_text(html, encoding="utf-8")
    return str(path)


def open_document(doc_type, doc_id, auto_print=False, **kw):
    """يحفظ المستند صفحةً مؤقتة ويفتحها في **عارض الطباعة** (4.96) — نافذة
    النظام الخاصة بلا شريط متصفح (`print_viewer`). والمتصفح الافتراضي
    احتياطٌ أخير إن لم يوجد محرّك العارض."""
    from services import print_viewer
    use_viewer = print_viewer.available()
    html = build_page(doc_type, doc_id, auto_print=auto_print,
                      viewer=use_viewer, **kw)
    out_dir = Path(tempfile.gettempdir()) / "jadeite_print"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{doc_type}_{doc_id}.html"
    path.write_text(html, encoding="utf-8")
    url = path.resolve().as_uri()
    if use_viewer and print_viewer.launch(path):
        return str(path)

    # ══ فتح المتصفح في خيط منفصل ══
    # `webbrowser.open_new_tab` **محجوب**: ينتظر إقلاع المتصفح كاملاً
    # (ثوانٍ عند أول فتح)، وخيط الواجهة متوقّف طوال ذلك فيعلن ويندوز
    # «لا يستجيب» — وهو سبب الشاشة البيضاء بعد حفظ التعديل.
    # الفتح في خيط منفصل يُعيد التحكم للواجهة فوراً.
    def _launch():
        try:
            webbrowser.open_new_tab(url)
        except Exception:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(str(path))
            except Exception:
                pass

    try:
        threading.Thread(target=_launch, daemon=True,
                         name="JadeitePrintOpen").start()
    except Exception:
        _launch()
    return str(path)


def save_html(doc_type, doc_id, path, **kw):
    """يحفظ المستند ملف HTML في مسار يختاره المستخدم."""
    html = build_page(doc_type, doc_id, auto_print=False, **kw)
    Path(path).write_text(html, encoding="utf-8")
    return str(path)


# ══════════════════════════════════════════════════════════════════
# المستند قبل التعديل وبعده (4.54)
# ══════════════════════════════════════════════════════════════════
COMPARE_CSS = """
<style>
  .cmp-head { width: 194mm; max-width: 100%; margin: 0 auto 10px;
              border: 1.5px solid #3A342A; border-radius: 6px;
              padding: 8px 12px; background: #FBF8F1; }
  .cmp-head h2 { margin: 0 0 6px; font-size: 14pt; }
  .cmp-head table td, .cmp-head table th { border: 1px solid #C9BFA6;
              padding: 4px 6px; font-size: 10pt; }
  .cmp-head table th { background: #F1ECE0; white-space: nowrap; }
  .cmp-grid { display: block; }
  .cmp-side { margin: 0 auto 14px; }
  .cmp-badge { width: 194mm; max-width: 100%; margin: 0 auto 4px;
               padding: 5px 10px; border-radius: 6px; font-weight: bold;
               font-size: 12pt; color: #fff; }
  .cmp-before .cmp-badge { background: #9B2C2C; }
  .cmp-after  .cmp-badge { background: #2F6B3A; }
  .cmp-missing { padding: 30px 10px; text-align: center; color: #7A6A4A;
                 font-size: 12pt; }
  .up { color: #2F6B3A; font-weight: bold; }
  .dn { color: #9B2C2C; font-weight: bold; }
  /* شاشةٌ عريضة: القالبان جنباً إلى جنب للمقارنة بالعين */
  @media screen and (min-width: 1500px) {
    .cmp-grid { display: flex; gap: 14px; justify-content: center;
                align-items: flex-start; }
    .cmp-side { margin: 0; }
  }
  /* الورق: كل قالبٍ في صفحته */
  @media print {
    .cmp-after { page-break-before: always; break-before: page; }
  }
</style>
"""


def build_compare_page(edit_id, auto_print=False):
    """صفحة «قبل التعديل · بعد التعديل» لسطرٍ من سجل التعديلات."""
    import html as _h

    from database.database import db
    from models import doc_edits
    from services import karat_view as kv
    from services import print_fonts
    with db(readonly=True) as conn:
        snap = doc_edits.snapshots(conn, edit_id)
        rows = doc_edits.report(conn, edit_id=edit_id)
    r = rows[0] if rows else None
    raw = snap["row"]

    def _signed(v, d):
        cls = "up" if v > 0 else "dn" if v < 0 else ""
        txt = f"({_nf.f2(abs(v))})" if v < 0 else _nf.f2(v)
        return f"<span class='{cls}'>{txt}</span>" if cls else txt

    u = kv.unit()
    og, ng = kv.g(raw["old_gold"]), kv.g(raw["new_gold"])
    head = (
        "<div class='cmp-head'>"
        f"<h2>{_h.escape((r or {}).get('label', raw['source_table']))} "
        f"{_h.escape((r or {}).get('doc_label', raw['doc_no'] or ''))}</h2>"
        "<table>"
        f"<tr><th>الطرف</th><td>{_h.escape((r or {}).get('party') or '—')}"
        f"</td><th>تاريخ المستند</th><td>{_h.escape(raw['doc_date'] or '—')}"
        "</td></tr>"
        f"<tr><th>عدّله</th><td>{_h.escape(raw['username'] or '—')}</td>"
        f"<th>وقت التعديل</th><td>{_h.escape(str(raw['edited_at'])[:16])}"
        "</td></tr>"
        f"<tr><th>الطريقة</th><td>"
        f"{_h.escape(doc_edits.KINDS.get(raw['kind'], raw['kind']))}</td>"
        f"<th>ما الذي تغيّر</th><td>"
        f"{_h.escape((r or {}).get('change') or '—')}</td></tr>"
        f"<tr><th>الوزن ({u})</th><td>{_nf.f2(og)} ← {_nf.f2(ng)} "
        f"(الفرق {_signed(ng - og, 3)})</td>"
        f"<th>النقد (ريال)</th><td>{_nf.f2(raw['old_cash'])} ← "
        f"{_nf.f2(raw['new_cash'])} (الفرق "
        f"{_signed(raw['new_cash'] - raw['old_cash'], 2)})</td></tr>"
        "</table></div>")

    def _side(cls, title, body, missing):
        inner = body or f"<div class='cmp-missing'>{missing}</div>"
        return (f"<div class='cmp-side {cls}'>"
                f"<div class='cmp-badge'>{title}</div>"
                f"<div class='sheet'><div class='sheet-body'>{inner}"
                "</div></div></div>")

    setup = _page_setup("invoices")
    setup["family"] = print_fonts.family_css()
    toolbar = (
        '<div class="toolbar noprint">'
        '<button onclick="window.print()">🖨 طباعة</button>'
        '<button onclick="window.close()">إغلاق</button>'
        ' &nbsp; المستند كما كان قبل التعديل وكما صار بعده</div>')
    script = ("<script>window.addEventListener('load',function(){"
              "setTimeout(function(){window.print();},350);});</script>"
              if auto_print else "")
    return (
        "<!DOCTYPE html>\n"
        "<html dir='rtl' lang='ar'><head><meta charset='utf-8'>"
        f"<title>{config.COMPANY_NAME} — قبل التعديل وبعده</title>"
        + print_fonts.style_block() + (PRINT_CSS % setup) + COMPARE_CSS
        + f"</head><body dir='rtl'>{toolbar}{head}<div class='cmp-grid'>"
        + _side("cmp-before", "قبل التعديل", snap["before"],
                "لم تُحفظ صورة المستند قبل هذا التعديل — سُجّل قبل "
                "الإصدار 4.54 وعُدّل في مكانه. قيمته قبل التعديل في "
                "الجدول أعلاه.")
        + _side("cmp-after", "بعد التعديل", snap["after"],
                "تعذّر رسم المستند بعد التعديل.")
        + f"</div>{FIT_SCRIPT}{script}</body></html>")


def open_compare(edit_id):
    """يفتح صفحة «قبل التعديل · بعد التعديل» في المتصفح."""
    html = build_compare_page(edit_id)
    out_dir = Path(tempfile.gettempdir()) / "jadeite_print"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"doc_edit_{int(edit_id)}.html"
    path.write_text(html, encoding="utf-8")
    url = path.resolve().as_uri()
    from services import print_viewer
    if print_viewer.launch(path):            # عارض الطباعة (4.96)
        return str(path)

    def _launch():
        try:
            webbrowser.open_new_tab(url)
        except Exception:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(str(path))
            except Exception:
                pass

    try:
        threading.Thread(target=_launch, daemon=True,
                         name="JadeiteCompareOpen").start()
    except Exception:
        _launch()
    return str(path)
