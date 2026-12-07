#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص الكلمات المقصوصة والمتداخلة في كل الشاشات (5.12.19).

    python3 tools/check_text_fit.py [--json مسار] [--sizes 1366x768,1600x900]

يبني دفتراً تجريبياً، ثم يفتح **كل شاشة وكل قسمٍ (تبويب) فيها** بمقاس
شاشة حاسوبٍ محمول وأكبر منه، ويقيس كل نصٍّ ظاهر بما يقوله Qt نفسه عن
المساحة التي يحتاجها — بخطّ ورقة الأنماط الفعلي (الخط المرفق نفسه الذي
على ويندوز) — ويقارنها بالمساحة التي أُعطيها:

* **رأس الجدول**: ارتفاع العنوان (سطر أو سطران) وعرضه.
* **خلايا الجدول**: ارتفاع الصف لنصّ الخلية (السطر المقصوص من أعلاه أو
  أسفله هو «الكلمات المتداخلة»)، وعرض الخلية حين لا تُختصر بنقاط.
* **الملصقات والأزرار وخانات الاختيار**: نصٌّ أعرض أو أطول من مكانه.
* **عناصر متراكبة**: عنصران ظاهران في المكان نفسه.

يخرج بقائمةٍ مرتّبة بالشاشة، ورمز خروجٍ غير صفري إن وُجد شيء.
"""
import argparse
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
_TMP = tempfile.mkdtemp(prefix="textfit_")
os.environ["JADEITE_DATA_DIR"] = _TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TOL = 2            # بكسل — فرقٌ أصغر منه لا يُرى
MAX_ROWS = 40      # صفوف كل جدول تُفحص (الظاهرة أولاً)


def _silence_dialogs():
    from PyQt5 import QtWidgets
    qmb = QtWidgets.QMessageBox
    for n in ("information", "warning", "critical", "about"):
        setattr(qmb, n, staticmethod(lambda *a, **k: qmb.Ok))
    qmb.question = staticmethod(lambda *a, **k: qmb.No)
    QtWidgets.QDialog.exec_ = lambda self, *a, **k: QtWidgets.QDialog.Rejected
    QtWidgets.QDialog.exec = QtWidgets.QDialog.exec_
    for n in ("getSaveFileName", "getOpenFileName"):
        setattr(QtWidgets.QFileDialog, n,
                staticmethod(lambda *a, **k: ("", "")))
    QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
    QtWidgets.QInputDialog.getItem = staticmethod(lambda *a, **k: ("", False))
    try:
        from services import browser_print
        browser_print.open_document = lambda *a, **k: None
    except Exception:
        pass


def _path(w, root):
    """اسمٌ مقروء للعنصر داخل الشاشة: أقرب عنوانٍ أو اسم كائن."""
    from PyQt5 import QtWidgets
    bits = []
    x = w
    while x is not None and x is not root and len(bits) < 4:
        name = x.objectName()
        if isinstance(x, QtWidgets.QGroupBox) and x.title():
            name = x.title()
        if name and not name.startswith("qt_"):
            bits.append(name)
        x = x.parentWidget()
    return " ‹ ".join(bits[:2]) or type(w).__name__


class Scanner:
    def __init__(self, app):
        self.app = app
        self.issues = []
        self.where = ""

    def add(self, kind, w, text, need, have, root):
        self.issues.append({
            "screen": self.where, "kind": kind,
            "widget": type(w).__name__, "path": _path(w, root),
            "text": str(text).replace("\n", " ⏎ ")[:70],
            "need": need, "have": have})

    # ── الجداول ──
    def table(self, v, root):
        from PyQt5 import QtCore, QtWidgets
        st = v.style()
        hh = v.horizontalHeader()
        model = v.model()
        if model is None:
            return
        cols = [c for c in range(model.columnCount())
                if not v.isColumnHidden(c) and v.columnWidth(c) > 4]
        if hh.isVisible():
            for c in cols:
                text = model.headerData(c, QtCore.Qt.Horizontal,
                                        QtCore.Qt.DisplayRole)
                if not text:
                    continue
                opt = QtWidgets.QStyleOptionHeader()
                opt.initFrom(hh)
                opt.text = str(text)
                opt.section = c
                opt.orientation = QtCore.Qt.Horizontal
                opt.textAlignment = hh.defaultAlignment()
                need = st.sizeFromContents(QtWidgets.QStyle.CT_HeaderSection,
                                           opt, QtCore.QSize(), hh)
                if need.height() > hh.height() + TOL:
                    self.add("رأس جدول: السطر مقصوص من أعلاه/أسفله", hh,
                             text, need.height(), hh.height(), root)
                if need.width() > hh.sectionSize(c) + TOL + 4:
                    self.add("رأس جدول: العنوان أعرض من عموده", hh, text,
                             need.width(), hh.sectionSize(c), root)
        rows = [r for r in range(model.rowCount()) if not v.isRowHidden(r)]
        rows = rows[:MAX_ROWS]
        elide_none = v.textElideMode() == QtCore.Qt.ElideNone
        for r in rows:
            rh = v.rowHeight(r)
            if rh <= 0:
                continue
            for c in cols:
                idx = model.index(r, c)
                if v.indexWidget(idx) is not None:
                    continue           # عنصرٌ داخل الخلية يُفحص وحده
                text = idx.data(QtCore.Qt.DisplayRole)
                if text in (None, ""):
                    continue
                text = str(text)
                opt = QtWidgets.QStyleOptionViewItem()
                opt.initFrom(v)
                opt.rect = v.visualRect(idx)
                f = idx.data(QtCore.Qt.FontRole)
                if f is not None:
                    opt.font = f
                if v.wordWrap():
                    opt.features |= QtWidgets.QStyleOptionViewItem.WrapText
                try:
                    need = v.itemDelegate(idx).sizeHint(opt, idx)
                except Exception:
                    continue
                if need.height() > rh + TOL:
                    self.add("خلية: النص أطول من ارتفاع الصف (يتداخل)", v,
                             text, need.height(), rh, root)
                elif elide_none and need.width() > v.columnWidth(c) + 6:
                    self.add("خلية: النص أعرض من عموده (يُقصّ)", v, text,
                             need.width(), v.columnWidth(c), root)

    # ── عنصرٌ واحد ──
    def widget(self, w, root):
        from PyQt5 import QtWidgets
        if isinstance(w, QtWidgets.QLabel):
            text = w.text()
            if not text or w.pixmap() is not None and not w.pixmap().isNull():
                return
            if w.wordWrap():
                need = w.heightForWidth(w.width())
                if need > w.height() + TOL:
                    self.add("ملصق: أسطره أطول من مكانه", w, text, need,
                             w.height(), root)
                return
            sh = w.sizeHint()
            if sh.width() > w.width() + TOL and w.width() > 0:
                self.add("ملصق: النص أعرض من مكانه (يُقصّ)", w, text,
                         sh.width(), w.width(), root)
            elif sh.height() > w.height() + TOL and w.height() > 0:
                self.add("ملصق: النص أطول من مكانه (يُقصّ)", w, text,
                         sh.height(), w.height(), root)
        elif isinstance(w, QtWidgets.QAbstractButton):
            # النصّ نفسه بخطّ الزر (لا الحشو المريح): المقصوص فعلاً وحده
            text = w.text().replace("&", "")
            if not text:
                return
            fm = w.fontMetrics()
            iw = w.iconSize().width() + 4 if not w.icon().isNull() else 0
            extra = 22 if isinstance(w, (QtWidgets.QCheckBox,
                                         QtWidgets.QRadioButton)) else 4
            need_w = max(fm.horizontalAdvance(x) for x in text.split("\n")) \
                + iw + extra
            need_h = fm.height() * (text.count("\n") + 1)
            if need_w > w.width() + TOL:
                self.add("زر: النص أعرض من الزر (يُقصّ)", w, text, need_w,
                         w.width(), root)
            elif need_h > w.height() + TOL:
                self.add("زر: النص أطول من الزر (يُقصّ)", w, text, need_h,
                         w.height(), root)
        elif isinstance(w, QtWidgets.QComboBox):
            text = w.currentText()
            if text:
                fm = w.fontMetrics()
                need = fm.horizontalAdvance(text) + 30
                if need > w.width() + TOL + 4:
                    self.add("قائمة اختيار: النص المختار أعرض منها", w, text,
                             need, w.width(), root)
        elif isinstance(w, QtWidgets.QTabBar):
            fm = w.fontMetrics()
            for i in range(w.count()):
                if not w.isTabVisible(i) if hasattr(w, "isTabVisible") \
                        else False:
                    continue
                text = w.tabText(i)
                need = fm.horizontalAdvance(text) + 16
                have = w.tabRect(i).width()
                if text and have > 0 and need > have + TOL:
                    self.add("تبويب: الاسم أعرض من التبويب", w, text, need,
                             have, root)

    def overlaps(self, parent, root):
        """عنصرا محتوى ظاهران يتراكبان في المكان نفسه."""
        from PyQt5 import QtWidgets
        # أجزاء العنصر المركّب الداخلية (خانة الرقم وأسهمها · قائمة
        # الاختيار وخانتها) ليست تراكباً
        if isinstance(parent, (QtWidgets.QAbstractSpinBox,
                               QtWidgets.QComboBox, QtWidgets.QLineEdit,
                               QtWidgets.QAbstractScrollArea)):
            return
        kinds = (QtWidgets.QLabel, QtWidgets.QAbstractButton,
                 QtWidgets.QLineEdit, QtWidgets.QComboBox,
                 QtWidgets.QAbstractSpinBox, QtWidgets.QAbstractItemView,
                 QtWidgets.QGroupBox)
        kids = [k for k in parent.children()
                if isinstance(k, kinds) and k.isVisible()
                and k.width() > 4 and k.height() > 4]
        for i, a in enumerate(kids):
            ga = a.geometry()
            for b in kids[i + 1:]:
                inter = ga.intersected(b.geometry())
                if inter.width() > 4 and inter.height() > 4:
                    ta = getattr(a, "text", lambda: "")()
                    tb = getattr(b, "text", lambda: "")()
                    if not (ta or tb):
                        continue
                    self.add("عنصران متراكبان", a, f"{ta} ⟷ {tb}",
                             f"{inter.width()}×{inter.height()}", "0", root)

    def scan(self, root, depth=0):
        from PyQt5 import QtWidgets
        if root is None or not root.isVisible():
            return
        ws = [root] + root.findChildren(QtWidgets.QWidget)
        seen_tabs = []
        for w in ws:
            if not w.isVisible() or w.width() <= 0 or w.height() <= 0:
                continue
            # النوافذ المنبثقة (تلميحات وقوائم) ليست من الشاشة
            if w.isWindow() and w is not root:
                continue
            if isinstance(w, QtWidgets.QTableView):
                self.table(w, root)
            else:
                self.widget(w, root)
            if w.children():
                self.overlaps(w, root)
            if isinstance(w, QtWidgets.QTabWidget):
                seen_tabs.append(w)
        # كل قسمٍ (تبويب) غير المفتوح: يُفتح ويُفحص ثم يُعاد
        if depth < 2:
            for tw in seen_tabs:
                cur = tw.currentIndex()
                for i in range(tw.count()):
                    if i == cur or not tw.isTabEnabled(i):
                        continue
                    try:
                        tw.setCurrentIndex(i)
                        self.settle()
                        self.scan(tw.widget(i), depth + 1)
                    except Exception:
                        pass
                try:
                    tw.setCurrentIndex(cur)
                    self.settle()
                except Exception:
                    pass

    def settle(self, n=4):
        for _ in range(n):
            self.app.processEvents()
            time.sleep(0.02)


def build_data():
    """دفترٌ صغيرٌ واقعي: عملاء وموردون بأسماء طويلة، أطقم، مبيعات، سندات،
    إنتاج عمال، وفواقد ورشة — فتمتلئ الجداول بما يشبه الحقيقة."""
    import datetime
    from database.database import db
    from models.entities import add_entity
    from models.inventory import create_work_orders_batch
    from models.invoices import create_sale
    from models.vouchers import create_voucher
    d = datetime.date.today()
    day = d.replace(day=1).isoformat()
    with db() as c:
        custs = [add_entity(c, n, "customer", username="admin") for n in (
            "مؤسسة الذهب الأبيض للمجوهرات والساعات الفاخرة", "عميل ثان",
            "محلات النخبة للذهب — الفرع الرئيسي")]
        add_entity(c, "مورد السبائك والذهب الخام المحدود", "supplier",
                   vat_number="300123456700003", username="admin")
        for n in ("أحمد عبدالله محمد", "سالم"):
            add_entity(c, n, "worker", username="admin", basic_salary=3000)
        create_work_orders_batch(c, [
            {"wo_no": f"TF{i:04d}", "gold": 12.5 + i, "small_stones": 1.0,
             "big_stones": 2.0, "wage_per_gram": 22.0,
             "model_no": f"MDL-{i % 7}"} for i in range(1, 31)], day, "admin")
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM work_orders WHERE work_order_no LIKE 'TF%'"
            " ORDER BY id")]
    for i in range(8):
        with db() as c:
            create_sale(c, custs[i % 3], [{"work_order_id": ids[i * 2]},
                                          {"work_order_id": ids[i * 2 + 1]}],
                        day, "admin", apply_vat=(i % 2 == 0))
    with db() as c:
        create_voucher(c, "receipt", day, "admin", entity_id=custs[0],
                       cash_amount=1500.0)
    try:
        from models import worker_production as wp
        per = d.strftime("%Y-%m")
        with db() as c:
            wp.save(c, per, "maker", [
                {"name": "أحمد عبدالله محمد", "issued": 100, "received": 20,
                 "work1": 50, "work2": 10, "wire": 12, "karat": 740}],
                8, 4, 750)
    except Exception:
        pass
    try:
        from models import workshop_losses as wl
        with db() as c:
            t = wl.loss_types(c)
            if t:
                wl.create_loss(c, t[0]["id"], 2.5, day, "admin")
    except Exception:
        pass


def run(sizes, scale=1.0):
    import main
    for _l, f in main.prepare_steps():
        f()
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from ui import theme
    if scale != 1.0:
        # كما يختاره المستخدم من الإعدادات — فتقرؤه كل الشاشات
        from ui.widgets.common import save_pref
        save_pref(theme.PREF_SCALE, str(scale))
    theme.apply(app)
    _silence_dialogs()
    build_data()
    from ui.main_window import MainWindow
    user = {"id": 1, "username": "admin", "full_name": "المحاسب",
            "role": "admin", "role_local": "accountant"}
    sc = Scanner(app)
    win = MainWindow(user)
    win.show()
    names = getattr(win, "_screen_keys", {})
    for (wd, ht) in sizes:
        win.resize(wd, ht)
        sc.settle(6)
        for idx in sorted(names):
            sc.where = f"{names[idx]} @{wd}×{ht}"
            try:
                win.switch(idx)
                sc.settle(8)
                sc.scan(win.stack.currentWidget())
            except Exception as e:
                sc.issues.append({"screen": sc.where, "kind": "خطأ فتح",
                                  "widget": "", "path": "",
                                  "text": f"{type(e).__name__}: {e}",
                                  "need": "", "have": ""})
    win.close()
    return sc.issues


def main_():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--sizes", default="1366x768,1600x900")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="مقاس خط الواجهة (من الإعدادات): 1.0 · 1.15 · 1.3")
    a = ap.parse_args()
    sizes = [tuple(int(x) for x in s.split("x")) for s in a.sizes.split(",")]
    issues = run(sizes, a.scale)
    # بلا تكرار: الشيء نفسه في الشاشة نفسها بمقاسين يُذكر مرة
    seen, uniq = set(), []
    for it in issues:
        key = (it["screen"].split(" @")[0], it["kind"], it["path"],
               it["text"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    by = {}
    for it in uniq:
        by.setdefault(it["screen"].split(" @")[0], []).append(it)
    for scr, items in by.items():
        print(f"\n── {scr} ({len(items)})")
        for it in items[:25]:
            print(f"   • {it['kind']} — «{it['text']}» [{it['path']}]"
                  f" يحتاج {it['need']} وله {it['have']}")
        if len(items) > 25:
            print(f"   … و{len(items) - 25} غيرها")
    kinds = {}
    for it in uniq:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    print("\nالخلاصة:")
    for k, n in sorted(kinds.items(), key=lambda x: -x[1]):
        print(f"   {n:4d}  {k}")
    print(f"\nالنتيجة: {len(uniq)} موضع")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(uniq, f, ensure_ascii=False, indent=1)
    return 1 if uniq else 0


if __name__ == "__main__":
    sys.exit(main_())
