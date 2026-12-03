"""كسور الأرصدة (5.11.18).

    python3 tools/check_fractions.py

* قيدٌ فرقُ طرفيه كسرُ تقريب يُوازَن تماماً بسطرٍ إلى «فروقات التقريب» —
  فلا يبقى فرقٌ بلا حساب (كانت الأرصدة تزيد أو تنقص 0.01–0.03).
* «تصفير الكسور» يصفّر الكسر المخزَّن نفسه (لا المعروض) فيصير الرصيد صفراً
  بكل منازله — ولا يمسّ رصيداً حقيقياً.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="fractions_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import entities, fractions  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import gold_math  # noqa: E402
from services.accounting_engine import account_balance, post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def exact(conn):
    r = conn.execute("SELECT SUM(CAST(ROUND(gold_debit*1000) AS INTEGER)) gd,"
                     " SUM(CAST(ROUND(gold_credit*1000) AS INTEGER)) gc,"
                     " SUM(CAST(ROUND(cash_debit*100) AS INTEGER)) cd,"
                     " SUM(CAST(ROUND(cash_credit*100) AS INTEGER)) cc"
                     " FROM journal_lines l JOIN journal_entries e ON"
                     " e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    return (r["gd"] or 0) - (r["gc"] or 0), (r["cd"] or 0) - (r["cc"] or 0)


with db() as c:
    A = entities.add_entity(c, "عميل الكسور", "customer", username="t")
    aA = entities.get_entity(c, A)["account_id"]
    box, wip = acc_id(c, "1400"), acc_id(c, "1100")
    rnd = fractions.rounding_account(c)
    check("حساب «فروقات التقريب» موجود", rnd is not None)
    # مدين 100.00 ودائن 99.99 (كسر تقريب ضمن السماحية) — وذهبٌ 10.000/9.993
    e1 = post_entry(c, D, "كسر", [
        {"account_id": aA, "cash_debit": 100.00, "gold_debit": 10.0},
        {"account_id": box, "cash_credit": 99.99},
        {"account_id": wip, "gold_credit": 9.993}], username="t")
    n = c.execute("SELECT COUNT(*) FROM journal_lines WHERE entry_id=? AND"
                  " account_id=?", (e1, rnd)).fetchone()[0]
    check("قيدٌ فرقُ طرفيه كسر: يتزن تماماً بسطرٍ إلى «فروقات التقريب»",
          n == 1 and exact(c) == (0, 0), (n, exact(c)))
    check("والفرق في حسابه لا ضائع", account_balance(c, rnd) == (-0.007, -0.01),
          account_balance(c, rnd))

with db() as c:
    # الخصم بعيار 21: 0.01 تُخزَّن 0.012 — كان الرصيد لا يصير صفراً
    post_entry(c, D, "رصيد صغير", [
        {"account_id": aA, "gold_credit": 10.0 - 0.006, "cash_credit": 100.00 - 0.01},
        {"account_id": wip, "gold_debit": 10.0 - 0.006},
        {"account_id": box, "cash_debit": 100.00 - 0.01}], username="t")
    g, cash = account_balance(c, aA)
    shown = gold_math.from_base_karat(g, 21)
    check("الحالة كما وصفها المستخدم: رصيدٌ صغير يظهر 0.01 بعيار 21",
          abs(round(shown, 2)) == 0.01 and cash == 0.01, (g, shown, cash))
    disc = gold_math.to_base_karat(0.01, 21)
    check("وخصم 0.01 بعيار 21 لا يصفّره (يُخزَّن بكسرٍ آخر)", round(g - disc, 3) != 0,
          (g, disc))
    r = fractions.zero_account(c, aA, "t")
    check("«تصفير الكسور»: الرصيد صفرٌ تماماً بكل منازله (ذهباً ونقداً)",
          account_balance(c, aA) == (0.0, 0.0) and r["gold"] == g, (account_balance(c, aA), r))
    check("والقيود كلها متزنة بالمنزلة الأخيرة", exact(c) == (0, 0), exact(c))
    B = entities.add_entity(c, "عميل برصيدٍ حقيقي", "customer", username="t")
    aB = entities.get_entity(c, B)["account_id"]
    post_entry(c, D, "رصيد", [
        {"account_id": aB, "gold_debit": 5.0, "cash_debit": 350},
        {"account_id": wip, "gold_credit": 5.0},
        {"account_id": box, "cash_credit": 350}], username="t")
    check("ولا يمسّ رصيداً حقيقياً (5 جم · 350 ريال)",
          fractions.zero_account(c, aB, "t") is None
          and account_balance(c, aB) == (5.0, 350.0))
    done = fractions.zero_many(c, [aA, aB], "t")
    check("التصفير الجماعي يتخطّى ما لا كسر فيه", done == [])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
