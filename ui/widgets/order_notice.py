# -*- coding: utf-8 -*-
"""إشعار «هذا طلب» (5.12.97) — شريطٌ أصفر صغير أعلى النافذة.

يظهر لحظة إضافة سطرٍ لموديلٍ ينتظره عميل: في «الوارد من التصنيع»
(وصل ما طُلب)، وفي المبيعات والمرتجعات والمشتريات (خرج أو دخل) — بأسماء
كل من طلبه وما بقي لكلٍّ منهم. ومن استلم قطعته يخرج اسمه وحده
(`models.model_orders.waiting`).

لا يوقف العمل: لا زرّ «موافق»، ولا يأخذ المؤشر، ويختفي وحده.
"""
from ui import kit

STAY_MS = 9000


def text_for(model, entity_id=None, taking=0):
    from database.database import db
    from models import model_orders as mo
    with db(readonly=True) as conn:
        return mo.waiting_text(
            model, mo.waiting(conn, model, entity_id, taking))


def added(widget, model, entity_id, before, sale):
    """أُضيف الآن سطرٌ من `model`، و`before` موديلات ما سبقه في الفاتورة
    نفسها ولم يُرحَّل. في البيع يُحسب ذلك لعميلها — فلا يُنبَّه عمّا صار في
    يده؛ وفي الدخول لا يُحسب."""
    from models.models_catalog import canon_model
    model = str(model or "").strip()
    if not model:
        return ""
    key = canon_model(model)
    return show(widget, model, entity_id, sum(
        1 for m in before if canon_model(m) == key) if sale else 0)


def show(widget, model, entity_id=None, taking=0):
    """يعرض الإشعار إن كان للموديل من ينتظره — ويعيد نصه أو ""."""
    try:
        text = text_for(model, entity_id, taking)
    except Exception:                # الإشعار لا يعطّل إضافة السطر أبداً
        return ""
    bars = widget.__dict__.setdefault("_order_bars", {})
    from models.models_catalog import canon_model
    key = canon_model(model)
    # الموديل نفسه في سطرين: شريطه يتجدّد ولا يتكرّر فوق بعضه
    old = bars.pop(key, None)
    if old is not None:
        try:
            old.close()
        except RuntimeError:         # اختفى وحده قبل ذلك
            pass
    if not text:
        return ""
    bar = kit.notify(widget, text, "warning", ms=STAY_MS)
    if bar is not None:
        bar.setProperty("orderNotice", True)
        bars[key] = bar
    return text
