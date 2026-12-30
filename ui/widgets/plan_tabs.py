# -*- coding: utf-8 -*-
"""أقسام الشاشة بحسب خطة الحساب (5.12.102).

الشاشة التي في داخلها شاشات (القوائم المالية، التحليل والدراسات، …) لا
يظهر من تبويباتها إلا ما اختاره المدير العام للحساب — كما لا يظهر في
سهمها. وبلا خطة (المدير · الحساب المحلي) أو بخطةٍ كاملة: كل التبويبات.

و5.12.143: كذلك أقسام باقي الشاشات (`plan.INNER`) — تبويباتٌ أو أنواع عملية."""


def apply(tabs, parent, labels):
    """يُخفي من `tabs` ما لم يُختر من أقسام `parent` — `labels` أسماؤها
    الكاملة بترتيب التبويبات."""
    from services import plan
    try:
        ok = set(plan.sections(parent))
    except Exception:                                # noqa: BLE001
        return
    known = set(plan.SUB_SCREENS.get(parent, ()))
    show(tabs, [label in ok or label not in known for label in labels])


def inner(tabs, parent, labels=None):
    """كـ`apply` لأقسام `plan.INNER` — `labels` أسماؤها بترتيب التبويبات، أو
    مجموعةُ أسماءٍ للتبويب الواحد (يظهر إن ظهر أحدها)."""
    from services import plan
    ok = set(plan.inner_sections(parent))
    show(tabs, [bool(ok & ({x} if isinstance(x, str) else set(x)))
                for x in (labels or plan.INNER[parent])])


def limit(combo, parent, labels):
    """أنواع العملية في قائمة الشاشة (بيع · مرتجع، قبض · صرف) بحسب الخطة:
    `labels` قاموس (قيمة البند ← اسم القسم). ونوعٌ واحد: لا يُفتح غيره."""
    from services import plan
    for value, label in labels.items():
        i = combo.findData(value)
        if i >= 0 and not plan.section_on(parent, label):
            combo.removeItem(i)


def show(tabs, flags):
    """يُظهر من التبويبات ما علامته في `flags` ويقف على أول ظاهرٍ إن كان
    الحالي مخفياً."""
    shown = []
    for i, on in enumerate(flags):
        tabs.setTabVisible(i, on)
        if on:
            shown.append(i)
    if shown and tabs.currentIndex() not in shown:
        tabs.setCurrentIndex(shown[0])
    # قسمٌ واحد: لا شريط تبويباتٍ فوقه — الشاشة هي هو
    tabs.tabBar().setVisible(len(shown) != 1)
