# -*- coding: utf-8 -*-
"""السبائك والخواتيم المتحرّكة في شاشة الدخول البيضاء (5.12.149، «فنية»).

طلب صاحب النظام: «الرسوم حق السبايك والخواتيم صغرهم وخليهم متحركه بشكل سلس
مثل قبل» و«ارفع الواقعيه والفريم».

المشهد نفسه مصيَّرٌ من زوايا متتابعة (`tools/art3d/gate.py`) والكاميرا تتأرجح
حوله ذهاباً وإياباً، فلمعةُ الذهب وبريقُ الماس يتغيّران عليها انعكاساً حقيقياً.

* **سلسٌ بستين إطاراً**: بين كل زاويتين متجاورتين (أقلّ من ربع درجة) تتمازج
  الصورتان بنسبة الزمن — فلا خطوةَ تُرى مهما بطؤت الحركة.
* **خفيف**: خيطٌ خلفي يفكّ الزاوية التالية بمقاس الشاشة، ولا يبقى لخيط
  الواجهة إلا لصقُ صورتين. وفي الذاكرة أربعُ صورٍ لا المشهد كله.
"""
import collections
import json
import math
import threading
import zipfile

from PyQt5 import QtCore, QtGui

BOX = (203, 488, 730, 341)  # موضع الذهب على صورة المشهد (1920×1080)
PERIOD = 26.0               # ثواني الأرجحة الكاملة ذهاباً وإياباً
BLEND = .5                  # ثوانٍ يحلّ فيها محلّ الصورة الساكنة
KEEP = 4                    # صورٌ مفكوكة: الظاهرتان وما بعدهما


class GoldSway:
    """يُرسم على خيط الواجهة (`paint`) ويفكّ في خيطه (`start`/`stop`)."""

    def __init__(self, path):
        self._path = str(path)
        self._cv = threading.Condition()
        self._blobs = []
        self._ready = collections.OrderedDict()     # (رقم، مقاس) ← صورة
        self._want = ()
        self._quit = None
        self._shown = None          # آخر ما ظهر — يبقى إن تأخّر التالي
        self._since = None          # متى ظهر أول مرة
        self.box = None             # موضعه على صورة المشهد (1920×1080)
        self.failed = False

    # ── الزمن
    def at(self, now):
        """(الزاوية، نسبةُ التي تليها، الجهة): تبدأ من الوسط ساكنةً تماماً
        وتتسارع — فلا قفزةَ حين تبدأ من الصورة الساكنة."""
        mid = (len(self._blobs) - 1) / 2.0
        a = 2 * math.pi * now / PERIOD
        # أول ثوانٍ تتدرّج السرعة من الصفر
        a -= 2 * math.pi / PERIOD * (1 - math.exp(-now))
        pos = mid + mid * math.sin(a)
        i = min(int(pos), max(0, len(self._blobs) - 2))
        return i, pos - i, 1 if math.cos(a) >= 0 else -1

    # ── الخيط الخلفي
    def start(self):
        if self._quit is not None or self.failed:
            return
        self._quit = quit_ = threading.Event()
        threading.Thread(target=self._run, args=(quit_,), daemon=True,
                         name="gold-sway").start()

    def stop(self):
        if self._quit is not None:
            self._quit.set()
            self._quit = None
            with self._cv:
                self._cv.notify_all()

    def _run(self, quit_):
        try:
            if not self._blobs:
                self._load()
            while not quit_.is_set():
                with self._cv:
                    job = next((k for k in self._want
                                if k not in self._ready), None)
                    if job is None:
                        self._cv.wait(.5)
                        continue
                img = self._decode(*job)
                with self._cv:
                    self._ready[job] = img
                    for k in [k for k in self._ready if k not in self._want]:
                        if len(self._ready) > KEEP:
                            del self._ready[k]
        except Exception:               # زينةٌ لا يتوقّف عليها الدخول
            self.failed = True

    def _load(self):
        with zipfile.ZipFile(self._path) as z:
            meta = json.loads(z.read("meta.json"))
            blobs = [z.read(f"{i:03d}.webp") for i in range(meta["count"])]
        self.box, self._blobs = meta["box"], blobs

    def _decode(self, i, w, h):
        """`read` يفكّ ويحجّم بلا قفل بايثون — فلا تنتظره الواجهة."""
        buf = QtCore.QBuffer()
        buf.setData(self._blobs[i])
        buf.open(QtCore.QIODevice.ReadOnly)
        rd = QtGui.QImageReader(buf, b"webp")
        rd.setScaledSize(QtCore.QSize(w, h))
        img = rd.read()
        if img.isNull():
            raise ValueError(rd.errorString())
        if img.format() != QtGui.QImage.Format_RGB32:
            img = img.convertToFormat(QtGui.QImage.Format_RGB32)
        return img

    # ── الرسم
    def paint(self, p, now, place, dpr):
        """يرسم زاوية اللحظة ويعيد موضعها — أو لا شيء حتى يجهز أولها."""
        if not self._blobs or self.failed:
            return None
        x, y, w, h = self.box
        (x0, y0), (x1, y1) = place(x, y), place(x + w, y + h)
        X, Y = round(x0 * dpr), round(y0 * dpr)
        W, H = round(x1 * dpr) - X, round(y1 * dpr) - Y
        i, k, way = self.at(now)
        n = len(self._blobs)
        ahead = (i + 2, i - 1) if way > 0 else (i - 1, i + 2)
        with self._cv:
            self._want = tuple((j, W, H) for j in (i, i + 1, *ahead)
                               if 0 <= j < n)
            a = self._ready.get((i, W, H))
            b = self._ready.get((i + 1, W, H))
            self._cv.notify_all()
        if a is not None and b is not None:
            self._shown = (a, b, k)
        elif self._shown is None or self._shown[0].width() != W:
            return None
        a, b, k = self._shown
        spot = QtCore.QRectF(X / dpr, Y / dpr, W / dpr, H / dpr)
        if self._since is None:
            self._since = now
        on = min(1.0, (now - self._since) / BLEND)  # يحلّ محلّ الساكنة برفق
        p.setOpacity(on)
        p.drawImage(spot, a)
        if k > .004:
            p.setOpacity(k * on)
            p.drawImage(spot, b)
        p.setOpacity(1.0)
        return spot.toAlignedRect()
