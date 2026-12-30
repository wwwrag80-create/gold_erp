# -*- coding: utf-8 -*-
"""مرشّحٌ واحد للتطبيق كلّه لأحداث «الظهور» (4.71).

طيّ فقرات الشرح (`declutter`) وظلال البطاقات (`effects`) يعملان عند ظهور
الملصق أو الإطار — وكان لكلٍّ منهما مرشّحٌ على التطبيق كلّه. والمرشّح
على التطبيق يُستدعى في بايثون مع **كل حدث** في البرنامج (رسمٌ وتحريكٌ
وتغيّر حجمٍ وتهيئة…) — آلاف الأحداث عند بناء كل شاشة. فصار مرشّحاً
واحداً يمرّر أحداث الظهور وحدها لمن سجّل لها، فيُستدعى بايثون مرةً
لكل حدثٍ بدل مرّتين.

5.12.141: وأحداثُ اليد (نقرٌ وكتابة) من المرشّح نفسه (`listen`) — كان للنافذة
الرئيسية مرشّحٌ ثانٍ. قيس: فتح نافذة الرابط 4400 حدث، وكلٌّ ينتظر دوره مرّتين.
"""
import weakref

from PyQt5 import QtCore

_HANDLERS = []                  # (أصناف، دالّة)
_EVENTS = {}                    # نوع الحدث ← [مرجعٌ ضعيف لدالّة]
_SHOW = QtCore.QEvent.Show
_installed = None


class _ShowHooks(QtCore.QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        for ref in _EVENTS.get(t, ()):
            fn = ref()
            if fn is not None:
                try:
                    fn(obj, ev)
                except Exception:                # نافذةٌ أُغلقت
                    pass
        if t == _SHOW:
            for types, fn in _HANDLERS:
                if isinstance(obj, types):
                    try:
                        fn(obj)
                    except Exception:
                        pass
        return False


def listen(app, events, method):
    """`method(obj, ev)` لكل حدثٍ من `events` في البرنامج — وتُنسى مع صاحبها."""
    for t in events:
        L = [r for r in _EVENTS.get(t, ()) if r() not in (None, method)]
        _EVENTS[t] = L + [weakref.WeakMethod(method)]
    return _install(app)


def register(app, types, fn):
    """يسجّل `fn(widget)` لظهور كل مكوّنٍ من `types` — مرةً لكل دالّة."""
    if not any(f is fn for _t, f in _HANDLERS):
        _HANDLERS.append((types, fn))
    return _install(app)


def _install(app):
    global _installed
    if _installed is None:
        _installed = _ShowHooks(app)
        app.installEventFilter(_installed)
    return _installed
