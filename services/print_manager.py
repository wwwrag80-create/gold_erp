# -*- coding: utf-8 -*-
"""محرك الطباعة والتقارير (Print & Report Engine).

وحدة مستقلة تستقبل **نوع المستند ورقمه** فقط، فتجلب بياناته من قاعدة
البيانات، وتدمجها مع قالب HTML/CSS مناسب، ثم تصيّرها عبر
`QTextDocument` لتعرضها في `QPrintPreviewDialog` أو ترسلها إلى
`QPrinter` (طابعة أو ملف PDF).

الاستخدام من أي شاشة:

    from services.print_manager import preview_document, export_pdf
    preview_document(self, "invoice", invoice_id)
    export_pdf("voucher", voucher_id, "/path/out.pdf")

كل المستندات تشترك في هوية موحّدة: ترويسة المنشأة، جسم المستند،
تذييل التوقيعات — ويُبنى المستند القديم من قاعدة البيانات تماماً كما
صدر أول مرة.
"""
import contextlib
import math
import threading
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtPrintSupport, QtWidgets

import config
from models.inventory import is_bulk_no, shown_no
from database.database import read_first
from models import melting
from services import numfmt as _nf

def _qd(qdate):
    """نص تاريخ بأرقام إنجليزية دائماً (انظر ui.widgets.common.qdstr)."""
    from services.dates import normalize_digits
    return normalize_digits(qdate.toString("yyyy-MM-dd"))


def _qd_w(w):
    return _qd(w.date())

# ══════════════════════ التفقيط (الرقم بالحروف) ══════════════════════
_ONES = ["", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة",
         "ثمانية", "تسعة", "عشرة", "أحد عشر", "اثنا عشر", "ثلاثة عشر",
         "أربعة عشر", "خمسة عشر", "ستة عشر", "سبعة عشر", "ثمانية عشر",
         "تسعة عشر"]
_TENS = ["", "", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون",
         "ثمانون", "تسعون"]
_HUNDREDS = ["", "مائة", "مائتان", "ثلاثمائة", "أربعمائة", "خمسمائة",
             "ستمائة", "سبعمائة", "ثمانمائة", "تسعمائة"]


def _under_thousand(n):
    parts = []
    if n >= 100:
        parts.append(_HUNDREDS[n // 100])
        n %= 100
    if n >= 20:
        u, t = n % 10, n // 10
        parts.append(f"{_ONES[u]} و{_TENS[t]}" if u else _TENS[t])
    elif n:
        parts.append(_ONES[n])
    return " و".join(p for p in parts if p)


def tafqeet(amount, currency="ريال", fraction="هللة"):
    """تفقيط المبالغ بالعربية — يُطبع أسفل السندات والفواتير."""
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        return ""
    neg = amount < 0
    amount = abs(amount)
    whole = int(amount)
    frac = int(round((amount - whole) * 100))
    if whole == 0:
        words = "صفر"
    else:
        groups = [(1_000_000_000, "مليار", "ملياران", "مليارات"),
                  (1_000_000, "مليون", "مليونان", "ملايين"),
                  (1_000, "ألف", "ألفان", "آلاف")]
        chunks, rest = [], whole
        for size, one, two, many in groups:
            q, rest = divmod(rest, size)
            if not q:
                continue
            if q == 1:
                chunks.append(one)
            elif q == 2:
                chunks.append(two)
            elif q <= 10:
                chunks.append(f"{_under_thousand(q)} {many}")
            else:
                chunks.append(f"{_under_thousand(q)} {one}")
        if rest:
            chunks.append(_under_thousand(rest))
        words = " و".join(chunks)
    out = f"{words} {currency}"
    if frac:
        out += f" و{_under_thousand(frac)} {fraction}"
    return ("سالب " if neg else "") + out + " لا غير"


# ══════════════════════ القالب الرئيسي الموحّد ══════════════════════
BASE_CSS = """
<style>
  /* ══ محرك Qt يطبّق عرض الجداول من CSS لا من خاصية width ══ */
  html, body { direction: rtl; text-align: right;
               margin: 0; padding: 0; width: 100%; height: 100%;
               max-width: none; }
  body { font-family: @FAMILY@;
         font-size: 10.5pt; line-height: 133%; color: #1a1a1a; }
  div.doc { width: 100%; height: 100%; margin: 0; padding: 0;
             max-width: none; }

  /* الإطار الخارجي يمتد بعرض الورقة كاملاً */
  table.frame { width: 100%; height: 100%; border-collapse: collapse;
                border: 1px solid #C9C0AC; margin: 0; }
  table.frame td.framecell { border: 1px solid #C9C0AC; padding: 10px;
                width: 100%; vertical-align: top; }

  /* ── الجداول: عرض كامل إجباري وبلا حد أقصى ── */
  table.items { width: 100%; border-collapse: collapse; font-size: 10pt;
                margin: 6px 0; }
  table.items th, table.items td {
                border: 1px solid #D3CCBC; padding: 5px 4px;
                text-align: center; vertical-align: middle; }
  table.items th { background-color: #F7F3EA; color: #3B3326; font-weight: bold;
                   white-space: nowrap; }   /* لا تُكسر العناوين لسطرين */
  table.items td.nw { white-space: nowrap; }
  table.items td.r  { text-align: right; }
  table.items tr.total td { background-color: #F6F1E3; font-weight: bold; }

  /* جدول تخطيط بلا حدود (للترويسة والصفوف الجانبية) */
  table.plain { width: 100%; border-collapse: collapse; margin: 0; }
  table.plain td { padding: 2px; vertical-align: top; }

  /* عنوان المستند: شريط ممتد بعرض الصفحة */
  table.titlebar { width: 100%; border-collapse: collapse; margin: 6px 0; }
  table.titlebar td { border: 1px solid #DCD4C2; background-color: #F7F3EA;
                      text-align: center; font-size: 14pt;
                      font-weight: bold; padding: 7px; white-space: nowrap; }

  /* الترويسة */
  table.lh { width: 100%; border-collapse: collapse;
             border-bottom: 1.5px solid #E0D8C6; margin: 0; }
  table.lh td { padding: 4px; vertical-align: middle; }
  .co    { font-size: 13pt; font-weight: bold; white-space: nowrap; }
  .co-sub{ font-size: 9pt; white-space: nowrap; }

  /* مربعا الذهب والنقد */
  table.boxes { width: 100%; border-collapse: collapse; margin: 6px 0; }
  table.boxes td { border: 1px solid #D3CCBC; padding: 5px;
                   text-align: center; white-space: nowrap; }
  table.boxes td.lbl { background-color: #F7F3EA; font-weight: bold; }
  table.boxes td.val { font-size: 12pt; font-weight: bold; }

  /* سطر عريض */
  table.wide { width: 100%; border-collapse: collapse; margin: 6px 0; }
  table.wide td { border: 1px solid #D3CCBC; padding: 7px; }
  table.wide td.lbl { background-color: #F7F3EA; font-weight: bold;
                      text-align: center; white-space: nowrap; }
  table.wide td.val { text-align: right; font-weight: bold; }

  /* التوقيعات */
  table.sig { width: 100%; border-collapse: collapse; margin-top: 22px; }
  table.sig td { text-align: center; padding: 6px; white-space: nowrap; }

  /* الأرقام تُعزل اتجاهياً بلا override — الـoverride يقلب حروف
     أي نص عربي يقع في الخلية (نقد ← دقن) */
  .num  { unicode-bidi: isolate; }

  /* صف الإجماليات البارز أسفل كشف الأرصدة */
  table.totals th, table.totals td { background: #F9F6EF; font-size: 9pt; }
  table.totals td b { font-size: 10pt; }

  /* جداول قسم التصنيع: كل الأعمدة في صفحة واحدة */
  table.compact { table-layout: fixed; width: 100%; font-size: 8pt; }
  table.compact th, table.compact td {
      padding: 2px 2px; font-size: 8pt; white-space: nowrap;
      overflow: hidden; text-overflow: clip; word-break: keep-all; }
  table.compact th { font-weight: bold; }
  /* جدول التارجت: أعمدته أقلّ — فخطٌّ كبير مريح وصفوفٌ أرحب */
  table.compact.big { table-layout: auto; }
  table.compact.big th, table.compact.big td {
      font-size: 12pt; padding: 6px 4px; overflow: visible; }
  table.compact.big th { font-size: 11pt; background-color: #EFEFEF; }
  table.compact.big td.nm { text-align: right; padding-right: 6px;
      font-weight: bold; }
  .note { font-size: 9pt; color: #555; }

  /* لوحات تحليل المبيعات */
  table.ca-wrap { width: 100%; border-collapse: separate;
                  border-spacing: 5px 0; }
  .ca-head { width: 25%; border: 1.5px solid #CDC3AA; padding: 8px 4px;
             text-align: center; vertical-align: middle; }
  .ca-title { font-size: 9.5pt; white-space: nowrap; }
  .ca-value { font-size: 14pt; font-weight: bold; padding-top: 3px; }
  .ca-detail { width: 25%; vertical-align: top; padding-top: 6px; }
  table.ca-tbl { width: 100%; border-collapse: collapse; font-size: 8.5pt; }
  table.ca-tbl th { background-color: #EFEFEF; border: 1px solid #D3CCBC;
                    padding: 3px; font-weight: bold; text-align: center;
                    white-space: nowrap; }
  table.ca-tbl td { border: 1px solid #D3CCBC; padding: 3px;
                    text-align: center; }
  table.ca-tbl tr.total td { background-color: #EFEFEF; font-weight: bold; }

  /* جدولا الرصيد الصغيران أعلى لوحات التحليل (ذهب · نقد) */
  table.ca-bal { border-collapse: collapse; font-size: 9pt; }
  table.ca-bal th { background-color: #EFEFEF; border: 1px solid #D3CCBC;
                    padding: 3px; font-weight: bold; text-align: center;
                    white-space: nowrap; }
  table.ca-bal td { border: 1px solid #D3CCBC; padding: 3px;
                    text-align: center; white-space: nowrap; }
</style>
"""


# ══════════════════════════════════════════════════════════════════
# ثوابت التنسيق المضمّن (inline)
# ------------------------------------------------------------------
# محرك الطباعة في Qt (QTextDocument) يدعم مجموعة محدودة جداً من CSS
# ويتجاهل !important (فيُسقط القاعدة كاملةً) و table-layout. لذلك يُبنى
# كل جدول بخصائص HTML صريحة (width/border/cellpadding/align) مع أنماط
# inline — وهو ما كان يعمل في النسخ القديمة الناجحة.
# ══════════════════════════════════════════════════════════════════

# عند التوليد لمحرك المتصفح يُضبط هذا إلى True لأن المتصفح يطبّق RTL
# بشكل صحيح، فلا حاجة لعكس الأعمدة فيزيائياً.
RTL_ORDER_OVERRIDE = None


class _Drawing(threading.local):
    """طريقة الرسم في **هذا الخيط** وحده (5.12.96).

    كانت علامةً عامة: ورابط المدير يبني مستندات الجوال في خيطه بينما
    تُطبع فاتورةٌ من البرنامج، فيُطفئ أحدهما علامة الآخر في منتصف الرسم —
    فتخرج أعمدةٌ معكوسة أو يغيب نوع الفاتورة المختار."""
    rtl = None
    # 5.12.74: صفحة العارض تحمل قالبي الفاتورة (مفصّلة · مختصرة) وزرّاً يبدّل
    # بينهما ("both" — `browser_print.build_page`). و"one" للمحرّك الاحتياطي:
    # النوع المختار وحده. وغيرهما (صور «قبل التعديل وبعده») مفصّلة
    layouts = None


_DRAW = _Drawing()


@contextlib.contextmanager
def drawing(rtl=None, layouts=None):
    """يضبط طريقة الرسم لما في داخله ثم يعيدها كما كانت."""
    prev = _DRAW.rtl, _DRAW.layouts
    _DRAW.rtl, _DRAW.layouts = rtl, layouts
    try:
        yield
    finally:
        _DRAW.rtl, _DRAW.layouts = prev


# 5.12.96: «نوع الفاتورة» في شاشة المبيعات والمرتجعات وشاشة المشتريات
# والمرتجعات — آخر اختيارٍ في كل شاشة تُطبع به فواتيرها من أي مكان
INVOICE_LAYOUT_KEYS = {"sale": "invoice_layout_sale",
                       "purchase": "invoice_layout_purchase"}


def invoice_layout(conn, trade):
    """'s' مختصرة أو 'f' مفصّلة — كما اختير آخر مرةٍ في شاشتها."""
    try:
        from models import fiscal
        key = INVOICE_LAYOUT_KEYS["purchase" if trade == "purchase"
                                  else "sale"]
        return "s" if fiscal.get_setting(conn, key, "") == "simple" else "f"
    except Exception:                            # noqa: BLE001
        return "f"


def _by_layout(conn, trade, full, simple):
    """جدول الفاتورة بنوعها المختار: صفحة العارض تحمل النوعين وتُفتح على
    المختار، والمحرّك الاحتياطي (وPDF) يطبع المختار وحده."""
    if not _DRAW.layouts:
        return full
    mode = invoice_layout(conn, trade)
    if _DRAW.layouts == "one":
        return simple if mode == "s" else full
    return (f'<!--inv-lay:{mode}--><div class="inv-full">{full}</div>'
            f'<div class="inv-simple">{simple}</div>')


def cells(*items):
    """يرتّب خلايا الصف بحسب قدرة محرك الطباعة على تطبيق RTL.

    تُمرَّر الخلايا بالترتيب **الطبيعي من اليمين لليسار** (أي أول عنصر
    هو العمود الذي يجب أن يظهر أقصى اليمين). فإن كان المحرك لا يطبّق
    RTL (config.PRINT_RTL_ENGINE = False) عُكس الترتيب فيزيائياً ليخرج
    المستند صحيحاً على أي محرك.
    """
    seq = list(items)
    rtl_ok = (_DRAW.rtl if _DRAW.rtl is not None
              else RTL_ORDER_OVERRIDE if RTL_ORDER_OVERRIDE is not None
              else getattr(config, "PRINT_RTL_ENGINE", False))
    if not rtl_ok:
        seq.reverse()
    return "".join(seq)


# ══ رأس الجدول على كل صفحة (5.1) ══
# كشفٌ من ثلاث صفحات كانت صفحتاه الثانية والثالثة أرقاماً بلا عناوين
# أعمدة. القوالب تكتب صفّ العناوين صفّاً عادياً (`<tr><th>…`)؛ فيُعلَّم هنا
# — بعد بناء المستند ومن غير مسّ أيّ قالب — رأساً (`<thead>`) لكل جدول
# بيانات، فيكرّره المتصفح أعلى كل صفحة. صفّان من العناوين (رأسٌ بطابقين)
# يُعلَّمان معاً.
import re as _re_head
_ITEMS_OPEN = _re_head.compile(r'<table\s+class="items[^"]*"[^>]*>', _re_head.I)


def _head_rows(rest):
    """طول صفوف العناوين في أول الجدول (صفٌّ فيه th ولا td) — أو 0."""
    pos, n = 0, 0
    while n < 2:
        m = _re_head.match(r'\s*<tr\b[^>]*>', rest[pos:], _re_head.I)
        if not m:
            break
        end = rest.find("</tr>", pos + m.end())
        if end < 0:
            break
        row = rest[pos + m.start():end]
        if "<th" not in row.lower() or "<td" in row.lower():
            break
        pos, n = end + len("</tr>"), n + 1
    return pos


def mark_table_heads(html):
    """يلفّ صفوف عناوين كل جدول بيانات في `<thead>` — مرةً واحدة."""
    if not html or "<thead" in html:
        return html
    out, i = [], 0
    for m in _ITEMS_OPEN.finditer(html):
        if m.start() < i:
            continue
        out.append(html[i:m.end()])
        rest = html[m.end():]
        n = _head_rows(rest)
        if n:
            out.append("<thead>" + rest[:n] + "</thead>")
            i = m.end() + n
        else:
            i = m.end()
    out.append(html[i:])
    return "".join(out)


# جدول بيانات: العرض الكامل يأتي من CSS (محرك Qt يطبّقه من هناك فقط)
TBL = '<table class="items" width="100%" cellspacing="0" cellpadding="4">'
TBL_PLAIN = '<table class="plain" width="100%" cellspacing="0" cellpadding="0">'

# خلايا الرأس والبيانات — بلا عرض ثابت فتتمدد حسب المحتوى بانتظام
TH = 'class="nw"'
TD = ''
TD_R = 'class="r"'
TD_TOT = 'class="nw"'
WIDE = 'class="note"'


def thw(label, pct=None):
    """خلية رأس. العرض يُترك للمحرك ليوزّعه بانتظام، مع منع كسر
    العنوان إلى سطرين (white-space: nowrap من CSS)."""
    return f'<th>{label}</th>'


def thspan(label, colspan=1, rowspan=1, align="center"):
    """خلية رأس تمتدّ على عدة أعمدة أو صفوف.

    تلزم للرؤوس ذات الطابقين: طابقٌ يجمع أعمدة الذهب تحت عنوان واحد
    وأعمدة الأجور تحت آخر، وطابقٌ تحته بالفئات العمرية. فيعرف
    القارئ أيّ وحدةٍ يقرأ قبل أن يقرأ الرقم.
    """
    a = ' class="r"' if align == "right" else ""
    cs = f' colspan="{colspan}"' if colspan > 1 else ""
    rs = f' rowspan="{rowspan}"' if rowspan > 1 else ""
    return f'<th{a}{cs}{rs}>{label}</th>'


def tdw(value, pct=None, align="center"):
    """خلية بيانات؛ align='right' لعمود البيان."""
    cls = ' class="r"' if align == "right" else ""
    return f'<td{cls}>{value}</td>'


def _logo_tag(height=None):
    """وسم صورة الشعار (يُتجاهل بأمان إن لم يوجد الملف).

    الشعار والمقاس من «هوية المصنع» — لكل مصنعٍ شعاره.
    """
    path = getattr(config, "LOGO_PATH", None)
    h = int(height or getattr(config, "LOGO_HEIGHT", 120) or 120)
    if path and Path(str(path)).exists():
        return f'<img src="{Path(str(path)).as_uri()}" height="{h}">'
    return ""


def _id_lines(lang="ar", align=None):
    """أسطر الهوية تحت الاسم: البلد · العنوان · السجل · (الضريبي) · الاتصال."""
    if lang == "en":
        rows = [config.COMPANY_COUNTRY_EN, config.COMPANY_ADDRESS_EN,
                f"C.R: {en(config.COMPANY_CR)}" if config.COMPANY_CR else ""]
        if getattr(config, "HEADER_SHOW_VAT", False) and \
                getattr(config, "COMPANY_VAT_NUMBER", ""):
            rows.append(f"VAT: {en(config.COMPANY_VAT_NUMBER)}")
    else:
        rows = [config.COMPANY_COUNTRY, config.COMPANY_ADDRESS,
                f"سجل تجاري: {en(config.COMPANY_CR)}"
                if config.COMPANY_CR else ""]
        if getattr(config, "HEADER_SHOW_VAT", False) and \
                getattr(config, "COMPANY_VAT_NUMBER", ""):
            rows.append(f"الرقم الضريبي: {en(config.COMPANY_VAT_NUMBER)}")
        contact = "  ·  ".join(
            x for x in (
                f"هاتف: {en(config.COMPANY_PHONE)}"
                if getattr(config, "COMPANY_PHONE", "") else "",
                en(getattr(config, "COMPANY_EMAIL", "") or ""))
            if x)
        rows.append(contact)
    # `align` صفةً لا `text-align` في CSS: محرك Qt يعكس الثانية داخل
    # النص العربي (فيقع يساراً) ويحترم الأولى في المحرّكين معاً.
    a = align or ("left" if lang == "en" else "right")
    return "".join(f'<div align="{a}" style="font-size:9.5pt;">{r}</div>'
                   for r in rows if r)


def letterhead():
    """ترويسة المصنع وحدها — بحسب ترتيب «هوية المصنع».

    * `logo_left`: الاسم وتحته البلد والعنوان والسجل يميناً، والشعار يساراً.
    * `logo_right`: الشعار يميناً والبيانات يساراً.
    * `classic`: عربي يميناً · الشعار في الوسط · إنجليزي يساراً.
    """
    layout = getattr(config, "HEADER_LAYOUT", "classic")
    name_en = (config.COMPANY_NAME_EN
               if getattr(config, "HEADER_SHOW_EN", True) else "")
    logo = _logo_tag()
    if layout in ("logo_left", "logo_right"):
        a = "right" if layout == "logo_left" else "left"
        sub_en = (f'<div align="{a}" style="font-size:10pt;color:#555;">'
                  f'{name_en}</div>' if name_en else "")
        info = (f'<td width="62%" align="{a}" style="width:62%;'
                f' vertical-align:middle;">'
                f'<div align="{a}" style="font-size:16pt; font-weight:bold;">'
                f'{config.COMPANY_NAME}</div>{sub_en}{_id_lines("ar", a)}'
                f'</td>')
        lside = "left" if layout == "logo_left" else "right"
        logo_cell = (f'<td width="38%" align="{lside}" style="width:38%;'
                     f' vertical-align:middle;">'
                     f'<div align="{lside}">{logo}</div></td>')
        row = (cells(info, logo_cell) if layout == "logo_left"
               else cells(logo_cell, info))
    else:
        ar_cell = (f'<td width="35%" align="right" style="width:35%;">'
                   f'<div align="right" style="font-size:14pt;'
                   f' font-weight:bold;">{config.COMPANY_NAME}</div>'
                   f'{_id_lines()}</td>')
        logo_cell = (f'<td width="30%" align="center" style="width:30%;">'
                     f'<div align="center">{logo}</div></td>')
        en_cell = (f'<td width="35%" align="left" style="width:35%;">'
                   f'<div align="left" style="font-size:14pt;'
                   f' font-weight:bold;">{name_en}</div>'
                   f'{_id_lines("en") if name_en else ""}</td>')
        row = cells(ar_cell, logo_cell, en_cell)
    return (f'<table class="lh" width="100%" cellspacing="0" cellpadding="4">'
            f'<tr>{row}</tr></table>')


def _header(doc_type, doc_no, date, extra="", show_meta=True):
    """الترويسة الموحدة بخصائص HTML صريحة (يدعمها محرك Qt للطباعة):
    ترويسة المصنع (`letterhead`) · خط فاصل · عنوان المستند في مربع
    ممتد بعرض الصفحة بخلفية رمادية فاتحة.
    """
    meta = ""
    if show_meta:
        meta = f'''
    {TBL_PLAIN}<tr>
      <td width="55%"></td>
      <td width="45%">
        {TBL}
          <tr><th>رقم المستند</th>
              <td>{en(doc_no)}</td></tr>
          <tr><th>التاريخ</th><td>{en(date)}</td></tr>
        </table>{extra}
      </td>
    </tr></table>'''
    return f"""
    {letterhead()}
    {_title_bar(doc_type)}{meta}
    """


def _title_bar(title):
    """شريط عنوان المستند وحده — بلا ترويسة المصنع."""
    return ('<table class="titlebar" width="100%" cellspacing="0"'
            f' cellpadding="6"><tr><td width="100%">{title}</td></tr></table>')


# 5.12.56: «البيان» داخل مربع بيانات المستند تحت «الوقت» — يلتفّ مع طوله
# ويتّسع المربع له، قصيراً كان أو طويلاً (بدل «ملاحظات» أسفل الورقة)
_DESC_TD = ("white-space:normal; word-wrap:break-word;"
            " line-height:1.5; font-weight:bold;")


def _desc_align(text):
    """القصير في الوسط كقيم المربع، والطويل (أسطر) من اليمين."""
    t = str(text or "").strip()
    return "center" if len(t) <= 40 and "\n" not in t else "right"


def _desc_html(text):
    """نص البيان مُؤمَّناً، وأسطره كما كُتبت."""
    t = str(text or "").strip()
    if not t:
        return ""
    return "<br/>".join(_esc(x) for x in t.splitlines() if x.strip()) \
        or _esc(t)


def _footer(notes=""):
    """تذييل نظيف: سطر ملاحظات اختياري + سطر توقيع واحد على اليسار.
    لا توقيعات متعددة ولا نصوص برمجية سفلية."""
    note_html = (f'<div class="note">ملاحظات: {notes}</div>'
                 if notes else "")
    stamp = getattr(config, "STAMP_PATH", None)
    stamp_img = (f'<img src="{Path(str(stamp)).as_uri()}" height="90"'
                 f' style="vertical-align:middle">'
                 if stamp and Path(str(stamp)).exists() else "")
    return f"""
    <br/>{note_html}
    <div style="text-align:left; padding-top:22px; font-size:10.5pt">
      {stamp_img} التوقيع: .............................
    </div>
    """


AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


_B64_RUN = None


def en(v):
    """يفرض الأرقام الإنجليزية (0-9) ويلغي الأرقام الهندية تماماً.

    5.11: المستند الطويل بصورٍ مضمّنة (base64) تُترك صوره كما هي — لا
    أرقام هندية فيها، والمرور عليها حرفاً حرفاً كان يجمّد الطباعة ثوانٍ."""
    s = str(v)
    if len(s) < 200000 or ";base64," not in s:
        return s.translate(AR_DIGITS)
    global _B64_RUN
    if _B64_RUN is None:
        import re
        _B64_RUN = re.compile(r"(;base64,[A-Za-z0-9+/=]+)")
    parts = _B64_RUN.split(s)
    return "".join(x if i % 2 else x.translate(AR_DIGITS)
                   for i, x in enumerate(parts))


def _rows(rows, date_col=None):
    """يبني صفوف الجدول مع تظليل الصفوف الفردية.

    `date_col` رقم عمود التاريخ ليأخذ صنف .dt (عرض 15% بلا كسر أسطر).
    """
    out = []
    for i, r in enumerate(rows):
        cls = ' class="alt"' if i % 2 else ""
        tds = "".join(
            f'<td class="{"dt" if date_col == j else "num"}">{en(c)}</td>'
            for j, c in enumerate(r))
        out.append(f"<tr{cls}>{tds}</tr>")
    return "".join(out)


def _w(v, d=2):
    """تنسيق رقمي موحّد بأرقام إنجليزية دائماً — منزلتان عشريتان
    نصفياً للأعلى في كل مستندات النظام (4.99). `d` باقٍ لتوافق
    المستدعين ولا يغيّر المنازل."""
    try:
        return en(_nf.f2(float(v)))
    except (TypeError, ValueError):
        return "—"


def _gw(v, d=2):
    """وزن مخزَّن بمكافئ 18 ← مطبوعاً بعيار المصنع.

    الورقة تخرج بنفس عيار الشاشة — وإلا قرأ العميل رقماً وقرأ
    المحاسب آخر للحركة نفسها.
    """
    from services import karat_view
    return _w(karat_view.g(v), d)


def _kunit():
    from services import karat_view
    return karat_view.unit()


def _karat_kw(kw):
    """عيار الطباعة: ما مرّرته الشاشة، وإلا عيار المصنع الفعّال."""
    from services import karat_view
    return int(kw.get("karat") or karat_view.active())


def _kactive():
    from services import karat_view
    return karat_view.active()


def _krate(v):
    """أجر الجرام بعيار المصنع — يتحرك عكس الوزن ليبقى حاصلهما ثابتاً."""
    from services import karat_view
    return karat_view.rate(v)


# ══════════════════════ قوالب المستندات ══════════════════════
_PTHUMB = {}


def _model_thumb(model_no, h=44, path=None):
    """صورة الموديل لخانته في الفاتورة (4.95) — **بخلفيةٍ شفافة** (4.96).

    كانت مصغّرةً JPEG: والصورة المفرّغة الخلفية (PNG شفاف) تُملأ بالأبيض،
    فتظهر مربعاً أبيض في سطرٍ مظلَّل. الآن PNG يحفظ الشفافية، والخلفية
    البيضاء المتصلة بحواف الصورة (صورة على ورقٍ أبيض) تصير شفافةً كذلك،
    وتُقصّ الحواف الفارغة — فتأخذ الصورة لون خانتها كأنها مرسومةٌ فيها.
    "" إن لم تكن له صورة."""
    try:
        import base64
        import io
        import os
        from PIL import Image, ImageDraw, ImageOps
        from models import models_catalog as mc
        # 5.12.52: `path` صورة سطر الفاتورة (بلا موديلٍ له صورة)
        p = path or (mc.image_path(model_no) if model_no else None)
        if p is None:
            return ""
        st = os.stat(p)
        key = (str(p), st.st_mtime_ns, st.st_size, int(h))
        uri = _PTHUMB.get(key)
        if uri is None:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGBA")
            # بضعفَي المقاس المطبوع: حادّةٌ على الورق، خفيفةٌ في الملف
            im.thumbnail((int(h) * 4, int(h) * 3))
            w, hh = im.size
            if im.getchannel("A").getextrema()[0] == 255:
                for xy in ((0, 0), (w - 1, 0), (0, hh - 1), (w - 1, hh - 1)):
                    px = im.getpixel(xy)
                    if px[3] and min(px[:3]) >= 222:
                        ImageDraw.floodfill(im, xy, (255, 255, 255, 0),
                                            thresh=42)
            box = im.getchannel("A").getbbox()
            if box:
                im = im.crop(box)
            buf = io.BytesIO()
            im.save(buf, "PNG", optimize=True)
            uri = ("data:image/png;base64,"
                   + base64.b64encode(buf.getvalue()).decode("ascii"))
            if len(_PTHUMB) > 300:
                _PTHUMB.clear()
            _PTHUMB[key] = uri
        return (f'<img src="{uri}" class="jv-ph" height="{int(h)}"'
                f' style="height:{int(h)}px;'
                ' max-width:100%; background:transparent; border:0;">')
    except Exception:
        return ""


def _tpl_invoice(conn, invoice_id):
    """فاتورة المبيعات/المرتجعات — الأعمدة تطابق شاشة إدخال الطقم حرفياً:
    م · الباركود · الوزن القائم · وزن الفصوص · وزن الأحجار ·
    الأحجار بعد الخصم · الوزن الصافي · الأجر · الإجمالي.
    """
    from models import invoices
    from services.accounting_engine import account_balance
    inv, items = invoices.get_invoice_full(conn, invoice_id)
    if not inv:
        raise ValueError("الفاتورة غير موجودة")
    cust = conn.execute("SELECT * FROM entities WHERE id=?",
                        (inv["customer_id"],)).fetchone()
    # 5.5: الفاتورة الضريبية بالأطقم ومرتجعها (إشعار دائن) — ورقتها الخاصة
    if (dict(inv).get("pricing") or ""):
        return _tpl_tax_invoice(conn, inv, items, cust)
    kind = "المبيعات" if inv["kind"] == "sale" else "المرتجعات"
    # 5.12.74: فاتورة المشتريات ومرتجعها — من المورد، فلا «مبيعات»
    _buy = invoices.trade_of(inv) == invoices.PURCHASE
    if _buy:
        kind = "مرتجع المشتريات" if inv["kind"] == "sale" else "المشتريات"
    _party = "اسم المورد" if _buy else "اسم العميل"
    # ══ الفاتورة الإلكترونية (المرحلة الثانية) ══
    # ما صدر له مستندٌ إلكتروني يُطبع بالعنوان الذي يشترطه نظام الفوترة
    # («فاتورة ضريبية» · «فاتورة ضريبية مبسطة» · «إشعار دائن») ومعه
    # رمز QR الموقّع والرقمان الضريبيان — لا بعنوان «المبيعات» العام.
    edoc = None
    try:
        from services.fatoora import ledger as _ft
        edoc = _ft.doc_for(conn, "invoices", invoice_id)
    except Exception:
        edoc = None
    if edoc is not None:
        kind = {("invoice", "standard"): "فاتورة ضريبية",
                ("invoice", "simplified"): "فاتورة ضريبية مبسطة",
                ("credit", "standard"): "إشعار دائن",
                ("credit", "simplified"): "إشعار دائن",
                ("debit", "standard"): "إشعار مدين",
                ("debit", "simplified"): "إشعار مدين"}.get(
                    (edoc["kind"], edoc["subtype"]), kind)

    # الأعمدة تطابق شاشة المبيعات تماماً، والجدول يبدأ من اليمين:
    # الباركود ← الذهب ← الفصوص ← الأحجار ← الأحجار بعد الخصم ←
    # الوزن المقيد ← الذهب القائم ← الأجر ← الإجمالي
    # الترتيب المعتمد من اليمين لليسار: الباركود · الوزن المقيد ·
    # الوزن القائم · الذهب · الفصوص · الأحجار · الأحجار بعد الخصم ·
    # الأجر · الأجور
    body_rows = ""
    # 5.12.74: الفاتورة العادية — 5.12.106: الباركود والعدد والوزن والعيار
    # والأجر والأجور فقط. تُبنى مع المفصّلة في صفحة المتصفح، وزرٌّ في شريط العارض يبدّل
    # بينهما (`browser_print`) — وتُفتح على نوعها المختار (`_by_layout`)
    simple_rows = ""
    t_reg = t_standing = t_gold = t_small = t_big = t_after = 0.0
    # 5.0: عمود «الماس» يظهر في الورقة متى كان في الفاتورة ماس — للعرض،
    # لا يدخل الوزن المقيد ولا الأجور. وبلا ماس تبقى الورقة كما كانت.
    _dia_on = any(float(it["diamond"] or 0) > 0 for it in items)
    t_dia = 0.0

    def _dcell(v):
        return [tdw(_w(v, 2) if v else "")] if _dia_on else []
    # 5.2.1: عدد الأطقم في صفّ اسم العميل — كل سطرٍ له وزن (لا «أجر فقط»)
    n_sets = t_pcs = 0
    for it in items:
        wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                          (it["work_order_id"],)).fetchone()
        if not (wo is not None and "is_service" in wo.keys()
                and wo["is_service"]):
            n_sets += 1
        _p = invoices.line_parts(it, wo)     # المكتوبة في السطر أو بطاقته
        gold, small, big, after, standing = (
            _p[k] for k in ("gold", "small", "big", "after", "standing"))
        reg = it["registered_weight"]
        if wo is not None and "is_service" in wo.keys() \
                and wo["is_service"]:
            # سطر «أجر فقط»: بيانه والمبلغ — بلا أوزان
            _nt = (it["line_note"] if "line_note" in it.keys() else "") or ""
            body_rows += "<tr>" + cells(
                tdw("—"), tdw("أجر فقط" + (f" — {_nt}" if _nt else "")),
                tdw(""), tdw(""), tdw(""), tdw(""), tdw(""), tdw(""),
                *_dcell(0), tdw("—"), tdw(_w(it["wages"], 2))) + "</tr>"
            simple_rows += _simple_wage_row(_nt, it["wages"])
            continue
        # الرقم التجميعي سجلٌّ واحد يحمل **الرصيد الكلي**، فطباعة
        # أعمدته كما هي تُظهر كل الرصيد بدل الوزن المُدخل في السطر.
        # لذلك نعرض وزن السطر نفسه: القائم = المقيد والذهب = المقيد.
        if wo and (wo["is_bulk"] or is_bulk_no(wo["work_order_no"])):
            standing = reg
            gold = reg
            small = big = after = 0.0
        t_reg += reg
        t_standing += standing
        t_gold += gold
        t_small += small
        t_big += big
        t_after += after
        _dv = float(it["diamond"] or 0)
        t_dia += _dv
        _mn = ((wo["model_no"] if wo and "model_no" in wo.keys() else "")
               or "—")
        # 4.95: صورة الموديل بدل رقمه — والرقم لمن لا صورة له
        _pic = _model_thumb(_mn) if _mn != "—" else ""
        if not _pic and wo:
            # 5.12.52: صورة السطر المحفوظة مع الفاتورة نفسها
            from models import line_photos as _lp
            _lpp = _lp.path_for(conn, invoice_id, wo["id"])
            _pic = _model_thumb(None, path=_lpp) if _lpp else ""
        body_rows += "<tr>" + cells(
            (f'<td align="center" style="padding:1px 2px;'
             f' background-clip:padding-box;">{_pic}</td>'
             if _pic else tdw(en(_mn))),
            tdw(en(shown_no(wo["work_order_no"]) if wo else "—")),
            tdw(_gw(reg)), tdw(_gw(standing)), tdw(_gw(gold)),
            tdw(_gw(small)), tdw(_gw(big)), tdw(_gw(after)),
            *_dcell(_dv),
            tdw(_w(_krate(it["wage_per_gram"]), 2)),
            tdw(_w(it["wages"], 2))) + "</tr>"
        _row, _np = _simple_row(it, wo)
        simple_rows += _row
        t_pcs += _np
    if not body_rows:
        body_rows = f'<tr><td {TD} colspan="9">لا توجد أصناف</td></tr>'
        simple_rows = f'<tr><td {TD} colspan="6">لا توجد أصناف</td></tr>'

    gold_bal = cash_bal = 0.0
    if cust:
        gold_bal, cash_bal = account_balance(conn, cust["account_id"])

    # نسب الأعمدة (المجموع 100%) — صريحةٌ لكل عمود (4.96): بالصورة في
    # خانة الموديل كان الجدول يتمدّد بعرضها فيُقصّ آخر أعمدته (الأجور)
    # عند الطباعة. والعناوين الطويلة على سطرين فلا تفرض عرضاً
    _u = _kunit()

    def _th(label, pct):
        return f'<th width="{pct}%" style="width:{pct}%;">{label}</th>'
    if _dia_on:
        # بالماس أحد عشر عموداً — ومجموعها 100 كما بدونه
        head_cells = cells(
            _th("الموديل", 9), _th("الباركود", 10),
            _th(f"الوزن المقيد<br/>{_u}", 10),
            _th(f"الوزن القائم<br/>{_u}", 9),
            _th("الذهب", 8), _th("الفصوص", 7), _th("الأحجار", 7),
            _th("الأحجار<br/>بعد الخصم", 9), _th("الماس", 8),
            _th("الأجر", 9), _th("الأجور", 14))
    else:
        head_cells = cells(
            _th("الموديل", 10), _th("الباركود", 11),
            _th(f"الوزن المقيد<br/>{_u}", 10),
            _th(f"الوزن القائم<br/>{_u}", 10),
            _th("الذهب", 9), _th("الفصوص", 8), _th("الأحجار", 8),
            _th("الأحجار<br/>بعد الخصم", 10), _th("الأجر", 9),
            _th("الأجور", 15))
    total_cells = cells(
        thw(""),
        thw("الإجمالي"), thw(_gw(t_reg)), thw(_gw(t_standing)),
        thw(_gw(t_gold)), thw(_gw(t_small)), thw(_gw(t_big)),
        thw(_gw(t_after)),
        *([thw(_w(t_dia, 2))] if _dia_on else []),
        thw("—"), thw(_w(inv["total_wages"], 2)))

    vat_block = ""
    if inv["vat_applied"]:
        vat_block = f'''
    {TBL}
      <tr><td {TH} width="70%">إجمالي الأجور قبل الضريبة</td>
          <td>{_w(inv['total_wages'], 2)}</td></tr>
      <tr><th>ضريبة القيمة المضافة (15%)</th>
          <td>{_w(inv['vat_amount'], 2)}</td></tr>
      <tr><td>الإجمالي شامل الضريبة</td>
          <td>{_w(inv['grand_total'], 2)}</td></tr>
    </table>'''

    # «من حساب» **لا يُطبع**: الفاتورة ورقةُ العميل، والمخزن الذي خرج
    # منه الذهب شأنٌ داخليٌّ للمصنع لا يعني العميل. يبقى في الشاشة وفي
    # القيد وكشف الحساب — ومن أراده فتح المستند لا الورقة.
    time_str = (inv["created_at"] or "")[11:19] or "—"
    # 5.12.56: البيان في المربع تحت الوقت — يلتفّ بطوله
    _desc = _desc_html(inv["description"] or "")
    _al = _desc_align(inv["description"] or "")
    desc_row = (f'<tr><th valign="top">البيان</th>'
                f'<td align="{_al}" style="border:1px solid #D3CCBC;'
                f' padding:5px 6px; {_DESC_TD} text-align:{_al};">'
                f'{_desc}</td></tr>' if _desc else "")
    # رمز QR لصور موديلات الفاتورة — يمين الورقة تحت عنوان المستند.
    # تحسين بصري بحت: تعذّره يعيد "" فتُطبع الفاتورة كما هي.
    # 5.12.111: مخفيٌّ افتراضاً — «⚙ عرض» يُظهره (`invoice_share.print_qr`)
    from services import invoice_share as _ishare
    from services import photo_qr
    qr_html = (photo_qr.qr_for_invoice(conn, invoice_id, inv["invoice_no"])
               if _ishare.print_qr(conn) else "")
    info = f'''
    {TBL_PLAIN}<tr>
      <td width="55%" valign="top" align="right"
          style="text-align:right;">{qr_html}</td>
      <td width="45%">
        {TBL}
          <tr><th>رقم الفاتورة</th>
              <td>{en(inv['invoice_no'])}</td></tr>
          <tr><th>التاريخ</th><td>{en(inv['invoice_date'])}</td></tr>
          <tr><th>الوقت</th><td>{en(time_str)}</td></tr>
          {desc_row}
        </table>
      </td>
    </tr></table>
    <table class="wide" width="100%" cellspacing="0" cellpadding="6">
      <tr><td {TH} width="18%">{_party}</td>
          <td style="text-align:right; border:1px solid #D3CCBC; padding:6px;
                     font-weight:bold; font-size:12pt;">
            {cust['name'] if cust else '—'}</td>
          <td {TH} width="13%">عدد الأطقم</td>
          <td width="9%" style="text-align:center; border:1px solid #D3CCBC;
                     padding:6px; font-weight:bold; font-size:12pt;">
            {en(n_sets)}</td></tr>
    </table>'''

    items_tbl = (f"{TBL}<tr>{head_cells}</tr>{body_rows}"
                 f"<tr>{total_cells}</tr></table>")
    items_tbl = _by_layout(conn, invoices.trade_of(inv), items_tbl,
                           _simple_table(simple_rows, t_pcs, t_reg,
                                         inv["total_wages"]))
    _wlbl = _by_layout(conn, invoices.trade_of(inv),
                       f"إجمالي الوزن (المقيد) — {_u}",
                       f"إجمالي الوزن — {_u}")
    body = f'''{info}{_fatoora_block(conn, inv, cust, edoc)}
    {items_tbl}
    {TBL}
      <tr><td {TH} width="70%">{_wlbl}</td>
          <td>{_gw(t_reg)}</td></tr>
      <tr><th>إجمالي الأجور</th>
          <td>{_w(inv['total_wages'], 2)}</td></tr>
      {_disc_rows(inv)}
      <tr><th>إجمالي الذهب الكلي في حسابكم بعد الفاتورة</th>
          <td>{_gw(gold_bal)}</td></tr>
      <tr><th>إجمالي الأجور الكلي في حسابكم بعد الفاتورة</th>
          <td>{_w(cash_bal, 2)}</td></tr>
    </table>
    {vat_block}
    '''
    return (_header(kind, inv["invoice_no"], inv["invoice_date"],
                    show_meta=False) + body
            + _footer(""))            # البيان في مربع البيانات أعلاه


def _simple_row(it, wo):
    """سطر الفاتورة العادية (5.12.106): الباركود · العدد · الوزن · العيار ·
    الأجر · الأجور — كشاشتها. الوزن والأجر **بعيار السطر** المكتوب بجانبهما
    (كما أُدخلا)، والإجمالي بعيار النظام. يعيد (السطر، عدده)."""
    from models import invoices
    from services import karat_view as kv
    k = int(it["karat"] or 0) or int(kv.active())
    n = invoices.line_pieces(it["pieces"], wo)
    return "<tr>" + cells(
        tdw(en(shown_no(wo["work_order_no"]) or "—") if wo else "—"),
        tdw(en(n) if n else "—"),
        tdw(_w(kv.g(it["registered_weight"], k), 2)), tdw(en(k)),
        tdw(_w(kv.rate(it["wage_per_gram"], k), 2)),
        tdw(_w(it["wages"], 2))) + "</tr>", n


def _simple_wage_row(note, wages):
    """سطر «أجر فقط» في الفاتورة العادية: بيانه ومبلغه."""
    return "<tr>" + cells(
        tdw("أجر فقط" + (f" — {note}" if note else "")), tdw("—"), tdw(""),
        tdw("—"), tdw("—"), tdw(_w(wages, 2))) + "</tr>"


def _simple_table(rows, pieces, reg18, wages):
    """جدول الفاتورة العادية برأسه وإجماليه — واحدٌ للفاتورة وللمجمّعة."""
    def th(label, pct):
        return f'<th width="{pct}%" style="width:{pct}%;">{label}</th>'
    head = cells(th("الباركود", 27), th("العدد", 10), th("الوزن (جم)", 18),
                 th("العيار", 10), th("الأجر/جم", 15), th("الأجور", 20))
    tot = cells(thw("الإجمالي"), thw(en(pieces) if pieces else "—"),
                thw(_gw(reg18)), thw(en(_kactive())), thw("—"),
                thw(_w(wages, 2)))
    return f"{TBL}<tr>{head}</tr>{rows}<tr>{tot}</tr></table>"


def _disc_rows(inv):
    """5.12.66: خصم الفاتورة تحت «إجمالي الأجور» — نقداً (ثم الصافي) أو
    وزناً (ثم الوزن الصافي). لا شيء إن لم يكن لها خصم."""
    keys = inv.keys()
    dc = float(inv["disc_cash"] or 0) if "disc_cash" in keys else 0.0
    dg = float(inv["disc_gold"] or 0) if "disc_gold" in keys else 0.0
    out = ""
    if dc:
        net = float(inv["grand_total"] or 0) - dc
        out += (f'<tr><th>الخصم (نقدي)</th><td>{_w(dc, 2)}</td></tr>'
                f'<tr><th>الصافي بعد الخصم</th>'
                f'<td><b>{_w(net, 2)}</b></td></tr>')
    if dg:
        netw = float(inv["total_weight"] or 0) - dg
        out += (f'<tr><th>الخصم (وزن) — {_kunit()}</th>'
                f'<td>{_gw(dg)}</td></tr>'
                f'<tr><th>الوزن الصافي بعد الخصم — {_kunit()}</th>'
                f'<td><b>{_gw(netw)}</b></td></tr>')
    return out


def _ent(conn, entity_id):
    e = conn.execute("SELECT * FROM entities WHERE id=?",
                     (entity_id,)).fetchone()
    return dict(e) if e else {}


# 5.12.24: بيانات الفاتورة فوق جدول الأصناف — جدولان صغيران خفيفان (عنوانٌ
# وقيمته) كجدولَي «رقم السند · التاريخ» في السند، وبجانبهما رمز QR
_MT_TH = ('style="background-color:#FAF7F0; color:#4A4031; font-weight:bold;'
          ' white-space:nowrap; padding:4px 8px; border:1px solid #E3DCCB;'
          ' text-align:right;"')
_MT_TD = ('style="text-align:right; padding:4px 8px; border:1px solid #E3DCCB;'
          ' color:#1f1f1f;"')


def _meta_tables(doc_pairs, party_pairs, side=""):
    """جدولا تفاصيل المستند جنباً إلى جنب — المستند (الرقم · التاريخ ·
    الوقت · الدفع) والأطراف (المشتري · الأرقام الضريبية) — بخلفيةٍ فاتحة
    وحدودٍ رقيقة، ورمز QR في عمودٍ جانبي."""
    def tbl(pairs):
        pairs = [(k, v) for k, v in pairs if v not in (None, "")]
        trs = "".join(f"<tr><td {_MT_TH} width=\"38%\">{k}</td>"
                      f"<td {_MT_TD}>{v}</td></tr>" for k, v in pairs)
        return ('<table width="100%" cellspacing="0" cellpadding="3"'
                ' style="border-collapse:collapse; font-size:9.5pt;'
                f' margin:0;">{trs}</table>')
    w = "43%" if side else "49%"
    side_td = (f'<td width="12%" align="center" style="vertical-align:middle;'
               f' text-align:center; padding:0 4px;">{side}</td>'
               if side else "")
    return (f'{TBL_PLAIN}<tr>'
            f'<td width="{w}" valign="top" style="vertical-align:top;">'
            f'{tbl(doc_pairs)}</td><td width="2%"></td>'
            f'<td width="{w}" valign="top" style="vertical-align:top;">'
            f'{tbl(party_pairs)}</td>{side_td}</tr></table>'
            '<div style="height:6px"></div>')


def _proof_pairs(conn, entity_id, b=None):
    """5.12.99: «نوع الإثبات» للمشتري سطراً بسيطاً — [(«سجل تجاري»،
    «100038377»)] — أو [] إن لم يُسجَّل له إثبات."""
    try:
        from services.fatoora import profile as _pf
        if b is None:
            b = _pf.buyer(conn, entity_id) if entity_id else None
        pr = _pf.buyer_proof(b or {})
    except Exception:
        pr = None
    return [(pr[0], en(pr[1]))] if pr else []


def _seller_vat(conn):
    """الرقم الضريبي للبائع: من بيانات المنشأة في «الربط مع الهيئة» — وإلا
    من الإعدادات. الفاتورة الضريبية لا تُطبع بلا رقم البائع الضريبي."""
    try:
        from services.fatoora import profile as _pf
        v = str(_pf.load(conn).get("vat") or "").strip()
        if v:
            return v
    except Exception:
        pass
    return str(getattr(config, "COMPANY_VAT_NUMBER", "") or "").strip()


def _clearance_note(edoc):
    """فاتورةٌ ضريبية (للشركات) لم تعتمدها الهيئة بعد: الهيئة تشترط أن
    تُسلَّم للمشتري بعد اعتمادها — فتُطبع النسخة قبلها بتنبيهٍ واضح."""
    try:
        if edoc is None or edoc["subtype"] != "standard":
            return ""
        st = edoc["status"]
    except Exception:
        return ""
    # «أُبلغت»: الهيئة أوقفت الاعتماد مؤقتاً فقُبلت بالإبلاغ (5.12.24)
    if st in ("cleared", "warning", "reported"):
        return ""
    msg = ("مرفوضة من الهيئة — لا تُسلَّم للمشتري؛ صحّح سبب الرفض وأعد "
           "إصدارها من «الربط مع الهيئة»"
           if st == "rejected" else
           "نسخةٌ قبل اعتماد الهيئة — تُسلَّم للمشتري بعد اعتمادها"
           " (تُعاد طباعتها برمز الهيئة)")
    return (f'<div style="border:1px solid #E0C48A; background:#FFF8E8;'
            f' color:#6B4E12; padding:5px 8px; margin:4px 0; font-size:9.5pt;'
            f' text-align:center;">⚠ {msg}</div>')


def _meta_grid(pairs, side=""):
    """تفاصيل المستند في جدولٍ واحدٍ صغير (5.5.1): زوجان في كل صف —
    بدل صناديق كبيرة متفرّقة أعلى الورقة. و`side` (رمز QR) في عمودٍ جانبي
    بارتفاع الجدول كله."""
    pairs = [(k, v) for k, v in pairs if v not in (None, "")]
    rows = [pairs[n:n + 2] for n in range(0, len(pairs), 2)]
    th = ('style="background-color:#F1ECE0; font-weight:bold;'
          ' white-space:nowrap; padding:3px 6px; border:1px solid #c9c2b0;"')
    td = ('style="text-align:right; padding:3px 6px;'
          ' border:1px solid #c9c2b0;"')
    body = ""
    for n, r in enumerate(rows):
        cells_ = ""
        for k, v in r:
            cells_ += f'<td {th} width="15%">{k}</td><td {td} width="29%">{v}</td>'
        if len(r) == 1:
            cells_ += f'<td {td} colspan="2"></td>'
        if side and n == 0:
            cells_ += (f'<td rowspan="{len(rows)}" width="12%" align="center"'
                       f' style="vertical-align:middle; padding:2px;">{side}'
                       '</td>')
        body += f"<tr>{cells_}</tr>"
    return ('<table width="100%" cellspacing="0" cellpadding="3"'
            ' style="border-collapse:collapse; font-size:9.5pt;'
            f' margin:4px 0 8px 0;">{body}</table>')


def _totals_box(rows, words=""):
    """الإجماليات في مربعٍ صغير على اليسار — والمبلغ كتابةً بجانبه."""
    th = ('style="background-color:#FAF7F0; color:#4A4031; font-weight:bold;'
          ' text-align:right; padding:4px 8px; border:1px solid #E3DCCB;"')
    td = 'style="padding:4px 8px; border:1px solid #E3DCCB;"'
    trs = ""
    for k, v, strong in rows:
        val = f"<b>{v}</b>" if strong else v
        trs += f"<tr><td {th}>{k}</td><td {td} width=\"38%\">{val}</td></tr>"
    box = ('<table width="100%" cellspacing="0" cellpadding="3"'
           f' style="border-collapse:collapse; font-size:10pt;">{trs}</table>')
    return (f"{TBL_PLAIN}<tr><td width=\"52%\" valign=\"top\""
            " style=\"padding:6px 0 0 12px; font-size:10pt;\">"
            f"{('فقط: ' + words) if words else ''}</td>"
            f"<td width=\"48%\" valign=\"top\">{box}</td></tr></table>")


def _line_gram_price(li, doc, k):
    """سعر جرام السطر بعياره (5.5.2) — ولسطرٍ قديمٍ بلا سعرٍ فسعر المستند
    محوَّلاً إلى عيار السطر."""
    try:
        gp = float(li["gold_price"] or 0)
    except (IndexError, KeyError):
        gp = 0.0
    if gp > 0:
        return gp
    try:
        g0 = float(doc["gold_price"] or 0)
        pk = int(doc["price_karat"] or 0) or int(k)
    except (IndexError, KeyError):
        return 0.0
    return round(g0 * int(k) / pk, 2) if pk else g0


def _tpl_tax_invoice(conn, inv, items, cust):
    """الفاتورة الضريبية/المبسطة بالأطقم (5.5) — أو مرتجعها «إشعار دائن».

    5.5.1: ترويسةٌ مرتّبة — جدول تفاصيل صغير واحد (الرقم والتاريخ والمشتري
    والأرقام الضريبية والتسعير والدفع) وبجانبه رمز QR، ثم الأسطر: الباركود · العدد · الوزن · العيار · سعر الجرام · الأجر (أو سعر الطقم) ·
    قيمة الذهب · الصافي — ثم الإجماليات في مربعٍ صغير.
    5.5.2: لا عمود «مصنعية» (الصافي يغني عنه)، وسعر الجرام لكل سطرٍ بعياره."""
    from models import tax_invoices as _ti
    from services import photo_qr
    from services.accounting_engine import account_balance
    inv = dict(inv)
    pricing = inv.get("pricing") or "wage"
    riyal = pricing in _ti.RIYAL
    piece = pricing == "piece"
    credit = inv["kind"] == "sale_return"
    edoc = None
    try:
        from services.fatoora import ledger as _ft
        edoc = _ft.doc_for(conn, "invoices", inv["id"])
    except Exception:
        edoc = None
    sub = inv.get("tax_subtype") or ""
    if sub not in ("standard", "simplified"):
        try:
            from services.fatoora import profile as _pf
            sub = ("standard" if _pf.buyer_is_b2b(
                _pf.buyer(conn, inv["customer_id"]) or {}) else "simplified")
        except Exception:
            sub = "simplified"
    std = sub == "standard"
    title = (("إشعار دائن — مرتجع مبيعات ضريبي"
              + ("" if std else " (مبسط)"))
             if credit else _ti.SUBTYPE_LABEL[sub])
    # 5.12.83: الفاتورة العادية (بلا ضريبة) — لا أعمدة ضريبة ولا أرقام
    # ضريبية ولا رمز QR، وعنوانها «فاتورة مبيعات»
    plain = not inv.get("vat_applied")
    if plain:
        std = False
        title = "مرتجع مبيعات" if credit else "فاتورة مبيعات"
    e = _ent(conn, inv["customer_id"])
    buyer = (inv.get("buyer_name") or "").strip() or e.get("name") or "—"
    u = _kunit()
    body_rows = ""
    t_w = t_gv = t_wg = 0.0
    n_pcs = 0
    free = bool(inv.get("free_lines"))
    if free:
        # 5.8.0: الإدخال اليدوي — السطر برقمه كما كُتب (لا بطاقة طقم)
        from models import tax_free as _tf
        items = []
        for ln in _tf.lines_of(conn, inv["id"]):
            items.append({"work_order_id": None, "karat": ln["karat"],
                          "registered_weight": ln["weight"],
                          "gold_value": ln["gold_value"],
                          "wages": ln["wages"], "pieces": ln["pieces"],
                          "piece_price": ln["piece_price"],
                          "gold_price": ln["gold_price"],
                          "wage_per_gram": ln["wage_per_gram"],
                          "_wo": {"model_no": ln["model_no"],
                                  "work_order_no": ln["wo_no"]}})
    else:
        items = conn.execute("SELECT * FROM invoice_items WHERE invoice_id=?"
                             " ORDER BY id", (inv["id"],)).fetchall()
    for i, it in enumerate(items, 1):
        it = dict(it)
        wo = it.get("_wo") or conn.execute(
            "SELECT * FROM work_orders WHERE id=?",
            (it["work_order_id"],)).fetchone()
        k = int(it.get("karat") or 0) or int(_kactive())
        reg = float(it["registered_weight"] or 0)
        gv = float(it.get("gold_value") or 0)
        wg = float(it["wages"] or 0)
        pcs = int(it.get("pieces") or 0)
        t_w += reg
        t_gv += gv
        t_wg += wg
        n_pcs += pcs
        from services import karat_view as _kv
        rate = (_w(it.get("piece_price") or 0, 2) if piece
                else _w(_kv.rate(it["wage_per_gram"], k), 2))
        if reg <= 0:
            # 5.12.88: «مبلغ فقط» — لا وزن له ولا عيار ولا سعر
            _nm = (it.get("line_note") or "").strip() or (
                "أجور" if wo is not None and not it.get("_wo") else
                (wo["work_order_no"] if wo else "أجور"))
            body_rows += "<tr>" + cells(
                tdw(en(i)), tdw(en(_nm)), tdw("—"), tdw("—"), tdw("—"),
                *([tdw("—")] if riyal else []), tdw("—"),
                *([tdw("—")] if riyal else []), tdw(_w(wg, 2)),
                *([] if plain else [tdw("—"), tdw("—")])) + "</tr>"
            continue
        body_rows += "<tr>" + cells(
            tdw(en(i)),
            tdw(en(shown_no(wo["work_order_no"]) if wo else "—")),
            tdw(en(pcs) if pcs else "—"), tdw(_w(_kv.g(reg, k), 2)),
            tdw(en(k)),
            *([tdw(_w(_line_gram_price(it, inv, k), 2))] if riyal else []),
            tdw(rate),
            *([tdw(_w(gv, 2))] if riyal else []),
            tdw(_w(gv + wg, 2)),
            *([] if plain else [
                tdw(_w(_ti.doc_vat(gv + wg), 2)),
                tdw(_w(round(gv + wg + _ti.doc_vat(gv + wg), 2), 2))])
        ) + "</tr>"

    def _th(label, pct):
        return f'<th width="{pct}%" style="width:{pct}%;">{label}</th>'
    # 5.8.1: «رقم الباركود/الصنف» ولا عمود موديل
    # 5.12.24: الضريبة بعد الأجور ثم «شامل الضريبة» — كما في الشاشة
    rate_h = en(f"{float(inv.get('vat_rate') or config.VAT_RATE) * 100:g}")
    if plain:
        wd = ((4, 18, 7, 10, 7, 12, 12, 14, 16) if riyal
              else (4, 26, 9, 14, 9, 17, 21))
    elif riyal:
        wd = (4, 13, 6, 9, 6, 9, 9, 10, 11, 10, 13)
    else:
        wd = (4, 18, 7, 10, 7, 11, 13, 13, 17)
    labels = (["م", "رقم الباركود/الصنف", "العدد",
               "وزن المرتجع" if credit else "الوزن", "العيار"]
              + (["سعر الجرام"] if riyal else [])
              + ["سعر الطقم" if piece else "الأجر/جم"]
              + (["قيمة الذهب"] if riyal else [])
              + ((["المبلغ" if riyal else "الأجور"]) if plain else
                 ["قبل الضريبة" if riyal else "الأجور",
                  f"الضريبة {rate_h}%", "شامل الضريبة"]))
    head = cells(*[_th(lb, w_) for lb, w_ in zip(labels, wd)])
    net = round(float(inv["total_wages"] or 0)
                + float(inv.get("gold_value") or 0), 2)
    disc = round(float(inv.get("discount") or 0), 2)
    vat = float(inv["vat_amount"] or 0)
    grand = float(inv["grand_total"] or 0)
    # سطر الإجمالي: ضريبة المستند وشامله (بلا خصمٍ نقدي) — ومع الخصم تظهر
    # في مربع الإجماليات أسفل الجدول لا هنا
    tot = cells(thw(""), thw("الإجمالي"), thw(en(n_pcs or "—")),
                thw(_gw(t_w) + f"<br/><small>{u}</small>"), thw(""),
                *([thw("")] if riyal else []), thw(""),
                *([thw(_w(t_gv, 2))] if riyal else []),
                thw(_w(t_gv + t_wg, 2)),
                *([] if plain else [
                    thw(_w(vat, 2) if not disc else ""),
                    thw(_w(grand, 2) if not disc else "")]))
    time_str = (inv.get("created_at") or "")[11:16]
    # سعر الجرام صار لكل سطرٍ بعياره (5.5.2) — في عمود الجدول لا في الرأس.
    # 5.8.5: نوع التسعير لا يُطبع على الفاتورة (طلب المالك) — شأنٌ داخلي
    # 5.12.24: جدولان خفيفان — المستند (الرقم · التاريخ · الوقت)
    # والأطراف (المشتري · رقمه الضريبي · رقم البائع الضريبي)
    doc_pairs = [("رقم الفاتورة", en(inv["invoice_no"])),
                 ("التاريخ", en(inv["invoice_date"])),
                 ("الوقت", en(time_str or "—"))]
    party_pairs = [("المشتري", buyer)]
    party_pairs += _proof_pairs(conn, inv["customer_id"])
    if std:
        party_pairs.append(("الرقم الضريبي للمشتري",
                            en(e.get("vat_number") or "—")))
    elif (inv.get("buyer_phone") or "").strip():
        party_pairs.append(("الجوال", en(inv["buyer_phone"])))
    if not plain:
        party_pairs.append(("الرقم الضريبي للبائع",
                            en(_seller_vat(conn) or "—")))
    if credit:
        ref = conn.execute("SELECT invoice_no, invoice_date FROM invoices"
                           " WHERE id=?", (inv.get("ref_invoice_id"),)
                           ).fetchone()
        if ref or not plain:         # المرتجع العادي بلا فاتورةٍ أصلية
            doc_pairs.append(("على الفاتورة",
                              en(f"{ref[0]} — {ref[1]}") if ref else "—"))
        if not plain:
            party_pairs.append(("سبب الإشعار", inv.get("tax_reason")
                                or inv.get("description") or "—"))
    # 5.12.100: «طريقة الدفع» لا تُطبع على الفاتورة الضريبية (طلب صاحب
    # النظام) — الفاتورة على الحساب، والسداد بسنده
    # 5.12.56: البيان في مربع المستند تحت الوقت (يلتفّ بطوله) — إلا إن كان
    # هو سبب الإشعار المطبوع في جدول الأطراف
    _note = (inv.get("description") or "").strip()
    if _note and (plain or not (
            credit and _note == (inv.get("tax_reason") or "").strip())):
        doc_pairs.append(("البيان", f'<div align="{_desc_align(_note)}" '
                                    f'style="{_DESC_TD} text-align:'
                                    f'{_desc_align(_note)};">'
                                    f'{_desc_html(_note)}</div>'))
    qr = ""
    if edoc is None and (inv.get("qr_base64") or ""):
        uri = photo_qr.qr_png_data_uri(inv["qr_base64"], box_size=3,
                                       border=1)
        if uri:
            qr = (f'<img src="{uri}" style="width:24mm; height:24mm;"'
                  ' width="92" height="92"/>')
    rate_pct = en(f"{float(inv.get('vat_rate') or config.VAT_RATE) * 100:g}")
    rows = ([("الإجمالي قبل الخصم", _w(net, 2), False),
             ("خصم نقدي" + (" مردود" if credit else ""), _w(disc, 2), False),
             ("الإجمالي الخاضع للضريبة", _w(net - disc, 2), False)]
            if disc else [("الإجمالي قبل الضريبة", _w(net, 2), False)])
    if plain:
        rows = ([("الإجمالي قبل الخصم", _w(net, 2), False),
                 ("خصم نقدي", _w(disc, 2), False)] if disc else [])
        rows.append(("الإجمالي", _w(grand, 2), True))
    else:
        rows += [(f"ضريبة القيمة المضافة {rate_pct}%", _w(vat, 2), False),
                 ("الإجمالي شامل الضريبة", _w(grand, 2), True)]
    if not riyal and cust:
        g, c = account_balance(conn, cust["account_id"])
        rows += [(f"الذهب بالوزن على الحساب ({u})", _gw(t_w), False),
                 ("رصيد الذهب بعد الفاتورة", _gw(g), False),
                 ("رصيد النقد بعد الفاتورة", _w(c, 2), False)]
    body = (_meta_tables(doc_pairs, party_pairs, qr)
            + _clearance_note(edoc) + _fatoora_block(conn, inv, cust, edoc)
            + f"{TBL}<tr>{head}</tr>{body_rows}<tr>{tot}</tr></table>"
            + _totals_box(rows, tafqeet(grand)))
    # البيان في مربع المستند أعلاه — لا يُكرَّر أسفل الورقة (5.12.56)
    return (_header(title, inv["invoice_no"], inv["invoice_date"],
                    show_meta=False) + body + _footer(""))


def _tpl_set_purchase(conn, doc_id):
    """فاتورة المشتريات الضريبية بالأطقم (5.5) — أو مرتجعها — بالترويسة
    المرتّبة نفسها (5.5.1)."""
    from models import set_purchases as _sp
    from models import tax_invoices as _ti
    from services import karat_view as _kv
    d = _sp.get(conn, doc_id)
    if not d:
        raise ValueError("المستند غير موجود")
    pricing = d["pricing"] or "wage"
    riyal = pricing in _ti.RIYAL
    piece = pricing == "piece"
    ret = d["kind"] == "purchase_return"
    # 5.12.83: فاتورة المشتريات العادية — بلا ضريبة ولا أرقام ضريبية
    plain = bool(d.get("plain"))
    u = _kunit()
    rows = ""
    t_w = 0.0
    n_pcs = 0
    for li in d["lines"]:
        k = int(li["karat"] or 0) or int(_kactive())
        t_w += float(li["registered_weight"] or 0)
        n_pcs += int(li["pieces"] or 0)
        rate = (_w(li["piece_price"], 2) if piece
                else _w(_kv.rate(li["wage_per_gram"], k), 2))
        if float(li["registered_weight"] or 0) <= 0:
            # 5.12.88: «مبلغ فقط» — لا وزن له ولا عيار ولا سعر
            rows += "<tr>" + cells(
                tdw(en(li["line_no"])), tdw(en(li["wo_no"])), tdw("—"),
                tdw("—"), tdw("—"), *([tdw("—")] if riyal else []), tdw("—"),
                *([tdw("—")] if riyal else []), tdw(_w(li["net"], 2)),
                *([] if plain else [tdw("—"), tdw("—")])) + "</tr>"
            continue
        rows += "<tr>" + cells(
            tdw(en(li["line_no"])), tdw(en(li["wo_no"])),
            tdw(en(li["pieces"] or "—")),
            tdw(_w(_kv.g(li["registered_weight"], k), 2)), tdw(en(k)),
            *([tdw(_w(_line_gram_price(li, d, k), 2))] if riyal else []),
            tdw(rate),
            *([tdw(_w(li["gold_value"], 2))] if riyal else []),
            tdw(_w(li["net"], 2)),
            *([] if plain else [
                tdw(_w(_ti.doc_vat(li["net"]), 2)),
                tdw(_w(round(float(li["net"] or 0)
                             + _ti.doc_vat(li["net"]), 2), 2))])) + "</tr>"
    # 5.8.1: «رقم الباركود/الصنف» ولا عمود موديل
    # 5.12.24: الضريبة بعد الأجور ثم «شامل الضريبة»
    rate_h = en(f"{float(d['vat_rate'] or config.VAT_RATE) * 100:g}")
    head = cells(thw("م"), thw("رقم الباركود/الصنف"), thw("العدد"),
                 thw("وزن المرتجع" if ret else "الوزن"),
                 thw("العيار"),
                 *([thw("سعر الجرام")] if riyal else []),
                 thw("سعر الطقم" if piece else "الأجر/جم"),
                 *([thw("قيمة الذهب")] if riyal else []),
                 *([thw("المبلغ" if riyal else "الأجور")] if plain else
                   [thw("قبل الضريبة" if riyal else "الأجور"),
                    thw(f"الضريبة {rate_h}%"), thw("شامل الضريبة")]))
    tot = cells(thw(""), thw("الإجمالي"), thw(en(n_pcs or "—")),
                thw(_gw(t_w) + f"<br/><small>{u}</small>"), thw(""),
                *([thw("")] if riyal else []), thw(""),
                *([thw(_w(d["gold_value"], 2))] if riyal else []),
                thw(_w(d["net"], 2)),
                *([] if plain else [
                    thw(_w(d["vat"], 2) if not float(d.get("discount") or 0)
                        else ""),
                    thw(_w(d["total"], 2) if not float(d.get("discount") or 0)
                        else "")]))
    e = _ent(conn, d["supplier_id"])
    # 5.12.24: جدولان خفيفان — المستند والأطراف
    doc_pairs = [("رقم المستند", en(d["doc_no"] or f"#{doc_id}")),
                 ("التاريخ", en(d["doc_date"])),
                 ("فاتورة المورد", en(d["supplier_inv_no"] or "—"))]
    party_pairs = [("المورد", e.get("name") or "—")]
    if not plain:
        party_pairs += [
            ("الرقم الضريبي للمورد", en(e.get("vat_number") or "—")),
            ("الرقم الضريبي للمنشأة", en(_seller_vat(conn) or "—"))]
    # 5.8.5: نوع التسعير لا يُطبع على الفاتورة (طلب المالك)
    # 5.12.100: «طريقة الدفع» لا تُطبع (طلب صاحب النظام)
    if ret and not plain:
        doc_pairs.append(("على الفاتورة", en(d.get("ref_no") or "—")))
        party_pairs.append(("سبب المرتجع", d.get("reason") or "—"))
    sup_acc = conn.execute("SELECT account_id FROM entities WHERE id=?",
                           (d["supplier_id"],)).fetchone()
    rate_pct = en(f"{float(d['vat_rate'] or config.VAT_RATE) * 100:g}")
    disc = round(float(d.get("discount") or 0), 2)
    trows = ([("الإجمالي قبل الخصم", _w(d["net"], 2), False),
              ("خصم نقدي" + (" مردود" if ret else " من المورد"),
               _w(disc, 2), False),
              ("الإجمالي الخاضع للضريبة", _w(d["net"] - disc, 2), False)]
             if disc else
             [("الإجمالي قبل الضريبة", _w(d["net"], 2), False)])
    if plain:
        trows = ([("الإجمالي قبل الخصم", _w(d["net"], 2), False),
                  ("خصم نقدي" + (" مردود" if ret else " من المورد"),
                   _w(disc, 2), False)]
                 if disc else [])
    else:
        trows += [(("ضريبة مدخلات تُعكس" if ret else "ضريبة المدخلات")
                  + f" {rate_pct}%", _w(d["vat"], 2), False)]
    trows += [("يُنقص من رصيد المورد" if ret else "المستحق للمورد",
               _w(d["total"], 2), True)]
    title = ("مرتجع مشتريات" if plain and ret else
             "فاتورة مشتريات" if plain else
             "مرتجع مشتريات ضريبي" if ret else "فاتورة مشتريات ضريبية")
    return (_header(title, d["doc_no"] or f"#{doc_id}", d["doc_date"],
                    show_meta=False) + _meta_tables(doc_pairs, party_pairs)
            + f"{TBL}<tr>{head}</tr>{rows}<tr>{tot}</tr></table>"
            + _totals_box(trows, tafqeet(d["total"]))
            + _balances_after(conn, d["entry_id"],
                              [sup_acc[0]] if sup_acc else [])
            + _footer(d.get("notes") or ""))


def _fatoora_block(conn, inv, cust, edoc):
    """رمز QR الموقّع والبيانات الضريبية — لمستندٍ إلكتروني صدر فقط."""
    if edoc is None:
        return ""
    try:
        from services import photo_qr
        from services.fatoora import ledger as _ft
        from services.fatoora import profile as _pf
        prof = _pf.load(conn)
        qr = edoc["cleared_qr"] or edoc["qr"]
        uri = photo_qr.qr_png_data_uri(qr, box_size=3, border=1)
        img = (f'<img src="{uri}" style="width:40mm; height:40mm;'
               f' max-height:none;" width="150" height="150"/>'
               if uri else '<div class="note">رمز QR</div>')
        rows = [("الرقم الضريبي للمنشأة", en(prof.get("vat", ""))),
                ("السجل التجاري", en(prof.get("crn", "")))]
        if edoc["subtype"] == "standard":
            b = _pf.buyer(conn, inv["customer_id"]) or {}
            rows += [("الرقم الضريبي للمشتري", en(b.get("vat", ""))),
                     ("عنوان المشتري", f"{en(b.get('building', ''))} "
                      f"{b.get('street', '')}، {b.get('district', '')}، "
                      f"{b.get('city', '')} {en(b.get('postal', ''))}")]
        if edoc["kind"] == "credit":
            import re
            refs = re.findall(r"<cac:InvoiceDocumentReference>\s*<cbc:ID>"
                              r"([^<]+)</cbc:ID>", edoc["xml"])
            if refs:
                rows.append(("إشعارٌ للفاتورة", en("، ".join(refs))))
        rows += [("عدّاد الفاتورة (ICV)", en(str(edoc["icv"]))),
                 ("حالتها لدى الهيئة",
                  _ft.STATUS_LABELS.get(edoc["status"], edoc["status"]))]
        trs = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
        return f'''
    {TBL_PLAIN}<tr>
      <td width="68%" valign="top">{TBL}{trs}</table></td>
      <td width="32%" align="center" valign="middle"
          style="text-align:center;">{img}</td>
    </tr></table>'''
    except Exception:
        return ""


def _tpl_voucher(conn, voucher_id):
    """سند القبض/الصرف — جدولان فقط (ذهب · نقد) بأسطر متعددة الأعيرة،
    بلا تفقيط وبلا جدول طريقة الدفع. خانة التفاصيل تبقى فارغة إلا إذا
    كتب المستخدم بياناً لذلك السطر، و«وذلك مقابل» تعرض بيان السند العام.
    """
    from models.vouchers import voucher_lines
    from services.accounting_engine import account_balance
    v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                     (voucher_id,)).fetchone()
    if not v:
        raise ValueError("السند غير موجود")
    is_receipt = v["kind"] == "receipt"
    kind = "سند قبض" if is_receipt else "سند صرف"
    lead = "استلمنا من المكرم" if is_receipt else "صرفنا للمكرم"

    party, acc_no, acc_ref = "—", "—", None
    if v["customer_id"]:
        e = conn.execute(
            "SELECT e.name, e.account_id, a.code FROM entities e"
            " LEFT JOIN accounts a ON a.id=e.account_id WHERE e.id=?",
            (v["customer_id"],)).fetchone()
        if e:
            party, acc_no, acc_ref = e["name"], e["code"] or "—", e["account_id"]
    elif v["target_account_id"]:
        a = conn.execute("SELECT name, code, id FROM accounts WHERE id=?",
                         (v["target_account_id"],)).fetchone()
        if a:
            party, acc_no, acc_ref = a["name"], a["code"], a["id"]

    g_bal = c_bal = 0.0
    if acc_ref:
        g_bal, c_bal = account_balance(conn, acc_ref)

    def side(val):
        return "مدين" if val > 0 else ("دائن" if val < 0 else "متوازن")

    rows = voucher_lines(conn, voucher_id)
    time_str = (v["created_at"] or "")[11:19] or "—"

    # ── جدول الذهب: سطر لكل عيار ──
    gold_rows, tot_w, tot_e = "", 0.0, 0.0
    for r in rows:
        if r["line_kind"] != "gold":
            continue
        tot_w += r["gold_weight"]
        tot_e += r["gold_equiv18"]
        # التفاصيل فارغة إلا إذا كتب المستخدم بياناً لهذا السطر
        gold_rows += "<tr>" + cells(
            tdw(r["line_notes"] or "", 40, "right"),
            tdw(_w(r["gold_weight"]), 20),
            tdw(en(r["gold_karat"]), 15),
            tdw(_gw(r["gold_equiv18"]), 25)) + "</tr>"
    if v["disc_gold"]:
        gold_rows += "<tr>" + cells(
            tdw("خصم وزني", 40, "right"),
            tdw(_gw(v["disc_gold"]), 20),
            tdw(en(str(_kactive())), 15),
            tdw(_gw(v["disc_gold"]), 25)) + "</tr>"
    gold_block = ""
    if gold_rows:
        gold_block = f'''
    {TBL}
      <tr>{cells(thw("التفاصيل", 40), thw("الوزن القائم", 20),
                 thw("العيار", 15),
                 thw(f"وزن الذهب المعتمد ({_kunit()})", 25))}</tr>
      {gold_rows}
      <tr>{cells(thw("الإجمالي", 40), thw(_w(tot_w), 20),
                 thw("—", 15), thw(_gw(tot_e), 25))}</tr>
    </table>'''

    # ── جدول النقد ──
    cash_rows, tot_c = "", 0.0
    for r in rows:
        if r["line_kind"] != "cash":
            continue
        tot_c += r["cash_amount"]
        cash_rows += "<tr>" + cells(
            tdw(r["line_notes"] or "", 45, "right"),
            tdw("ريال سعودي", 30), tdw(_w(r["cash_amount"], 2), 25)) + "</tr>"
    if v["disc_cash"]:
        cash_rows += "<tr>" + cells(
            tdw("خصم نقدي", 45, "right"), tdw("ريال سعودي", 30),
            tdw(_w(v["disc_cash"], 2), 25)) + "</tr>"
    if v["net_diff"]:
        cash_rows += "<tr>" + cells(
            tdw("فرق الصافي", 45, "right"), tdw("ريال سعودي", 30),
            tdw(_w(v["net_diff"], 2), 25)) + "</tr>"
    cash_block = ""
    if cash_rows:
        cash_block = f'''
    {TBL}
      <tr>{cells(thw("التفاصيل", 45), thw("العملة", 30),
                 thw("المبلغ", 25))}</tr>
      {cash_rows}
      <tr>{cells(thw("الإجمالي", 45), thw("—", 30),
                 thw(_w(tot_c, 2), 25))}</tr>
    </table>'''

    sig_right = "توقيع المحاسب" if is_receipt else "توقيع المدير / المحاسب"
    info_cells = cells(
        f'''<td width="49%" style="vertical-align:top;">{TBL}
          <tr><th>رقم السند</th>
              <td>{en(v["voucher_no"] or voucher_id)}</td></tr>
          <tr><th>رقم الحساب</th><td>{en(acc_no)}</td></tr>
        </table></td>''',
        '<td width="2%"></td>',
        f'''<td width="49%" style="vertical-align:top;">{TBL}
          <tr><th>التاريخ</th>
              <td>{en(v["voucher_date"])}</td></tr>
          <tr><th>الوقت</th><td>{en(time_str)}</td></tr>
        </table></td>''')
    box_cells = cells(
        f'<td {TH} width="25%">وزن الذهب ({_kunit()})</td>',
        f'''<td align="center" style="text-align:center;
            border:1px solid #D3CCBC; padding:4px; font-size:12pt;
            font-weight:bold; width:25%;">{_gw(v["gold_equiv18"])}</td>''',
        f'<td {TH} width="25%">ريال سعودي</td>',
        f'''<td align="center" style="text-align:center;
            border:1px solid #D3CCBC; padding:4px; font-size:12pt;
            font-weight:bold; width:25%;">{_w(v["cash_amount"], 2)}</td>''')
    sig_cells = cells(
        f'''<td width="50%" align="center"
            style="text-align:center;">{sig_right}</td>''',
        '<td width="50%" align="center" style="text-align:center;">'
        'توقيع المستلم</td>')

    body = f'''
    {TBL_PLAIN}<tr>{info_cells}</tr></table>

    <table class="wide" width="100%" cellspacing="0" cellpadding="6">
      <tr>{box_cells}</tr>
    </table>

    <table class="wide" width="100%" cellspacing="0" cellpadding="6">
      <tr><td {TH} width="22%">{lead}</td>
          <td style="text-align:right; border:1px solid #D3CCBC; padding:8px;
                     font-weight:bold; font-size:12pt;">{party}</td></tr>
    </table>
    {gold_block}{cash_block}

    <table class="wide" width="100%" cellspacing="0" cellpadding="6">
      <tr><td {TH} width="22%">وذلك مقابل</td>
          <td style="text-align:right; border:1px solid #D3CCBC; padding:8px;">
            {v["notes"] or ""}</td></tr>
    </table>

    {TBL}
      <tr><td {TH} width="60%">رصيدكم الجديد للنقدية هو</td>
          <td>{_w(abs(c_bal), 2)}</td><td>{side(c_bal)}</td></tr>
      <tr><th>رصيدكم الجديد للذهب هو</th>
          <td>{_gw(abs(g_bal))}</td><td>{side(g_bal)}</td></tr>
    </table>

    <table class="sig" width="100%" cellspacing="0" cellpadding="6">
      <tr>{sig_cells}</tr>
    </table>
    '''
    return (_header(kind, v["voucher_no"] or f"#{voucher_id}",
                    v["voucher_date"], show_meta=False) + body)


def _balances_after(conn, entry_id, account_ids, title="الرصيد بعد العملية"):
    """جدول «الرصيد بعد العملية» — كما في فاتورة المبيعات والمرتجعات.

    الرصيد **حتى هذا القيد بعينه** لا رصيد اليوم: الورقة تُطبع بعد شهر
    فتبقى تقول ما كان بعد العملية نفسها. والترتيب بالتاريخ ثم بمفتاح
    الترتيب — كما يُحسب كشف الحساب — فيطابق رقمُ الورقة رقمَ الكشف.
    """
    if not entry_id or not account_ids:
        return ""
    e = conn.execute("SELECT entry_date, COALESCE(sort_key, id) k FROM"
                     " journal_entries WHERE id=?", (entry_id,)).fetchone()
    if not e:
        return ""
    u = _kunit()
    rows = ""
    for aid in list(dict.fromkeys(account_ids))[:4]:
        acc = conn.execute(
            "SELECT a.code, a.name, e.name ename FROM accounts a"
            " LEFT JOIN entities e ON e.account_id=a.id AND e.is_deleted=0"
            " WHERE a.id=?", (aid,)).fetchone()
        if not acc:
            continue
        b = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
            " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
            " FROM journal_lines l JOIN journal_entries j ON j.id=l.entry_id"
            " WHERE l.account_id=? AND j.is_deleted=0 AND (j.entry_date<?"
            " OR (j.entry_date=? AND COALESCE(j.sort_key, j.id)<=?))",
            (aid, e["entry_date"], e["entry_date"], e["k"])).fetchone()
        name = acc["ename"] or f"{acc['code']} — {acc['name']}"
        rows += (f'<tr><td {TH} width="70%">رصيد الذهب في حساب {name}'
                 f' ({u})</td><td>{_gw(b["g"])}</td></tr>'
                 f'<tr><th>رصيد النقد في حساب {name}</th>'
                 f'<td>{_w(b["c"], 2)}</td></tr>')
    if not rows:
        return ""
    return (f'<div class="note" style="margin-top:6px"><b>{title}</b></div>'
            f'{TBL}{rows}</table>')


def _tpl_journal(conn, entry_id):
    """قالب القيد اليومي (5.12.60) — العملية كما أُدخلت فقط.

    • جدول القيد بعيار الذهب المُدخل (24 مثلاً) وحده: لا مكافئ بعيار
      المصنع، ولا إجماليات، ولا أرصدة بعد القيد.
    • البيان في لوحة أسفل الجدول.
    القيد في الدفتر بمكافئ 18 كما هو — هذا عرضٌ للورقة فقط.
    """
    from models import journal as _jr
    from services import gold_math
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (entry_id,)).fetchone()
    if not e:
        raise ValueError("القيد غير موجود")
    lines = conn.execute(
        "SELECT l.*, a.code, a.name FROM journal_lines l"
        " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
        " ORDER BY l.id", (entry_id,)).fetchall()
    ke = int(_jr.entry_karat(conn, entry_id) or _kactive())
    has_gold = any((l["gold_debit"] or 0) or (l["gold_credit"] or 0)
                   for l in lines)
    has_cash = any((l["cash_debit"] or 0) or (l["cash_credit"] or 0)
                   for l in lines)

    def _g(v):
        return _w(gold_math.from_base_karat(v or 0, ke), 2) if v else ""

    def _c(v):
        return _w(v, 2) if v else ""

    head = ["الحساب"]
    if has_gold:
        head += ["العيار", f"مدين ذهب عيار {ke}", f"دائن ذهب عيار {ke}"]
    if has_cash or not has_gold:
        head += ["مدين نقد", "دائن نقد"]
    rows = []
    for l in lines:
        r = [f"{l['code']} — {l['name']}"]
        if has_gold:
            gl = (l["gold_debit"] or 0) or (l["gold_credit"] or 0)
            r += [f"{ke}" if gl else "", _g(l["gold_debit"]),
                  _g(l["gold_credit"])]
        if has_cash or not has_gold:
            r += [_c(l["cash_debit"]), _c(l["cash_credit"])]
        rows.append(tuple(r))
    ths = "".join(f"<th>{h}</th>" for h in head)

    # ── البيان في لوحة أسفل الجدول ──
    desc_txt = (e["user_note"] or e["description"] or "").strip()
    _desc = _desc_html(desc_txt)
    _al = _desc_align(desc_txt)
    panel = (f'{TBL}<tr><th>البيان</th></tr>'
             f'<tr><td align="{_al}" style="border:1px solid #D3CCBC;'
             f' padding:8px 10px; {_DESC_TD} text-align:{_al};">'
             f'{_desc}</td></tr></table>' if _desc else "")
    body = f"""
    {TBL}
      <tr>{ths}</tr>
      {_rows(rows)}
    </table>
    {panel}
    """
    return (_header("قيد يومية", e["doc_no"] or f"#{entry_id}",
                    e["entry_date"])
            + body + _footer(""))


def _tpl_melting(conn, op_id):
    op = conn.execute("SELECT * FROM melting_ops WHERE id=?",
                      (op_id,)).fetchone()
    if not op:
        raise ValueError("المستند غير موجود")
    label = melting.KIND_LABELS.get(op["kind"], "عملية صب وتصفية")
    rows = [(f"عيار {l['karat']}", _w(l["weight"]), _gw(l["equiv18"]))
            for l in melting.op_lines(conn, op_id)]
    if not rows:
        rows = [("—", "—", _gw(op["equiv18"]))]
    body = f"""
    <table class="items">
      <tr><th>العيار</th><th>الوزن الفعلي (جم)</th><th>المعادل ({_kunit()})</th></tr>
      {_rows(rows)}
      <tr class="total"><td class="num">الإجمالي</td><td class="num">—</td>
        <td class="num">{_gw(op['equiv18'])}</td></tr>
    </table><br/>
    <div class="note">المعادل بالعيار المعتمد: الوزن الفعلي × العيار ÷
      {_kactive()}.</div>
    """
    return (_header(label, op["op_no"] or f"#{op_id}", op["op_date"])
            + body + _footer(op["notes"] or ""))


def _purchase_party(conn, p):
    """المورد للآجل، والصندوق أو البنك للمدفوع — ما تغيّر رصيده بالفاتورة."""
    mode = (p["pay_mode"] if "pay_mode" in p.keys() else "") or "credit"
    if mode == "credit":
        r = conn.execute("SELECT account_id FROM entities WHERE id=?",
                         (p["supplier_id"],)).fetchone()
        return [r[0]] if r else []
    code = {"cash": "1400", "bank": "1500"}.get(mode)
    r = conn.execute("SELECT id FROM accounts WHERE code=?",
                     (code,)).fetchone()
    return [r[0]] if r else []


def _tpl_purchase(conn, pid):
    """فاتورة المورد كما قُيّدت: رقمها لدى المورد ورقمه الضريبي،
    والمعالجة الضريبية، والحساب المحمَّل، والصافي والضريبة والإجمالي."""
    from models import purchases as _pu
    p = conn.execute(
        "SELECT p.*, a.code acc_code, a.name acc_name FROM purchases p"
        " LEFT JOIN accounts a ON a.id=p.account_id WHERE p.id=?",
        (pid,)).fetchone()
    if not p:
        raise ValueError("الفاتورة غير موجودة")
    sup = conn.execute("SELECT name, phone, vat_number FROM entities"
                       " WHERE id=?", (p["supplier_id"],)).fetchone()
    keys = p.keys()
    tr = (p["tax_treatment"] if "tax_treatment" in keys else "") \
        or "standard"
    inv_no = (p["supplier_invoice_no"] if "supplier_invoice_no" in keys
              else "") or "—"
    amount = float(p["amount"] or 0)
    vat = float(p["vat_amount"] or 0)
    claim = tr == "standard" and vat > 0
    _ret = bool(p["is_return"]) if "is_return" in keys else False
    acc = (f"{p['acc_code']} — {p['acc_name']}" if p["acc_code"] else
           ("1700 — الأصول الثابتة" if p["asset_id"]
            else "5500 — مصروفات تشغيلية"))
    info = [("المورد", sup["name"] if sup else "—"),
            ("الرقم الضريبي للمورد", en((sup["vat_number"] if sup else "")
                                        or "—")),
            ("رقم إشعار المورد" if _ret else "رقم فاتورة المورد",
             en(inv_no)),
            ("نوع فاتورة المورد", dict(_pu.INVOICE_TYPES).get(
                (p["invoice_type"] if "invoice_type" in keys else "")
                or "standard")),
            ("طريقة الدفع", _purchase_pay(conn, p, keys, _pu)),
            ("المعالجة الضريبية", dict(_pu.TAX_TREATMENTS).get(tr, tr)),
            ("يُحمَّل على حساب", acc)]
    trs = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in info)
    # أسطر الفاتورة (4.48): لكل سطرٍ حسابه وعدده وسعره — بترتيب الشاشة
    plines = _pu.lines_of(conn, pid)
    if len({li["account_id"] for li in plines}) > 1:
        info[-1] = ("يُحمَّل على حساب", "حسب الأسطر")
        trs = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>"
                      for k, v in info)
    rows = "".join("<tr>" + cells(
        tdw(en(li["line_no"])),
        tdw(f"{li['acc_code'] or ''} — {li['acc_name'] or ''}",
            align="right"),
        tdw(en(f"{float(li['qty'] or 0):g}")),
        tdw(_w(li["unit_price"], 2)), tdw(_w(li["gross"], 2)),
        tdw(_w(li["discount"], 2)), tdw(_w(li["vat"], 2)),
        tdw(_w(li["total"], 2))) + "</tr>" for li in plines)
    head = cells(thw("م"), thw("الحساب"), thw("العدد"), thw("السعر"),
                 thw("المبلغ قبل الضريبة"), thw("الخصم"), thw("الضريبة"),
                 thw("بعد الضريبة"))
    body = f"""
    {TBL}{trs}</table><br/>
    {TBL}<tr>{head}</tr>{rows}</table>
    {TBL}
      <tr><th width="70%">{"ضريبة مدخلات تُعكس (حساب 1900)" if _ret
                 else "ضريبة المدخلات القابلة للخصم (حساب 1900)"}</th>
          <td>{_w(vat if claim else 0, 2)}</td></tr>
      <tr><th>{("يُنقص من رصيد المورد" if _ret else "المستحق للمورد (آجل)")
                 if ((p["pay_mode"] if "pay_mode" in keys else "")
                     or "credit") == "credit"
                 else ("المستردّ من المورد" if _ret
                       else "المدفوع للمورد")}</th>
          <td><b>{_w(amount + vat, 2)}</b></td></tr>
    </table>
    <div class="tafqeet">فقط: {tafqeet(amount + vat)}</div>
    {_balances_after(conn, p["entry_id"], _purchase_party(conn, p))}
    """
    kind = ("مرتجع مشتريات" if _ret else
            "فاتورة مشتريات (أصل ثابت)" if p["asset_id"] else "فاتورة مشتريات")
    if not p["asset_id"] and (p["kind"] if "kind" in keys else "") == \
            "expense" and float(p["vat_amount"] or 0) > 0:
        # 5.8.1: فاتورة مصروفٍ بضريبة مدخلات — باسمها في السجل الضريبي
        kind = ("إشعار مورد دائن — مرتجع مصروف" if _ret
                else "فاتورة مصروفات ضريبية")
    return (_header(kind, p["purchase_no"] or f"#{pid}", p["purchase_date"])
            + body + _footer(""))


def _purchase_pay(conn, p, keys, _pu):
    """طريقة الدفع بالصندوق أو البنك الذي دُفع منه (5.8.1)."""
    mode = (p["pay_mode"] if "pay_mode" in keys else "") or "credit"
    acc = p["pay_account_id"] if "pay_account_id" in keys else None
    if mode == "credit" and not acc:
        return dict(_pu.PAY_MODES).get("credit", "آجل")
    from models.accounts import pay_label
    return pay_label(conn, mode, acc)


def _tpl_tax_sale(conn, sid):
    """الفاتورة الضريبية / المبسطة / الإشعار الدائن — من شاشة المبيعات
    الضريبية. عنوانها ومحتواها بما تشترطه الهيئة: الرقمان الضريبيان،
    عنوان المشتري للضريبية، الأسطر بصافيها وضريبتها، الإجماليات، ورمز
    QR (الموقّع إن صدر مستندٌ إلكتروني، وإلا رمز المرحلة الأولى)."""
    from models import tax_sales
    from services import photo_qr
    from services.fatoora import ledger as _ft
    from services.fatoora import profile as _pf
    s, lines = tax_sales.get(conn, sid)
    if not s:
        raise ValueError("المستند غير موجود")
    prof = _pf.load(conn)
    b = _pf.buyer(conn, s["customer_id"]) or {}
    std = _pf.buyer_is_b2b(b)
    edoc = None
    try:
        edoc = _ft.doc_for(conn, "tax_sales", sid)
    except Exception:
        edoc = None
    if edoc is not None:
        std = edoc["subtype"] == "standard"
    if s["kind"] == "credit":
        title = "إشعار دائن — مرتجع مبيعات ضريبية"
    elif s["kind"] == "debit":
        title = "إشعار مدين — زيادة على فاتورة ضريبية"
    else:
        title = "فاتورة ضريبية" if std else "فاتورة ضريبية مبسطة"
    qr = (edoc["cleared_qr"] or edoc["qr"]) if edoc is not None else (
        s["qr_base64"] or "")
    uri = photo_qr.qr_png_data_uri(qr, box_size=3, border=1) if qr else ""
    img = (f'<img src="{uri}" style="width:40mm; height:40mm;'
           f' max-height:none;" width="150" height="150"/>' if uri else "")
    time_str = (s["created_at"] or "")[11:19] or "—"
    meta = [("رقم المستند", en(s["doc_no"])),
            ("تاريخ الإصدار", en(s["doc_date"])),
            ("الوقت", en(time_str))]
    # 5.12.100: «طريقة الدفع» لا تُطبع (طلب صاحب النظام)
    if s["rep_id"]:
        meta.append(("المندوب", s["rep_name"] or "—"))
    if s["kind"] in ("credit", "debit"):
        meta += [("إشعارٌ على الفاتورة", en(s["ref_no"] or "—")),
                 ("سبب الإشعار", s["reason"] or "—")]
    seller = [("البائع", prof.get("name") or config.COMPANY_NAME),
              ("الرقم الضريبي للبائع", en(_seller_vat(conn) or "—")),
              ("السجل التجاري", en(prof.get("crn") or config.COMPANY_CR))]
    buyer = [("المشتري", s["customer_name"])]
    buyer += _proof_pairs(conn, s["customer_id"], b)
    if std:
        buyer += [("الرقم الضريبي للمشتري", en(b.get("vat", ""))),
                  ("عنوان المشتري",
                   f"{en(b.get('building', ''))} {b.get('street', '')}، "
                   f"{b.get('district', '')}، {b.get('city', '')} "
                   f"{en(b.get('postal', ''))}".strip(" ،"))]
    if edoc is not None:
        buyer += [("عدّاد الفاتورة (ICV)", en(str(edoc["icv"]))),
                  ("حالتها لدى الهيئة",
                   _ft.STATUS_LABELS.get(edoc["status"], edoc["status"]))]

    # 5.12.24: جدولان خفيفان كجدولَي السند — وتنبيه ما قبل اعتماد الهيئة
    info = _meta_tables(meta, seller + buyer, img) + _clearance_note(edoc)
    rate = float(s["vat_rate"] or 0) * 100
    body_rows = ""
    wo_mode = any(li["wo_no"] for li in lines)
    has_disc = any(li["discount"] for li in lines)
    for li in lines:
        dcells = ((tdw(_w(li["net"] + li["discount"], 2)),
                   tdw(_w(li["discount"], 2))) if has_disc else ())
        if wo_mode and li["wo_no"]:
            # 4.48: العدد والعيار — الوزن والأجر/جم بعيار السطر إن حُفظ
            from services import karat_view as kv
            _lk = int(li["karat"] or 0) if "karat" in li.keys() else 0
            _np = int(li["pieces"] or 1) if "pieces" in li.keys() else 1
            _wt = (f"{_nf.f2(kv.g(li['qty'], _lk))}" if _lk
                   else _gw(li["qty"], 3))
            _rt = (kv.rate(li["unit_price"], _lk) if _lk
                   else _krate(li["unit_price"]))
            body_rows += "<tr>" + cells(
                tdw(en(li["line_no"])), tdw(en(li["model_no"] or "—")),
                tdw(en(li["wo_no"])), tdw(en(_np)), tdw(en(_wt)),
                tdw(en(_lk or kv.active())),
                tdw(_w(_rt, 2)), *dcells,
                tdw(_w(li["net"], 2)), tdw(_w(li["vat"], 2)),
                tdw(_w(li["total"], 2))) + "</tr>"
        elif wo_mode:
            body_rows += "<tr>" + cells(
                tdw(en(li["line_no"])),
                f'<td class="r" colspan="6">{li["description"]}</td>',
                *dcells, tdw(_w(li["net"], 2)), tdw(_w(li["vat"], 2)),
                tdw(_w(li["total"], 2))) + "</tr>"
        else:
            body_rows += "<tr>" + cells(
                tdw(en(li["line_no"])), tdw(li["description"], align="right"),
                tdw(_w(li["qty"], 2)), tdw(_w(li["unit_price"], 2)),
                tdw(_w(li["discount"], 2)), tdw(_w(li["net"], 2)),
                tdw(en(f"{rate:g}%")), tdw(_w(li["vat"], 2)),
                tdw(_w(li["total"], 2))) + "</tr>"
    if wo_mode:
        head = cells(thw("م"), thw("رقم الموديل"), thw("الباركود"),
                     thw("العدد"), thw("الوزن<br/>جم"), thw("العيار"),
                     thw("الأجر/جم"),
                     *((thw("الأجور"), thw("الخصم")) if has_disc else ()),
                     thw("الصافي (الخاضع)" if has_disc
                         else "الأجور (الخاضع)"),
                     thw(f"الضريبة {en(f'{rate:g}')}%"), thw("الإجمالي"))
    else:
        head = cells(thw("م"), thw("البيان"), thw("الكمية"),
                     thw("سعر الوحدة"), thw("الخصم"),
                     thw("الصافي (الخاضع)"), thw("النسبة"),
                     thw("الضريبة"), thw("الإجمالي"))
    tdisc = sum(float(li["discount"] or 0) for li in lines)
    disc_rows = (f"<tr><th>الإجمالي قبل الخصم</th>"
                 f"<td>{_w(s['net'] + tdisc, 2)}</td></tr>"
                 f"<tr><th>الخصم</th><td>{_w(tdisc, 2)}</td></tr>"
                 if tdisc else "")
    totals = f'''
    {TBL}{disc_rows}
      <tr><th width="70%">الإجمالي الخاضع للضريبة (غير شامل)</th>
          <td>{_w(s['net'], 2)}</td></tr>
      <tr><th>ضريبة القيمة المضافة ({en(f"{rate:g}")}%)</th>
          <td>{_w(s['vat'], 2)}</td></tr>
      <tr><th>الإجمالي شامل الضريبة</th>
          <td><b>{_w(s['total'], 2)}</b></td></tr>
    </table>
    <div class="tafqeet">فقط: {tafqeet(s['total'])}</div>'''
    body = f'''{info}
    {TBL}<tr>{head}</tr>{body_rows}</table>
    {totals}'''
    return (_header(title, s["doc_no"], s["doc_date"], show_meta=False)
            + body + _footer(s["notes"] or ""))


def _period_head(date_from, date_to):
    today = _qd(QtCore.QDate.currentDate())
    return f'''
    {TBL}
      <tr><th>الفترة من</th><td>{en(date_from or "—")}</td>
          <th>إلى</th><td>{en(date_to or "—")}</td>
          <th>تاريخ الطباعة</th><td>{en(today)}</td></tr>
    </table><br/>''', today


def _tpl_tax_sales_register(conn, _id=0, date_from=None, date_to=None,
                            q="", kind=None):
    """سجل المبيعات الضريبية للفترة — ضريبية/مبسطة لكل مستند، والإجماليات
    التي تنتقل للإقرار. و`q`/`kind` (5.0.1) بحث الشاشة ونوعها: تُطبع
    المستندات المعروضة وحدها، والإجماليات للفترة كما في بطاقات الشاشة."""
    from models import tax_sales
    rows = sorted(tax_sales.search(conn, q or "", date_from, date_to,
                                   kind or None, limit=100000),
                  key=lambda r: (r["doc_date"], r["id"]))
    kinds = {"invoice": "فاتورة", "credit": "إشعار دائن",
             "debit": "إشعار مدين"}
    body_rows, n_std, n_simp = "", 0, 0
    for r in rows:
        sub = tax_sales.subtype(conn, r)
        n_std += sub == "standard"
        n_simp += sub == "simplified"
        sign = "−" if r["kind"] == "credit" else ""
        body_rows += "<tr>" + cells(
            tdw(en(r["doc_no"])), tdw(kinds.get(r["kind"], r["kind"])),
            tdw(tax_sales.SUBTYPE_LABEL[sub]), tdw(en(r["doc_date"])),
            tdw(r["customer_name"], align="right"),
            tdw(en(r["customer_vat"] or "—")),
            tdw(r["rep_name"] or "—"),
            tdw(sign + _w(r["net"], 2)), tdw(sign + _w(r["vat"], 2)),
            tdw(sign + _w(r["total"], 2))) + "</tr>"
    if not body_rows:
        body_rows = f'<tr><td {TD} colspan="10">لا مستندات في الفترة</td></tr>'
    t = tax_sales.totals(conn, date_from or "0000-00-00",
                         date_to or "9999-12-31")
    head, today = _period_head(date_from, date_to)
    body = f'''{head}
    {TBL}<tr>{cells(thw("الرقم"), thw("النوع"), thw("ضريبية/مبسطة"),
                    thw("التاريخ"), thw("المشتري"), thw("رقمه الضريبي"),
                    thw("المندوب"), thw("الصافي"), thw("الضريبة"),
                    thw("الإجمالي"))}</tr>{body_rows}</table>
    {TBL}
      <tr><th width="70%">فواتير ضريبية (للشركات) · مبسطة (للأفراد)</th>
          <td>{en(n_std)} · {en(n_simp)}</td></tr>
      <tr><th>صافي المبيعات الضريبية بعد الإشعارات</th>
          <td>{_w(t["net"], 2)}</td></tr>
      <tr><th>صافي ضريبة المخرجات</th><td><b>{_w(t["vat"], 2)}</b></td></tr>
    </table>'''
    return (_header("سجل المبيعات الضريبية", "—", today, show_meta=False)
            + body + _footer(""))


def _tpl_purchases_register(conn, _id=0, date_from=None, date_to=None):
    """سجل المشتريات الضريبية للفترة — ما يُطلب عند الفحص: فاتورة المورد
    ونوعها ورقمه الضريبي والصافي والضريبة."""
    from models import purchases as _pu
    rows, tot, by = _pu.vat_register(conn, date_from or "0000-00-00",
                                     date_to or "9999-12-31")
    types = {"standard": "ضريبية", "simplified": "مبسطة"}
    pays = {"credit": "آجل", "cash": "نقداً", "bank": "بنكي"}
    treats = {"standard": "خاضعة 15%", "blocked": "لا تُسترد",
              "zero": "صفرية", "exempt": "معفاة", "unregistered": "غير مسجّل"}
    body_rows = ""
    for r in rows:
        body_rows += "<tr>" + cells(
            tdw(en(r["purchase_no"])), tdw(en(r["purchase_date"])),
            tdw(r["supplier_name"], align="right"),
            tdw(en(r["supplier_vat"] or "—")),
            tdw(en(r["supplier_invoice_no"] or "—")),
            tdw(types.get(r["invoice_type"] or "standard", "—")),
            tdw(pays.get(r["pay_mode"] or "credit", "—")),
            tdw(treats.get(r["tax_treatment"] or "standard", "—")),
            tdw(_w(r["amount"], 2)), tdw(_w(r["vat_amount"], 2)),
            tdw(_w(r["total"], 2))) + "</tr>"
    if not body_rows:
        body_rows = f'<tr><td {TD} colspan="11">لا فواتير في الفترة</td></tr>'
    head, today = _period_head(date_from, date_to)
    body = f'''{head}
    {TBL}<tr>{cells(thw("الرقم"), thw("التاريخ"), thw("المورد"),
                    thw("رقمه الضريبي"), thw("فاتورة المورد"),
                    thw("نوعها"), thw("الدفع"), thw("المعالجة"),
                    thw("الصافي"), thw("الضريبة"), thw("الإجمالي"))}</tr>
    {body_rows}</table>
    {TBL}
      <tr><th width="70%">عدد الفواتير</th><td>{en(tot["n"])}</td></tr>
      <tr><th>صافي المشتريات</th><td>{_w(tot["net"], 2)}</td></tr>
      <tr><th>ضريبة المدخلات القابلة للخصم</th>
          <td><b>{_w(tot["claimed"], 2)}</b></td></tr>
    </table>'''
    return (_header("سجل المشتريات الضريبية", "—", today, show_meta=False)
            + body + _footer(""))


def _tpl_fixing(conn, op_id):
    """سند التسكير (5.12.38): قسمه (ذهب · نقداً)، والوزن بعياره ومكافئه."""
    from models import fixing as _fx
    f = conn.execute("SELECT * FROM fixing_ops WHERE id=?", (op_id,)).fetchone()
    if not f:
        raise ValueError("العملية غير موجودة")
    f = dict(f)
    ent = conn.execute("SELECT name, account_id FROM entities WHERE id=?",
                       (f["customer_id"],)).fetchone()
    kind = _fx.kind_of(f)
    ow = f.get("orig_weight")
    if ow is not None:                       # 5.12.38: الوزن كما أُدخل بعياره
        k, wtxt = int(f.get("karat") or 18), _w(float(ow), 2)
    else:                                    # عملية قديمة: بعيار العرض
        from services import karat_view as _kv
        k, wtxt = _kv.active(), _gw(f["weight"])
    amt = float(f["amount"] or 0)
    price = float(f["price"] or 0)
    if kind in _fx.TRADE_KINDS:
        return _tpl_fixing_trade(conn, f, ent, kind, k, wtxt, amt, price,
                                 op_id)
    effect = {"gold": "ينقص رصيد الذهب — الرصيد النقدي لا يتغيّر",
              "cash": "يُخصم المبلغ من الأجور/الرصيد النقدي — رصيد الذهب "
                      "لا يتغيّر",
              "both": "ينقص رصيد الذهب ويُخصم المبلغ نقداً"}[kind]
    head = ["الوزن", "العيار", f"المكافئ ({_kunit()})"]
    row = [wtxt, f"{k}", _gw(f["weight"])]
    if price > 0:
        head += ["سعر الجرام", "القيمة (ريال)" if kind != "gold"
                 else "القيمة للعلم (ريال)"]
        row += [_w(_krate(price), 2), _w(amt, 2)]
    ths = "".join(f"<th>{h}</th>" for h in head)
    taf = (f'<div class="tafqeet">فقط: {tafqeet(amt)}</div>'
           if kind != "gold" and amt > 0 else "")
    body = f"""
    <div class="party">الجهة:
      <span class="party-name">{ent['name'] if ent else '—'}</span></div>
    <div class="party">النوع: <b>{_fx.LABELS[kind]}</b> — {effect}</div><br/>
    <table class="items">
      <tr>{ths}</tr>
      {_rows([tuple(row)])}
    </table><br/>
    {_fixing_note(f)}
    {taf}
    {_balances_after(conn, f["entry_id"], [ent["account_id"]] if ent else [])}
    """
    return (_header(f"سند {_fx.LABELS[kind]}", f["op_no"] or f"#{op_id}",
                    f["op_date"]) + body + _footer(""))


def _fixing_note(f):
    """لوحة «البيان» كما كُتب في الشاشة — لكل أنواع التسكير (5.12.103: كانت
    تُطبع في مشتريات/مبيعات التسكير وحدهما)."""
    note = str(f.get("notes") or "").strip()
    desc = _desc_html(note)
    if not desc:
        return ""
    al = _desc_align(note)
    return (f'{TBL}<tr><th>البيان</th></tr>'
            f'<tr><td align="{al}" style="border:1px solid #D3CCBC;'
            f' padding:8px 10px; {_DESC_TD} text-align:{al};">'
            f'{desc}</td></tr></table>')


def _tpl_fixing_trade(conn, f, ent, kind, k, wtxt, value, price, op_id):
    """سند «مشتريات تسكير» · «مبيعات تسكير» (5.12.66) — بسيطٌ واضح.

    جدولٌ صغير بسطرٍ لكل رقم: الجهة · الوزن بعياره · سعر الجرام · قيمة
    الذهب · الأجور (إن كانت) · الإجمالي بارزاً — والبيان في لوحةٍ أسفله.
    بلا جدول أثرٍ على الحساب، ولا أرصدة بعد العملية، ولا تفقيط.
    والوزن بعيار المصنع سطرٌ واحد لا يظهر إلا إن اختلف العيار — فيُقرأ
    منه: الوزن × السعر = القيمة."""
    from models import fixing as _fx
    wages = float(f.get("wages") or 0)
    wrate = float(f.get("wage_rate") or 0)
    ka = _kactive()
    title = _fx.OP_LABELS.get(kind, _fx.LABELS[kind])
    rows = [("الجهة", f"<b>{_esc(ent['name']) if ent else '—'}</b>"),
            ("الوزن", f"{wtxt} جم — عيار {k}")]
    if int(k) != int(ka):
        rows.append((f"الوزن بعيار {ka}", f"{_gw(f['weight'])} جم"))
    if value > 0:          # 5.12.67: ذهبٌ فقط ⇒ بلا سطري السعر والقيمة
        rows.append((f"سعر الجرام (عيار {ka})",
                     f"{_w(_krate(price), 2)} ريال"))
        rows.append(("قيمة الذهب", f"{_w(value, 2)} ريال"))
    if wages > 0:
        rows.append((f"الأجور ({_w(_krate(wrate), 2)} ريال للجرام)",
                     f"{_w(wages, 2)} ريال"))
    cell = 'style="border:1px solid #D3CCBC; padding:8px 12px;"'
    trs = "".join(
        f'<tr><th width="45%" {cell}>{a}</th>'
        f'<td width="55%" align="center" {cell}>{b}</td></tr>'
        for a, b in rows)
    if value + wages > 0:
        trs += (f'<tr class="total"><th {cell}>الإجمالي</th>'
                f'<td align="center" style="border:1px solid #D3CCBC;'
                f' padding:8px 12px; font-size:15pt; font-weight:bold;">'
                f'{_w(value + wages, 2)} ريال</td></tr>')
    body = f"""
    <br/>
    {TBL}
      {trs}
    </table>
    {_fixing_note(f)}
    """
    return (_header(title, f["op_no"] or f"#{op_id}", f["op_date"])
            + body + _footer(""))


def _tpl_statement(conn, account_id, date_from=None, date_to=None,
                   karat=None, rows=None, op_label="", diamonds=None):
    """كشف الحساب بالمعيار التصميمي الموحد: RTL إجباري · الجدول بعرض
    الصفحة ومتوسط · أعمدة مرنة (البيان يأخذ المساحة الأكبر والتواريخ
    والمبالغ تتقلص) · صف رصيد ختامي بارز · توقيعان.

    `karat` عيار **عرض** الأوزان: الورقة تخرج بنفس عيار الشاشة فلا
    يقرأ المستخدم رقمين مختلفين للحركة الواحدة. القيد لا يتغيّر.

    5.0.1 — **الورقة ما تعرضه الشاشة**: `rows` أسطر الكشف كما هي على
    الشاشة (بعد ترشيح «العملية» وبحث Ctrl+F وبأرصدتها المعروضة)، فلا
    تُطبع كل العمليات وقد عُرضت سندات القبض وحدها. و`op_label` يُكتب
    في رأس الورقة، و`diamonds` ({فاتورة: ماس}) عمود «الماس» إن كان ظاهراً.
    """
    from models import journal
    from services import gold_math
    acc = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                       (account_id,)).fetchone()
    if not acc:
        raise ValueError("الحساب غير موجود")
    if rows is None:
        rows = journal.statement(conn, account_id, date_from, date_to)
    rows = list(rows)
    dia = diamonds if isinstance(diamonds, dict) else None
    from services import karat_view
    k = int(karat or karat_view.active())

    def _g(v):
        return gold_math.from_base_karat(v or 0, k)

    body_rows = ""
    tot_gd = tot_gc = tot_cd = tot_cc = 0.0
    tot_dia = 0.0

    def _dval(r):
        if dia is None or r.get("src") != "invoices":
            return 0.0
        return float(dia.get(r.get("sid"), 0.0) or 0.0)
    for r in rows:
        if r["op"] != "رصيد سابق":
            tot_gd += r["gd"] or 0
            tot_gc += r["gc"] or 0
            tot_cd += r["cd"] or 0
            tot_cc += r["cc"] or 0
        _dv = _dval(r)
        tot_dia += _dv * (-1 if "مرتجع" in (r["op"] or "") else 1)
        body_rows += "<tr>" + cells(
            tdw(en(r["date"]), 9), tdw(r["op"], 9),
            tdw(en(r["doc_no"] or ""), 9),
            # 5.11.8: صاحب السطر ثم تحته الحساب المقابل
            tdw((r["name"] or "").replace("\n", "<br>"), 12),
            tdw(r["desc"] or "", 16 if dia is None else 12, "right"),
            tdw(_w(_g(r["gd"])) if r["gd"] else "", 7),
            tdw(_w(_g(r["gc"])) if r["gc"] else "", 7),
            tdw(_w(_g(r["gbal"])), 8),
            tdw(_w(r["cd"], 2) if r["cd"] else "", 7),
            tdw(_w(r["cc"], 2) if r["cc"] else "", 7),
            tdw(_w(r["cbal"], 2), 9),
            *([tdw(_w(_dv, 2) if _dv else "", 4)]
              if dia is not None else [])) + "</tr>"
    _ncol = 11 + (1 if dia is not None else 0)
    if not body_rows:
        body_rows = (f'<tr><td {TD} colspan="{_ncol}">لا توجد حركات'
                     '</td></tr>')

    g = rows[-1]["gbal"] if rows else 0.0
    c = rows[-1]["cbal"] if rows else 0.0
    gside = "مدين" if g > 0 else ("دائن" if g < 0 else "متوازن")
    cside = "مدين" if c > 0 else ("دائن" if c < 0 else "متوازن")
    today = _qd(QtCore.QDate.currentDate())

    body = f'''
    {TBL}
      <tr><td {TH} width="15%">اسم الحساب</td>
          <td class="r">{acc["name"]}</td>
          <td {TH} width="15%">رقم الحساب</td>
          <td>{en(acc["code"])}</td></tr>
      <tr><th>الفترة من</th><td>{en(date_from or "—")}</td>
          <th>إلى</th><td>{en(date_to or "—")}</td></tr>
      {(f'<tr><th>العمليات المعروضة</th><td {TD} colspan="3">'
        f'{op_label}</td></tr>') if op_label else ""}
      <tr><th>تاريخ الطباعة</th>
          <td {TD} colspan="3">{en(today)}</td></tr>
    </table>

    {TBL}
      <tr>{cells(thw("التاريخ", 9), thw("نوع العملية", 9),
                 thw("رقم المستند", 9), thw("الجهة المقابلة", 12),
                 thw("البيان", 16 if dia is None else 12),
                 thw(f"مدين ذهب {en(k)}", 7),
                 thw(f"دائن ذهب {en(k)}", 7),
                 thw(f"رصيد ذهب {en(k)}", 8),
                 thw("مدين نقد", 7), thw("دائن نقد", 7),
                 thw("رصيد نقد", 9),
                 *([thw("الماس", 4)] if dia is not None else []))}</tr>
      {body_rows}
      <tr><td {TD_TOT} colspan="5">إجمالي الحركة</td>
        <td>{_w(_g(tot_gd))}</td><td>{_w(_g(tot_gc))}</td>
        <td>—</td>
        <td>{_w(tot_cd, 2)}</td><td>{_w(tot_cc, 2)}</td>
        <td>—</td>{f"<td>{_w(tot_dia, 2)}</td>" if dia is not None
                   else ""}</tr>
    </table>

    {TBL}
      <tr><td {TH} width="60%">الرصيد الختامي للذهب (عيار {en(k)})</td>
          <td>{_w(abs(_g(g)))}</td><td>{gside}</td></tr>
      <tr><th>الرصيد الختامي للنقد</th>
          <td>{_w(abs(c), 2)}</td><td>{cside}</td></tr>
    </table>

    <table class="sig" width="100%" cellspacing="0" cellpadding="6">
      <tr><td width="50%" align="center" style="text-align:center;">
            توقيع المحاسب<br/>........................</td>
          <td width="50%" align="center" style="text-align:center;">
            توقيع المستلم / العميل<br/>........................</td></tr>
    </table>
    '''
    return (_header("كشف حساب", acc["code"], today, show_meta=False) + body)


def _tpl_customer_analytics(conn, customer_id, date_from=None,
                            date_to=None, visible=None, expanded=None,
                            karat=None, mode="detail", merged=None,
                            side="sale"):
    """قالب طبق الأصل من شاشة تحليل المبيعات (WYSIWYG) — ورقة عمودية.

    يحاكي الشاشة تماماً: اللوحة المخفية لا تُطبع، والجدول المطويّ
    يُطبع بإجمالياته بلا تفاصيله، واللوحة المفروزة (`merged`) تُطبع
    بأرقام باركودها بلا تكرار وأوزانها وحدها، وجدول المباع الفعلي غير
    المفروز بأعمدته الأربعة كما على الشاشة — فالورقة تطابق ما يُرى.

    مسمّيات الورقة مسمّيات كشف الحساب لا مسمّيات الشاشة: ما يخرج
    للعميل «مصروف» و«مرتجع» و«مباع صافي» و«سداد» — وهي لغته التي
    يوقّع عليها، لا لغة التحليل الإداري الداخلي.

    `side` (5.12.142): قسم الشاشة — المبيعات أو المشتريات بالقالب نفسه.

    `karat` عيار عرض الأوزان: القيد بمكافئ 18 دائماً، والورقة تخرج
    بعيار العميل المتفق عليه.
    """
    from models import sales_analytics as sa
    from services import gold_math
    ent = conn.execute("SELECT * FROM entities WHERE id=?",
                       (customer_id,)).fetchone()
    if not ent:
        raise ValueError("العميل غير موجود")
    side = sa.side_of(side)
    words = sa.SIDES[side]
    names = words["print"]
    p = sa.all_panels(conn, customer_id, date_from, date_to, side)
    report = mode == "report"
    if report:
        # «تقرير» (4.50): المعادلة بالأرقام وحدها — المصروف − المرتجع
        p["net_sold"] = sa.report_net(p)
    from services import karat_view
    k = int(karat or karat_view.active())

    def _g(v):
        return gold_math.from_base_karat(v or 0, k)

    # نفس ترتيب الشاشة: المصروف · المرتجع · المباع الصافي · السداد
    coll = p["collection"]
    panels = [
        (names["sales"], f"{_w(_g(p['sales']['weight']))} جم", "sales"),
        (names["returns"], f"{_w(_g(p['returns']['weight']))} جم",
         "returns"),
        (names["net_sold"], f"{_w(_g(p['net_sold']['weight']))} جم",
         "net_sold"),
        (names["collection"],
         f"ذهب {_w(_g(coll['gold']))}<br/>نقد {_w(coll['cash'], 2)}",
         "collection"),
    ]

    # اللوحات المخفية على الشاشة لا تُطبع إطلاقاً
    vis = set(visible) if visible is not None else {k for _t, _v, k in panels}
    exp = set(expanded) if expanded is not None else set(vis)
    if report:
        vis -= {"collection"}
        exp = set()
    panels = [x for x in panels if x[2] in vis]
    mrg = set(merged or ()) & set(sa.MERGEABLE)
    wo_head = thw("الباركود<br/>(بلا تكرار)")

    head_cells, detail_cells = [], []

    def _it_tr(r):
        # «00010/0010» (5.0.2): الرقمان معاً — بارزٌ في آخر الجدول
        return ('<tr style="font-weight:bold;">'
                if r.get("wo") == sa.ITALIAN_LABEL else "<tr>")

    def _wo_td(r):
        # واسمه بخطٍّ أصغر يتّسع له عمود الباركود (5.0.3)
        if r.get("wo") == sa.ITALIAN_LABEL:
            return (f'<td style="font-size:78%; white-space:nowrap;">'
                    f'{en(r["wo"])}</td>')
        return f'<td>{en(r["wo"])}</td>'
    for title, value, key in panels:
        head_cells.append(
            f'<td class="ca-head"><div class="ca-title">{title}</div>'
            f'<div class="ca-value num">{value}</div></td>')
        # الجدول المطويّ يُطبع بإجمالياته فقط بلا تفاصيله
        rows = (sa.panel_details(conn, key, customer_id, date_from, date_to,
                                 merged=key in mrg, side=side)
                if key in exp else [])
        # 5.0.4: المباع الفعلي بالباركود ووزنه (الصافي) وحده — كالشاشة
        if key == "collection":
            body_rows = "".join(
                "<tr>" + cells(
                    f'<td>{en(r["wo"])}</td>',
                    f'<td>{_w(_g(r["weight"]))}</td>',
                    f'<td>{_w(r.get("cash", 0), 2)}</td>') + "</tr>"
                for r in rows)
        else:
            body_rows = "".join(
                _it_tr(r) + cells(_wo_td(r),
                                  f'<td>{_w(_g(r["weight"]))}</td>')
                + "</tr>"
                for r in rows)
        if not body_rows:
            body_rows = ('<tr><td colspan="3">'
                         'لا يوجد</td></tr>')
        total = (p["sales"]["weight"] if key == "sales" else
                 p["returns"]["weight"] if key == "returns" else
                 p["net_sold"]["weight"] if key == "net_sold" else
                 coll["gold"])
        if key == "collection":
            head = "<tr>" + cells(thw("رقم السند"),
                                  thw(f"سداد ذهب {en(k)}"),
                                  thw("سداد نقد")) + "</tr>"
            foot = ("<tr class=\"total\">" + cells(
                f'<td>الإجمالي</td>', f'<td>{_w(_g(coll["gold"]))}</td>',
                f'<td>{_w(coll["cash"], 2)}</td>') + "</tr>")
        else:
            head = ("<tr>" + cells(
                wo_head if key in mrg else thw("الباركود"),
                thw(f"الوزن {en(k)}")) + "</tr>")
            foot = ("<tr class=\"total\">" + cells(
                f'<td>الإجمالي</td>', f'<td>{_w(_g(total))}</td>')
                + "</tr>")
        if not report:          # التقرير لوحاتٌ بلا جداول أرقام الباركود
            detail_cells.append(
                f'<td class="ca-detail"><table class="ca-tbl">'
                f'{head}{body_rows}{foot}</table></td>')

    # المربعات وجداولها في جدولٍ واحد كالشاشة: كل جدولٍ تحت مربعه تماماً
    # وبعرضه (4.72) — كانا جدولين يقيس كلٌّ أعمدته بمحتواه فيزيحان
    panel_tables = (f'<tr>{"".join(detail_cells)}</tr>'
                    if detail_cells else "")

    # الرصيد المتبقي = رصيد حساب العميل في الدليل (لا الفترة وحدها)
    rem_g, rem_c = sa.balance(conn, customer_id)

    # كل رصيد وحالته: الذهب قد يكون عليه والنقد له في آنٍ واحد، فحالة
    # واحدة مشتركة للاثنين تكون خاطئة في نصف الحالات.
    def _side(v):
        return "مدين" if v > 0 else ("دائن" if v < 0 else "متوازن")

    # جدولان صغيران متلاصقان أعلى اليمين: الذهب والنقد. كل جدول سطر
    # عنوان وسطر قيمة من خانتين (الرقم · مدين/دائن) — الرصيد يُقرأ في
    # لمحة بلا شريط عريض يزاحم اللوحات.
    def _mini(title, value, side_txt):
        return (
            '<table class="ca-bal" width="100%" cellspacing="0"'
            ' cellpadding="3">'
            f'<tr><th colspan="2">{title}</th></tr>'
            '<tr>' + cells(f'<td class="num"><b>{value}</b></td>',
                           f'<td>{side_txt}</td>') + '</tr>'
            '</table>')

    bal_pair = (
        '<table class="plain" width="100%" cellspacing="0" cellpadding="0">'
        '<tr>' + cells(
            f'<td width="50%" valign="top">'
            f'{_mini(f"ذهب {en(k)}", _w(abs(_g(rem_g))), _side(rem_g))}</td>',
            f'<td width="50%" valign="top">'
            f'{_mini("نقد ريال", _w(abs(rem_c), 2), _side(rem_c))}</td>')
        + '</tr></table>')

    body = f'''
    <div class="party">اسم {words['party']}:
      <span class="party-name">{ent['name']}</span></div>
    <div class="party" style="margin-top:4px">نطاق التاريخ:
      <span class="num">{date_from or 'جميع التواريخ المسجلة'}</span>
      {('إلى <span class="num">' + str(date_to) + '</span>') if date_to else ''}
    </div>
    <table class="plain" width="100%" cellspacing="0" cellpadding="0"
           style="margin-top:6px">
      <tr>{cells(f'<td width="38%" valign="top">{bal_pair}</td>',
                 '<td width="62%"></td>')}</tr>
    </table><br/>
    <table class="ca-wrap"><tr>{''.join(head_cells)}</tr>{panel_tables}</table>
    '''
    return (_header(words["doc"], ent["name"],
                    _qd(QtCore.QDate.currentDate()))
            + body + _footer(""))


def _tpl_mfg(conn, _id=0, period=None, targets=None, salaries=None,
             kind="mfg_summary"):
    """قوالب طباعة شاشة رواتب العمال والإدارة (ثلاثة تبويبات)."""
    from models import mfg_costs
    period = period or ""
    today = _qd(QtCore.QDate.currentDate())

    def _table(headers, rows, totals=None, big=False):
        """جدول مضغوط: `table-layout:fixed` وخط صغير — فتظهر كل
        الأعمدة في صفحة واحدة بلا قصّ. و`big` (جدول التارجت): خطٌّ
        كبير واضح (١٢) وصفوفٌ أرحب — أعمدته تتّسع له في الورقة العرضية."""
        n = max(1, len(headers))
        # خط يتناسب مع عدد الأعمدة — يضمن ظهورها كلها في صفحة واحدة
        # الطباعة تبقى بحجمها المعتاد؛ التقليص طفيف عند كثرة الأعمدة
        fs = 12 if big else (7.5 if n >= 13 else (8 if n >= 11 else 8.5))
        first = 14 if n > 10 else (16 if n > 6 else 22)
        rest = round((100 - first) / (n - 1), 3) if n > 1 else 100
        # (الكبير: عرض الأعمدة على قدر محتواها — لا نِسَبٌ ثابتة تقصّ الأرقام)
        cg = "" if big else "".join(
            f'<col style="width:{first if i == 0 else rest}%"/>'
            for i in range(n))
        head = "<tr>" + cells(*[thw(h) for h in headers]) + "</tr>"
        # (الاسم بخطٍّ عريض إلى اليمين — بصنفٍ لا بموضعه: محرك Qt يعكس
        # ترتيب الخلايا)
        nm = ' class="nm"' if big else ""
        body = "".join(
            "<tr>" + cells(*[f"<td{nm if i == 0 else ''}>{en(c)}</td>"
                             for i, c in enumerate(r)]) + "</tr>"
            for r in rows)
        if not body:
            body = f'<tr><td {TD} colspan="{n}">لا بيانات</td></tr>'
        foot = ("<tr>" + cells(*[thw(str(c)) for c in totals]) + "</tr>"
                if totals else "")
        return (f'<table class="items compact{" big" if big else ""}"'
                f' width="100%"'
                f' cellspacing="0" cellpadding="1"'
                f' style="font-size:{fs}pt">'
                f'{cg}{head}{body}{foot}</table>')

    # الأعمدة تُقرأ من تعريف الشاشة نفسها فلا يختلف المطبوع عن المعروض
    try:
        from ui.mfg_costs_screen import SALARY_COLS, TARGET_COLS
    except Exception:
        TARGET_COLS = SALARY_COLS = None

    if kind == "mfg_target":
        title = "تارجت وإنتاج عمال قسم التصنيع"
        if TARGET_COLS:
            keys = [c[0] for c in TARGET_COLS]
            hdr = [c[1] for c in TARGET_COLS]
        else:
            hdr = ["الاسم", "أيام", "ساعات", "إضافية", "الغياب", "الخصم",
                   "إضافية/شهر", "تارجت/ساعة", "المفترض", "الفعلي",
                   "الحوافز", "التارجت"]
            keys = ["name", "month_days", "hours", "overtime_hours",
                    "absence", "deduction", "overtime_month",
                    "target_per_hour", "expected_output", "actual_output",
                    "difference", "target_amount"]
        rows = [[r.get("name")] + [_w(r.get(k, 0), 2) for k in keys[1:]]
                for r in (targets or [])]
        tot = ["الإجمالي"] + [
            _w(sum(float(r.get(k) or 0) for r in (targets or [])), 2)
            for k in keys[1:]]
        body = _table(hdr, rows, tot, big=True)

    elif kind == "mfg_salary":
        title = "رواتب العمال والإدارة"
        if SALARY_COLS:
            keys = [c[0] for c in SALARY_COLS]
            hdr = [("الرصيد (− عليه · + له)" if c[0] == "owed" else c[1])
                   for c in SALARY_COLS]
        else:
            hdr = ["اسم العامل", "الأساسي", "إضافية", "معامل", "الإضافي",
                   "الغياب", "الخصم", "الفاقد/ذهب", "خصم/ذهب", "التارجت",
                   "المكافأة", "الصافي", "الرصيد (− عليه · + له)",
                   "المستحق"]
            keys = ["name", "basic_salary", "overtime_hours",
                    "overtime_rate", "overtime", "absence", "deduction",
                    "gold_loss", "gold_deduction", "target_amount",
                    "bonus", "net_salary", "owed", "due"]
        # عمود «عليه (مدين)» يُترك فارغاً عند الصفر كما على الشاشة:
        # الورقة تطابق ما يراه المستخدم، والصفر فيه يُقرأ خطأً.
        # والرصيد بطرفه: «مدين» عليه · «دائن» له (4.48)
        def _cell(r, k):
            v = r.get(k, 0)
            if k == "owed":
                return mfg_costs.bal_text(v)
            return _w(v, 2)

        rows = [[r.get("name")] + [_cell(r, k) for k in keys[1:]]
                for r in (salaries or [])]
        tot = ["الإجمالي"] + [
            _cell({k: sum(float(r.get(k) or 0) for r in (salaries or []))},
                  k) for k in keys[1:]]
        body = _table(hdr, rows, tot)

    else:
        title = "ملخص تكاليف قسم التصنيع"
        data = []
        if period:
            from services import year_db
            with year_db.conn_for(mfg_costs.month_end(period), conn) as _c:
                data = mfg_costs.summary(_c, period)
        rows = [[n, _w(c, 2), _w(g, 2)] for n, c, g in data[:-1]]
        tot = ([data[-1][0], _w(data[-1][1], 2), _w(data[-1][2], 2)]
               if data else None)
        body = _table(["الاسم", "المبلغ", "الذهب"], rows, tot)

    meta = f'''{TBL}
      <tr>{cells(thw("الشهر"), f'<td>{en(period)}</td>',
                 thw("تاريخ الطباعة"), f'<td>{en(today)}</td>')}</tr>
    </table><br/>'''
    return (_header(title, "—", today, show_meta=False)
            + meta + body + _footer(""))


def _tpl_worker_production(conn, _id=0, period="", period_label="",
                           section="maker", rows=None, rate1=None,
                           rate2=None, ref_karat=None):
    """إنتاج العمال (5.12.12) — المصنّعون أو المركّبون لشهر: الجدول كما
    على الشاشة بأعمدته المحسوبة وصفّ الإجمالي العام، على ورقةٍ عرضية."""
    from models import worker_production as wp
    today = _qd(QtCore.QDate.currentDate())
    if rows is None or rate1 is None or rate2 is None or ref_karat is None:
        st = wp.settings(conn, period, section)
        rate1 = st["rate1"] if rate1 is None else rate1
        rate2 = st["rate2"] if rate2 is None else rate2
        ref_karat = st["karat"] if ref_karat is None else ref_karat
        if rows is None:
            rows, _c = wp.rows(conn, period, section)
    refk = wp.fineness(ref_karat) or wp.REF
    data = []
    for r in rows:
        d = dict(r)
        d.update(wp.compute(d, rate1, rate2, ref_karat))
        data.append(d)
    keys = ["name", "issued", "received", "laser", "polish", "work1",
            "work2", "remaining", "allow1", "allow2", "net", "wire",
            "karat", "ref750", "production", "loss"]
    hdr = ["الاسم", "الصرف", "القبض", "الليز", "البوليش",
           f"شغل {rate1:g}%", f"شغل {rate2:g}%", "ذهب باقي",
           f"مسموح {rate1:g}%", f"مسموح {rate2:g}%", "ذهب صافي",
           "السلك الراجع", "عيار الفحص", f"المرجع {refk:g}", "الإنتاج",
           "الخياس"]

    def _cell(d, k):
        if k == "name":
            return _esc(d.get("name") or "")
        if k == "karat":
            return f"{float(d.get('karat') or 0):g}"
        return _w(d.get(k, 0), 2)
    body = "".join(
        "<tr>" + cells(*[f"<td>{en(_cell(d, k))}</td>" for k in keys])
        + "</tr>" for d in data)
    n = len(keys)
    if not body:
        body = f'<tr><td {TD} colspan="{n}">لا بيانات</td></tr>'
    t = wp.totals(data)
    tot = ["الإجمالي العام"] + [("—" if k == "karat" else _w(t.get(k, 0), 2))
                                for k in keys[1:]]
    cg = "".join(f'<col style="width:{12 if i == 0 else 5.86}%"/>'
                 for i in range(n))
    table = (f'<table class="items compact" width="100%" cellspacing="0"'
             f' cellpadding="1" style="font-size:8pt">{cg}'
             f'<tr>{cells(*[thw(h) for h in hdr])}</tr>{body}'
             f'<tr>{cells(*[thw(en(str(c))) for c in tot])}</tr></table>')
    sec = wp.SECTIONS.get(section, section)
    # خياس القسم تحت الجدول: ذهب باقي − المرجع − الخياس الموجب (5.12.13)
    table += (f'<div {WIDE} style="margin-top:3mm;font-size:11pt">'
              f'<b>خياس {sec}: {en(_w(t["section_loss"], 2))}</b> &nbsp;'
              f'(ذهب باقي {en(_w(t["remaining"], 2))} − المرجع {en(f"{refk:g}")}'
              f' {en(_w(t["ref750"], 2))} − الخياس الموجب'
              f' {en(_w(t["loss_pos"], 2))})</div>')
    meta = f'''{TBL}
      <tr>{cells(thw("القسم"), f'<td>{sec}</td>',
                 thw("الشهر"), f'<td>{en(period_label or period)}</td>',
                 thw("تاريخ الطباعة"), f'<td>{en(today)}</td>')}</tr>
    </table><br/>'''
    return (_header(f"إنتاج العمال — {sec}", "—", today, show_meta=False)
            + meta + table + _footer(""))


def _tpl_mfg_dept_summary(conn, _id=0, date_from=None, date_to=None,
                          period_label=""):
    """ملخص قسم التصنيع (5.12.15): جدول فواقد الورشة، ثم رصيد خزينة
    التصنيع في دفتر الأستاذ و«الرصيد الواقعي» وفرقه — كما في الشاشة.
    5.12.16: بلا لوحاتٍ كبيرة. 5.12.17: ألوانٌ هادئة، والفواقد عمودان.
    5.12.18: لوحتا الفواقد متجاورتان — خياس الإنتاج للعرض، وحسابات الفاقد
    من الدفتر."""
    from models import mfg_dept_summary as ms
    today = _qd(QtCore.QDate.currentDate())
    d1, d2 = date_from, date_to
    from services import year_db
    with year_db.conn_for(d2, conn) as conn:
        sysv = ms.system(conn, d1, d2)
        man = ms.manual(conn, d1, d2) or {k: 0.0 for k in ms.COLS}
        wl_rows, wl_total = ms.ledger_losses(conn, d1, d2)
    man["closing"] = ms.closing_of(man)
    unit = _kunit()

    def f(v):
        v = float(v or 0)
        return en(f"({_nf.f2(abs(v))})" if v < -0.0049 else _nf.f2(v))

    # 5.12.17: ألوانٌ فاتحة هادئة (لا أسود) — ذهبيٌّ للفواقد وفيروزيٌّ
    # هادئ للرصيد وأزرقُ خفيف للرصيد الواقعي
    css = """<style>
      .mpanel{border:1px solid #E6D49C;border-radius:3.5mm;overflow:hidden;
        margin:3mm 0 4mm;break-inside:avoid;page-break-inside:avoid;
        background:#fff}
      .wlgrid{display:grid;gap:0}
      .wlgrid.c1{grid-template-columns:1fr}
      .wlgrid.c2{grid-template-columns:1fr 1fr}
      .wlgrid.c3{grid-template-columns:1fr 1fr 1fr}
      .wlgrid table.mt{border-left:1px solid #E6D49C}
      .wlgrid table.mt:last-child{border-left:none}
      .wlgrid table.mt td.b{white-space:normal}
      table.mt td.neg{font-weight:bold;color:#A33131}
      .wltot{display:flex;justify-content:space-between;background:#F6EACB;
        color:#5A4A14;font-weight:bold;font-size:11.5pt;padding:2.2mm 4mm;
        border-top:1.5px solid #E4CF8E}
      .mrow{display:flex;gap:4mm;align-items:flex-start;margin:3mm 0 1mm}
      .mrow .mpanel{flex:1 1 0;margin:0;min-width:0}
      .mpanel.teal{border-color:#AFD0CD}
      .mpanel.slate{border-color:#C3CCDB}
      .mpanel.slate .mhead{background:linear-gradient(270deg,#E9EDF3,#FFFFFF);
        color:#3B475C;border-bottom-color:#C3CCDB}
      .mpanel.slate .mhead .ttl:before{background:#6B7FA0}
      .mpanel.slate .mhead .tag{border-color:#C3CCDB}
      .slate table.mt th{background:#F5F7FA;border-left-color:#E3E8F0;
        border-bottom-color:#AEB9CC}
      .slate table.mt td{border-left-color:#EDF0F5;border-bottom-color:#EDF0F5}
      .slate table.mt td.em{color:#3E4C66}
      .slate table.mt tr.tot td{background:#E6EBF2;color:#33405A;
        border-top-color:#AEB9CC}
      .mhead{display:flex;justify-content:space-between;align-items:center;
        background:linear-gradient(270deg,#F9EFD3,#FFFFFF);color:#7A6418;
        padding:2.4mm 4mm;border-bottom:1px solid #E6D49C;font-size:13pt;
        font-weight:bold}
      .mpanel.teal .mhead{background:linear-gradient(270deg,#E2EFEE,#FFFFFF);
        color:#28534F;border-bottom-color:#AFD0CD}
      .mhead .ttl{display:flex;align-items:center;gap:2.5mm}
      .mhead .ttl:before{content:"";display:inline-block;width:1.6mm;
        height:6mm;border-radius:1mm;background:#C9A227}
      .mpanel.teal .mhead .ttl:before{background:#3F8F8A}
      .mhead .tag{font-size:9pt;font-weight:normal;color:#4A443A;
        background:#fff;border:1px solid #E6D49C;border-radius:3mm;
        padding:.5mm 3mm}
      .mpanel.teal .mhead .tag{border-color:#AFD0CD}
      table.mt{width:100%;margin:0;border-collapse:collapse;font-size:10.5pt}
      table.mt th{background:#FCF8EC;color:#1E1A14;padding:2.2mm 1.2mm;
        border:none;border-left:1px solid #F1E7C9;
        border-bottom:2px solid #E4CF8E;font-size:9.5pt;white-space:normal;
        line-height:1.25}
      .teal table.mt th{background:#F3F8F8;border-left-color:#DDEBEA;
        border-bottom-color:#9FC7C3}
      table.mt td{padding:2.2mm 1.2mm;text-align:center;border:none;
        border-left:1px solid #F3EEDF;border-bottom:1px solid #F0EBDD}
      .teal table.mt td{border-left-color:#E6F0EF;border-bottom-color:#E6F0EF}
      table.mt th:last-child,table.mt td:last-child{border-left:none}
      table.mt tr.z td{background:#FDFBF5}
      table.mt td.b{font-weight:bold;white-space:nowrap;padding:2.2mm 3mm}
      table.mt td.em{font-weight:bold;color:#6E5A16}
      table.mt tr.tot td{background:#F6EACB;color:#5A4A14;font-weight:bold;
        border-top:1.5px solid #E4CF8E}
      table.mt tr.real td{background:#EEF3F9}
      table.mt tr.real td.b{color:#2F5680}
      table.mt td.cl{background:#E4F0EF;font-weight:bold}
      table.mt td.ok{color:#0F5A24;background:#EAF3EC;font-weight:bold}
      table.mt td.bad{color:#A33131;background:#F8EAEA;font-weight:bold}
      .mstw{text-align:center;margin-top:2mm}
      .mst{display:inline-block;padding:2mm 7mm;border-radius:5mm;
        font-size:11.5pt;font-weight:bold}
      .mst.ok{color:#0F5A24;background:#EEF6F0;border:1px solid #9CC5A6}
      .mst.bad{color:#A33131;background:#FAEEEE;border:1px solid #DDA9A9}
    </style>"""

    def panel(title, tag, table, cls=""):
        return (f'<div class="mpanel {cls}"><div class="mhead">'
                f'<span class="ttl">{title}</span>'
                f'<span class="tag">{tag}</span></div>'
                f'<table class="mt">{table}</table></div>')

    # (5.12.19) فواقد الورشة من الدفتر: حساباتها على أعمدةٍ متجاورة كما في
    # الشاشة، وتحتها شريط الإجمالي — بلا لوحة خياس الإنتاج
    n_wl = (sysv.get("counts") or {}).get("losses", 0)
    ncol = ms.wl_columns(len(wl_rows))
    per = max(1, -(-len(wl_rows) // ncol)) if wl_rows else 1
    wcols = ""
    for i in range(ncol):
        chunk = wl_rows[i * per:(i + 1) * per]
        h = "<tr><th>الحساب</th><th>الكمية</th></tr>"
        for j, r in enumerate(chunk):
            v = _kv_g(r["v18"])
            h += (f'<tr{" class=z" if j % 2 else ""}><td class="b">'
                  f'{_esc(r["label"])}</td><td class="'
                  f'{"neg" if v < -0.0049 else "em"}">{f(v)}</td></tr>')
        h += "<tr><td>&nbsp;</td><td></td></tr>" * (per - len(chunk))
        wcols += f'<table class="mt">{h}</table>'
    wl_html = (f'<div class="mpanel"><div class="mhead"><span class="ttl">'
               f'فواقد الورشة — من الدفتر</span><span class="tag">'
               f'{en(len(wl_rows))} حساب · {en(n_wl)} سند · {unit}</span></div>'
               f'<div class="wlgrid c{ncol}">{wcols}</div>'
               f'<div class="wltot"><span>{ms.LEDGER_TOTAL}</span>'
               f'<span>{f(_kv_g(wl_total))} {unit}</span></div></div>')
    other = abs(float(sysv.get("other") or 0)) >= 0.0005 or man.get("other")
    keys = [k for k in ("opening", "supply", "stones", "losses", "gold",
                        "other", "closing") if k != "other" or other]
    sysd = {k: _kv_g(sysv.get(k, 0)) for k in keys}

    def cl(k):
        return ' class="cl"' if k == "closing" else ""

    bt = "<tr><th>البيان</th>" + "".join(
        f"<th>{(ms.SIGNS.get(k, '=' if k == 'closing' else '') + ' ').strip()}"
        f" {ms.LABELS[k]}</th>" for k in keys) + "</tr>"
    bt += ('<tr><td class="b">النظام (دفتر الأستاذ)</td>'
           + "".join(f"<td{cl(k)}>{f(sysd[k])}</td>" for k in keys) + "</tr>")
    bt += ('<tr class="real"><td class="b">الرصيد الواقعي</td>'
           + "".join(f"<td{cl(k)}>{f(man.get(k, 0))}</td>" for k in keys)
           + "</tr>")
    bt += ('<tr><td class="b">الفرق</td>' + "".join(
        f'<td class="{"bad" if abs(man.get(k, 0) - sysd[k]) >= 0.005 else "ok"}">'
        f'{f(man.get(k, 0) - sysd[k])}</td>' for k in keys) + "</tr>")
    diff = man["closing"] - sysd["closing"]
    entered = any(abs(man.get(k, 0)) >= 0.0005 for k in ms.COLS)
    status = ("" if not entered else
              '<div class="mstw"><span class="mst ok">✔ الرصيد الواقعي'
              ' مطابقٌ لرصيد النظام</span></div>' if abs(diff) < 0.005 else
              f'<div class="mstw"><span class="mst bad">✘ غير مطابق — الفرق'
              f' في رصيد النهاية {f(diff)} {unit}</span></div>')
    meta = f'''{TBL}
      <tr>{cells(thw("الفترة"), f'<td>{en(period_label or f"{d1} ← {d2}")}</td>',
                 thw("تاريخ الطباعة"), f'<td>{en(today)}</td>')}</tr>
    </table>'''
    return (_header("ملخص قسم التصنيع", "—", today, show_meta=False) + css
            + meta
            + wl_html
            + panel("رصيد خزينة التصنيع — دفتر الأستاذ", f"الأرقام بـ {unit}",
                    bt, "teal")
            + status + _footer(""))


def _kv_g(v18):
    from services import karat_view as kv
    return kv.g(float(v18 or 0))


def _tpl_turnover(conn, _id=0, date_from=None, date_to=None):
    """تقرير دوران المخزون: أربع لوحات، كل واحدة في جدول مستقل بترويسة
    باسمها وإجمالَي الوزن المقيد والقائم في نهايته."""
    from models import inventory
    data = inventory.turnover_all(conn, date_from, date_to)
    today = _qd(QtCore.QDate.currentDate())

    blocks = ""
    for key, title, hint in inventory.TURNOVER_PANELS:
        d = data[key]
        # الوارد يعرض المُرجِع، والصادر يعرض البائع
        _ret = "مرتجعة" in title
        _key = "returner" if _ret else "buyer"
        rows_html = "".join(
            "<tr>" + cells(f'<td>{en(i["wo"])}</td>',
                           f'<td>{en(i.get(_key) or "—")}</td>',
                           f'<td>{_gw(i["reg"])}</td>',
                           f'<td>{_gw(i["standing"])}</td>') + "</tr>"
            for i in d["items"])
        if not rows_html:
            rows_html = f'<tr><td {TD} colspan="4">لا توجد أطقم</td></tr>'
        blocks += f'''
    <table class="titlebar" width="100%" cellspacing="0" cellpadding="6">
      <tr><td width="100%">{title} — {d["count"]} طقم</td></tr>
    </table>
    <div class="note">{hint}</div>
    {TBL}
      <tr>{cells(thw("الباركود"),
                 thw("المُرجِع" if _ret else "البائع"),
                 thw("الوزن المقيد"), thw("الوزن القائم"))}</tr>
      {rows_html}
      <tr>{cells(thw("الإجمالي"), thw(f'{d["count"]} طقم'),
                 thw(_gw(d["total_reg"])),
                 thw(_gw(d["total_standing"])))}</tr>
    </table><br/>'''

    body = f'''
    {TBL}
      <tr><th>الفترة من</th><td>{en(date_from or "—")}</td>
          <th>إلى</th><td>{en(date_to or "—")}</td>
          <th>تاريخ الطباعة</th><td>{en(today)}</td></tr>
    </table><br/>
    {blocks}'''
    return (_header("تقرير دوران المخزون — تتبّع أرقام الباركود",
                    "—", today, show_meta=False) + body + _footer(""))


def _tpl_balances(conn, entity_type, rows, show="both"):
    """كشف الأرصدة المجمعة.

    ترتيب الأعمدة: الجهة · ذهب 18 · الحالة · الأجور · الحالة.
    **الخلل السابق**: الرأس كان خمسة أعمدة والصف ستة (بعمود ترقيم)،
    فتنزاح كل القيم عموداً وتظهر تحت عناوين خاطئة.
    """
    from models.entities import DUAL_LABELS, TYPE_LABELS

    def _side(v):
        return "مدين" if v >= 0 else "دائن"

    # 5.11.18: الذهب وحده أو النقد وحده أو كلاهما — كما اختار المستخدم
    sg, sc = show in ("both", "gold"), show in ("both", "cash")
    # 5.12.96: الشريك (جاري · رأس مال) والموظف والعامل (سلف · مستحقات)
    # بحسابيهم — كانت الورقة تطبع الأول وحده وإجماليها غير إجمالي الشاشة
    dual = DUAL_LABELS.get(str(entity_type or ""))
    keys = lambda k: ((k, "cap_" + k) if dual else (k,))      # noqa: E731
    val = lambda r, k: float(r.get(k) or 0)                   # noqa: E731
    if dual and show == "both" and not any(
            abs(val(r, k)) >= 0.0005 for r in rows for k in keys("gold")):
        sg = not sc                  # السلف والمستحقات نقدٌ وحده

    def _two(v, txt):
        return (f'<td>{txt}</td><td>{_side(v)}</td>' if not dual else
                f'<td>{txt} {_side(v) if abs(v) >= 0.0005 else ""}</td>')
    body_rows = ""
    for r in rows:
        body_rows += (
            f'<tr><td class="r">{_esc(r["name"])}</td>'
            + ("".join(_two(val(r, k), _gw(abs(val(r, k))))
                       for k in keys("gold")) if sg else "")
            + ("".join(_two(val(r, k), _w(abs(val(r, k)), 2))
                       for k in keys("cash")) if sc else "") + '</tr>')
    ncol = 1 + 2 * (int(sg) + int(sc))
    if not body_rows:
        body_rows = f'<tr><td {TD} colspan="{ncol}">لا توجد أرصدة</td></tr>'

    # الإجماليات: مدين · دائن · الصافي لكل بُعد
    gv = [val(r, k) for r in rows for k in keys("gold")]
    cv = [val(r, k) for r in rows for k in keys("cash")]
    dg = round(sum(v for v in gv if v > 0), 3)
    cg = round(-sum(v for v in gv if v < 0), 3)
    dc = round(sum(v for v in cv if v > 0), 2)
    cc = round(-sum(v for v in cv if v < 0), 2)
    ng = round(dg - cg, 3)
    nc = round(dc - cc, 2)

    today = _qd(QtCore.QDate.currentDate())
    label = TYPE_LABELS.get(entity_type, entity_type or "")
    if str(entity_type or "").startswith("acc:"):     # مجموعةٌ في الدليل (5.11.15)
        try:
            a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                             (int(str(entity_type)[4:]),)).fetchone()
            label = f"{a['code']} — {a['name']}" if a else ""
        except Exception:                        # noqa: BLE001
            label = ""
    heads = [thw(TYPE_LABELS.get(entity_type) or "الجهة")] if dual else None
    if dual:
        heads += [thw(f"{t}<br/>ذهب ({_kunit()})") for t in dual if sg]
        heads += [thw(f"{t}<br/>نقد (ريال)") for t in dual if sc]
    gold_tot = ("<tr>" + cells(f'<td class="r"><b>ذهب ({_kunit()})</b></td>',
                               f'<td>{_gw(dg)}</td>', f'<td>{_gw(cg)}</td>',
                               f'<td><b>{_gw(ng)}</b> — {_side(ng)}</td>')
                + "</tr>")
    cash_tot = ("<tr>" + cells('<td class="r"><b>'
                               + ("النقد" if dual else "الأجور")
                               + ' (ريال)</b></td>',
                               f'<td>{_w(dc, 2)}</td>', f'<td>{_w(cc, 2)}</td>',
                               f'<td><b>{_w(nc, 2)}</b> — {_side(nc)}</td>')
                + "</tr>")
    body = f'''
    <div {WIDE}>تاريخ الكشف: <b>{en(today)}</b></div>
    {TBL}
      <tr>{cells(*(heads or [thw("الجهة", 34 if sg and sc else 52)]
                  + ([thw(f"ذهب ({_kunit()})", 18 if sc else 30),
                      thw("الحالة", 12 if sc else 18)] if sg else [])
                  + ([thw("الأجور (ريال)", 24 if sg else 30),
                      thw("الحالة", 12 if sg else 18)] if sc else [])))}</tr>
      {body_rows}
    </table>

    <table class="items totals" width="100%" cellspacing="0"
           cellpadding="6" style="margin-top:8px">
      <tr>{cells(thw("الإجمالي", 34), thw("مدين", 18),
                 thw("دائن", 18), thw("الصافي", 30))}</tr>
      {gold_tot if sg else ""}
      {cash_tot if sc else ""}
      <tr>{cells('<td class="r">عدد الجهات</td>',
                 f'<td {TD} colspan="3">{en(len(rows))} جهة</td>')}</tr>
    </table>

    <table class="sig" width="100%" cellspacing="0" cellpadding="6">
      <tr><td width="50%"></td>
          <td width="50%" align="center" style="text-align:center;">
            التوقيع<br/>...........................</td></tr>
    </table>
    '''
    return (_header(f"كشف الأرصدة المجمعة — {label}", "—", today,
                    show_meta=False) + body)


def _tpl_screen_view(conn, _id=0, view=None, title="", note=""):
    """**الورقة صورةُ الشاشة** (5.0.1): الجدول كما يظهر — أعمدته الظاهرة
    بعناوينها، وأسطره الظاهرة وحدها بترتيبها (بعد البحث والفرز والطيّ)،
    وصفوف الإجمالي بارزة. يُستعمل حين تعرض الشاشة ما لا يعرفه قالبها
    (بحث Ctrl+F مثلاً) — فلا تخرج الورقة بغير ما رآه المستخدم."""
    import html as _h
    v = view or {}
    heads = list(v.get("headers") or [])
    widths = list(v.get("widths") or [])
    if len(widths) != len(heads):
        widths = [round(100.0 / max(len(heads), 1), 1)] * len(heads)

    def _esc(t):
        return _h.escape(str(t or "")).replace("\n", "<br/>")
    head = cells(*[
        f'<th width="{w}%" style="width:{w}%;">{_esc(h)}</th>'
        for h, w in zip(heads, widths)])
    body = ""
    for r in v.get("rows") or []:
        tds = []
        for t, isnum in zip(r.get("cells") or [], r.get("num") or []):
            tds.append(f'<td>{en(_esc(t))}</td>' if isnum
                       else f'<td class="r">{_esc(t)}</td>')
        style = (' style="font-weight:bold; background:#F2EBD9;"'
                 if r.get("total") else "")
        body += f"<tr{style}>" + cells(*tds) + "</tr>"
    if not body:
        body = (f'<tr><td {TD} colspan="{max(len(heads), 1)}">'
                "لا توجد أسطر ظاهرة</td></tr>")
    today = _qd(QtCore.QDate.currentDate())
    meta = (f'{TBL}<tr><td {TH} width="20%">المعروض</td>'
            f'<td class="r">{_esc(note) or "—"}</td></tr>'
            f'<tr><th>تاريخ الطباعة</th><td>{en(today)}</td></tr></table>')
    return (_header(title or "تقرير", "", today, show_meta=False) + meta
            + f'{TBL}<tr>{head}</tr>{body}'
              '</table>')


# أنواع التقارير والقوائم: تُطبع صورةَ الشاشة متى رشّح بحث Ctrl+F جدولها
# (المستند المفرد — فاتورة وسند — يبقى بقالبه دائماً، وكشف الحساب يمرّر
# أسطره المعروضة بنفسه).
_REPORT_TYPES = {
    "balances", "turnover", "aging", "tax_sales_register",
    "purchases_register", "day_close", "trial_balance", "coa_list",
    "workshop_losses_log", "workshop_accounts", "customer_board",
    "dash_panel", "cash_flow", "income_statement", "financial_position",
    "balance_tree", "equity_changes", "doc_edits", "stock_aging",
    "dossier", "scrap_karat", "party_group", "party_groups_all",
    "models_catalog", "models_received", "orders_production",
    "mfg_target", "mfg_salary", "mfg_summary", "italian_statement"}


def as_shown(parent, doc_type, doc_id, kw):
    """(النوع، المعرّف، المعطيات) بعد مراعاة ما على الشاشة.

    إن كان في الشاشة جدولٌ رشّحه بحث Ctrl+F (أسطرٌ مخفية والشريط مفتوح
    بنصّ)، طُبع ذلك الجدول كما هو بدل القالب الذي يقرأ كل الأسطر من
    القاعدة. وإلا بقي الطلب كما هو."""
    if doc_type not in _REPORT_TYPES or parent is None \
            or kw.get("view") is not None:
        return doc_type, doc_id, kw
    try:
        from ui.widgets import table_search
        hit = table_search.active_filter(parent)
    except Exception:
        hit = None
    if not hit:
        return doc_type, doc_id, kw
    view, query = hit
    from ui.widgets.common import view_snapshot
    title = DOC_TITLES.get(doc_type) or "تقرير"
    note = f"مرشَّح بالبحث: «{query}»"
    if kw.get("date_from") or kw.get("date_to"):
        note += (f" · من {kw.get('date_from') or '—'}"
                 f" إلى {kw.get('date_to') or '—'}")
    elif kw.get("as_of"):
        note += f" · حتى {kw.get('as_of')}"
    return "screen_view", 0, {"view": view_snapshot(
        view, skip=("معاينة", "كشف حساب")), "title": title, "note": note}


DOC_TITLES = {
    "italian_statement": "كشف ايطالي / نواعم",
    "balances": "أرصدة الحسابات", "turnover": "حركة الأطقم",
    "sales_sets": "المبيعات — أين صارت الأطقم",
    "invoices_combined": "مبيعات / مرتجعات",
    "invoices_models_combined": "مبيعات / مرتجعات — صور الموديلات",
    "aging": "أعمار الديون", "tax_sales_register": "سجل المبيعات الضريبية",
    "purchases_register": "سجل المشتريات", "day_close": "إقفال اليوم",
    "trial_balance": "ميزان المراجعة", "coa_list": "دليل الحسابات",
    "workshop_losses_log": "سجل خزينة التصنيع",
    "khazina_summary": "ملخص إنتاج خزينة التصنيع",
    "workshop_accounts": "حسابات الورش", "customer_board": "العملاء",
    "dash_panel": "لوحة التحكم", "cash_flow": "قائمة التدفقات النقدية",
    "income_statement": "قائمة الدخل",
    "financial_position": "قائمة المركز المالي",
    "balance_tree": "شجرة الأرصدة", "equity_changes": "التغيرات في حقوق الملكية",
    "doc_edits": "سجل التعديلات", "stock_aging": "أعمار المخزون",
    "dossier": "ملف الجهة", "scrap_karat": "صندوق الكسر",
    "party_group": "مجموعة", "party_groups_all": "المجموعات",
    "models_catalog": "دليل الموديلات", "models_received": "الموديلات الواردة",
    "orders_production": "طلبات الإنتاج", "mfg_target": "التارجت",
    "mfg_salary": "رواتب التصنيع", "mfg_summary": "تكاليف التصنيع"}


# ══ نصوص المستخدم في القوالب (5.12.115) ══
# القوالب تكتب الأسماء والبيانات في صفحة HTML كما هي: اسمٌ أو بيانٌ فيه «<»
# كان يضيع نصفه من الورقة أو يُفسد جدولها (وفي رابط المدير يُنفَّذ ما فيه).
# فكل نصٍّ يُقرأ من القاعدة لقالبٍ تُستبدل علامتاه بحرفين خاصّين لا يُكتبان،
# ثم يعودان في الورقة الجاهزة `&lt;` و`&gt;` (`shown`) — موضعٌ واحدٌ لكل
# القوالب، والنص يظهر كما كُتب، ومن رمّز نصّه بنفسه لا يتغيّر عليه شيء.
_ANGLE = str.maketrans("<>", "\ue000\ue001")


def shown(html):
    """الورقة الجاهزة: علامتا نصوص المستخدم كما كتبها — مرمّزتين."""
    if isinstance(html, str) and ("\ue000" in html or "\ue001" in html):
        return html.replace("\ue000", "&lt;").replace("\ue001", "&gt;")
    return html


def _plain(v):
    """النص — والقائمة والسطر من نصوص — بلا علامتي الأوسمة."""
    if isinstance(v, str):
        return v.translate(_ANGLE) if "<" in v or ">" in v else v
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)([_plain(x) for x in v]) if type(v) in (
            list, tuple) else v
    return v


def _db_text(b):
    s = b.decode("utf-8", "replace")
    return s.translate(_ANGLE) if b"<" in b or b">" in b else s


@contextlib.contextmanager
def safe_text(conn):
    """قراءة النصوص لقالبٍ داخل هذه الكتلة — ثم يعود الاتصال كما كان."""
    prev = conn.text_factory
    conn.text_factory = _db_text
    try:
        yield conn
    finally:
        conn.text_factory = prev


def _render(fn, conn, doc_type, doc_id, kw):
    if doc_type == "screen_view":            # يرمّز ما فيه بنفسه
        return fn(conn, doc_type, doc_id, **kw)
    for k in ("rows", "ratios", "title", "note", "op_label"):
        if kw.get(k):
            kw[k] = _plain(kw[k])
    with safe_text(conn):
        return shown(fn(conn, doc_type, doc_id, **kw))


def build_body(doc_type, doc_id, **kw):
    """يبني **جسم** المستند فقط (بلا ترويسة HTML ولا أنماط).

    يستخدمه محرك الطباعة عبر المتصفح (`services.browser_print`) الذي
    يوفّر أنماطه الكاملة بنفسه.
    """
    return read_first(lambda conn: _render(_body, conn, doc_type, doc_id, kw))


def _body(conn, doc_type, doc_id, **kw):
    if doc_type == "screen_view":
        return _tpl_screen_view(conn, 0, kw.get("view"),
                                kw.get("title") or "",
                                kw.get("note") or "")
    if doc_type == "statement":
        return en(_tpl_statement(conn, doc_id, kw.get("date_from"),
                                 kw.get("date_to"),
                                 _karat_kw(kw), kw.get("rows"),
                                 kw.get("op_label") or "",
                                 kw.get("diamonds")))
    if doc_type == "balances":
        return en(_tpl_balances(conn, doc_id, kw.get("rows") or [],
                                kw.get("show") or "both"))
    if doc_type == "customer_analytics":
        return en(_tpl_customer_analytics(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("visible"), kw.get("expanded"),
            _karat_kw(kw), kw.get("mode") or "detail",
            kw.get("merged"), kw.get("side") or "sale"))
    if doc_type in ("mfg_target", "mfg_salary", "mfg_summary"):
        return en(_tpl_mfg(conn, doc_id, kw.get("period"),
                           kw.get("targets"), kw.get("salaries"),
                           doc_type))
    if doc_type == "turnover":
        return en(_tpl_turnover(conn, doc_id, kw.get("date_from"),
                                kw.get("date_to")))
    if doc_type == "khazina_summary":
        return en(_tpl_khazina_summary(conn, doc_id, kw.get("date_from"),
                                       kw.get("date_to")))
    if doc_type == "tax_sales_register":
        return en(_tpl_tax_sales_register(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("q") or "", kw.get("kind")))
    if doc_type == "purchases_register":
        return en(_tpl_purchases_register(
            conn, doc_id, kw.get("date_from"), kw.get("date_to")))
    if doc_type == "workshop_losses" and doc_id:
        return en(_tpl_workshop_loss_doc(conn, doc_id))
    if doc_type in ("workshop_losses", "workshop_losses_log"):
        return en(_tpl_workshop_losses(conn, doc_id,
                                       kw.get("date_from"),
                                       kw.get("date_to")))
    if doc_type == "models_catalog":
        return en(_tpl_models_catalog(conn, doc_id,
                                      kw.get("mode", "all"),
                                      kw.get("sort", "az"),
                                      kw.get("expanded")))
    if doc_type == "models_received":
        return en(_tpl_models_received(conn, doc_id,
                                       kw.get("date_from"),
                                       kw.get("date_to"),
                                       kw.get("mode", "all"),
                                       kw.get("sort", "az")))
    if doc_type == "dossier_models":
        return en(_tpl_dossier_models(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("per_page", 4), kw.get("with_bg", False),
            kw.get("min_count", 1)))
    if doc_type == "models_received_photos":
        return en(_tpl_models_received_photos(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("mode", "all"), kw.get("sort", "az"),
            kw.get("per_page", 4), kw.get("with_bg", False),
            kw.get("only"), kw.get("min_count", 1),
            stones=bool(kw.get("stones"))))
    if doc_type == "panel_photos":
        return en(_tpl_panel_photos(
            conn, doc_id, kw.get("panel", "sales"), kw.get("date_from"),
            kw.get("date_to"), kw.get("merged", False),
            kw.get("karat", 18), kw.get("title", ""),
            kw.get("total", ""), kw.get("per_page", 4),
            kw.get("with_bg", False), kw.get("min_count", 1),
            kw.get("side") or "sale"))
    if doc_type == "model_photos":
        return en(_tpl_model_photos(conn, doc_id,
                                    kw.get("min_count", 3),
                                    kw.get("mode", "all"),
                                    kw.get("sort", "az"),
                                    kw.get("per_page", 4),
                                    kw.get("with_bg", False),
                                    kw.get("only"),
                                    stones=bool(kw.get("stones")),
                                    date_from=kw.get("date_from"),
                                    date_to=kw.get("date_to"),
                                    nostones=bool(kw.get("nostones"))))
    if doc_type == "italian_statement":
        return en(_tpl_italian(conn, 0, kw.get("date_from"),
                               kw.get("date_to")))
    if doc_type == "dash_panel":
        return en(_tpl_dash_panel(
            conn, doc_id, kw.get("title", ""),
            kw.get("kind", "accounts"), kw.get("codes"),
            kw.get("ratios"), kw.get("date_from"),
            kw.get("date_to"), kw.get("search", ""),
            kw.get("unit"), kw.get("mode") or "detail",
            hidden=kw.get("hidden"), only=kw.get("only")))
    if doc_type == "aging":
        return en(_tpl_aging(conn, doc_id,
                             kw.get("entity_type", "customer"),
                             kw.get("as_of"), kw.get("dim", "both"),
                             kw.get("only")))
    if doc_type == "day_close":
        return en(_tpl_day_close(conn, doc_id, kw.get("date")))
    if doc_type == "model_profit":
        return _tpl_model_profit(conn, doc_id, kw.get("rows"),
                                 kw.get("date_to"), kw.get("photo"),
                                 kw.get("per_page"),
                                 kw.get("with_bg", False))
    if doc_type == "stock_aging":
        return en(_tpl_stock_aging(conn, doc_id, kw.get("as_of"),
                                   kw.get("model"),
                                   kw.get("detail", False)))
    if doc_type == "dossier":
        return en(_tpl_dossier(conn, doc_id, kw.get("date_from"),
                               kw.get("date_to")))
    if doc_type == "doc_edits":
        return en(_tpl_doc_edits(conn, doc_id, kw.get("date_from"),
                                 kw.get("date_to"),
                                 kw.get("source_table"),
                                 kw.get("min_lag", 0)))
    if doc_type == "balance_tree":
        return en(_tpl_balance_tree(conn, doc_id, kw.get("date_to"),
                                    kw.get("max_level", 3),
                                    kw.get("hide_zero", True)))
    if doc_type == "trial_balance":
        return en(_tpl_trial_balance(conn, doc_id, kw.get("date_from"),
                                     kw.get("date_to"),
                                     kw.get("include_zero", False),
                                     kw.get("dim", "cash"),
                                     kw.get("max_level", 9)))
    if doc_type == "financial_position":
        return en(_tpl_financial_position(conn, doc_id, kw.get("as_of"),
                                          kw.get("compare_to")))
    if doc_type == "fs_notes":
        return en(_tpl_fs_notes(conn, doc_id, kw.get("date_from"),
                                kw.get("date_to"),
                                kw.get("compare", True)))
    if doc_type == "fs_full":
        return en(_tpl_fs_full(conn, doc_id, kw.get("date_from"),
                               kw.get("date_to"), kw.get("compare", True),
                               kw.get("method", "indirect")))
    if doc_type == "zakat_calc":
        return en(_tpl_zakat_calc(conn, doc_id, kw.get("date_from"),
                                  kw.get("date_to"),
                                  kw.get("extra_add", 0.0),
                                  kw.get("extra_ded", 0.0)))
    if doc_type == "equity_changes":
        return en(_tpl_equity_changes(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("dim", "cash")))
    if doc_type == "cash_flow":
        return en(_tpl_cash_flow(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("method", "indirect")))
    if doc_type == "income_statement":
        return en(_tpl_income_statement(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("show_accounts", False)))
    if doc_type == "workshop_accounts":
        return en(_tpl_workshop_accounts(conn, doc_id,
                                         kw.get("rows") or [],
                                         kw.get("date_from"),
                                         kw.get("date_to")))
    fn = BUILDERS.get(doc_type)
    if not fn:
        raise ValueError(f"لا يوجد قالب طباعة للنوع: {doc_type}")
    # القوالب التي تقبل معطيات إضافية تستقبلها، وغيرها بالمعرّف فقط
    try:
        import inspect
        params = set(inspect.signature(fn).parameters)
        extra = {k: v for k, v in kw.items() if k in params}
    except Exception:
        extra = {}
    return en(fn(conn, doc_id, **extra) if extra else fn(conn, doc_id))


# ══ 5.12.90: قالب الأرصدة الافتتاحية — لكل عملية ولكل حساب ══
# كانت أرقام الباركود الافتتاحية تُطبع «سند توريد»، وأرصدة الجهات «قيد
# يومية». هنا ورقةٌ واحدة لهما (`opening_docs`).
# 5.12.91 (بطلب صاحب النظام): «طابعٌ بسيط بلا تفاصيل كثيرة ولا نصوص ولا
# توضيحات»: العنوان «أرصدة افتتاحية»، ثم الحساب والعملية، ثم جدول ما أُدخل —
# والعمود الذي لا شيء فيه لا يظهر.
_OPENING_TITLE = "أرصدة افتتاحية"


def _opening_table(cols, rows):
    """جدولٌ بأعمدته المستعملة وحدها، وصف «الإجمالي» إن زادت أسطره على واحد.

    `cols`: [(العنوان، قيمة الصف، الإجمالي أو None، محاذاةٌ أو None)]."""
    cells_of = [[c[1](i, r) for i, r in enumerate(rows, 1)] for c in cols]
    keep = [k for k, vals in enumerate(cells_of) if any(vals)]
    html = "<tr>" + cells(*[thw(cols[k][0]) for k in keep]) + "</tr>"
    for i in range(len(rows)):
        html += "<tr>" + cells(*[
            tdw(cells_of[k][i] or "—", **({"align": cols[k][3]}
                                          if cols[k][3] else {}))
            for k in keep]) + "</tr>"
    if len(rows) > 1:
        foot = [cols[k][2] or "" for k in keep]
        # الكلمة في أول عمودٍ بلا مجموع بعد «م» — وإلا فتحت «م» نفسها
        foot[next((i for i, k in enumerate(keep) if i and cols[k][2] is None
                   and not any(foot[:i])), 0)] = "الإجمالي"
        html += ('<tr class="total">' + cells(*[thw(x) for x in foot])
                 + "</tr>")
    return f"{TBL}{html}</table>"


def _opening_sets(sets, no_of=None):
    """جدول أطقم الرصيد الافتتاحي كما أُدخلت. `no_of` {القيد: رقمه}: عمود
    «العملية» في ورقة الحساب التي تجمع أكثر من عملية."""
    from html import escape as _x

    def g(k):
        return lambda _i, s: _gw(s[k]) if abs(s[k]) >= 0.0005 else ""

    def total(k):
        return _gw(sum(s[k] for s in sets))

    stones = any(abs(s["small"]) + abs(s["big"]) >= 0.0005 for s in sets)
    cols = [("م", lambda i, _s: en(str(i)), None, None)]
    if no_of:
        cols.append(("العملية", lambda _i, s: en(_x(str(
            no_of.get(s["eid"], "")))), None, None))
    cols += [("الباركود", lambda _i, s: f'<b>{en(_x(s["wo_no"]))}</b>',
              None, None),
             ("الموديل", lambda _i, s: "" if s["bulk"] else _x(s["model"]),
              None, None)]
    if stones:                       # بلا أحجار: الذهب هو الوزن نفسه
        cols += [("الذهب", g("gold"), total("gold"), None),
                 ("الفصوص", g("small"), total("small"), None),
                 ("الأحجار", g("big"), total("big"), None)]
    cols += [(f"الوزن ({_kunit()})", lambda _i, s: f'<b>{_gw(s["weight"])}</b>',
              total("weight"), None),
             ("الأجر/جم", lambda _i, s: _w(_krate(s["wage"])) if s["wage"]
              else "", None, None)]
    return _opening_table(cols, sets)


def _opening_lines(rows, *first):
    """جدول الأرصدة: أعمدة التعريف (`first`: [(العنوان، المفتاح)]) ثم الذهب
    والنقد مديناً ودائناً، والبيان إن كتبه المستخدم."""
    from html import escape as _x

    def money(k, f, least):
        return ((lambda _i, r: f(r[k]) if abs(r[k]) >= least else ""),
                f(sum(r[k] for r in rows)))

    cols = [("م", lambda i, _r: en(str(i)) if len(rows) > 1 else "", None,
             None)]
    cols += [(t, lambda _i, r, k=k: en(_x(str(r.get(k) or "")))
              if k != "name" else _x(str(r.get(k) or "")), None,
              "right" if k == "name" else None) for t, k in first]
    for t, k, f, least in (
            (f"ذهب مدين ({_kunit()})", "gold_debit", _gw, 0.0005),
            (f"ذهب دائن ({_kunit()})", "gold_credit", _gw, 0.0005),
            ("أجور/نقد مدين", "cash_debit", _w, 0.005),
            ("أجور/نقد دائن", "cash_credit", _w, 0.005)):
        one, tot = money(k, f, least)
        cols.append((t, one, tot, None))
    cols.append(("البيان", lambda _i, r: _x(_opening_desc(r)), None, None))
    return _opening_table(cols, rows)


def _opening_desc(r):
    """ما كتبه المستخدم بياناً — لا العبارة التي يضعها البرنامج."""
    t = str(r.get("desc") or "").strip()
    for lead in ("رصيد افتتاحي بالعيارات", "رصيد افتتاحي",
                 "رأس المال التأسيسي"):
        if t.startswith(lead):
            t = t[len(lead):].strip(" —-")
            break
    name = str(r.get("name") or "").strip()
    return "" if t == name or name.endswith(t) else t


def _opening_head(name="", op=None):
    """سطرٌ واحد فوق الجدول: الحساب · العملية · التاريخ."""
    from html import escape as _x
    pairs = [("الحساب", _x(name))] if name else []
    if op:
        pairs += [("العملية", f'{en(_x(op["no"]))} — {_x(op["label"])}'),
                  ("التاريخ", en(_x(op["date"])))]
    if not pairs:
        return ""
    return (f"{TBL}<tr>" + cells(*[c for k, v in pairs for c in (
        thw(k), tdw(f"<b>{v}</b>"))]) + "</tr></table>")


def _opening_op(o):
    """عمليةٌ واحدة: أطقم كل حسابٍ تحت اسمه، أو أرصدة الحسابات في جدول."""
    from models import opening_docs as od
    accs = list({x["account_id"]: x for x in o["lines"]}.values())
    if o["kind"] != od.SETS:
        one = len(accs) == 1
        return (_opening_head(accs[0]["name"] if one else "", o)
                + _opening_lines(o["lines"],
                                 *(() if one else (("الحساب", "name"),))))
    return "<br/>".join(
        _opening_head(a["name"], o) + _opening_sets(st) for a, st in
        ((a, [s for s in o["sets"] if s["account_id"] == a["account_id"]])
         for a in accs) if st)


def _opening_page(body):
    return _header(_OPENING_TITLE, "", "", show_meta=False) + body


def _tpl_opening_entry(conn, entry_id, entries=None):
    """**ورقة العملية**: ما رُحّل في عملية افتتاحٍ واحدة.

    `entries`: قيود الدفعة نفسها حين تُرحَّل معاً (أرصدة جهاتٍ وأرقام باركود
    لأكثر من حساب) — في ورقةٍ واحدة، كلٌّ باسم حسابه وعمليته."""
    from models import opening_docs as od
    ids = list(dict.fromkeys(int(i) for i in (entries or [entry_id]) if i))
    ops = [o for i in ids for o in od.operations(conn, entry_id=i)]
    if not ops:
        raise ValueError("ليست عملية رصيدٍ افتتاحي، أو حُذفت")
    return _opening_page("<br/>".join(_opening_op(o) for o in ops))


def _tpl_opening_account(conn, account_id=0):
    """**ورقة الحساب**: كل ما افتُتح به حسابٌ واحد في هذه السنة. و0: كل
    الحسابات، سطرٌ لكل حساب بمجموعه."""
    from models import opening_docs as od
    if not int(account_id or 0):
        rows = od.accounts_summary(conn)
        if not rows:
            raise ValueError("لا أرصدة افتتاحية مرحّلة في هذه السنة")
        return _opening_page(_opening_lines(
            [dict(a, sets=a["sets"] or "") for a in rows],
            ("الحساب", "name"), ("الأطقم", "sets")))
    a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                     (int(account_id),)).fetchone()
    if not a:
        raise ValueError("الحساب غير موجود")
    ops = od.operations(conn, account_id=int(account_id))
    if not ops:
        raise ValueError(f"لا رصيد افتتاحي مرحّل لحساب «{a['name']}»")
    if len(ops) == 1:
        return _opening_page(_opening_op(ops[0]))
    parts = []
    rows = [dict(x, no=o["no"], date=o["date"]) for o in ops
            if o["kind"] != od.SETS for x in o["lines"]]
    if rows:
        parts.append(_opening_lines(rows, ("العملية", "no"),
                                    ("التاريخ", "date")))
    sets = [dict(s, eid=o["eid"]) for o in ops for s in o["sets"]]
    if sets:
        parts.append(_opening_sets(sets, {o["eid"]: o["no"] for o in ops}))
    return _opening_page(_opening_head(a["name"]) + "<br/>".join(parts))


def _tpl_work_order(conn, wo_id, entry_id=None):
    """قالب طباعة دفعة التوريد: كل أطقم القيد المجمّع نفسه.

    `entry_id` (5.12.90): قيد الحركة التي فُتحت منها الورقة. الرقم التجميعي
    (0010 · 00010) بطاقةٌ واحدة لكل دفعاته، فقيدُ بطاقته ليس قيد الدفعة."""
    wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الباركود غير موجود")
    if entry_id and conn.execute(
            "SELECT 1 FROM wo_batch_lines WHERE entry_id=? LIMIT 1",
            (int(entry_id),)).fetchone():
        wo = dict(wo, entry_id=int(entry_id))
    # 5.12.90: أرقام باركودٍ دخلت رصيداً افتتاحياً — بقالبها لا «سند توريد»
    from models import opening_docs as _od
    if _od.is_operation(conn, wo["entry_id"]):
        return _tpl_opening_entry(conn, wo["entry_id"])
    entry = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                         (wo["entry_id"],)).fetchone()
    # ══ نقرأ سطور الدفعة المحفوظة ══
    # القراءة من `work_orders` بـ`entry_id` تفشل في حالتين:
    #   • بعد التعديل: الأطقم تُربط بقيد جديد فلا يطابق قيد الكشف
    #   • الرقم التجميعي: سجل واحد مربوط بأول دفعة فقط
    # جدول سطور الدفعة يحفظ ما أُدخل فعلاً في كل قيد — فيصحّ دائماً.
    rows = []
    if entry:
        bl = conn.execute(
            "SELECT * FROM wo_batch_lines WHERE entry_id=?"
            " ORDER BY seq, id", (wo["entry_id"],)).fetchall()
        if bl:
            rows = [{
                "work_order_no": r["wo_no"],
                "gold_weight": r["gold"],
                "small_stones": r["small_stones"],
                "big_stones": r["big_stones"],
                "stones_after_discount": round(
                    (r["small_stones"] + r["big_stones"])
                    * (1 - r["discount_rate"]), 3),
                "standing_gold": round(
                    r["gold"] + r["small_stones"] + r["big_stones"], 3),
                "registered_weight": r["registered_weight"],
                "model_no": r["model_no"] or "",
            } for r in bl]
        else:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM work_orders WHERE entry_id=? AND is_deleted=0"
                " ORDER BY id", (wo["entry_id"],))]
    if not rows:
        rows = [dict(wo)]
    date = (entry["entry_date"] if entry else "") or ""
    desc = (entry["description"] if entry else "") or "توريد أطقم"

    body = ""
    t_gold = t_small = t_big = t_after = t_reg = t_stand = 0.0
    for r in rows:
        t_gold += r["gold_weight"] or 0
        t_small += r["small_stones"] or 0
        t_big += r["big_stones"] or 0
        t_after += r["stones_after_discount"] or 0
        t_reg += r["registered_weight"] or 0
        t_stand += r["standing_gold"] or 0
        body += "<tr>" + cells(
            tdw(en(r["work_order_no"])), tdw(_gw(r["gold_weight"])),
            tdw(_gw(r["small_stones"])), tdw(_gw(r["big_stones"])),
            tdw(_gw(r["stones_after_discount"])),
            tdw(_gw(r["standing_gold"])),
            tdw(_gw(r["registered_weight"]))) + "</tr>"
    if not body:
        body = f'<tr><td {TD} colspan="7">لا توجد أطقم</td></tr>'

    head = cells(thw("الباركود"), thw("الذهب"), thw("الفصوص"),
                 thw("الأحجار"), thw("بعد الخصم"), thw("الذهب القائم"),
                 # 5.12.106: دفعةٌ «عادي» (بلا فصوصٍ ولا أحجار): «الوزن»
                 thw("الوزن المقيد" if t_small or t_big else "الوزن"))
    foot = cells(thw("الإجمالي"), thw(_gw(t_gold)), thw(_gw(t_small)),
                 thw(_gw(t_big)), thw(_gw(t_after)), thw(_gw(t_stand)),
                 thw(_gw(t_reg)))
    meta = f'''{TBL}
      <tr>{cells(thw("رقم القيد"),
                 f'<td>{en("#" + str(wo["entry_id"] or ""))}</td>',
                 thw("التاريخ"), f'<td>{en(date)}</td>',
                 thw("عدد الأطقم"), f'<td>{en(str(len(rows)))}</td>')}</tr>
    </table><br/>'''
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
    try:
        from models import supply_docs as _sd
        _bi = _sd.batch_info(conn, wo["entry_id"])
    except Exception:
        _bi = None
    if _bi and _bi["no"]:
        _row = cells(thw("فاتورة الوارد"), f'<td>{en(_bi["no"])}</td>',
                     thw("المرجع"), f'<td>{_bi["ref"] or "—"}</td>',
                     thw("الدفعة"), f'<td>{en(_bi["date"])}</td>')
        meta = meta.replace("</table><br/>",
                            f"<tr>{_row}</tr></table><br/>", 1)
    return (_header("فاتورة وارد" if _bi and _bi["no"] else "سند توريد أطقم",
                    (_bi or {}).get("no") or "—", date,
                    show_meta=bool(_bi and _bi["no"]))
            + meta + table + _footer(desc))


# ══ 5.12.27: بطاقة الطقم — صورته كبيرةً بارزة وتحتها لوحة بياناته ══
# من «حركة الطقم»: ورقةٌ واحدة كبطاقة منتجٍ عالمية — الباركود بارزاً،
# ثم صورة الطقم بأكبر ما تتسع له الصفحة، ثم لوحة البيانات نفسها التي على
# الشاشة (الأوزان · الذهب · الفصوص · الأحجار · الموديل · مكانه الآن · دفعة
# التوريد ومرجعها). ألوانٌ فاتحة هادئة، وتخطيطٌ بالجداول فيصحّ في المحرّكين.
SET_CARD_PHOTO_MM = (182.0, 128.0)        # أقصى عرضٍ وارتفاعٍ للصورة

SET_CARD_CSS = """
<style>
  .sc-hero { width:100%; border-collapse:collapse; margin:2mm 0 3mm; }
  .sc-hero td { vertical-align:bottom; padding:0 1mm; }
  .sc-k { font-size:9pt; color:#8A7A55; }
  .sc-no { font-size:26pt; font-weight:bold; color:#2B2418;
           letter-spacing:0.5px; line-height:1.1; }
  .sc-chip { display:inline-block; border:1px solid #E2D6B8;
             background:#FBF7EE; color:#4A3A1E; border-radius:12px;
             padding:1mm 3.5mm; margin:0 0 0 1.5mm; font-size:10pt; }
  .sc-photo { width:100%; border-collapse:separate; border:1px solid #E6DCC3;
              border-radius:6px; background:#FFFFFF; }
  .sc-photo td { text-align:center; vertical-align:middle; padding:3mm; }
  .sc-photo img { object-fit:contain; max-height:none;
                  max-width:100%; }
  .sc-none { color:#A3967A; font-size:12pt; }
  .sc-title { font-size:11pt; font-weight:bold; color:#4A3A1E;
              border-bottom:2px solid #E2CF95; padding:0 1mm 1mm;
              margin:4mm 0 2mm; }
  table.sc-grid { width:100%; border-collapse:separate;
                  border-spacing:1.6mm; table-layout:fixed; }
  table.sc-grid td { border:1px solid #E6DFCB; border-radius:5px;
                     background:#FCFAF5; padding:2mm 1.5mm;
                     text-align:center; vertical-align:middle; }
  table.sc-grid td.key { background:#F6EFD9; border-color:#E2CF95; }
  .sc-l { font-size:8.6pt; color:#7A6A48; }
  .sc-v { font-size:15pt; font-weight:bold; color:#2B2418;
          margin-top:0.8mm; }
  .sc-v.t { font-size:11.5pt; }
  .sc-u { font-size:8pt; color:#8A7A55; font-weight:normal; }
  .sc-foot { margin-top:3mm; font-size:8pt; color:#9A8C6E;
             text-align:center; }
</style>
"""


def _set_card_photo(model_no):
    """(data-uri، عرض مم، ارتفاع مم) — الصورة بأكبر ما يتسع له مربعها مع
    حفظ نسبتها، أو ("", 0, 0) بلا صورة."""
    import base64
    try:
        from models import models_catalog as mc
        path = mc.image_path(model_no) if model_no else None
    except Exception:
        path = None
    if not path:
        return "", 0.0, 0.0
    data, ctype = b"", "image/jpeg"
    try:
        from services import models_web as _mw
        data, ctype = _mw.thumb(str(path), _mw.FULL_W)
    except Exception:
        data = b""
    if not data:
        try:
            data = open(str(path), "rb").read()
            ctype = "image/" + {"jpg": "jpeg"}.get(
                str(path).rsplit(".", 1)[-1].lower(),
                str(path).rsplit(".", 1)[-1].lower())
        except Exception:
            return "", 0.0, 0.0
    pw, ph = 4.0, 3.0
    try:
        from PyQt5 import QtGui
        im = QtGui.QImage()
        if im.loadFromData(data) and im.width() and im.height():
            pw, ph = float(im.width()), float(im.height())
    except Exception:
        pass
    mw, mh = SET_CARD_PHOTO_MM
    k = min(mw / pw, mh / ph)
    uri = ("data:" + (ctype or "image/jpeg") + ";base64,"
           + base64.b64encode(data).decode("ascii"))
    return uri, round(pw * k, 1), round(ph * k, 1)


def _tpl_set_card(conn, wo_id=0, wo_no=""):
    """بطاقة الطقم: صورته كبيرةً ثم لوحة بياناته (5.12.27)."""
    import datetime as _dt
    wo = None
    if wo_id:
        wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                          (wo_id,)).fetchone()
    if wo is None and wo_no:
        from models import inventory as _inv
        wo = _inv.get_wo_by_no(conn, wo_no)
    if wo is None:
        raise ValueError("الباركود غير موجود")
    from models import set_lookup
    d = set_lookup.details(conn, wo)
    bi = None
    if wo["entry_id"]:
        try:
            from models import supply_docs as _sd
            bi = _sd.batch_info(conn, wo["entry_id"])
        except Exception:
            bi = None
    unit = _kunit()
    model = d["model_no"] or ""

    uri, w_mm, h_mm = _set_card_photo(model)
    if uri:
        px = 3.78                                  # 96 نقطة/بوصة
        photo = (f'<img src="{uri}" width="{int(w_mm * px)}" '
                 f'height="{int(h_mm * px)}" style="width:{w_mm}mm;'
                 f'height:{h_mm}mm;" alt=""/>')
        box_h = SET_CARD_PHOTO_MM[1] + 6
    else:
        photo = ('<div class="sc-none">لا توجد صورة لهذا الموديل'
                 + (f" ({_esc(model)})" if model else "") + "</div>")
        box_h = 40
    chips = "".join(
        f'<span class="sc-chip">{lbl}: <b>{_esc(val)}</b></span>'
        for lbl, val in (("الموديل", model), ("النوع", d["item_type"]))
        if val)
    hero = (f'<table class="sc-hero"><tr>'
            f'<td align="right" style="text-align:right;">'
            f'<div class="sc-k">الباركود</div>'
            f'<div class="sc-no">{en(_esc(d["work_order_no"]))}</div></td>'
            f'<td align="left" style="text-align:left;">{chips}</td>'
            f'</tr></table>')
    photo_tbl = (f'<table class="sc-photo" width="100%" cellspacing="0">'
                 f'<tr><td height="{int(box_h * 3.78)}" style="height:'
                 f'{box_h}mm;" align="center">{photo}</td></tr></table>')

    def tile(label, value, num=True, key=False, span=1, raw=False):
        v = (f'{value} <span class="sc-u">{unit}</span>' if num
             else value if raw else _esc(value or "—"))
        cls = ' class="key"' if key else ""
        return (f'<td colspan="{span}"{cls}>'
                f'<div class="sc-l">{label}</div>'
                f'<div class="sc-v{"" if num else " t"}">{en(v)}</div></td>')

    where = d["where"] or {}
    # الأرقام اللاتينية بين العربية في عزلٍ (bdi) فلا ينقلب ترتيب السطر
    wtxt = _esc(where.get("label") or "—")
    if where.get("invoice_no"):
        wtxt += f" · <bdi>{_esc(where['invoice_no'])}</bdi>"
    status = "بالمخزون" if wo["status"] == "in_stock" else "خارج / مباع"
    row1 = "".join((
        tile("الوزن المقيد", _gw(d["reg"]), key=True),
        tile("الوزن القائم", _gw(d["standing"])),
        tile("الذهب", _gw(d["gold"])),
        tile("الفصوص", _gw(d["small"])),
        tile("الأحجار", _gw(d["big"]))))
    row2 = "".join((
        tile("الحالة", status, num=False),
        tile("مكانه الآن", wtxt, num=False, span=2, raw=True),
        tile("الموديل", model or "—", num=False),
        tile("نوع الطقم", d["item_type"] or "—", num=False)))
    if bi and bi.get("no"):
        from models import supply_docs as _sd
        batch_l, batch = _sd.NAME, f"<bdi>{_esc(bi['no'])}</bdi>"
        count = f"{bi.get('count', 0)} طقم"
        bdate, ref = bi.get("date") or "—", bi.get("ref") or "— بلا مرجع —"
    else:
        sup = conn.execute(
            "SELECT entry_date FROM journal_entries WHERE id=?",
            (wo["entry_id"],)).fetchone() if wo["entry_id"] else None
        batch_l, batch = "التوريد", _esc((bi or {}).get("label") or "—")
        count = "—"
        bdate = (sup["entry_date"] if sup else "") or "—"
        ref = "—"
    row3 = "".join((
        tile(batch_l, batch, num=False, raw=True),
        tile("أطقم الدفعة", count, num=False),
        tile("تاريخ التوريد", bdate, num=False),
        tile("اسم المرجع", ref, num=False, span=2)))
    grid = (f'<table class="sc-grid" width="100%" cellspacing="6" '
            f'cellpadding="6"><colgroup>' + '<col width="20%"/>' * 5
            + f'</colgroup><tr>{row1}</tr><tr>{row2}</tr><tr>{row3}</tr>'
            f'</table>')
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return (SET_CARD_CSS + letterhead()
            + '<table class="titlebar" width="100%" cellspacing="0" '
              'cellpadding="6"><tr><td width="100%">بطاقة الطقم</td></tr>'
              '</table>'
            + hero + photo_tbl
            + '<div class="sc-title">بيانات الطقم</div>' + grid
            + f'<div class="sc-foot">الأوزان بعيار {en(_kactive())} · '
              f'طُبعت في {en(now)}</div>')


def _tpl_workshop_losses(conn, _id=0, date_from=None, date_to=None):
    """سجل فواقد الورشة خلال الفترة."""
    from models import workshop_losses as wl
    rows = wl.list_losses(conn, date_from, date_to)
    today = _qd(QtCore.QDate.currentDate())
    def act(r):
        return (en(_nf.f2(r["actual_weight"]))
                if r.get("actual_weight") is not None else "—")
    body = "".join(
        "<tr>" + cells(
            tdw(en(r["doc_no"] or "—")), tdw(en(r["loss_date"])),
            tdw(wl.KINDS.get(r.get("kind") or "payment", "قبض")),
            f'<td class="r">{r["acc_name"]}</td>',
            tdw(act(r)), tdw(en(str(r.get("karat") or "—"))),
            tdw(_gw(r["weight"])),
            f'<td class="r">{r["description"] or ""}</td>') + "</tr>"
        for r in rows)
    if not body:
        body = f'<tr><td {TD} colspan="8">لا توجد سندات</td></tr>'
    pay = round(sum(float(r["weight"] or 0) for r in rows
                    if (r.get("kind") or "payment") == "payment"), 3)
    rec = round(sum(float(r["weight"] or 0) for r in rows
                    if r.get("kind") == "receipt"), 3)
    head = cells(thw("رقم السند"), thw("التاريخ"), thw("العملية"),
                 thw("الحساب"), thw("الوزن"), thw("العيار"),
                 thw(f"المكافئ ({_kunit()})"), thw("البيان"))
    foot = cells(thw("الإجمالي"), thw(""), thw(f"{len(rows)} سند"),
                 thw(f"قبض {_gw(pay)} · صرف {_gw(rec)}"), thw(""), thw(""),
                 thw(f"صافي الفاقد {_gw(pay - rec)}"), thw(""))
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
    return (_header("سجل عمليات خزينة التصنيع — فواقد الورشة", "—", today,
                    show_meta=False)
            + table)


def _tpl_khazina_summary(conn, _id=0, date_from=None, date_to=None):
    """ملخّص إنتاج خزينة التصنيع للفترة (5.11.9) — جدولٌ واحد مرتّب:
    رصيد البداية − التوريد − فواقد الورشة + الفصوص والأحجار + الذهب
    المصروف (± أخرى) = رصيد النهاية."""
    from models.reports import treasury_flow, summary_rows
    r = treasury_flow(conn, date_from, date_to)
    rows = summary_rows(r, date_from, date_to)
    body = ""
    for sign, title, val, strong in rows:
        st = ' style="font-weight:bold;background:#F7EFD9"' if strong else ""
        body += (f'<tr{st}>' + cells(tdw(sign, 6), f'<td class="r">{title}</td>',
                                    tdw(_gw(val), 22)) + "</tr>")
    head = cells(thw("", 6), thw("البند", 72), thw(f"الوزن ({_kunit()})", 22))
    ok = ("✔ يطابق رصيد الخزينة في دفتر الأستاذ" if r["matches"] else
          f"تنبيه: دفتر الأستاذ {_gw(r['ledger_closing'])}")
    span = f"{en(date_from or '')} ← {en(date_to or '')}"
    return (_header("ملخص إنتاج خزينة التصنيع", "—", span, show_meta=False)
            + f'<div class="note" style="margin:4px 0 8px">الفترة: {span}</div>'
            + f"{TBL}<tr>{head}</tr>{body}</table>"
            + f'<div class="note" style="margin-top:8px">{ok}</div>'
            + _footer(""))


def _tpl_workshop_losses_any(conn, _id=0, date_from=None, date_to=None):
    """سندٌ بعينه (صرف/قبض) إن عُيِّن، وإلا السجل كله."""
    if _id:
        return _tpl_workshop_loss_doc(conn, _id)
    return _tpl_workshop_losses(conn, _id, date_from, date_to)


def _tpl_workshop_loss_doc(conn, loss_id):
    """سند صرف / سند قبض — خزينة التصنيع (4.77): لكل عمليةٍ قالبها."""
    from models import workshop_losses as wl
    from services.accounting_engine import account_balance
    r = wl.get_loss(conn, loss_id)
    if not r:
        raise ValueError("السند غير موجود")
    kind = r.get("kind") or "payment"
    pay = kind == "payment"              # خرج من الخزينة ⇐ «قبض» (5.11.8)
    title = ("فواقد الورشة — سند قبض — خزينة التصنيع" if pay
             else "فواقد الورشة — سند صرف — خزينة التصنيع")
    lead = ("قُبض من خزينة التصنيع إلى حساب" if pay
            else "صُرف إلى خزينة التصنيع من حساب")
    k = r.get("karat")
    actual = (en(_nf.f2(r["actual_weight"]))
              if r.get("actual_weight") is not None else _gw(r["weight"]))
    t = conn.execute("SELECT id, name, code FROM accounts WHERE code='1100'"
                     ).fetchone()
    tg, _tc = account_balance(conn, t["id"]) if t else (0.0, 0.0)
    debit = (f'{r["acc_name"]} ({en(r["acc_code"])})' if pay
             else f'{t["name"]} ({en(t["code"])})')
    credit = (f'{t["name"]} ({en(t["code"])})' if pay
              else f'{r["acc_name"]} ({en(r["acc_code"])})')
    deleted = (' <span style="color:#9A1414">(محذوف — عُكس أثره)</span>'
               if r.get("is_deleted") else "")
    body = f'''
    <div class="party">{lead}:
      <span class="party-name">{r["acc_name"]}</span>{deleted}</div>
    <br/>
    {TBL}
      <tr>{cells(thw("العملية", 14), thw("الحساب", 28), thw("الوزن", 13),
                 thw("العيار", 9), thw(f"المكافئ ({_kunit()})", 14),
                 thw("البيان", 22))}</tr>
      <tr>{cells(tdw(wl.KINDS[kind], 14), tdw(r["acc_name"], 28),
                 tdw(actual, 13), tdw(en(str(k)) if k else _kunit(), 9),
                 tdw(_gw(r["weight"]), 14),
                 tdw(r["description"] or "—", 22, "right"))}</tr>
    </table>
    <br/>
    {TBL}
      <tr>{cells(thw("القيد", 20), thw("الحساب", 50),
                 thw(f"مدين ({_kunit()})", 15),
                 thw(f"دائن ({_kunit()})", 15))}</tr>
      <tr>{cells(tdw("مدين", 20), tdw(debit, 50, "right"),
                 tdw(_gw(r["weight"]), 15), tdw("", 15))}</tr>
      <tr>{cells(tdw("دائن", 20), tdw(credit, 50, "right"),
                 tdw("", 15), tdw(_gw(r["weight"]), 15))}</tr>
    </table>
    <div class="note" style="margin-top:6px">رصيد خزينة التصنيع الآن:
      <b>{_gw(tg)}</b> {_kunit()}</div>
    '''
    return (_header(title, r["doc_no"] or "—", en(r["loss_date"]))
            + body + _footer(""))


def _tpl_workshop_accounts(conn, _id=0, rows=None, date_from=None,
                           date_to=None):
    """مقارنة أرصدة حسابات الورشة."""
    rows = rows or []
    today = _qd(QtCore.QDate.currentDate())
    body = ""
    tg = tc = 0.0
    for x in rows:
        # الصفوف المحمّلة من الحفظ قد تحمل المفاتيح الأساسية فقط
        gd = float(x.get("gd") or 0)
        gc = float(x.get("gc") or 0)
        cd = float(x.get("cd") or 0)
        cc = float(x.get("cc") or 0)
        gb = round(gd - gc, 3)
        cb = round(cd - cc, 2)
        tg += gb
        tc += cb
        body += "<tr>" + cells(
            f'<td class="r">{x.get("code", "")} — {x.get("name", "")}</td>',
            tdw(_gw(gd)), tdw(_gw(gc)), tdw(_gw(gb)),
            tdw(_w(cd, 2)), tdw(_w(cc, 2)),
            tdw(_w(cb, 2))) + "</tr>"
    if not body:
        body = f'<tr><td {TD} colspan="7">لا توجد حسابات</td></tr>'
    head = cells(thw("الحساب"), thw("مدين ذهب"), thw("دائن ذهب"),
                 thw("رصيد الذهب"), thw("مدين نقد"), thw("دائن نقد"),
                 thw("رصيد النقد"))
    foot = cells(thw("الإجمالي"), thw(""), thw(""), thw(_gw(tg)),
                 thw(""), thw(""), thw(_w(tc, 2)))
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
    meta = (f'<div {WIDE}>الفترة: <b>{en(date_from or "—")}</b>'
            f' إلى <b>{en(date_to or "—")}</b></div>')
    return (_header("مقارنة حسابات الورشة", "—", today, show_meta=False)
            + meta + table)


def _tpl_balance_tree(conn, _id=0, date_to=None, max_level=3,
                      hide_zero=True):
    """قالب الميزانية العمومية الشجرية بمستوياتها."""
    from models import balance_tree
    b = balance_tree.balance_sheet_tree(
        conn, date_to=date_to, max_level=int(max_level or 3),
        hide_zero=bool(hide_zero))
    today = _qd(QtCore.QDate.currentDate())

    body = ""
    for sec in b["sections"]:
        if not sec["rows"] and abs(sec["gold"]) < 0.001 \
                and abs(sec["cash"]) < 0.01:
            continue
        body += ("<tr>" + cells(
            f'<td class="r"><b>◄ {sec["title"]}</b></td>',
            f'<td><b>{en(sec["code"])}</b></td>',
            f'<td><b>{_w(sec["cash"], 2)}</b></td>',
            f'<td><b>{_gw(sec["gold"])}</b></td>') + "</tr>")
        for r in sec["rows"]:
            if r["level"] == 1:
                continue
            pad = 12 * (r["level"] - 1)
            body += ("<tr>" + cells(
                f'<td class="r" style="padding-right:{pad}px">'
                f'{r["name"]}</td>',
                f'<td>{en(r["code"])}</td>',
                f'<td>{_w(r["cash"], 2)}</td>',
                f'<td>{_gw(r["gold"])}</td>') + "</tr>")
    if not body:
        body = f'<tr><td {TD} colspan="4">لا توجد أرصدة</td></tr>'

    ag, ac = b["assets"]
    rg, rc = b["right_side"]
    ok = b["balanced_cash"] and b["balanced_gold"]
    head = cells(thw("الحساب", 42), thw("الكود", 12),
                 thw("النقد / الأجور (ريال)", 23),
                 thw(f"الذهب ({_kunit()})", 23))
    meta = f'''{TBL}
      <tr>{cells(thw("حتى تاريخ"), f'<td>{en(date_to or today)}</td>',
                 thw("مستوى التفصيل"), f'<td>{en(max_level)}</td>')}</tr>
    </table><br/>'''
    totals = f'''
    <table class="items totals" width="100%" cellspacing="0"
           cellpadding="6" style="margin-top:8px">
      <tr>{cells(thw("البيان", 40), thw("النقد (ريال)", 30),
                 thw(f"الذهب ({_kunit()})", 30))}</tr>
      <tr>{cells('<td class="r"><b>إجمالي الأصول</b></td>',
                 f'<td><b>{_w(ac, 2)}</b></td>',
                 f'<td><b>{_gw(ag)}</b></td>')}</tr>
      <tr>{cells('<td class="r"><b>الخصوم + حقوق الملكية + النتيجة</b>'
                 '</td>',
                 f'<td><b>{_w(rc, 2)}</b></td>',
                 f'<td><b>{_gw(rg)}</b></td>')}</tr>
      <tr>{cells('<td class="r">الفرق</td>',
                 f'<td>{_w(b["diff_cash"], 2)}</td>',
                 f'<td>{_gw(b["diff_gold"])}</td>')}</tr>
    </table>
    <div {WIDE} style="margin-top:6px">
      <b>{"✔ الميزانية متوازنة في البعدين" if ok
          else "✘ يوجد عجز — راجع القيود"}</b>
    </div>'''
    table = f"{TBL}<tr>{head}</tr>{body}</table>"
    return (_header("الميزانية العمومية", "—", date_to or today,
                    show_meta=False) + meta + table + totals)


def _sign_block():
    """توقيعات القوائم المالية: أعدّه · راجعه · اعتمده — بخاتم المصنع."""
    stamp = getattr(config, "STAMP_PATH", None)
    stamp_img = (f'<img src="{Path(str(stamp)).as_uri()}" height="70">'
                 if stamp and Path(str(stamp)).exists() else "")
    sig = ("<br/>الاسم: ......................<br/><br/>"
           "التوقيع: ....................")
    return ('<table class="sig" width="100%" cellspacing="0"'
            ' cellpadding="6"><tr>'
            + cells(f'<td width="33%" align="center"><b>أعدّه (المحاسب)</b>'
                    f'{sig}</td>',
                    f'<td width="33%" align="center"><b>راجعه (المراجع)</b>'
                    f'{sig}</td>',
                    f'<td width="34%" align="center"><b>اعتمده (المدير /'
                    f' المالك)</b>{sig}<br/>{stamp_img}</td>')
            + "</tr></table>")


def _nowrap(text):
    """فترةٌ لا تنكسر عند شرطة التاريخ."""
    return f'<span style="white-space:nowrap">{text}</span>'


def _entity_meta(pairs):
    """بيانات القائمة: المنشأة والسجل والرقم الضريبي ثم ما يُمرَّر."""
    items = [("المنشأة", config.COMPANY_NAME)]
    if getattr(config, "COMPANY_CR", ""):
        items.append(("السجل التجاري", en(config.COMPANY_CR)))
    if getattr(config, "COMPANY_VAT_NUMBER", ""):
        items.append(("الرقم الضريبي", en(config.COMPANY_VAT_NUMBER)))
    items += list(pairs)
    # زوجان في كل سطر بعروضٍ ثابتة — ثلاثة أزواج بفتراتٍ لا تنكسر كانت
    # أعرض من ورقة A4 الطولية بنحو ٨٠ بكسل، فيخرج الجدول عن يسار الصفحة
    # ويُقصّ آخر ما فيه (فترة المقارنة والعملة)
    th = '<th width="17%" style="white-space:normal">'
    rows = ""
    for i in range(0, len(items), 2):
        tds = []
        pair = items[i:i + 2]
        for k, v in pair:
            tds += [f"{th}{k}</th>", f'<td width="33%">{v}</td>']
        if len(pair) == 1:
            tds += [f"{th}&nbsp;</th>", '<td width="33%"></td>']
        rows += f"<tr>{cells(*tds)}</tr>"
    return ('<table class="items meta" width="100%" cellspacing="0"'
            f' cellpadding="4">{rows}</table><br/>')


def _meta_strip(pairs):
    """بيانات القائمة في سطرٍ واحد صغير (4.79) — لا جدولاً يأخذ نصف
    الصفحة: المنشأة وسجلها ورقمها الضريبي ثم الفترة، والتركيز للجدول."""
    items = [config.COMPANY_NAME]
    if getattr(config, "COMPANY_CR", ""):
        items.append(f"س.ت {en(config.COMPANY_CR)}")
    if getattr(config, "COMPANY_VAT_NUMBER", ""):
        items.append(f"الرقم الضريبي {en(config.COMPANY_VAT_NUMBER)}")
    items += [f"{k}: {v}" for k, v in pairs if v and v != "—"]
    return ('<div align="center" style="font-size:8pt;color:#444;'
            'margin:0 0 4px 0">' + " · ".join(items) + "</div>")


def _tpl_trial_balance(conn, _id=0, date_from=None, date_to=None,
                       include_zero=False, dim="cash", max_level=9):
    """ميزان المراجعة بالأرصدة والمجاميع — الشكل الذي يطلبه المراجع.

    لكل حساب ثلاثة أزواج (مدين | دائن): أول المدة · حركة الفترة · آخر
    المدة؛ بشجرة الحسابات ومستوياتها، وبُعدٍ واحد (ريال أو ذهب).
    """
    from models import statements
    tb = statements.trial_balance(conn, date_from or None, date_to or None,
                                  dim, int(max_level or 9),
                                  include_zero=bool(include_zero))
    today = _qd(QtCore.QDate.currentDate())
    gold = tb["dim"] == "gold"

    def f(v):
        if gold:
            return _gw(v, 3) if abs(v) >= 0.005 else ""
        return _w(v, 2) if abs(v) >= 0.005 else ""

    keys = ("open_dr", "open_cr", "dr", "cr", "close_dr", "close_cr")
    body = ""
    # الحسابات الرئيسية: عنوانٌ ثم «إجمالي …» بعد فروعها، بلونٍ غامق
    # متدرّج بالمستوى (الأول غامقٌ بخطٍّ أبيض)
    # 5.12.25: درجاتٌ فاتحة هادئة بخطٍّ داكن (كان الأول بنّياً غامقاً)
    shade = {1: ("#EFE6CF", "#2B2418"), 2: ("#F5EFE0", "#2B2418"),
             3: ("#FBF8F1", "#2B2418")}
    for r in tb["rows"]:
        kind = r.get("kind", "account")
        grp = kind in ("header", "total")
        bold = grp or r["is_group"]
        b0, b1 = ("<b>", "</b>") if bold else ("", "")
        bg = ""
        if grp:
            c0, c1 = shade[min(max(r["level"], 1), 3)]
            bg = f"background-color:{c0};color:{c1};"
        st = f' style="{bg}"' if bg else ""
        pad = 10 * (r["level"] - 1) + 4
        code = "" if kind == "total" else en(r["code"])
        tds = [f'<td{st}>{b0}{code}{b1}</td>',
               f'<td class="r" style="{bg}padding-right:{pad}px">'
               f'{b0}{r["name"]}{b1}</td>']
        tds += [f'<td class="num"{st}>{b0}'
                f'{"" if kind == "header" else f(r[k])}{b1}</td>'
                for k in keys]
        body += "<tr>" + cells(*tds) + "</tr>"
    if not body:
        body = f'<tr><td {TD} colspan="8">لا توجد أرصدة ولا حركة</td></tr>'
    t = tb["totals"]
    tot_st = ' style="background-color:#F2EEE4;border-top:2px solid #C2B48A"'
    body += ("<tr>" + cells(
        f'<td{tot_st}></td>', f'<td class="r"{tot_st}><b>الإجمالي</b></td>',
        *[f'<td class="num"{tot_st}><b>{f(t[k]) or "0"}</b></td>'
          for k in keys]) + "</tr>")

    head1 = cells(thspan("رقم الحساب", rowspan=2),
                  thspan("اسم الحساب", rowspan=2),
                  thspan("رصيد أول المدة", 2), thspan("حركة الفترة", 2),
                  thspan("رصيد آخر المدة", 2))
    head2 = cells(*(thw(x) for x in ("مدين", "دائن") * 3))

    # ملخص الأقسام الرئيسية — ما يقرؤه المراجع أولاً
    summ = ""
    for s_ in tb["sections"]:
        summ += ("<tr>" + cells(
            f'<td>{en(s_["code"])}</td>', f'<td class="r">{s_["name"]}</td>',
            *[f'<td class="num">{f(s_[k])}</td>' for k in keys]) + "</tr>")
    summary = ""
    if summ and int(max_level or 9) > 1:
        summary = ('<br/><div class="note"><b>ملخص بحسب الأقسام الرئيسية'
                   f'</b></div>{TBL}<tr>{head1}</tr><tr>{head2}</tr>'
                   f'{summ}</table>')

    unit = f"الذهب وزناً ({_kunit()})" if gold else "ريال سعودي"
    lvl = "كل الحسابات" if int(max_level or 9) >= 9 else en(max_level)
    meta = _entity_meta([
        ("الفترة من", en(date_from or "بداية الدفاتر")),
        ("إلى", en(date_to or today)),
        ("العملة / الوحدة", unit), ("المستوى", lvl),
        ("عدد الحسابات", en(tb["accounts"]))])
    marks = (("أول المدة", t["ok_open"]), ("حركة الفترة", t["ok_period"]),
             ("آخر المدة", t["ok_close"]))
    per = " · ".join(f"{n}: {'مدين = دائن ✔' if ok else 'غير متوازن ✘'}"
                     for n, ok in marks)
    head_v = ("✔ الميزان متوازن" if t["balanced"]
              else "✘ الميزان غير متوازن — راجع القيود")
    verdict = (f'<div {WIDE} style="margin-top:6px"><b>{head_v}</b> — {per}.'
               ' الأرصدة من دفتر الأستاذ بالقيد المزدوج، والقيود المحذوفة'
               ' مستبعدة.</div>')
    table = f"{TBL}<tr>{head1}</tr><tr>{head2}</tr>{body}</table>"
    return (_header("ميزان المراجعة بالأرصدة والمجاميع", "—",
                    date_to or today, show_meta=False)
            + meta + table + verdict + summary + _sign_block())


def _fp_money(v, gold=False, paren=True):
    """مبلغ القائمة: السالب بين قوسين والصفر شرطة — كالقوائم المدقّقة.

    `paren=False` (قائمة الدخل، 4.81): السالب بإشارة ناقص «-10»."""
    eps = 0.005
    if abs(v or 0.0) < eps:
        return "—"
    s = _gw(abs(v), 3) if gold else _w(abs(v), 2)
    if v < 0:
        # LRM قبل الناقص: الصفحة عربية الاتجاه فتقلب «-10» إلى «10-»
        return f"({s})" if paren else f"\u200e-{s}"
    return s


def _tpl_income_statement(conn, _id=0, date_from=None, date_to=None,
                          compare=True, show_accounts=False):
    """قائمة الدخل بطريقة وظيفة المصروف (IAS 1) — بمقارنة وإيضاحات.

    من دفتر الأستاذ على أساس الاستحقاق: صافي الإيرادات ← مجمل الربح ←
    الربح التشغيلي ← صافي ربح الفترة. السالب بين قوسين.
    """
    from models import statements
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    st = statements.income_statement(conn, d1, d2, bool(compare))
    rows = statements.is_layout(st, bool(show_accounts))
    has_cmp = bool(st["compare_from"])
    ncol = 6 if has_cmp else 4
    from models.fs_notes import NOTE_REF

    body = ""
    for r in rows:
        k = r["kind"]
        if k in ("sec", "memohead"):
            _bg = "#EFE9DC" if k == "sec" else "#F7F4EE"
            _lb = (f'<b>{r["label"]}</b>' if k == "sec"
                   else f'<i>{r["label"]}</i>')
            body += (f'<tr><td class="r" colspan="{ncol}"'
                     f' style="background-color:{_bg}">{_lb}</td></tr>')
            continue
        vals = [_fp_money(r["cash"], paren=False)]
        if has_cmp:
            vals.append("" if k == "acct" else _fp_money(r["cash_cmp"], paren=False))
        vals.append(_fp_money(r["gold"], True, paren=False))
        if has_cmp:
            vals.append("" if k == "acct" else _fp_money(r["gold_cmp"], True, paren=False))
        if k == "memo":
            st_ = ' style="color:#555;font-style:italic"'
            lbl = (f'<td class="r" style="padding-right:18px;color:#555;'
                   f'font-style:italic">{r["label"]}</td>')
            tds = [f'<td class="num"{st_}>{v}</td>' for v in vals]
            tds.insert(0, "<td></td>")
        elif k == "line":
            lbl = (f'<td class="r" style="padding-right:18px">'
                   f'{r["label"]}</td>')
            tds = [f'<td class="num">{v}</td>' for v in vals]
            tds.insert(0, f'<td>{en(NOTE_REF.get(r.get("key"), ""))}</td>')
        elif k == "acct":
            st_ = ' style="font-size:8pt;color:#555"'
            lbl = (f'<td class="r" style="padding-right:34px;font-size:8pt;'
                   f'color:#555">{en(r["label"])}</td>')
            tds = [f'<td class="num"{st_}>{v}</td>' for v in vals]
            tds.insert(0, "<td></td>")
        else:
            sty = (' style="background-color:#F2EEE4;border-top:2px solid'
                   ' #C2B48A;border-bottom:3px double #C2B48A"' if k == "grand"
                   else ' style="border-top:1.5px solid #C2B48A"')
            lbl = f'<td class="r"{sty}><b>{r["label"]}</b></td>'
            tds = [f'<td class="num"{sty}><b>{v}</b></td>' for v in vals]
            tds.insert(0, f'<td{sty}></td>')
        body += "<tr>" + cells(lbl, *tds) + "</tr>"

    p1 = _nowrap(f"من {en(st['date_from'])} إلى {en(st['date_to'])}")
    p2 = _nowrap(f"من {en(st['compare_from'])} إلى {en(st['compare_to'])}")
    if has_cmp:
        head1 = cells(thspan("البيان", rowspan=2),
                      thspan("إيضاح", rowspan=2),
                      thspan("النقد — ريال سعودي", 2),
                      thspan(f"الذهب — وزناً ({_kunit()})", 2))
        head2 = cells(thw("الفترة الحالية"), thw("فترة المقارنة"),
                      thw("الفترة الحالية"), thw("فترة المقارنة"))
        head = f"<tr>{head1}</tr><tr>{head2}</tr>"
    else:
        head = ("<tr>" + cells(thw("البيان"), thw("إيضاح"), thw("ريال"),
                               thw(f"ذهب ({_kunit()})")) + "</tr>")
    # 4.79: بيانات المنشأة سطرٌ صغير، ولا نصّ شرحٍ أسفل القائمة —
    # صافي الربح صفٌّ في الجدول نفسه
    meta = _meta_strip([("الفترة", p1),
                        ("المقارنة", p2 if has_cmp else "")])
    table = f"{TBL}{head}{body}</table>"
    return (_header("قائمة الدخل (الأرباح والخسائر)", "—", st["date_to"],
                    show_meta=False)
            + meta + table + _sign_block())


def _tpl_cash_flow(conn, _id=0, date_from=None, date_to=None, compare=True,
                   method="indirect"):
    """قائمة التدفقات النقدية (IAS 7) — تشغيلية · استثمارية · تمويلية."""
    from models import statements
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    cf = statements.cash_flow(conn, d1, d2, bool(compare))
    rows = statements.cf_layout(cf, method or "indirect")
    has_cmp = bool(cf["compare_from"])
    ncol = 3 if has_cmp else 2

    body = ""
    for r in rows:
        k = r["kind"]
        if k == "sec":
            body += (f'<tr><td class="r" colspan="{ncol}"'
                     f' style="background-color:#EFE9DC">'
                     f'<b>{r["label"]}</b></td></tr>')
            continue
        vals = [_fp_money(r["cash"])]
        if has_cmp:
            vals.append(_fp_money(r["cash_cmp"]))
        if k == "line":
            lbl = (f'<td class="r" style="padding-right:18px">'
                   f'{r["label"]}</td>')
            tds = [f'<td class="num">{v}</td>' for v in vals]
        elif k == "bal":
            lbl = f'<td class="r">{r["label"]}</td>'
            tds = [f'<td class="num">{v}</td>' for v in vals]
        else:
            sty = (' style="background-color:#F2EEE4;border-top:2px solid'
                   ' #C2B48A;border-bottom:3px double #C2B48A"' if k == "grand"
                   else ' style="border-top:1.5px solid #C2B48A"')
            lbl = f'<td class="r"{sty}><b>{r["label"]}</b></td>'
            tds = [f'<td class="num"{sty}><b>{v}</b></td>' for v in vals]
        body += "<tr>" + cells(lbl, *tds) + "</tr>"

    p1 = _nowrap(f"من {en(cf['date_from'])} إلى {en(cf['date_to'])}")
    p2 = _nowrap(f"من {en(cf['compare_from'])} إلى {en(cf['compare_to'])}")
    # 4.79: لا جدول بيانات منشأة ولا نصّ شرح — الفترة في رأس العمود
    # والقائمة وحدها على الصفحة
    meth = ("الطريقة غير المباشرة" if (method or "indirect") == "indirect"
            else "الطريقة المباشرة")
    hd = [thw(f"البيان — {meth}"), thw(f"ريال · {p1}")]
    if has_cmp:
        hd.append(thw(f"ريال · {p2}"))
    head = "<tr>" + cells(*hd) + "</tr>"
    table = f"{TBL}{head}{body}</table>"
    return (_header("قائمة التدفقات النقدية", "—", cf["date_to"],
                    show_meta=False)
            + table + _sign_block())


def _tpl_equity_changes(conn, _id=0, date_from=None, date_to=None,
                        compare=True, dim="cash"):
    """قائمة التغيرات في حقوق الملكية (IAS 1.106) — مكوّنٌ لكل عمود."""
    from models import statements
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    eq = statements.equity_changes(conn, d1, d2, bool(compare), dim)
    rows = statements.eq_layout(eq)
    gold = eq["dim"] == "gold"
    keys = [k for k, _t in eq["columns"]] + ["total"]
    ncol = len(keys) + 1

    body = ""
    for r in rows:
        k = r["kind"]
        if k == "sec":
            body += (f'<tr><td class="r" colspan="{ncol}"'
                     f' style="background-color:#EFE6CF;color:#2B2418">'
                     f'<b>{en(r["label"])}</b></td></tr>')
            continue
        vals = [_fp_money(r["values"].get(c, 0.0), gold) for c in keys]
        if k == "line":
            lbl = (f'<td class="r" style="padding-right:18px">'
                   f'{r["label"]}</td>')
            tds = [f'<td class="num">{v}</td>' for v in vals[:-1]]
            tds.append(f'<td class="num"><b>{vals[-1]}</b></td>')
        else:
            sty = {"grand": ' style="background-color:#F2EEE4;border-top:2px'
                            ' solid #C2B48A;border-bottom:3px double #C2B48A"',
                   "sub": ' style="border-top:1.5px solid #C2B48A"',
                   "bal": ' style="background-color:#EFE9DC"'}.get(k, "")
            lbl = f'<td class="r"{sty}><b>{en(r["label"])}</b></td>'
            tds = [f'<td class="num"{sty}><b>{v}</b></td>' for v in vals]
        body += "<tr>" + cells(lbl, *tds) + "</tr>"

    head = ("<tr>" + cells(thw("البيان"),
                           *[thw(t) for _k, t in eq["columns"]],
                           thw("المجموع")) + "</tr>")
    p1 = _nowrap(f"من {en(eq['date_from'])} إلى {en(eq['date_to'])}")
    p2 = (_nowrap(f"من {en(eq['compare_from'])} إلى {en(eq['compare_to'])}")
          if eq["compare_from"] else "—")
    meta = _entity_meta([
        ("الفترة الحالية", p1), ("فترة المقارنة", p2),
        ("العملة", f"الذهب وزناً ({_kunit()})" if gold else "ريال سعودي")])
    head_v = ("✔ كل عمود: رصيد أول الفترة + الحركات = رصيد آخرها، ويطابق"
              " حقوق الملكية في قائمة المركز المالي" if eq["balanced"]
              else "✘ فرقٌ بين الحركات والأرصدة — راجع القيود")
    verdict = (
        f'<div {WIDE} style="margin-top:6px"><b>{head_v}</b><br/>'
        'أُعدّت وفق معيار المحاسبة الدولي 1 (الفقرة 106): عمودٌ لكل مكوّن'
        ' من حقوق الملكية، وصافي ربح الفترة من قائمة الدخل، والمعاملات مع'
        ' الملاك (رأس المال · جاري الشركاء · التوزيعات) منفصلةً عن الدخل؛'
        ' والأرباح المبقاة تشمل نتائج لم يمرّ عليها الإقفال السنوي بعد.'
        ' الأرقام بين القوسين سالبة.</div>')
    table = f"{TBL}{head}{body}</table>"
    return (_header("قائمة التغيرات في حقوق الملكية", "—", eq["date_to"],
                    show_meta=False)
            + meta + table + verdict + _sign_block())


def _notes_html(nb):
    """جسم الإيضاحات — مشترك بين طباعتها وحدها وضمن القوائم الكاملة."""
    has_cmp = bool(nb.get("compare_to"))
    h_cur = f"كما في / للفترة المنتهية في {en(nb['date_to'])}"
    h_cmp = (f"المقارنة {en(nb['compare_to'])}" if has_cmp else "")
    out = ""
    for n in nb["notes"]:
        out += (f'<div style="margin-top:12px"><b>{en(n["no"])}. '
                f'{n["title"]}</b></div>')
        for p in n["paras"]:
            out += f'<div class="note" style="color:#222">{en(p)}</div>'
        empty = True
        for t in n["tables"]:
            gold = t.get("gold")
            single = t.get("single")
            fmt = ((lambda v: _gw(v, 3)) if gold
                   else (lambda v: _fp_money(v)))
            if not t["rows"] and not (t["total"][1] or t["total"][2]):
                continue
            empty = False
            hd = [thw("البيان"), thw(h_cur)]
            if has_cmp and not single:
                hd.append(thw(h_cmp))
            rows = ""
            for code, name, a, b in t["rows"]:
                lbl = f"{en(code)} — {name}" if code else name
                tds = [f'<td class="r">{lbl}</td>',
                       f'<td class="num">{fmt(a)}</td>']
                if has_cmp and not single:
                    tds.append(f'<td class="num">{fmt(b)}</td>')
                rows += "<tr>" + cells(*tds) + "</tr>"
            tl, ta, tb = t["total"]
            sty = ' style="background-color:#F2EEE4;border-top:1.5px solid #C2B48A"'
            tds = [f'<td class="r"{sty}><b>{tl}</b></td>',
                   f'<td class="num"{sty}><b>{fmt(ta)}</b></td>']
            if has_cmp and not single:
                tds.append(f'<td class="num"{sty}><b>{fmt(tb)}</b></td>')
            rows += "<tr>" + cells(*tds) + "</tr>"
            cap = (f'<div class="note">{t["title"]}</div>'
                   if t.get("title") else "")
            out += f"{cap}{TBL}<tr>{cells(*hd)}</tr>{rows}</table>"
        for title, m, add_lbl, less_lbl in n["moves"]:
            empty = False
            rows = "".join(
                "<tr>" + cells(f'<td class="r">{l}</td>',
                               f'<td class="num">{_fp_money(v)}</td>')
                + "</tr>"
                for l, v in (("الرصيد أول الفترة", m["opening"]),
                             (add_lbl, m["add"]), (less_lbl, -m["less"])))
            sty = ' style="background-color:#F2EEE4;border-top:1.5px solid #C2B48A"'
            rows += ("<tr>" + cells(
                f'<td class="r"{sty}><b>الرصيد آخر الفترة</b></td>',
                f'<td class="num"{sty}><b>{_fp_money(m["closing"])}</b></td>')
                + "</tr>")
            out += (f'<div class="note">{title}</div>{TBL}<tr>'
                    f'{cells(thw("البيان"), thw("ريال"))}</tr>{rows}</table>')
        if empty and not n["paras"]:
            out += '<div class="note">لا توجد أرصدة.</div>'
    return out


def _tpl_fs_notes(conn, _id=0, date_from=None, date_to=None, compare=True):
    """الإيضاحات المتممة للقوائم المالية — مولَّدة من الدفاتر."""
    from models import fs_notes
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    nb = fs_notes.build(conn, d1, d2, bool(compare))
    meta = _entity_meta([
        ("الفترة", _nowrap(f"من {en(d1)} إلى {en(d2)}")),
        ("العملة", "ريال سعودي")])
    return (_header("الإيضاحات المتممة للقوائم المالية", "—", d2,
                    show_meta=False) + meta + _notes_html(nb)
            + _sign_block())


def _tpl_fs_full(conn, _id=0, date_from=None, date_to=None, compare=True,
                 method="indirect"):
    """القوائم المالية الكاملة: غلاف · المركز المالي · الدخل · التغيرات في
    حقوق الملكية · التدفقات النقدية · الإيضاحات — مستندٌ واحد للتسليم."""
    from models import fs_notes
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    brk = '<div style="page-break-before:always"></div>'
    cover = (
        f'{letterhead()}<div style="text-align:center;padding-top:120px">'
        f'<div style="font-size:24pt;font-weight:bold">{config.COMPANY_NAME}'
        '</div><div style="font-size:18pt;margin-top:18px">القوائم المالية'
        '</div><div style="font-size:14pt;margin-top:10px">للفترة من '
        f'{en(d1)} إلى {en(d2)}</div>'
        '<div style="font-size:12pt;margin-top:30px">مع الإيضاحات المتممة'
        '</div><div style="margin-top:60px;font-size:11pt">'
        '<table class="items" width="60%" cellspacing="0" cellpadding="6"'
        ' align="center">'
        + "".join("<tr>" + cells(f'<td class="r">{t}</td>',
                                 f'<td>{p}</td>') + "</tr>"
                  for t, p in (("قائمة المركز المالي", "1"),
                               ("قائمة الدخل", "2"),
                               ("قائمة التغيرات في حقوق الملكية", "3"),
                               ("قائمة التدفقات النقدية", "4"),
                               ("الإيضاحات المتممة", "5")))
        + '</table></div></div>')
    nb = fs_notes.build(conn, d1, d2, bool(compare))
    parts = [
        cover,
        _tpl_financial_position(conn, 0, d2,
                                _day_before_iso(d1) if compare else ""),
        _tpl_income_statement(conn, 0, d1, d2, compare, False),
        _tpl_equity_changes(conn, 0, d1, d2, compare, "cash"),
        _tpl_cash_flow(conn, 0, d1, d2, compare, method),
        (_header("الإيضاحات المتممة للقوائم المالية", "—", d2,
                 show_meta=False) + _notes_html(nb) + _sign_block()),
    ]
    return brk.join(parts)


def _day_before_iso(d):
    import datetime as _dtm
    return (_dtm.date.fromisoformat(d) - _dtm.timedelta(days=1)).isoformat()


def _tpl_zakat_calc(conn, _id=0, date_from=None, date_to=None,
                    extra_add=0.0, extra_ded=0.0):
    """احتساب الوعاء الزكوي والزكاة التقديرية للفترة."""
    from models import period_end as pe
    today = _qd(QtCore.QDate.currentDate())
    d1 = date_from or f"{today[:4]}-01-01"
    d2 = date_to or today
    z = pe.zakat_compute(conn, d1, d2, float(extra_add or 0),
                         float(extra_ded or 0))
    rows = ""
    for sign, items in (("+", z["additions"]), ("−", z["deductions"])):
        for l, v in items:
            rows += ("<tr>" + cells(f'<td class="r">{sign} {l}</td>',
                                    f'<td class="num">{_fp_money(v)}</td>')
                     + "</tr>")
    sty = ' style="background-color:#F2EEE4;border-top:2px solid #C2B48A"'
    for l, v in (("الوعاء الزكوي", z["base"]),
                 (f"النسبة ({z['rate'] * 100:.4f}%)", None),
                 ("الزكاة المحتسبة", z["zakat"]),
                 ("المقيَّد سابقاً في الفترة", z["booked"]),
                 ("المطلوب قيده", z["due"])):
        rows += ("<tr>" + cells(f'<td class="r"{sty}><b>{en(l)}</b></td>',
                                f'<td class="num"{sty}><b>'
                                f'{"" if v is None else _fp_money(v)}'
                                '</b></td>') + "</tr>")
    meta = _entity_meta([
        ("الفترة", _nowrap(f"من {en(d1)} إلى {en(d2)}")),
        ("العملة", "ريال سعودي")])
    note = (f'<div {WIDE} style="margin-top:6px">احتسابٌ تقديري بطريقة'
            ' المصادر والاستخدامات؛ الإقرار النهائي يُقدَّم عبر بوابة هيئة'
            ' الزكاة والضريبة والجمارك ويُعتمد بالربط.'
            + (' رُفع الوعاء إلى صافي الربح المعدّل لأنه أقل منه.'
               if z["base_floor"] else "") + '</div>')
    return (_header("احتساب الوعاء الزكوي والزكاة", "—", d2,
                    show_meta=False) + meta
            + f"{TBL}<tr>{cells(thw('البيان'), thw('ريال'))}</tr>{rows}"
            "</table>" + note + _sign_block())


def _tpl_coa_list(conn, _id=0):
    """دليل الحسابات للمراجع — الشجرة كاملةً بنوعها وطبيعتها ورصيدها،
    وخلاصة فحص سلامتها."""
    from models import coa_audit, statements
    rows, by_id, roots = statements._tree(conn)
    cash = statements._balances(conn, "9999-12-31", "cash")
    gold = statements._balances(conn, "9999-12-31", "gold")
    types = {"asset": "أصول", "liability": "خصوم", "equity": "حقوق ملكية",
             "revenue": "إيرادات", "expense": "مصروفات", "bridge": "وسيطة"}

    def total(node, dct):
        return dct.get(node["id"], 0.0) + sum(total(c, dct)
                                               for c in node["children"])

    body = ""

    def walk(node, level):
        nonlocal body
        grp = bool(node["children"])
        b0, b1 = ("<b>", "</b>") if grp else ("", "")
        bg = ' style="background-color:#EFE9DC"' if level == 1 else ""
        c = total(node, cash)
        g = total(node, gold)
        body += "<tr>" + cells(
            f"<td{bg}>{b0}{en(node['code'])}{b1}</td>",
            f'<td class="r" style="padding-right:{6 + 12 * (level - 1)}px">'
            f"{b0}{node['name']}{b1}</td>",
            f"<td{bg}>{types.get(node['type'], node['type'])}</td>",
            f"<td{bg}>{'دائن' if node.get('nature') == 'credit' else 'مدين'}"
            "</td>",
            f"<td{bg}>{'—' if grp else ('نعم' if node['is_postable'] else 'لا')}"
            "</td>",
            f'<td class="num"{bg}>{_fp_money(c)}</td>',
            f'<td class="num"{bg}>{_fp_money(g, True)}</td>') + "</tr>"
        for ch in node["children"]:
            walk(ch, level + 1)

    for r in roots:
        walk(r, 1)
    head = "<tr>" + cells(thw("الكود"), thw("اسم الحساب"), thw("النوع"),
                          thw("الطبيعة"), thw("يقبل الحركة"),
                          thw("الرصيد — ريال"),
                          thw(f"الرصيد — ذهب ({_kunit()})")) + "</tr>"
    s = coa_audit.summary(conn)
    items = "".join(
        "<tr>" + cells(f"<td>{sev}</td>", f'<td class="r">{t}</td>',
                       f'<td class="r">{en(d)}'
                       + (f" — {en('، '.join(c))}" if c else "")
                       + "</td>") + "</tr>"
        for sev, t, d, c in s["items"])
    audit = (f'<br/><div class="note"><b>فحص سلامة الدليل: {s["errors"]}'
             f' خطأ · {s["warnings"]} تنبيه</b></div>'
             + (f"{TBL}<tr>{cells(thw('الخطورة'), thw('البند'), thw('التفصيل'))}"
                f"</tr>{items}</table>" if items else
                '<div class="note">✔ لا ملاحظات.</div>'))
    meta = _entity_meta([("عدد الحسابات", en(len(rows))),
                         ("الحسابات التفصيلية",
                          en(sum(1 for r in rows if not r["children"])))])
    return (_header("دليل الحسابات", "—", _qd(QtCore.QDate.currentDate()),
                    show_meta=False) + meta
            + f"{TBL}{head}{body}</table>" + audit + _sign_block())


def _tpl_financial_position(conn, _id=0, as_of=None, compare_to=None):
    """قائمة المركز المالي (الميزانية العمومية) بترتيب IAS 1 — بمقارنة.

    الأصول غير المتداولة ثم المتداولة؛ حقوق الملكية ثم المطلوبات؛ بلا
    مقاصّة بين المدين والدائن من الجهات، والإهلاك مطروحاً من التكلفة،
    وصافي ربح الفترة في حقوق الملكية. السالب بين قوسين.
    """
    from models import statements
    today = _qd(QtCore.QDate.currentDate())
    fp = statements.financial_position(conn, as_of or today, compare_to)
    rows = statements.layout(fp)
    has_cmp = bool(fp["compare_to"])
    ncol = 6 if has_cmp else 4
    from models.fs_notes import NOTE_REF

    body = ""
    for r in rows:
        k = r["kind"]
        if k in ("head", "sec"):
            st = ("background-color:#EFE6CF;color:#2B2418" if k == "head"
                  else "background-color:#EFE9DC")
            body += (f'<tr><td class="r" colspan="{ncol}" style="{st}">'
                     f'<b>{r["label"]}</b></td></tr>')
            continue
        vals = [_fp_money(r["cash"])]
        if has_cmp:
            vals.append(_fp_money(r["cash_cmp"]))
        vals.append(_fp_money(r["gold"], True))
        if has_cmp:
            vals.append(_fp_money(r["gold_cmp"], True))
        if k in ("line", "net"):
            i0, i1 = ("<i>", "</i>") if k == "net" else ("", "")
            lbl = (f'<td class="r" style="padding-right:18px">'
                   f'{i0}{r["label"]}{i1}</td>')
            tds = [f'<td class="num">{i0}{v}{i1}</td>' for v in vals]
            ref = NOTE_REF.get(r.get("key"), "") if k == "line" else ""
            tds.insert(0, f'<td>{en(ref)}</td>')
        else:
            st = (' style="background-color:#F2EEE4;border-top:2px solid'
                  ' #C2B48A;border-bottom:3px double #C2B48A"' if k == "grand"
                  else ' style="border-top:1.5px solid #C2B48A"')
            lbl = f'<td class="r"{st}><b>{r["label"]}</b></td>'
            tds = [f'<td class="num"{st}><b>{v}</b></td>' for v in vals]
            tds.insert(0, f'<td{st}></td>')
        body += "<tr>" + cells(lbl, *tds) + "</tr>"

    d1, d2 = en(fp["as_of"]), en(fp["compare_to"])
    if has_cmp:
        head1 = cells(thspan("البيان", rowspan=2),
                      thspan("إيضاح", rowspan=2),
                      thspan("النقد — ريال سعودي", 2),
                      thspan(f"الذهب — وزناً ({_kunit()})", 2))
        head2 = cells(thw(f"كما في {d1}"), thw(f"كما في {d2}"),
                      thw(f"كما في {d1}"), thw(f"كما في {d2}"))
        head = f"<tr>{head1}</tr><tr>{head2}</tr>"
    else:
        head = ("<tr>" + cells(thw("البيان"), thw("إيضاح"),
                               thw(f"ريال — كما في {d1}"),
                               thw(f"ذهب ({_kunit()}) — كما في {d1}"))
                + "</tr>")
    meta = _entity_meta([
        ("كما في", d1), ("المقارنة", d2 if has_cmp else "—"),
        ("العملة", "ريال سعودي؛ والذهب وزناً بالعيار المعتمد")])
    ct, gt = fp["cash"]["totals"], fp["gold"]["totals"]
    if fp["balanced_cash"] and fp["balanced_gold"]:
        head_v = "✔ القائمة متوازنة: مجموع الأصول = حقوق الملكية + المطلوبات"
    else:
        head_v = (f"✘ فرق: نقد {_w(ct['diff'], 2)} · "
                  f"ذهب {_gw(gt['diff'], 3)}")
    verdict = (
        f'<div {WIDE} style="margin-top:6px"><b>{head_v}</b><br/>'
        'أُعدّت بترتيب معيار المحاسبة الدولي 1 «عرض القوائم المالية»'
        ' المعتمد في المملكة: لا مقاصّة بين أرصدة الجهات المدينة والدائنة؛'
        ' الإهلاك مطروحٌ من التكلفة؛ ونتيجة الإيرادات والمصروفات تظهر في'
        ' حقوق الملكية وحدها (صافي ربح الفترة من بداية السنة المالية).'
        ' الأرقام بين القوسين سالبة.</div>')
    table = f"{TBL}{head}{body}</table>"
    return (_header("قائمة المركز المالي (الميزانية العمومية)", "—",
                    fp["as_of"], show_meta=False)
            + meta + table + verdict + _sign_block())


def _tpl_models_catalog(conn, _id=0, mode="all", sort="az",
                        expanded=None):
    """قالب دليل الموديلات — يحاكي ما يظهر على الشاشة.

    المطوية تُطبع سطراً واحداً بإجمالياتها، والموسّعة بفروعها.
    """
    from models import models_catalog as mc
    expanded = set(expanded or [])
    models = mc.list_models(conn)
    cat = mc.full_catalog(conn) if expanded else {}
    if mode == "in_stock":
        models = [m for m in models if m["in_count"]]
    elif mode == "sold":
        models = [m for m in models if m["out_count"]]

    def _n(m):
        return (m["in_count"] if mode == "in_stock"
                else m["out_count"] if mode == "sold" else m["count"])

    if sort == "za":
        models.sort(key=lambda m: mc.model_key(m["model"]), reverse=True)
    elif sort == "most":
        models.sort(key=lambda m: (-_n(m), mc.model_key(m["model"])))
    elif sort == "least":
        models.sort(key=lambda m: (_n(m), mc.model_key(m["model"])))
    else:
        models.sort(key=lambda m: mc.model_key(m["model"]))

    today = _qd(QtCore.QDate.currentDate())
    labels = {"all": "الكل", "in_stock": "المتاح للبيع",
              "sold": "طرف المناديب"}
    body = ""
    for m in models:
        if mode == "in_stock":
            hn, hw = m["in_count"], m["in_weight"]
        elif mode == "sold":
            hn, hw = m["out_count"], m["out_weight"]
        else:
            hn = m["count"]
            hw = round(m["in_weight"] + m["out_weight"], 2)
        img = "🖼 " if mc.image_path(m["model"]) else ""
        body += ("<tr>" + cells(
            f'<td class="r"><b>◄ {img}الموديل {m["model"]}</b></td>',
            f'<td><b>{en(hn)}</b></td>',
            f'<td><b>{_gw(hw)}</b></td>', '<td></td>') + "</tr>")
        if m["model"] not in expanded:
            continue          # مطويّ على الشاشة → سطر واحد
        for branch, label in (("sold", "طرف المناديب"),
                              ("in_stock", "الموجود (متاح)")):
            if mode == "in_stock" and branch == "sold":
                continue
            if mode == "sold" and branch == "in_stock":
                continue
            items = (cat.get(m["model"]) or {}).get(branch) or []
            n = m["out_count"] if branch == "sold" else m["in_count"]
            w = m["out_weight"] if branch == "sold" else m["in_weight"]
            body += ("<tr>" + cells(
                f'<td class="r" style="padding-right:14px">'
                f'<b>{label}</b></td>',
                f'<td>{en(n)}</td>', f'<td>{_gw(w)}</td>',
                '<td></td>') + "</tr>")
            for i in items:
                body += ("<tr>" + cells(
                    f'<td class="r" style="padding-right:30px">'
                    f'{en(i["wo"])}</td>',
                    '<td></td>', f'<td>{_gw(i["reg"])}</td>',
                    f'<td>{i["holder"]}  ·  {en(i["date"])}</td>'
                    if branch == "sold" else
                    f'<td>آخر دخول: {en(i["date"])}</td>')
                    + "</tr>")
    if not body:
        body = f'<tr><td {TD} colspan="4">لا توجد موديلات</td></tr>'

    tin = sum(m["in_weight"] for m in models)
    tout = sum(m["out_weight"] for m in models)
    head = cells(thw("الموديل / الباركود", 40), thw("العدد", 12),
                 thw("الوزن المقيد (جم)", 22), thw("الجهة / التاريخ", 26))
    foot = cells(thw(f"الإجمالي — {len(models)} موديل"), thw(""),
                 thw(_gw(tin + tout if mode == "all"
                        else tin if mode == "in_stock" else tout)),
                 thw(""))
    meta = (f'<div {WIDE}>العرض: <b>{labels.get(mode, mode)}</b>'
            f' &nbsp;·&nbsp; المعروض موسّعاً: '
            f'<b>{en(len(expanded))}</b> موديل</div>')
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
    return (_slim_title("دليل الموديلات", today)
            + meta + table)


def _tpl_models_received(conn, _id=0, date_from=None, date_to=None,
                         mode="all", sort="az"):
    """قالب «الوارد من التصنيع بتاريخ» — موديلاً موديلاً ومع من هو.

    الورقة تجيب سؤالاً واحداً: ما الذي ورد في ذلك اليوم، وأين كل
    قطعةٍ منه **اليوم** — في الخزنة أم عند جهة.
    """
    from models import models_catalog as mc
    res = mc.received(conn, date_from, date_to)
    today = _qd(QtCore.QDate.currentDate())
    labels = {"all": "الكل", "in_stock": "الباقي بالخزنة",
              "sold": "الخارج للجهات"}

    models = []
    for m in res["models"]:
        items = [i for i in m["items"]
                 if mode == "all"
                 or (mode == "in_stock" and i["safe"])
                 or (mode == "sold" and not i["safe"])]
        if not items:
            continue
        g = dict(m)
        g["items"] = items
        g["count"] = len(items)
        g["weight"] = round(sum(i["reg"] for i in items), 2)
        g["in_count"] = sum(1 for i in items if i["safe"])
        g["out_count"] = g["count"] - g["in_count"]
        models.append(g)

    if sort == "za":
        models.sort(key=lambda m: mc.model_key(m["model"]), reverse=True)
    elif sort == "most":
        models.sort(key=lambda m: (-m["count"], mc.model_key(m["model"])))
    elif sort == "least":
        models.sort(key=lambda m: (m["count"], mc.model_key(m["model"])))
    else:
        models.sort(key=lambda m: mc.model_key(m["model"]))

    body = ""
    for m in models:
        where = []
        if m["in_count"]:
            where.append(f'بالخزنة {en(m["in_count"])}')
        if m["out_count"]:
            where.append(f'عند الجهات {en(m["out_count"])}')
        body += ("<tr>" + cells(
            f'<td class="r"><b>◄ الموديل {m["model"]}</b></td>',
            f'<td><b>{en(m["count"])}</b></td>',
            f'<td><b>{_gw(m["weight"])}</b></td>',
            f'<td>{"  ·  ".join(where)}</td>') + "</tr>")
        for i in m["items"]:
            tail = f'{i["holder"]}  ·  {en(i["date"])}'
            if i["bulk"]:
                tail += "  ·  رصيد مجمّع"
            body += ("<tr>" + cells(
                f'<td class="r" style="padding-right:22px">'
                f'{en(i["wo"])}</td>',
                '<td></td>', f'<td>{_gw(i["reg"])}</td>',
                f'<td>{tail}</td>') + "</tr>")
    if not body:
        body = (f'<tr><td {TD} colspan="4">'
                f'لا وارد من التصنيع في هذه الفترة</td></tr>')

    n = sum(m["count"] for m in models)
    w = round(sum(m["weight"] for m in models), 2)
    n_in = sum(m["in_count"] for m in models)
    span = (res["date_from"] if res["date_from"] == res["date_to"]
            else f'{en(res["date_from"])} ← {en(res["date_to"])}')
    head = cells(thw("الموديل / الباركود", 38), thw("العدد", 10),
                 thw("الوزن المقيد (جم)", 22),
                 thw("مع من الآن · تاريخ الوارد", 30))
    foot = cells(thw(f"الإجمالي — {en(len(models))} موديل"),
                 thw(en(n)), thw(_gw(w)),
                 thw(f"بالخزنة {en(n_in)} · عند الجهات {en(n - n_in)}"))
    meta = (f'<div {WIDE}>الوارد من التصنيع في: <b>{en(span)}</b>'
            f' &nbsp;·&nbsp; العرض: <b>{labels.get(mode, mode)}</b></div>')
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
    return (_slim_title("الوارد من التصنيع بتاريخ", today)
            + meta + table)


def _img_uri(path, cell_mm=None):
    """صورة الموديل للطباعة — نسخةٌ بحجم خانتها (5.11).

    كانت تُضمَّن الصورة الأصلية كاملة: 250 صورة = 54 م.ب داخل صفحةٍ واحدة،
    فيتجمّد البرنامج 10 ثوانٍ عند كل طباعة. الآن نسخةٌ مضغوطة بدقّة الطباعة
    (640 بكسل لخانةٍ حتى 6 سم · 1000 حتى 12 سم ≈ 270 نقطة/بوصة · 1600 لما
    فوقها) من ذاكرة
    الصور المصغّرة نفسها التي يجهّزها رابط المدير — فلا تُصغَّر ثانيةً.
    والصورة الأصغر من ذلك تُرسل كما هي."""
    import base64
    if not path:
        return ""
    try:
        from services import models_web as _mw
        c = cell_mm or 90
        w = _mw.THUMB_W if c <= 60 else _mw.PRINT_W if c <= 120 else _mw.FULL_W
        data, ctype = _mw.thumb(str(path), w)
        if data:
            return ("data:" + (ctype or "image/jpeg") + ";base64,"
                    + base64.b64encode(data).decode("ascii"))
    except Exception:
        pass
    try:
        ext = str(path).rsplit(".", 1)[-1].lower()
        mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png",
                "webp": "webp", "bmp": "bmp"}.get(ext, "png")
        raw = open(str(path), "rb").read()
        return ("data:image/" + mime + ";base64,"
                + base64.b64encode(raw).decode("ascii"))
    except Exception:
        return ""


# شبكة صور الوارد: خليةٌ ثابتة الارتفاع، لا تتمدّد بعدد القطع.
# **لماذا ثابتة**: لو تُرك الجدول يطول بطول قائمة أرقام الباركود
# لدفع الموديلَ التالي إلى نصف صفحة، فتخرج الورقة بثلاث صورٍ وربع
# وينتقل الباقي بلا نظام. فالخلية تأخذ مساحتها كاملةً، والزائد عن
# سعتها يُختصر بسطر «+ كذا قطعة» — فتبقى الأربع صور في كل صفحة.
# الارتفاعات مقيسةٌ لا مقدَّرة: صفحةُ A4 بهوامش 8 مم تُعطي 281 مم،
# وترويسةُ المستند تأكل ~44 مم من الصفحة الأولى — فيبقى للشبكة 237
# مم، أي 118 مم لكل صفّ. أُخذ 116 مم احتياطاً لفروق الخطوط بين
# الأجهزة، فتخرج الأربع صور في الصفحة الأولى كما في التي بعدها.
PHOTO_ROWS = 6            # أسطر جدول القطع الظاهرة في كل خلية

RECV_PHOTO_CSS = """
<style>
  table.pgrid { table-layout: fixed; width: 100%;
                border-collapse: separate; }
  table.pgrid td.cell {
    width: 50%; height: 128mm; vertical-align: top; padding: 2mm;
  }
  /* البطاقة عمودٌ مرن: الجدول يأخذ ما يحتاجه، والصورةُ تبتلع ما
     بقي. فالموديل ذو القطعتين تكبر صورتُه بدل أن يُترك أسفلَه
     بياضٌ، والذو ستٍّ تصغر قليلاً — والارتفاع الخارجي واحدٌ في
     الحالين فتبقى الشبكة منتظمة. */
  .card { border: 1px solid #D8CDB4; border-radius: 5px;
          padding: 2mm; background: #FFFFFF; height: 122mm;
          display: flex; flex-direction: column; }
  /* 4.61: الصورة بلا إطارٍ ولا خلفية — القطعة وحدها على الورق */
  .imgbox { flex: 1 1 auto; min-height: 42mm; width: 100%;
            display: flex; align-items: center; justify-content: center;
            background: transparent; overflow: hidden; }
  .imgbox img { max-width: 97%; max-height: 100%; object-fit: contain; }
  .noimg { color: #9A8C6E; font-size: 9pt; }
  .cap { margin: 1.5mm 0 1mm; font-size: 10.5pt; font-weight: bold;
         color: #4A3A1E; text-align: center; }
  .sub { font-size: 8pt; color: #6B5B3A; text-align: center;
         margin-bottom: 1mm; }
  table.wos { width: 100%; border-collapse: collapse;
              font-size: 7.6pt; table-layout: fixed; }
  table.wos th { background: #EFE9DC; color: #4A3A1E; font-weight: bold;
                 border: 1px solid #DCD3BE; padding: 0.6mm 1mm; }
  table.wos td { border: 1px solid #E6DFCB; padding: 0.6mm 1mm;
                 text-align: center; }
  table.wos td.h { text-align: center; }
  .more { font-size: 7.4pt; color: #6B5B3A; text-align: center;
          padding-top: 0.8mm; }
</style>
"""


# ══ 5.12.7: خيارات طباعة الصور في كل ورقة صور ══
# نافذة «طباعة صور الموديلات» تسبق كل طباعة صور: الموديلات التي عددها
# كذا فأكثر · عدد الصور في الصفحة · بخلفيتها أو بدونها. فعددُ الصور في
# الصفحة يُحترم في كل ورقة: تُحسب له أنسب شبكةٍ (`photo_grid`)، ويصغر
# الخط مع الخلية، ويقلّ ما يُكتب تحت الصورة بقدر ما يتسع.
def photo_sheet_grid(per_page, header_mm=18.0):
    """(صور الصفحة، أعمدة، صفوف، عرض الخلية، ارتفاعها، مقياس الخط)."""
    per_page = max(1, min(int(per_page or 4), 60))
    cols, rows, cw, ch = photo_grid(per_page, height_mm=258.0 - header_mm)
    s = max(0.72, min(1.0, cw / 95.0))
    return per_page, cols, rows, cw, ch, s


def _grid_pages(cards, per_page, cols, attrs=' width="100%"'):
    """البطاقات صفحاتٍ: `per_page` في كل صفحة على `cols` أعمدة.
    تُعيد (HTML، عدد الصفحات)."""
    pages = ""
    for pg in range(0, len(cards), per_page):
        chunk = cards[pg:pg + per_page]
        while len(chunk) % cols:
            chunk.append('<td class="cell"></td>')
        trs = "".join("<tr>" + "".join(chunk[i:i + cols]) + "</tr>"
                      for i in range(0, len(chunk), cols))
        brk = ' style="page-break-before:always"' if pg else ""
        pages += ('<table class="pgrid"' + attrs + ' cellspacing="0"'
                  ' cellpadding="0"' + brk + ">" + trs + "</table>")
    return pages, -(-len(cards) // per_page)


def _recv_grid(per_page):
    """شبكة بطاقات «الوارد» (صورة · تعليق · جدول القطع): (صور الصفحة،
    أعمدة، CSS، أسطر الجدول تحت الصورة — 0 للخلية الضيقة: بلا جدول)."""
    per_page, cols, _rows, _cw, ch, s = photo_sheet_grid(per_page)
    card = ch - 7.0
    img_min = max(14.0, card * 0.34)
    if cols >= 4:
        nrows = 0
    else:
        free = card - img_min - 16.0 * s - 4.0
        nrows = max(0, min(PHOTO_ROWS if per_page >= 3 else 14,
                           int(free / (3.35 * s + 1.4)) - 1))
    css = ("<style>"
           f" table.pgrid td.cell {{ width: {100.0 / cols:.2f}%;"
           f" height: {ch - 1:.1f}mm; }}"
           f" .card {{ height: {card:.1f}mm; }}"
           f" .imgbox {{ min-height: {img_min:.1f}mm; }}"
           f" .cap {{ font-size: {10.5 * s:.1f}pt; }}"
           f" .sub {{ font-size: {8 * s:.1f}pt; }}"
           f" table.wos {{ font-size: {7.6 * s:.1f}pt; }}"
           f" .more {{ font-size: {7.4 * s:.1f}pt; }}"
           " </style>")
    return per_page, cols, css, nrows


def _min_note(min_count, shown, total):
    """سطرٌ يقول إن الورقة رُشّحت بالعدد — فلا يُظنّ موديلٌ ناقصٌ ضاع."""
    if int(min_count or 1) <= 1 or shown == total:
        return ""
    return (f' &nbsp;·&nbsp; الموديلات التي عددها <b>{en(min_count)}</b>'
            f' فأكثر: <b>{en(shown)}</b> من {en(total)}')


def _tpl_models_received_photos(conn, _id=0, date_from=None, date_to=None,
                                mode="all", sort="az", per_page=4,
                                with_bg=False, only=None, min_count=1,
                                stones=False):
    """صور الوارد من التصنيع — أربع في كل صفحة A4، وتحتها بياناتها.

    تحت كل صورة: اسم الموديل وعددُ قطعه ووزنُها، ثم جدولٌ بأرقام الباركود ووزن كلٍّ ومَن هي عنده الآن.

    **الموديل بلا صورة يُطبع أيضاً** بإطارٍ فارغ: الورقة تقرير وارد
    قبل أن تكون ألبوم صور، وإسقاطُ موديلٍ لأن صورته ناقصة يجعل
    الجمع لا يساوي الوارد.
    """
    from models import models_catalog as mc
    res = mc.received(conn, date_from, date_to)

    today = _qd(QtCore.QDate.currentDate())

    picked = []
    n_all = 0
    keep = None if only is None else {str(x) for x in only}
    for m in res["models"]:
        if keep is not None and str(m["model"]) not in keep:
            continue              # 5.0.1: ما أبقاه بحث الشاشة وحده
        # 5.12.43: كل أطقم الموديل في الفترة أحجار — وإلا لا يظهر
        if stones and not mc.all_stones(m["items"]):
            continue
        items = [i for i in m["items"]
                 if (mode == "all"
                     or (mode == "in_stock" and i["safe"])
                     or (mode == "sold" and not i["safe"]))]
        if not items:
            continue
        n_all += 1
        if len(items) < int(min_count or 1):
            continue              # 5.12.7: الموديلات التي عددها كذا فأكثر
        picked.append({
            "model": m["model"], "items": items, "count": len(items),
            "weight": round(sum(i["reg"] for i in items), 2),
            "in_count": sum(1 for i in items if i["safe"]),
        })
    # ورقة الصور بأسماء الموديلات دائماً — ترتيبٌ طبيعي (A1 ← A2 ← B1)
    picked.sort(key=lambda m: mc.model_key(m["model"]))

    span = (en(res["date_from"]) if res["date_from"] == res["date_to"]
            else f'{en(res["date_from"])} ← {en(res["date_to"])}')
    if not picked:
        return (_slim_title("صور الوارد من التصنيع", today)
                + f'<div style="text-align:center;padding:40px">'
                  f'لا وارد من التصنيع في {span}'
                  + (f' — عدده {en(min_count)} قطع فأكثر'
                     if n_all and int(min_count or 1) > 1 else "")
                  + '</div>')

    # يومٌ واحد؟ فلا داعي لعمود تاريخٍ يكرّر ما في العنوان — تُوسَّع
    # به أعمدةُ الباركود والجهة، وهي ما جاء القارئ من أجله.
    one_day = len({i["date"] for m in picked for i in m["items"]}) <= 1
    per_page, cols, grid_css, nrows = _recv_grid(per_page)

    cards = []
    for m in picked:
        uri = _img_uri(mc.image_for(m["model"], with_bg) or "")
        img = (f'<img src="{uri}" />' if uri
               else '<span class="noimg">لا صورة لهذا الموديل</span>')
        shown = m["items"][:nrows]
        rows = "".join(
            "<tr>" + f'<td class="h">{en(i["wo"])}</td>'
            + f'<td>{_gw(i["reg"])}</td>'
            + f'<td class="h">{i["holder"]}</td>'
            + ("" if one_day else f'<td>{en(i["date"])}</td>') + "</tr>"
            for i in shown)
        extra = len(m["items"]) - len(shown)
        more = (f'<div class="more">+ {en(extra)} قطعة أخرى — '
                f'تفصيلُها في ورقة «الوارد»</div>'
                if extra > 0 and nrows else "")
        out_n = m["count"] - m["in_count"]
        where = []
        if m["in_count"]:
            where.append(f'بالخزنة {en(m["in_count"])}')
        if out_n:
            where.append(f'عند الجهات {en(out_n)}')
        table = ('<table class="wos"><tr>'
                 + ('<th style="width:32%">الباركود</th>'
                    '<th style="width:22%">الوزن</th>'
                    '<th style="width:46%">مع من</th>' if one_day else
                    '<th style="width:26%">الباركود</th>'
                    '<th style="width:20%">الوزن</th>'
                    '<th style="width:32%">مع من</th>'
                    '<th style="width:22%">الوارد</th>')
                 + f"</tr>{rows}</table>") if nrows else ""
        cards.append(
            '<td class="cell"><div class="card">'
            f'<div class="imgbox">{img}</div>'
            f'<div class="cap">الموديل {m["model"]}  ·  '
            f'{en(m["count"])} قطعة  ·  {_gw(m["weight"])} جم</div>'
            f'<div class="sub">{"  ·  ".join(where)}</div>'
            f'{table}{more}</div></td>')

    pages, total_pages = _grid_pages(cards, per_page, cols)
    n = sum(m["count"] for m in picked)
    w = round(sum(m["weight"] for m in picked), 2)
    meta = (f'<div {WIDE}>الوارد من التصنيع في: <b>{span}</b>'
            f' &nbsp;·&nbsp; <b>{en(len(picked))}</b> موديل · '
            f'<b>{en(n)}</b> قطعة · <b>{_gw(w)}</b> جم'
            + _min_note(min_count, len(picked), n_all)
            + f' &nbsp;·&nbsp; الصفحات: <b>{en(total_pages)}</b></div>')
    return (_slim_title("صور الوارد من التصنيع", today)
            + RECV_PHOTO_CSS + grid_css + meta + pages)



# ══════════════════════════════════════════════════════════════════
#  5.11: صور لوحة «تحليل مبيعات العملاء» — أرقام باركود جدول اللوحة وحده
# ══════════════════════════════════════════════════════════════════

PANEL_PHOTO_CSS = """
<style>
 table.pgrid{table-layout:fixed;width:100%;border-collapse:separate;border-spacing:3mm}
 table.pgrid td.cell{width:50%;vertical-align:top;height:118mm}
 .pcard{border:1px solid #d8cdb8;border-radius:3mm;padding:2.5mm;height:113mm;
  overflow:hidden;page-break-inside:avoid}
 .pcard .imgbox{height:62mm;display:flex;align-items:center;justify-content:center;
  background:#fff}
 .pcard .imgbox img{max-width:100%;max-height:62mm;object-fit:contain}
 .pcard .noimg{color:#999;font-size:10pt}
 .pcard .cap{font-weight:700;font-size:11.5pt;margin:2mm 0 1.5mm;text-align:center}
 .pcard .wos{font-size:10pt;line-height:1.75;text-align:center}
 .pcard .wos span{display:inline-block;white-space:nowrap;border:1px solid #e3d9c6;
  border-radius:2mm;padding:0 1.6mm;margin:0.6mm 0.5mm;background:#fbf8f1}
 .pcard .wos small{color:#6b5d48}
 .pcard .wos.t span{padding:0 0.7mm;margin:0.3mm 0.25mm;border-width:0.6px}
 .prest{margin-top:4mm;border:1px solid #d8cdb8;border-radius:3mm;padding:3mm}
 .prest .prh{font-weight:700;font-size:12pt;margin-bottom:2mm}
 .prest .prm{font-size:10.5pt;margin:2mm 0 1mm}
 .prest .wos{font-size:9.5pt;line-height:1.7}
 .prest .wos span{display:inline-block;white-space:nowrap;border:1px solid #e3d9c6;
  border-radius:2mm;padding:0 1.4mm;margin:0.5mm 0.4mm;background:#fbf8f1}
 .prest .wos small{color:#6b5d48}
 .prest .wos i{font-style:normal;font-weight:700}
 .prest .wos i.in{color:#1e7b45}
 .prest .wos i.out{color:#a33131}
 .pcard .more{font-size:9.5pt;color:#7a6c57;text-align:center;margin-top:1mm}
 .phead{border:1.5px solid #b8891f;border-radius:3mm;padding:3mm 4mm;margin:0 0 3mm;
  display:flex;flex-wrap:wrap;gap:2mm 8mm;font-size:11.5pt}
 .phead b{font-size:13pt}
 .pcard .wos i{font-style:normal;font-size:9pt;font-weight:700}
 .pcard .wos i.in{color:#1e7b45}
 .pcard .wos i.out{color:#a33131}
</style>
"""


def _esc(v):
    import html as _html
    return _html.escape(str(v if v is not None else ""), quote=True)


def _tpl_panel_photos(conn, customer_id, panel, date_from=None, date_to=None,
                      merged=False, karat=18, title="", total="",
                      per_page=4, with_bg=False, min_count=1, side="sale"):
    """صور موديلات لوحةٍ من «تحليل مبيعات العملاء» (5.11).

    في رأس الورقة: اسم العميل واسم اللوحة وإجماليها كما على الشاشة والفترة؛
    وتحته صورة كل موديل وتحتها أرقام باركود **جدول هذه اللوحة وحده** بأوزانها
    (بالعيار المعروض)، مفروزةً كما على الشاشة إن فُرزت. وما ليس باركودٍ
    لطقمٍ بموديل (رصيدٌ افتتاحي · الرقمان التجميعيان) يُجمع في «بلا موديل».
    """
    from models import models_catalog as mc
    from models import sales_analytics as sa
    from services import gold_math
    today = _qd(QtCore.QDate.currentDate())
    side = sa.side_of(side)
    rows = sa.panel_details(conn, panel, customer_id, date_from, date_to,
                            merged=bool(merged), side=side)
    name = conn.execute("SELECT name FROM entities WHERE id=?",
                        (customer_id,)).fetchone()
    name = name["name"] if name else "—"
    wos = [str(r.get("wo") or "") for r in rows]
    model_of = {}
    for i in range(0, len(wos), 400):
        chunk = [w for w in wos[i:i + 400] if w]
        if not chunk:
            continue
        ph = ",".join("?" * len(chunk))
        for r in conn.execute(
                "SELECT work_order_no wo, NULLIF(TRIM(model_no),'') m"
                f" FROM work_orders WHERE is_deleted=0 AND work_order_no IN ({ph})",
                chunk):
            model_of[str(r["wo"])] = r["m"]
    groups = {}
    for r in rows:
        wo = str(r.get("wo") or "")
        m = model_of.get(wo) or "— بلا موديل —"
        g = groups.setdefault(m, {"model": m, "items": [], "weight": 0.0})
        wt = gold_math.from_base_karat(float(r.get("weight") or 0), int(karat))
        g["items"].append((wo, wt))
        g["weight"] += wt
    models = sorted(groups.values(), key=lambda g: mc.model_key(g["model"]))
    # 5.12.7: الموديلات التي عددها كذا فأكثر (من نافذة خيارات الطباعة)
    n_all = len(models)
    models = [g for g in models if len(g["items"]) >= int(min_count or 1)]
    k = int(karat)
    # 5.11.3: المرتجعات — أين كل رقم الآن: عاد إلى الخزنة أم خرج إلى جهة؟
    places = sa.wo_places(conn, wos) if panel == "returns" else {}
    span = ("" if not (date_from or date_to) else
            (en(date_from or "") if date_from == date_to
             else f"{en(date_from or '…')} ← {en(date_to or '…')}"))
    where = ""
    if places:
        n_in = sum(1 for v in places.values() if v == "في الخزنة")
        where = (f'<div>الآن: <b>{en(n_in)}</b> في الخزنة · <b>'
                 f'{en(len(places) - n_in)}</b> عند جهات</div>')
    head = (f'<div class="phead"><div>{sa.SIDES[side]["party"]}: <b>'
            f'{_esc(name)}</b></div>'
            f'<div>اللوحة: <b>{_esc(title or panel)}</b></div>'
            f'<div>الإجمالي: <b>{en(_esc(total))}</b></div>'
            + (f'<div>الفترة: <b>{span}</b></div>' if span else "")
            + f'<div>{en(len(rows))} قطعة · {en(n_all)} موديل</div>'
            + (f'<div>المطبوع: الموديلات التي عددها <b>{en(min_count)}</b>'
               f' فأكثر — {en(len(models))} من {en(n_all)}</div>'
               if len(models) != n_all else "")
            + where + '</div>')
    if not models:
        return (_slim_title(f"صور {title or panel}", today) + PANEL_PHOTO_CSS
                + head + '<div style="text-align:center;padding:30px">'
                + ('لا موديلات تبلغ الحدّ المطلوب' if n_all else
                   'لا أرقام باركود في جدول هذه اللوحة') + '</div>')
    per_page, cols, grid_css, _fit = _panel_grid(per_page)
    geo = _panel_geom(per_page)
    cards = []
    rest = []       # ما لم يتسع تحت صورته — يُكمَل في آخر الورقة
    for g in models:
        path = (None if g["model"].startswith("—")
                else mc.image_for(g["model"], with_bg))
        uri = _img_uri(path, 90) if path else ""
        # (5.12.18) كل أرقام الباركود بأوزانها تحت الصورة — تصغر الصورة
        # ثم خط الأرقام حتى تتسع كلها؛ كانت تُختصر إلى «+ رقمٍ آخر» حين
        # تكثر الصور في الصفحة فلا يظهر إلا رقمٌ واحد
        img_h, fz, n_show, tight = _panel_fit(len(g["items"]), geo,
                                              bool(places))
        img = (f'<img src="{uri}" style="max-height:{img_h:.1f}mm" />'
               if uri else '<span class="noimg">لا صورة لهذا الموديل</span>')
        shown = g["items"][:n_show]

        def _at(wo):
            p_ = places.get(wo)
            if not p_:
                return ""
            cls = "in" if p_ == "في الخزنة" else "out"
            return f' · <i class="{cls}">{_esc(p_)}</i>'
        chips = "".join(f'<span>{en(_esc(wo))} <small>({_nf.f2(w)})</small>'
                        f'{_at(wo)}</span>' for wo, w in shown)
        extra = len(g["items"]) - len(shown)
        if extra > 0:
            rest.append((g, g["items"][len(shown):]))
        wfs = 10.0 * geo["s"] * fz
        cards.append(
            '<td class="cell"><div class="pcard">'
            f'<div class="imgbox" style="height:{img_h:.1f}mm">{img}</div>'
            # 5.12.15: تحت الصورة «A1 (3 طقم)» ثم أرقام الباركود بأوزانها
            f'<div class="cap"><bdi>{_esc(g["model"])}</bdi>'
            f' ({en(len(g["items"]))} طقم)</div>'
            f'<div class="wos{" t" if tight else ""}"'
            f' style="font-size:{wfs:.2f}pt">{chips}</div>'
            + (f'<div class="more">+ {en(extra)} رقمٍ آخر — تتمتها آخر الورقة'
               '</div>' if extra > 0 else "")
            + '</div></td>')
    pages, _np = _grid_pages(cards, per_page, cols, attrs="")
    # (5.12.18) لا يضيع رقم: ما لم يتسع تحت صورته (صورٌ كثيرة في الصفحة
    # وأرقامٌ كثيرة للموديل) يُكمَل هنا بأوزانه
    tail = ""
    if rest:
        tail = ('<div class="prest"><div class="prh">تتمة أرقام الباركود</div>'
                + "".join(
                    f'<div class="prm"><b><bdi>{_esc(g["model"])}</bdi></b>'
                    f' — {en(len(items))} من {en(len(g["items"]))}</div>'
                    '<div class="wos">' + "".join(
                        f'<span>{en(_esc(wo))} <small>({_nf.f2(w)})</small>'
                        f'{_at(wo)}</span>' for wo, w in items) + '</div>'
                    for g, items in rest) + '</div>')
    return (_slim_title(f"صور {title or panel}", today) + PANEL_PHOTO_CSS
            + grid_css + head + pages + tail)


def _panel_geom(per_page):
    """مقاسات بطاقة صورة اللوحة بالملم (5.12.18): الخلية والبطاقة والصورة
    الافتراضية والحشو والعرض الداخلي وارتفاع التعليق ومقياس الخط."""
    # رأس الورقة (العميل واللوحة والإجمالي والفترة) في الصفحة الأولى نحو
    # ٣٠ ملم، والفراغ بين البطاقات (٣ ملم) يُطرح من ارتفاع كل صف
    per_page, cols, rows, cw, ch, s = photo_sheet_grid(per_page, 30.0)
    ch -= 3.0 * s * (rows + 1) / rows
    card = ch - 6.0
    pad = 2.5 * s
    return {"per_page": per_page, "cols": cols, "rows": rows, "cw": cw,
            "ch": ch, "s": s, "card": card, "img": max(14.0, card * 0.55),
            "pad": pad, "inner_w": cw - 3.0 * s - 2 * pad - 1.0,
            "cap_h": (1 if cw >= 70 else 2) * 5.4 * s + 3.5 * s}


# خط أرقام الباركود تحت الصورة: كاملٌ ثم أصغر فأصغر حتى تتسع كلها
PANEL_WOS_SCALES = (1.0, 0.9, 0.8, 0.72, 0.65)


def _panel_fit(n, geo, places=False):
    """(ارتفاع الصورة بالملم، مقياس خط الأرقام، كم رقماً يظهر) لبطاقةٍ
    تحتها n باركود (5.12.18).

    تصغر الصورة أولاً (حتى نحو ثلث البطاقة) ثم خط الأرقام، ثم الصورة حتى
    ١٤ ملم — فتظهر كل الأرقام بأوزانها. لا يُختصر إلى «+ كذا رقمٍ آخر» إلا
    إن لم تتسع حتى بأصغر خطٍّ وأصغر صورة (أرقامٌ كثيرة جداً في خلية صغيرة).
    المقاسات مقيسةٌ في المتصفح نفسه: عرض الرقم بوزنه ٤٫٧ ملم (حشوٌ وهامش
    وإطار) + ٢٫١٢ ملم لكل نقطة خط («82001 (10.50)»، ومع «مكانه الآن» نحو
    ضعفه)، وارتفاع سطره ١٫٤٤ + ٠٫٦٥ لكل نقطة. وتحت الخط الكامل يضيق الحشو
    («t»: ٢٫٤ ملم) فيتسع السطر لأرقامٍ أكثر. يُترك ١٠٪ احتياطاً للأرقام
    والأوزان الأطول. تُعيد أيضاً: أبالحشو الضيق؟"""
    s = geo["s"]
    text_k = 2.12 * 1.1 * (1.87 if places else 1.0)

    def per_line(f):
        fs = 10.0 * s * f
        over = 4.7 if f >= 1.0 else 2.4
        return max(1, int(geo["inner_w"] / (over + text_k * fs)))

    def line_h(f):
        fs = 10.0 * s * f
        return (1.44 if f >= 1.0 else 0.84) + 0.66 * fs

    avail = geo["card"] - 2 * geo["pad"] - geo["cap_h"] - 1.5
    full = geo["img"]
    n = max(0, int(n))
    for floor in (max(14.0, geo["card"] * 0.32), 14.0):
        for f in PANEL_WOS_SCALES:
            need = math.ceil(n / per_line(f)) * line_h(f) if n else 0.0
            img = min(full, avail - need)
            if img >= floor:
                return img, f, n, f < 1.0
    f = PANEL_WOS_SCALES[-1]
    lines = max(1, int((avail - 14.0) / line_h(f)))
    return 14.0, f, max(1, per_line(f) * (lines - 1)), True


def _panel_grid(per_page):
    """شبكة ورقة صور اللوحة (5.12.7): (صور الصفحة، أعمدة، CSS، (أسطر
    الأرقام تحت الصورة، أرقامٌ في السطر، وبمكانها الآن في السطر)).

    المقاسات من رسم المتصفح نفسه: الباركود بوزنه ٢٥ ملم عرضاً و٦٫٧
    ارتفاعاً عند الخط الكامل (١٠ نقاط) — فسطره بهامشه نحو ٨ ملم —
    والتعليق ٥٫٤ ملم للسطر."""
    geo = _panel_geom(per_page)
    per_page, cols, ch, s = (geo["per_page"], geo["cols"], geo["ch"],
                             geo["s"])
    card, img, pad = geo["card"], geo["img"], geo["pad"]
    inner_w, cap_h = geo["inner_w"], geo["cap_h"]
    free = card - 2 * pad - img - cap_h
    lines = max(1, int(free / (8.0 * s)))
    pl_plain = max(1, int(inner_w / (28.0 * s)))
    pl_place = max(1, int(inner_w / (48.0 * s)))
    css = ("<style>"
           f"table.pgrid{{border-spacing:{3 * s:.1f}mm}}"
           f"table.pgrid td.cell{{width:{100.0 / cols:.2f}%;"
           f"height:{ch - 1:.1f}mm}}"
           f".pcard{{height:{card:.1f}mm;padding:{pad:.1f}mm}}"
           f".pcard .imgbox{{height:{img:.1f}mm}}"
           f".pcard .imgbox img{{max-height:{img:.1f}mm}}"
           f".pcard .cap{{font-size:{11.5 * s:.1f}pt}}"
           f".pcard .wos{{font-size:{10 * s:.1f}pt}}"
           f".pcard .wos i{{font-size:{9 * s:.1f}pt}}"
           f".pcard .more{{font-size:{9.5 * s:.1f}pt}}"
           "</style>")
    return per_page, cols, css, (lines, pl_plain, pl_place)

def _model_photo_pages(models, per_page=4, with_bg=False):
    """شبكة صور الموديلات: خليةٌ لكل رقم موديل — صورته، وتحتها أرقام الباركود بوزنها وحركتها. تُعيد (CSS الشبكة + الصفحات، عددها)."""
    from models import models_catalog as mc
    per_page, cols, grid_css, nrows = _recv_grid(per_page)
    cards = []
    for m in models:
        uri = _img_uri(mc.image_for(m["model"], with_bg) or "")
        img = (f'<img src="{uri}" />' if uri
               else '<span class="noimg">لا صورة لهذا الموديل</span>')
        shown = m["items"][:nrows]
        rows = "".join(
            "<tr>" + f'<td class="h">{en(i["wo"])}</td>'
            + f'<td>{_gw(i["weight"])}</td>'
            + f'<td class="h">{i["kind"]}</td>'
            + f'<td>{en(i["date"])}</td></tr>'
            for i in shown)
        extra = len(m["items"]) - len(shown)
        more = (f'<div class="more">+ {en(extra)} قطعة أخرى</div>'
                if extra > 0 and nrows else "")
        sub = f'خرج {en(m["sold"])}'
        if m["returned"]:
            sub += f'  ·  رجع {en(m["returned"])}'
        table = ('<table class="wos"><tr>'
                 '<th style="width:30%">الباركود</th>'
                 '<th style="width:22%">الوزن</th>'
                 '<th style="width:20%">الحركة</th>'
                 '<th style="width:28%">التاريخ</th></tr>'
                 f'{rows}</table>') if nrows else ""
        cards.append(
            '<td class="cell"><div class="card">'
            f'<div class="imgbox">{img}</div>'
            f'<div class="cap">الموديل {m["model"]}  ·  '
            f'{en(m["net_count"])} قطعة  ·  {_gw(m["weight"])} {_kunit()}'
            f'</div><div class="sub">{sub}</div>{table}{more}</div></td>')
    pages, total_pages = _grid_pages(cards, per_page, cols)
    return grid_css + pages, total_pages


def _group_models(rows):
    """أسطرٌ (موديل، باركود، وزن، نوع، تاريخ) ← موديلات بقطعها."""
    out = {}
    for r in rows:
        m = out.setdefault(r["m"], {"model": r["m"], "items": [],
                                    "sold": 0, "returned": 0,
                                    "weight": 0.0})
        sale = r["k"] == "sale"
        wt = float(r["wt"] or 0.0)
        m["items"].append({"wo": r["wo"] or "—", "weight": wt,
                           "kind": "بيع" if sale else "مرتجع",
                           "date": r["d"]})
        m["sold" if sale else "returned"] += 1
        m["weight"] += wt if sale else -wt
    res = list(out.values())
    for m in res:
        m["weight"] = round(m["weight"], 3)
        m["net_count"] = m["sold"] - m["returned"]
    return res


def _tpl_dossier_models(conn, entity_id=0, date_from=None, date_to=None,
                        per_page=4, with_bg=False, min_count=1):
    """صور موديلات الجهة في الفترة: صورةٌ لكل رقم موديل، وتحتها أرقام الباركود بوزنها وحركتها (بيع/مرتجع) — على شبكة ورقة الوارد نفسها."""
    from models import dossier as ds
    from models import models_catalog as mc
    ent = conn.execute("SELECT name FROM entities WHERE id=?",
                       (entity_id,)).fetchone()
    if not ent:
        raise ValueError("الجهة غير موجودة")
    today = _qd(QtCore.QDate.currentDate())
    models = ds.model_items(conn, entity_id, date_from, date_to)
    models.sort(key=lambda m: mc.model_key(m["model"]))
    # 5.12.7: الموديلات التي عددها كذا فأكثر — بعدد قطعها تحت الصورة
    n_all = len(models)
    models = [m for m in models if len(m["items"]) >= int(min_count or 1)]
    span = (f'{en(date_from or "—")} ← {en(date_to or "—")}')
    title = f"موديلات {ent['name']}"
    if not models:
        return (_slim_title(title, today)
                + f'<div style="text-align:center;padding:40px">'
                  f'لا موديلات لهذه الجهة في {span}'
                  + (f' — عددها {en(min_count)} قطع فأكثر' if n_all else "")
                  + '</div>')
    pages, _n = _model_photo_pages(models, per_page, with_bg)
    n = sum(m["net_count"] for m in models)
    w = round(sum(m["weight"] for m in models), 3)
    meta = (f'<div {WIDE}>الفترة: <b>{span}</b> &nbsp;·&nbsp; '
            f'<b>{en(len(models))}</b> موديل · صافي <b>{en(n)}</b> قطعة · '
            f'<b>{_gw(w)}</b> {_kunit()}'
            + _min_note(min_count, len(models), n_all) + '</div>')
    return _slim_title(title, today) + RECV_PHOTO_CSS + meta + pages


GALLERY_CSS = """
<style>
  .ghead { text-align: center; margin: 1mm 0 3mm; }
  .gtitle { font-size: 21pt; font-weight: bold; color: #2E2410;
            display: inline-block; padding: 0 4mm 1.2mm;
            border-bottom: 2.4px solid #C9A227; }
  .gsub { font-size: 9pt; color: #7A6A48; margin-top: 1.2mm; }
  table.ginfo { width: 100%; border-collapse: separate;
                border-spacing: 2.5mm 0; margin: 0 0 3mm; }
  table.ginfo td { background: #F7F2E6; border: 1px solid #E4D9BF;
                   border-radius: 4px; text-align: center;
                   padding: 1.6mm 1mm; }
  .gk { font-size: 8pt; color: #7A6A48; }
  .gv { font-size: 12.5pt; font-weight: bold; color: #2E2410; }
  .gsec { font-size: 12pt; font-weight: bold; color: #4A3A1E;
          margin: 3mm 0 1.5mm; padding-bottom: 0.8mm;
          border-bottom: 1px solid #E4D9BF; }
  table.gal { table-layout: fixed; width: 100%;
              border-collapse: separate; border-spacing: 2.5mm; }
  table.gal td.g { width: 33.3%; vertical-align: top;
                   border: 1px solid #E4D9BF; border-radius: 5px;
                   padding: 2mm; text-align: center; background: #FFFFFF; }
  .gimg { height: 52mm; display: flex; align-items: center;
          justify-content: center; overflow: hidden; }
  .gimg img { max-width: 96%; max-height: 52mm; object-fit: contain; }
  .gnone { color: #9A8C6E; font-size: 9pt; }
  .gcount { font-size: 13pt; font-weight: bold; color: #2E2410;
            margin-top: 1.5mm; }
  .gname { font-size: 10pt; color: #6B5B3A; margin-top: 0.6mm; }
  table.gwos { width: 100%; margin-top: 1.4mm; border-collapse: collapse;
               font-size: 8.5pt; }
  table.gwos th { color: #7A6A48; font-weight: normal; font-size: 7.5pt;
                  border-bottom: 1px solid #E4D9BF; padding: 0.4mm; }
  table.gwos td { padding: 0.5mm 1mm; border-bottom: 1px dotted #EFE6D2; }
  td.gwn { text-align: right; direction: ltr; color: #2E2410; }
  td.gww { text-align: center; font-weight: bold; color: #2E2410; }
</style>
"""


def _invoice_model_sets(conn, ids):
    """{الموديل: [(الباركود، الوزن المقيد، الوزن القائم)]} لأطقم هذه
    الفواتير — تُكتب داخل إطار صورة الموديل في المعاينة المجمّعة (5.3.3)،
    والقائم معها (5.3.9). المقيد وزن السطر في الفاتورة، والقائم من بطاقة
    الطقم (والرقم التجميعي قائمه مقيده) — كما في الفاتورة المجمّعة."""
    if not ids:
        return {}
    from models import models_catalog as mc
    q = ",".join("?" * len(ids))
    named, out = mc.namer(conn), {}
    for r in conn.execute(
            "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') m,"
            " COALESCE(w.work_order_no,'—') no, it.registered_weight wt,"
            " w.standing_gold st, COALESCE(w.is_bulk,0) bulk"
            " FROM invoice_items it"
            " LEFT JOIN work_orders w ON w.id=it.work_order_id"
            f" WHERE it.invoice_id IN ({q}) AND COALESCE(w.is_service,0)=0"
            " ORDER BY w.work_order_no, it.id", list(ids)):
        reg = float(r["wt"] or 0)
        bulk = bool(r["bulk"]) or is_bulk_no(r["no"] or "")
        st = reg if bulk or r["st"] is None else float(r["st"] or 0)
        out.setdefault(named(r["m"]), []).append((shown_no(r["no"]), reg,
                                                  st))
    return out


def _invoice_model_groups(conn, ids):
    """موديلات فواتير ← [(الموديل، عدد الأطقم)] مرتّبةً بالاسم."""
    from models import models_catalog as mc
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') m,"
        " COUNT(*) n FROM invoice_items it"
        " LEFT JOIN work_orders w ON w.id=it.work_order_id"
        f" WHERE it.invoice_id IN ({q}) AND COALESCE(w.is_service,0)=0"
        " GROUP BY m", list(ids)).fetchall()
    named, got = mc.namer(conn), {}
    for r in rows:
        got[named(r["m"])] = got.get(named(r["m"]), 0) + int(r["n"] or 0)
    return sorted(got.items(), key=lambda x: mc.model_key(x[0]))


def _gallery(models, per_row=3, sets=None, per_page=None, with_bg=False,
             min_count=1, wlabel="الوزن المقيد"):
    """شبكة صور: تحت كل صورة عدد الأطقم ثم اسم الموديل — ومع `sets`
    (5.3.3) أرقام باركود أطقمه بوزن كلٍّ منها داخل إطاره.

    5.12.7: ومن نافذة خيارات الطباعة: `per_page` صورٌ في الصفحة (أنسب
    شبكةٍ لها)، و`with_bg` الصورة بخلفيتها، و`min_count` الموديلات التي
    عددها كذا فأكثر. بلا `per_page` (رابط المدير) الشبكة القديمة: ثلاثٌ
    في الصف بلا تقسيم صفحات. `wlabel` اسم عمود الوزن: «الوزن» في الفاتورة
    العادية (5.12.106)."""
    from models import models_catalog as mc
    total = len(models)
    models = [(name, n) for name, n in models if n >= int(min_count or 1)]
    if not models:
        return ('<div style="text-align:center;padding:12px">'
                f'لا موديلات عددها {en(min_count)} فأكثر</div>')
    css = ""
    if per_page:
        per_page, cols, _r, cw, ch, _s = photo_sheet_grid(per_page, 28.0)
        s = max(0.72, min(1.0, cw / 63.0))
        img_h = max(16.0, min(cw * 0.8, ch * 0.5))
        css = ("<style>"
               f" table.gal td.g {{ width: {100.0 / cols:.2f}%; }}"
               f" .gimg {{ height: {img_h:.1f}mm; }}"
               f" .gimg img {{ max-height: {img_h:.1f}mm; }}"
               f" .gcount {{ font-size: {13 * s:.1f}pt; }}"
               f" .gname {{ font-size: {10 * s:.1f}pt; }}"
               f" table.gwos {{ font-size: {8.5 * s:.1f}pt; }}"
               f" table.gwos th {{ font-size: {7.5 * s:.1f}pt; }}"
               " </style>")
    else:
        cols, per_page = per_row, max(1, len(models))
    cells_ = []
    for name, n in models:
        uri = _img_uri(mc.image_for(name, with_bg) or "")
        img = (f'<img src="{uri}" />' if uri
               else '<span class="gnone">لا صورة</span>')
        wos = ""
        its = (sets or {}).get(name) or []
        if its:
            trs = "".join(
                f'<tr><td class="gwn">{en(it[0])}</td>'
                f'<td class="gww">{_gw(it[1])}</td>'
                f'<td class="gww">{_gw(it[2] if len(it) > 2 else it[1])}'
                f'</td></tr>' for it in its)
            wos = (f'<table class="gwos" cellspacing="0" cellpadding="0">'
                   f'<tr><th>الباركود</th><th>{wlabel}</th>'
                   f'<th>الوزن القائم</th></tr>{trs}</table>')
        cells_.append(
            f'<td class="g"><div class="gimg">{img}</div>'
            f'<div class="gcount">{en(n)} {"طقم" if n == 1 else "أطقم"}</div>'
            f'<div class="gname">{name}</div>{wos}</td>')
    out = css
    if len(models) != total:
        out += (f'<div class="gsub" style="text-align:center">الموديلات التي'
                f' عددها {en(min_count)} فأكثر: {en(len(models))} من'
                f' {en(total)}</div>')
    for pg in range(0, len(cells_), per_page):
        chunk = cells_[pg:pg + per_page]
        while len(chunk) % cols:
            chunk.append('<td style="border:none"></td>')
        rows = "".join("<tr>" + "".join(chunk[i:i + cols]) + "</tr>"
                       for i in range(0, len(chunk), cols))
        brk = ' style="page-break-before:always"' if pg else ""
        out += (f'<table class="gal" cellspacing="0" cellpadding="0"{brk}>'
                f'{rows}</table>')
    return out


def _gallery_head(title, sub, info):
    """رأس الصفحة: اسم العملية بخطٍّ بارز وتحته خطٌّ قصير، ثم شريطٌ
    بالعميل والوزن والأجور."""
    tds = "".join(f'<td><div class="gk">{k}</div><div class="gv">{v}</div></td>'
                  for k, v in info)
    return (GALLERY_CSS + f'<div class="ghead"><div class="gtitle">{title}'
            f'</div><div class="gsub">{sub}</div></div>'
            f'<table class="ginfo"><tr>{tds}</tr></table>')


def _invoice_totals(conn, ids):
    q = ",".join("?" * len(ids))
    r = conn.execute(
        "SELECT COUNT(it.id) n, COALESCE(SUM(it.registered_weight),0) wt,"
        " COALESCE(SUM(it.wages),0) wg FROM invoice_items it"
        f" WHERE it.invoice_id IN ({q})", list(ids)).fetchone()
    return int(r["n"] or 0), float(r["wt"] or 0.0), float(r["wg"] or 0.0)


def _invoice_wlabel(conn, trade):
    """«الوزن» والفاتورة عادية، و«الوزن المقيد» في التفصيلية (5.12.106)."""
    return "الوزن" if invoice_layout(conn, trade) == "s" else "الوزن المقيد"


def _tpl_invoice_models(conn, invoice_id=0, per_page=None, with_bg=False,
                        min_count=1):
    """صور موديلات فاتورةٍ واحدة — تُفتح من معاينة كشف الحساب.

    5.5.2: بقالب المعاينة المجمّعة نفسه — اسم العملية بارزاً، ثم العميل
    والوزن والأجور، ثم قسم الفاتورة وفيه صورة كل موديل وداخل إطارها أرقام باركود أطقمه بوزن كلٍّ منها (المقيد والقائم)."""
    inv = conn.execute(
        "SELECT i.id, i.invoice_no, i.invoice_date, i.kind, i.buyer_name,"
        " i.tax_subtype, i.pricing, i.gold_value, i.total_wages, e.name"
        " FROM invoices i LEFT JOIN entities e ON e.id=i.customer_id"
        " WHERE i.id=?", (invoice_id,)).fetchone() if _has_cols(
            conn, "invoices", ("buyer_name", "tax_subtype", "pricing",
                               "gold_value")) else conn.execute(
        "SELECT i.id, i.invoice_no, i.invoice_date, i.kind, e.name"
        " FROM invoices i LEFT JOIN entities e ON e.id=i.customer_id"
        " WHERE i.id=?", (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة")
    inv = dict(inv)
    sub = inv.get("tax_subtype") or ""
    # 5.12.74: فاتورة المشتريات ومرتجعها باسمها — والجهة «المورد»
    _buy = False
    if _has_cols(conn, "invoices", ("trade",)):
        _t = conn.execute("SELECT trade FROM invoices WHERE id=?",
                          (invoice_id,)).fetchone()
        _buy = bool(_t) and (_t[0] or "") == "purchase"
    if _buy:
        kind = "مرتجع مشتريات" if inv["kind"] == "sale" else "فاتورة مشتريات"
    elif inv["kind"] == "sale":
        kind = ("فاتورة ضريبية" if sub == "standard" else
                "فاتورة ضريبية مبسطة" if sub == "simplified" else
                "فاتورة مبيعات")
    else:
        kind = "إشعار دائن — مرتجع" if sub else "فاتورة مرتجع"
    buyer = (inv.get("buyer_name") or "").strip() or inv["name"] or "—"
    n, wt, wg = _invoice_totals(conn, [invoice_id])
    models = _invoice_model_groups(conn, [invoice_id])
    info = [("المورد" if _buy else "العميل", buyer), ("الوزن", f'{_gw(wt)} {_kunit()}'),
            ("الأجور", _w(wg, 2))]
    if float(inv.get("gold_value") or 0) > 0:
        info.append(("الصافي", _w(float(inv["total_wages"] or 0)
                                  + float(inv["gold_value"] or 0), 2)))
    info.append(("الأطقم", f'{en(n)} طقم · {en(len(models))} موديل'))
    head = _gallery_head(
        kind, f'رقم {en(inv["invoice_no"] or "—")} · {en(inv["invoice_date"])}',
        info)
    if not models:
        return head + ('<div style="text-align:center;padding:40px">'
                       'لا أصناف في هذه الفاتورة</div>')
    return (head + f'<div class="gsec">{kind} {en(inv["invoice_no"] or "")}'
            f' — {en(n)} طقم · {_gw(wt)} {_kunit()} · أجور {_w(wg, 2)}</div>'
            + _gallery(models, sets=_invoice_model_sets(conn, [invoice_id]),
                       per_page=per_page, with_bg=with_bg,
                       min_count=min_count, wlabel=_invoice_wlabel(
                           conn, "purchase" if _buy else "sale")))


def _tpl_supply_models(conn, wo_id=0, per_page=None, with_bg=False,
                       min_count=1):
    """صور موديلات دفعة توريد (5.6.0) — بقالب المعاينة المجمّعة: كل موديلٍ
    بصورته وداخل إطاره أرقام باركود أطقمه بوزنها. `wo_id` أيُّ طقمٍ في
    الدفعة (كما يحمله القيد)."""
    from models import models_catalog as mc
    wo = conn.execute("SELECT entry_id, created_at FROM work_orders WHERE"
                      " id=?", (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الباركود غير موجود")
    eid = wo["entry_id"]
    ent = conn.execute("SELECT entry_date, doc_no FROM journal_entries"
                       " WHERE id=?", (eid,)).fetchone()
    rows = conn.execute(
        "SELECT b.wo_no, COALESCE(NULLIF(TRIM(w.model_no),''),"
        " '— بلا موديل —') m, b.gold, b.small_stones, b.big_stones,"
        " w.registered_weight reg, w.standing_gold st,"
        " COALESCE(w.is_bulk,0) bulk FROM wo_batch_lines b"
        " LEFT JOIN work_orders w ON w.work_order_no=b.wo_no AND"
        " w.is_deleted=0 WHERE b.entry_id=? ORDER BY b.seq, b.id",
        (eid,)).fetchall()
    if not rows:
        rows = conn.execute(
            "SELECT work_order_no wo_no, COALESCE(NULLIF(TRIM(model_no),''),"
            " '— بلا موديل —') m, registered_weight reg, standing_gold st,"
            " COALESCE(is_bulk,0) bulk FROM work_orders WHERE entry_id=?"
            " AND is_deleted=0 ORDER BY id", (eid,)).fetchall()
    sets, counts = {}, {}
    wt = 0.0
    for r in rows:
        if r["bulk"] or is_bulk_no(r["wo_no"] or ""):
            continue
        reg = float(r["reg"] or 0)
        st = float(r["st"] or 0) or reg
        wt += reg
        sets.setdefault(r["m"], []).append((r["wo_no"], reg, st))
        counts[r["m"]] = counts.get(r["m"], 0) + 1
    models = sorted(counts.items(), key=lambda x: mc.model_key(x[0]))
    n = sum(counts.values())
    date = ent["entry_date"] if ent else ""
    head = _gallery_head(
        "دفعة توريد", f'{en(date)}' + (f' · {en(ent["doc_no"])}'
                                       if ent and ent["doc_no"] else ""),
        [("الأطقم", f'{en(n)} طقم · {en(len(models))} موديل'),
         ("الوزن", f'{_gw(wt)} {_kunit()}')])
    if not models:
        return head + ('<div style="text-align:center;padding:40px">'
                       'لا أطقم مفردة في هذه الدفعة</div>')
    return (head + f'<div class="gsec">دفعة توريد — {en(n)} طقم · '
            f'{_gw(wt)} {_kunit()}</div>'
            + _gallery(models, sets=sets, per_page=per_page,
                       with_bg=with_bg, min_count=min_count))


def models_target(src, sid):
    """(قالب صور الموديلات، رقمه) لمستندٍ له أطقم — أو None (5.6.0)."""
    if not sid:
        return None
    if src in ("invoices", "invoice"):
        return "invoice_models", sid
    if src in ("set_purchases", "set_purchase"):
        return "set_purchase_models", sid
    if src in ("work_orders", "wo_supply"):
        return "supply_models", sid
    return None


def _has_cols(conn, table, cols):
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    return all(c in have for c in cols)


def _tpl_set_purchase_models(conn, doc_id=0, per_page=None, with_bg=False,
                             min_count=1):
    """صور موديلات فاتورة مشتريات ضريبية (أو مرتجعها) — بقالب المعاينة
    المجمّعة (5.5.2): كل موديلٍ بصورته وداخل إطاره أرقام باركود أطقمه
    بوزنها."""
    from models import models_catalog as mc
    from models import set_purchases as _sp
    d = _sp.get(conn, doc_id)
    if not d:
        raise ValueError("المستند غير موجود")
    ret = d["kind"] == "purchase_return"
    kind = "مرتجع مشتريات ضريبي" if ret else "فاتورة مشتريات ضريبية"
    sets, counts = {}, {}
    wt = 0.0
    for li in d["lines"]:
        m = (li.get("model_no") or "").strip() or "— بلا موديل —"
        reg = float(li["registered_weight"] or 0)
        st = float(li.get("standing_weight") or 0) or reg
        wt += reg
        sets.setdefault(m, []).append((li["wo_no"] or "—", reg, st))
        counts[m] = counts.get(m, 0) + 1
    models = sorted(counts.items(), key=lambda x: mc.model_key(x[0]))
    n = len(d["lines"])
    head = _gallery_head(
        kind, f'رقم {en(d["doc_no"] or "—")} · {en(d["doc_date"])}'
              + (f' · فاتورة المورد {en(d["supplier_inv_no"])}'
                 if d.get("supplier_inv_no") else ""),
        [("المورد", d.get("supplier_name") or "—"),
         ("الوزن", f'{_gw(wt)} {_kunit()}'),
         ("الأجور", _w(d["wages"], 2)),
         ("الأطقم", f'{en(n)} طقم · {en(len(models))} موديل')])
    if not models:
        return head + ('<div style="text-align:center;padding:40px">'
                       'لا أصناف في هذا المستند</div>')
    return (head + f'<div class="gsec">{kind} {en(d["doc_no"] or "")} — '
            f'{en(n)} طقم · {_gw(wt)} {_kunit()} · أجور '
            f'{_w(d["wages"], 2)}</div>'
            + _gallery(models, sets=sets, per_page=per_page,
                       with_bg=with_bg, min_count=min_count))


# ══ 5.12.81: الصور المُدخلة لأسطر المبيعات والمشتريات الضريبية ══
# لا تُطبع في الفاتورة — تُرى من كشف الحساب «🖼 عرض الصور»: الصورة التي
# أُدخلت مع السطر في الشاشة وحدها (لا صور الموديلات من الدليل).

def _entered_gallery(cards, per_page=None):
    """[(مسار الصورة، رقم الصنف، ما تحته)] ← شبكة صورٍ بقالب المعاينة."""
    per_page, cols, _r, cw, ch, s = photo_sheet_grid(per_page or 6, 28.0)
    img_h = max(16.0, min(cw * 0.85, ch * 0.62))
    out = ("<style>"
           f" table.gal td.g {{ width: {100.0 / cols:.2f}%; }}"
           f" .gimg {{ height: {img_h:.1f}mm; }}"
           f" .gimg img {{ max-height: {img_h:.1f}mm; }}"
           f" .gcount {{ font-size: {13 * s:.1f}pt; }}"
           f" .gname {{ font-size: {10 * s:.1f}pt; }}"
           " </style>")
    tds = []
    for path, no, sub in cards:
        uri = _img_uri(str(path), cw)
        img = (f'<img src="{uri}" />' if uri
               else '<span class="gnone">تعذّر فتح الصورة</span>')
        tds.append(f'<td class="g"><div class="gimg">{img}</div>'
                   f'<div class="gcount">{en(no)}</div>'
                   f'<div class="gname">{sub}</div></td>')
    for pg in range(0, len(tds), per_page):
        chunk = tds[pg:pg + per_page]
        while len(chunk) % cols:
            chunk.append('<td style="border:none"></td>')
        rows = "".join("<tr>" + "".join(chunk[i:i + cols]) + "</tr>"
                       for i in range(0, len(chunk), cols))
        brk = ' style="page-break-before:always"' if pg else ""
        out += (f'<table class="gal" cellspacing="0" cellpadding="0"{brk}>'
                f'{rows}</table>')
    return out


def _entered_card_sub(line_no, reg, k):
    from services import karat_view as _kv
    return (f'السطر {en(line_no)} · {_w(_kv.g(reg, k), 2)} {_kunit()}'
            f' · عيار {en(k)}')


def tax_invoice_line_photos(conn, invoice_id):
    """[(مسار، رقم الصنف، ما تحته)] للأسطر التي أُدخلت لها صورة."""
    from models import line_photos as _lp
    from models import tax_free as _tf
    r = conn.execute("SELECT * FROM invoices WHERE id=?",
                     (invoice_id,)).fetchone()
    if not r:
        raise ValueError("الفاتورة غير موجودة")
    out = []
    if "free_lines" in r.keys() and r["free_lines"]:
        for ln in _tf.lines_of(conn, invoice_id):
            p = _lp.tax_line_photo(conn, invoice_id, ln["line_no"])
            if p is not None:
                k = int(ln["karat"] or 0) or int(_kactive())
                out.append((p, ln["wo_no"] or "—", _entered_card_sub(
                    ln["line_no"], float(ln["weight"] or 0), k)))
        return out
    for n, it in enumerate(conn.execute(
            "SELECT it.*, w.work_order_no FROM invoice_items it"
            " LEFT JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE it.invoice_id=? ORDER BY it.id", (invoice_id,)), 1):
        p = _lp.tax_line_photo(conn, invoice_id, n, it["work_order_id"])
        if p is not None:
            k = int(it["karat"] or 0) or int(_kactive())
            out.append((p, shown_no(it["work_order_no"] or "—"),
                        _entered_card_sub(n, float(
                            it["registered_weight"] or 0), k)))
    return out


def set_purchase_line_photos(conn, doc_id):
    from models import line_photos as _lp
    from models import set_purchases as _sp
    d = _sp.get(conn, doc_id)
    if not d:
        raise ValueError("المستند غير موجود")
    out = []
    for li in d["lines"]:
        p = _lp.set_purchase_photo(conn, doc_id, li["line_no"])
        if p is not None:
            k = int(li["karat"] or 0) or int(_kactive())
            out.append((p, li["wo_no"] or "—", _entered_card_sub(
                li["line_no"], float(li["registered_weight"] or 0), k)))
    return out


def _entered_sheet(kind, sub, info, cards, per_page):
    head = _gallery_head(kind, sub, info)
    if not cards:
        return head + ('<div style="text-align:center;padding:40px">'
                       'لا صور مُدخلة لأسطر هذا المستند</div>')
    return head + _entered_gallery(cards, per_page)


def _tpl_tax_line_photos(conn, invoice_id=0, per_page=None, with_bg=False,
                         min_count=1):
    """صور أسطر فاتورةٍ ضريبية كما أُدخلت (5.12.81)."""
    cards = tax_invoice_line_photos(conn, invoice_id)
    inv = dict(conn.execute(
        "SELECT i.*, e.name ename FROM invoices i LEFT JOIN entities e"
        " ON e.id=i.customer_id WHERE i.id=?", (invoice_id,)).fetchone())
    sub = inv.get("tax_subtype") or ""
    kind = ("إشعار دائن — مرتجع" if inv["kind"] == "sale_return" else
            "فاتورة ضريبية مبسطة" if sub == "simplified" else
            "فاتورة ضريبية")
    buyer = (inv.get("buyer_name") or "").strip() or inv["ename"] or "—"
    return _entered_sheet(
        f"صور {kind}",
        f'رقم {en(inv["invoice_no"] or "—")} · {en(inv["invoice_date"])}',
        [("العميل", buyer), ("صور مُدخلة", en(len(cards)))], cards,
        per_page)


def _tpl_set_purchase_line_photos(conn, doc_id=0, per_page=None,
                                  with_bg=False, min_count=1):
    """صور أسطر فاتورة مشتريات ضريبية كما أُدخلت (5.12.81)."""
    from models import set_purchases as _sp
    cards = set_purchase_line_photos(conn, doc_id)
    d = _sp.get(conn, doc_id)
    kind = ("مرتجع مشتريات ضريبي" if d["kind"] == "purchase_return"
            else "فاتورة مشتريات ضريبية")
    return _entered_sheet(
        f"صور {kind}",
        f'رقم {en(d["doc_no"] or "—")} · {en(d["doc_date"])}'
        + (f' · فاتورة المورد {en(d["supplier_inv_no"])}'
           if d.get("supplier_inv_no") else ""),
        [("المورد", d.get("supplier_name") or "—"),
         ("صور مُدخلة", en(len(cards)))], cards, per_page)


def _tpl_invoices_models_combined(conn, _id=0, invoice_ids=None,
                                  per_page=None, with_bg=False, min_count=1):
    """معاينة مجمّعة بصور الموديلات (5.3.1): الفواتير المختارة من الكشف —
    المبيعات قسمٌ والمرتجع قسم، وكلٌّ بصوره وعدد أطقمه."""
    ids = [int(x) for x in (invoice_ids or []) if x]
    if not ids:
        raise ValueError("لم تُختر فواتير")
    q = ",".join("?" * len(ids))
    invs = [dict(r) for r in conn.execute(
        "SELECT i.id, i.kind, i.invoice_no, i.invoice_date,"
        " COALESCE(e.name,'—') name FROM invoices i"
        " LEFT JOIN entities e ON e.id=i.customer_id"
        f" WHERE i.id IN ({q}) AND i.is_deleted=0"
        " ORDER BY i.invoice_date, i.id", ids)]
    if not invs:
        raise ValueError("الفواتير غير موجودة")
    parties = sorted({r["name"] for r in invs})
    n, wt, wg = _invoice_totals(conn, [r["id"] for r in invs])
    dates = sorted(r["invoice_date"] for r in invs)
    span = (en(dates[0]) if dates[0] == dates[-1]
            else f"{en(dates[0])} ← {en(dates[-1])}")
    nums = "، ".join(en(r["invoice_no"] or "—") for r in invs)
    head = _gallery_head(
        _kinds_title(r["kind"] for r in invs),
        f"{len(invs)} فاتورة ({nums}) · {span}",
        [("العميل", "، ".join(parties)),
         ("الوزن", f'{_gw(wt)} {_kunit()}'),
         ("الأجور", _w(wg, 2)),
         ("الأطقم", en(n))])
    body = ""
    for kind, label in (("sale", "فاتورة مبيعات"),
                        ("sale_return", "فاتورة مرتجع")):
        part = [r["id"] for r in invs if r["kind"] == kind]
        if not part:
            continue
        pn, pw, pg = _invoice_totals(conn, part)
        models = _invoice_model_groups(conn, part)
        body += (f'<div class="gsec">{label} — {en(pn)} طقم · '
                 f'{_gw(pw)} {_kunit()} · أجور {_w(pg, 2)}</div>'
                 + (_gallery(models, sets=_invoice_model_sets(conn, part),
                             per_page=per_page, with_bg=with_bg,
                             min_count=min_count,
                             wlabel=_invoice_wlabel(conn, "sale"))
                    if models else
                    '<div style="text-align:center;padding:12px">—</div>'))
    return head + body


def _tpl_italian(conn, _id=0, date_from=None, date_to=None, **_kw):
    """كشف «ايطالي / نواعم» (0010 · 00010) — كما تعرضه نافذته (5.1.9)."""
    from models import italian
    today = _qd(QtCore.QDate.currentDate())
    st = italian.statement(conn, date_from, date_to)
    rows = ""
    if st["date_from"]:
        rows += "<tr>" + cells(
            "<td></td>", '<td class="r"><b>رصيد أول الفترة</b></td>',
            "<td></td>", "<td></td>", "<td></td>", "<td></td>", "<td></td>",
            f'<td><b>{_gw(st["opening"])}</b></td>') + "</tr>"
    for r in st["rows"]:
        rows += "<tr>" + cells(
            f'<td>{en(r["date"]) or "—"}</td>',
            f'<td class="r">{r["label"]}</td>',
            f'<td class="r">{en(r["doc"]) or "—"}</td>',
            f'<td>{en(r["no"]) or "—"}</td>',
            f'<td class="r">{r["party"]}</td>',
            f'<td>{_gw(r["debit"]) if r["debit"] else "—"}</td>',
            f'<td>{_gw(r["credit"]) if r["credit"] else "—"}</td>',
            f'<td>{_gw(r["balance"])}</td>') + "</tr>"
    if not st["rows"]:
        rows += f'<tr><td {TD} colspan="8">لا حركة في الفترة</td></tr>'
    head = cells(thw("التاريخ", 10), thw("العملية", 10), thw("المستند", 13),
                 thw("الرقم", 7), thw("من / إلى", 24),
                 thw(f"مدين — وارد ({_kunit()})", 12),
                 thw(f"دائن — صادر ({_kunit()})", 12),
                 thw(f"الرصيد ({_kunit()})", 12))
    foot = cells(thw("الإجمالي"), thw(""), thw(""), thw(""), thw(""),
                 thw(_gw(st["debit"])), thw(_gw(st["credit"])),
                 thw(_gw(st["closing"])))
    table = f"{TBL}<tr>{head}</tr>{rows}<tr>{foot}</tr></table>"
    per = " · ".join(f"{c['no']}: {_gw(c['balance'])}" for c in st["cards"])
    span = (f' &nbsp;·&nbsp; الفترة: <b>{en(st["date_from"] or "البداية")}</b>'
            f' إلى <b>{en(st["date_to"] or "الآن")}</b>'
            if st["date_from"] or st["date_to"] else "")
    note = (f'<div {WIDE}>الرقمان التجميعيان 0010 و00010 — الوارد مدين'
            f' والصادر دائن. الرصيد الحالي: {per or "—"}{span}</div>')
    return (_header("كشف ايطالي / نواعم", "—", today, show_meta=False)
            + note + table)


# صفُّ اسم الحساب فوق عياراته أو أرقامه، وإجماليُّه بجواره
_ACC_SUM = 'style="background:#F1E9D5; font-weight:bold;"'
_ACC_ROW = ('class="r" style="background:#F1E9D5; font-weight:bold;'
            ' text-align:right;"')


def _tpl_dash_panel(conn, _id=0, title="", kind="accounts", codes=None,
                    ratios=None, date_from=None, date_to=None,
                    search="", unit=None, mode="detail", hidden=None,
                    only=None):
    """قالب لوحة التحكم — مطابق لما يظهر على الشاشة."""
    from models import dash_panels as dp
    from services import karat_view
    today = _qd(QtCore.QDate.currentDate())

    if kind == "scrap":
        # 5.12.129: كل حسابٍ باسمه وتحته عياراته — كالشاشة
        groups = dp.karat_groups(conn, codes, hidden, only)
        many = len(groups) > 1
        body = ""
        for g in groups:
            nm = f"{en(g['code'])} — {g['name']}"
            body += "<tr>" + (cells(
                f'<td {_ACC_ROW}>{nm}</td>',
                f'<td {_ACC_SUM}>{_w(g["actual"])}</td>',
                f'<td {_ACC_SUM}>{_gw(g["eq18"])}</td>') if many else
                f'<td colspan="3" {_ACC_ROW}>{nm}</td>') + "</tr>"
            body += "".join(
                "<tr>" + cells(f'<td class="r">عيار {en(r["karat"])}</td>',
                               f'<td>{_w(r["actual"])}</td>',
                               f'<td>{_gw(r["eq18"])}</td>') + "</tr>"
                for r in g["rows"])
        ta = round(sum(g["actual"] for g in groups), 3)
        te = round(sum(g["eq18"] for g in groups), 3)
        head = cells(thw("العيار", 34), thw("الوزن الفعلي (جم)", 33),
                     thw(f"المكافئ ({_kunit()})", 33))
        foot = cells(thw("إجمالي الحسابات" if many else "الإجمالي"),
                     thw(_w(ta)), thw(_gw(te)))
        table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
        note = (f'<div {WIDE}>الوزن الفعلي لكل عيار، والرصيد المحاسبي '
                f'بمكافئه.</div>')
        return (_header(f"لوحة التحكم — {title}", "—", today,
                        show_meta=False) + note + table)

    if kind == "stock":
        groups = dp.stock_groups(conn, search or "", only)
        rows = [r for g in groups for r in g["rows"]]
        t = dp.stock_totals(rows)
        t["count"] = len({r["id"] for r in rows})

        def _acc_line(g):
            w = g["totals"]
            return "<tr>" + cells(
                f'<td colspan="2" {_ACC_ROW}>{en(g["code"])} — {g["name"]}'
                f'  ·  {en(w["count"])} باركود</td>',
                *(f'<td {_ACC_SUM}>{_gw(w[k])}</td>' for k in (
                    "gold", "small", "big", "after", "reg",
                    "standing"))) + "</tr>"
        body = "".join(_acc_line(g) + "".join(
            "<tr>" + cells(
                f'<td class="r">{en(r["wo"])}'
                + ("  (مجمّع)" if r["bulk"] else "") + "</td>",
                f'<td class="r">{r["model"]}</td>',
                f'<td>{_gw(r["gold"])}</td>', f'<td>{_gw(r["small"])}</td>',
                f'<td>{_gw(r["big"])}</td>', f'<td>{_gw(r["after"])}</td>',
                f'<td>{_gw(r["reg"])}</td>',
                f'<td>{_gw(r["standing"])}</td>') + "</tr>"
            for r in g["rows"]) for g in groups)
        if not body:
            body = f'<tr><td {TD} colspan="8">لا أطقم متاحة للبيع</td></tr>'
        u = karat_view.unit()
        head = cells(thw("الباركود", 14), thw("الموديل", 16),
                     thw(f"الذهب ({u})", 11), thw(f"الفصوص ({u})", 10),
                     thw(f"الأحجار ({u})", 10),
                     thw(f"بعد الخصم ({u})", 11),
                     thw(f"الوزن المقيد ({u})", 14),
                     thw(f"الذهب القائم ({u})", 14))
        foot = cells(thw(f"الإجمالي — {en(t['count'])} طقم"),
                     thw(f"{en(t['models'])} موديل"),
                     thw(_gw(t["gold"])), thw(_gw(t["small"])),
                     thw(_gw(t["big"])), thw(_gw(t["after"])),
                     thw(_gw(t["reg"])), thw(_gw(t["standing"])))
        table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
        note = (f'<div {WIDE}>المتاح للبيع الآن — ما لم يخرج بفاتورة. '
                f'الوزن المقيد هو الأثر المالي والمخزني، والذهب القائم '
                f'للإحصاء وحده.'
                + (f' &nbsp;·&nbsp; بحث: <b>{en(search)}</b>'
                   if search else "") + '</div>')
        return (_header(f"لوحة التحكم — {title}", "—", today,
                        show_meta=False) + note + table)

    # ══ الطباعة تُفصّل أكثر من الشاشة ══
    # الشاشة تعرض الرصيد وحده (نظرة سريعة)، والورقة تُفصّل المدين
    # والدائن معه — فالورقة مستند مراجعة يُدقّق عليه، ورؤية حجم
    # الحركة فيه ضرورية لا مجرد محصّلتها.
    rows = dp.account_rows(conn, list(codes or []), date_from, date_to)
    # 4.91: «الأرباح والخسائر» بمنظور الربح كالشاشة — الرصيد معكوس
    # (الربح موجب والخسارة سالبة)؛ المدين والدائن كما هما
    pnl = dp.is_pnl({"title": title, "kind": kind})
    if pnl:
        rows = dp.profit_view(rows)
    t = dp.totals(rows)

    def _nm(r):
        return (r["name"] if r.get("virtual")
                else str(r["code"]) + " — " + r["name"])
    if mode == "summary":
        # 5.11.18: «تقرير» — الرصيد وحده (كالشاشة): نظرةٌ مباشرة بلا تفصيل
        u = karat_view.unit()
        body = "".join(
            "<tr>" + cells(f'<td class="r">{_nm(r)}</td>',
                           f'<td><b>{_gw(r["gold_balance"])}</b></td>',
                           f'<td><b>{_w(r["cash_balance"], 2)}</b></td>')
            + "</tr>" for r in rows)
        if not body:
            body = (f'<tr><td {TD} colspan="3">لا توجد حسابات في هذه '
                    f'اللوحة</td></tr>')
        head = cells(thw("الاسم", 50), thw(f"رصيد الذهب ({u})", 25),
                     thw("الرصيد النقدي (ريال)", 25))
        foot = cells(thw("الإجمالي"), thw(_gw(t["gold_balance"])),
                     thw(_w(t["cash_balance"], 2)))
    else:
        body = "".join(
            "<tr>" + cells(
                f'<td class="r">{_nm(r)}</td>',
                f'<td>{_gw(r["gold_debit"])}</td>',
                f'<td>{_gw(r["gold_credit"])}</td>',
                f'<td>{_gw(r["gold_balance"])}</td>',
                f'<td>{_w(r["cash_debit"], 2)}</td>',
                f'<td>{_w(r["cash_credit"], 2)}</td>',
                f'<td>{_w(r["cash_balance"], 2)}</td>') + "</tr>"
            for r in rows)
        if not body:
            body = (f'<tr><td {TD} colspan="7">لا توجد حسابات في هذه '
                    f'اللوحة</td></tr>')
        head = cells(thw("الاسم", 25), thw("مدين ذهب", 12),
                     thw("دائن ذهب", 12), thw("رصيد ذهب", 13),
                     thw("مدين نقد", 12), thw("دائن نقد", 12),
                     thw("رصيد نقد", 14))
        foot = cells(thw("الإجمالي"), thw(_gw(t["gold_debit"])),
                     thw(_gw(t["gold_credit"])), thw(_gw(t["gold_balance"])),
                     thw(_w(t["cash_debit"], 2)),
                     thw(_w(t["cash_credit"], 2)),
                     thw(_w(t["cash_balance"], 2)))
    table = f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"

    # أشرطة النسب أسفل الجدول — كما تظهر على الشاشة
    bars = dp.ratio_bars(rows, ratios or [], unit)
    extra = ""
    if bars:
        items = ""
        for b in bars:
            pct = "—" if b["pct"] is None else _nf.f2(b["pct"]) + "%"
            mode = ("عكسية" if b.get("mode") == "inverse" else "مباشرة")
            _v = _gw if b.get("dim") == "gold" else (lambda v: _w(v, 2))
            detail = "{} · {} {} ÷ {} {}".format(
                mode, b["second_name"], _v(b["second_value"]),
                b["first_name"], _v(b["first_value"]))
            c1 = '<td class="r"><b>' + str(b["title"]) + "</b></td>"
            c2 = "<td><b>" + pct + "</b></td>"
            c3 = '<td class="r">' + detail + "</td>"
            items += "<tr>" + cells(c1, c2, c3) + "</tr>"
        rhead = cells(thw("النسبة", 30), thw("القيمة", 18),
                      thw("التفصيل", 52))
        extra = ('<table class="items totals" width="100%" cellspacing="0"'
                 ' cellpadding="6" style="margin-top:8px">'
                 + "<tr>" + rhead + "</tr>" + items + "</table>")
    span = ""
    if date_from or date_to:
        span = (f'<div {WIDE}>الفترة: <b>{en(date_from or "البداية")}</b>'
                f' إلى <b>{en(date_to or "الآن")}</b>'
                + (" &nbsp;·&nbsp; الرصيد: الموجب ربح والسالب خسارة"
                   if pnl else "") + '</div>')
    elif pnl:
        span = f'<div {WIDE}>الرصيد: الموجب ربح والسالب خسارة</div>'
    return (_header(f"لوحة التحكم — {title}", "—", today,
                    show_meta=False) + span + table + extra)


def _slim_title(title, date):
    """سطرُ عنوانٍ رفيع لقوالب دليل الموديلات — بلا ترويسة المصنع وشعاره.

    ورقة الموديلات للصور والأرقام: الترويسة الكاملة كانت تأكل ربع
    الصفحة الأولى. سطرٌ واحد يكفي ليُعرف ما في الورقة وتاريخها، ويرتفع
    ما تحته ليأخذ المساحة.
    """
    return (
        '<table width="100%" cellspacing="0" cellpadding="2" style="'
        'border-bottom:1.5px solid #C9A227;margin-bottom:2mm"><tr>'
        f'<td style="text-align:right;font-size:12pt;font-weight:bold">'
        f'{title}</td><td style="text-align:left;font-size:9.5pt;'
        f'color:#6B5A2E">{en(date)}</td></tr></table>')


def photo_grid(n, width_mm=190.0, height_mm=258.0, caption_mm=14.0):
    """أنسب شبكةٍ لـ`n` صورة في صفحة: (أعمدة، صفوف، عرض الخلية، ارتفاعها).

    **الأنسب = أكبر صورة**: لكل عددِ أعمدةٍ ممكن تُحسب مساحة الصورة
    (الأصغر من عرض الخلية وارتفاعها بعد التعليق)، ويُختار ما يُكبّرها.
    فثمانٍ في صفحةٍ طولية تخرج ٢×٤ لا ٣×٣ بخانةٍ فارغة، واثنتا عشرة
    ٣×٤ — والصورة في كلٍّ بأكبر مقاسٍ يسمح به الورق.
    """
    n = max(1, int(n or 1))
    best = None
    for cols in range(1, n + 1):
        rows = -(-n // cols)
        cw, ch = width_mm / cols, height_mm / rows
        side = min(cw, ch - caption_mm)
        # التعادل يُحسم بالأقلّ فراغاً
        key = (round(side, 2), -(cols * rows - n))
        if best is None or key > best[0]:
            best = (key, cols, rows, cw, ch)
    _, cols, rows, cw, ch = best
    return cols, rows, cw, ch


def _tpl_model_photos(conn, _id=0, min_count=3, mode="all", sort="az",
                      per_page=4, with_bg=False, only=None, stones=False,
                      date_from=None, date_to=None, nostones=False):
    """ورقة صور الموديلات — بالعدد الذي يختاره المستخدم في كل صفحة.

    تُطبع صور الموديلات التي بلغ عددها الحدّ المطلوب، و**عدد الصور في
    الصفحة يختاره المستخدم** (٤ افتراضاً): فتُحسب له أنسب شبكةٍ تملأ
    صفحة A4 (`photo_grid`) وتُصغَّر الصور معها بتناسبها — ثمانٍ في
    الصفحة تخرج ٢×٤ بصورٍ كبيرةٍ واضحة لا مضغوطة.

    وتحت كل صورة: اسم الموديل، وكم منه **بالخزنة**، وكم **عند المناديب**.
    """
    from models import models_catalog as mc

    _st_rng = {}
    _title = "صور الموديلات"
    dated = bool(date_from or date_to)
    if dated:
        # 5.12.77: الوارد بتاريخ — بقالب صور الدليل نفسه، من قطع الوارد:
        # كم منها بالخزنة الآن وكم عند المناديب، وأصغر وزنٍ وأكبره بينها
        d1 = str(date_from or date_to)
        d2 = str(date_to or date_from)
        res = mc.received(conn, d1, d2)
        _keep = None if only is None else {str(x) for x in only}
        models = []
        for m in res["models"]:
            if _keep is not None and str(m["model"]) not in _keep:
                continue
            its = m["items"]
            if stones and not mc.all_stones(its):
                continue
            if nostones and not mc.no_stones(its):
                continue
            ins = [i for i in its if i["safe"]]
            outs = [i for i in its if not i["safe"]]
            regs = [i["reg"] for i in (ins if mode == "in_stock" else
                                       outs if mode == "sold" else its)]
            if regs:
                _st_rng[str(m["model"])] = (min(regs), max(regs))
            models.append({"model": m["model"], "in_count": len(ins),
                           "out_count": len(outs), "count": len(its)})
        _title = ("صور الوارد " + en(d1) if d1 == d2 else
                  "صور الوارد " + en(min(d1, d2)) + " ← " + en(max(d1, d2)))
    else:
        models = mc.list_models(conn)
    if only is not None and not dated:   # 5.0.1: ما أبقاه بحث الشاشة وحده
        _keep = {str(x) for x in only}
        models = [m for m in models if str(m["model"]) in _keep]
    # 5.12.77: «بدون أحجار» — الموديل الذي في أي طقمٍ منه أحجار يُستبعد
    if nostones and not dated:
        models = [m for m in models if not m.get("any_stones")]
    # 5.12.42: «💎 أحجار فقط» — الأطقم التي فيها أحجار وأحجار بعد الخصم وحدها:
    # تُعدّ وتُوزن هي فقط، والموديل الذي ليس فيه طقمٌ منها لا يظهر
    if stones and not dated:
        cat = mc.full_catalog(conn)
        kept = []
        for m in models:
            c = (cat.get(m["model"]) or cat.get(str(m["model"]).strip())
                 or {"sold": [], "in_stock": []})
            # 5.12.43: الموديل كلّه أحجار — طقمٌ واحد بلا أحجار يُخرجه
            if not mc.all_stones(c["in_stock"] + c["sold"]):
                continue
            ins = [i for i in c["in_stock"] if i.get("stones")]
            outs = [i for i in c["sold"] if i.get("stones")]
            m = dict(m, in_count=len(ins), out_count=len(outs),
                     count=len(ins) + len(outs))
            regs = [i["reg"] for i in (ins if mode == "in_stock" else
                                       outs if mode == "sold" else ins + outs)]
            if regs:
                _st_rng[str(m["model"])] = (min(regs), max(regs))
            if m["count"]:
                kept.append(m)
        models = kept
    if mode == "in_stock":
        models = [m for m in models if m["in_count"]]
    elif mode == "sold":
        models = [m for m in models if m["out_count"]]

    def _n(m):
        return (m["in_count"] if mode == "in_stock"
                else m["out_count"] if mode == "sold" else m["count"])

    # الحدّ الأدنى للعدد + وجود صورة
    picked = []
    for m in models:
        if _n(m) < int(min_count or 0):
            continue
        # 4.62: بلا خلفية (الافتراض) أو بخلفيتها الأصلية — يختارها المستخدم
        p_img = mc.image_for(m["model"], with_bg)
        if p_img is None:
            continue
        picked.append((m, p_img, _n(m)))

    # **ورقة الصور بأسماء الموديلات دائماً**: A1 ← A2 ← A3 ← B1 — ترتيبٌ
    # طبيعي تُقرأ فيه الأرقام أرقاماً (فلا يسبق A10 الموديلَ A2). من
    # يقلّب الورقة يبحث عن موديلٍ باسمه، لا بعدد قطعه.
    picked.sort(key=lambda x: mc.model_key(x[0]["model"]))

    today = _qd(QtCore.QDate.currentDate())
    if not picked:
        body = ('<div style="text-align:center;padding:40px">'
                'لا توجد موديلات بصور تبلغ الحدّ المطلوب '
                f'({en(min_count)} قطع فأكثر)</div>')
        return _slim_title(_title, today) + body

    per_page = max(1, min(int(per_page or 4), 60))
    cols, rows, cw, ch = photo_grid(per_page)
    # الخط يصغر مع الخلية فلا يزاحم الصورة — ولا ينزل عن المقروء
    fs = max(8.5, min(13.0, cw / 6.0))
    cap_mm = max(10.0, fs * 1.1)
    img_h = max(15.0, ch - cap_mm - 4)

    # 5.3.3: بجانب اسم الموديل أصغر وزنٍ وأكبر وزنٍ بين أطقمه
    try:
        _rng = (_st_rng if (stones or dated)
                else mc.weight_range(conn, mode))
    except Exception:
        _rng = {}

    def _range(model):
        lo_hi = _rng.get(str(model))
        if not lo_hi:
            return ""
        lo, hi = lo_hi
        if abs(hi - lo) < 0.005:
            return (' <span class="wr">(' + _gw(lo) + ')</span>')
        return (' <span class="wr">(' + _gw(lo) + ' — ' + _gw(hi)
                + ')</span>')

    cells_html = []
    for m, p_img, n in picked:
        uri = _img_uri(p_img, cw)
        if not uri:
            continue
        cells_html.append(
            '<td class="ph">'
            '<div class="phbox"><img src="' + uri + '" /></div>'
            '<div class="phcap"><b class="mn">' + str(m["model"])
            + '</b>' + _range(m["model"]) + '<br/>'
            'بالخزنة: <b>' + en(m["in_count"]) + '</b>'
            ' &nbsp;·&nbsp; عند المناديب: <b>' + en(m["out_count"])
            + '</b></div></td>')

    pages = ""
    total_pages = (len(cells_html) + per_page - 1) // per_page
    for pg in range(total_pages):
        chunk = cells_html[pg * per_page:(pg + 1) * per_page]
        while len(chunk) < rows * cols:
            chunk.append('<td class="ph"></td>')
        brk = ' style="page-break-before:always"' if pg else ""
        trs = "".join(
            "<tr>" + "".join(chunk[r * cols:(r + 1) * cols]) + "</tr>"
            for r in range(rows)
            if any("phbox" in c for c in chunk[r * cols:(r + 1) * cols])
            or r == 0)
        pages += (
            '<table class="photos" width="100%" cellspacing="0"'
            ' cellpadding="0"' + brk + ">" + trs + "</table>")

    css = f"""
    <style>
      table.photos {{ table-layout: fixed; width: 100%; }}
      table.photos td.ph {{
        width: {_nf.f2(100.0 / cols, sep=False)}%; height: {ch:.1f}mm; vertical-align: top;
        padding: 1.5mm; text-align: center;
      }}
      .phbox {{
        height: {img_h:.1f}mm; border: none;
        display: flex; align-items: center; justify-content: center;
        background: transparent; overflow: hidden;
      }}
      .phbox img {{ max-width: 96%; max-height: {img_h - 2:.1f}mm;
                   object-fit: contain; }}
      .phcap {{
        margin-top: 1mm; font-size: {fs:.1f}pt; line-height: 1.25;
        color: #4A3A1E;
      }}
      .phcap b.mn {{ font-size: {fs * 1.12:.1f}pt; }}
      .phcap .wr {{ font-size: {fs * 0.95:.1f}pt; color: #7A5C1E;
                   white-space: nowrap; direction: ltr;
                   unicode-bidi: embed; }}
    </style>
    """
    meta = ('<div ' + WIDE + '>الحدّ الأدنى للعدد: <b>'
            + en(min_count) + '</b> &nbsp;·&nbsp; صور في الصفحة: <b>'
            + en(per_page) + '</b> (' + en(cols) + '×' + en(rows)
            + ') &nbsp;·&nbsp; موديلات مطبوعة: <b>'
            + en(len(cells_html)) + '</b> &nbsp;·&nbsp; الصفحات: <b>'
            + en(total_pages) + "</b> &nbsp;·&nbsp; بجانب اسم الموديل:"
            " (أصغر وزن — أكبر وزن) بين أطقمه</div>")
    return (_slim_title(_title, today)
            + css + meta + pages)


def _tpl_model_order(conn, order_id=0, per_page=4, show_stock=False,
                     with_bg=False):
    """طلب العميل بصور موديلاته (4.59).

    في رأس **كل صفحة** اسم العميل ورقم الطلب — فالورقة الثالثة إن
    انفصلت عن الأولى بقيت تقول لمن هي. وتحت كل صورة اسم الموديل
    و**العدد المطلوب** بخطٍّ بارز. وعدد الصور في الصفحة يختاره
    المستخدم (`photo_grid`) كطباعة صور الدليل.

    `show_stock`: ورقة الورشة — يُضاف تحت كل صورة ما بالخزنة منه وما
    يلزم تصنيعه، وجدولٌ خلاصةٌ في آخرها. ورقة العميل تُطبع بدونها.
    """
    from html import escape as _x

    from models import model_orders as mo
    from models import models_catalog as mc
    o = mo.get_order(conn, int(order_id or 0))
    if not o:
        raise ValueError("الطلب غير موجود")
    per_page = max(1, min(int(per_page or 4), 60))
    cols, rows, cw, ch = photo_grid(per_page, height_mm=240.0)
    fs = max(8.5, min(13.0, cw / 6.0))
    # 5.12.45: تحت كل موديل أرقام باركوده بالخزنة — بعدد المطلوب منه
    cap_mm = max(12.0, fs * 1.5) + (4.0 if show_stock else 0.0) + 5.0
    img_h = max(15.0, ch - cap_mm - 4)
    try:
        _cat = mc.full_catalog(conn)
    except Exception:
        _cat = {}

    def _wos(model, qty):
        c = _cat.get(model) or _cat.get(str(model).strip()) or {}
        items = list(c.get("in_stock") or [])[:max(0, int(qty or 0))]
        if not items:
            return ('<br/><span class="wo">أرقام الباركود: لا يوجد بالخزنة'
                    '</span>')
        return ('<br/><span class="wo">أرقام الباركود: '
                + " · ".join(f'<b>{_x(str(i["wo"]))}</b>' for i in items)
                + '</span>')

    boxes = []
    for ln in o["lines"]:
        p_img = mc.image_for(ln["model"], with_bg)
        uri = _img_uri(p_img) if p_img else ""
        img = (f'<img src="{uri}" />' if uri
               else '<span class="noimg">لا صورة لهذا الموديل</span>')
        stock = ""
        if show_stock:
            stock = (f'<br/><span class="st">بالخزنة {en(ln["in_count"])}'
                     + (f' · للتصنيع <b>{en(ln["short"])}</b>'
                        if ln["short"] else " · متوفّر ✔") + "</span>")
        note = (f'<br/><span class="nt">{_x(ln["note"])}</span>'
                if ln.get("note") else "")
        boxes.append(
            '<td class="ph"><div class="phbox">' + img + '</div>'
            '<div class="phcap"><b class="mn">' + _x(str(ln["model"]))
            + '</b> &nbsp;—&nbsp; العدد: <b class="q">'
            + en(ln["qty"]) + '</b>' + _wos(ln["model"], ln["qty"])
            + stock + note + '</div></td>')

    total_pages = max(1, (len(boxes) + per_page - 1) // per_page)
    head_txt = (f'طلب <b>{en(o["order_no"])}</b> &nbsp;·&nbsp; العميل: '
                f'<b class="cust">{_x(o["customer_name"])}</b> &nbsp;·&nbsp; '
                f'{en(o["order_date"])}')
    pages = ""
    for pg in range(total_pages):
        chunk = boxes[pg * per_page:(pg + 1) * per_page]
        while len(chunk) < rows * cols:
            chunk.append('<td class="ph"></td>')
        brk = ' style="page-break-before:always"' if pg else ""
        trs = "".join(
            "<tr>" + "".join(chunk[r * cols:(r + 1) * cols]) + "</tr>"
            for r in range(rows)
            if any("phbox" in c for c in chunk[r * cols:(r + 1) * cols])
            or r == 0)
        pages += (f'<div class="ordhead"{brk}>{head_txt}'
                  f'<span class="pg">صفحة {en(pg + 1)} من '
                  f'{en(total_pages)}</span></div>'
                  '<table class="photos" width="100%" cellspacing="0"'
                  ' cellpadding="0">' + trs + "</table>")

    summary = ""
    if show_stock:
        body_rows = "".join(
            "<tr>" + cells(
                tdw(_x(ln["model"]), align="right"), tdw(en(ln["qty"])),
                tdw(en(ln["in_count"])),
                tdw(en(ln["short"]) if ln["short"] else "✔"),
                tdw(_x(ln.get("note") or ""), align="right")) + "</tr>"
            for ln in o["lines"])
        summary = (
            '<div class="party" style="page-break-before:always">'
            'خلاصة الطلب للورشة</div>' + TBL + "<tr>"
            + cells(thw("الموديل"), thw("العدد"), thw("بالخزنة"),
                       thw("للتصنيع"), thw("ملاحظة")) + "</tr>"
            + body_rows + "<tr>" + cells(
                thw("الإجمالي"), thw(en(o["pieces"])), thw(""),
                thw(en(o["short"])), thw("")) + "</tr></table>")

    # العميل والرقم والتاريخ في رأس كل صفحة — وهنا ما سواها مرةً واحدة
    info_line = (
        f'<div {WIDE}>{en(o["models"])} موديل · <b>{en(o["pieces"])}</b>'
        ' قطعة'
        + (f' &nbsp;·&nbsp; موعد التسليم: <b>{en(o["due_date"])}</b>'
           if o.get("due_date") else "")
        + (f'<br/>ملاحظات: {_x(o["notes"])}' if o.get("notes") else "")
        + "</div>")
    css = f"""
    <style>
      .ordhead {{ border-bottom: 1.5px solid #E2CF95; padding: 1mm 0 1.2mm;
                  margin: 0 0 1.5mm; font-size: 10.5pt; }}
      .ordhead .cust {{ font-size: 12pt; }}
      .ordhead .pg {{ float: left; color: #776b5e; font-size: 9pt; }}
      table.photos {{ table-layout: fixed; width: 100%; }}
      table.photos td.ph {{
        width: {_nf.f2(100.0 / cols, sep=False)}%; height: {ch:.1f}mm; vertical-align: top;
        padding: 1.5mm; text-align: center;
      }}
      .phbox {{
        height: {img_h:.1f}mm; border: none;
        display: flex; align-items: center; justify-content: center;
        background: transparent; overflow: hidden;
      }}
      .phbox img {{ max-width: 96%; max-height: {img_h - 2:.1f}mm;
                   object-fit: contain; }}
      .phbox .noimg {{ color: #9a8f7c; font-size: 9pt; }}
      .phcap {{ margin-top: 1mm; font-size: {fs:.1f}pt; line-height: 1.3;
                color: #4A3A1E; }}
      .phcap b.mn {{ font-size: {fs * 1.12:.1f}pt; }}
      .phcap b.q {{ font-size: {fs * 1.3:.1f}pt; color: #8a6d1d; }}
      .phcap .st {{ font-size: {fs * 0.85:.1f}pt; color: #5a5040; }}
      .phcap .nt {{ font-size: {fs * 0.85:.1f}pt; color: #776b5e; }}
      .phcap .wo {{ font-size: {fs * 0.9:.1f}pt; color: #3a2f1a; }}
    </style>
    """
    today = _qd(QtCore.QDate.currentDate())
    return (_slim_title("طلب عميل" + (" — ورقة الورشة" if show_stock
                                      else ""), today)
            + css + info_line + pages + summary)


def _tpl_orders_production(conn, _id=0):
    """خلاصة التصنيع: ما تطلبه الطلبات المفتوحة كلها مجتمعةً (4.59)."""
    from html import escape as _x

    from models import model_orders as mo
    rows = mo.production(conn)
    today = _qd(QtCore.QDate.currentDate())
    if not rows:
        return (_slim_title("خلاصة التصنيع للطلبات المفتوحة", today)
                + '<div style="text-align:center;padding:40px">'
                  'لا طلبات مفتوحة</div>')
    body = "".join(
        "<tr>" + cells(
            tdw(_x(r["model"]), align="right"), tdw(en(r["qty"])),
            tdw(en(r["in_count"])),
            tdw(f'<b>{en(r["short"])}</b>' if r["short"] else "✔"),
            tdw(_x("، ".join(r["customers"])), align="right")) + "</tr>"
        for r in rows)
    tq = sum(r["qty"] for r in rows)
    ts = sum(r["short"] for r in rows)
    return (_slim_title("خلاصة التصنيع للطلبات المفتوحة", today)
            + f'<div {WIDE}>موديلات مطلوبة: <b>{en(len(rows))}</b> '
              f'&nbsp;·&nbsp; قطع مطلوبة: <b>{en(tq)}</b> &nbsp;·&nbsp; '
              f'يلزم تصنيعه: <b>{en(ts)}</b> قطعة — الأكثر نقصاً أولاً'
              '</div>'
            + TBL + "<tr>" + cells(
                thw("الموديل"), thw("المطلوب"), thw("بالخزنة"),
                thw("للتصنيع"), thw("العملاء")) + "</tr>" + body
            + "<tr>" + cells(thw("الإجمالي"), thw(en(tq)), thw(""),
                                thw(en(ts)), thw("")) + "</tr></table>")


# خريطة نوع المستند ← قالبه. تُبنى من الدوال الموجودة فعلاً،
# فلا تنكسر إن أُعيد ترتيب الملف.
def _tpl_aging(conn, _id=0, entity_type="customer", as_of=None, dim="both",
               only=None):
    """تقرير أعمار الديون — الأقدم أولاً وصف إجمالي بارز.

    `only` معرّفات جهات بعينها: الورقة تطابق ما رُشّح على الشاشة، فلا
    يُطبع تقريرٌ يخالف ما أمام المستخدم.
    """
    from models import aging
    from services import karat_view
    # 5.12.113: «الفئة» كما في الشاشة — كل الجهات أو نشاطٌ أو نوع، وكل جهةٍ
    # بنشاطها الذي عُرف من حركتها
    entity_type = entity_type or aging.ALL
    rows = aging.listing(conn, entity_type, as_of)
    owed = aging.owed_to_them(conn, entity_type)
    acts = not str(entity_type).startswith(aging.ACT)
    if only:
        chosen = set(only)
        rows = [r for r in rows if r["entity_id"] in chosen]
    t = aging.totals(rows)
    today = _qd(QtCore.QDate.currentDate())
    label = aging.category_label(conn, entity_type)
    u = karat_view.unit()

    show_cash = dim in ("both", "cash")
    show_gold = dim in ("both", "gold")

    # ══ رأسٌ من صفّين ══
    # صفّ علويٌّ يجمع أعمدة **الذهب** تحت عنوان واحد، وآخر يجمع
    # أعمدة **الأجور** — فالعين تعرف أيّ وحدةٍ تقرأ قبل أن تقرأ
    # الرقم. كان الرأس صفّاً واحداً يكرّر «ذهب» و«نقد» في كل عمود،
    # فتضيق الأعمدة ويطول العنوان ويصعب تتبّع الصف بالمسطرة.
    # والذهب أولاً: المصنع يزن قبل أن يحاسب.
    nb = len(aging.BUCKET_LABELS) + 1          # الفئات + عمود الإجمالي
    # **عمودا العمر ضيّقان**: «أحدث» و«أقدم دين» — والوحدة (يوم) في
    # سطر الشرح فوق الجدول. بالعنوان الطويل كان الجدول بالذهب والنقد
    # معاً أعرض من الورقة فيُقصّ عمود الإجمالي الأخير.
    top = ['<th class="r" rowspan="2" style="width:12%">الجهة</th>',
           *(['<th class="age" rowspan="2" style="width:8%">النشاط</th>']
             if acts else []),
           '<th class="age" rowspan="2" style="width:4.5%;'
           'white-space:nowrap">أحدث</th>',
           '<th class="age" rowspan="2" style="width:5%">أقدم دين</th>']
    sub = []
    if show_gold:
        top.append(thspan(f"الذهب ({u})", colspan=nb))
        sub += [thw(b) for b in aging.BUCKET_LABELS] + [thw("الإجمالي")]
    if show_cash:
        top.append(thspan("الأجور (ريال)", colspan=nb))
        sub += [thw(b) for b in aging.BUCKET_LABELS] + [thw("الإجمالي")]
    ncols = 3 + acts + (nb if show_gold else 0) + (nb if show_cash else 0)
    head_html = ("<tr>" + cells(*top) + "</tr>"
                 + ("<tr>" + cells(*sub) + "</tr>" if sub else ""))

    body = ""
    for r in rows:
        nd, od = aging.ages(r, dim)
        tds = [tdw(r["name"], align="right"),
               *([tdw(r["activity_label"], align="right")] if acts else []),
               tdw("—" if nd is None else en(str(nd))),
               tdw(en(str(od or "—")))]
        if show_gold:
            tds += [tdw(_gw(x) if x else "—") for x in r["gold_buckets"]]
            tds += [tdw(_gw(r["gold"]))]
        if show_cash:
            tds += [tdw(_w(x, 2) if x else "—") for x in r["cash_buckets"]]
            tds += [tdw(_w(r["cash"], 2))]
        body += "<tr>" + cells(*tds) + "</tr>"
    if not body:
        body = f'<tr><td {TD} colspan="{ncols}">لا توجد أرصدة قائمة</td></tr>'

    tot = [thw("الإجمالي"), *([thw("—")] if acts else []),
           thw("—"), thw("—")]
    if show_gold:
        tot += [thw(_gw(x)) for x in t["gold_buckets"]]
        tot += [thw(_gw(t["gold"]))]
    if show_cash:
        tot += [thw(_w(x, 2)) for x in t["cash_buckets"]]
        tot += [thw(_w(t["cash"], 2))]

    pct_rows = ""
    for i, lbl in enumerate(aging.BUCKET_LABELS):
        pct = en(f"{t['cash_pct'][i]:,.1f}%")
        pct_rows += "<tr>" + cells(
            thw(lbl), tdw(_w(t["cash_buckets"][i], 2)), tdw(pct)) + "</tr>"

    html = f'''
    {TBL}
      <tr><td {TH} width="25%">الفئة</td><td>{label}</td>
          <th>حتى تاريخ</th><td>{en(as_of or today)}</td></tr>
      <tr><th>عدد الجهات</th><td>{en(f"{t['count']:,}")}</td>
          <th>النطاق</th>
          <td>{("جهات مختارة: " + en(str(len(only)))) if only
               else "كل الجهات"}</td></tr>
      <tr><th>تاريخ الطباعة</th><td {TD} colspan="3">{en(today)}</td></tr>
    </table>

    <style>
      /* الخط كما هو في كل الأوراق — العرض يُكسب من عمودَي العمر وحدهما */
      table.agetbl {{ table-layout: fixed; width: 100%; }}
      table.agetbl th {{ white-space: normal; }}
      table.agetbl td {{ white-space: nowrap; }}
      table.agetbl td.r {{ white-space: normal; }}
      table.agetbl th.age {{ padding-left: 1px; padding-right: 1px; }}
    </style>
    <div class="note">«أحدث»: أقدم دينٍ في فئة «أقل من 30» (منذ كم يوماً
      بدأ الدين الجاري) · «أقدم دين»: أقدم دينٍ قائم — بالأيام.</div>
    <table class="items agetbl" width="100%" cellspacing="0" cellpadding="3">
      {head_html}
      {body}
      <tr>{cells(*tot)}</tr>
    </table>

    <br/>
    {TBL_PLAIN}<tr>
      <td width="50%" valign="top">
        {TBL}
          <tr>{cells(thw("الفئة العمرية"), thw("المبلغ (ريال)"),
                     thw("النسبة"))}</tr>
          {pct_rows}
        </table>
      </td>
      <td width="50%"></td>
    </tr></table>

    <div class="note">{"الأعمار لما علينا لهم: كل مشترياتٍ تفتح دفعة بتاريخها"
      " وكل سدادٍ منّا يُطفئ أقدم الدفعات. وما لنا عليهم لا يظهر في الفئات."
      if owed else "طريقة الاحتساب: الأقدم فالأقدم — كل مدين يفتح دفعة"
      " بتاريخها وكل دائن يُسدّد أقدم الدفعات المفتوحة. الرصيد الدائن (له"
      " علينا) لا عمر له فلا يظهر في الفئات."}</div>
    '''
    return (_header(f"أعمار الديون — {label}", "—", today, show_meta=False)
            + html + _footer(""))


def _tpl_day_close(conn, _id=0, date=None):
    """ورقة الإغلاق اليومي — حركة اليوم وأرصدته في صفحة واحدة."""
    from models import day_close
    from services import karat_view
    d = day_close.summary(conn, date)
    u = karat_view.unit()
    today = _qd(QtCore.QDate.currentDate())

    kinds = "".join(
        "<tr>" + cells(tdw(k["op"], align="right"),
                       tdw(en(f"{k['count']:,}")),
                       tdw(_gw(k["gold"])),
                       tdw(_w(k["cash"], 2))) + "</tr>"
        for k in d["kinds"])
    if not kinds:
        kinds = f'<tr><td {TD} colspan="4">لا حركة في هذا اليوم</td></tr>'

    # الأرقام بقيمتها المطلقة وحالتها في عمودها: إشارة السالب في نصٍّ
    # عربي تُطبع في آخر الرقم فتُقرأ خطأً.
    bal = "".join(
        "<tr>" + cells(
            tdw(b["name"], align="right"), tdw(en(b["code"])),
            tdw(_gw(abs(b["gold"])) if b["dim"] != "cash" else "—"),
            tdw(_w(abs(b["cash"]), 2) if b["dim"] != "gold" else "—"),
            tdw("مدين" if (b["gold"] > 0 or b["cash"] > 0)
                else ("دائن" if (b["gold"] < 0 or b["cash"] < 0)
                      else "متزن"))) + "</tr>"
        for b in d["balances"])

    docs = "".join(
        "<tr>" + cells(
            tdw(en((r["when"] or "")[11:16] or "—")),
            tdw(r["op"]), tdw(en(r["doc_no"] or "—")),
            tdw(r["accounts"], align="right"),
            tdw(_gw(r["gold"]) if r["gold"] else "—"),
            tdw(_w(r["cash"], 2) if r["cash"] else "—"),
            tdw(r["who"] or "—")) + "</tr>"
        for r in d["docs"])
    if not docs:
        docs = f'<tr><td {TD} colspan="7">لا مستندات</td></tr>'

    who = "   ·   ".join(f"{x['user']}: {x['count']}" for x in d["users"])

    html = f'''
    {TBL}
      <tr><td {TH} width="25%">اليوم</td><td>{en(d["date"])}</td>
          <th>عدد العمليات</th><td>{en(f"{d['count']:,}")}</td></tr>
      <tr><th>حركة الذهب</th><td>{_gw(d["gold_total"])} {u}</td>
          <th>حركة النقد</th><td>{_w(d["cash_total"], 2)} ريال</td></tr>
      <tr><th>داخل الصندوق</th><td>{_w(d["cash_in"], 2)}</td>
          <th>خارج الصندوق</th><td>{_w(d["cash_out"], 2)}
             (الصافي {_w(d["cash_net"], 2)})</td></tr>
      <tr><th>الإدخال</th><td {TD} colspan="3">{who or "—"}</td></tr>
    </table>

    <div class="party">حركة اليوم بأنواعها</div>
    {TBL}
      <tr>{cells(thw("نوع العملية"), thw("العدد"), thw(f"الذهب ({u})"),
                 thw("النقد (ريال)"))}</tr>
      {kinds}
    </table>

    <div class="party">الأرصدة الختامية بنهاية اليوم</div>
    {TBL}
      <tr>{cells(thw("الحساب"), thw("الكود"), thw(f"الذهب ({u})"),
                 thw("النقد (ريال)"), thw("الحالة"))}</tr>
      {bal}
    </table>

    <div class="party">مستندات اليوم</div>
    {TBL}
      <tr>{cells(thw("الوقت"), thw("العملية"), thw("رقم السند"),
                 thw("الحسابات"), thw(f"الذهب ({u})"), thw("النقد"),
                 thw("المستخدم"))}</tr>
      {docs}
    </table>

    <table class="sig" width="100%" cellspacing="0" cellpadding="6">
      <tr><td width="50%" align="center" style="text-align:center;">
            أمين الصندوق<br/>........................</td>
          <td width="50%" align="center" style="text-align:center;">
            المحاسب<br/>........................</td></tr>
    </table>
    '''
    return (_header("الإغلاق اليومي", d["date"], today, show_meta=False)
            + html)


MODEL_PROFIT_PER = 6             # صور الصفحة أول مرة
MODEL_PROFIT_MAX = 25            # وأكثر من ذلك لا تُرى الصورة

# --n صور الصفحة · --h ارتفاع صفوفها بالملم (طولي 234 · عرضي 149: ما يبقى من
# الورقة بعد العنوان والرؤوس والإجمالي) · --p عرض خانة الصورة ٪ — يتبع ارتفاعها
MODEL_PROFIT_CSS = """
<style>
  table.mprofit { table-layout: fixed;
    --r: calc(var(--h) / var(--n));
    --p: min(60, max(20, (var(--h) / var(--n) - 3) * .745)); }
  table.mprofit th { font-size: 11pt; white-space: normal;
                     padding: 5px 1px; }
  table.mprofit th:nth-child(1) { width: calc(var(--p) * 1%); }
  table.mprofit th:nth-child(2) { width: calc((100 - var(--p)) * .34%); }
  table.mprofit td { padding: 1mm; line-height: 1.15;
    font-size: min(16pt, max(9pt, calc(var(--r) * .42mm))); }
  table.mprofit tr.m td { height: calc(var(--r) * 1mm); }
  table.items.mprofit tr:not(.total) td { background: #FFFFFF; }
  table.mprofit tr.total td { font-size: 13pt; }
  table.mprofit td b { display: block; overflow: hidden;
    overflow-wrap: anywhere; max-height: calc((var(--r) - 2) * 1mm); }
  table.mprofit img { display: block; margin: 0 auto; width: auto;
    height: calc((var(--r) - 3) * 1mm); max-width: 100%;
    max-height: none; object-fit: contain; }
  @media screen and (max-width: 640px) {
    table.mprofit th { font-size: 9.5pt; }
    table.mprofit tr.m td { height: auto; font-size: 11.5pt; }
    table.mprofit img { height: auto;
                        max-height: calc((var(--r) - 3) * 1mm); }
  }
</style>
"""


def model_profit_page(n, land=False):
    """أنماط العدد المختار: مقاساته، وفاصلُ صفحةٍ بعد كل `n` موديل — وسطر
    الإجمالي يبقى مع آخر موديل. ويبدّلها الشريط فوق الورقة (`mp_bar`)."""
    return _MP_PAGE.replace("@n", str(n)).replace("@h", "149" if land
                                                  else "234")


_MP_PAGE = ("table.mprofit{--n:@n;--h:@h}table.mprofit tr.m:nth-child(@nn)"
            ":not(:nth-last-child(-n+2)){break-after:page;"
            "page-break-after:always}")


def model_profit_per(n):
    """عدد الصور في الصفحة ضمن حدّيه."""
    try:
        return max(1, min(int(n or MODEL_PROFIT_PER), MODEL_PROFIT_MAX))
    except (TypeError, ValueError):
        return MODEL_PROFIT_PER


def model_profit_photo_mm(n):
    """ارتفاع الصورة على الورق بالملم لهذا العدد."""
    return 234.0 / model_profit_per(n) - 3


def _tpl_model_profit(conn, _id=0, rows=None, date_to=None, photo=None,
                      per_page=None, with_bg=False):
    """**ربحية الموديلات** (5.12.92 بطلب صاحب النظام): خمسة أعمدةٍ فقط —
    الصورة كبيرةً · الموديل · العدد · المباع · في الخزنة — كجدول الشاشة.
    5.12.93: تبدأ الورقة من شريط العنوان (بلا شعارٍ ولا ترويسة)، و`per_page`
    صور الصفحة: في كل صفحةٍ هذا العدد تماماً، والصورة تكبر وتصغر معه.

    `rows`: صفوف الشاشة كما تُعرض (بعد بحثها وفرزها)؛ وبلاها الكل من
    `model_profit.by_stock`. و`photo(الموديل)` رابط الصورة — يمرّره رابط
    المدير فلا تُضمَّن مئات الصور في الصفحة."""
    from html import escape as _x
    from models import model_profit as mp
    from models import model_years as my
    from models import models_catalog as mc
    today = _qd(QtCore.QDate.currentDate())
    if rows is None:
        d2 = date_to or today
        rows = mp.by_stock(conn, min(my.first_day(conn) or d2, d2), d2)
    n = model_profit_per(per_page)
    mm = model_profit_photo_mm(n)
    if photo is None:
        def photo(m):                       # بدقّةٍ على قدر مقاسها المطبوع
            return _img_uri(mc.image_for(m, with_bg) or "", min(mm, 90) * 1.3)

    def nums(r):
        if r.get("by_weight"):              # الرقم التجميعي رصيدٌ لا قطع
            return "بالوزن", "—", "—"
        return [en(f"{r[k]:,}") for k in ("pieces", "outside", "count")]

    body = ""
    for r in rows:
        uri = photo(r["model"])
        body += '<tr class="m">' + cells(
            tdw(f'<img src="{_x(uri)}" height="{mm * 3.78:.0f}">' if uri
                else "—"),
            tdw(f"<b>{_x(str(r['model']))}</b>"),
            *[tdw(v) for v in nums(r)]) + "</tr>"
    if len(rows) > 1:
        body += ('<tr class="total">' + cells(
            tdw(""), tdw("الإجمالي"), *[tdw(v) for v in nums(mp.totals(rows))])
            + "</tr>")
    if not rows:
        body = '<tr><td colspan="5">لا موديلات</td></tr>'
    # الأعداد حالُ الموديل في يومٍ بعينه: إن لم يكن اليومَ ذُكر في العنوان
    title = "ربحية الموديلات" + (
        f" — حتى {en(date_to)}" if date_to and date_to != today else "")
    return (MODEL_PROFIT_CSS
            + f'<style id="mpn">{model_profit_page(n)}</style>'
            + _title_bar(title)
            + TBL.replace('class="items"', 'class="items mprofit"')
            + "<tr>" + cells(*[thw(t) for t in (
                "الصورة", "الموديل", "العدد", "المباع", "في الخزنة")])
            + f"</tr>{body}</table>")


def _tpl_stock_aging(conn, _id=0, as_of=None, model=None, detail=False):
    """أعمار الموديلات — ورقةٌ تُرفق بالجرد أو تُسلَّم للإدارة.

    صفٌّ لكل موديل كما في الشاشة (5.12.88): عدده وأكثر عمرٍ وأقله ووزنه،
    وتحته أرقام باركوده كلها — كل رقمٍ وعمره بين قوسين — فلا يتكرّر الموديل
    ولا تضيع القطعة. قسمان: ما في الخزنة، وما في الخارج.
    """
    from models import stock_aging
    from services import karat_view
    r = stock_aging.report(conn, as_of, model)
    u = karat_view.unit()
    today = _qd(QtCore.QDate.currentDate())
    t = r["total"]
    _chosen = ("، ".join(r["filter_models"]) if r["filter_models"]
               else "كل الموديلات")

    def _g(v):
        return _gw(v, 3)

    from html import escape as _x

    def _models(ms, out=False):
        html = ""
        for m in ms:
            html += "<tr>" + cells(
                tdw(f"<b>{_x(str(m['model']))}</b>", align="right"),
                tdw("<b>" + en(f"{m['count']:,}") + "</b>"),
                tdw(en(f"{m['oldest']:,}")), tdw(en(f"{m['newest']:,}")),
                tdw(_g(m["weight"]))) + "</tr>"
            nums = " · ".join(
                f"<b>{en(x['wo_no'])}</b> ({en(str(x['days']))}"
                + (f" — {_x(str(x['holder']))}" if out else "") + ")"
                for x in m["rows"])
            html += (f'<tr><td {TD} colspan="5" align="right"'
                     f' style="text-align:right">{nums}</td></tr>')
        return html

    body = _models(r["in_models"])
    # 5.3.1: ما في الخارج — من آخر خروج (آخر فاتورة مبيعات)
    obody = _models(r["out_models"], out=True)
    if not obody:
        obody = f'<tr><td {TD} colspan="5">لا أطقم في الخارج</td></tr>'
    ot = r.get("outside_total") or {"count": 0, "weight": 0}
    # سطرٌ لكل رقمٍ تجميعي (00010 · 0010): رصيدان مستقلّان
    for b in r.get("bulk_rows") or []:
        body += "<tr>" + cells(
            thw("رصيد بالوزن — " + en(b["wo_no"])), thw("—"), thw("—"),
            thw("بلا عمر"), thw(_g(b["weight"]))) + "</tr>"
    if not body:
        body = f'<tr><td {TD} colspan="5">لا مخزون</td></tr>'
    head = cells(thw("الموديل"), thw("العدد"), thw("أكثر عمر (يوم)"),
                 thw("أقل عمر (يوم)"), thw(f"الوزن ({u})"))

    # الفئات في سطرٍ واحد أعلى الورقة — خلاصةٌ لا جدول
    bl = " · ".join(
        f'{b["label"]}: {en(_g(b["weight"]))}' for b in r["buckets"])
    lines = "".join(f"<li>{v}</li>"
                    for v in stock_aging.verdict(r, _g, lambda v: _w(v, 2)))
    html = f'''
    {TBL}
      <tr><td {TH} width="25%">حتى تاريخ</td><td>{en(as_of or today)}</td>
          <th>الموديل</th><td>{_chosen}</td></tr>
      <tr><th>في المخزن</th>
          <td>{en(f"{t['count']:,}")} قطعة · {en(_g(t["weight"]))} {u}</td>
          <th>فوق ٩٠ يوماً</th>
          <td>{en(_g(r["old_weight"]))} {u}
              ({en(f"{r['old_pct']:,.1f}%")})</td></tr>
      <tr><th>الفئات ({u})</th><td {TD} colspan="3">{bl}</td></tr>
      <tr><th>تاريخ الطباعة</th><td {TD} colspan="3">{en(today)}</td></tr>
    </table>

    <div class="note"><b>في الخزنة</b> — العمر من آخر دخول (التوريد أو
      آخر مرتجع). وتحت كل موديل: الباركود (عمره بالأيام)</div>
    {TBL}
      <tr>{head}</tr>
      {body}
    </table>

    <div class="note"><b>في الخارج</b> — {en(f"{ot['count']:,}")} طقم ·
      {en(_g(ot["weight"]))} {u} — المدّة من آخر خروج. وتحت كل موديل:
      الباركود (أيامه في الخارج — وعند من)</div>
    {TBL}
      <tr>{head}</tr>
      {obody}
    </table>

    <div class="note">تاريخ الدخول من قيد التوريد لا من وقت كتابة
      السجل، فالدفعة التي تُسجَّل اليوم وقد ورَدَت الشهر الماضي عمرها
      من تاريخ قيدها. والرقمان التجميعيان 00010 و0010 رصيدُ وزنٍ لا
      قطع فلا عمر لهما — يُعرض كلٌّ منهما في ذيل الجدول خارج الفئات.</div>
    <div class="note"><ul>{lines}</ul></div>
    '''
    return (_header("أعمار الموديلات — ما رقد في المخزن", "—", today,
                    show_meta=False) + html + _footer(""))



def _pg_bal(v, gold):
    """(الرصيد بلا إشارة، حالته) لطباعة المجموعات — مدين/دائن."""
    from models import party_groups as pg
    st = pg.state(v, gold)
    if st == "—":
        return "—", "—"
    return (_gw(abs(v), 3) if gold else _w(abs(v), 2)), st


def _pg_rows(rows, n0=1):
    body = ""
    for n, r in enumerate(rows, n0):
        gv, gs = _pg_bal(r["gold"], True)
        cv, cs = _pg_bal(r["cash"], False)
        body += "<tr>" + cells(
            f"<td>{en(n)}</td>", f"<td>{en(r['code'])}</td>",
            f'<td class="r">{r["name"]}</td>',
            f"<td>{en(r['phone'] or '')}</td>",
            f'<td class="num">{gv}</td>', f"<td>{gs}</td>",
            f'<td class="num">{cv}</td>', f"<td>{cs}</td>") + "</tr>"
    return body


def _pg_total(label, rows, style):
    gv, gs = _pg_bal(sum(r["gold"] for r in rows), True)
    cv, cs = _pg_bal(sum(r["cash"] for r in rows), False)
    return "<tr>" + cells(
        f'<td{style} colspan="4" class="r"><b>{label} — {en(len(rows))}'
        "</b></td>",
        f'<td class="num"{style}><b>{gv}</b></td>',
        f"<td{style}><b>{gs}</b></td>",
        f'<td class="num"{style}><b>{cv}</b></td>',
        f"<td{style}><b>{cs}</b></td>") + "</tr>"


def _pg_head():
    unit = _kunit()
    return "<tr>" + cells(
        thw("م"), thw("الكود"), thw("الاسم"), thw("الهاتف"),
        thw(f"رصيد الذهب ({unit})"), thw("حالته"),
        thw("الرصيد النقدي (ريال)"), thw("حالته")) + "</tr>"


_PG_TOT = ' style="background-color:#F2EEE4;border-top:2px solid #C2B48A"'


def _tpl_party_group(conn, group_id=0, kind="customer", as_of=None,
                     entity_ids=None):
    """أرصدة مجموعة عملاء (4.79) — «عملاء الرميزان»: كل عميلٍ برصيده
    ذهباً ونقداً وحالة كلٍّ منهما (مدين/دائن)، وصافي المجموعة وحالته.

    `entity_ids`: الظاهرون في الشاشة بعد البحث وبترتيبها؛ None = الكل."""
    from models import party_groups as pg
    today = _qd(QtCore.QDate.currentDate())
    d = as_of or today
    gid = int(group_id) if group_id else None
    rows = pg.members(conn, gid, d, kind)
    if entity_ids is not None:
        order = {int(e): n for n, e in enumerate(entity_ids)}
        rows = sorted((r for r in rows if r["entity_id"] in order),
                      key=lambda r: order[r["entity_id"]])
    name = "بلا مجموعة"
    if gid:
        g = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                         (gid,)).fetchone()
        name = f"{g['name']} ({en(g['code'])})" if g else name
    body = _pg_rows(rows) or '<tr><td colspan="8">لا عملاء في المجموعة</td></tr>'
    body += _pg_total("صافي المجموعة", rows, _PG_TOT)
    return (_header(f"أرصدة مجموعة: {name}", "—", d, show_meta=False)
            + '<div align="center" style="font-size:8.5pt;margin:0 0 4px 0">'
            + f"الأرصدة حتى {en(d)}</div>"
            + f"{TBL}{_pg_head()}{body}</table>")


def _tpl_party_groups_all(conn, _id=0, kind="customer", as_of=None):
    """المجموعات كلها (4.80): لكل مجموعةٍ رصيدها ذهباً ونقداً وحالة كلٍّ
    منهما ثم عملاؤها بأرصدتهم، وفي آخرها من بلا مجموعة والإجمالي العام."""
    from models import party_groups as pg
    today = _qd(QtCore.QDate.currentDate())
    d = as_of or today
    everyone = pg.everyone(conn, kind, d)
    groups = pg.groups(conn, kind, d)
    body = ""
    sec = ' style="background-color:#EFE6CF;color:#2B2418"'
    for g in groups:
        rows = [r for r in everyone if r["group_id"] == g["id"]]
        gv, gs = _pg_bal(g["gold"], True)
        cv, cs = _pg_bal(g["cash"], False)
        body += (f'<tr><td class="r" colspan="4"{sec}><b>{g["name"]}'
                 f" ({en(g['code'])}) — {en(g['count'])}</b></td>"
                 f'<td class="num"{sec}><b>{gv}</b></td><td{sec}><b>{gs}'
                 f'</b></td><td class="num"{sec}><b>{cv}</b></td>'
                 f"<td{sec}><b>{cs}</b></td></tr>")
        body += _pg_rows(rows)
    loose = [r for r in everyone if r["group_id"] is None]
    if loose:
        body += (f'<tr><td class="r" colspan="8"{sec}><b>بلا مجموعة — '
                 f"{en(len(loose))}</b></td></tr>") + _pg_rows(loose)
    if not body:
        body = '<tr><td colspan="8">لا مجموعات</td></tr>'
    body += _pg_total(f"الإجمالي العام — {pg.KIND_LABELS[kind]}", everyone,
                      _PG_TOT)
    return (_header(f"أرصدة مجموعات {pg.KIND_LABELS[kind]}", "—", d,
                    show_meta=False)
            + '<div align="center" style="font-size:8.5pt;margin:0 0 4px 0">'
            + f"الأرصدة حتى {en(d)} · {en(len(groups))} مجموعة</div>"
            + f"{TBL}{_pg_head()}{body}</table>")


def _tpl_scrap_karat(conn, karat, date_from=None, date_to=None, only=None,
                     query=""):
    """كشف صندوق الكسر لعيارٍ واحد (4.79) — كما في نافذته من لوحة التحكم.

    `only`: أرقام الأسطر الظاهرة بعد البحث (Ctrl+F) — فيُطبع ما يراه
    المستخدم مصفّى لا الكشف كلّه، ومعه نصّ البحث وعدد ما طابقه.
    """
    from models.inventory import scrap_karat_statement
    from services import karat_view as kv
    k = int(karat)
    st = scrap_karat_statement(conn, k, date_from or None, date_to or None)
    allr = st["rows"]
    keep = (None if only is None
            else {int(i) for i in only if 0 <= int(i) < len(allr)})
    rows = [r for i, r in enumerate(allr) if keep is None or i in keep]
    today = _qd(QtCore.QDate.currentDate())

    def wt(v):
        return _w(v, 3) if abs(v or 0) >= 0.005 else ""

    body = ""
    tin = tout = 0.0
    for r in rows:
        prev = r["op"] == "رصيد سابق"
        b0, b1 = ("<b>", "</b>") if prev else ("", "")
        if not prev:
            tin += r["inw"] or 0.0
            tout += r["outw"] or 0.0
        body += "<tr>" + cells(
            f"<td>{en(r['date'] or '')}</td>", f"<td>{b0}{r['op']}{b1}</td>",
            f"<td><b>{en(str(r['doc_no'] or ''))}</b></td>",
            f'<td class="r">{r["name"] or ""}</td>',
            f'<td class="r">{r["desc"] or ""}</td>',
            f'<td class="num">{wt(r["inw"])}</td>',
            f'<td class="num">{wt(r["outw"])}</td>',
            f'<td class="num"><b>{_w(r["bal"], 3)}</b></td>',
            f'<td class="num">{_w(kv.g(r["bal18"]), 3)}</td>') + "</tr>"
    if not body:
        body = '<tr><td colspan="9">لا حركات</td></tr>'
    tst = ' style="background-color:#F2EEE4;border-top:2px solid #C2B48A"'
    body += "<tr>" + cells(
        f'<td{tst} colspan="5" class="r"><b>الإجمالي'
        f'{" (نتيجة البحث)" if keep is not None else ""}</b></td>',
        f'<td class="num"{tst}><b>{wt(tin)}</b></td>',
        f'<td class="num"{tst}><b>{wt(tout)}</b></td>',
        f"<td{tst}></td>", f"<td{tst}></td>") + "</tr>"
    head = "<tr>" + cells(
        thw("التاريخ"), thw("نوع العملية"), thw("رقم السند"),
        thw("الجهة / الحساب المقابل"), thw("البيان"),
        thw(f"وارد عيار {en(k)}"), thw(f"صادر عيار {en(k)}"),
        thw(f"الرصيد عيار {en(k)}"),
        thw(f"الرصيد بمكافئ {en(kv.active())}")) + "</tr>"
    per = (f"من {en(date_from)} إلى {en(date_to or today)}" if date_from
           else (f"حتى {en(date_to)}" if date_to else "كل الحركات"))
    cap = [per, f"الأوزان فعلية بعيار {en(k)}"]
    n_all = sum(1 for r in allr if r["op"] != "رصيد سابق")
    if keep is not None:
        n = sum(1 for r in rows if r["op"] != "رصيد سابق")
        cap.append(f"نتيجة البحث «{query or ''}»: {en(n)} من {en(n_all)}"
                   " حركة")
    summ = (f"أول الفترة {_w(st['opening'], 3)} · وارد"
            f" {_w(st['total_in'], 3)} · صادر {_w(st['total_out'], 3)} ·"
            f" الرصيد {_w(st['closing'], 3)} جم")
    return (_header(f"كشف صندوق الكسر — عيار {en(k)}", "—",
                    date_to or today, show_meta=False)
            + '<div align="center" style="font-size:8.5pt;margin:0 0 4px 0">'
            + " · ".join(cap) + "</div>"
            + f"{TBL}{head}{body}</table>"
            + f'<div style="margin-top:6px"><b>{summ}</b></div>')


def _tpl_customer_board(conn, _id=0, date_from=None, date_to=None,
                        side="gold", account_ids=None, etype="customer"):
    """لوحة العملاء — جانبٌ واحد (ذهب أو نقد) بالعملاء الظاهرين.
    و`etype` (5.12.102): الموردون أو أي نوعٍ آخر — والشراء بأسمائه.

    `account_ids` ترتيب الشاشة وتصفيتها كما هي: ما يراه المستخدم مفروزاً
    ومصفّى هو ما يُطبع، لا القائمة كلّها.
    """
    from models import customer_board as cb
    from services import karat_view
    res = cb.board(conn, date_from or None, date_to or None, etype,
                   once=account_ids is None)
    trm = cb.terms(etype, res["mode"])
    buy = trm["buy"]
    by_id = {r["account_id"]: r for r in res["rows"]}
    if account_ids is None:
        rows = cb.by_paid([r for r in res["rows"] if cb.moved(r, side)], side)
    else:
        rows = [by_id[a] for a in account_ids if a in by_id]
    gold = side != "cash"
    unit = karat_view.unit() if gold else "ريال"
    today = _qd(QtCore.QDate.currentDate())

    def _v(v):
        return _gw(v, 3) if gold else _w(v, 2)

    def _p(v):
        return "—" if v is None else en(f"{v:,.1f}%")

    tot = {k: 0.0 for k in cb.KINDS}
    for r in rows:
        for k in cb.KINDS:
            tot[k] += r[side][k]
    t = cb._side(tot, side)
    # كما في الشاشة: «رصيد سابق» و«حركات أخرى» لا يُطبعان إن خلَوا
    show_open = any(abs(r[side]["open"]) > 0.005 for r in rows)
    show_other = any(abs(r[side]["other"]) > 0.005 for r in rows)

    def _row(name, x, grade_txt, last, cell):
        out = [cell(name)]
        if show_open:
            out.append(cell(_v(x["open"])))
        out += [cell(_v(x["sales"])), cell(_v(x["returns"])),
                cell(_v(x["net"])), cell(_v(x["paid"]))]
        if show_other:
            out.append(cell(_v(x["other"])))
        out += [cell(f"<b>{_v(x['remaining'])}</b>"
                     if cell is tdw else _v(x["remaining"])),
                cell(_p(x["ret_pct"])), cell(_p(x["paid_pct"])),
                cell(last)] + ([] if buy else [cell(grade_txt)])
        return out

    body = ""
    for r in rows:
        x = r[side]
        c = _row(r["name"], x, x["grade"], en(r["last_paid"] or "—"), tdw)
        c[0] = tdw(r["name"], align="right")
        body += "<tr>" + cells(*c) + "</tr>"
    ncol = 10 + show_open + show_other - buy
    if not body:
        body = (f'<tr><td {TD} colspan="{ncol}">'
                'لا حركة في الفترة</td></tr>')
    foot = cells(*_row("الإجمالي", t, "", "", thw))
    hdr = [trm["one"]] + (["رصيد سابق"] if show_open else []) + [
        trm["sales"], "المرتجع", trm["net"], "السداد"] + (
        ["حركات أخرى"] if show_other else []) + [
        "الباقي", "نسبة المرتجع", "نسبة السداد", "آخر سداد"] + (
        [] if buy else ["التقدير"])
    head = cells(*[thw(h) for h in hdr])
    period = (f'{en(date_from)} إلى {en(date_to or today)}' if date_from
              else f'منذ البداية حتى {en(date_to or today)}')
    meta = (f'<div {WIDE}>الفترة: <b>{period}</b> · الوحدة: <b>{unit}</b>'
            f' · العدد: <b>{en(len(rows))}</b></div>')
    note = (f'<div class="note">{trm["net"]} = {trm["sales"]} − المرتجع ·'
            f' الباقي = رصيدٌ سابق + {trm["net"]} − السداد + حركاتٌ أخرى،'
            ' وهو رصيد الحساب في دفتر الأستاذ'
            + (' (موجبٌ لهم علينا). والسداد يشمل سندات الصرف' if buy
               else '. والسداد يشمل سندات القبض')
            + ' والتسكير وما سُدّد بقيدٍ يومي.'
            f' ونسبة السداد من المستحق (رصيد سابق + {trm["net"]})، ونسبة'
            f' المرتجع من (رصيد سابق + {trm["sales"]}).'
            ' الترتيب: الأعلى سداداً أولاً.</div>')
    title = trm["title"] + " — " + ("الذهب" if gold else "النقد")
    return (_header(title, "—", today, show_meta=False) + meta
            + f"{TBL}<tr>{head}</tr>{body}<tr>{foot}</tr></table>"
            + note + _footer(""))


def _tpl_dossier(conn, entity_id=0, date_from=None, date_to=None):
    """ملف الجهة في ورقةٍ واحدة — تُطبع وتُوضع في الملف أو تُرسل.

    ترتيبها ترتيبُ السؤال لا ترتيبُ قاعدة البيانات: الخلاصة أولاً،
    ثم الرصيد والسقف، ثم ما جرى في الفترة، ثم أعمار الدين، ثم
    موديلاته وأجرته. فمن قرأ السطر الأول عرف الحال، ومن أراد التفصيل
    وجده تحته.
    """
    from models import dossier
    from models.aging import BUCKET_LABELS
    from services import karat_view
    d = dossier.build(conn, entity_id, date_from, date_to)
    u = karat_view.unit()
    today = _qd(QtCore.QDate.currentDate())
    e, b = d["entity"], d["balance"]

    def _g(v):
        s = _gw(abs(v or 0.0), 3)
        return f"({s})" if (v or 0.0) < 0 else s

    def _m(v):
        s = _w(abs(v or 0.0), 2)
        return f"({s})" if (v or 0.0) < 0 else s

    # ── جسر الفترة ──
    r = d["bridge"]
    bridge = "<tr>" + cells(
        thw("رصيد أول المدة"), thw(_g(r["opening"]["gold"])),
        thw(_m(r["opening"]["cash"])), thw("—"), thw("—")) + "</tr>"
    for x in r["buckets"]:
        if abs(x["gold"]) < 0.005 and abs(x["cash"]) < 0.005:
            continue
        bridge += "<tr>" + cells(
            tdw(x["label"], align="right"), tdw(_g(x["gold"])),
            tdw(_m(x["cash"])), tdw(en(f"{x['docs']:,}")),
            tdw(en(x["days_label"]))) + "</tr>"
    bridge += "<tr>" + cells(
        thw("رصيد آخر المدة"), thw(_g(r["closing"]["gold"])),
        thw(_m(r["closing"]["cash"])), thw("—"), thw("—")) + "</tr>"

    # ── أعمار دينه ──
    a = d["aging"]
    if a:
        age = "<tr>" + cells(
            tdw("الوزن", align="right"),
            *[tdw(_g(x)) for x in a["gold_buckets"]],
            thw(_g(a["gold"]))) + "</tr><tr>" + cells(
            tdw("النقد", align="right"),
            *[tdw(_m(x)) for x in a["cash_buckets"]],
            thw(_m(a["cash"]))) + "</tr>"
        oldest = f'{en(str(a["days"]))} يوماً — منذ {en(a["oldest"])}'
    else:
        age = (f'<tr><td {TD} colspan="{len(BUCKET_LABELS) + 2}">'
               'لا دينَ قائمٌ على هذه الجهة</td></tr>')
        oldest = "—"

    # ── موديلاته ──
    mdl = ""
    for x in (d["models"] or [])[:20]:        # موديلات الفترة — كالشاشة
        mdl += "<tr>" + cells(
            tdw(x["model"], align="right"), tdw(en(f"{x['sold']:,}")),
            tdw(en(f"{x['returned']:,}")), tdw(en(f"{x['net_count']:,}")),
            tdw(_g(x["weight"])), tdw(_m(x["wages"]))) + "</tr>"
    if not mdl:
        mdl = f'<tr><td {TD} colspan="6">لا مبيعات في الفترة</td></tr>'

    fl, flife = d["flow"], d["flow_life"]

    def _pct(v):
        return en(f"{v:,.1f}%") if v is not None else "—"

    _other_up = ""
    if abs(fl["other_up"]) > 0.005 or abs(flife["other_up"]) > 0.005:
        _other_up = "<tr>" + cells(
            tdw("وما زاد ذمّته بغير البضاعة", align="right"),
            tdw(_g(fl["other_up"])), tdw("—"),
            tdw(_g(flife["other_up"]))) + "</tr>"

    lr, lp = d["last_receipt"], d["last_payment"]
    lim_g, lim_c = d["limit"]["gold"], d["limit"]["cash"]

    def _lim(st, f):
        if not st["limit"]:
            return "بلا سقف"
        tag = " ⚠ تجاوز" if st["over"] else ""
        pct = en("{:,.0f}%".format(st["pct"] or 0))
        return f'{f(st["used"])} من {f(st["limit"])} ({pct}){tag}'

    lines = "".join(f"<li>{v}</li>"
                    for v in dossier.verdict(d, _g, _m))
    html = f'''
    <div class="note"><ul>{lines}</ul></div>

    {TBL}
      <tr><td {TH} width="22%">الجهة</td><td>{e["name"]}</td>
          <th>الفترة</th>
          <td>{en(d["date_from"])} إلى {en(d["as_of"])}</td></tr>
      <tr><th>الهاتف</th><td>{en(e["phone"] or "—")}</td>
          <th>الرقم الضريبي</th><td>{en(e["vat"] or "—")}</td></tr>
      <tr><th>الرصيد</th>
          <td>{en(_g(b["gold"]))} {u} · {en(_m(b["cash"]))} ريال</td>
          <th>أقدم دين</th><td>{oldest}</td></tr>
      <tr><th>سقف وزني</th><td>{_lim(lim_g, _g)}</td>
          <th>سقف نقدي</th><td>{_lim(lim_c, _m)}</td></tr>
      <tr><th>آخر تحصيل</th>
          <td>{(en(lr["date"]) + " — " + en(_g(lr["gold"])) + " " + u
                + " · " + en(_m(lr["cash"])) + " ريال") if lr
               else "لم يُسدَّد منه شيءٌ قط"}</td>
          <th>آخر صرفٍ له</th>
          <td>{en(lp["date"]) if lp else "—"}</td></tr>
      <tr><th>تاريخ الطباعة</th><td {TD} colspan="3">{en(today)}</td></tr>
    </table>

    <div class="party">ما جرى في الفترة — جسر الرصيد</div>
    {TBL}
      <tr>{cells(thw("البند"), thw(f"الوزن ({u})"), thw("النقد (ريال)"),
                 thw("مستندات"), thw("أيام من الفترة"))}</tr>
      {bridge}
    </table>

    <div class="party">أعمار دينه</div>
    {TBL}
      <tr>{cells(thw("البُعد"), *[thw(x) for x in BUCKET_LABELS],
                 thw("الإجمالي"))}</tr>
      {age}
    </table>

    <div class="party">حركته — وما كان تحت يده</div>
    {TBL}
      <tr>{cells(thw("البند"), thw(f"الفترة ({u})"), thw("الفترة (ريال)"),
                 thw(f"من البداية ({u})"))}</tr>
      <tr>{cells(tdw("رصيد أول المدة", align="right"),
                 tdw(_g(fl["opening_weight"])), tdw("—"),
                 tdw(_g(flife["opening_weight"])))}</tr>
      <tr>{cells(tdw("ما خرج إليه — بضاعة (مبيعات)", align="right"),
                 tdw(_g(fl["out_weight"])), tdw(_m(fl["out_wages"])),
                 tdw(_g(flife["out_weight"])))}</tr>
      {_other_up}
      <tr>{cells(thw("ما كان عنده (الأساس)"),
                 thw(_g(fl["held_weight"])), thw("—"),
                 thw(_g(flife["held_weight"])))}</tr>
      <tr>{cells(tdw("ما رجع منه", align="right"),
                 tdw(_g(fl["back_weight"])), tdw(_m(fl["back_wages"])),
                 tdw(_g(flife["back_weight"])))}</tr>
      <tr>{cells(tdw("ما سدّده", align="right"),
                 tdw(_g(fl["paid_weight"])), tdw(_m(fl["paid_cash"])),
                 tdw(_g(flife["paid_weight"])))}</tr>
      <tr>{cells(thw("الباقي عليه (رصيد آخر المدة)"),
                 thw(_g(fl["closing_weight"])),
                 thw(_m(fl["closing_cash"])),
                 thw(_g(flife["closing_weight"])))}</tr>
      <tr>{cells(tdw("نسبة المرتجع (من الذي كان عنده)", align="right"),
                 tdw(_pct(fl["return_pct"])), tdw("—"),
                 tdw(_pct(flife["return_pct"])))}</tr>
      <tr>{cells(tdw("نسبة السداد (من الذي كان عنده)", align="right"),
                 tdw(_pct(fl["paid_pct"])), tdw("—"),
                 tdw(_pct(flife["paid_pct"])))}</tr>
      <tr>{cells(thw("نسبة التصفية (مرتجع + سداد)"),
                 thw(_pct(fl["settled_pct"])), thw("—"),
                 thw(_pct(flife["settled_pct"])))}</tr>
    </table>

    <div class="party">أكثر ما يأخذ من الموديلات (من البداية)</div>
    {TBL}
      <tr>{cells(thw("الموديل"), thw("خرج"), thw("رجع"), thw("الصافي"),
                 thw(f"الوزن الصافي ({u})"), thw("الأجور (ريال)"))}</tr>
      {mdl}
    </table>

    <div class="note">لا رقمَ يُحسب في هذه الورقة: الأعمار من تقرير
      أعمار الديون، والجسر من تحليل حركة الرصيد، والرصيد من الدفتر —
      فلا تخالف الورقةُ كشفَ الحساب. والسالب بين قوسين كما يكتبه
      المحاسبون.</div>
    '''
    return (_header(f"ملف الجهة — {e['name']}", "—", today,
                    show_meta=False) + html + _footer(""))


def _tpl_doc_edits(conn, _id=0, date_from=None, date_to=None,
                   source_table=None, min_lag=0):
    """من عدّل ماذا بعد الترحيل — ورقةٌ تُوضع أمام المدقّق.

    المتأخّر أولاً في جدولٍ مستقل: هو ما يُسأل عنه، وإدراجه ضمن
    المئة سطرٍ الأخرى يجعله لا يُرى.
    """
    from models import doc_edits
    from services import karat_view
    rows = doc_edits.report(conn, date_from, date_to,
                            source_table=source_table, min_lag=min_lag)
    s = doc_edits.summarize(conn, rows)
    t = s["total"]
    u = karat_view.unit()
    today = _qd(QtCore.QDate.currentDate())

    def _g(v):
        x = _gw(abs(v or 0.0), 3)
        return f"({x})" if (v or 0.0) < 0 else x

    def _m(v):
        x = _w(abs(v or 0.0), 2)
        return f"({x})" if (v or 0.0) < 0 else x

    def _row(r):
        return "<tr>" + cells(
            tdw(en(r["edited_at"])), tdw(r["user"], align="right"),
            tdw(f"{r['label']} {en(r.get('doc_label') or r['doc_no'])}",
                align="right"),
            tdw(r.get("party") or "—", align="right"),
            tdw(en(r["doc_date"])),
            tdw(en(f"{r['lag']:,}") if r["lag"] is not None else "—"),
            tdw(r.get("change") or "—", align="right"),
            tdw(_g(r["old_gold"])), tdw(_g(r["new_gold"])),
            tdw(_g(r["d_gold"])), tdw(_m(r["old_cash"])),
            tdw(_m(r["new_cash"])), tdw(_m(r["d_cash"]))) + "</tr>"

    late = [r for r in rows if r["lag"] is not None
            and r["lag"] >= doc_edits.LATE_DAYS]
    head = cells(thw("وقت التعديل"), thw("المستخدم"), thw("المستند"),
                 thw("الطرف"), thw("تاريخه"), thw("التأخّر"),
                 thw("ما الذي تغيّر"),
                 thw(f"قبل ({u})"), thw(f"بعد ({u})"), thw(f"الفرق ({u})"),
                 thw("قبل (ريال)"), thw("بعد (ريال)"), thw("الفرق (ريال)"))
    body = "".join(_row(r) for r in rows) \
        or f'<tr><td {TD} colspan="13">لا تعديلات في هذه الفترة</td></tr>'
    late_block = ""
    if late:
        late_block = (
            f'<div class="party">المتأخّر — بعد {en(doc_edits.LATE_DAYS)} '
            f'يوماً أو أكثر من الترحيل ({en(len(late))})</div>{TBL}'
            + "<tr>" + head + "</tr>" + "".join(_row(r) for r in late)
            + "</table>")

    users = ""
    for x in s["users"]:
        users += "<tr>" + cells(
            tdw(x["name"], align="right"), tdw(en(f"{x['count']:,}")),
            tdw(en(f"{x['late']:,}")), tdw(_g(x["d_gold"])),
            tdw(_m(x["d_cash"]))) + "</tr>"
    if users:
        users += "<tr>" + cells(
            thw("الإجمالي"), thw(en(f"{t['count']:,}")),
            thw(en(f"{t['late']:,}")), thw(_g(t["d_gold"])),
            thw(_m(t["d_cash"]))) + "</tr>"
    else:
        users = f'<tr><td {TD} colspan="5">لا تعديلات</td></tr>'

    lines = "".join(f"<li>{v}</li>"
                    for v in doc_edits.verdict(s, _g, _m))
    html = f'''
    {TBL}
      <tr><td {TH} width="22%">الفترة</td>
          <td>{en(date_from or "—")} إلى {en(date_to or today)}</td>
          <th>النوع</th>
          <td>{doc_edits.LABELS.get(source_table, "كل المستندات")}</td></tr>
      <tr><th>عدد التعديلات</th><td>{en(f"{t['count']:,}")}</td>
          <th>منها غيّرت القيمة</th>
          <td>{en(f"{t['changed']:,}")}</td></tr>
      <tr><th>تعديلٌ متأخّر</th>
          <td>{en(f"{t['late']:,}")} (أقصاه
              {en(f"{t['max_lag']:,}")} يوماً)</td>
          <th>تاريخ الطباعة</th><td>{en(today)}</td></tr>
    </table>

    <div class="note"><ul>{lines}</ul></div>
    {late_block}

    <div class="party">كل التعديلات — الأحدث أولاً</div>
    {TBL}
      <tr>{head}</tr>
      {body}
    </table>

    <div class="party">بالمستخدم</div>
    {TBL}
      <tr>{cells(thw("المستخدم"), thw("تعديلات"), thw("منها متأخّر"),
                 thw(f"صافي الوزن ({u})"), thw("صافي النقد (ريال)"))}</tr>
      {users}
    </table>

    '''
    return (_header("من عدّل ماذا بعد الترحيل", "—", today,
                    show_meta=False) + html + _footer(""))


def _tpl_sales_sets(conn, _id=0, invoice_ids=None, title=None, per_page=4,
                    with_bg=False, min_count=1):
    """«المبيعات» (5.2.4 · 5.2.5): أطقم فواتير بيعٍ مختارة على شبكة صور
    الموديلات نفسها (كـ«موديلات الجهة»): صورةٌ لكل موديل، وتحتها أطقمه —
    الباركود والوزن والحال (مباع معه / مرتجع) ومَن هو عنده الآن
    (المشتري، أو الخزنة، أو المندوب الذي أخذه بعد رجوعه)."""
    from models import models_catalog as mc
    from models import sales_sets
    today = _qd(QtCore.QDate.currentDate())
    rows = sales_sets.track(conn, invoice_ids or [])
    sm = sales_sets.summary(rows)
    nos = sorted({r["invoice_no"] for r in rows})
    head = title or "المبيعات — أطقم الفواتير وأين صارت"
    if not rows:
        return (_slim_title(head, today)
                + '<div style="text-align:center;padding:40px">'
                  'لا أطقم في الفواتير المختارة</div>')
    groups = {}
    for r in rows:
        key = r["model_no"] or "— بلا موديل —"
        groups.setdefault(key, []).append(r)
    # 5.12.7: الموديلات التي عددها كذا فأكثر
    n_all = len(groups)
    groups = {k: v for k, v in groups.items()
              if len(v) >= int(min_count or 1)}
    if not groups:
        return (_slim_title(head, today)
                + '<div style="text-align:center;padding:40px">'
                  f'لا موديلات عددها {en(min_count)} قطع فأكثر</div>')
    color = {sales_sets.WITH: "#1E7B45", sales_sets.RETURNED: "#B4232A"}
    cards = []
    per_page, cols, grid_css, nrows = _recv_grid(per_page)
    # الموديل كثير القطع يُكمَل في بطاقةٍ تالية بصورته — فلا يضيع طقمٌ
    # تحت «+ قطعٌ أخرى» وهذه الورقة لتتبّع كل طقمٍ بعينه (وفي الخلية
    # الضيقة جدولٌ أقصر لا محذوف: الورقة لتتبّع الأطقم)
    per_card = 8 if per_page >= 3 and nrows >= 6 else max(3, nrows)
    chunks = []
    for model in sorted(groups, key=mc.model_key):
        its = groups[model]
        for k in range(0, len(its), per_card):
            chunks.append((model, its, its[k:k + per_card], k))
    for model, items, shown, k0 in chunks:
        uri = (_img_uri(mc.image_for(model, with_bg) or "")
               if model[:1] != "—" else "")
        img = (f'<img src="{uri}" />' if uri
               else '<span class="noimg">لا صورة لهذا الموديل</span>')
        trs = ""
        for i in shown:
            c = color.get(i["status"], "#4A3A1E")
            who = i["where"] or "—"
            if i["status"] == sales_sets.RETURNED and i["ret_no"]:
                who += (f'<br/><span style="color:#8A7A5A">رجع'
                        f' {en(i["ret_no"])} · {en(i["ret_date"])}</span>')
            trs += ("<tr>" + f'<td class="h"><b>{en(i["wo_no"])}</b></td>'
                    + f'<td>{_gw(i["weight"])}</td>'
                    + f'<td class="h" style="color:{c};font-weight:bold">'
                      f'{i["status_label"]}</td>'
                    + f'<td class="h">{who}</td></tr>')
        rest = len(items) - (k0 + len(shown))
        more = (f'<div class="more">يُكمَل في البطاقة التالية ({en(rest)})'
                '</div>' if rest > 0 else "")
        n_with = sum(1 for i in items if i["status"] == sales_sets.WITH)
        n_ret = sum(1 for i in items if i["status"] == sales_sets.RETURNED)
        w = round(sum(i["weight"] for i in items), 3)
        if all(i["status"] == sales_sets.BULK for i in items):
            sub = "ايطالي — رقمٌ تجميعي: رصيدٌ وزني لا قطعٌ تُتتبَّع"
        else:
            sub = f"مباع معه {en(n_with)}"
            if n_ret:
                sub += f"  ·  مرتجع {en(n_ret)}"
        cards.append(
            '<td class="cell"><div class="card">'
            f'<div class="imgbox">{img}</div>'
            f'<div class="cap">الموديل {model}  ·  {en(len(items))} قطعة'
            f'  ·  {_gw(w)} {_kunit()}{" (تابع)" if k0 else ""}</div>'
            f'<div class="sub">{sub}</div>'
            '<table class="wos"><tr>'
            '<th style="width:20%">الباركود</th>'
            '<th style="width:16%">الوزن</th>'
            '<th style="width:16%">الحال</th>'
            '<th style="width:48%">عند مَن الآن</th></tr>'
            f'{trs}</table>{more}</div></td>')
    pages, _np = _grid_pages(cards, per_page, cols)

    def nw(k):
        return f'<b>{en(sm[k]["n"])}</b> قطعة ({_gw(sm[k]["w"])})'
    meta = (f'<div {WIDE}>الفواتير: <b>{en("، ".join(nos))}</b>'
            f' &nbsp;·&nbsp; {en(len(groups))} موديل · {nw("all")}'
            f' &nbsp;·&nbsp; مباع معه {nw("with")}'
            f' &nbsp;·&nbsp; مرتجع {nw("returned")}: في الخزنة'
            f' {nw("ret_treasury")} وعند غيره {nw("ret_others")}'
            + _min_note(min_count, len(groups), n_all) + '</div>')
    return (_slim_title(head, today) + RECV_PHOTO_CSS + grid_css + meta
            + pages)


def _kinds_title(kinds):
    """اسم العملية في رأس المعاينة المجمّعة (5.3.7): «مبيعات» أو
    «مرتجعات» — أو كلاهما إن اختيرا معاً."""
    ks = set(kinds)
    if ks == {"sale"}:
        return "مبيعات"
    if ks == {"sale_return"}:
        return "مرتجعات"
    return "مبيعات ومرتجعات"


def _tpl_invoices_combined(conn, _id=0, invoice_ids=None):
    """معاينة مجمّعة: فواتير مختارة من كشف الحساب في **فاتورةٍ واحدة**
    بقالب فاتورة المبيعات نفسه (5.12.76) — جدولٌ واحد فيه الأطقم والرقم
    التجميعي معاً، بلا فترةٍ ولا ملاحظات. ولكلٍّ من المبيعات والمرتجع
    جدوله إن اختيرا معاً. وفي المتصفح: مفصّلة أو مختصرة. عرضٌ فقط: لا
    تُدمج الفواتير في الدفاتر ولا يتغيّر في الكشف شيء."""
    from services.accounting_engine import account_balance
    from models import invoices as _iv
    ids = [int(i) for i in (invoice_ids or []) if i]
    if not ids:
        raise ValueError("اختر فاتورتين أو أكثر للمعاينة المجمّعة")
    q = ",".join("?" * len(ids))
    invs = {r["id"]: r for r in conn.execute(
        "SELECT i.*, COALESCE(e.name,'—') party FROM invoices i"
        " LEFT JOIN entities e ON e.id=i.customer_id"
        f" WHERE i.id IN ({q}) AND i.is_deleted=0"
        " AND i.kind IN ('sale','sale_return')", ids)}
    if not invs:
        raise ValueError("الفواتير المختارة غير موجودة")
    items = conn.execute(
        "SELECT it.*, w.work_order_no, w.model_no, w.gold_weight,"
        " w.small_stones, w.big_stones, w.stones_after_discount,"
        " w.standing_gold, COALESCE(w.is_bulk,0) is_bulk,"
        " COALESCE(w.pieces,0) card_pieces,"
        " COALESCE(w.is_service,0) is_service FROM invoice_items it"
        " LEFT JOIN work_orders w ON w.id=it.work_order_id"
        f" WHERE it.invoice_id IN ({q}) ORDER BY it.invoice_id, it.id",
        ids).fetchall()
    _u = _kunit()
    order = sorted(invs, key=lambda k: (invs[k]["invoice_date"], k))
    rank = {k: n for n, k in enumerate(order)}
    by_kind = {}
    for it in items:
        if it["invoice_id"] in invs:
            by_kind.setdefault(invs[it["invoice_id"]]["kind"], []).append(it)
    _buy_all = all(_iv.trade_of(v) == _iv.PURCHASE for v in invs.values())

    def _kname(kind):
        if _buy_all:
            return "مرتجع المشتريات" if kind == "sale" else "المشتريات"
        return "المبيعات" if kind == "sale" else "المرتجعات"

    def _th(label, pct):
        return f'<th width="{pct}%" style="width:{pct}%;">{label}</th>'

    kinds = [k for k in ("sale", "sale_return") if by_kind.get(k)]
    if _buy_all:
        kinds.reverse()               # المشتريات أولاً ثم مرتجعها
    parties = sorted({invs[k]["party"] for k in invs})
    one_party = len({invs[k]["customer_id"] for k in invs}) == 1
    blocks = ""
    n_all = 0
    for bi, kind in enumerate(kinds):
        lines = sorted(by_kind[kind], key=lambda x: (rank[x["invoice_id"]],
                                                     x["id"]))
        body_rows = simple_rows = ""
        t_pcs = 0
        t = {"reg": 0.0, "st": 0.0, "g": 0.0, "sm": 0.0, "bg": 0.0,
             "af": 0.0}
        for it in lines:
            wages = float(it["wages"] or 0)
            if it["is_service"]:
                nt = (it["line_note"] if "line_note" in it.keys()
                      else "") or ""
                lbl = "أجر فقط" + (f" — {nt}" if nt else "")
                body_rows += "<tr>" + cells(
                    tdw("—"), tdw(lbl), tdw(""), tdw(""), tdw(""), tdw(""),
                    tdw(""), tdw(""), tdw("—"), tdw(_w(wages, 2))) + "</tr>"
                simple_rows += _simple_wage_row(nt, wages)
                continue
            n_all += 1
            reg = float(it["registered_weight"] or 0)
            if bool(it["is_bulk"]) or is_bulk_no(it["work_order_no"] or ""):
                st = g = reg
                sm = bg = af = 0.0
            else:
                _p = _iv.line_parts(it, it)
                st, g, sm, bg, af = (_p[k] for k in (
                    "standing", "gold", "small", "big", "after"))
            for k2, v in (("reg", reg), ("st", st), ("g", g), ("sm", sm),
                          ("bg", bg), ("af", af)):
                t[k2] += v
            mn = (it["model_no"] or "").strip() or "—"
            pic = _model_thumb(mn) if mn != "—" else ""
            wo_no = en(shown_no(it["work_order_no"]) or "—")
            body_rows += "<tr>" + cells(
                (f'<td align="center" style="padding:1px 2px;">{pic}</td>'
                 if pic else tdw(en(mn))),
                tdw(wo_no), tdw(_gw(reg)), tdw(_gw(st)), tdw(_gw(g)),
                tdw(_gw(sm)), tdw(_gw(bg)), tdw(_gw(af)),
                tdw(_w(_krate(it["wage_per_gram"]), 2)),
                tdw(_w(wages, 2))) + "</tr>"
            _row, _np = _simple_row(it, it if it["work_order_no"] else None)
            simple_rows += _row
            t_pcs += _np
        k_invs = [invs[i] for i in order if invs[i]["kind"] == kind]
        wg = sum(float(v["total_wages"] or 0) for v in k_invs)
        vat = sum(float(v["vat_amount"] or 0) for v in k_invs
                  if v["vat_applied"])
        grand = sum(float(v["grand_total"] or 0) for v in k_invs)
        _keys = k_invs[0].keys() if k_invs else ()
        disc = {"disc_cash": sum(float(v["disc_cash"] or 0) for v in k_invs)
                if "disc_cash" in _keys else 0.0,
                "disc_gold": sum(float(v["disc_gold"] or 0) for v in k_invs)
                if "disc_gold" in _keys else 0.0,
                "grand_total": grand, "total_weight": t["reg"]}
        head = cells(
            _th("الموديل", 10), _th("الباركود", 11),
            _th(f"الوزن المقيد<br/>{_u}", 10),
            _th(f"الوزن القائم<br/>{_u}", 10),
            _th("الذهب", 9), _th("الفصوص", 8), _th("الأحجار", 8),
            _th("الأحجار<br/>بعد الخصم", 10), _th("الأجر", 9),
            _th("الأجور", 15))
        tot = cells(
            thw(""), thw("الإجمالي"), thw(_gw(t["reg"])), thw(_gw(t["st"])),
            thw(_gw(t["g"])), thw(_gw(t["sm"])), thw(_gw(t["bg"])),
            thw(_gw(t["af"])), thw("—"), thw(_w(wg, 2)))
        tbl = f"{TBL}<tr>{head}</tr>{body_rows}<tr>{tot}</tr></table>"
        _trade = "purchase" if _buy_all else "sale"
        tbl = _by_layout(conn, _trade, tbl,
                         _simple_table(simple_rows, t_pcs, t["reg"], wg))
        _wlbl = _by_layout(conn, _trade, f"إجمالي الوزن (المقيد) — {_u}",
                           f"إجمالي الوزن — {_u}")
        bal_rows = ""
        if one_party and bi == len(kinds) - 1:
            cust = conn.execute("SELECT account_id FROM entities WHERE id=?",
                                (k_invs[0]["customer_id"],)).fetchone()
            if cust:
                gb, cb = account_balance(conn, cust["account_id"])
                bal_rows = (
                    f'<tr><th>إجمالي الذهب الكلي في حسابكم</th>'
                    f'<td>{_gw(gb)}</td></tr>'
                    f'<tr><th>إجمالي الأجور الكلي في حسابكم</th>'
                    f'<td>{_w(cb, 2)}</td></tr>')
        vat_block = ""
        if vat:
            vat_block = f'''
    {TBL}
      <tr><td {TH} width="70%">إجمالي الأجور قبل الضريبة</td>
          <td>{_w(wg, 2)}</td></tr>
      <tr><th>ضريبة القيمة المضافة (15%)</th><td>{_w(vat, 2)}</td></tr>
      <tr><td>الإجمالي شامل الضريبة</td><td>{_w(grand, 2)}</td></tr>
    </table>'''
        bar = (f'''
    <table class="titlebar" width="100%" cellspacing="0" cellpadding="6">
      <tr><td width="100%">{_kname(kind)}</td></tr>
    </table>''' if len(kinds) > 1 else "")
        blocks += f'''{bar}
    {tbl}
    {TBL}
      <tr><td {TH} width="70%">{_wlbl}</td>
          <td>{_gw(t["reg"])}</td></tr>
      <tr><th>إجمالي الأجور</th><td>{_w(wg, 2)}</td></tr>
      {_disc_rows(disc)}
      {bal_rows}
    </table>
    {vat_block}<br/>'''
    d2 = max(invs[k]["invoice_date"] for k in invs)
    _party = "اسم المورد" if _buy_all else "اسم العميل"
    info = f'''
    {TBL_PLAIN}<tr>
      <td width="55%"></td>
      <td width="45%">
        {TBL}
          <tr><th>التاريخ</th><td>{en(d2)}</td></tr>
        </table>
      </td>
    </tr></table>
    <table class="wide" width="100%" cellspacing="0" cellpadding="6">
      <tr><td {TH} width="18%">{_party}</td>
          <td style="text-align:right; border:1px solid #D3CCBC; padding:6px;
                     font-weight:bold; font-size:12pt;">
            {"، ".join(parties)}</td>
          <td {TH} width="13%">عدد الأطقم</td>
          <td width="9%" style="text-align:center; border:1px solid #D3CCBC;
                     padding:6px; font-weight:bold; font-size:12pt;">
            {en(n_all)}</td></tr>
    </table>'''
    title = (_kname(kinds[0]) if len(kinds) == 1 else
             ("المشتريات ومرتجعها" if _buy_all else "المبيعات والمرتجعات"))
    return (_header(title, "—", d2, show_meta=False)
            + info + blocks + _footer(""))

BUILDERS = {
    "invoice": _tpl_invoice, "invoices": _tpl_invoice,
    "voucher": _tpl_voucher, "vouchers": _tpl_voucher,
    "journal": _tpl_journal, "manual": _tpl_journal,
    "melting": _tpl_melting, "melting_ops": _tpl_melting,
    "purchase": _tpl_purchase, "purchases": _tpl_purchase,
    "set_purchase": _tpl_set_purchase, "set_purchases": _tpl_set_purchase,
    "tax_sale": _tpl_tax_sale, "tax_sales": _tpl_tax_sale,
    "tax_sales_register": _tpl_tax_sales_register,
    "purchases_register": _tpl_purchases_register,
    "fixing": _tpl_fixing, "fixing_ops": _tpl_fixing,
    "work_orders": _tpl_work_order, "wo_supply": _tpl_work_order,
    "wo_adjust": _tpl_work_order,
    # 5.12.90: الأرصدة الافتتاحية المخزنية — العملية، والحساب
    "opening_entry": _tpl_opening_entry,
    "opening_account": _tpl_opening_account,
    "workshop_losses": _tpl_workshop_losses_any,
    "workshop_losses_log": _tpl_workshop_losses,
    "khazina_summary": _tpl_khazina_summary,
    "workshop_accounts": _tpl_workshop_accounts,
    "balance_tree": _tpl_balance_tree,
    "trial_balance": _tpl_trial_balance,
    "financial_position": _tpl_financial_position,
    "income_statement": _tpl_income_statement,
    "cash_flow": _tpl_cash_flow,
    "equity_changes": _tpl_equity_changes,
    "fs_notes": _tpl_fs_notes,
    "fs_full": _tpl_fs_full,
    "zakat_calc": _tpl_zakat_calc,
    "coa_list": _tpl_coa_list,
    "models_catalog": _tpl_models_catalog,
    "models_received": _tpl_models_received,
    "models_received_photos": _tpl_models_received_photos,
    "dossier_models": _tpl_dossier_models,
    "invoice_models": _tpl_invoice_models,
    "set_purchase_models": _tpl_set_purchase_models,
    "tax_line_photos": _tpl_tax_line_photos,
    "set_purchase_line_photos": _tpl_set_purchase_line_photos,
    "supply_models": _tpl_supply_models,
    "model_order": _tpl_model_order,
    "orders_production": _tpl_orders_production,
    "dash_panel": _tpl_dash_panel,
    "italian_statement": _tpl_italian,
    "model_photos": _tpl_model_photos,
    "panel_photos": _tpl_panel_photos,
    "aging": _tpl_aging,
    "day_close": _tpl_day_close,
    "stock_aging": _tpl_stock_aging,
    "model_profit": _tpl_model_profit,
    "dossier": _tpl_dossier,
    "doc_edits": _tpl_doc_edits,
    "customer_board": _tpl_customer_board,
    "scrap_karat": _tpl_scrap_karat,
    "party_group": _tpl_party_group,
    "party_groups_all": _tpl_party_groups_all,
    # 5.0.1: صورة الشاشة — الجدول كما يُرى (بحثٌ أو ترشيحٌ لا يعرفه قالب)
    "screen_view": _tpl_screen_view,
    # 5.2.4: «المبيعات» — أطقم فواتير مختارة وأين صارت
    "sales_sets": _tpl_sales_sets,
    # 5.2.5: فواتير مختارة من الكشف في فاتورةٍ واحدة — عرضٌ فقط
    "invoices_combined": _tpl_invoices_combined,
    "invoices_models_combined": _tpl_invoices_models_combined,
    # 5.12.12: إنتاج العمال — المصنّعون والمركّبون
    "worker_production": _tpl_worker_production,
    # 5.12.27: بطاقة الطقم — صورته كبيرةً وتحتها لوحة بياناته
    "set_card": _tpl_set_card,
    # 5.12.15: ملخص قسم التصنيع
    "mfg_dept_summary": _tpl_mfg_dept_summary,
}

DOC_LABELS = {
    "invoices": "فاتورة/مرتجع", "vouchers": "سند قبض/صرف",
    "purchases": "فاتورة مشتريات", "tax_sales": "فاتورة ضريبية/إشعار دائن",
    "set_purchases": "مشتريات ضريبية/مرتجع",
    "melting_ops": "صب وتصفية",
    "fixing_ops": "تسكير", "manual": "قيد يومية",
    "work_orders": "فاتورة وارد", "opening_entry": "أرصدة افتتاحية",
    "workshop_losses": "سند خزينة التصنيع (صرف/قبض)",
}


def build_html(doc_type, doc_id, **kw):
    """يبني مستند HTML كاملاً من قاعدة البيانات (لمحرك Qt)."""
    with drawing(layouts="one"):
        return read_first(
            lambda conn: _render(_html, conn, doc_type, doc_id, kw))


def _html(conn, doc_type, doc_id, **kw):
    if doc_type == "screen_view":
        return _tpl_screen_view(conn, 0, kw.get("view"),
                                kw.get("title") or "",
                                kw.get("note") or "")
    if doc_type == "statement":
        html = _tpl_statement(conn, doc_id, kw.get("date_from"),
                              kw.get("date_to"), _karat_kw(kw),
                              kw.get("rows"), kw.get("op_label") or "",
                              kw.get("diamonds"))
    elif doc_type == "balances":
        html = _tpl_balances(conn, doc_id, kw.get("rows") or [],
                             kw.get("show") or "both")
    elif doc_type == "customer_analytics":
        html = _tpl_customer_analytics(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("visible"), kw.get("expanded"),
            _karat_kw(kw), kw.get("mode") or "detail",
            kw.get("merged"), kw.get("side") or "sale")
    elif doc_type in ("mfg_target", "mfg_salary", "mfg_summary"):
        html = _tpl_mfg(conn, doc_id, kw.get("period"),
                        kw.get("targets"), kw.get("salaries"),
                        doc_type)
    elif doc_type == "turnover":
        html = _tpl_turnover(conn, doc_id, kw.get("date_from"),
                             kw.get("date_to"))
    elif doc_type == "khazina_summary":
        html = _tpl_khazina_summary(conn, doc_id, kw.get("date_from"),
                                    kw.get("date_to"))
    elif doc_type == "aging":
        html = _tpl_aging(conn, doc_id,
                          kw.get("entity_type", "customer"),
                          kw.get("as_of"), kw.get("dim", "both"),
                          kw.get("only"))
    elif doc_type in ("tax_sales_register", "purchases_register"):
        if doc_type == "tax_sales_register":
            html = _tpl_tax_sales_register(
                conn, doc_id, kw.get("date_from"), kw.get("date_to"),
                kw.get("q") or "", kw.get("kind"))
        else:
            html = _tpl_purchases_register(
                conn, doc_id, kw.get("date_from"), kw.get("date_to"))
    elif doc_type == "day_close":
        html = _tpl_day_close(conn, doc_id, kw.get("date"))
    elif doc_type == "model_profit":
        html = _tpl_model_profit(conn, doc_id, kw.get("rows"),
                                 kw.get("date_to"), None,
                                 kw.get("per_page"),
                                 kw.get("with_bg", False))
    elif doc_type == "dossier_models":
        html = _tpl_dossier_models(conn, doc_id, kw.get("date_from"),
                                   kw.get("date_to"),
                                   kw.get("per_page", 4),
                                   kw.get("with_bg", False),
                                   kw.get("min_count", 1))
    elif doc_type == "trial_balance":
        html = _tpl_trial_balance(conn, doc_id, kw.get("date_from"),
                                  kw.get("date_to"),
                                  kw.get("include_zero", False),
                                  kw.get("dim", "cash"),
                                  kw.get("max_level", 9))
    elif doc_type == "financial_position":
        html = _tpl_financial_position(conn, doc_id, kw.get("as_of"),
                                       kw.get("compare_to"))
    elif doc_type == "fs_notes":
        html = _tpl_fs_notes(conn, doc_id, kw.get("date_from"),
                             kw.get("date_to"), kw.get("compare", True))
    elif doc_type == "fs_full":
        html = _tpl_fs_full(conn, doc_id, kw.get("date_from"),
                            kw.get("date_to"), kw.get("compare", True),
                            kw.get("method", "indirect"))
    elif doc_type == "zakat_calc":
        html = _tpl_zakat_calc(conn, doc_id, kw.get("date_from"),
                               kw.get("date_to"),
                               kw.get("extra_add", 0.0),
                               kw.get("extra_ded", 0.0))
    elif doc_type == "equity_changes":
        html = _tpl_equity_changes(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("dim", "cash"))
    elif doc_type == "cash_flow":
        html = _tpl_cash_flow(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("method", "indirect"))
    elif doc_type == "income_statement":
        html = _tpl_income_statement(
            conn, doc_id, kw.get("date_from"), kw.get("date_to"),
            kw.get("compare", True), kw.get("show_accounts", False))
    elif doc_type == "customer_board":
        html = _tpl_customer_board(conn, doc_id, kw.get("date_from"),
                                   kw.get("date_to"),
                                   kw.get("side", "gold"),
                                   kw.get("account_ids"),
                                   kw.get("etype") or "customer")
    else:
        fn = BUILDERS.get(doc_type)
        if not fn:
            raise ValueError(f"لا يوجد قالب طباعة للنوع: {doc_type}")
        # كما في مسار المتصفح: القالب يأخذ ما يقبله من المعطيات
        try:
            import inspect
            params = set(inspect.signature(fn).parameters)
            extra = {k: v for k, v in kw.items() if k in params}
        except Exception:
            extra = {}
        html = fn(conn, doc_id, **extra) if extra else fn(conn, doc_id)
    # إطار خارجي كامل يحيط بالمستند ويمتد بعرض ورقة A4
    framed = (
        '<table class="frame" width="100%" height="100%" cellspacing="0"'
        ' cellpadding="8"><tr><td class="framecell" width="100%" valign="top">'
        f'{mark_table_heads(en(html))}</td></tr></table>')
    # محرك Qt يعرف الخط المرفق بعد تسجيله في التطبيق — فالاسم يكفيه
    from services import print_fonts
    css = BASE_CSS.replace("@FAMILY@", print_fonts.family_css())
    return (f"<html dir='rtl'><head><meta charset='utf-8'>{css}</head>"
            f"<body dir='rtl'><div class='doc'>{framed}</div></body></html>")


def _document(html, printer=None):
    """يبني مستند الطباعة.

    **مهم**: ضبط `setPageSize`/`setTextWidth` يجب أن يتم بعد أن تعرف
    الطابعة أبعادها الفعلية — أي داخل `paintRequested` في نافذة
    المعاينة، لا قبلها. لذلك يُمرَّر `printer` هنا فقط عند توفّره
    فعلياً بأبعاده النهائية.
    """
    doc = QtGui.QTextDocument()
    doc.setDocumentMargin(0)
    opt = QtGui.QTextOption()
    opt.setTextDirection(QtCore.Qt.RightToLeft)
    doc.setDefaultTextOption(opt)
    doc.setHtml(html)
    if printer is not None:
        _fit_to_printer(doc, printer)
    return doc


def _fit_to_printer(doc, printer):
    """يُلائم المستند مع مساحة الورقة القابلة للطباعة.

    **مهم**: يُضبط `setPageSize` وحده. ضبط `setTextWidth` معه يتعارض
    ويجعل المحرك يقيّد عرض التخطيط فيخرج المستند أضيق من الورقة —
    وهي علة تقلّص القوالب.
    """
    try:
        rect = printer.pageRect()
        doc.setPageSize(QtCore.QSizeF(rect.width(), rect.height()))
    except Exception:
        pass


def _printer(landscape=False):
    p = QtPrintSupport.QPrinter(QtPrintSupport.QPrinter.HighResolution)
    p.setPageSize(QtPrintSupport.QPrinter.A4)
    p.setOrientation(QtPrintSupport.QPrinter.Landscape if landscape
                     else QtPrintSupport.QPrinter.Portrait)
    # هوامش صغيرة جداً: الإطار الخارجي يوفّر الهامش البصري بنفسه
    p.setPageMargins(5, 5, 5, 5, QtPrintSupport.QPrinter.Millimeter)
    return p


_BG_DOCS = {"model_photos", "models_received_photos", "panel_photos",
            "dossier_models", "model_order", "model_profit"}


def preview_document(parent, doc_type, doc_id, landscape=None, **kw):
    """**المعاينة الافتراضية للنظام كله — عبر المتصفح.**

    كل استدعاء للمعاينة في أي شاشة يمرّ من هنا، فيُفتح المستند في
    المتصفح الافتراضي بتنسيق كامل (عرض الورقة · الاتجاه العربي ·
    الأعمدة المنتظمة) بدل محرك Qt المحدود.

    إن تعذّر فتح المتصفح لأي سبب، يُرجع النظام تلقائياً إلى معاينة Qt
    حتى لا تتعطّل الطباعة.
    """
    # 5.0.1: الورقة ما تعرضه الشاشة — جدولٌ رشّحه البحث يُطبع كما هو
    doc_type, doc_id, kw = as_shown(parent, doc_type, doc_id, kw)
    # 4.96: عارض الطباعة (نافذة النظام بمحرّك ويندوز) — وبدونه المعاينة
    # الاحتياطية داخل النظام (Qt) لا المتصفح الافتراضي
    from services import browser_print, print_viewer
    if print_viewer.available():
        # 5.12.46: صفحات الصور تُبنى في خيطٍ جانبي — كانت تجمّد الشاشة
        # ثوانيَ (تقرير الأداء: 4.3 ث في صور الموديلات)
        if doc_type in _BG_DOCS and parent is not None:
            try:
                from pathlib import Path as _P
                from ui.widgets.common import run_bg
                ok, path, ex = run_bg(
                    lambda: browser_print.write_page(doc_type, doc_id, **kw),
                    parent=parent, text="جارٍ تجهيز صفحة الصور…",
                    stage="طباعة الصور", timeout=900.0)
                if ok and path and not ex and print_viewer.launch(_P(path)):
                    return True
            except Exception:
                pass
        try:
            browser_print.open_document(doc_type, doc_id, **kw)
            return True
        except Exception:
            pass
    try:
        return qt_preview_document(parent, doc_type, doc_id, landscape, **kw)
    except Exception:
        browser_print.open_document(doc_type, doc_id, **kw)
        return True


def qt_preview_document(parent, doc_type, doc_id, landscape=None, **kw):
    """معاينة Qt الاحتياطية (تُستخدم فقط إن تعذّر فتح المتصفح)."""
    html = build_html(doc_type, doc_id, **kw)
    wide = doc_type in ("statement", "journal", "manual", "balances",
                        "turnover", "aging",
                        "day_close", "mfg_target", "mfg_salary",
                        "customer_board", "trial_balance",
                        "equity_changes", "doc_edits", "scrap_karat")
    printer = _printer(wide if landscape is None else landscape)
    dlg = QtPrintSupport.QPrintPreviewDialog(printer, parent)
    dlg.setWindowTitle("معاينة قبل الطباعة")
    dlg.resize(1000, 720)

    def _render(pr):
        d = _document(html)
        _fit_to_printer(d, pr)
        d.print_(pr)

    dlg.paintRequested.connect(_render)
    return dlg.exec_()


def print_document(parent, doc_type, doc_id, **kw):
    """يفتح نافذة طباعة النظام مباشرةً (بلا معاينة Qt).

    يتجاوز مشاكل `QPrintPreviewDialog` تماماً: تُبنى الوثيقة وتُلاءم
    مع أبعاد الطابعة **بعد** أن يؤكد المستخدم اختيار الطابعة.
    """
    doc_type, doc_id, kw = as_shown(parent, doc_type, doc_id, kw)
    # 4.96: في عارض الطباعة — نافذة الطباعة الكاملة تُفتح مع الورقة
    # (الطابعة · النسخ · الصفحات · الهوامش · PDF) بمحرّكٍ يرسم القالب كما
    # صُمّم؛ ومحرّك Qt احتياطٌ لجهازٍ بلا عارض
    from services import browser_print, print_viewer
    if print_viewer.available():
        try:
            browser_print.open_document(doc_type, doc_id, auto_print=True,
                                        **kw)
            return True
        except Exception:
            pass
    html = build_html(doc_type, doc_id, **kw)
    printer = _printer(doc_type in ("statement", "journal", "manual",
                                    "balances", "scrap_karat"))
    dlg = QtPrintSupport.QPrintDialog(printer, parent)
    dlg.setWindowTitle("الطباعة المباشرة")
    if dlg.exec_() == QtWidgets.QDialog.Accepted:
        doc = _document(html)
        _fit_to_printer(doc, printer)
        doc.print_(printer)
        return True
    return False


def export_pdf(doc_type, doc_id, path, **kw):
    """يصدّر المستند ملف PDF بجودة طباعة."""
    html = build_html(doc_type, doc_id, **kw)
    printer = _printer(doc_type in ("statement", "journal", "manual", "balances"))
    printer.setOutputFormat(QtPrintSupport.QPrinter.PdfFormat)
    printer.setOutputFileName(str(path))
    doc = _document(html)
    _fit_to_printer(doc, printer)
    doc.print_(printer)
    return str(path)


def export_pdf_dialog(parent, doc_type, doc_id, suggested="مستند", **kw):
    """يسأل المستخدم عن مسار الحفظ ثم يصدّر PDF."""
    path, _ = QtWidgets.QFileDialog.getSaveFileName(
        parent, "حفظ المستند بصيغة PDF", f"{suggested}.pdf", "PDF (*.pdf)")
    if not path:
        return None
    return export_pdf(doc_type, doc_id, path, **kw)
