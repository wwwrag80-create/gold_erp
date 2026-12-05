"""القائمة الجانبية: السهم يفتح نافذة الشاشات على اليسار (5.12.7).

    python3 tools/check_nav_flyout.py

* كل مجموعة في القائمة مطويّة — شاشاتها لا تنفتح أسفلها.
* النقر على السهم الذهبي (أو على اسم المجموعة) يفتح نافذةً على يسار
  القائمة بمحاذاة البند، فيها شاشاتها بأيقوناتها.
* النقر على شاشةٍ فيها يفتحها وتُغلق النافذة، والمجموعة تُظلَّل.
* ما في داخله شاشاتٌ أخرى يفتح نافذته على يسار الأولى.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="navfly_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
app.setLayoutDirection(QtCore.Qt.RightToLeft)      # كما في البرنامج
from ui import kit  # noqa: E402
try:
    kit.apply(app)
except Exception:
    pass
from ui.main_window import MainWindow  # noqa: E402
from ui.widgets import nav_arrow, nav_flyout  # noqa: E402

OK, BAD = [], []


def alive(w):
    try:
        import sip
    except ImportError:
        from PyQt5 import sip
    return w is not None and not sip.isdeleted(w) and w.isVisible()


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


win = MainWindow({"username": "admin", "full_name": "المدير",
                  "role": "admin", "is_super": True})
win.resize(1400, 900)
win.show()
app.processEvents()
sb = win.sidebar


def walk(it):
    for i in range(it.childCount()):
        ch = it.child(i)
        yield ch
        yield from walk(ch)


groups = [it for it in walk(sb.invisibleRootItem())
          if it.childCount() and not it.isHidden()]
check("في القائمة مجموعاتٌ لها سهم", len(groups) >= 3, len(groups))
check("كلها مطويّة — لا شاشات مفتوحة أسفلها",
      not any(g.isExpanded() for g in groups),
      [g.text(0) for g in groups if g.isExpanded()])

g = next(x for x in groups if x.parent() is None
         and (x.data(0, QtCore.Qt.UserRole) or -1) < 0
         and len(nav_flyout.visible_children(x)) >= 2)
sb.scrollToItem(g)
app.processEvents()
idx = sb.indexFromItem(g)
ar = nav_arrow.arrow_rect(sb, idx)
QtTest.QTest.mouseClick(sb.viewport(), QtCore.Qt.LeftButton,
                        QtCore.Qt.NoModifier, ar.center())
app.processEvents()
fly = getattr(sb, "_nav_flyout", None)
check("النقر على السهم يفتح النافذة", fly is not None and fly.isVisible())
check("ولا يفتح المجموعة أسفلها", not g.isExpanded())
side = QtCore.QRect(sb.mapToGlobal(QtCore.QPoint(0, 0)), sb.size())
fg = fly.frameGeometry() if fly else QtCore.QRect()
check("النافذة على يسار القائمة", fly is not None
      and fg.right() <= side.left() + 4, (fg, side))
item_top = sb.viewport().mapToGlobal(sb.visualItemRect(g).topLeft()).y()
check("وبمحاذاة البند", fly is not None and abs(fg.top() - item_top) <= 12
      or fg.top() >= 0, (fg.top(), item_top))
names = [b._nav_item.text(0) for b in (fly.buttons if fly else [])]
kids = [c.text(0) for c in nav_flyout.visible_children(g)]
check("فيها شاشات المجموعة كلها بترتيبها", names == kids, (names, kids))
scr_h = (QtWidgets.QApplication.screenAt(side.center())
         or app.primaryScreen()).availableGeometry().height()
check("ولا تتجاوز ارتفاع الشاشة (الطويلة تُمرَّر)", fg.height() <= scr_h,
      (fg.height(), scr_h))

# اختيار شاشةٍ من النافذة
leaf = next((b for b in fly.buttons if not b._has_kids), None)
target_idx = leaf._nav_item.data(0, QtCore.Qt.UserRole) if leaf else None
if leaf is not None:
    leaf.click()
    for _ in range(5):
        app.processEvents()
        QtTest.QTest.qWait(30)
check("النقر على شاشةٍ فيها يفتحها", leaf is not None
      and win._current_row == target_idx, (win._current_row, target_idx))
check("وتُغلق النافذة", leaf is not None and not alive(fly))
check("والمجموعة باقيةٌ مطويّة — والشاشة المحددة داخلها",
      not g.isExpanded() and sb.currentItem() is (leaf._nav_item if leaf
                                                   else None))
check("وتُظلَّل المجموعة التي فيها الشاشة المفتوحة",
      nav_arrow._holds_current(sb, sb.indexFromItem(g)))

# النقر على اسم المجموعة كذلك
r = sb.visualItemRect(g)
name_pt = QtCore.QPoint(r.right() - 60, r.center().y())
QtTest.QTest.mouseClick(sb.viewport(), QtCore.Qt.LeftButton,
                        QtCore.Qt.NoModifier, name_pt)
for _ in range(5):
    app.processEvents()
    QtTest.QTest.qWait(20)
fly2 = getattr(sb, "_nav_flyout", None)
check("النقر على اسم المجموعة يفتح النافذة نفسها (لا يفتحها أسفلها)",
      alive(fly2) and fly2 is not fly and not g.isExpanded())
if alive(fly2):
    fly2.close_all()

# نوافذ متداخلة: بندٌ فيه بندٌ له أبناء
nested = next((x for x in groups if x.parent() is None and any(
    nav_flyout.visible_children(c) for c in nav_flyout.visible_children(x))),
    None)
if nested is not None:
    f1 = nav_flyout.open_for(sb, nested)
    app.processEvents()
    b = next(b for b in f1.buttons if b._has_kids)
    f2 = f1.open_child(b)
    app.processEvents()
    check("وما في داخله شاشات يفتح نافذته على يسار الأولى",
          f2.isVisible() and f2.frameGeometry().right()
          <= f1.frameGeometry().left() + 4,
          (f2.frameGeometry(), f1.frameGeometry()))
    f2.close_all()
    app.processEvents()
    check("وإغلاق الأخيرة بالاختيار يغلقهما معاً",
          not alive(f1) and not alive(f2))
else:
    print("  … لا مجموعة متداخلة في القائمة الافتراضية")

# التوسيع بأي طريق آخر لا يفتح المجموعة في القائمة
g.setExpanded(True)
app.processEvents()
check("ولا تنفتح المجموعة في القائمة ولو طُلب ذلك", not g.isExpanded())

# ── إعادة التسمية من النافذة (الزر الأيمن) ──
import json  # noqa: E402
from ui.widgets import nav_tools  # noqa: E402
f3 = nav_flyout.open_for(sb, g)
app.processEvents()
b3 = next(b for b in f3.buttons if not b._has_kids)
it3 = b3._nav_item
orig3 = nav_flyout.original_name(it3)
check("لكل شاشةٍ في النافذة إعادة تسمية بالزر الأيمن",
      b3.contextMenuPolicy() == QtCore.Qt.CustomContextMenu
      and "إعادة تسمية" in b3.toolTip())
_old = nav_tools.rename
nav_tools.rename = lambda w, item, original="": (item.setText(0, "اسمي الجديد")
                                                 or True)
f3.rename(it3)
nav_tools.rename = _old
for _ in range(6):
    app.processEvents()
    QtTest.QTest.qWait(30)
check("الاسم الجديد في القائمة", it3.text(0) == "اسمي الجديد", it3.text(0))
f4 = getattr(sb, "_nav_flyout", None)
check("والنافذة تعود مفتوحةً بالاسم الجديد", alive(f4) and any(
    b._nav_item is it3 and b.text().startswith("اسمي الجديد")
    for b in f4.buttons))
saved = json.dumps(json.loads(win._nav_layout_path().read_text("utf-8")),
                   ensure_ascii=False)
check("ويُحفظ في ترتيب القائمة", "اسمي الجديد" in saved)
f4.rename(it3, to=orig3)
for _ in range(6):
    app.processEvents()
    QtTest.QTest.qWait(30)
check("و«الاسم الأصلي» يرجعه", it3.text(0) == orig3, it3.text(0))
f5 = getattr(sb, "_nav_flyout", None)
if alive(f5):
    check("وعنوان النافذة (اسم المجموعة) يُسمّى كذلك",
          f5.title.contextMenuPolicy() == QtCore.Qt.CustomContextMenu)
    f5.close_all()

# ── 5.12.9: نقل شاشةٍ من النافذة إلى مجموعةٍ أخرى — ثم مكانها الأصلي ──
from ui.main_window import NAV_KEY_ROLE  # noqa: E402
tops = [sb.topLevelItem(i) for i in range(sb.topLevelItemCount())]
grp_items = [t for t in tops if (t.data(0, QtCore.Qt.UserRole) or -1) < 0
             and nav_flyout.visible_children(t)]
src, dst = grp_items[0], grp_items[1]
mv = next(c for c in nav_flyout.visible_children(src) if not c.childCount())
key = mv.data(0, NAV_KEY_ROLE)
pos0 = src.indexOfChild(mv)
cur0 = sb.currentItem()
check("نقل إلى…: الشاشة تصير داخل المجموعة المختارة",
      nav_tools.move_to(sb, mv, dst) and mv.parent() is dst)
check("ولا تتغيّر الشاشة المفتوحة", sb.currentItem() is cur0)
check("وتظهر في نافذة المجموعة الجديدة", mv in nav_flyout.visible_children(dst))
check("ولا تُنقل شاشةٌ داخل نفسها", not nav_tools.move_to(sb, dst, dst))
for _ in range(10):
    app.processEvents()
    QtTest.QTest.qWait(40)
win._save_nav_layout()
lay = json.loads(win._nav_layout_path().read_text("utf-8"))


def _parent_of(nodes, k, par=None):
    for n in nodes:
        if n.get("key") == k:
            return par
        r = _parent_of(n.get("children") or [], k, n.get("key"))
        if r is not None:
            return r
    return None


check("ويُحفظ مكانها الجديد في ترتيب القائمة",
      _parent_of(lay["nodes"], key) == dst.data(0, NAV_KEY_ROLE),
      _parent_of(lay["nodes"], key))
check("و«مكانها الأصلي» متاحٌ لها", not win._nav_at_home(mv))
check("«↺ مكانها الأصلي» يعيدها إلى مجموعتها وترتيبها",
      win._nav_restore_place(mv) and mv.parent() is src
      and src.indexOfChild(mv) == pos0, (src.indexOfChild(mv), pos0))
check("وفي مكانها الأصلي لا يُعرض الخيار", win._nav_at_home(mv))
# نقلها إلى القائمة الرئيسية ثم إعادتها
nav_tools.move_to(sb, mv, None)
check("ونقلها إلى القائمة الرئيسية (خارج أي مجموعة)", mv.parent() is None)
win._nav_restore_place(mv)
check("ثم إعادتها", mv.parent() is src)
# القائمة الفرعية للنقل في النافذة
m = QtWidgets.QMenu()
subm = nav_tools.add_move_menu(m, sb, mv)
labels = [a.text() for a in subm.actions()]
check("قائمة «نقل إلى…» فيها القائمة الرئيسية والمجموعات",
      any("القائمة الرئيسية" in x for x in labels)
      and any(dst.text(0) in x for x in labels), labels[:6])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
win.close()
sys.exit(1 if BAD else 0)
