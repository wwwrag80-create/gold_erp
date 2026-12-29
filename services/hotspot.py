# -*- coding: utf-8 -*-
"""هذا الجهاز يبثّ شبكة واي فاي **بلا إنترنت** ليتصل بها الجوال (5.12.97).

«نقطة الاتصال المتنقلة» في ويندوز ترفض أن تعمل إن لم يكن الجهاز متصلاً
بالإنترنت. والتصوير بالجوال لا يحتاج إنترنت: يحتاج أن يصل الجوال إلى هذا
الجهاز وحسب. فيبثّ البرنامج شبكته بنفسه بـ Wi-Fi Direct (في ويندوز 10 و11،
بلا صلاحيات مسؤول)، ويتصل بها أي جوال كأي شبكة واي فاي باسمها وكلمتها.

الاسم والكلمة يُنشآن مرةً لكل جهاز ويبقيان — فيتصل الجوال وحده بعد المرة
الأولى. ويقف البثّ وحده بعد `IDLE` دقيقة من آخر استعمال، ومع إغلاق البرنامج.

خارج ويندوز، أو على جهازٍ بلا واي فاي: `start` تعيد False وسببها في
`status()` — ويبقى طريق نقطة اتصال الجوال نفسه.
"""
import atexit
import json
import secrets
import sys
import threading
import time
from pathlib import Path

from core import safefile

IDLE = 20 * 60
START_WAIT = 9.0

_lock = threading.RLock()
_now = {"state": "off", "error": "", "clients": 0, "until": 0.0}
_worker = None
_refs = []               # ما يمسكه ويندوز من دوالّنا — لا يُجمع أبداً


def supported():
    return sys.platform.startswith("win") and \
        sys.getwindowsversion().major >= 10


def credentials():
    """{ssid, password} — ثابتةٌ لهذا الجهاز."""
    import config
    f = Path(str(config.BASE_DIR)) / "data" / "hotspot.json"
    try:
        d = json.loads(safefile.read_text(f))
        if d.get("ssid") and len(d.get("password") or "") >= 8:
            return {"ssid": str(d["ssid"]), "password": str(d["password"])}
    except (OSError, ValueError, AttributeError):
        pass
    d = {"ssid": f"Jadeite-{secrets.randbelow(9000) + 1000}",
         "password": "".join(secrets.choice("23456789") for _ in range(8))}
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        safefile.write_json(f, d, keep=True)
    except OSError:
        pass
    return d


def wifi_qr(cred=None):
    """نصّ رمز الاتصال بالشبكة — تفهمه كاميرا الأندرويد والآيفون."""
    c = cred or credentials()

    def esc(s):
        return "".join("\\" + ch if ch in '\\;,:"' else ch for ch in s)
    return f"WIFI:T:WPA;S:{esc(c['ssid'])};P:{esc(c['password'])};;"


def status():
    """{state: off·starting·on·failed, error, clients}."""
    with _lock:
        return dict(_now)


def running():
    return status()["state"] == "on"


def keep():
    """ما زال مستعملاً — يُمدّد وقته."""
    with _lock:
        _now["until"] = time.time() + IDLE


def start():
    """يبدأ البثّ — في خيطٍ وحده؛ تُقرأ النتيجة من `status()`."""
    global _worker
    keep()
    with _lock:
        if _now["state"] in ("on", "starting"):
            return True
        if not supported():
            _now.update(state="failed", error="unsupported")
            return False
        _now.update(state="starting", error="", clients=0)
        _worker = _Broadcast(credentials())
    _worker.start()
    return True


def stop(wait=3.0):
    global _worker
    with _lock:
        w, _worker = _worker, None
    if w is not None:
        w.halt.set()
        if w is not threading.current_thread():
            w.join(wait)


atexit.register(stop)


# ══════════════════════════════════════════════════════════════════
#  Wi-Fi Direct في ويندوز (WinRT بلا مكتباتٍ إضافية)
# ══════════════════════════════════════════════════════════════════

_NS = "Windows.Devices.WiFiDirect."
_PUBLISHER = "b35a2d1a-9b1f-45d9-925a-694d66df68ef"
_LISTENER = "699c1b0d-8d13-4ee9-b9ec-9c72f8251f7d"
_REQUEST_ARGS = "f99d20be-d38d-484f-8215-e7b65abf244c"
_DEVICE_STATICS = "e86cb57c-3aac-4851-a792-482aaf931b04"
_CREDENTIAL = "6ab18989-c720-41a7-a6c1-feadb36329a0"
_ASYNC_INFO = "00000036-0000-0000-c000-000000000046"
_UNKNOWN = "00000000-0000-0000-c000-000000000046"
_AGILE = "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"


def handler_iid():
    """معرّف `TypedEventHandler<Listener, RequestedEventArgs>` — يُحسب من
    توقيعه كما تنصّ قواعد WinRT (UUID v5)."""
    import hashlib
    import uuid
    sig = ("pinterface({9de1c534-6ae1-11e0-84e1-18a905bcc53f};"
           f"rc({_NS}WiFiDirectConnectionListener;{{{_LISTENER}}});"
           f"rc({_NS}WiFiDirectConnectionRequestedEventArgs;"
           f"{{{_REQUEST_ARGS}}}))")
    ns = uuid.UUID("11f47ad5-7b73-42c0-abae-878b1e16adee").bytes
    h = hashlib.sha1(ns + sig.encode("utf-8"),
                     usedforsecurity=False).digest()[:16]
    return str(uuid.UUID(bytes=h, version=5))


class WinError(OSError):
    pass


class _Broadcast(threading.Thread):
    """خيطٌ يملك البثّ من أوله إلى آخره — كائناته لا تُلمس من غيره."""

    def __init__(self, cred):
        super().__init__(name="hotspot", daemon=True)
        self.cred, self.halt = cred, threading.Event()
        self.asks, self.live = [], []

    # ── الخيط ──
    def run(self):
        err = ""
        try:
            self._api()
            pub, listener, token = self._open()
            try:
                self._serve(pub)
            finally:
                self._quiet(pub, 11)                          # Stop
                self._quiet(listener, 7, self.C.c_int64(token))
        except Exception as e:                                # noqa: BLE001
            err = str(e) or type(e).__name__
        finally:
            for p in reversed(self.live):
                try:
                    self._release(p)
                except Exception:                             # noqa: BLE001
                    pass
            with _lock:
                if _worker in (self, None):
                    _now.update(state="failed" if err else "off", error=err,
                                clients=0)

    def _serve(self, pub):
        t0 = time.time()
        while not self.halt.wait(0.25):
            st = self._int(pub, 7)                            # Status
            with _lock:
                if st == 1 and _now["state"] == "starting":
                    _now["state"] = "on"
                late = _now["state"] == "on" and time.time() > _now["until"]
            if st in (2, 3):
                raise WinError("aborted")
            if st == 0 and time.time() - t0 > START_WAIT:
                raise WinError("timeout")
            if late:
                return
            while self.asks:
                self._accept(self.asks.pop(0))

    def _open(self):
        C = self.C
        pub = self._new("WiFiDirectAdvertisementPublisher", _PUBLISHER)
        listener = self._new("WiFiDirectConnectionListener", _LISTENER)
        token = C.c_int64(0)
        self._do(listener, 6, C.c_void_p(self._handler()), C.byref(token))
        adv = self._ptr(pub, 6)
        self._do(adv, 11, C.c_ubyte(1))        # الجهاز صاحب الشبكة دائماً
        legacy = self._ptr(adv, 12)
        self._do(legacy, 7, C.c_ubyte(1))      # كأي شبكة واي فاي
        self._text(legacy, 9, self.cred["ssid"])
        cred = self._new("PasswordCredential", _CREDENTIAL,
                         "Windows.Security.Credentials.")
        self._text(cred, 11, self.cred["password"])
        self._do(legacy, 11, C.c_void_p(cred))
        self._do(pub, 10)                                     # Start
        return pub, listener, token.value

    def _accept(self, dev_id):
        """جوالٌ يطلب الاتصال — يُقبل ويبقى ما بقي البثّ."""
        C = self.C
        try:
            statics = C.c_void_p()
            with self._hs(_NS + "WiFiDirectDevice") as h:
                self._ok(self.base.RoGetActivationFactory(
                    h, C.byref(self._guid(_DEVICE_STATICS)),
                    C.byref(statics)))
            self.live.append(statics.value)
            op = C.c_void_p()
            with self._hs(dev_id) as h:
                self._do(statics.value, 7, h, C.byref(op))
            self.live.append(op.value)
            info = self._qi(op.value, _ASYNC_INFO)
            end = time.time() + 25
            while self._int(info, 7) == 0 and time.time() < end \
                    and not self.halt.wait(0.1):
                pass
            if self._int(info, 7) == 1:
                self._ptr(op.value, 8)          # يبقى مرجعه فيبقى الاتصال
                with _lock:
                    _now["clients"] += 1
                keep()
        except Exception:                       # noqa: BLE001
            pass                                # يعيد الجوال المحاولة

    # ── أدوات WinRT ──
    def _api(self):
        import ctypes
        self.C = C = ctypes
        self.base = b = C.WinDLL("combase")
        b.WindowsCreateString.argtypes = [C.c_wchar_p, C.c_uint32,
                                          C.POINTER(C.c_void_p)]
        b.WindowsDeleteString.argtypes = [C.c_void_p]
        b.WindowsGetStringRawBuffer.argtypes = [C.c_void_p, C.c_void_p]
        b.WindowsGetStringRawBuffer.restype = C.c_wchar_p
        b.RoActivateInstance.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
        b.RoGetActivationFactory.argtypes = [C.c_void_p, C.c_void_p,
                                             C.POINTER(C.c_void_p)]
        for f in (b.WindowsCreateString, b.RoActivateInstance,
                  b.RoGetActivationFactory, b.RoInitialize):
            f.restype = C.c_long
        b.RoInitialize(1)                       # خيوطٌ متعددة

    def _guid(self, text):
        import uuid
        return (self.C.c_ubyte * 16)(*uuid.UUID(text).bytes_le)

    def _ok(self, hr):
        if hr < 0:
            raise WinError(f"0x{hr & 0xffffffff:08X}")
        return hr

    def _hs(self, text):
        import contextlib
        C, base = self.C, self.base

        @contextlib.contextmanager
        def made():
            h = C.c_void_p()
            # الطول بوحدات UTF-16 كما يطلبها ويندوز
            self._ok(base.WindowsCreateString(
                text, len(text.encode("utf-16-le")) // 2, C.byref(h)))
            try:
                yield h
            finally:
                base.WindowsDeleteString(h)
        return made()

    def _fn(self, ptr, slot, *types):
        C = self.C
        table = C.cast(ptr, C.POINTER(C.POINTER(C.c_void_p)))[0]
        return C.WINFUNCTYPE(C.c_long, C.c_void_p, *types)(table[slot])

    def _do(self, ptr, slot, *args):
        C = self.C
        types = [a.__class__ if isinstance(a, C._SimpleCData)
                 else C.c_void_p for a in args]
        return self._ok(self._fn(ptr, slot, *types)(ptr, *args))

    def _quiet(self, ptr, slot, *args):
        try:
            self._do(ptr, slot, *args)
        except Exception:                                     # noqa: BLE001
            pass

    def _int(self, ptr, slot):
        v = self.C.c_int32(0)
        self._do(ptr, slot, self.C.byref(v))
        return v.value

    def _ptr(self, ptr, slot):
        v = self.C.c_void_p()
        self._do(ptr, slot, self.C.byref(v))
        if not v.value:
            raise WinError("null")
        self.live.append(v.value)
        return v.value

    def _text(self, ptr, slot, text):
        with self._hs(text) as h:
            self._do(ptr, slot, h)

    def _qi(self, ptr, iid):
        out = self.C.c_void_p()
        self._do(ptr, 0, self.C.byref(self._guid(iid)), self.C.byref(out))
        self.live.append(out.value)
        return out.value

    def _release(self, ptr):
        self._fn(ptr, 2)(ptr)

    def _new(self, name, iid, ns=_NS):
        o = self.C.c_void_p()
        with self._hs(ns + name) as h:
            self._ok(self.base.RoActivateInstance(h, self.C.byref(o)))
        self.live.append(o.value)
        return self._qi(o.value, iid)

    def _handler(self):
        """كائن COM صغير يستقبل «جوالٌ يطلب الاتصال»."""
        C, base = self.C, self.base
        known = {bytes(self._guid(x)) for x in
                 (_UNKNOWN, _AGILE, handler_iid())}
        QI = C.WINFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p,
                           C.POINTER(C.c_void_p))
        CNT = C.WINFUNCTYPE(C.c_ulong, C.c_void_p)
        INVOKE = C.WINFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p, C.c_void_p)

        def query(this, iid, out):
            if C.string_at(iid, 16) in known:
                out[0] = this
                return 0
            out[0] = None
            return -2147467262                                # E_NOINTERFACE

        def invoke(_this, _sender, args):
            try:
                req, info, h = C.c_void_p(), C.c_void_p(), C.c_void_p()
                self._do(args, 6, C.byref(req))
                self.live.append(req.value)      # يبقى حتى يُقبل الاتصال
                self._do(req.value, 6, C.byref(info))
                self._do(info.value, 6, C.byref(h))
                self.asks.append(
                    base.WindowsGetStringRawBuffer(h, None) or "")
                base.WindowsDeleteString(h)
                self._release(info.value)
            except Exception:                                 # noqa: BLE001
                pass
            return 0

        fns = (QI(query), CNT(lambda _t: 2), CNT(lambda _t: 1),
               INVOKE(invoke))
        table = (C.c_void_p * 4)(*[C.cast(f, C.c_void_p).value for f in fns])
        obj = (C.c_void_p * 1)(C.addressof(table))
        _refs.append((fns, table, obj))
        return C.addressof(obj)
