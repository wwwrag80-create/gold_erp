# -*- coding: utf-8 -*-
"""رابط المدير — «أرصدة الحسابات» داخل الصناديق (5.12.96).

طلب صاحب النظام: «في الصناديق إذا كان هناك حسابُ جهةٍ — العملاء أو الشركاء
أو الموردين أو جهاتٌ أخرى — عند النقر على حسابهم يفتح جدولُ أرصدة الجهات،
مثل شاشة أرصدة الحسابات المساعدة: كل الحسابات التي في هذا الحساب الأساسي».

فالحسابُ الذي تحته حساباتٌ يُفتح هنا بجدولها، وأرقامه من دالّة شاشة البرنامج
نفسها (`models.entities.subledger_summary` — و`branch_ledger` لتجميع الفروع)،
فلا يختلف الجوال عن الجهاز في رقم. والبحث والعرض (الذهب والنقد · الذهب · النقد)
وإخفاء الصفرية والترتيب على الجوال نفسه، فتعمل والجهاز مطفأ.

قراءةٌ محضة.
"""
import hashlib

from services import numfmt as _nf

TITLE = "أرصدة الحسابات"
GROUPS_OFFLINE = 60            # أقصى ما يُحفظ من صفحات الأقسام على الجوال


def _mweb():
    from services import manager_web
    return manager_web


def account(conn, code):
    """صفّ الحساب برقمه — أو None."""
    code = str(code or "").strip()[:20]
    if not code:
        return None
    return conn.execute("SELECT id, code, name FROM accounts WHERE code=?",
                        (code,)).fetchone()


def opens(conn, code):
    """مفتاح أستاذ الحساب المساعد إن كانت تحته حسابات — وإلا "" (كشفه)."""
    from models import entities
    a = account(conn, code)
    if a is None:
        return ""
    try:
        return entities.subledger_key(conn, a["id"]) or ""
    except Exception:                            # noqa: BLE001
        return ""


def lock(conn, code):
    """لوحةٌ أخرى يلزم فتحها مع «الصناديق»: حساب العملاء خلف قفل لوحتهم
    إن قفلها المدير — وإلا ""."""
    a = account(conn, code)
    return _lock_of(conn, a["id"]) if a is not None else ""


def _lock_of(conn, acc_id):
    from models import entities
    root = entities.ledger_root(conn, "customer")
    if not root or not acc_id:
        return ""
    up = {i for i, _c, _n in entities.account_path(conn, acc_id)}
    down = {i for i, _c, _n in entities.account_path(conn, root)}
    # العملاء أنفسهم · قسمٌ منهم · أو حسابٌ أعلى يضمّهم
    return "customers" if root in up or acc_id in down else ""


def doc_lock(conn, acc_id):
    try:
        return _lock_of(conn, int(acc_id))
    except (TypeError, ValueError):
        return ""


def data(conn, acc_id, branch=False):
    """{"key","summary","rows","path","can_branch","branch"} — كما تعرضه
    شاشة البرنامج لهذا الحساب."""
    from models import entities
    key = entities.subledger_key(conn, acc_id) or \
        f"{entities.GROUP_PREFIX}{int(acc_id)}"
    root = entities.ledger_root(conn, key)
    can = False
    if root is not None:
        can = bool(conn.execute(
            "SELECT 1 FROM accounts p WHERE p.parent_id=? AND EXISTS (SELECT 1"
            " FROM accounts k WHERE k.parent_id=p.id) LIMIT 1",
            (root,)).fetchone())
    if branch and can:
        summary, rows = entities.branch_ledger(conn, root)
    else:
        branch = False
        summary, rows = entities.subledger_summary(conn, key)
    return {"key": key, "summary": summary, "rows": rows, "branch": branch,
            "can_branch": can,
            "path": entities.account_path(conn, root or acc_id)}


def _zero(d, dims="both"):
    keys = (("gold", "cap_gold") if dims != "cash" else ()) + \
        (("cash", "cap_cash") if dims != "gold" else ())
    return not any(abs(float(d.get(k) or 0)) >= 0.005 for k in keys)


def print_kw(conn, acc_id, query):
    """(مفتاح الكشف، معطيات طباعته) — بما اختير في الصفحة: العرض والبحث
    وإخفاء الصفرية والفروع."""
    from models.entities import normalize_name
    q = query or {}
    show = q.get("show") if q.get("show") in ("gold", "cash") else "both"
    d = data(conn, int(acc_id), q.get("br") == "1")
    rows = d["rows"]
    if q.get("z") == "1":
        rows = [r for r in rows if not _zero(r, show)]
    s = normalize_name(str(q.get("q") or "").strip()[:80])
    if s:
        rows = [r for r in rows if s in _norm(r)]
    return d["key"], {"rows": rows, "show": show}


def _norm(d):
    """نصّ البحث في السطر: الاسم والجوال ورقم الحساب."""
    from models.entities import normalize_name
    return normalize_name(f'{d["name"]} {d.get("phone") or ""} '
                          f'{d.get("code") or ""}')


def _state(v, tol):
    return "مدين" if v > tol else "دائن" if v < -tol else "متزن"


_CSS = """
.lgf{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:0 0 12px}
.lgf input[type=search],.lgf select{padding:9px 10px;border:1px solid
var(--line);border-radius:10px;font:inherit;font-size:14px;background:#fff;
color:var(--ink)}
.lgf input[type=search]{flex:1 1 200px;min-width:0}
.lgf label.ck{display:inline-flex;flex-direction:row;align-items:center;
gap:7px;margin:0;font-size:14px;color:var(--ink)}
.lgf label.ck input{width:18px;height:18px;margin:0}
.lgp{color:var(--muted);font-size:13px;margin:0 0 10px;line-height:1.9}
.lgp a{color:var(--brown)}
.lgt td small{display:block;font-size:11.5px;color:#8a7a66;font-weight:400;
direction:rtl}
.lgt tr.tot td small{color:#e9dcc0}
.lgt th small{font-weight:400;font-size:11.5px}
.lgt tr[data-s]{cursor:pointer}
.lgt td.nm a{color:inherit;text-decoration:none}
.lgt.vg .cc,.lgt.vc .cg,.lgk.vg .kc,.lgk.vc .kg{display:none}
@media (max-width:640px){.lgt .acts .lbl{display:none}
.lgt .acts .btn{padding:5px 7px}.lgt .acts{width:1%}
.lgt td,.lgt th{padding:8px 5px}.lgt th{white-space:normal}
.lgk{grid-template-columns:repeat(2,minmax(0,1fr))}
.lgk .kpi:first-child{grid-column:1/-1;display:flex;align-items:center;
gap:10px;padding:8px 12px}.lgk .kpi:first-child .v{margin:0}
.lgk .v{font-size:19px}}
"""

# العرض وإخفاء الصفرية يُحفظان على الجوال كما تحفظهما شاشة البرنامج
_JS = r"""
(function(){
 var t=document.getElementById('lgt');if(!t)return;
 var q=document.getElementById('lgq'),dim=document.getElementById('lgd'),
  z=document.getElementById('lgz'),so=document.getElementById('lgs'),
  pr=document.getElementById('lgp'),kp=document.getElementById('lgk'),
  tot=t.querySelector('tr.tot'),none=document.getElementById('lgn'),
  rows=[].slice.call(t.querySelectorAll('tr[data-s]'));
 function mem(k,v){try{if(v===undefined)return localStorage.getItem('lg_'+k);
  localStorage.setItem('lg_'+k,v);}catch(_){}return null;}
 function norm(s){return String(s||'').trim().toLowerCase()
  .replace(/[\u064b-\u0652\u0640]/g,'').replace(/[أإآٱ]/g,'ا')
  .replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/ؤ/g,'و').replace(/ئ/g,'ي')
  .replace(/\s+/g,' ');}
 rows.forEach(function(r){r._v=(r.getAttribute('data-v')||'').split(',')
  .map(Number);r._s=norm(r.getAttribute('data-s'));});
 function st(v){return v>0.004?'مدين':v<-0.004?'دائن':'متزن';}
 function put(el,v){if(!el)return;v=Math.round(v*100)/100;if(v===0)v=0;
  el.innerHTML=MW.fmt(v)+'<small>'+st(v)+'</small>';}
 function kpi(id,v){var e=document.getElementById(id);if(!e)return;
  v=Math.round(v*100)/100;if(v===0)v=0;
  e.querySelector('.v b').textContent=MW.fmt(v);
  e.querySelector('.st').textContent=st(v);}
 function apply(){var d=dim.value,v=norm(q.value),n=0,s=[0,0,0,0];
  t.classList.toggle('vg',d==='gold');t.classList.toggle('vc',d==='cash');
  kp.classList.toggle('vg',d==='gold');kp.classList.toggle('vc',d==='cash');
  rows.forEach(function(r){var x=r._v,nz=(d!=='cash'&&(Math.abs(x[0])>=0.005||
    Math.abs(x[1])>=0.005))||(d!=='gold'&&(Math.abs(x[2])>=0.005||
    Math.abs(x[3])>=0.005));
   var hit=(!v||r._s.indexOf(v)>=0)&&(!z.checked||nz);
   r.style.display=hit?'':'none';if(!hit)return;n++;
   for(var i=0;i<4;i++)s[i]+=x[i]||0;});
  [].forEach.call(tot.querySelectorAll('[data-i]'),function(c){
   put(c,s[+c.getAttribute('data-i')]);});
  kpi('lgkg',s[0]+s[1]);kpi('lgkc',s[2]+s[3]);
  document.getElementById('lgkn').textContent=n;
  document.getElementById('lgka').textContent=n===rows.length?'':
   'من أصل '+rows.length;
  none.style.display=n?'none':'';tot.style.display=n?'':'none';
  if(pr){var u=pr.getAttribute('data-u'),p=[];
   if(d!=='both')p.push('show='+d);if(z.checked)p.push('z=1');
   if(q.value.trim())p.push('q='+encodeURIComponent(q.value.trim()));
   pr.href=u+(p.length?(u.indexOf('?')<0?'?':'&')+p.join('&'):'');}}
 function sort(){var k=so.value,b=tot.parentNode;
  rows.slice().sort(function(a,c){
   if(k==='n')return rows.indexOf(a)-rows.indexOf(c);
   var i=k[0]==='g'?0:2,x=a._v[i]+a._v[i+1],y=c._v[i]+c._v[i+1];
   return (k[1]==='u'?x-y:y-x)||rows.indexOf(a)-rows.indexOf(c);})
  .forEach(function(r){b.insertBefore(r,tot);});}
 var m=mem('dims');if(m==='gold'||m==='cash')dim.value=m;
 z.checked=mem('zero')==='1';
 q.addEventListener('input',apply);
 dim.addEventListener('change',function(){mem('dims',dim.value);apply();});
 z.addEventListener('change',function(){mem('zero',z.checked?'1':'0');apply();});
 so.addEventListener('change',sort);
 t.addEventListener('click',function(e){if(e.target.closest('a,button'))return;
  var r=e.target.closest('tr[data-s]'),a=r&&r.querySelector('td.nm a');
  if(a)a.click();});
 apply();
})();
"""


def _amt(v18, w, gold):
    """(الرقم كما يُعرض، قيمته للمجموع، حالته)."""
    v18 = float(v18 or 0)
    v = round(w._gv(v18) if gold else v18, 2)
    if abs(v) < 0.005:
        v = 0.0
    return _nf.f2(v), v, _state(v, 0.004)


def page(conn, base, csrf, query, box=None):
    """`/boxes?b=<القسم>&l=<رقم الحساب>` — و`br=1` تجميعٌ بالفروع، و`up` الحساب
    الذي فُتح منه الفرع."""
    w = _mweb()
    _e, _link, icon = w._e, w._link, w.icon
    a = account(conn, query.get("l"))
    bid = (box or {}).get("id") or ""
    if a is None:
        return w.frame(base, "boxes", TITLE, '<div class="msg bad">هذا الحساب '
                       'غير موجود في الدليل</div>', csrf)
    d = data(conn, a["id"], query.get("br") == "1")
    key, rows, branch = d["key"], d["rows"], d["branch"]
    from models.entities import DUAL_LABELS
    dual = DUAL_LABELS.get(key) if not branch else None
    u = _e(w._unit())
    up = account(conn, query.get("up"))
    here = dict(b=bid, l=a["code"], up=up["code"] if up else None)
    back = (_link(base, "/boxes", b=bid, l=up["code"], br="1") if up
            else _link(base, "/boxes", b=bid))

    cols = ([(0, "gold", True, dual[0]), (1, "cap_gold", True, dual[1]),
             (2, "cash", False, dual[0]), (3, "cap_cash", False, dual[1])]
            if dual else [(0, "gold", True, ""), (2, "cash", False, "")])
    if dual and not any(abs(float(r.get(k) or 0)) >= 0.0005 for r in rows
                        for k in ("gold", "cap_gold")):
        # السلف والمستحقات نقدٌ وحده: لا أعمدة ذهبٍ فارغة
        cols = [c for c in cols if not c[2]] or cols
    trs, sums = [], [0.0, 0.0, 0.0, 0.0]
    for r in rows:
        vals = [0.0, 0.0, 0.0, 0.0]
        tds = []
        for i, k, gold, _t in cols:
            txt, vals[i], st = _amt(r.get(k), w, gold)
            sums[i] += float(r.get(k) or 0)
            tds.append(f'<td class="n {"cg" if gold else "cc"}'
                       f'{" neg" if vals[i] < 0 else ""}">{txt}'
                       f'<small>{st}</small></td>')
        if r.get("branch"):
            go = _link(base, "/boxes", b=bid, l=r["code"], up=a["code"])
            acts = (f'<a class="btn sm gold" href="{_e(go)}" title="فتح الفرع '
                    f'بحساباته">📂<span class="lbl"> فتح الفرع</span></a>')
        else:
            go = _link(base, "/stmt", acc=r["account_id"])
            acts = (f'<a class="btn sm gh" href="{_e(go)}" title="كشف الحساب">'
                    f'{icon("stmt", 15)}<span class="lbl">كشف حساب</span></a>')
            cap = r.get("cap_account_id")
            if dual and cap and cap != r["account_id"]:
                acts += (f' <a class="btn sm gh" href="'
                         f'{_e(_link(base, "/stmt", acc=cap))}" title="كشف '
                         f'{_e(dual[1])}">{_e(dual[1])}</a>')
        sub = " · ".join(str(x) for x in (r.get("code"), r.get("phone")) if x)
        trs.append(
            f'<tr data-s="{_e(_norm(r))}" data-v="'
            f'{",".join(f"{x:.2f}" for x in vals)}"><td class="r nm"><a href="'
            f'{_e(go)}"><b>{_e(r["name"])}</b></a><small>{_e(sub)}</small></td>'
            + "".join(tds) + f'<td class="acts">{acts}</td></tr>')

    def th(gold, t):
        n = f"الذهب ({u})" if gold else "النقد (ريال)"
        return (f'<th class="n {"cg" if gold else "cc"}">'
                + (f'{_e(t)}<br><small>{n}</small>' if t else n) + '</th>')
    tot = "".join(
        f'<td class="n {"cg" if gold else "cc"}" data-i="{i}">'
        + "{}<small>{}</small></td>".format(
            *(lambda x: (x[0], x[2]))(_amt(sums[i], w, gold)))
        for i, _k, gold, _t in cols)
    sm = d["summary"]
    g_txt, _g, g_st = _amt(sm["total_gold"], w, True)
    c_txt, _c, c_st = _amt(sm["total_cash"], w, False)
    has_gold = any(c[2] for c in cols)
    path = "  ◄  ".join(f"{_e(c)} {_e(n)}" for _i, c, n in d["path"])
    tog = ""
    if d["can_branch"]:
        tog = ('<div class="vtog"><span>الحسابات:</span>'
               f'<a class="chip{"" if branch else " on"}" href="'
               f'{_e(_link(base, "/boxes", **here))}">كل الحسابات</a>'
               f'<a class="chip{" on" if branch else ""}" href="'
               f'{_e(_link(base, "/boxes", **here, br="1"))}">📁 بالفروع</a>'
               '</div>')
    pu = _link(base, f"/doc/balances/{a['id']}", br="1" if branch else None)
    word = "فرع" if branch else "حساب"
    inner = (
        f'<div class="ptitle"><h2>{icon("customers", 22)}{_e(a["name"])}'
        f'<span class="pill">{_e(a["code"])}</span></h2><span class="sp">'
        f'</span><a class="btn gh sm" id="lgb" href="{_e(back)}">⬅ رجوع</a>'
        f'<a class="btn gh sm" href="{_e(_link(base, "/stmt", acc=a["id"]))}" '
        f'title="كل حركات هذا الحساب بكل حساباته">{icon("stmt", 15)}كشف مجمّع'
        f'</a><a class="btn gold sm" id="lgp" target="_blank" rel="noopener" '
        f'data-u="{_e(pu)}" href="{_e(pu)}">🖨 طباعة</a></div>'
        + (f'<div class="lgp">المسار: {path}</div>' if d["path"] else "")
        + f'<div class="kpis lgk" id="lgk"><div class="kpi"><div class="k">عدد '
        f'{"الفروع" if branch else "الحسابات"}</div><div class="v"><span '
        f'id="lgkn">{len(rows)}</span></div><div class="s" id="lgka"></div>'
        '</div>'
        + (f'<div class="kpi gold kg" id="lgkg"><div class="k">إجمالي الذهب'
           f'</div><div class="v"><b>{g_txt}</b> <small>{u}</small></div>'
           f'<div class="s st">{g_st}</div></div>' if has_gold else "")
        + f'<div class="kpi kc" id="lgkc"><div class="k">إجمالي النقد</div>'
        f'<div class="v"><b>{c_txt}</b> <small>ريال</small></div><div class="s '
        f'st">{c_st}</div></div></div>'
        f'<section class="panel">{tog}<div class="lgf">'
        '<input type="search" id="lgq" placeholder="بحث بالاسم أو الجوال…" '
        'autocomplete="off">'
        '<select id="lgd" title="العرض"><option value="both">الذهب والنقد'
        '</option><option value="gold">الذهب فقط</option><option value="cash">'
        'النقد فقط</option></select>'
        '<select id="lgs" title="الترتيب"><option value="n">الترتيب: '
        f'{"الرقم" if branch else "الاسم"}</option><option value="gd">الذهب: '
        'الأكثر مديناً</option><option value="gu">الذهب: الأكثر دائناً</option>'
        '<option value="cd">النقد: الأكثر مديناً</option><option value="cu">'
        'النقد: الأكثر دائناً</option></select>'
        '<label class="ck"><input type="checkbox" id="lgz">إخفاء الصفرية'
        '</label></div>'
        + (f'<div class="scroll"><table class="tbl lgt" id="lgt"><tr><th>'
           f'{"الفرع" if branch else "الاسم"}</th>'
           + "".join(th(g, t) for _i, _k, g, t in cols) + '<th></th></tr>'
           + "".join(trs) + f'<tr class="tot"><td>الإجمالي</td>{tot}<td></td>'
           '</tr></table></div><div class="empty" id="lgn" style="display:none">'
           f'لا {word} بهذا البحث أو العرض</div>' if rows else
           '<div class="empty">لا حسابات تحت هذا الحساب بعد</div>')
        + '</section>')
    return w.frame(base, "boxes", f"أرصدة — {a['name']}", inner, csrf,
                   css=w._BOX_CSS + _CSS, js=_JS)


# ══════════════════════════ على الجوال والجهاز مطفأ ══════════════════════════

def _stamp(conn, acc_id, key, fp):
    """بصمة الجدول: حركة حساباته وأسماؤها — يُعاد تنزيله إن تغيّر منها شيء
    وحده، لا مع كل قيدٍ في المصنع."""
    from models import entities
    from models.accounts import subtree_ids
    roots = entities._dual_roots(conn, key)[0] \
        if key in entities.DUAL_TYPES else [acc_id]
    ids = sorted({i for r in roots for i in subtree_ids(conn, r)})
    h = hashlib.sha1()
    if ids:
        q = ",".join("?" * len(ids))
        for r in conn.execute(
                "SELECT a.id, a.code, a.name, a.parent_id, a.is_active,"
                " (SELECT GROUP_CONCAT(e.name||'|'||COALESCE(e.phone,'')||'|'"
                "||e.is_deleted) FROM entities e WHERE e.account_id=a.id) e"
                f" FROM accounts a WHERE a.id IN ({q}) ORDER BY a.id", ids):
            h.update(repr((tuple(r), fp.get(r["id"], ""))).encode("utf-8"))
    return "l" + h.hexdigest()[:14]


def offline_urls(conn, base, boxes, fp, ok):
    """[{"u","f","r"}] — جداول حسابات الأقسام وفروعها وورقة طباعتها."""
    from models import entities
    _link = _mweb()._link
    out, seen = [], set()
    day = _mweb()._today().isoformat()       # الورقة تحمل تاريخ يومها

    def add(url, f):
        if url not in seen and len(out) < 3 * GROUPS_OFFLINE:
            seen.add(url)
            out.append({"u": url, "f": f, "r": 60})
    for b in boxes:
        for code in b.get("codes") or []:
            key = opens(conn, code)
            a = account(conn, code) if key else None
            if a is None or (_lock_of(conn, a["id"]) and not ok("customers")):
                continue
            f = _stamp(conn, a["id"], key, fp)
            add(_link(base, "/boxes", b=b.get("id"), l=a["code"]), f)
            add(_link(base, f"/doc/balances/{a['id']}"), f"{f}.{day}")
            root = entities.ledger_root(conn, key)
            subs = conn.execute(
                "SELECT p.id, p.code FROM accounts p WHERE p.parent_id=? AND"
                " EXISTS (SELECT 1 FROM accounts k WHERE k.parent_id=p.id)"
                " ORDER BY p.code", (root,)).fetchall() if root else []
            if not subs:
                continue
            add(_link(base, "/boxes", b=b.get("id"), l=a["code"], br="1"), f)
            for s in subs:
                add(_link(base, "/boxes", b=b.get("id"), l=s["code"],
                          up=a["code"]), f)
    return out
