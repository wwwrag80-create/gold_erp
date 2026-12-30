# -*- coding: utf-8 -*-
"""تقرير الأداء للدعم (5.3.6) — ما يحتاجه من يشخّص بطءاً على جهاز العميل.

«النظام يعلق» جملةٌ واحدة لأسبابٍ مختلفة: قاعدةٌ كبرت، قرصٌ بطيء أو ممتلئ،
مجلدٌ تحت مزامنة OneDrive، صورٌ ضخمة، أو موضعٌ في البرنامج نفسه. التقرير
يجمع الأرقام كلها مع آخر ما رصده حارس التجمّد بمواضعه — نصّاً يُنسخ
ويُرسل كما هو. لا يحوي أسماء عملاء ولا أرقاماً مالية.
"""
import os
import platform
import shutil
import sys
from pathlib import Path



def package_kind():
    """كيف يعمل البرنامج: ملفٌّ واحد (يُفكّ مع كل تشغيل) · مجلد · من المصدر.

    PyInstaller 6 يضبط `_MEIPASS` في الحالتين: في نسخة المجلد يكون داخل
    مجلد البرنامج نفسه (`_internal`)، وفي الملف الواحد مجلداً مؤقّتاً."""
    if not getattr(sys, "frozen", False):
        return "من المصدر"
    mei = getattr(sys, "_MEIPASS", None)
    try:
        exe_dir = Path(sys.executable).resolve().parent
        if not mei or exe_dir in Path(mei).resolve().parents \
                or Path(mei).resolve() == exe_dir:
            return "مجلد البرنامج (لا يُفكّ مع كل تشغيل)"
    except Exception:
        pass
    return "ملف exe واحد (يُفكّ مع كل تشغيل)"

def _mb(n):
    return f"{n / (1024 * 1024):,.1f} MB"


def _dir_size(d, pattern="*"):
    total = count = 0
    try:
        for f in Path(d).glob(pattern):
            if f.is_file():
                total += f.stat().st_size
                count += 1
    except Exception:
        pass
    return count, total


def _ram_text():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return (f"{m.ullTotalPhys / 2**30:.1f} GB، المتاح "
                    f"{m.ullAvailPhys / 2**30:.1f} GB ({m.dwMemoryLoad}% مستعمل)")
        info = dict(line.split(":", 1) for line in open("/proc/meminfo")
                    if ":" in line)
        tot = int(info["MemTotal"].split()[0]) / 2**20
        av = int(info.get("MemAvailable", "0 kB").split()[0]) / 2**20
        return f"{tot:.1f} GB، المتاح {av:.1f} GB"
    except Exception:
        return "—"


def _proc_mb():
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD),
                            ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            # 5.11.2: أنواع المعاملات صريحة — مقبض العملية مؤشرٌ بعرض 64 بتاً،
            # ومن دونها يُمرَّر مقطوعاً فيفشل النداء ويظهر «0.0 MB»
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            fn = k32.K32GetProcessMemoryInfo
            fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            fn.restype = wintypes.BOOL
            if not fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return "?"
            return _mb(c.WorkingSetSize)
        for line in open("/proc/self/status"):
            if line.startswith("VmRSS"):
                return _mb(int(line.split()[1]) * 1024)
    except Exception:
        pass
    return "—"


# ضغط «دخول» في البوابة — وما قبله انتظارُ كتابة كلمة المرور لا بطء
LOGIN_CLICK = "ضُغط زرّ الدخول"


def boot_lines(n=40):
    """5.11: مراحل آخر إقلاع بزمنها من بدء التشغيل — من سجلّ الإقلاع
    (`crash_guard.trace`) — فيُعرف أين يطول السواد أو «لا يستجيب»."""
    import datetime as _dt
    try:
        from services import crash_guard
        p = crash_guard.log_dir() / "startup.log"
        rows = p.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []
    out, t0, prev = [], None, None
    for r in rows:
        if not r.startswith("[") or "] " not in r:
            continue
        ts, msg = r[1:].split("] ", 1)
        try:
            t = _dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            continue
        if t0 is None:
            t0 = prev = t
        gap = (t - prev).total_seconds()
        # 5.12.113: ليس بطئاً — كان يُقرأ كأن بناء النافذة أخذه
        wait = (f"  (منها {gap:.1f} ث انتظار كتابة كلمة المرور)"
                if msg.strip() == LOGIN_CLICK and gap >= 1.5 else "")
        out.append(f"  {(t - t0).total_seconds():6.1f}"
                   + (f"  (+{gap:.1f})" if gap >= 1.5 and not wait
                      else "        ")
                   + f"  {msg[:90]}{wait}")
        prev = t
    return out[-n:]


def slow_lines(n=40):
    """آخر أسطر البطء والتجمّد من سجل النظام."""
    try:
        from services import health
        p = health._log_path()
        if not p.exists():
            return []
        out = [ln.rstrip() for ln in p.read_text(
            encoding="utf-8", errors="replace").splitlines()
            if "بطء:" in ln or "تجمّد" in ln or ln.startswith("      ")]
        return out[-n:]
    except Exception:
        return []


def _db_parts(conn, n=4):
    """أكبر ما في ملف القاعدة — بالحجم لا بعدد الأسطر (5.12.130)."""
    try:
        rows = conn.execute(
            "SELECT m.tbl_name t, SUM(s.pgsize) z FROM dbstat s"
            " JOIN sqlite_master m ON m.name=s.name"
            " GROUP BY m.tbl_name ORDER BY z DESC LIMIT ?", (n,)).fetchall()
        return [(r["t"], int(r["z"])) for r in rows]
    except Exception:                 # نسخة SQLite بلا dbstat
        pass
    out = []
    for t, cols in (("doc_edit_snaps", ("before_html", "after_html")),
                    ("audit_log", ("details",)),
                    ("journal_lines", ("line_desc",)),
                    ("journal_entries", ("description",))):
        try:
            z = conn.execute("SELECT SUM(" + "+".join(
                f"COALESCE(LENGTH({c}),0)" for c in cols)
                + f") FROM {t}").fetchone()[0]
            out.append((t, int(z or 0)))
        except Exception:
            pass
    return sorted(out, key=lambda x: -x[1])[:n]


_PART_NAMES = {"doc_edit_snaps": "صور المستندات قبل التعديل وبعده",
               "audit_log": "سجل العمليات", "journal_entries": "القيود",
               "journal_lines": "أسطر القيود", "work_orders": "الأطقم",
               "invoices": "الفواتير", "invoice_items": "بنود الفواتير"}


def build():
    """نصّ التقرير."""
    import time
    import config
    from database.database import db
    L = []
    add = L.append
    # 5.12.130: زمن كل خطوةٍ في التقرير نفسه — كان إعداده يطول ثوانيَ على
    # جهاز المستخدم ولا يُعرف أيُّ خطوةٍ أخّرته (قرصٌ نائم؟ مجلدٌ بطيء؟)
    steps, last = [], [time.perf_counter()]

    def mark(label):
        t = time.perf_counter()
        steps.append((t - last[0], label))
        last[0] = t
    add(f"تقرير الأداء — {config.APP_NAME} {config.APP_VERSION}")
    add(f"النظام: {platform.platform()} · معالجات: {os.cpu_count()}")
    add(f"الذاكرة: {_ram_text()} · البرنامج يستعمل {_proc_mb()}")
    add("التشغيل: " + package_kind())
    mark("النظام والذاكرة")
    dbp = Path(str(config.DB_PATH))
    add(f"مجلد البيانات: {dbp.parent}")
    low = str(dbp).lower()
    if "onedrive" in low or "dropbox" in low or "google drive" in low:
        add("⚠ مجلد البيانات داخل مجلدٍ تُزامنه خدمة سحابية — يُبطئ الحفظ"
            " ويقفل الملف أحياناً")
    try:
        add(f"حجم القاعدة: {_mb(dbp.stat().st_size)}")
        wal = Path(str(dbp) + "-wal")
        if wal.exists():
            add(f"ملف WAL: {_mb(wal.stat().st_size)}"
                + ("  ⚠ كبير — يُدمج في الصيانة" if wal.stat().st_size
                   > 64 * 1024 * 1024 else ""))
    except Exception:
        pass
    try:
        du = shutil.disk_usage(str(dbp.parent))
        add(f"القرص: الفارغ {du.free / 2**30:.1f} GB من {du.total / 2**30:.0f} GB"
            + ("  ⚠ أقل من 5 GB" if du.free < 5 * 2**30 else ""))
    except Exception:
        pass
    mark("قرص البيانات")
    try:
        from models import models_catalog as mc
        n, sz = 0, 0
        for f in mc.images_dir().iterdir():
            if f.suffix.lower() in mc.IMAGE_EXTS:
                n += 1
                sz += f.stat().st_size
        add(f"صور الموديلات: {n} صورة · {_mb(sz)}"
            + (f" · متوسط {_mb(sz / n)}" if n else ""))
    except Exception:
        pass
    mark("مجلد الصور")
    try:
        from services import storage
        bd = storage.backup_dir()
        n, sz = _dir_size(bd, "*.bak")
        add(f"النسخ الاحتياطية: {n} نسخة · {_mb(sz)} في {bd}")
    except Exception:
        pass
    mark("مجلد النسخ الاحتياطية")
    try:
        with db(readonly=True) as conn:
            parts = []
            for t, lbl in (("work_orders", "أطقم"), ("invoices", "فواتير"),
                           ("journal_entries", "قيود"),
                           ("journal_lines", "أسطر قيود"),
                           ("audit_log", "سجل العمليات")):
                try:
                    k = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    parts.append(f"{lbl} {k:,}")
                except Exception:
                    pass
            add("البيانات: " + " · ".join(parts))
            top = _db_parts(conn)
            big = [f"{_PART_NAMES.get(t, t)} {_mb(z)}"
                   for t, z in top if z >= 1024 * 1024]
            if big:
                add("أكبر ما في القاعدة: " + " · ".join(big))
            if dict(top).get("doc_edit_snaps", 0) > 20 * 1024 * 1024:
                # 5.12.141: ما حُفظ قبل 5.12.130 يحمل صوره مكرّرةً حتى يُضغط
                add("   ← فيها صورٌ مكرّرة من قبل 5.12.130: «🗜 ضغط قاعدة"
                    " البيانات» (الحسابات ← هذا الجهاز) يجمعها بلا حذف شيء،"
                    " فتصغر القاعدة وكل نسخةٍ احتياطية")
            try:
                from services import models_web
                st = models_web.settings(conn)
                add("رابط المدير: " + ("مفعّل" if st["enabled"] else "موقوف"))
            except Exception:
                pass
    except Exception as e:
        add(f"تعذّرت قراءة القاعدة: {e}")
    mark("قراءة القاعدة")
    try:
        from services import ui_watchdog
        st = ui_watchdog.stalls()
        add(f"تجمّد الواجهة في هذه الجلسة: {st.get('count', 0)} مرة"
            + (" — " + " · ".join(st.get("places", [])[:3])
               if st.get("count") else ""))
        # موضعه بما نادى إليه — وقد لا يكون كُتب في السجل بعدُ
        for ln in (st.get("last") or "").splitlines():
            add(ln)
        if st.get("paused"):
            add(f"توقّف البرنامج كلّه (نوم الجهاز أو انشغاله): "
                f"{st['paused']} مرة — أطولها {st['paused_s']:.0f} ث")
    except Exception:
        pass
    boot = boot_lines()
    if boot:
        add("")
        add("آخر إقلاع (الثواني من بدء التشغيل):")
        L.extend(boot)
    lines = slow_lines()
    mark("السجلّات")
    total = sum(s for s, _l in steps)
    slowest = max(steps)
    add("")
    add(f"إعداد هذا التقرير: {total:.1f} ثانية"
        + (f" — أطولها «{slowest[1]}» {slowest[0]:.1f} ث"
           if slowest[0] >= 0.5 else ""))
    add("")
    add("آخر ما رُصد من بطءٍ وتجمّد (بموضعه في البرنامج):")
    L.extend(lines or ["— لم يُرصد شيء —"])
    return "\n".join(L)
