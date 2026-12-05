# -*- coding: utf-8 -*-
"""ترتيب شجرة القائمة بأوامر صريحة لا بالسحب وحده (5.6.0).

**الشكوى**: «لا يمكنني ترتيب الشاشات ولا دمج شاشةٍ مع شاشةٍ أسفلها ولا
تغيير أسمائها». كان الترتيب كله بالسحب والإفلات: والإفلات «فوق» بندٍ
يجعله داخله و«بين» بندين يجعله بجواره — فرقُ بضع نقاط في موضع الفأرة،
وفي القائمة العربية (من اليمين) يلتبس أكثر. والتسمية بنقرٍ مزدوج يفتح
الشاشة أيضاً.

فهنا أوامر لا تلتبس، تعمل على أي `QTreeWidget`:

  ▲ أعلى · ▼ أسفل      — بين أخواتها في المستوى نفسه
  ⇲ داخل التي فوقها    — تصير شاشةً داخل الشاشة (أو المجموعة) التي فوقها
  ⇱ إخراجها مستوىً     — تخرج من الشاشة التي هي فيها إلى جوارها
  ✎ إعادة تسمية        — بنافذةٍ صغيرة فيها الاسم الحالي
  ⟲ الاسم الأصلي

ويبقى السحب والإفلات لمن يحبّه. والبند يُنقل **بكائنه نفسه** (take ثم
insert) فتبقى بياناته وما يشير إليه من الشاشات كما هو.
"""
from PyQt5 import QtCore, QtGui, QtWidgets


def _siblings(tree, item):
    """(الأب أو None، موضعه بين أخواته)."""
    p = item.parent()
    if p is None:
        return None, tree.indexOfTopLevelItem(item)
    return p, p.indexOfChild(item)


def _take(tree, item):
    p, i = _siblings(tree, item)
    if p is None:
        return tree.takeTopLevelItem(i)
    return p.takeChild(i)


def _insert(tree, parent, pos, item):
    if parent is None:
        tree.insertTopLevelItem(pos, item)
    else:
        parent.insertChild(pos, item)


def _keep_open(item):
    """حالة الطيّ تضيع مع النقل — تُحفظ وتُعاد للبند وأبنائه."""
    state = []

    def walk(it):
        state.append((it, it.isExpanded()))
        for k in range(it.childCount()):
            walk(it.child(k))
    walk(item)
    return state


def _restore(state):
    for it, op in state:
        it.setExpanded(op)


def _count(tree, parent):
    return tree.topLevelItemCount() if parent is None else parent.childCount()


def _child(tree, parent, i):
    return tree.topLevelItem(i) if parent is None else parent.child(i)


def move(tree, item, delta, movable=None):
    """▲/▼ بين أخواتها — يتخطّى ما لا يُنقل (أقسام الشاشة الثابتة)."""
    if item is None:
        return False
    p, i = _siblings(tree, item)
    j = i + delta
    n = _count(tree, p)
    while 0 <= j < n and movable is not None and not movable(
            _child(tree, p, j)):
        j += delta
    if not 0 <= j < n:
        return False
    st = _keep_open(item)
    _take(tree, item)
    _insert(tree, p, j, item)
    _restore(st)
    tree.setCurrentItem(item)
    return True


def indent(tree, item, accepts=None):
    """⇲ تصير داخل البند الذي فوقها مباشرةً (آخر أبنائه)."""
    if item is None:
        return False
    p, i = _siblings(tree, item)
    if i <= 0:
        return False
    above = _child(tree, p, i - 1)
    if accepts is not None and not accepts(above):
        return False
    st = _keep_open(item)
    _take(tree, item)
    above.addChild(item)
    _restore(st)
    above.setExpanded(True)
    tree.setCurrentItem(item)
    return True


def outdent(tree, item):
    """⇱ تخرج من أبيها إلى جواره — بعده مباشرةً."""
    if item is None or item.parent() is None:
        return False
    p = item.parent()
    gp, pi = _siblings(tree, p)
    st = _keep_open(item)
    _take(tree, item)
    _insert(tree, gp, pi + 1, item)
    _restore(st)
    tree.setCurrentItem(item)
    return True


def rename(parent_w, item, original=""):
    """✎ نافذةٌ صغيرة بالاسم الحالي — الفارغ يُرجع الاسم الأصلي."""
    if item is None:
        return False
    name, ok = QtWidgets.QInputDialog.getText(
        parent_w, "إعادة تسمية",
        "الاسم الظاهر في القائمة:"
        + (f"\n(اسمها الأصلي: {original})" if original else ""),
        QtWidgets.QLineEdit.Normal, item.text(0))
    if not ok:
        return False
    name = " ".join(str(name).split())
    item.setText(0, name or original or item.text(0))
    return True


def menu(parent_w, tree, item, actions):
    """قائمة النقر الأيمن: `actions` = [(نص، دالة) أو None للفاصل]."""
    m = QtWidgets.QMenu(parent_w)
    for a in actions:
        if a is None:
            m.addSeparator()
            continue
        text, fn = a[0], a[1]
        act = m.addAction(text)
        act.triggered.connect(lambda _c=False, f=fn: f())
        if len(a) > 2 and not a[2]:
            act.setEnabled(False)
    m.exec_(QtGui.QCursor.pos())
    return m


# ══ 5.12.9: نقل بندٍ إلى أي مجموعةٍ أو شاشة — أو إلى مكانه الأصلي ══
_SUB_ROLE = QtCore.Qt.UserRole + 2     # أقسام الشاشة الثابتة (main_window)


def _is_sub(item):
    try:
        return bool(item.data(0, _SUB_ROLE))
    except RuntimeError:
        return True


def _inside(item, target):
    """هل `target` هو `item` أو أحد أبنائه؟ (لا يُنقل بندٌ داخل نفسه)."""
    t = target
    while t is not None:
        if t is item:
            return True
        t = t.parent()
    return False


def move_to(tree, item, target, pos=None):
    """ينقل البند داخل `target` (None = القائمة الرئيسية) — في `pos` أو
    آخراً. لا يغيّر الشاشة المحددة في القائمة."""
    if item is None or (target is not None and (_inside(item, target)
                                                or _is_sub(target))):
        return False
    if item.parent() is target:
        return False
    cur = tree.currentItem()
    st = _keep_open(item)
    _take(tree, item)
    n = _count(tree, target)
    if target is not None:
        # أقسام الشاشة الثابتة تبقى آخر أبنائها — يُدرج قبلها
        while n > 0 and _is_sub(target.child(n - 1)):
            n -= 1
    _insert(tree, target, n if pos is None else max(0, min(pos, n)), item)
    _restore(st)
    if cur is not None:
        try:
            tree.setCurrentItem(cur)
        except RuntimeError:
            pass
    return True


def add_move_menu(menu, tree, item, after=None):
    """قائمةٌ فرعية «⇄ نقل إلى…» فيها القائمة الرئيسية وكل مجموعةٍ وشاشة
    (بشجرتها) — النقر على أيٍّ منها ينقل البند داخلها."""
    sub = menu.addMenu("⇄ نقل إلى…")
    sub.setLayoutDirection(menu.layoutDirection())

    def go(target):
        if move_to(tree, item, target) and after is not None:
            after()
    top = sub.addAction("⌂ القائمة الرئيسية (خارج أي مجموعة)")
    top.setEnabled(item.parent() is not None)
    top.triggered.connect(lambda _c=False: go(None))
    sub.addSeparator()

    def build(m, parent, depth):
        n = _count(tree, parent)
        for i in range(n):
            t = _child(tree, parent, i)
            if t is None or t.isHidden() or _is_sub(t) or _inside(item, t):
                continue
            kids = [t.child(k) for k in range(t.childCount())
                    if not _is_sub(t.child(k)) and not t.child(k).isHidden()
                    and not _inside(item, t.child(k))]
            label = t.text(0)
            idx = t.data(0, QtCore.Qt.UserRole)
            group = idx is None or idx < 0
            if kids and depth < 3:
                sm = m.addMenu(("📁 " if group else "") + label)
                sm.setLayoutDirection(m.layoutDirection())
                a = sm.addAction(f"⇲ داخل «{label}»")
                a.setEnabled(item.parent() is not t)
                a.triggered.connect(lambda _c=False, x=t: go(x))
                sm.addSeparator()
                build(sm, t, depth + 1)
            else:
                a = m.addAction(f"⇲ داخل «{label}»")
                a.setEnabled(item.parent() is not t)
                a.triggered.connect(lambda _c=False, x=t: go(x))
    build(sub, None, 0)
    return sub
