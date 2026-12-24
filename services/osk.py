# -*- coding: utf-8 -*-
"""لوحة مفاتيح ويندوز على الشاشة — إظهارها ومعرفة مكانها (5.12.97).

الجهاز اللوحي بلا لوحة مفاتيح: من يلمس خانةً ينتظر أن تظهر له الحروف. Qt
يترك ذلك لويندوز، وويندوز لا يُظهرها دائماً (حسب إصداره وإعداداته). هنا
تُطلب من ويندوز نفسه بواجهته الرسمية، ويُقرأ المستطيل الذي تغطيه ليُرفع ما
تحتها. لا يُغيَّر أي إعدادٍ في ويندوز، وأي عجزٍ ⇒ لا شيء (وتبقى أيقونة
لوحة المفاتيح في شريط المهام كما هي).
"""
import os
import sys
import threading

_CLSID_TIP = "{4CE576FA-83DC-4F88-951C-9D0782B4E376}"
_IID_TIP = "{37C994E7-432B-4834-A2F7-DCE1F13B834B}"
_CLSID_PANE = "{D5120AA3-46BA-44C5-822D-CA8092C1FC72}"
_IID_PANE = "{5752238B-24F0-495A-82F1-2FD593056796}"


def _create(clsid, iid, ctx):
    """مؤشر واجهة COM أو None."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD),
                    ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
    ole = ctypes.windll.ole32
    ole.CoInitialize(None)
    c, i = GUID(), GUID()
    ole.CLSIDFromString(ctypes.c_wchar_p(clsid), ctypes.byref(c))
    ole.CLSIDFromString(ctypes.c_wchar_p(iid), ctypes.byref(i))
    p = ctypes.c_void_p()
    hr = ole.CoCreateInstance(ctypes.byref(c), None, ctx, ctypes.byref(i),
                              ctypes.byref(p))
    return p if hr == 0 and p.value else None


def _method(p, index, *argtypes):
    import ctypes
    vt = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(
        vt[index])


def _release(p):
    try:
        _method(p, 2)(p)
    except Exception:
        pass


def area():
    """(يسار، أعلى، يمين، أسفل) لما تغطيه اللوحة بالبكسل — أو None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        p = _create(_CLSID_PANE, _IID_PANE, 1)
        if p is None:
            return None
        try:
            r = wintypes.RECT()
            hr = _method(p, 6, ctypes.POINTER(wintypes.RECT))(
                p, ctypes.byref(r))
        finally:
            _release(p)
        if hr != 0 or r.right <= r.left or r.bottom <= r.top:
            return None
        return r.left, r.top, r.right, r.bottom
    except Exception:
        return None


def _toggle():
    import ctypes
    p = _create(_CLSID_TIP, _IID_TIP, 1 | 4)
    if p is None:
        return False
    try:
        u = ctypes.windll.user32
        u.GetDesktopWindow.restype = ctypes.c_void_p
        return _method(p, 3, ctypes.c_void_p)(p, u.GetDesktopWindow()) == 0
    finally:
        _release(p)


def _open(path):
    try:
        os.startfile(path)                           # noqa: S606
    except Exception:
        pass


def _start_service():
    """برنامج لوحة اللمس نفسه (من ويندوز) — إن لم يكن يعمل."""
    for base in ("CommonProgramW6432", "CommonProgramFiles"):
        d = os.environ.get(base)
        f = os.path.join(d, "microsoft shared", "ink", "TabTip.exe") \
            if d else ""
        if f and os.path.exists(f):
            # في خيطٍ جانبي: فتح البرنامج قد يتأخّر — والخانة المفتوحة لا تنتظره
            threading.Thread(target=_open, args=(f,), daemon=True,
                             name="osk").start()
            return True
    return False


def show():
    """يُظهر لوحة المفاتيح إن لم تكن ظاهرة. True إن طُلبت."""
    if sys.platform != "win32" or area() is not None:
        return False
    try:
        return _toggle() or _start_service()
    except Exception:
        return False


def keyboards():
    """عدد لوحات المفاتيح الموصولة — أو None إن تعذّر العدّ."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DEV(ctypes.Structure):
            _fields_ = [("h", wintypes.HANDLE), ("t", wintypes.DWORD)]
        u = ctypes.windll.user32
        n = wintypes.UINT(0)
        sz = ctypes.sizeof(DEV)
        u.GetRawInputDeviceList(None, ctypes.byref(n), sz)
        if not n.value:
            return 0
        arr = (DEV * n.value)()
        got = u.GetRawInputDeviceList(arr, ctypes.byref(n), sz)
        if got in (-1, 0xFFFFFFFF):
            return None
        return sum(1 for d in arr[:got] if d.t == 1)
    except Exception:
        return None


def wanted(pref="auto"):
    """هل تُظهر عند لمس خانة؟ تلقائي: لوحيٌّ يُمسك باليد، أو بلا لوحة."""
    if pref == "never":
        return False
    if pref == "always":
        return True
    from services import device
    return device.is_slate() or keyboards() == 0
