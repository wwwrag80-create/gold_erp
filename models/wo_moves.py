# -*- coding: utf-8 -*-
"""حركة الطقم المنظّمة (4.75): بيع ← مرتجع ← بيع ← مرتجع …

الطقم المفرد قطعةٌ واحدة: لا يخرج مرتين قبل أن يعود، ولا يعود قبل أن
يخرج. فحركاته **تتناوب** دائماً، وحالته اليوم (في الخزنة أو عند
المندوب) هي نتيجة آخر حلقةٍ في هذه السلسلة.

**الخلل الذي تعالجه**: كانت الحركات تُرتَّب بالتاريخ ثم بمعرّف الفاتورة.
والعمليات التي تُعيد إنشاء فاتورة (نقلها لجهة أخرى · تعديل بنودها ·
عكس نوعها) تمنح الفاتورة معرّفاً جديداً أكبر بتاريخها القديم نفسه —
فتقفز فوق حركات اليوم نفسه التي سبقتها فعلاً: بيعٌ يوم 10 ثم مرتجعٌ
وبيعٌ يوم 11 يُقرأ «بيع · بيع · مرتجع»، ويُحسب الطقم في الخزنة وهو عند
المندوب. وتلك العمليات وحذف الفاتورة كانت تكتب الحالة مباشرةً بلا
نظرٍ إلى ما بعدها.

**المعالجة**:
  · ترتيبٌ واحد لكل الشاشات: بالتاريخ، وحركات اليوم الواحد تُرتَّب بما
    يحفظ التناوب ابتداءً من حالة الطقم قبل ذلك اليوم.
  · الحالة **تُشتقّ** من السلسلة كاملةً بعد كل عملية تمسّ الفواتير
    (`resync`)، لا من آخر معرّف.
  · فحصٌ عند الإقلاع يصحّح ما فسد من قبل ويسجّله في سجل العمليات.

الرقم التجميعي رصيدٌ وزني لا قطعة — خارج هذا كله، وكذلك الطقم الخدمي.
"""
import sqlite3
from itertools import groupby

from services.audit import log_action
from services import numfmt as _nf

SALE, RETURN = "sale", "sale_return"
# تعديل وزن التوريد بعد أن تحرّك الطقم (`wo_weight_edits`): حلقةٌ في
# السلسلة يوم التعديل، لا فاتورة. ما قبلها من حركات يبقى كما كان، وبعدها
# يُعتمد الوزن الجديد: الطقم في الخزنة يزيد باقيه أو ينقص بالفرق، والمباع
# كله لا يتغيّر (فاتورة بيعه قائمة). ووزن البطاقة هو الجديد دائماً، فبداية
# السلسلة = وزن البطاقة − مجموع هذه الفروق.
ADJ = "adj"
IN_STOCK, SOLD = "in_stock", "sold"
LABEL = {IN_STOCK: "في الخزنة", SOLD: "عند المندوب"}

# ══════════════════════════════════════════════════════════════════
#  الوزن (4.82): للطقم وزنه، ويُباع منه جزءٌ ويبقى الباقي في الخزنة
# ------------------------------------------------------------------
#  حالة الطقم زوج أوزان: (في الخزنة، عند الجهات). البيع ينقل وزنه من
#  الأول إلى الثاني والمرتجع يعكسه. فطقمٌ 10 جم بِيع منه العقد 5 جم
#  يبقى في الخزنة 5 جم يُباع لاحقاً، وطقمٌ خرج بوزنه كله لا يُباع.
#
#  **الحركة الكاملة**: بيعٌ لا يبقى بعده ما يُعتدّ به (فرقُ ميزانٍ لا
#  قطعة: أقل من `_slack`) يُخرج الطقم كله — وكذلك المرتجع. وحركات ما
#  قبل 4.82 كانت كلها كاملة، فتبقى سلاسلها كما كانت: بيع ← مرتجع.
#  وحركةٌ بلا وزن (بيانات قديمة) كاملةٌ دائماً.
#
#  والحالة **تُشتقّ** من السلسلة بعد كل عملية (`resync`)، فحذف فاتورة
#  أو تعديلها أو تحويلها أو نقلها يعيد حساب الوزنين من جديد.
# ══════════════════════════════════════════════════════════════════
EPS = 0.001
_NEW = 10 ** 15            # معرّف حركةٍ لم تُحفظ بعد — آخر يومها


def _slack(x):
    """أقل باقٍ يُعتدّ به قطعةً لا فرقَ ميزان: 0.05 جم أو 2% من الوزن."""
    return max(0.05, 0.02 * abs(x))


def _over(x):
    """تجاوزٌ مقبول لوزن الباقي (فرق ميزان): 0.05 جم أو 5%."""
    return max(0.05, 0.05 * abs(x))


def _after(kind):
    return SOLD if kind == SALE else IN_STOCK


def _start(moves):
    """حالة الطقم قبل أول حركة (`moves` مرتّبة بالتاريخ).

    الأصل أن يُولد في الخزنة. ويُولد «مباعاً» إن أُدخل ليُرتجع (طقمٌ عند
    عميل لم تُسجَّل فاتورة خروجه — `create_return_stub`): وعلامته أن
    مرتجعاته أكثر من مبيعاته، أو أن يومه الأول مرتجعٌ بلا بيع.
    """
    moves = [m for m in moves if m["kind"] != ADJ]
    sales = sum(1 for m in moves if m["kind"] == SALE)
    rets = len(moves) - sales
    if rets > sales:
        return SOLD
    if sales > rets or not moves:
        return IN_STOCK
    first = moves[0]["date"]
    return IN_STOCK if any(m["kind"] == SALE for m in moves
                           if m["date"] == first) else SOLD


def _by_date(moves):
    return sorted(moves, key=lambda m: (m["date"] or "", m["id"]))


def _init(moves, start=None, full=None):
    """(في الخزنة، عند الجهات) يوم وُلد الطقم — بوزنه قبل تعديلات توريده
    اللاحقة (`ADJ`)، فتلك تدخل السلسلة في أيامها لا من أولها."""
    st = start or _start(_by_date(moves))
    f = float(full) if full not in (None, "") and float(full) > EPS else 1.0
    adj = sum(_w(m) for m in moves if m["kind"] == ADJ)
    if abs(adj) > EPS and f - adj > EPS:
        f -= adj
    return (f, 0.0) if st == IN_STOCK else (0.0, f)


def _w(m):
    try:
        return float(m.get("w") or 0.0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _valid(state, m):
    """هل تسمح الحالة بهذه الحركة؟ بيعٌ يحتاج وزناً في الخزنة، ومرتجعٌ
    يحتاج وزناً خارجها — وجزءٌ لا يتجاوز ما بقي إلا بفرق ميزان."""
    rem, out = state
    w = _w(m)
    if m["kind"] == ADJ:
        return True
    if m["kind"] == SALE:
        if rem <= EPS:
            return False
        return not (out > EPS and w > rem + _over(rem))
    if out <= EPS:
        return False
    return not (rem > EPS and w > out + _over(out))


def _apply(state, m):
    rem, out = state
    w = _w(m)
    if m["kind"] == ADJ:
        # في الخزنة منه شيء ← يزيد باقيه أو ينقص بالفرق (ولا ينزل عن
        # الصفر). خرج كله ← لا يتغيّر: حركة المباع لا تُمسّ
        if rem > EPS:
            return (max(rem + w, 0.0), out)
        return state
    if not _valid(state, m):
        # حركةٌ لا تسمح بها حالتها (بقيت بعد حذف سابقتها مثلاً): تُطبَّق
        # على ما هو موجودٌ فعلاً فلا تخلق وزناً من عدم — بيعٌ ولا شيء في
        # الخزنة لا يُخرج شيئاً، ومرتجعٌ ولا شيء خارجها لا يُدخل شيئاً
        if m["kind"] == SALE:
            return (0.0, out + max(rem, 0.0))
        return (rem + max(out, 0.0), 0.0)
    if m["kind"] == SALE:
        if w <= EPS:
            w = rem                      # حركةٌ بلا وزن: كاملة
        if rem - w <= _slack(rem):       # لا يبقى ما يُعتدّ به: كاملة
            return (0.0, out + w)
        return (rem - w, out + w)
    if w <= EPS:
        w = out
    if out - w <= _slack(out):
        return (rem + w, 0.0)
    return (rem + w, out - w)


def _state_of(st):
    return IN_STOCK if st[0] > EPS else SOLD


def order(moves, start=None, full=None):
    """الحركات بترتيبها الحقيقي: بالتاريخ، وفي اليوم الواحد ما تسمح به
    الحالة أولاً (بيعٌ ما دام في الخزنة وزن · مرتجعٌ ما دام خارجها وزن)،
    وبين الجائز يُقدَّم الأقدم إصداراً. وإن لم يجز شيء (بيانات شاذة)
    أُخذ الأقدم كما هو — فلا تضيع حركة.

    `moves`: [{"id", "kind", "date", "w"?, "c"?}] بأي ترتيب.

    وتعديل الوزن (`ADJ`) في يومه يقع بين ما سُجّل قبله وما سُجّل بعده
    (`c` وقت التسجيل): فبيعٌ بعد التعديل في اليوم نفسه يأخذ الوزن الجديد،
    ومرتجعٌ قبله في يومه يسبقه."""
    if numeric():
        # 5.12.100: الخزنة بالأرقام — الحركات بترتيب تسجيلها في يومها كما
        # جرت، لا بما «تسمح به الحالة» (فشراءٌ بعد بيعين يبقى بعدهما)
        return sorted(moves, key=lambda m: (m["date"] or "", _c(m),
                                            m["id"] > 0, abs(m["id"])))
    eff = _edit_days(moves)

    def on(m):
        return eff.get(m["id"]) or m["date"] or ""
    # `abs`: معرّف التعديل سالب — وتعديلان في يومٍ واحد يبقى أولهما أولاً
    moves = sorted(moves, key=lambda m: (on(m), m["id"] > 0, abs(m["id"])))
    state = _init(moves, start, full)
    out = []
    for _d, day in groupby(moves, key=on):
        left = list(day)
        while left:
            ok = _ready(left)
            pick = next((m for m in ok if _valid(state, m)), ok[0])
            left.remove(pick)
            out.append(pick)
            state = _apply(state, pick)
    return out


def _edit_days(moves):
    """{معرّف التعديل: يومه في السلسلة} — 5.12.115.

    التعديل يقع **بين ما سُجّل قبله وما سُجّل بعده** لا بتاريخه وحده. طقمٌ
    بِيع ثم صُحّح وزن توريده اليوم، ثم سُجّل مرتجعه بتاريخ الأسبوع الماضي:
    كان المرتجع يسبق التعديل بالتاريخ فيُحسب الطقم «في الخزنة» يوم التعديل
    ويُزاد وزنه بفرقٍ ليس في الحساب — فيرفض الحارس المرتجع (وبيعَه بتاريخٍ
    سابق كذلك) بلا سببٍ يفهمه المستخدم. الآن يُقدَّم التعديل إلى يوم أول
    حركةٍ سُجّلت بعده، ولا يسبق يومَ آخر حركةٍ سُجّلت قبله."""
    adj = [m for m in moves if m["kind"] == ADJ]
    if not adj:
        return {}
    real = [m for m in moves if m["kind"] != ADJ]
    out, last = {}, ""
    for a in sorted(adj, key=lambda m: -m["id"]):
        d = str(a["date"] or "")
        later = [str(m["date"] or "") for m in real if _since(m, a)
                 and (m.get("c") or m["id"] == _NEW)]
        if later:
            floor = max((str(m["date"] or "") for m in real
                         if not _since(m, a)), default="")
            d = max(min([d] + later), floor)
        out[a["id"]] = last = max(d, last)
    return out


def _since(m, a):
    """هل سُجّلت الحركة `m` بعد تعديل الوزن `a`؟ في الثانية نفسها يفصل
    بينهما آخرُ فاتورةٍ كانت قائمةً عند التعديل (`after`) — وبلا ذلك
    (تعديلاتٌ أقدم) يسبق التعديلُ الفاتورة."""
    cm, ca = _c(m), _c(a)
    if cm == ca and a.get("after") is not None:
        return (m.get("seat") or m["id"]) > a["after"]
    return cm >= ca


def _c(m):
    # حركةٌ بلا وقت تسجيل (الجديدة التي تُفحص قبل حفظها) آخرُ يومها
    return str(m.get("c") or "9999")


def _ready(left):
    """حركات اليوم التي يجوز أن تأتي الآن: الفاتورة بعد تعديلات الوزن
    المسجّلة قبلها، والتعديل بعد الفواتير المسجّلة قبله. وفي الثانية
    نفسها يسبق التعديلُ الفاتورة (الوقت بالثانية: لا يُعرف أيهما أول، وما
    يُكتب بعد تعديلٍ مباشرةً هو الأغلب)."""
    adj = [m for m in left if m["kind"] == ADJ]
    if not adj:
        return left
    real = [m for m in left if m["kind"] != ADJ]
    ok = [m for m in real if not any(_since(m, a) for a in adj)]
    ok += [a for a in adj if a["id"] == max(x["id"] for x in adj)
           and not any(not _since(m, a) for m in real)]
    return ok or left


def replay(moves, start=None, full=None):
    """(في الخزنة، عند الجهات، [الحركات الكاسرة]) بعد السلسلة كلها."""
    if not any(m["kind"] != ADJ for m in moves):
        # حُذفت فواتيره كلها: وزن بطاقته هو وزنه — تعديلاته صارت من أوله
        return _init([], start, full) + ([],)
    seq = order(moves, start, full)
    state = _init(moves, start, full)
    bad = []
    for m in seq:
        if not _valid(state, m):
            bad.append(m)
        state = _apply(state, m)
    return state[0], state[1], bad


def trail(moves, start=None, full=None):
    """[(الحركة، في الخزنة بعدها، عند الجهات بعدها)] بترتيب السلسلة —
    لعرض حركة الطقم سطراً سطراً بما بقي منه بعد كلٍّ."""
    seq = order(moves, start, full)
    state = _init(moves, start, full)
    out = []
    for m in seq:
        state = _apply(state, m)
        out.append((m, round(max(state[0], 0.0), 3),
                    round(max(state[1], 0.0), 3)))
    return out


def final_state(moves, start=None, full=None):
    """حالة الطقم بعد سلسلته — `None` لطقمٍ بلا حركة (تبقى كما هي)."""
    if not moves:
        return None
    rem, _out, _bad = replay(moves, start, full)
    return IN_STOCK if rem > EPS else SOLD


def numeric():
    """5.12.100 — «محلات» و«عميل»: الخزنة **بالأرقام وحدها**.

    طلب صاحب النظام: «حارس الحسابات في نوع حساب محل أو عميل لا يكون شغّالاً
    … ابغى عادي أدخل وأخرج بشكلٍ رقمي فقط — سواء كان عندي الرقم أو لا يوجد،
    أشتري وأبيع». فالباركود اسمٌ يتذكّر آخر وزنٍ له، ولا تُشترط حالته:
    يُباع ولو لم يكن في الخزنة (فتصير سالبة)، ويُشترى ولو كان فيها، وحسابها
    يتأثّر بالوزن الداخل والخارج وحده. والمصنع كما هو."""
    try:
        from services import plan as _plan
        return bool(_plan.free_sets())
    except Exception:                            # noqa: BLE001
        return False


def violations(moves, start=None, full=None):
    """الحركات التي لا تسمح بها حالتها في السلسلة المنظّمة — بأعيانها:
    بيعٌ ولا وزن في الخزنة، أو مرتجعٌ ولا وزن خارجها، أو جزءٌ أكبر مما
    بقي. والخزنة بالأرقام (`numeric`) لا كسر فيها."""
    if numeric():
        return []
    return replay(moves, start, full)[2]


# علامة الطقم المُدخَل ليُرتجع (`inventory.create_return_stub`)
STUB_NOTE = "أُدخل عبر مرتجع"
# 5.12.133: وطقمٌ جديد دخل بفاتورة مشتريات — بطاقته من سطر الفاتورة نفسه
BUY_NOTE = "أُدخل بفاتورة مشتريات"
STUB_NOTES = (STUB_NOTE, BUY_NOTE)
# بطاقةٌ طُويت مع مستندها — تعود إن استُعيد (`inventory.retire_weight_stubs`)
RETIRED_NOTE = " · طُويت مع مستندها"


def birth(wo):
    """حالة الطقم يوم وُلد: المُورَّد (له قيد توريد) في الخزنة يقيناً،
    والمُدخَل ليُرتجع خارجها يقيناً (4.85). وما سواهما (بياناتٌ قديمة)
    يُستدلّ عليه من حركته."""
    try:
        if wo["entry_id"]:
            return IN_STOCK
        if is_stub(wo):
            return SOLD
    except (KeyError, IndexError, TypeError):
        pass
    return None


def is_stub(wo):
    """بطاقةٌ وُلدت من سطر فاتورةٍ داخلة (مرتجعٌ أو شراء) بلا توريد."""
    try:
        if wo["entry_id"]:
            return False
        note = str(wo["notes"] or "")
    except (KeyError, IndexError, TypeError):
        return False
    return any(n in note for n in STUB_NOTES)


def opens_with(conn, wo, invoice_id=None):
    """5.12.133: هل بدأ الطقم حياته بهذه الفاتورة؟ (`None`: لا حركة له بعد)

    بطاقة الطقم الجديد تُنشأ بوزن سطره عند إضافته؛ فإن صُحِّح الوزن قبل
    الترحيل أو بعده فالصحيح وزن الفاتورة التي أدخلته، لا ما كُتب أولاً —
    كان الفرق يبقى «خارجاً عند الجهات» وهو لم يوجد قط."""
    if not is_stub(wo) or wo["is_bulk"]:
        return False
    mv = moves_of(conn, wo["id"])
    if any(m["kind"] == ADJ for m in mv):
        return False                 # عُدّل وزن بطاقته صراحةً: يبقى كما عُدّل
    if not mv:
        return True
    return (invoice_id is not None
            and _by_date(mv)[0]["id"] == int(invoice_id))


def _born(wo, moves):
    """حالة الميلاد **من الحركات القائمة** — تُثبَّت قبل فحص حركةٍ جديدة.

    الخلل الذي تعالجه (4.85): كان الاستدلال يُعاد بعد إضافة الحركة
    المفحوصة نفسها. فطقمٌ أُدخل بمرتجع (مرتجعاته أكثر ⇒ وُلد خارجها)
    تُضاف له حركة بيع فيتساوى العددان وينقلب ميلاده «في الخزنة» —
    فيصير مرتجعه الأول كاسراً ويُرفض بيعه وباقيه في الخزنة بوزنه كله:
    «الباقي 37.200 جم فقط، والمكتوب 37.200 جم»."""
    b = birth(wo)
    if b:
        return b
    if moves:
        return _start(_by_date(moves))
    try:
        return wo["status"] or IN_STOCK
    except (KeyError, IndexError, TypeError):
        return IN_STOCK


def _full(wo):
    try:
        return float(wo["registered_weight"] or 0.0)
    except (KeyError, IndexError, TypeError):
        return None


def _wo(conn, wo_id):
    return conn.execute("SELECT * FROM work_orders WHERE id=?",
                        (int(wo_id),)).fetchone()


def state(conn, wo):
    """{"rem": في الخزنة، "out": عند الجهات، "full": وزن البطاقة} الآن."""
    full = _full(wo) or 0.0
    mv = moves_of(conn, wo["id"])
    if not mv:
        st = IN_STOCK if wo["entry_id"] else wo["status"]
        rem, out = _init([], st, full)
        return {"rem": round(rem, 3), "out": round(out, 3), "full": full}
    rem, out, _bad = replay(mv, birth(wo), full)
    return {"rem": round(max(rem, 0.0), 3), "out": round(max(out, 0.0), 3),
            "full": full}


def default_weight(conn, wo, kind):
    """الوزن الذي يُقترح للسطر: الباقي في الخزنة للبيع، والخارج للمرتجع —
    وزن البطاقة إن لم يكن شيء (الرقم التجميعي وزنه ما يُكتب)."""
    try:
        if wo["is_bulk"]:
            return float(wo["registered_weight"] or 0.0)
    except (KeyError, IndexError):
        pass
    s = state(conn, wo)
    v = s["rem"] if kind == SALE else s["out"]
    return v if v > EPS else s["full"]


def can_add(conn, wo, kind, date, weight=None):
    """هل تستقيم السلسلة إن أُضيفت هذه الحركة بهذا التاريخ وهذا الوزن؟"""
    return refusal(conn, wo, kind, date, weight) is None


def _pos(seq, init, mid):
    """(في الخزنة، عند الجهات) قبل الحركة `mid` في السلسلة المنظّمة."""
    state = init
    for m in seq:
        if m["id"] == mid:
            return state
        state = _apply(state, m)
    return state


def refusal(conn, wo, kind, date, weight=None):
    """`None` إن استقامت السلسلة بالحركة الجديدة، وإلا سبب الرفض نصاً.

    بلا حركاتٍ سابقة: الطقم يُحكم بحالة ميلاده. ومع حركات: تُدرج الجديدة
    في يومها ويُنظر أتكسر السلسلة أم لا — فالبيع بتاريخٍ قديم قبل مرتجعٍ
    لاحق يُرفض كما يُرفض بيع ما خرج بوزنه كله، وبيعُ جزءٍ أكبر مما بقي.

    والسبب يُسمّى بعينه (4.85): وزنٌ أكبر من الباقي، أو تاريخٌ يسبق حركةً
    قائمة (فيُدلّ على التاريخ الذي يصحّ منه) — لا «الباقي X والمكتوب X».
    والطقم الذي لا شيء منه في الخزنة (أو خارجها للمرتجع) يُترك سببه
    للمتصل (`invoices._where_is`)، فتُعاد كلمة "none-left".
    """
    import datetime as _dt
    if numeric():
        return None                  # الخزنة بالأرقام: لا شرط على الحالة
    full = _full(wo)
    w = float(weight or 0.0)
    new = {"id": _NEW, "kind": kind,
           "date": str(date or _dt.date.today().isoformat())[:10], "w": w}
    mv = moves_of(conn, wo["id"])
    b = _born(wo, mv)
    init = _init(mv, b, full)
    if not mv:
        if _valid(init, new):
            return None
        return _weight_why(wo, kind, init, w)
    before = {m["id"] for m in violations(mv, b, full)}
    after = {m["id"] for m in violations(mv + [new], b, full)}
    if _NEW not in after and after <= before:
        return None
    rem, out, _bad = replay(mv, b, full)
    now = rem if kind == SALE else out
    if now <= EPS:
        return "none-left"
    inv = invoice_moves(mv)
    last = max((m["date"] or "" for m in inv), default="")
    seq = order(mv + [new], b, full)
    at = _pos(seq, init, _NEW)
    at_part = at[0] if kind == SALE else at[1]
    if _NEW in after and at_part > EPS:
        # في تاريخه كان منه شيءٌ — فالمانع الوزن
        return _weight_why(wo, kind, at, w)
    if new["date"] < last:
        later = sorted((m for m in inv if (m["date"] or "") > new["date"]),
                       key=lambda m: (m["date"] or "", m["id"]))
        m0 = later[0]
        no = _inv_no(conn, m0["id"])
        lbl = "بيع" if m0["kind"] == SALE else "مرتجع"
        try:
            from models import invoices as _iv
            _r = conn.execute("SELECT * FROM invoices WHERE id=?",
                              (int(m0["id"]),)).fetchone()
            if _r is not None:
                lbl = _iv.move_word(_r["kind"], _iv.trade_of(_r))
        except Exception:
            pass
        return (f"الطقم {wo['work_order_no']}: تاريخ الفاتورة {new['date']}"
                f" يسبق حركةً له — {lbl} بالفاتورة {no} بتاريخ"
                f" {m0['date']}.\nاجعل تاريخ الفاتورة {last} أو بعده.")
    # سلسلةٌ مكسورةٌ أصلاً في يومها (حركتان متعارضتان قائمتان): ترتيب
    # الجديدة بينها لا يُقطع به، وقبولها قد يُبقي الطقم «في الخزنة» بعد
    # بيعه — فيُدلّ على الحركات المعارضة لتُصحَّح أولاً
    broken = sorted(i for i in (before | after) if i != _NEW and i > 0)
    if broken:
        nos = "، ".join(str(_inv_no(conn, i)) for i in broken)
        return (f"الطقم {wo['work_order_no']}: حركته غير منتظمة أصلاً"
                f" (الفواتير {nos}) — راجعها في «حركة الطقم» وصحّحها"
                " أولاً، ثم أعد المحاولة.")
    return _weight_why(wo, kind, (rem, out), w)


def _weight_why(wo, kind, state, w):
    rem, out = state
    part = rem if kind == SALE else out
    if part <= EPS:
        return "none-left"
    return (f"الطقم {wo['work_order_no']}: "
            + ("الباقي منه في الخزنة" if kind == SALE
               else "الخارج منه عند الجهات")
            + f" {_nf.f2(part)} جم فقط، والمكتوب {_nf.f2(w)} جم")


def _inv_no(conn, invoice_id):
    r = conn.execute("SELECT invoice_no FROM invoices WHERE id=?",
                     (int(invoice_id),)).fetchone()
    return r[0] if r else invoice_id


def _singles(conn, wo_ids):
    """الأطقم المفردة من بين هذه — لا التجميعي ولا الطقم الخدمي «أجر»
    (كلاهما يُباع مراراً بطبيعته فلا سلسلة له)."""
    ids = sorted({int(i) for i in wo_ids if i})
    if not ids:
        return []
    cols = {r[1] for r in conn.execute("PRAGMA table_info(work_orders)")}
    svc = " AND COALESCE(is_service,0)=0" if "is_service" in cols else ""
    return [r[0] for r in conn.execute(
        "SELECT id FROM work_orders WHERE is_deleted=0"
        " AND COALESCE(is_bulk,0)=0" + svc
        + f" AND id IN ({','.join('?' * len(ids))})", ids)]


def bad_ids(conn, wo_ids):
    """معرّفات الفواتير الكاسرة لسلاسل هذه الأطقم المفردة."""
    out = set()
    for wid in _singles(conn, wo_ids):
        wo = _wo(conn, wid)
        out |= {m["id"] for m in violations(moves_of(conn, wid),
                                            birth(wo), _full(wo))}
    return out


def _doc_line(conn, wo_no, invoice_id):
    """«الطقم N1: بيع S-00001 بتاريخ … — أحمد» — أو None لمستندٍ ذهب."""
    from models import invoices as _iv
    r = conn.execute(
        "SELECT i.*, e.name party FROM invoices i"
        " LEFT JOIN entities e ON e.id=i.customer_id WHERE i.id=?",
        (invoice_id,)).fetchone()
    return r and (f"الطقم {wo_no}: {_iv.move_word(r['kind'], _iv.trade_of(r))}"
                  f" {r['invoice_no']} بتاريخ {r['invoice_date']}"
                  f" — {r['party'] or '—'}")


def broken_by(conn, wo_ids, before=()):
    """5.12.133: ما كسرته العمليةُ بعينه — سطرٌ لكل حركةٍ لم تعد تصحّ:
    «الطقم N1: بيع S-00001 بتاريخ … — أحمد». `before`: ما كان مكسوراً قبلها.

    الرفض بلا سبب («العملية تجعل حركة الأطقم غير منتظمة») يُقرأ خطأً في
    البرنامج؛ والسبب أن الطقم خرج بعد هذه الفاتورة بمستندٍ يُدلّ عليه."""
    out = []
    for wid in _singles(conn, wo_ids):
        for i in sorted(bad_ids(conn, [wid]) - set(before)):
            t = _doc_line(conn, _wo(conn, wid)["work_order_no"], i)
            if t:
                out.append((i, t))
    return out


def last_move(conn, wo_id):
    """آخر فاتورةٍ في السلسلة المنظّمة: {id, kind, date, w} أو None."""
    wo = _wo(conn, wo_id)
    seq = [m for m in order(moves_of(conn, wo_id), birth(wo), _full(wo))
           if m["kind"] != ADJ]
    return seq[-1] if seq else None


def last_out(conn, wo, as_of=None):
    """آخر بيعٍ أخرج الطقم حتى `as_of` — للمرتجع: «كم جلس عند الجهة» (4.87).

    بترتيب السلسلة المنظّمة: البيع الذي بعده لا يزال منه شيءٌ خارجاً.
    يعيد {"invoice_no", "date", "party", "party_id", "days", "out"} أو
    None (لا بيع، أو لا شيء منه خارجٌ في ذلك التاريخ)."""
    import datetime as _dt
    mv = moves_of(conn, wo["id"])
    if not mv:
        return None
    from services import year_db
    d = str(as_of or year_db.ref_today().isoformat())[:10]
    sale, out = None, 0.0
    for m, _rem, o in trail(mv, birth(wo), _full(wo)):
        if (m["date"] or "") > d:
            break
        if m["kind"] == SALE:
            sale = m
        out = o
    if sale is None or out <= EPS:
        return None
    r = conn.execute(
        "SELECT i.invoice_no, i.customer_id, e.name FROM invoices i"
        " LEFT JOIN entities e ON e.id=i.customer_id WHERE i.id=?",
        (sale["id"],)).fetchone()
    try:
        days = (_dt.date.fromisoformat(d)
                - _dt.date.fromisoformat(str(sale["date"])[:10])).days
    except ValueError:
        return None
    return {"invoice_no": r[0] if r else "", "date": sale["date"],
            "party": (r[2] if r else "") or "—",
            "party_id": r[1] if r else None, "days": days, "out": out}


def last_buy(conn, wo, as_of=None, _back=True):
    """ممن اشترينا الطقم ومتى — لمرتجع المشتريات (5.12.145).

    آخر شراءٍ أدخله حتى `as_of`: من «المشتريات/مرتجع المشتريات» أو من
    «المشتريات الضريبية» — وإن دخل هذه السنة رصيداً فمن سنته السابقة.
    يعيد {"invoice_no", "date", "party", "party_id", "days", "wage"} أو
    None (لم يُشترَ من جهة)."""
    import datetime as _dt
    from services import year_db
    d = str(as_of or year_db.ref_today().isoformat())[:10]
    got = []
    try:
        r = conn.execute(
            "SELECT i.invoice_no, i.invoice_date, i.customer_id, e.name,"
            " it.wage_per_gram FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id"
            " LEFT JOIN entities e ON e.id=i.customer_id"
            " WHERE it.work_order_id=? AND i.is_deleted=0"
            " AND i.kind='sale_return' AND i.trade='purchase'"
            " AND i.invoice_date<=? ORDER BY i.invoice_date DESC, i.id DESC"
            " LIMIT 1", (wo["id"], d)).fetchone()
        if r:
            got.append(tuple(r))
    except sqlite3.OperationalError:     # قاعدةٌ أقدم من شاشة المشتريات
        pass
    try:
        r = conn.execute(
            "SELECT p.doc_no, p.doc_date, p.supplier_id, e.name,"
            " l.wage_per_gram FROM set_purchase_lines l"
            " JOIN set_purchases p ON p.id=l.doc_id"
            " LEFT JOIN entities e ON e.id=p.supplier_id"
            " WHERE l.work_order_id=? AND p.kind='purchase'"
            " AND p.is_deleted=0 AND p.doc_date<=?"
            " ORDER BY p.doc_date DESC, p.id DESC LIMIT 1",
            (wo["id"], d)).fetchone()
        if r:
            got.append(tuple(r))
    except sqlite3.OperationalError:
        pass
    if not got:
        return _bought_before(conn, wo, d) if _back else None
    no, day, pid, name, wage = max(got, key=lambda x: str(x[1]))
    try:
        days = (_dt.date.fromisoformat(d)
                - _dt.date.fromisoformat(str(day)[:10])).days
    except ValueError:
        return None
    return {"invoice_no": no or "", "date": str(day)[:10],
            "party": name or "—", "party_id": pid, "days": days,
            "wage": float(wage or 0)}


def _bought_before(conn, wo, d):
    """شراءُ طقمٍ دخل هذه السنة رصيداً — من قاعدة سنته، الأحدث أولاً."""
    from models import model_years as my
    from services import year_db
    try:
        if not my.has_earlier(conn):
            return None
        _here, root, year = my._where(conn)
        early = list(my._earlier(root, year))
    except Exception:                            # noqa: BLE001
        return None
    for _y, path in sorted(early, key=lambda x: x[0], reverse=True):
        try:
            c = year_db._ro(path)
        except Exception:                        # noqa: BLE001
            continue
        try:
            for w in c.execute(
                    "SELECT * FROM work_orders WHERE work_order_no=? AND"
                    " is_deleted=0 AND COALESCE(is_bulk,0)=0",
                    (wo["work_order_no"],)):
                h = last_buy(c, w, d, _back=False)
                if h:
                    # الجهة هنا بمعرّفها في هذه السنة (بالاسم نفسه)
                    r = conn.execute(
                        "SELECT id FROM entities WHERE name=? AND"
                        " is_deleted=0 ORDER BY id LIMIT 1",
                        (h["party"],)).fetchone()
                    h["party_id"] = r[0] if r else None
                    return h
        except sqlite3.Error:
            continue
        finally:
            c.close()
    return None


def days_ar(n):
    """المدة بالعربية: «يومٌ واحد» · «يومان» · «5 أيام» · «23 يوماً» —
    ومن الشهر فأكثر تُضاف الأشهر: «47 يوماً (شهر و17 يوماً)»."""
    n = int(n)

    def one(k, w1, w2, w3, w11):
        if k == 1:
            return w1
        if k == 2:
            return w2
        return f"{k} {w3 if 3 <= k % 100 <= 10 else w11}"
    txt = one(n, "يومٌ واحد", "يومان", "أيام", "يوماً")
    if n < 30:
        return txt
    mo, dd = divmod(n, 30)
    m_txt = one(mo, "شهر", "شهران", "أشهر", "شهراً")
    if dd:
        m_txt += " و" + one(dd, "يوم", "يومان", "أيام", "يوماً")
    return f"{txt} ({m_txt} تقريباً)"


# حركة كل فاتورة على الطقم بوزنها (مجموع أسطره فيها)
_MOVES_SQL = (
    "SELECT it.work_order_id wid, i.id, i.kind, i.invoice_date date,"
    " SUM(it.registered_weight) w, i.created_at c"
    " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
    " WHERE i.is_deleted=0 AND i.kind IN ('sale','sale_return')")
_MOVES_GROUP = " GROUP BY it.work_order_id, i.id"


def adj_moves(conn, wo_ids=None):
    """{معرّف الطقم: [تعديلات وزن توريده بعد أن تحرّك]} — حلقاتٌ في سلسلته
    بمعرّفٍ سالب فلا تختلط بالفواتير."""
    sql = "SELECT * FROM wo_weight_edits"
    args = []
    if wo_ids is not None:
        ids = sorted({int(i) for i in wo_ids if i})
        if not ids:
            return {}
        sql += f" WHERE work_order_id IN ({','.join('?' * len(ids))})"
        args = ids
    out = {}
    try:
        for r in conn.execute(sql, args):
            out.setdefault(r["work_order_id"], []).append({
                "wid": r["work_order_id"], "id": -r["id"], "kind": ADJ,
                "date": r["edit_date"], "w": r["delta"],
                "c": r["created_at"],
                "after": r["after_id"] if "after_id" in r.keys() else None})
    except sqlite3.OperationalError:     # قاعدةٌ قبل الجدول: لا تعديلات
        return {}
    return out


def moves_of(conn, wo_id):
    """حركات الطقم: فواتيره، وتعديلات وزن توريده إن وُجدت (`ADJ`)."""
    mv = [dict(r) for r in conn.execute(
        _MOVES_SQL + " AND it.work_order_id=?" + _MOVES_GROUP,
        (int(wo_id),))]
    adj = adj_moves(conn, [wo_id]).get(int(wo_id), [])
    if adj:
        _seat(conn, mv)
    return mv + adj


def add_edits(conn, by, wo_ids=None, lone=False):
    """يضيف إلى `{الطقم: فواتيره}` تعديلات وزن توريده بمواضعها — مسارٌ واحد
    لكل من يقرأ السلاسل مجتمعة. `lone`: ومَن لا فاتورة له كذلك."""
    src = None
    for wid, adj in adj_moves(conn, wo_ids).items():
        if by.get(wid):
            if src is None:
                from models import reversal
                src = reversal.seats(conn)
            _seat(conn, by[wid], src)
            by[wid].extend(adj)
        elif lone:
            by[wid] = adj
    return by


def _seat(conn, moves, src=None):
    """مستند العكس والمستندُ البديل يجلسان في **مقعد** أصلهما (5.12.115).

    تحويلُ فاتورةٍ إلى جهةٍ أخرى أو تعديلُ بنودها يُصدر اليوم مستندين
    بتاريخها: عكسها وبديلها. وهما تصحيحٌ لحركةٍ جرت **قبل** تعديل وزن
    التوريد — فلا يُحسبان بعده بوزنٍ غير وزنه يومها."""
    if src is None:
        from models import reversal
        src = reversal.seats(conn)
    if not src:
        return
    for m in moves:
        i, seen = m["id"], set()
        while i in src and i not in seen:
            seen.add(i)
            i = src[i]
        if i != m["id"]:
            r = conn.execute("SELECT created_at FROM invoices WHERE id=?",
                             (i,)).fetchone()
            if r:
                m["seat"], m["c"] = i, r[0]


def whole_piece(conn, wo_id, invoice_id):
    """أكانت هذه الفاتورة نقلت الطقم كله، وهو اليوم كله في جهةٍ واحدة؟
    — فالفاتورة المعاكسة لها تأخذه بوزنه **الآن** لا بوزنٍ صُحِّح بعدها."""
    wo = _wo(conn, wo_id)
    if wo is None or wo["is_bulk"]:
        return False
    mv = moves_of(conn, wo_id)
    if not any(m["kind"] == ADJ for m in mv):
        return False                     # لم يُعدَّل وزنه: وزن الفاتورة هو
    seq = trail(mv, birth(wo), _full(wo))
    at = next((x for x in seq if x[0]["id"] == int(invoice_id)), None)
    return bool(at) and min(at[1:]) <= EPS and min(seq[-1][1:]) <= EPS


def later_clashes(conn, wo_ids, invoice_ids):
    """5.12.133: [(السطر، ما كان من الطقم حينها، المكتوب)] — مستنداتٌ
    **أخرى** لهذه الأطقم صار المكتوب فيها غيرَ الموجود بعد العملية.

    شراءٌ بوزنٍ جديد لطقمٍ سبق أن خرج ثم بِيع بذلك الوزن: حذفُه أو تعديله
    يُبقي البيعَ بلا ما يغطّيه. كان الرفض يقول «رصيد الحساب أقل من أوزان
    الأطقم» ولا يدلّ على البيع. الأكبر فرقاً أولاً."""
    out = []
    skip = {int(i) for i in invoice_ids}
    for wid in _singles(conn, wo_ids):
        wo = _wo(conn, wid)
        mv = moves_of(conn, wid)
        state = _init(mv, birth(wo), _full(wo))
        for m in order(mv, birth(wo), _full(wo)):
            was, state = state, _apply(state, m)
            if m["kind"] == ADJ or m["id"] in skip:
                continue
            gap = abs(abs(state[0] - was[0]) - _w(m))
            t = gap > 0.0105 and _doc_line(conn, wo["work_order_no"], m["id"])
            if t:
                out.append((gap, t, was[0] if m["kind"] == SALE else was[1],
                            _w(m)))
    return [x[1:] for x in sorted(out, key=lambda x: -x[0])]


def weight_clashes(conn, wo_ids, invoice_ids):
    """[(الباركود، نوع الحركة، رقم فاتورتها، ما كان منه، المكتوب)] —
    فواتيرُ وزنُ الطقم فيها غيرُ وزنه الموجود، فيختلف الحساب عن الخزنة."""
    out = []
    want = {int(i) for i in invoice_ids}
    for wid in _singles(conn, wo_ids):
        wo = _wo(conn, wid)
        mv = moves_of(conn, wid)
        state = _init(mv, birth(wo), _full(wo))
        for m in order(mv, birth(wo), _full(wo)):
            was, state = state, _apply(state, m)
            if m["kind"] == ADJ and was[0] > EPS and was[0] + _w(m) < -EPS:
                # حُذفت حركةٌ فصار نقصُ التوريد أكبر مما كان في الخزنة يومه
                out.append((wo["work_order_no"], ADJ, "", was[0], -_w(m)))
            if m["kind"] == ADJ or m["id"] not in want:
                continue
            moved = abs(state[0] - was[0])
            if abs(moved - _w(m)) > 0.0105:
                out.append((wo["work_order_no"], m["kind"],
                            _inv_no(conn, m["id"]),
                            was[0] if m["kind"] == SALE else was[1], _w(m)))
    return out


def invoice_moves(moves):
    """الفواتير وحدها من حركات الطقم."""
    return [m for m in moves if m["kind"] != ADJ]


def ordered_ids(conn, wo_id):
    """معرّفات فواتير الطقم بترتيبها الحقيقي."""
    wo = _wo(conn, wo_id)
    return [m["id"] for m in order(moves_of(conn, wo_id), birth(wo),
                                   _full(wo)) if m["kind"] != ADJ]


def is_last(conn, wo_id, invoice_id):
    """هل الفاتورة آخر حركةٍ للطقم في سلسلته المنظّمة؟"""
    ids = ordered_ids(conn, wo_id)
    return not ids or ids[-1] == int(invoice_id)


def resync(conn, wo_ids=None, username="system"):
    """يضبط حالة كل طقمٍ مفرد ووزنه الباقي على نتيجة سلسلته — ويسجّل ما
    صُحِّح.

    `wo_ids=None` ← كل الأطقم (فحص الإقلاع). يُعيد [(الباركود، من، إلى)].
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(work_orders)")}
    where = "COALESCE(w.is_bulk,0)=0"
    if "is_service" in cols:
        where += " AND COALESCE(w.is_service,0)=0"
    has_rem = "remaining_weight" in cols
    params = []
    if wo_ids is not None:
        ids = sorted({int(i) for i in wo_ids if i})
        if not ids:
            return []
        where += f" AND w.id IN ({','.join('?' * len(ids))})"
        params = ids
    wos = {r["id"]: r for r in conn.execute(
        "SELECT w.* FROM work_orders w"
        f" WHERE w.is_deleted=0 AND {where}", params)}
    if not wos:
        return []
    sql, args = _MOVES_SQL, []
    if wo_ids is not None:
        sql += f" AND it.work_order_id IN ({','.join('?' * len(wos))})"
        args = list(wos)
    by = {}
    for r in conn.execute(sql + _MOVES_GROUP, args):
        if r["wid"] in wos:
            by.setdefault(r["wid"], []).append(dict(r))
    add_edits(conn, by, list(wos) if wo_ids is not None else None, lone=True)
    fixed = []
    for wid, w in wos.items():
        mv = by.get(wid)
        full = _full(w) or 0.0
        if mv and any(m["kind"] == ADJ for m in mv):
            _follow_edits(conn, w, mv, username, wo_ids is not None)
        if mv:
            rem, _out, _bad = replay(mv, birth(w), full)
            want = IN_STOCK if rem > EPS else SOLD
            rem = round(max(rem, 0.0), 3)
        else:
            # بلا حركةٍ قائمة: المُورَّد (له قيد توريد) في الخزنة بوزنه
            # كله — حُذفت فواتيره كلها فكأنه لم يخرج. والمُدخَل ليُرتجع
            # يبقى كما سُجّل
            want = IN_STOCK if w["entry_id"] else None
            rem = full if (want or w["status"]) == IN_STOCK else 0.0
        # الوزن الباقي يُكتب لطقمٍ في الخزنة بوزنٍ غير وزن بطاقته (بِيع
        # منه جزء، أو عاد بوزنٍ آخر) — وإلا NULL: وزن البطاقة نفسه
        st_now = want or w["status"]
        keep = (rem if st_now == IN_STOCK and abs(rem - full) > EPS
                else None)
        if has_rem:
            cur = w["remaining_weight"]
            if (cur is None) != (keep is None) or (
                    keep is not None and abs(float(cur) - keep) > EPS):
                conn.execute("UPDATE work_orders SET remaining_weight=?"
                             " WHERE id=?", (keep, wid))
        if want and want != w["status"]:
            conn.execute("UPDATE work_orders SET status=? WHERE id=?",
                         (want, wid))
            log_action(conn, username, "resync", "work_orders", wid,
                       f"حالة الطقم {w['work_order_no']}: "
                       f"{LABEL.get(w['status'], w['status'])} ← "
                       f"{LABEL[want]} — من تسلسل حركته")
            fixed.append((w["work_order_no"], w["status"], want))
    return fixed


OUT_LABEL = "فرق وزن توريد الطقم {} وهو خارج الخزنة"


def ensure_edits(conn):
    """عمودا التعديل: `inside` أكان الطقم في الخزنة عنده (الفرق في حسابها)
    أم خارجها (الفرق في «تسويات الأوزان» 1250)، و`after_id` آخر فاتورةٍ
    سُجّلت قبله."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(wo_weight_edits)")}
    for c in ("inside", "after_id") if cols else ():
        if c not in cols:
            conn.execute(f"ALTER TABLE wo_weight_edits ADD COLUMN {c}"
                         " INTEGER")
    return bool(cols)


def last_invoice_id(conn):
    """آخر معرّف فاتورة صدر — بما فيه المحذوف: علامةُ ترتيبٍ لا قائمة."""
    return conn.execute("SELECT COALESCE(MAX(id),0) FROM invoices"
                        ).fetchone()[0]


def post_outside(conn, wo, delta, day, username):
    """ينقل فرق وزن توريد طقمٍ خرج كله من حساب مخزنه إلى «تسويات الأوزان»
    ظاهراً باسم الطقم — فيبقى الحساب = ما في الخزنة (5.3.2)."""
    from models import stock_home
    from models.accounts import acc_id
    from models.inventory import ADJUST_ACCOUNT
    if abs(delta) < 0.0005:
        return None
    from services.accounting_engine import post_entry
    home, adj = stock_home.home_account(conn, wo), acc_id(conn,
                                                          ADJUST_ACCOUNT)
    amt = round(abs(delta), 3)
    label = OUT_LABEL.format(wo["work_order_no"])
    dr, cr = (adj, home) if delta > 0 else (home, adj)
    return post_entry(
        conn, day, label,
        [{"account_id": dr, "gold_debit": amt, "line_desc": label},
         {"account_id": cr, "gold_credit": amt, "line_desc": label}],
        source_table="work_orders", source_id=wo["id"], username=username,
        note=label)


def void_outside(conn, wo, delta, day, username):
    """يلغي ما نقله `post_outside` لهذا الفرق — إن كان قائماً."""
    e = conn.execute(
        "SELECT j.id FROM journal_entries j JOIN journal_lines l"
        " ON l.entry_id=j.id JOIN accounts a ON a.id=l.account_id"
        " AND a.code='1250' WHERE j.is_deleted=0 AND"
        " j.source_table='work_orders' AND j.source_id=? AND"
        " j.description LIKE 'فرق وزن توريد%وهو خارج الخزنة' AND"
        " ABS(l.gold_debit-l.gold_credit-?)<0.0006"
        " ORDER BY j.id LIMIT 1", (wo["id"], round(delta, 3))).fetchone()
    if not e:
        return False
    from models import fiscal, integrity
    fiscal.assert_open(conn, day)
    conn.execute("UPDATE journal_entries SET is_deleted=1, deleted_by=?,"
                 " deleted_at=datetime('now','localtime') WHERE id=?",
                 (username, e["id"]))
    integrity.mark(conn, e["id"])
    log_action(conn, username, "soft_delete", "journal_entries", e["id"],
               f"فرق وزن الطقم {wo['work_order_no']} عاد مع حركته")
    return True


def flatten_edits(conn, wo_id):
    """طقمٌ حُذفت فواتيره كلها ثم عُدّل وزنه: تعديلاته السابقة صارت من
    أوله — تُطوى فلا تُحسب مرةً أخرى في سلسلته القادمة."""
    conn.execute("DELETE FROM wo_weight_edits WHERE work_order_id=?",
                 (int(wo_id),))


def _follow_edits(conn, wo, moves, username, post=True):
    """قيدُ فرق الوزن يتبع السلسلة (5.12.115).

    حُذفت فاتورة البيع بعد تعديل الوزن ← الطقم كان في الخزنة يوم التعديل:
    يُلغى نقل فرقه إلى 1250. وحُذف مرتجعه ← كان خارجها: يُنقل. وبلا ذلك
    يختلف الحساب عن الخزنة بالفرق فيُرفض الحذف أو التعديل كله.
    `post=False` (فحص الإقلاع): تُثبَّت العلامة وحدها بلا قيد."""
    from models import invoices as _iv
    if numeric() or not ensure_edits(conn) or wo["id"] in _iv._CHAIN_RELAX:
        return                # داخل عمليةٍ من مستندين: يُضبط في آخرها
    rows = {-r["id"]: r for r in conn.execute(
        "SELECT * FROM wo_weight_edits WHERE work_order_id=?", (wo["id"],))}
    b, full = birth(wo), _full(wo)
    state = _init(moves, b, full)
    for m in order(moves, b, full):
        was, state = state, _apply(state, m)
        r = rows.get(m["id"]) if m["kind"] == ADJ else None
        if r is None:
            continue
        now = 1 if was[0] > EPS else 0
        if r["inside"] == now:
            continue
        if r["inside"] is not None and post:
            d = round(float(r["delta"] or 0), 3)
            if now:                      # عاد في الخزنة: يُلغى نقل الفرق
                void_outside(conn, wo, d, r["edit_date"], username)
            else:
                post_outside(conn, wo, d, r["edit_date"], username)
        conn.execute("UPDATE wo_weight_edits SET inside=? WHERE id=?",
                     (now, r["id"]))


def irregular(conn, limit=200):
    """[(طقم، [الفواتير الكاسرة])] لكل طقمٍ مفرد سلسلته غير منتظمة —
    بيعٌ ولا شيء منه في الخزنة، أو مرتجعٌ ولا شيء منه خارجها، أو جزءٌ
    أكبر مما بقي. بالوزن (4.85): بيعُ جزءين من طقمٍ واحد ليس تكراراً."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(work_orders)")}
    svc = (" AND COALESCE(w.is_service,0)=0" if "is_service" in cols
           else "")
    wos = {r["id"]: r for r in conn.execute(
        "SELECT w.* FROM work_orders w WHERE w.is_deleted=0"
        " AND COALESCE(w.is_bulk,0)=0" + svc)}
    by = {}
    for r in conn.execute(_MOVES_SQL + _MOVES_GROUP):
        if r["wid"] in wos:
            by.setdefault(r["wid"], []).append(dict(r))
    add_edits(conn, by)              # بلا فاتورة لا كسر
    out = []
    for wid, mv in by.items():
        w = wos[wid]
        bad = violations(mv, birth(w), _full(w))
        if bad:
            out.append((w, [m["id"] for m in bad]))
            if len(out) >= limit:
                break
    return out


def with_moves(conn, wo_ids):
    """{الباركود: [أرقام فواتيره القائمة]} — للأطقم التي لها بيعٌ أو
    مرتجع. توريدُ طقمٍ تحرّك لا يُحذف: حذفه يترك فواتيره معلّقةً على
    طقمٍ لا وجود له، فتبقى «حركته» في الكشوف والتحليلات بلا أصل."""
    ids = _singles(conn, wo_ids)
    if not ids:
        return {}
    out = {}
    for r in conn.execute(
            "SELECT DISTINCT w.work_order_no no, i.invoice_no inv,"
            " i.invoice_date d, i.id iid"
            " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
            " JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE i.is_deleted=0 AND i.kind IN ('sale','sale_return')"
            f" AND it.work_order_id IN ({','.join('?' * len(ids))})"
            " ORDER BY i.invoice_date, i.id", ids):
        out.setdefault(r["no"], []).append(r["inv"])
    return out


def adjusted(conn, wo_ids):
    """{الباركود: فرق تسوياته القائمة} — «تسوية وزن» لها قيدها المستقل."""
    ids = sorted({int(i) for i in wo_ids if i})
    if not ids:
        return {}
    out = {}
    for r in conn.execute(
            "SELECT w.work_order_no no, l.gold_debit-l.gold_credit g FROM"
            " journal_entries j JOIN journal_lines l ON l.entry_id=j.id"
            " JOIN accounts a ON a.id=l.account_id AND a.code='1250'"
            " JOIN work_orders w ON w.id=j.source_id WHERE j.is_deleted=0"
            " AND j.source_table='work_orders' AND j.source_id IN"
            f" ({','.join('?' * len(ids))}) AND (j.description LIKE"
            " 'زيادة في الباركود%' OR j.description LIKE"
            " 'تعديل وزن الباركود%')", ids):
        out[r["no"]] = round(out.get(r["no"], 0.0) - float(r["g"] or 0), 3)
    return {k: v for k, v in out.items() if abs(v) > EPS}


def assert_no_adjust(conn, wo_ids):
    """5.12.115: حذف التوريد يُخرج وزن سطره، والبطاقة بوزن ما بعد التسوية —
    فيختلف الحساب عن الخزنة. تُحذف التسوية أولاً."""
    adj = adjusted(conn, wo_ids)
    if adj:
        raise ValueError(
            "على الطقم تسوية وزنٍ مسجّلة بعد توريده — احذف التسوية أولاً (من"
            " كشف حساب «تسويات الأوزان») ثم احذف توريده:\n" + "؛ ".join(
                f"{no}: {_nf.f2(v, sign=True)} جم" for no, v in adj.items()))


def assert_deletable(conn, wo_ids):
    """يرفض حذف توريدِ طقمٍ له حركة بيعٍ أو مرتجع — بأرقام فواتيره."""
    moved = with_moves(conn, wo_ids)
    if moved:
        txt = "؛ ".join(f"{no}: {'، '.join(v)}" for no, v in moved.items())
        raise ValueError(
            "لا يُحذف توريد طقمٍ له حركة بيعٍ أو مرتجع — احذف فواتيره أولاً"
            " فيعود كأنه لم يتحرّك، ثم احذف توريده:\n" + txt)
