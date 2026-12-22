"""عمر الطقم من آخر حركةٍ له — محاكاةٌ عشوائية لثلاث سنوات (5.12.89).

    python3 tools/check_ages_random.py [بذرة]

قاعدة صاحب النظام: «عمره يبدأ يُحتسب من آخر تحديثٍ له، سواء كان برّا أو داخل
— لا يُحسب عمرٌ قديم وهو دخل وخرج ودخل وخرج»، و«كل رقم تشغيلٍ يُحفظ موديله
بين كل السنوات».

مئات العمليات بترتيبٍ عشوائي: توريد · بيعٌ كامل · بيعٌ على جزءين · مرتجع ·
حذف فاتورة · عكسها · رصيدٌ افتتاحي (وخانة موديله فارغة أحياناً) · مرتجعُ ما
بِيع في سنةٍ سابقة · رقمٌ أُعيد استعماله · إعادة تسمية موديل · حذف طقمٍ
بعد ترحيله (من الخزنة أو من القوائم وهو مباع) · تصحيح رقم التشغيل · حذف سطرٍ
من الرصيد الافتتاحي (يعود كما كان قبل ترحيله). ولكل قطعةٍ
**حسابٌ مستقلّ** في هذا الملف (قاموسٌ بسيط لا يعرف جداول البرنامج)، ثم
يُقارَن بما تعرضه الشاشات: عمر كل رقم ومكانه وصاحبه وموديله وعدد كل موديل.
"""
import datetime
import os
import pathlib
import random
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="ages_random_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import doc_delete, inventory as inv, invoices  # noqa: E402
from models import model_orders, model_profit as mp  # noqa: E402
from models import models_catalog as mc, opening_stock as ops  # noqa: E402
from models import reversal, stock_aging as sa  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 20261222
rnd = random.Random(SEED)
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-R-7777")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year - 2
MODELS = ["A1", "B2", "C-3", "خاتم 5", "D"]
canon = mc.canon_model


class Piece:
    """القطعة كما يعرفها صاحب المصنع: أين هي، ومنذ متى، وما موديلها."""

    def __init__(self, no, model, day, weight):
        self.no, self.model, self.weight = no, model, weight
        self.where, self.since, self.who = "in", day, None
        self.log = [("supply", day)]
        self.year = None                 # السنة التي لها سجلٌّ فيها
        self.touched = False             # عليه فاتورةٌ (أو عكسها) هذه السنة
        self.left = weight
        self.undo = []                   # [(المستند، الحالة قبله)]
        self.before = None               # قبل ترحيله لهذه السنة: (سنة، حالة)

    def state(self):
        return (self.where, self.since, self.who, self.left, list(self.log))

    def back(self, st):
        (self.where, self.since, self.who, self.left, log) = st
        self.log = list(log)


world, retired = {}, []                  # القائمة بالرقم · وما أُعيد رقمه
rename = {}
people, seq = {}, [1000]


def entry_of(c, inv_id):
    return c.execute("SELECT entry_id FROM invoices WHERE id=?",
                     (inv_id,)).fetchone()[0]


def wid(c, no):
    return inv.get_wo_by_no(c, no)["id"]


def spell(m):
    return rnd.choice([m, m.lower(), f" {m} "])


def supply(c, day, year, no=None):
    if no is None:
        seq[0] += 1
        no = str(seq[0])
    m, w = rnd.choice(MODELS), rnd.randint(5, 60)
    inv.create_work_orders_batch(c, [{
        "wo_no": no, "model_no": spell(rename.get(m, m)), "gold": w,
        "small_stones": 0,
        "big_stones": 0, "wage_per_gram": 5}], day, "t")
    if no in world:
        retired.append(world[no])
    p = world[no] = Piece(no, m, day, w)
    p.year = year


def sell(c, p, day, part=False):
    p.touched = True
    who = p.who if (part and p.left < p.weight) else rnd.choice(list(people))
    st = p.state()
    w = p.left if not part else max(1, int(p.left // 2))
    kw = {"weight": w} if w < p.left or p.left < p.weight else {}
    r = invoices.create_sale(c, people[who], [dict(
        {"work_order_id": wid(c, p.no)}, **kw)], day, "t", apply_vat=False)
    p.left -= w
    if p.left <= 0:                      # خرج آخره: يبدأ عمره في الخارج
        p.where, p.since, p.who = "out", day, who
        p.log.append(("sale", day))
    else:
        p.who = who
    p.undo.append((r["id"] if isinstance(r, dict) else r, st))


def give_back(c, p, day):
    p.touched = True
    st = p.state()
    r = invoices.create_sale_return(
        c, people[p.who], [{"work_order_id": wid(c, p.no)}], day, "t",
        apply_vat=False)
    p.where, p.since, p.who, p.left = "in", day, None, p.weight
    p.log.append(("return", day))
    p.undo.append((r["id"] if isinstance(r, dict) else r, st))


def undo(p, day):
    """حذف آخر فاتورةٍ للقطعة أو عكسها — كأنها لم تكن."""
    iid, st = p.undo.pop()
    with db() as c:
        e = entry_of(c, iid)
        if rnd.random() < .5:
            reversal.reverse(c, e, "t", day)
            p.undo.clear()               # بعد العكس لا يُحذف ما قبله هنا
            e = None
    if e:
        doc_delete.delete_document(e, "t", "حذف")
    p.back(st)


def opening(c, ps, day, year):
    rows = []
    for p in ps:
        o = ops.prev_row(c, p.no)
        rows.append({"wo_no": p.no,
                     "model_no": o["model_no"] if rnd.random() < .5 else "",
                     "gold": o["gold_weight"], "small_stones": 0,
                     "big_stones": 0, "discount_rate": o["discount_rate"],
                     "wage_per_gram": o["wage_per_gram"]})
    ops.post(c, [], rows, day, "t")
    for p in ps:
        p.before = (p.year, p.state(), p.no)
        if p.where == "out":             # كان برّا ودخل الخزنة: رجع يومها
            p.log.append(("return", day))
            p.where, p.since, p.who = "in", day, None
        p.year, p.undo, p.left = year, [], p.weight
        p.touched = False


def drop(c, p, day):
    """حُذف من الخزنة: لا يعود من سجل السنة السابقة."""
    inv.adjust_or_delete_wo(c, wid(c, p.no), "t", delete=True,
                            adjust_date=day)
    del world[p.no]


def hide(c, p):
    """مباعٌ حُذف من القوائم: يختفي منها كلها."""
    inv.delete_work_order(c, wid(c, p.no), "t")
    del world[p.no]


def renumber(c, p):
    """تصحيح رقم التشغيل: القطعة نفسها بعمرها."""
    seq[0] += 1
    new = str(seq[0])
    inv.rename_work_order(c, wid(c, p.no), new, "t")
    del world[p.no]
    p.no = new
    world[new] = p


def unopen(c, p):
    """حُذف سطره من الرصيد الافتتاحي: يعود كما كان قبل ترحيله."""
    inv.delete_supply_item(c, wid(c, p.no), "t")
    p.year, st, no = p.before
    p.back(st)
    del world[p.no]                      # وبرقمه الذي كان له قبل ترحيله
    p.no = no
    world[no] = p
    p.before, p.undo = None, []


def compare(tag, as_of, year):
    ps = [p for p in list(world.values()) + retired]
    with db(readonly=True) as c:
        R = sa.report(c, as_of)
        P = {canon(r["model"]): r for r in mp.by_stock(c, None, as_of)}
        F = mc.full_catalog(c)
        LL = mc.list_models(c)
        L = {canon(m["model"]): m for m in LL}
        O = {canon(m["model"]): m for m in model_orders.catalog(c)}

    def age(d):
        return (datetime.date.fromisoformat(as_of)
                - datetime.date.fromisoformat(d)).days

    def cm(p):
        return canon(rename.get(p.model, p.model))

    want_in = sorted((p.no, cm(p), age(p.since)) for p in ps
                     if p.where == "in")
    want_out = sorted((p.no, cm(p), age(p.since), p.who) for p in ps
                      if p.where == "out")
    got_in = sorted((x["wo_no"], canon(m["model"]), x["days"])
                    for m in R["in_models"] for x in m["rows"])
    got_out = sorted((x["wo_no"], canon(m["model"]), x["days"], x["holder"])
                     for m in R["out_models"] for x in m["rows"])
    check(f"{tag}: عمر كل رقمٍ في الخزنة من آخر دخولٍ له، وفي موديله"
          f" ({len(want_in)})", got_in == want_in,
          [x for x in zip(want_in, got_in) if x[0] != x[1]][:3])
    check(f"{tag}: وعمر كل رقمٍ في الخارج من آخر خروج، وعند من"
          f" ({len(want_out)})", got_out == want_out,
          [x for x in zip(want_out, got_out) if x[0] != x[1]][:3])
    g_in = sorted((i["wo"], canon(m), i["date"]) for m, g in F.items()
                  for i in g["in_stock"])
    g_out = sorted((i["wo"], canon(m), i["date"], i["holder"])
                   for m, g in F.items() for i in g["sold"])
    check(f"{tag}: والدليل بالأرقام نفسها وتاريخ آخر حركةٍ لكل رقم",
          g_in == sorted((p.no, cm(p), p.since) for p in ps
                         if p.where == "in")
          and g_out == sorted((p.no, cm(p), p.since, p.who) for p in ps
                              if p.where == "out"), (g_in[:2], g_out[:2]))
    exp = {}
    for p in ps:
        r = exp.setdefault(cm(p), [0, 0, 0, 0])
        r[0] += p.where == "in"
        for k, _d in p.log:
            r[{"supply": 1, "return": 2, "sale": 3}[k]] += 1
    got = {k: [r["count"], r["supply"], r["back"], r["out"]]
           for k, r in P.items() if not r["by_weight"] and r["pieces"]}
    check(f"{tag}: والعدد = الوارد + المرتجع − المبيعات لكل موديل",
          got == exp and all(a + b - s == n for n, a, b, s in got.values()),
          (got, exp))
    both = {}
    for p in ps:
        both.setdefault(cm(p), [0, 0])[p.where == "in"] += 1
    check(f"{tag}: والربحية: العدد بلا تكرار = المباع في الخارج + المخزون",
          {k: (r["pieces"], r["outside"], r["count"]) for k, r in P.items()
           if r["pieces"]} == {k: (a + b, a, b) for k, (a, b) in both.items()},
          both)
    check(f"{tag}: والدليل والأعمار والربحية والطلبات بعددٍ واحد",
          all(L[k]["in_count"] == v[0] == O[k]["in_count"]
              for k, v in exp.items()),
          {k: (v[0], L[k]["in_count"], O[k]["in_count"])
           for k, v in exp.items()})
    names = {canon(x) for x in L}
    one = [[m["model"] for m in R["in_models"] + R["out_models"]],
           [r["model"] for r in P.values()], list(F),
           [m["model"] for m in L.values()]]
    check(f"{tag}: وكل موديلٍ باسمٍ واحد في كل الشاشات بلا تكرار",
          len(names) == len(LL) == len(F) and all(
              len({n for ns in one for n in ns if canon(n) == k}) == 1
              for k in exp), one)
    m1 = {canon(m["model"]): (m["count"], m["oldest"], m["newest"])
          for m in R["in_models"]}
    e1 = {}
    for _no, k, d in want_in:
        e1.setdefault(k, []).append(d)
    check(f"{tag}: وأكثر عمرٍ وأقله لكل موديل",
          m1 == {k: (len(v), max(v), min(v)) for k, v in e1.items()}, m1)


def run_year(year, first, steps):
    """`steps` عمليةً موزّعةً على السنة — وكل قطعةٍ لا تُباع إلا ولها سجلٌّ."""
    day = first
    end = datetime.date(year, 12, 20)
    n_ops = {}
    for _i in range(steps):
        day = min(end, day + datetime.timedelta(days=rnd.choice(
            [0, 1, 1, 2, 3])))
        d = day.isoformat()
        here = [p for p in world.values() if p.year == year]
        inn = [p for p in here if p.where == "in"]
        out = [p for p in here if p.where == "out"]
        part = [p for p in inn if p.left < p.weight]
        old = [p for p in world.values() if p.year != year]
        can_undo = [p for p in here if p.undo]
        # ما لا فاتورة قائمة عليه في هذه السنة (يُحذف ويُرقَّم ويُلغى ترحيله)
        still = [p for p in inn if not p.undo and not p.touched]
        fresh = [p for p in still if p.before]
        op = rnd.choices(
            ["supply", "sell", "part", "rest", "back", "undo", "open",
             "stub", "reuse", "drop", "hide", "renumber", "unopen"],
            [5, 8, 2, 2 * bool(part), 8, 3 * bool(can_undo), 3 * bool(old),
             2 * bool(old), 1 * bool(old), 1 * bool(still), .7 * bool(out),
             1.5 * bool(here), 1 * bool(fresh)])[0]
        whole = [p for p in inn if p.left == p.weight]
        if op == "sell" and not whole or op == "part" and not whole or \
                op == "back" and not out:
            op = "supply"
        if op == "stub" and not [p for p in old if p.where == "out"]:
            op = "open"
        if op == "reuse" and not [p for p in old if p.where == "out"]:
            op = "supply"
        n_ops[op] = n_ops.get(op, 0) + 1
        if op == "undo":
            undo(rnd.choice(can_undo), d)
            continue
        with db() as c:
            if op == "supply":
                supply(c, d, year)
            elif op in ("sell", "part"):
                sell(c, rnd.choice(whole), d, part=op == "part")
            elif op == "rest":
                sell(c, rnd.choice(part), d)
            elif op == "back":
                give_back(c, rnd.choice(out), d)
            elif op == "open":
                opening(c, rnd.sample(old, min(len(old), 3)), d, year)
            elif op == "stub":
                p = rnd.choice([p for p in old if p.where == "out"])
                o = ops.prev_row(c, p.no)
                inv.create_return_stub(c, p.no, o["gold_weight"], 0, 0,
                                       o["discount_rate"],
                                       o["wage_per_gram"], "t")
                p.year, p.undo, p.before = year, [], None
                give_back(c, p, d)
            elif op == "drop":
                drop(c, rnd.choice(still), d)
            elif op == "hide":
                hide(c, rnd.choice(out))
            elif op == "renumber":
                renumber(c, rnd.choice(here))
            elif op == "unopen":
                unopen(c, rnd.choice(fresh))
            elif op == "reuse":
                p = rnd.choice([p for p in old if p.where == "out"])
                supply(c, d, year, no=p.no)
    return n_ops


with db() as c0:
    for nm in ("محل النور", "محل الأمل", "مجوهرات السلام"):
        people[nm] = add_entity(c0, nm, "customer", username="t")

print(f"── البذرة {SEED}")
for k in range(3):
    yr = Y + k
    if k:
        year_db.activate(yr - 1) if k > 1 else None
        year_db.start_fresh_year(yr, "t")
        year_db.activate(yr)
        login_flow.bootstrap_tenant_db()
        with db() as c0:
            work_year.set_year(c0, "t", yr)
            for nm in list(people):
                people[nm] = c0.execute("SELECT id FROM entities WHERE name=?",
                                        (nm,)).fetchone()[0]
        compare(f"سنة {yr} قبل أي إدخال", f"{yr}-01-01", yr)
    ops_n = run_year(yr, datetime.date(yr, 1, 1), 130)
    print("   ", yr, ops_n)
    compare(f"سنة {yr} آخرها", f"{yr}-12-31", yr)
    if k:
        with db() as c0:
            c0.execute("DELETE FROM app_settings WHERE key LIKE 'desk_guard%'")
            src = MODELS[k]
            mc.rename_model(c0, src, src + "-جديد", "t")
        rename = {a: (src + "-جديد" if canon(b) == canon(src) else b)
                  for a, b in rename.items()}
        rename[src] = src + "-جديد"
        compare(f"سنة {yr} بعد إعادة تسمية موديل", f"{yr}-12-31", yr)

with db(readonly=True) as c0:
    bare = [r[0] for r in c0.execute(
        "SELECT work_order_no FROM work_orders WHERE is_deleted=0 AND"
        " is_bulk=0 AND COALESCE(TRIM(model_no),'')=''")]
check("ولا رقم تشغيلٍ في السنة الأخيرة فقد موديله", not bare, bare[:5])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
