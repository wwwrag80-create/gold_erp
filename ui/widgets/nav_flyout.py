# -*- coding: utf-8 -*-
"""نافذةٌ جانبية بشاشات المجموعة — تُفتح على يسار القائمة (5.12.7).

كان النقر على السهم الذهبي بجانب مجموعةٍ (أو شاشةٍ في داخلها أقسام)
يفتح ما تحتها **أسفلها** في القائمة نفسها، فتطول القائمة وتتزحزح بنودها.
الآن يفتح **نافذةً صغيرة على يسار القائمة** — بمحاذاة البند — فيها
شاشاتها بأيقوناتها:
  * النقر على شاشةٍ فيها يفتحها كما لو نُقرت في القائمة، وتُغلق النافذة.
  * وما في داخله شاشاتٌ أخرى يحمل سهماً، ونقره يفتح نافذته على يسار هذه.
  * النقر خارجها أو Esc يغلقها.
* الزر الأيمن على شاشةٍ فيها (أو على عنوانها) يعيد تسميتها أو يرجعها
  لاسمها الأصلي — ويُحفظ في ترتيب القائمة كما لو سُمّيت في القائمة.
* ومنه أيضاً (5.12.9): ▲ أعلى · ▼ أسفل · «⇄ نقل إلى…» أي مجموعةٍ أو شاشة
  (أو القائمة الرئيسية) · «↺ مكانها الأصلي».
والقائمة نفسها لا تنفتح أسفل البند بعد اليوم.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import theme

WIDTH = 270                                # المعتاد — ويتسع لأطول اسم
MAX_WIDTH = 460
NAV_KEY_ROLE = QtCore.Qt.UserRole + 1      # كما في `main_window`
NAV_SUB_ROLE = QtCore.Qt.UserRole + 2
NAV_PLAN_ROLE = QtCore.Qt.UserRole + 3


def _tok():
    try:
        return theme.palette(theme.current_theme())
    except Exception:
        return theme.LIGHT


def visible_children(item):
    out = []
    for i in range(item.childCount()):
        ch = item.child(i)
        if not ch.isHidden():
            out.append(ch)
    return out


class NavFlyout(QtWidgets.QFrame):
    """نافذة شاشات بندٍ واحد. `on_pick(item)` يُستدعى بالبند المختار."""

    def __init__(self, tree, item, on_pick, owner=None):
        super().__init__(tree.window(), QtCore.Qt.Popup
                         | QtCore.Qt.FramelessWindowHint)
        self.setObjectName("navFlyout")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        self.setLayoutDirection(tree.layoutDirection())
        self._tree, self._item, self._on_pick = tree, item, on_pick
        self._owner = owner              # النافذة الأب (للنوافذ المتداخلة)
        self._child = None
        tk = _tok()
        # «فنية»: عنوانٌ غامق واضح وحافّةٌ رقيقة فاتحة بلا إطار (5.12.148)
        art = theme.clear() and not theme.is_dark()
        head = tk["ink"] if art else tk["gold"]
        edge = tk["line"] if art else tk["goldEdge2"]
        self.setStyleSheet(
            f"QFrame#navFlyout {{ background: {tk['surface']};"
            f" border: 1.5px solid {edge}; border-radius: 10px; }}"
            f" QLabel#navFlyTitle {{ color: {head}; font-weight: bold;"
            f" padding: 6px 10px 4px 10px; background: transparent; }}"
            f" QToolButton {{ text-align: right; padding: 7px 10px;"
            f" border: none; border-radius: 7px; color: {tk['ink']};"
            f" background: transparent; }}"
            f" QToolButton:hover {{ background: {tk['goldSoft']}; }}"
            f" QToolButton[cur=\"1\"] {{ background: {tk['goldSel']};"
            f" font-weight: bold; }}")
        from ui.widgets import nav_icons
        fine = nav_icons.art()
        if fine:             # «فنية» (5.12.149): مجسّم كل شاشة، وخيطٌ تحتها
            self.setStyleSheet(
                self.styleSheet()
                + f" QToolButton {{ padding: 2px 10px; border-radius: 9px;"
                  f" border-bottom: 1px solid {tk['grid']}; }}"
                  f" QToolButton[cur=\"1\"] {{ border-right: 4px solid"
                  f" {tk['goldBright']}; }}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 8)
        lay.setSpacing(1)
        title = QtWidgets.QLabel(item.text(0))
        title.setObjectName("navFlyTitle")
        self.title = title
        if renamable(item):
            title.setToolTip("الزر الأيمن: إعادة تسمية")
            title.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            title.customContextMenuRequested.connect(
                lambda _p, it=item: self._menu(it))
        f = title.font()
        f.setBold(True)
        title.setFont(f)
        lay.addWidget(title)
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setStyleSheet(f"color: {tk['line2']};")
        lay.addWidget(line)
        # الشاشات في منطقة تمرير: مجموعةٌ أطول من الشاشة تُمرَّر ولا تُقصّ
        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        inner = QtWidgets.QWidget()
        inner.setStyleSheet("background: transparent;")
        self._inner = inner
        il = QtWidgets.QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(1)
        self._scroll.setWidget(inner)
        lay.addWidget(self._scroll)
        self._head_h = title.sizeHint().height() + 14
        cur = tree.currentItem()
        self.buttons = []
        for ch in visible_children(item):
            kids = bool(visible_children(ch))
            b = QtWidgets.QToolButton()
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                            QtWidgets.QSizePolicy.Fixed)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setText(ch.text(0) + ("   ◂" if kids else ""))
            ic = ch.icon(0)
            if not ic.isNull():
                b.setIcon(ic)
                b.setIconSize(QtCore.QSize(42, 28) if fine
                              else QtCore.QSize(18, 18))
            if ch is cur:
                b.setProperty("cur", "1")
            tip = ch.toolTip(0)
            if renamable(ch):
                tip = (tip + "\n" if tip else "") + "الزر الأيمن: إعادة تسمية"
                b.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
                b.customContextMenuRequested.connect(
                    lambda _p, it=ch: self._menu(it))
            if tip:
                b.setToolTip(tip)
            b._nav_item = ch
            b._has_kids = kids
            b.clicked.connect(lambda _c=False, btn=b: self._clicked(btn))
            il.addWidget(b)
            self.buttons.append(b)
        if not self.buttons:
            empty = QtWidgets.QLabel("لا شاشات هنا")
            empty.setStyleSheet(f"color: {tk['muted']}; padding: 8px;")
            il.addWidget(empty)
        il.addStretch(1)
        self.fit_height(10000)

    def fit_height(self, max_h):
        """ارتفاعٌ بقدر الشاشات — ولا يتجاوز `max_h` (والباقي يُمرَّر)."""
        # بعد تطبيق النمط (الحشو والخط) — وإلا قيس الزرّ أصغر مما يُرسم
        self.ensurePolished()
        self._inner.ensurePolished()
        for b in self.buttons:
            b.ensurePolished()
        self._inner.layout().invalidate()
        need = self._inner.layout().sizeHint().height() + 10
        room = max(80, int(max_h) - self._head_h - 16)
        self._scroll.setFixedHeight(min(need, room))
        # 5.12.127: والعرض بقدر أطول اسم شاشةٍ فيها — فلا يُقصّ اسم
        wide = max([b.sizeHint().width() for b in self.buttons]
                   + [self.title.sizeHint().width()])
        bar = self._scroll.verticalScrollBar().sizeHint().width() \
            if need > room else 0
        self.setFixedWidth(min(MAX_WIDTH, max(WIDTH, wide + bar + 18)))
        self.adjustSize()

    # ── الاختيار ──
    def _clicked(self, btn):
        ch = btn._nav_item
        if btn._has_kids and not self._screen(ch):
            return self.open_child(btn)
        if btn._has_kids:
            # شاشةٌ بأقسام: نقرها يفتحها، وأقسامها بنقر سهمها (يمين/يسار)
            pos = btn.mapFromGlobal(QtGui.QCursor.pos())
            arrow_zone = (pos.x() < 36 if self.isRightToLeft()
                          else pos.x() > btn.width() - 36)
            if arrow_zone:
                return self.open_child(btn)
        self.close_all()
        self._on_pick(ch)

    # ── إعادة التسمية ──
    def _menu(self, item):
        from ui.widgets import nav_tools
        tree = self._tree
        m = QtWidgets.QMenu(self)
        m.setLayoutDirection(self.layoutDirection())
        a1 = m.addAction("✎ إعادة تسمية…")
        orig = original_name(item)
        a2 = m.addAction("⟲ الاسم الأصلي")
        a2.setEnabled(bool(orig) and not is_group(item)
                      and item.text(0) != orig)
        m.addSeparator()
        up = m.addAction("▲ أعلى")
        dn = m.addAction("▼ أسفل")
        nav_tools.add_move_menu(m, tree, item,
                                after=lambda: self._after_move(item))
        home_fn = getattr(tree, "_nav_home", None)
        is_home = getattr(tree, "_nav_is_home", None)
        home = m.addAction("↺ مكانها الأصلي")
        try:
            home.setEnabled(callable(home_fn) and not (
                callable(is_home) and is_home(item)))
        except Exception:
            home.setEnabled(False)
        got = m.exec_(QtGui.QCursor.pos())
        if got is a1:
            self.rename(item)
        elif got is a2:
            self.rename(item, to=orig)
        elif got in (up, dn):
            cur = tree.currentItem()
            moved = nav_tools.move(tree, item, -1 if got is up else 1,
                                   lambda x: renamable(x))
            if cur is not None:
                tree.setCurrentItem(cur)
            if moved:
                self._after_move(item)
        elif got is home and callable(home_fn):
            if home_fn(item):
                self._after_move(item)

    def _after_move(self, item):
        """بعد النقل: تُعاد النافذة مفتوحةً حيث يُرى البند في مكانه الجديد
        (مجموعته في القائمة) — أو تُغلق إن صار في القائمة الرئيسية."""
        tree = self._tree
        top = self
        while top._owner is not None:
            top = top._owner
        anchor = top._item
        self.close_all()
        try:
            tree.viewport().update()
            dest = item
            while dest is not None and dest.parent() is not None:
                dest = dest.parent()
            target = dest if (dest is not None and dest is not item) else (
                anchor if anchor.parent() is None
                and visible_children(anchor) else None)
            if target is not None:
                QtCore.QTimer.singleShot(0, lambda: open_for(tree, target))
        except RuntimeError:
            pass

    def rename(self, item, to=None):
        """يعيد تسمية البند في القائمة نفسها (فيُحفظ في ترتيبها) ثم يعيد
        فتح النافذة بالاسم الجديد. `to` اسمٌ مباشر بلا سؤال."""
        tree = self._tree
        top = self
        while top._owner is not None:
            top = top._owner
        anchor = top._item
        self.close_all()               # النافذة المنبثقة لا تبقى فوق السؤال
        try:
            if to is not None:
                item.setText(0, to)
                done = True
            else:
                from ui.widgets import nav_tools
                done = nav_tools.rename(tree.window(), item,
                                        original_name(item))
        except RuntimeError:
            return False
        if done:
            try:
                tree.viewport().update()
                QtCore.QTimer.singleShot(0, lambda: open_for(tree, anchor))
            except RuntimeError:
                pass
        return bool(done)

    @staticmethod
    def _screen(item):
        """البند شاشةٌ تُفتح (لا عنوان مجموعة)؟"""
        try:
            idx = item.data(0, QtCore.Qt.UserRole)
        except RuntimeError:
            return False
        return idx is not None and idx >= 0

    def open_child(self, btn):
        if self._child is not None:
            try:
                self._child.close()
            except RuntimeError:
                pass
        fly = NavFlyout(self._tree, btn._nav_item, self._on_pick, owner=self)
        self._child = fly
        g = btn.mapToGlobal(QtCore.QPoint(0, 0))
        place(fly, QtCore.QRect(self.mapToGlobal(QtCore.QPoint(0, 0)),
                                self.size()), g.y(),
              self.isRightToLeft())
        fly.show()
        return fly

    def close_all(self):
        w = self
        while w is not None:
            nxt = w._owner
            try:
                w.close()
            except RuntimeError:
                pass
            w = nxt

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(e)


def is_group(item):
    try:
        idx = item.data(0, QtCore.Qt.UserRole)
    except RuntimeError:
        return False
    return idx is None or idx < 0


def renamable(item):
    """الشاشات والمجموعات تُسمّى — أقسام الشاشة الثابتة لا (كما في القائمة)."""
    try:
        return not item.data(0, NAV_SUB_ROLE)
    except RuntimeError:
        return False


def original_name(item):
    key = str(item.data(0, NAV_KEY_ROLE) or "")
    # شاشةٌ ظهر منها قسمٌ واحد (خطة الحساب): اسمها اسمه
    key = str(item.data(0, NAV_PLAN_ROLE) or "") or key
    return key.replace("::group::", "") if key.startswith("::group::") else key


def place(fly, beside, top, rtl=True):
    """يضع النافذة بجانب المستطيل `beside` (عالمياً): على يساره بالعربية —
    وعلى يمينه إن لم يتّسع اليسار — وتبقى داخل الشاشة."""
    scr = QtWidgets.QApplication.screenAt(beside.center())
    area = (scr.availableGeometry() if scr is not None else
            QtWidgets.QApplication.desktop().availableGeometry())
    try:
        fly.fit_height(area.height() - 12)
    except Exception:
        fly.adjustSize()
    w, h = fly.width(), fly.sizeHint().height()
    fly.resize(w, h)
    if rtl:
        x = beside.left() - w - 2
        if x < area.left():
            x = beside.right() + 2
    else:
        x = beside.right() + 2
        if x + w > area.right():
            x = beside.left() - w - 2
    y = min(max(top - 6, area.top()), max(area.top(), area.bottom() - h))
    fly.move(int(x), int(y))


def open_for(tree, item, on_pick=None):
    """يفتح نافذة شاشات `item` على يسار القائمة بمحاذاته. `on_pick`
    افتراضاً: تحديد البند في القائمة وإطلاق «نُقر» كأنه نُقر فيها."""
    if item is None or not visible_children(item):
        return None
    prev = getattr(tree, "_nav_flyout", None)
    if prev is not None:
        try:
            prev.close_all()
        except RuntimeError:
            pass

    def _pick(ch):
        try:
            tree.setCurrentItem(ch)
            tree.itemClicked.emit(ch, 0)
            tree.viewport().update()
        except RuntimeError:
            pass
    fly = NavFlyout(tree, item, on_pick or _pick)
    tree._nav_flyout = fly
    r = tree.visualItemRect(item)
    top = tree.viewport().mapToGlobal(r.topLeft()).y()
    beside = QtCore.QRect(tree.mapToGlobal(QtCore.QPoint(0, 0)), tree.size())
    place(fly, beside, top, tree.layoutDirection() == QtCore.Qt.RightToLeft)
    fly.show()
    return fly
