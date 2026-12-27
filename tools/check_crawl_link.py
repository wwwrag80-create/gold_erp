# -*- coding: utf-8 -*-
"""رابط المدير كله (5.12.115): كل صفحةٍ وكل خيارٍ وكل مستندٍ — بلا خطأ.

    python3 tools/check_crawl_link.py [--no-browser] [--say]

دفترٌ فيه كل نوعٍ من العمليات (`full_seed`)، ثم يُفتح الرابط من رئيسيته
ويُتبع كل رابطٍ فيه وكل خيارٍ في كل قائمة (الفترات · الفرز · الأنواع ·
الأقسام) وكل صفحة عرضٍ أو تعديل. ويُفحص في كل صفحة: ردُّها 200، ولا خطأ
مسجَّلاً، ولا «None» ولا «nan» ولا قالبٌ لم يُملأ، ولا اسمٌ بأوسمةٍ يصل
الصفحة بلا ترميز، ولا يتغيّر الدفتر بالعرض. ثم متصفّحٌ حقيقي بعرض جوال:
لا خطأ في الصفحة ولا تمدّد عن الشاشة.
"""
import argparse
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, deque
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

ap = argparse.ArgumentParser()
ap.add_argument("--no-browser", action="store_true")
ap.add_argument("--say", action="store_true")
ap.add_argument("--max", type=int, default=2600)
A = ap.parse_args()
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="crawl_link_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import full_seed  # noqa: E402
from database.database import db  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from models.entities import add_entity  # noqa: E402
from models import vouchers  # noqa: E402
from services import health, manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402

BAD, LOG = [], []
_le = health.log_error


def _log(where, e=None, *a, **k):
    LOG.append(f"{where}: {type(e).__name__}: {e}")
    return _le(where, e, *a, **k)


health.log_error = _log
EVIL = 'محل "وسم" <b>ق</b>'
with db() as c:
    ids = full_seed.seed(c)
    x = add_entity(c, EVIL, "customer", username="t", phone="0500000009")
    vouchers.create_voucher(c, "receipt", "2026-01-02", "t", entity_id=x,
                            rows=[{"kind": "cash", "amount": 5}],
                            notes="بيان <b>ق</b>")
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
    mweb.set_ops_enabled(c, True)
im = QtGui.QImage(64, 64, QtGui.QImage.Format_RGB32)
im.fill(QtGui.QColor(200, 160, 60))
im.save(str(mc.images_dir() / "M1.png"), "PNG")
BASE = f"/{mw.PREFIX}/{TOK}"


def books():
    with db(readonly=True) as c_:
        return [tuple(c_.execute(q).fetchone()) for q in (
            "SELECT COUNT(*), COALESCE(SUM(is_deleted),0) FROM"
            " journal_entries",
            "SELECT COUNT(*), ROUND(SUM(gold_debit),3), ROUND(SUM(gold_credit)"
            ",3), ROUND(SUM(cash_debit),2) FROM journal_lines",
            "SELECT COUNT(*), ROUND(SUM(registered_weight),3) FROM"
            " work_orders WHERE is_deleted=0")]


def shape(u):
    """شكل الرابط: مساره بلا أرقام، ومعاملاته التي ليست رقماً ولا تاريخاً."""
    s = urlsplit(u)
    p = re.sub(r"/\d+(?=/|$)", "/#", s.path[len(BASE):])
    p = re.sub(r"^/(img|font)/.*", r"/\1/#", p)
    q = []
    for k, v in sorted(parse_qsl(s.query)):
        q.append(k if re.fullmatch(r"[\d.\-/]*", v) or len(v) > 14
                 else f"{k}={v}")
    return p + ("?" + "&".join(q) if q else "")


seen, tally, todo = set(), Counter(), deque()
SKIP = re.compile(r"/(logout|bye|ver|offline|push|login|sw\.js|shortcut|"
                  r"ios\.mobileconfig)")


def want(u, src, force=False):
    u = html.unescape(u).split("#")[0]
    if u.startswith("?"):
        u = src.split("?")[0] + u
    if not (u == BASE or u.startswith((BASE + "/", BASE + "?"))) \
            or SKIP.match(u[len(BASE):]) or "'" in u or "+" in u[-2:]:
        return
    k = shape(u)
    if u in seen or (not force and tally[k] >= (2 if "=" in k else 4)):
        return
    seen.add(u)
    tally[k] += 1
    todo.append((u, src))


def forms(h, src):
    """كل خيارٍ في كل قائمةٍ من نماذج العرض (GET) يُجرَّب."""
    for m in re.finditer(r"<form\b([^>]*)>(.*?)</form>", h, re.S):
        at, body = m.groups()
        if re.search(r'method="?post', at, re.I):
            continue
        a = re.search(r'action="([^"]*)"', at)
        act = html.unescape(a.group(1)) if a and a.group(1) else \
            src.split("?")[0]
        base, free = {}, []
        for i in re.finditer(r"<input\b[^>]*>", body):
            n = re.search(r'\bname="([^"]+)"', i[0])
            v = re.search(r'\bvalue="([^"]*)"', i[0])
            if n and not re.search(r'type="?(checkbox|radio)', i[0]):
                base[n[1]] = html.unescape(v[1]) if v else ""
                if not re.search(r'type="?(hidden|date|month|number)', i[0]):
                    free.append(n[1])
        sel = {}
        for s in re.finditer(r"<select\b([^>]*)>(.*?)</select>", body, re.S):
            n = re.search(r'\bname="([^"]+)"', s[1])
            if n:
                ops = [html.unescape(o) for o in re.findall(
                    r'<option\b[^>]*?value="([^"]*)"', s[2])]
                sel[n[1]] = ops
                cur = re.search(r'value="([^"]*)"[^>]*\bselected', s[2])
                base[n[1]] = html.unescape(cur[1]) if cur else (
                    ops[0] if ops else "")
        for n, ops in sel.items():
            for o in ops[:40]:
                want(act + "?" + urlencode({**base, n: o}), src)
        for n in free:                   # خانة بحثٍ كُتب فيها وسم
            want(act + "?" + urlencode({**base, n: '"><b>ق</b>'}), src)
        want(act + "?" + urlencode(base), src)


def bad(u, why, src=""):
    BAD.append((unquote(u[len(BASE):]) or "/", why))
    print(f"  ✘ {unquote(u[len(BASE):]) or '/'} — {why}"
          + (f"   (من {unquote(src[len(BASE):]) or '/'})" if src else ""))


TEXT = re.compile(r"Traceback|>\s*None\s*<|>\s*nan\s*<|\bundefined\s*<"
                  r"|تعذّر عرض المستند|خطأٌ في البرنامج")
t0 = time.time()
b0 = books()
pages = {}
want(BASE, "")
for p in ("/icon.png", "/manifest.webmanifest", "/imgver"):
    want(BASE + p, "")
with db(readonly=True) as c:             # مستند كل حركةٍ كما يربطه كشف الحساب
    ALL = c.execute("SELECT source_table, source_id, id FROM journal_entries"
                    " WHERE is_deleted=0").fetchall()
for src_, sid_, eid_ in ALL:
    want(mweb._doc_href(BASE, src_, sid_, eid_) or "", "", force=True)
while todo and len(seen) <= A.max:
    u, src = todo.popleft()
    s = urlsplit(u)
    n0 = len(LOG)
    try:
        r = mw.handle("GET", [unquote(p) for p in s.path.split("/")[2:]],
                      dict(parse_qsl(s.query, keep_blank_values=True)), {},
                      None)
    except Exception as e:                           # noqa: BLE001
        import traceback
        fr = traceback.extract_tb(e.__traceback__)[-1]
        bad(u, f"{type(e).__name__}: {e} @ {os.path.basename(fr.filename)}:"
               f"{fr.lineno}", src)
        continue
    if LOG[n0:]:
        bad(u, "سُجّل خطأ: " + LOG[n0][:200], src)
    if r["code"] in (302, 303):
        want((r.get("headers") or {}).get("Location", ""), u)
        continue
    if r["code"] != 200:
        bad(u, f"الردّ {r['code']}", src)
        continue
    ct = str(r.get("ctype", "text/html"))
    if not ct.startswith("text/html"):
        continue
    h = r["body"].decode("utf-8", "replace") if isinstance(
        r["body"], bytes) else r["body"]
    txt = re.sub(r"<(script|style)\b.*?</\1>", "", h, flags=re.S)
    m = TEXT.search(txt)
    if m:
        bad(u, f"في الصفحة «{txt[max(0, m.start() - 40):m.end() + 30]}»"
            .replace("\n", " "), src)
    if "<b>ق</b>" in h:
        bad(u, "اسمٌ بأوسمةٍ وصل الصفحة بلا ترميز", src)
    for a in re.findall(r'(?:href|data-u|data-href)="([^"]+)"', h):
        want(a, u)
    for a in re.findall(r"""location(?:\.href)?\s*=\s*['"]([^'"]+)['"]""", h):
        want(a, u)
    forms(txt, u)
    pages.setdefault(shape(u), u)
if books() != b0:
    BAD.append(("الدفتر", "تغيّر بالعرض"))
    print("  ✘ الدفتر تغيّر بمجرد العرض", b0, books())
if ids["skipped"]:
    print("  · لم يُنشأ في البذرة:", ids["skipped"])
print(f"── {len(seen)} رابطاً · {len(tally)} شكلاً · {len(pages)} صفحة ·"
      f" {len(ALL)} قيداً · {time.time() - t0:.0f}ث")
if A.say:
    for k, v in sorted(tally.items()):
        print("   ", v, unquote(k))

# ══ متصفّحٌ حقيقي بعرض جوال ══
JS = r"""
const { chromium, devices } = require('playwright'); const fs = require('fs');
(async () => {
  const J = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const b = await chromium.launch(); const todo = J.urls.slice(); const out = [];
  const one = async () => {
    const ctx = await b.newContext({ ...devices['Pixel 7'], deviceScaleFactor: 1, serviceWorkers: 'block' });
    const p = await ctx.newPage(); let cur = '';
    p.on('pageerror', e => out.push([cur, 'خطأ في الصفحة: ' + String(e).slice(0, 200)]));
    p.on('dialog', d => d.accept().catch(() => {}));
    while (todo.length) {
      cur = todo.shift();
      try {
        await p.goto(J.origin + cur, { waitUntil: 'load', timeout: 20000 });
        await p.waitForTimeout(60);
        const o = await p.evaluate(() => { let m = 0; for (const x of [-9999, 9999]) { scrollTo(x, 0); m = Math.max(m, Math.abs(scrollX)); } scrollTo(0, 0); return m; });
        if (o > 2) out.push([cur, 'تتمدّد عن شاشة الجوال ' + o + ' بكسل']);
      } catch (e) { out.push([cur, 'لم تُفتح: ' + String(e).slice(0, 160)]); }
    }
    await ctx.close();
  };
  await Promise.all([one(), one(), one()]);
  await b.close(); fs.writeFileSync(process.argv[3], JSON.stringify(out));
})();
"""
if not A.no_browser:
    from services import photo_server
    mw.register()
    srv = photo_server._bind(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = pathlib.Path(T)
    (d / "j.json").write_text(json.dumps({
        "origin": f"http://localhost:{srv.server_address[1]}",
        "urls": list(pages.values())}), encoding="utf-8")
    (d / "c.cjs").write_text(JS, encoding="utf-8")
    t1 = time.time()
    try:
        p = subprocess.run(["node", str(d / "c.cjs"), str(d / "j.json"),
                            str(d / "o.json")], capture_output=True,
                           text=True, timeout=300, cwd=str(ROOT))
        if (d / "o.json").exists():
            for u, why in json.loads((d / "o.json").read_text("utf-8")):
                bad(u, why)
            print(f"── المتصفّح: {len(pages)} صفحة · {time.time() - t1:.0f}ث")
        elif "Cannot find module 'playwright'" in p.stderr:
            print("  · المتصفّح غير مثبّت على هذا الجهاز — تُجووز فحصه")
        else:
            BAD.append(("المتصفّح", p.stderr[-300:]))
            print("  ✘ المتصفّح:", p.stderr[-600:])
    except FileNotFoundError:
        print("  · node غير مثبّت على هذا الجهاز — تُجووز فحص المتصفّح")
print("✔ رابط المدير سليم" if not BAD else f"✘ {len(BAD)} خللاً")
sys.stdout.flush()
os._exit(1 if BAD else 0)
