# -*- coding: utf-8 -*-
"""حارس تجمّد الواجهة — يقول **أين** تجمّد النظام، لا أنه تجمّد.

**الشكوى**: «تظهر شاشة سوداء ويقول ويندوز لا يستجيب ثوانيَ ثم يعود،
لا أعرف ما هذا». وهذا سلوك ويندوز حين لا يعالج خيط الواجهة أحداثه
لثوانٍ: لا يُعاد رسم النافذة فتبقى سوداء، ويُعلن النظام معلَّقاً.
والسبب دائماً عمليةٌ طويلة نُفِّذت على خيط الواجهة.

**المشكلة في تشخيصها**: تقع عند المستخدم لا عند المطوّر، وتزول قبل أن
يُلتقط شيء. فتبقى شكوى بلا دليل.

**ما يفعله الحارس**: نبضةٌ كل نصف ثانية على خيط الواجهة، وخيطٌ خلفي
يراقبها. فإن انقطعت النبضة أكثر من الحدّ التقط **مكدّس خيط الواجهة في
تلك اللحظة** وكتبه في سجل الأخطاء باسم الدالة وملفها وسطرها.

فتصير الشكوى سطراً يُقرأ:

    ⏱ تجمّد 6.2ث — ui/reports/aging_screen.py:210 in refresh

**لا يُعالج التجمّد**: يوثّقه. والعلاج أن تُنقل العملية عن خيط الواجهة
أو تُغلَّف بمؤشر انشغال — وهذا لا يُعرف موضعه إلا بهذا السجل.

**ولا يُثقل شيئاً**: النبضة إسنادُ رقم، والمراقبة خيطٌ نائم يستيقظ كل
نصف ثانية. وما لم يقع تجمّد لا يُكتب حرف.
"""
import os
import sys
import threading
import time
import traceback

# الحدّ الذي يراه المستخدم تجمّداً. ويندوز يُعلن «لا يستجيب» عند نحو
# خمس ثوانٍ؛ نلتقط قبله لنرى ما يقترب منه أيضاً.
STALL_SECONDS = 3.0
TICK_MS = 500
# لا يُكتب أكثر من بلاغ لكل موضع في هذه المدة — فلا يمتلئ السجل
# بتكرار عمليةٍ واحدة بطيئة.
COOLDOWN = 60.0
# تجمّدٌ بهذا الطول (ثوانٍ) يُبلَّغ به المستخدم بإشعارٍ صغير بعد انفراجه
NOTIFY_SECONDS = 5.0

_state = {"beat": 0.0, "thread": None, "stop": False, "main_id": None,
          "seen": {}, "count": 0, "pending": None, "notify": None,
          "last": "", "paused": 0, "paused_s": 0.0}
_lock = threading.Lock()
LATE = 0.7                 # نبضةٌ تأخّرت هكذا: الشاشة مشغولة أو تنتظر دورها
GIVE = 8.0                 # وأقصى ما ينتظره كل خيطٍ في التجمّد الواحد
_gave = threading.local()  # نبضة التجمّد الذي استوفى الخيط مهلته فيه


def give_way(limit=GIVE):
    """5.12.141: عملُ الخلفية الطويل (نسخة الرابط · حزم الجوال · المصغّرات)
    يقف بين قطعةٍ وأخرى ما دامت الشاشة متأخرة — فتأخذ دورها كاملاً وتنفرج.

    فتحُ نافذةٍ آلافُ الأحداث، وكلٌّ ينتظر دوره خلف من يحسب: قيس على ويندوز
    ألفا حدثٍ في 4 م.ث وحدها، و2.8 ثانية مع خيطين و5.8 مع ثلاثة. ومهلةٌ واحدة
    لكل تجمّد: فالرابط لا يتوقف إن طال."""
    beat, t0 = _state["beat"], time.perf_counter()
    if not beat or _state["stop"] or _state["thread"] is None \
            or getattr(_gave, "beat", None) == beat \
            or threading.get_ident() == _state["main_id"]:
        return 0.0
    while time.perf_counter() - _state["beat"] > LATE:
        if time.perf_counter() - t0 > limit:
            _gave.beat = _state["beat"]
            break
        time.sleep(0.05)
    return time.perf_counter() - t0


def _fmt_stack(frame):
    """آخر ما كان يُنفَّذ على خيط الواجهة — أهمّ إطارٍ أولاً."""
    try:
        stack = traceback.extract_stack(frame)
    except Exception:
        return "—", ""
    # نتجاهل أطر Qt ومكتبة بايثون: المفيد أطر النظام نفسه
    # 5.12.85: وأطر القاعدة (database) — كانت تُسقط فيبدو انتظارُ القاعدة
    # كأنه على سطر `with db()` في الشاشة بلا بيانٍ لما انتظره
    ours = [f for f in stack
            if "gold_erp" in (f.filename or "")
            or any(os.sep + d + os.sep in (f.filename or "")
                   for d in ("ui", "models", "services", "database",
                             "core"))]
    tail = (ours or stack)[-6:]
    head = tail[-1] if tail else None
    where = (f"{os.path.basename(head.filename)}:{head.lineno} "
             f"in {head.name}" if head else "—")
    lines = "\n".join(
        f"      {os.path.basename(f.filename)}:{f.lineno} in {f.name}"
        for f in tail)
    return where, lines


# ملفات الانتظار: خيطٌ واقفٌ فيها نائمٌ لا يعمل
_IDLE = ("threading.py", "selectors.py", "socket.py", "queue.py",
         "socketserver.py", "ssl.py", "ui_watchdog.py")


def _busy(limit=4):
    """ما كان يعمل في الخلفية لحظة التجمّد (5.12.130).

    تجمّدٌ عند سطرٍ لا ثقل فيه معناه أن الشاشة تنتظر دورها خلف غيرها —
    فيُكتب من هو."""
    out = []
    names = {t.ident: t.name for t in threading.enumerate()}
    for tid, fr in list(sys._current_frames().items()):
        if tid in (_state["main_id"], threading.get_ident()):
            continue
        if os.path.basename(fr.f_code.co_filename) in _IDLE:
            continue
        where, _l = _fmt_stack(fr)
        out.append(f"      في الخلفية: {names.get(tid, tid)} — {where}")
    return "\n".join(out[:limit])


def _cpu():
    """ثوانٍ عمل فيها خيط الواجهة فعلاً منذ بدأ — أو None.

    5.12.141: تجمّدٌ عملَ الخيط طواله = حسابٌ أو رسمٌ ثقيل، وتجمّدٌ لم يعمل
    فيه = ينتظر غيره (دوره · ويندوز · القرص). وبلا هذا يبقى سطر النافذة وحده."""
    try:
        if sys.platform != "win32":
            return time.clock_gettime(
                time.pthread_getcpuclockid(_state["main_id"]))
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.OpenThread.restype = ctypes.c_void_p
        k.GetThreadTimes.argtypes = [ctypes.c_void_p] * 5
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenThread(0x0800, False, _state["main_id"])
        if not h:
            return None
        t = (ctypes.c_uint64 * 4)()
        a = ctypes.addressof(t)
        ok = k.GetThreadTimes(h, a, a + 8, a + 16, a + 24)
        k.CloseHandle(h)
        return (t[2] + t[3]) / 1e7 if ok else None
    except Exception:
        return None


def _watch():
    prev = time.perf_counter()
    while not _state["stop"]:
        time.sleep(TICK_MS / 1000.0)
        woke = time.perf_counter()
        late, prev = woke - prev - TICK_MS / 1000.0, woke
        if late >= STALL_SECONDS * 0.6 and _state["beat"]:
            # 5.12.130: الحارس نفسه لم يصحُ في موعده — البرنامج كلّه توقّف
            # (نوم الجهاز أو انشغاله) لا الشاشة وحدها: يُعدّ على حدة
            with _lock:
                _state["paused"] += 1
                _state["paused_s"] = max(_state["paused_s"], late)
            _state["beat"] = max(_state["beat"], woke)
            continue
        beat = _state["beat"]
        if not beat:
            continue
        gap = woke - beat
        if gap < STALL_SECONDS:
            continue
        # التقاط مكدّس خيط الواجهة **أثناء** التجمّد — لا بعده
        frame = sys._current_frames().get(_state["main_id"])
        if frame is None:
            continue
        where, lines = _fmt_stack(frame)
        try:
            back = _busy()
            lines += "\n" + back if back else ""
        except Exception:
            pass
        now, cpu, seen = time.perf_counter(), _cpu(), {where: 1}
        with _lock:
            last = _state["seen"].get(where)
            if last is not None and now - last < COOLDOWN:
                continue
            _state["seen"][where] = now
            _state["count"] += 1
            _state["last"] = lines
        # ننتظر انفراج التجمّد — فتُسجَّل مدّته كاملةً لا لحظة رصده
        while not _state["stop"] and time.perf_counter() - _state["beat"] \
                >= STALL_SECONDS:
            time.sleep(TICK_MS / 1000.0)
            fr = sys._current_frames().get(_state["main_id"])
            if fr is not None:
                w = _fmt_stack(fr)[0]
                seen[w] = seen.get(w, 0) + 1
        prev = time.perf_counter()
        total = max(gap, prev - beat)
        end, span = _cpu(), prev - now
        if cpu is not None and end is not None and span > 0.4:
            lines += (f"\n      خيط الشاشة: عمل {min(end - cpu, span):.1f}"
                      f" من {span:.1f} ث")
        more = [w for w in sorted(seen, key=seen.get, reverse=True)
                if w != where][:3]
        if more:
            lines += "\n      ومرّ على: " + " · ".join(more)
        with _lock:
            _state["last"] = lines
        try:
            from services import health
            health.log_slow(f"تجمّد الواجهة عند {where}", total,
                            "\n" + lines)
        except Exception:
            pass
        # 5.0: ما بلغ «لا يستجيب» يُقال للمستخدم بموضعه — صورةُ هذا
        # السطر تكفي لتحديد السبب وعلاجه، بدل شكوى بلا دليل
        if total >= NOTIFY_SECONDS:
            with _lock:
                _state["pending"] = (total, where)


def start(parent=None):
    """يشغّل الحارس — يُستدعى مرة واحدة بعد فتح النافذة الرئيسية."""
    if _state["thread"] is not None:
        return False
    try:
        from PyQt5 import QtCore
    except Exception:
        return False
    _state["main_id"] = threading.get_ident()
    _state["beat"] = time.perf_counter()
    timer = QtCore.QTimer(parent)
    timer.setInterval(TICK_MS)
    timer.timeout.connect(beat)
    timer.start()
    _state["timer"] = timer          # مرجع يمنع جمعه
    th = threading.Thread(target=_watch, daemon=True, name="ui-watchdog")
    _state["thread"] = th
    th.start()
    return True


def beat():
    """نبضة خيط الواجهة — إسنادُ رقمٍ لا أكثر (وإبلاغٌ إن كان مُنتظَراً)."""
    _state["beat"] = time.perf_counter()
    if _state["pending"] is not None:
        with _lock:
            p, _state["pending"] = _state["pending"], None
        fn = _state.get("notify")
        if p and callable(fn):
            try:
                fn(p[0], p[1])
            except Exception:
                pass


def set_notifier(fn):
    """`fn(ثوانٍ، موضع)` تُنادى على خيط الواجهة بعد تجمّدٍ طويل."""
    _state["notify"] = fn


def stop():
    _state["stop"] = True
    try:
        t = _state.get("timer")
        if t is not None:
            t.stop()
    except Exception:
        pass
    _state["thread"] = None
    return True


def stalls():
    """عدد التجمّدات المرصودة في هذه الجلسة، ومواضعها."""
    with _lock:
        return {"count": _state["count"], "last": _state["last"],
                "paused": _state["paused"], "paused_s": _state["paused_s"],
                "places": sorted(_state["seen"].keys())}
