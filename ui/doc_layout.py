# -*- coding: utf-8 -*-
"""«نوع الفواتير المعتمد» (5.12.110) — مختصرة أو مفصّلة لكل الشاشات معاً.

من قائمة «⚙ عرض»: اختيارٌ واحد يجعل كل شاشةٍ على نوعه — فاتورة المبيعات
والمرتجعات، والمشتريات والمرتجعات (وقالبَي طباعتهما)، وإدخال التوريد،
وإدخال الأرصدة الافتتاحية. وتبقى لكل شاشةٍ خانتها «نوع الفاتورة/الإدخال»
تُغيَّر منها وحدها متى شاء المستخدم. والشاشات المفتوحة تتحوّل في الحال.

القيد واحدٌ في النوعين: المختصرة تُخفي الخانات والأعمدة لا أكثر.
"""
from PyQt5 import QtCore

BRIEF, FULL = "brief", "full"

# (المفتاح، قيمة المختصرة، قيمة المفصّلة) — كما تحفظها كل شاشة منذ أُضيفت
PREFS = (
    ("invoice_layout_sale", "simple", "full"),        # المبيعات والمرتجعات
    ("invoice_layout_purchase", "simple", "full"),    # المشتريات والمرتجعات
    ("supply_entry_kind", "normal", "detail"),        # التوريد
    ("opening_entry_kind", "brief", "detail"),        # الأرصدة الافتتاحية
)


class _Bus(QtCore.QObject):
    changed = QtCore.pyqtSignal()


_BUS = []


def bus():
    """إشارة «تغيّر النوع المعتمد» — تسمعها الشاشات المفتوحة."""
    if not _BUS:
        _BUS.append(_Bus())
    return _BUS[0]


def current():
    """`brief` أو `full` إن اتفقت الشاشات كلها — وإلا "" (لكلٍّ اختياره)."""
    from ui.widgets.common import load_pref
    got = {BRIEF if str(load_pref(k, f)) == b else FULL for k, b, f in PREFS}
    return got.pop() if len(got) == 1 else ""


def set_all(kind, username=""):
    """يجعل كل الشاشات على `kind` ويُعلم المفتوح منها."""
    from ui.widgets.common import save_pref
    if kind not in (BRIEF, FULL):
        raise ValueError(kind)
    for key, b, f in PREFS:
        save_pref(key, b if kind == BRIEF else f, username or "")
    bus().changed.emit()
