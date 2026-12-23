# -*- coding: utf-8 -*-
"""رابط المدير — «أعمار وربحية الموديل» (5.12.90).

طلب صاحب النظام: «أظهر لوحة باسم أعمار وربحية الموديل في رابط المدير، وعند
دخوله يظهر قسمان: أعمار وقسم ربح، مثل البرنامج بكل ميزاته بتفاصيله».

القسمان هما شاشتا البرنامج نفساهما بأرقامهما — من `models.stock_aging`
و`models.model_profit` — فلا يختلف الجوال عن الجهاز في رقم:

* **أعمار الموديلات** — حتى تاريخٍ · موديلاتٌ مختارة · في الخزنة وفي الخارج،
  صفٌّ لكل موديل بصورته، و«التفاصيل» أرقام تشغيله بأعمارها · طباعة · نسخ.
* **ربحية الموديلات** — كل الفترات أو من/إلى · العدد والمباع والمخزون · نسخ
  الجدول.

5.12.91 (بطلب صاحب النظام): «فقط الجدول أبغاه ظاهراً» — لا بطاقات أرقامٍ ولا
خلاصة فوقه، ولا نصوص تحته، ولا قسم «ما لم يُبَع بعد». وهي باقيةٌ في البرنامج.

والتواريخ هنا `d`/`d1`/`d2` لا `from`/`to`: تلك تفتح قاعدة سنتها وحدها
(`manager_web._pick_year`)، وهذان التقريران يمتدّان عبر السنوات.

قراءةٌ محضة.
"""
import json
import re

from services import numfmt as _nf

TITLE = "أعمار وربحية الموديل"
SECTIONS = (("ages", "أعمار الموديلات", "ages"),
            ("profit", "ربحية الموديلات", "pnl"))
PATH = "/ages"


def _mweb():
    from services import manager_web
    return manager_web


def _n(v):
    return f"{int(v or 0):,}"


def _f(v):
    return _nf.f2(float(v or 0))


def picked(raw):
    """الموديلات المختارة من الرابط — قائمةٌ أو [] (الكل)."""
    try:
        v = json.loads(str(raw or "[]"))
    except ValueError:
        return []
    if not isinstance(v, list):
        return []
    return [str(x).strip()[:80] for x in v if str(x).strip()][:3000]


def print_kw(query):
    """معطيات طباعة الأعمار من الرابط — كما تمرّرها شاشة البرنامج."""
    q = query or {}
    return {"as_of": _mweb()._date(q.get("d")) or None,
            "model": picked(q.get("m")) or None, "detail": True}


# ترتيب الربحية من الرابط: رقم العمود في الجدول ← حقله في الصف
_SO = {2: "pieces", 3: "outside", 4: "count", 5: "net_weight",
       6: "small_stones", 7: "big_stones"}


def profit_rows(conn, query):
    """(صفوف الربحية، أول الفترة، آخرها، أهي كل الفترات) — للجدول والكشف.

    و`q` بحث الموديل في الصفحة و`so` فرزها («3d» · «1u»): يضيفهما زرّ الطباعة
    فيخرج الكشف كما يُرى الجدول (5.12.92)."""
    from models import model_profit as mp
    from models import model_years as my
    from models.models_catalog import model_key
    w = _mweb()
    d1, d2 = w._date(query.get("d1")), w._date(query.get("d2"))
    every, d2 = not d1, d2 or w._today().isoformat()
    if every:
        d1 = min(my.first_day(conn) or d2, d2)
    rows = mp.by_stock(conn, d1, d2)
    q = str(query.get("q") or "").strip().lower()
    if q:
        rows = [r for r in rows if q in str(r["model"]).lower()]
    m = re.match(r"([1-7])([ud])$", str(query.get("so") or ""))
    if m:
        k = _SO.get(int(m[1]))
        rows.sort(key=(lambda r: r[k]) if k
                  else (lambda r: model_key(r["model"])),
                  reverse=m[2] == "d")
    return rows, d1, d2, every


def profit_kw(query, base):
    """معطيات كشف «ربحية الموديلات» من الرابط — والصور بروابطها المحفوظة
    على الجوال لا مضمَّنةً في الصفحة."""
    from database.database import db
    with db(readonly=True) as conn:
        rows, _d1, d2, _every = profit_rows(conn, query or {})
    pics = _Pics(base)
    return {"rows": rows, "date_to": d2,
            "photo": lambda m: (pics.urls(m) or ("",))[0]}


def _json_tag(tag, data):
    """بياناتٌ داخل الصفحة — «<» مهرَّبةٌ فلا يُغلق نصٌّ وسمَ البيانات."""
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (f'<script type="application/json" id="{tag}">'
            + s.replace("<", "\\u003c") + "</script>")


class _Pics:
    """صورة الموديل المصغّرة لصفّه — وتُفتح كبيرةً بالنقر."""

    def __init__(self, base):
        self.m, self.base = _mweb()._mw(), base
        try:
            self.vers = self.m._img_versions()
        except Exception:                        # noqa: BLE001
            self.vers = {}

    def urls(self, model):
        """(المصغّرة، الكبيرة) أو None."""
        try:
            ver = self.vers.get(self.m._vkey(model), "")
        except Exception:                        # noqa: BLE001
            ver = ""
        if not ver or str(model).startswith("—"):
            return None
        return (self.m._img_url(self.base, model, ver),
                self.m._img_url(self.base, model, ver, True))

    def html(self, model):
        _e = _mweb()._e
        u = self.urls(model)
        if not u:
            return '<span class="nop">—</span>'
        return (f'<a class="mp" href="{_e(u[1])}" target="_blank" '
                f'rel="noopener"><img loading="lazy" decoding="async" '
                f'src="{_e(u[0])}" alt="{_e(model)}"></a>')


def _tabs(base, cur):
    w = _mweb()
    return '<div class="seg2">' + "".join(
        f'<a class="{"on" if k == cur else ""}" href="'
        f'{w._e(w._link(base, PATH, s=k if k != "ages" else None))}">'
        f'{w.icon(ic, 22)}<b>{t}</b></a>' for k, t, ic in SECTIONS) + "</div>"


def _sub(items):
    """تبويبا القسم (في الخزنة · في الخارج) وبحث الموديل — في الصفحة نفسها."""
    e = _mweb()._e
    return '<div class="chips sub">' + "".join(
        f'<button type="button" class="chip{" on" if i == 0 else ""}" '
        f'data-pane="{k}">{e(t)}</button>'
        for i, (k, t) in enumerate(items)) + (
        '<input id="mq" type="search" placeholder="بحث عن موديل…" '
        'autocomplete="off"></div>')


def _th(cols):
    """رؤوس الأعمدة — وبالنقر عليها يُفرز الجدول (كالبرنامج)."""
    return "<tr>" + "".join(
        f'<th class="{c}"' + (f' data-so="{so}"' if so else "")
        + f'>{t}</th>' for t, c, so in cols) + "</tr>"


# ══════════════════════════ قسم الأعمار ══════════════════════════

def _age_rows(models, total, bulk, pics, pane):
    w = _mweb()
    e = w._e
    out = ""
    for i, m in enumerate(models):
        out += (
            f'<tr class="mr" data-i="{i}" data-m="{e(m["model"])}">'
            f'<td class="pc">{pics.html(m["model"])}</td>'
            f'<td class="mo"><b>{e(m["model"])}</b></td>'
            f'<td class="n" data-x="{m["count"]}">{_n(m["count"])}</td>'
            f'<td class="n" data-x="{m["oldest"]}">{_n(m["oldest"])}</td>'
            f'<td class="n" data-x="{m["newest"]}">{_n(m["newest"])}</td>'
            f'<td class="n" data-x="{m["weight"]}">{w._w(m["weight"])}</td>'
            f'<td class="dt"><button type="button" class="btn sm gh">📋'
            '<span class="lbl"> التفاصيل</span></button></td></tr>')
    for b in bulk:
        name = str(b["model"])
        named = not name.startswith("—")
        out += (f'<tr class="blk"><td class="pc"></td><td class="mo"><b>'
                f'{e(name if named else b["wo_no"])}</b></td>'
                f'<td class="n">بالوزن</td><td class="n">—</td>'
                f'<td class="n">—</td><td class="n">{w._w(b["weight"])}</td>'
                f'<td class="dt">{e("رصيد " + b["wo_no"]) if named else ""}'
                '</td></tr>')
    if models:
        out += (f'<tr class="tot"><td></td><td>الإجمالي</td>'
                f'<td class="n">{_n(total["count"])}</td>'
                f'<td class="n">{_n(max(m["oldest"] for m in models))}</td>'
                f'<td class="n">{_n(min(m["newest"] for m in models))}</td>'
                f'<td class="n">{w._w(total["weight"])}</td><td></td></tr>')
    if not out:
        return ('<div class="empty">' + (
            "لا أطقم في الخزنة بهذا الاختيار" if pane == "in"
            else "لا أطقم في الخارج بهذا الاختيار") + "</div>")
    head = _th((("الصورة", "pc", ""), ("الموديل", "", "t"),
                ("العدد", "n", "x"), ("أكثر عمر (يوم)", "n", "x"),
                ("أقل عمر (يوم)", "n", "x"),
                (f"الوزن ({w._unit()})", "n", "x"), ("التفاصيل", "dt", "")))
    return (f'<div class="scroll"><table class="tbl at" data-p="{pane}">'
            f'{head}{out}</table></div>')


def _age_data(models, out, pics):
    """أرقام تشغيل كل موديل بأعمارها — لنافذة «التفاصيل» في الصفحة."""
    from models.aging import BUCKET_LABELS
    w = _mweb()
    res = []
    for m in models:
        u = pics.urls(m["model"])
        res.append({
            "m": m["model"], "c": _n(m["count"]), "w": w._w(m["weight"]),
            "p": list(u) if u else None,
            "r": [[x["wo_no"], _n(x["days"]),
                   x["holder"] if out else x["how"],
                   x["out_date"] if out else x["in_date"],
                   BUCKET_LABELS[x["bucket"]], w._w(x["weight"]),
                   x.get("year") or 0] for x in m["rows"]]})
    return res


def _ages(conn, base, query):
    from models import stock_aging as sa
    w = _mweb()
    e = w._e
    day = w._date(query.get("d"))
    if day == w._today().isoformat():
        day = ""                     # اليوم هو الأصل — فيتجدّد غداً وحده
    sel = picked(query.get("m"))
    r = sa.report(conn, day or None, sel or None)
    names = sa.model_list(conn)
    u, t = w._unit(), r["total"]
    ot = r["outside_total"]
    pics = _Pics(base)
    label = ("الكل" if not sel else sel[0] if len(sel) == 1
             else f"{_n(len(sel))} موديلات")
    mj = json.dumps(sel, ensure_ascii=False) if sel else None
    pr = w._link(base, "/doc/stock_aging/0", d=day, m=mj)
    form = (
        '<div class="panel"><form class="fl af" method="get" action="'
        f'{e(base + PATH)}"><label>حتى تاريخ<input type="date" name="d" '
        f'value="{e(r["as_of"])}"></label>'
        f'<label>الموديلات<button type="button" class="btn gh" id="pick">'
        f'{e(label)} ▾</button></label>'
        + (f'<input type="hidden" name="m" value="{e(mj)}">'
           f'<a class="btn gh" title="إلغاء التحديد — يعود الكل" href="'
           f'{e(w._link(base, PATH, d=day))}">↺ الكل</a>' if sel else "")
        + f'<button class="btn">{w.icon("search", 16)}إعداد التقرير</button>'
        f'<a class="btn gold" target="_blank" rel="noopener" href="{e(pr)}">'
        f'{w.icon("doc", 16)}معاينة وطباعة</a>'
        '<button type="button" class="btn gh" id="cp">📋 نسخ الخلاصة</button>'
        '</form></div>')
    sub = _sub((
        ("in", f"في الخزنة ({_n(len(r['in_models']))} موديل · "
               f"{_n(t['count'])} طقم)"),
        ("out", f"في الخارج ({_n(len(r['out_models']))} موديل · "
                f"{_n(ot['count'])} طقم)")))
    tables = (
        '<div class="panel pane" data-pane="in">'
        + _age_rows(r["in_models"], t, r["bulk_rows"], pics, "in")
        + '</div><div class="panel pane" data-pane="out" hidden>'
        + _age_rows(r["out_models"], ot, [], pics, "out") + "</div>")
    data = _json_tag("adata", {
        "u": u, "sets": base + "/sets", "path": base + PATH, "d": day,
        "in": _age_data(r["in_models"], False, pics),
        "out": _age_data(r["out_models"], True, pics),
        "names": [[n, c] for n, c in names], "sel": sel,
        "copy": sa.summary_text(r, w._w, _f, u)})
    return form + sub + tables + _DLGS + data


# ══════════════════════════ قسم الربحية ══════════════════════════

def _counts(r):
    """(العدد، المباع، المخزون) — والرقم التجميعي رصيدٌ بالوزن لا قطع."""
    if r.get("by_weight"):
        return "بالوزن", "—", "—"
    return _n(r["pieces"]), _n(r["outside"]), _n(r["count"])


def _profit(conn, base, query):
    from models import model_profit as mp
    from services import karat_view as kv
    w = _mweb()
    e, u = w._e, w._unit()
    rows, d1, d2, every = profit_rows(conn, {
        k: query.get(k) for k in ("d1", "d2")})
    t = mp.totals(rows)
    pics = _Pics(base)
    pr = w._link(base, "/doc/model_profit/0", d1="" if every else d1,
                 d2="" if d2 == w._today().isoformat() else d2)
    form = (
        '<div class="panel"><form class="fl af" method="get" action="'
        f'{e(base + PATH)}"><input type="hidden" name="s" value="profit">'
        f'<label>من<input type="date" name="d1" value="{e(d1)}"></label>'
        f'<label>إلى<input type="date" name="d2" value="{e(d2)}"></label>'
        f'<button class="btn">{w.icon("search", 16)}إعداد التقرير</button>'
        f'<a class="btn {"" if every else "gh"}" href="'
        f'{e(w._link(base, PATH, s="profit"))}">كل الفترات</a>'
        f'<a class="btn gold" id="pr" target="_blank" rel="noopener" href="'
        f'{e(pr)}">{w.icon("doc", 16)}معاينة وطباعة</a>'
        '<button type="button" class="btn gh" id="cp">📋 نسخ الجدول</button>'
        '</form></div>')
    cols = (("الصورة", "pc", ""), ("رقم الموديل", "", "t"),
            ("العدد", "n", "x"), ("المباع<i> (في الخارج)</i>", "n", "x"),
            ("المخزون<i> (الموجود حالياً)</i>", "n", "x"),
            (f"وزن المباع ({u})", "n", "x"), ("فصوص", "n", "x"),
            ("أحجار", "n", "x"))
    body = ""
    for r in rows:
        c = _counts(r)
        nums = ((c[0], r["pieces"]), (c[1], r["outside"]), (c[2], r["count"]),
                (w._w(r["net_weight"]), r["net_weight"]),
                (w._w(r["small_stones"]), r["small_stones"]),
                (w._w(r["big_stones"]), r["big_stones"]))
        body += (f'<tr class="mr0" data-m="{e(r["model"])}"><td class="pc">'
                 f'{pics.html(r["model"])}</td><td class="mo"><b>'
                 f'{e(r["model"])}</b></td>' + "".join(
                     f'<td class="n" data-x="{x}">{v}</td>' for v, x in nums)
                 + "</tr>")
    if rows:
        body += ('<tr class="tot"><td></td><td>الإجمالي</td>' + "".join(
            f'<td class="n">{v}</td>' for v in (
                *_counts(t), w._w(t["net_weight"]), w._w(t["small_stones"]),
                w._w(t["big_stones"]))) + "</tr>")
        t1 = f'<div class="scroll"><table class="tbl pt">{_th(cols)}{body}' \
             '</table></div>'
    else:
        t1 = '<div class="empty">لا موديلات في هذه الفترة</div>'
    table = f'<div class="panel pane" data-pane="in">{t1}</div>'
    names = [re.sub(r"<[^>]+>", "", c[0]) for c in cols[1:]]
    copy = "\n".join(["\t".join(names)] + ["\t".join(str(x) for x in (
        r["model"], *(("بالوزن", "—", "—") if r.get("by_weight") else
                      (r["pieces"], r["outside"], r["count"])),
        round(kv.g(r["net_weight"]), 3), round(kv.g(r["small_stones"]), 2),
        round(kv.g(r["big_stones"]), 2))) for r in rows])
    return form + _sub(()) + table + _json_tag("adata", {"copy": copy})


# ══════════════════════════ الصفحة ══════════════════════════

_DLGS = """<div id="ages" class="dlg"><div class="box wide"><div class="ah">
<h4></h4><button type="button" class="btn sm gh x">إغلاق</button></div>
<div class="body"></div></div></div>
<div id="mpick" class="dlg"><div class="box wide"><div class="ah">
<h4>اختيار الموديلات</h4><button type="button" class="btn sm gh x">إغلاق
</button></div><input id="mpq" type="search" autocomplete="off"
 placeholder="اكتب أول حروف الموديل للتصفية…"><div class="body list"></div>
<div class="row"><button type="button" class="btn go">✔ تطبيق</button>
<button type="button" class="btn gh all">تحديد الظاهر</button>
<button type="button" class="btn gh none">إلغاء التحديد</button></div>
</div></div>"""

CSS = """
.seg2{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:0 0 14px}
.seg2 a{display:flex;align-items:center;justify-content:center;gap:9px;
padding:14px 10px;border-radius:16px;background:#fff;border:1px solid
 var(--line);text-decoration:none;color:var(--brown);font-size:16px}
.seg2 a .ic{color:var(--gold)}
.seg2 a.on{background:var(--brown);border-color:var(--brown);color:#fff}
.seg2 a.on .ic{color:#f0d78f}
.af{margin:0}.af .btn{min-height:42px}.mw .af a.btn.gold{color:#fff}
.sub{align-items:center}.sub .chip{font:inherit;font-size:14px;cursor:pointer;
font-weight:700}.sub input{flex:1 1 170px;max-width:300px}
.mp{display:inline-flex;width:52px;height:52px;border:1px solid var(--line);
border-radius:10px;background:#fff;overflow:hidden;align-items:center;
justify-content:center;vertical-align:middle}
.mp img{width:100%;height:100%;object-fit:contain}
.nop{color:var(--muted)}.tbl .nw{white-space:nowrap}
.tbl .pc{width:64px;text-align:center}.tbl .dt{text-align:center;width:1%;
white-space:nowrap}
.tbl.at tr.mr{cursor:pointer}.tbl.at tr.mr:hover td{background:#FFF6E0}
.tbl .mo{min-width:74px;overflow-wrap:anywhere}
.tbl th i{font-style:normal}
.tbl th[data-so]{cursor:pointer;-webkit-user-select:none;user-select:none}
.tbl th.up::after{content:' ▲';font-size:10px}
.tbl th.dn::after{content:' ▼';font-size:10px}
.tbl tr.blk td{background:#F6EDD6;font-weight:600}
.dlg .box.wide{max-width:860px;max-height:92vh;display:flex;
flex-direction:column;box-sizing:border-box}
.dlg .wide .body{overflow:auto;flex:1 1 auto;min-height:0}
.ah{display:flex;align-items:center;gap:10px;margin:0 0 10px}
.ah h4{margin:0;flex:1 1 auto}
.dtop{text-align:center;margin:0 0 12px}
.dtop .mp{width:150px;height:150px}
.dlg .list label{display:flex;gap:10px;align-items:center;padding:9px 6px;
border-bottom:1px solid #F0EADF;cursor:pointer;font-size:15px}
.dlg .list input{width:19px;height:19px}.dlg .list small{color:var(--muted)}
#mpq{margin:0 0 8px}.dlg .wide .row{margin-top:12px;flex-wrap:wrap}
@media (max-width:640px){.seg2 a{padding:12px 6px;font-size:14.5px;gap:6px}
.dlg{padding:8px}.dlg .box{padding:14px 12px}.dlg .box.wide{max-height:96vh}
.tbl .dt .lbl{display:none}.mp{width:44px;height:44px}.tbl .pc{width:48px}
.tbl.at th,.tbl.pt th,.dlg .tbl th{white-space:normal;line-height:1.35}
.dlg .tbl{font-size:12px}.dlg .tbl td,.dlg .tbl th{padding:7px 3px}
.tbl.at td,.tbl.at th,.tbl.pt td,.tbl.pt th{padding:7px 3px}
.tbl.at th,.tbl.pt th{font-size:12px}.tbl.at th.dt{font-size:0}
.tbl.pt .mp{width:36px;height:36px}.tbl.pt .pc{width:38px}
.tbl.pt td{font-size:12.5px}.tbl.pt th i{display:none}.tbl .mo{min-width:52px}.sub .chip{padding:8px 11px;font-size:13px}
.dtop .mp{width:120px;height:120px}
.sub input{max-width:none;flex-basis:100%}}
"""

JS = r"""
(function(){var D={};try{D=JSON.parse(document.getElementById('adata').textContent);}catch(_){}
 var KEY='ages_pane'+(location.search.indexOf('s=profit')>0?'_p':'');
 function qa(s,r){return [].slice.call((r||document).querySelectorAll(s));}
 function pane(k){qa('.sub .chip').forEach(function(b){b.classList.toggle('on',b.dataset.pane===k);});
  qa('.pane').forEach(function(p){p.hidden=p.dataset.pane!==k;});
  try{sessionStorage.setItem(KEY,k);}catch(_){}}
 qa('.sub .chip').forEach(function(b){b.addEventListener('click',function(){pane(b.dataset.pane);});});
 try{var k0=sessionStorage.getItem(KEY);if(k0==='out'&&qa('.sub .chip').length)pane(k0);}catch(_){}
 // بحث الموديل: يخفي ما لا يطابق في الجدولين (كبحث الجدول في البرنامج)
 var q=document.getElementById('mq');
 if(q)q.addEventListener('input',function(){var t=q.value.trim().toLowerCase();
  qa('.pane tr[data-m]').forEach(function(r){r.style.display=!t||r.dataset.m.toLowerCase().indexOf(t)>=0?'':'none';});});
 // الفرز بالنقر على رأس العمود — والأرصدة بالوزن والإجمالي تبقى في الأسفل
 qa('.pane th[data-so]').forEach(function(h){h.addEventListener('click',function(){
  var tb=h.closest('table'),i=h.cellIndex,x=h.dataset.so==='x',
   up=h.classList.contains('dn')||(!x&&!h.classList.contains('up'));   // الرقم: الأكبر أولاً، والاسم: من أوله
  qa('th',tb).forEach(function(o){o.classList.remove('up','dn');});h.classList.add(up?'up':'dn');
  var rs=qa('tr[data-m]',tb),stop=tb.querySelector('tr.blk,tr.tot');
  rs.sort(function(a,b){var v;if(x){v=parseFloat(a.cells[i].dataset.x||0)-parseFloat(b.cells[i].dataset.x||0);}
   else v=a.dataset.m.localeCompare(b.dataset.m,'ar',{numeric:true});return up?v:-v;});
  rs.forEach(function(r){stop?stop.parentNode.insertBefore(r,stop):tb.tBodies[0].appendChild(r);});});});
 function copy(t){function old(){var a=document.createElement('textarea');a.value=t;a.style.cssText='position:fixed;top:0;opacity:0';
   document.body.appendChild(a);a.focus();a.select();var ok=false;try{ok=document.execCommand('copy');}catch(_){}a.remove();return ok;}
  function say(ok){MW.toast(ok?'نُسخ — الصقه في أي رسالة أو جدول':'تعذّر النسخ من هذا المتصفح',ok);}
  if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(t).then(function(){say(true);},function(){say(old());});
  else say(old());}
 // كشف الربحية كما يُرى: ببحث الجدول وفرزه
 var pr=document.getElementById('pr');if(pr){var h0=pr.getAttribute('href');pr.addEventListener('click',function(){
  var p=[],t=q?q.value.trim():'',s=document.querySelector('.pt th.up,.pt th.dn');
  if(t)p.push('q='+encodeURIComponent(t));if(s)p.push('so='+s.cellIndex+(s.classList.contains('up')?'u':'d'));
  pr.setAttribute('href',h0+(p.length?(h0.indexOf('?')<0?'?':'&')+p.join('&'):''));});}
 var cp=document.getElementById('cp');if(cp)cp.addEventListener('click',function(){copy(D.copy||'');});
 function show(d,on){if(!d)return;d.classList.toggle('on',on);d.style.display=on?'flex':'none';
  document.documentElement.style.overflow=on?'hidden':'';}
 qa('#ages,#mpick').forEach(function(d){d.addEventListener('click',function(e){
  if(e.target===d||e.target.closest('.x'))show(d,false);});});
 document.addEventListener('keydown',function(e){if(e.key==='Escape')qa('#ages,#mpick').forEach(function(d){show(d,false);});});
 // «التفاصيل»: أرقام تشغيل الموديل بأعمارها — كنافذة البرنامج
 var E=MW.esc,ag=document.getElementById('ages');
 function details(where,m){var out=where==='out',yr=m.r.some(function(x){return x[6];});
  ag.querySelector('h4').textContent='الموديل '+m.m+' — '+(out?'في الخارج':'في الخزنة');
  var h=(m.p?'<div class="dtop"><a class="mp" target="_blank" rel="noopener" href="'+E(m.p[1])+'"><img src="'+E(m.p[0])+'" alt=""></a></div>':'')+
   '<div class="scroll"><table class="tbl"><tr><th>رقم التشغيل</th><th class="n">العمر (يوم)</th><th>'+(out?'عند':'كيف دخل')+
   '</th><th>'+(out?'آخر خروج':'آخر دخول للخزنة')+'</th><th>الفئة</th><th class="n">الوزن ('+E(D.u)+')</th>'+(yr?'<th>محفوظ من</th>':'')+'</tr>';
  m.r.forEach(function(x){h+='<tr><td><a href="'+E(D.sets+'?by=no&q='+encodeURIComponent(x[0]))+'"><b>'+E(x[0])+'</b></a></td><td class="n">'+E(x[1])+
   '</td><td>'+E(x[2])+'</td><td class="nw">'+E(x[3])+'</td><td class="nw">'+E(x[4])+'</td><td class="n">'+E(x[5])+'</td>'+
   (yr?'<td>'+(x[6]?'سنة '+E(x[6]):'')+'</td>':'')+'</tr>';});
  h+='<tr class="tot"><td>'+E(m.c)+' طقم</td><td></td><td></td><td></td><td></td><td class="n">'+E(m.w)+'</td>'+(yr?'<td></td>':'')+'</tr></table></div>';
  var b=ag.querySelector('.body');b.innerHTML=h;b.scrollTop=0;show(ag,true);}
 qa('table.at').forEach(function(tb){tb.addEventListener('click',function(e){
  if(e.target.closest('a'))return;var r=e.target.closest('tr.mr');if(!r)return;
  var m=(D[tb.dataset.p]||[])[+r.dataset.i];if(m)details(tb.dataset.p,m);});});
 // اختيار الموديلات: بحثٌ وتأشيرٌ وتحديد الظاهر — كنافذة البرنامج
 var mk=document.getElementById('mpick'),pb=document.getElementById('pick');
 if(mk&&pb){var ls=mk.querySelector('.list'),mq=document.getElementById('mpq'),made=false;
  function make(){if(made)return;made=true;var on={};(D.sel||[]).forEach(function(x){on[x]=1;});
   ls.innerHTML=(D.names||[]).map(function(x,i){return '<label data-n="'+E(String(x[0]).toLowerCase())+'"><input type="checkbox" data-i="'+i+'"'+
    (on[x[0]]?' checked':'')+'><span>'+E(x[0])+' <small>('+E(x[1])+' قطعة)</small></span></label>';}).join('')||'<div class="empty">لا موديلات في المخزون</div>';}
  pb.addEventListener('click',function(){make();show(mk,true);});
  mq.addEventListener('input',function(){var t=mq.value.trim().toLowerCase();qa('label',ls).forEach(function(l){
   l.style.display=!t||l.dataset.n.indexOf(t)>=0?'':'none';});});
  function set(v){qa('label',ls).forEach(function(l){if(l.style.display!=='none')l.querySelector('input').checked=v;});}
  mk.querySelector('.all').addEventListener('click',function(){set(true);});
  mk.querySelector('.none').addEventListener('click',function(){set(false);});
  mk.querySelector('.go').addEventListener('click',function(){var a=[];qa('input:checked',ls).forEach(function(c){a.push(D.names[+c.dataset.i][0]);});
   if(a.length===(D.names||[]).length)a=[];
   var p=[],d=document.querySelector('.af input[name=d]');if(d&&d.value&&d.value!==d.defaultValue||D.d)p.push('d='+encodeURIComponent(d.value));
   if(a.length)p.push('m='+encodeURIComponent(JSON.stringify(a)));
   var u=D.path+(p.length?'?'+p.join('&'):'');
   if(u.length>30000){MW.toast('الموديلات المختارة كثيرةٌ جداً — اختر أقل، أو الكل',false);return;}
   location.href=u;});}
})();
"""


def page(conn, base, csrf, query):
    """صفحة اللوحة: القسمان أعلاها، والمختار تحتهما (الأعمار أولاً)."""
    w = _mweb()
    cur = "profit" if query.get("s") == "profit" else "ages"
    body = (_profit if cur == "profit" else _ages)(conn, base, query)
    inner = (f'<div class="ptitle"><h2>{w.icon("ages", 22)}{TITLE}</h2></div>'
             + _tabs(base, cur) + body)
    return w.frame(base, "ages", TITLE, inner, csrf, css=CSS, js=JS)
