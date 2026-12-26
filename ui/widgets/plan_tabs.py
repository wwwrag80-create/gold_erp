# -*- coding: utf-8 -*-
"""أقسام الشاشة بحسب خطة الحساب (5.12.102).

الشاشة التي في داخلها شاشات (القوائم المالية، التحليل والدراسات، …) لا
يظهر من تبويباتها إلا ما اختاره المدير العام للحساب — كما لا يظهر في
سهمها. وبلا خطة (المدير · الحساب المحلي) أو بخطةٍ كاملة: كل التبويبات."""


def apply(tabs, parent, labels):
    """يُخفي من `tabs` ما لم يُختر من أقسام `parent` — `labels` أسماؤها
    الكاملة بترتيب التبويبات."""
    from services import plan
    try:
        ok = set(plan.sections(parent))
    except Exception:                                # noqa: BLE001
        return
    known = set(plan.SUB_SCREENS.get(parent, ()))
    shown = []
    for i, label in enumerate(labels):
        on = label in ok or label not in known
        tabs.setTabVisible(i, on)
        if on:
            shown.append(i)
    if shown and tabs.currentIndex() not in shown:
        tabs.setCurrentIndex(shown[0])
    # قسمٌ واحد: لا شريط تبويباتٍ فوقه — الشاشة هي هو
    tabs.tabBar().setVisible(len(shown) != 1)
