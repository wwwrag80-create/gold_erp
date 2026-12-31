# -*- coding: utf-8 -*-
"""القائمة الجانبية تتسع لأطول اسمٍ فيها (5.12.127).

    python3 tools/check_nav_width.py              كل المقاسات معاً
    python3 tools/check_nav_width.py 1366 728 96  مقاسٌ واحد

طلب صاحب النظام: «الشريط وسّعه شوي لليسار … لكي تظهر كلمات الشاشات الطويلة
ويكون مرتب» — وكان «العملاء — المبيعات والسداد» يظهر «العملاء — المبيعا…».
يقيس كل اسمٍ في مكانه الذي يُرسم فيه، ومعه: لا تتمدد النافذة، ولا تضيق
الشاشة بجانب القائمة، ولا يقفز العرض بعد الظهور، ولا يُقصّ اسمٌ في النافذة
الجانبية التي يفتحها السهم.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZES = [("1024", "700", "96"), ("1280", "680", "96"),
         ("1366", "728", "96"), ("1920", "1040", "96"), ("1920", "1040", "144")]
# 5.12.149: و«فنية» بمجسّم كل شاشةٍ بجانب اسمها — الأسماء كاملةٌ معها أيضاً
JOBS = [(*s, a) for s in SIZES for a in ("0", "1")]


def run_all():
    from concurrent.futures import ThreadPoolExecutor

    def go(job):
        p = subprocess.run([sys.executable, "-u", os.path.abspath(__file__),
                            *job], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        out = [x for x in p.stdout.splitlines() if x[:3] in ("  ✔", "  ✘")]
        if p.returncode and not any(x[:3] == "  ✘" for x in out):
            out.append(f"  ✘ لم يكتمل ({p.returncode}): "
                       + " | ".join(p.stderr.strip().splitlines()[-3:])[-400:])
        return out
    good = bad = 0
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as pool:
        for job, lines in zip(JOBS, pool.map(go, JOBS)):
            print(f"── {job[0]}×{job[1]} · خط {job[2]} · "
                  + ("فنية" if job[3] == "1" else "عادية"))
            print("\n".join(lines) or "  ✘ لم يعمل", flush=True)
            good += sum(x[:3] == "  ✔" for x in lines)
            bad += sum(x[:3] == "  ✘" for x in lines) or (not lines)
    print(f"\nالنتيجة: {good} ✔   {bad} ✘")
    return 1 if bad else 0


def one(W, H, dpi, art="0"):
    import random
    os.environ["QT_QPA_PLATFORM"] = \
        f"vnc:size={W}x{H}:port={random.randint(20000, 60000)}"
    os.environ["QT_FONT_DPI"] = dpi
    os.environ["QT_LOGGING_RULES"] = "*=false"
    os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="navw_")
    os.environ.pop("GOLD_ERP_DATA_DIR", None)
    sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
    os.chdir(ROOT)
    import main
    for _l, f in main.prepare_steps():
        f()
    from PyQt5 import QtCore, QtWidgets
    app = QtWidgets.QApplication([])
    from ui import styles
    from ui.widgets import fit_screen, nav_flyout, nav_width
    from ui.widgets.table_fit import apply_screen_scale
    apply_screen_scale(app)
    styles.apply(app)
    fit_screen.install()
    from services import photo_server
    photo_server.ensure_running = lambda *a, **k: None
    from ui.main_window import MainWindow
    from ui.widgets import art_strip, nav_icons
    art_strip.set_art(art == "1")
    win = MainWindow({"id": 1, "username": "admin", "role": "admin",
                      "full_name": "المدير", "is_super": True})
    sb, bad = win.sidebar, []

    def pump(s=0.25):
        end = time.time() + s
        while time.time() < end:
            app.processEvents()
            time.sleep(.01)

    def check(name, cond, info=""):
        if not cond:
            bad.append(name)
        print(("  ✔ " if cond else "  ✘ ") + name
              + ("" if cond else f"  [{info}]"), flush=True)

    def tops():
        return [sb.topLevelItem(i) for i in range(sb.topLevelItemCount())
                if not sb.topLevelItem(i).isHidden()]

    def cut():
        """الأسماء التي لا يتسع لها مكانها المرسوم: من نمط البرنامج نفسه."""
        out, d = [], sb.itemDelegate()
        for it in tops():
            idx = sb.indexFromItem(it)
            o = QtWidgets.QStyleOptionViewItem()
            o.initFrom(sb)
            o.widget, o.font = sb, sb.font()
            o.rect = sb.visualRect(idx)
            o.decorationSize = sb.iconSize()
            d.initStyleOption(o, idx)
            room = sb.style().subElementRect(
                QtWidgets.QStyle.SE_ItemViewItemText, o, sb).width()
            if o.text != it.text(0) or \
                    o.fontMetrics.horizontalAdvance(it.text(0)) > room:
                out.append((it.text(0), o.text, room))
        return out

    before = win.side_panel.nav_w
    geo = app.primaryScreen().availableGeometry()
    win.setGeometry(geo)
    win.show()
    pump(0.6)
    check("العرض نفسه قبل الظهور وبعده (لا قفزة)", sb.width() == before
          or sb.verticalScrollBar().isVisible() and
          abs(sb.width() - before) <= 20, (before, sb.width()))
    share = max(nav_width.BASE, int(win.width() * nav_width.SHARE))
    check("كل الأسماء ظاهرةٌ كاملة", not cut(), cut())
    check("والرسم بقدر المكان: مجسّمٌ مع «فنية» وأيقونةٌ مع «عادية»",
          sb.iconSize() in ((nav_icons.ART, nav_icons.SNUG) if art == "1"
                            else (nav_icons.PLAIN,)) and
          not any(t.icon(0).isNull() for t in tops()), sb.iconSize())
    check("القائمة وعمودها بعرضٍ واحد", sb.width() == win.side_panel.width(),
          (sb.width(), win.side_panel.width()))
    check("ولا تأخذ من النافذة أكثر من حصتها", sb.width() <= share,
          (sb.width(), share))
    # القائمة في الصورة المرسلة: مجموعةٌ لها سهم واسمها طويل
    grp = max(tops(), key=lambda x: x.childCount())
    old, w0 = grp.text(0), sb.width()
    grp.setText(0, "العملاء — المبيعات والسداد")
    pump()
    check("«العملاء — المبيعات والسداد» كاملةٌ وبجانبها السهم",
          not cut(), cut())
    grp.setText(0, "العملاء — المبيعات والسداد والمتأخرات والأرصدة والمجموعات")
    pump()
    check("اسمٌ أطول من الحدّ: القائمة لا تتجاوز حصتها",
          w0 <= sb.width() <= min(share, nav_width.CAP),
          (w0, sb.width(), share))
    check("والنافذة لم تتمدد", win.width() <= geo.width(),
          (win.width(), geo.width()))
    check("ولا سحب أفقياً في القائمة",
          sb.horizontalScrollBar().maximum() == 0)
    grp.setText(0, old)
    pump()
    check("ويرجع العرض مع رجوع الاسم", sb.width() == w0, (w0, sb.width()))
    fly = nav_flyout.open_for(sb, grp)
    pump()
    short = [(b.text(), b.width(), b.sizeHint().width()) for b in fly.buttons
             if b.width() < b.sizeHint().width()]
    check(f"نافذة السهم: كل أسمائها كاملة ({len(fly.buttons)})",
          not short, short[:3])
    check("وهي داخل الشاشة", fly.x() >= geo.left()
          and fly.geometry().right() <= geo.right() + 1, fly.geometry())
    fly.close_all()
    # «☰» داخل شاشة: لا تأخذ القائمة من عرض الشاشة ما تحتاجه
    win.goto_by_name("كشف حساب")
    pump()
    win._toggle_nav(True)
    pump()
    check("داخل شاشةٍ: يبقى للشاشة عرضها",
          sb.isVisible() and (sb.width() == nav_width.BASE
                              or win.stack.width() >= nav_width.ROOM),
          (sb.width(), win.stack.width()))
    win.switch(0)
    pump()
    check("وفي الرئيسية يرجع العرض الكامل", sb.isVisible()
          and sb.width() == w0 and not cut(), (w0, sb.width(), cut()))
    # «عرض ← حجم الخط»: القائمة تتبع الخط الأكبر ثم ترجع
    win._set_scale(1.15)
    pump(0.6)
    check("ومع تكبير الخط تبقى الأسماء كاملة أو القائمة عند حصتها",
          not cut() or sb.width() >= min(share, nav_width.CAP) - 1,
          (sb.width(), share, cut()[:2]))
    win._set_scale(1.0)
    pump(0.6)
    check("ومع رجوع الخط يرجع العرض", sb.width() == w0, (w0, sb.width()))
    # نافذةٌ أصغر ثم أكبر: يتبعها العرض
    win.showNormal()
    win.resize(max(900, win.minimumSizeHint().width()), H - 60)
    pump()
    small = max(nav_width.BASE, int(win.width() * nav_width.SHARE))
    check("وأصغر مقاسٍ تقبله النافذة لم يكبر",
          win.minimumSizeHint().width() <= 640 * int(dpi) // 96,
          win.minimumSizeHint().width())
    check("ومع تصغير النافذة تبقى ضمن حصتها", sb.width() <= small,
          (sb.width(), small, win.width()))
    win.setGeometry(geo)
    pump()
    check("وتعود مع تكبيرها", sb.width() == w0, (w0, sb.width()))
    sys.stdout.flush()
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(one(int(a[0]), int(a[1]), *a[2:]) if len(a) in (3, 4)
             else run_all())
