# -*- coding: utf-8 -*-
"""خيوط الذهب المتحركة في شاشة الدخول البيضاء (5.12.149، «فنية» وحدها).

طلب صاحب النظام: «خطوط خفيفه ف شاشه تسجيل الدخول متحركه» و«لاتكثرها، خليها
بسيطه مش كثيره هاديه».

* **شريطان من خيوطٍ رفيعة** — تسعةُ خيوطٍ في الشاشة كلها — كلٌّ يلتفّ ببطءٍ كسلكٍ مجدول، ويسري عليها بريقُ الذهب:
  لون كل خيطٍ من زاويته — غامقٌ فذهبيٌّ ففاتحٌ فلمعة. وومضاتٌ صغيرة
  متباعدة.
* **لا تمرّ خلف الكتابة على أي مقاس**: مواضعها من حوافّ النافذة نفسها.
* **خفيفةٌ على الجهاز**: لا مقطعَ ولا كرتَ شاشة. يُعاد رسم مواضعها وحدها لا
  الشاشة، والإطار التالي لا يأتي إلا بعد أربعة أمثال كلفة الذي قبله
  (`Pace`) — فلا تأخذ من المعالج إلا ربعه في أضعف جهاز، ثم تسكن إن عجز.
"""
import math

from PyQt5 import QtCore, QtGui

FRAME = 40                  # مدة الإطار: 25 في الثانية
TOO_SLOW = 70               # إطارٌ يأخذ أكثر من هذا: الجهاز لا يحتملها
GROW = 3.0                  # ثوانٍ يُرسم فيها الشريط من أوله إلى آخره
STILL = 31.0                # لحظةٌ حسنة للساكنة (من أطفأ الحركة في ويندوز)

# (نقاط المسار بنسبة النافذة · نصف العرض بنسبة الارتفاع · عدد الخيوط ·
#  التفافات · سرعة الالتفاف · طور · عدد النقاط)
RIBBONS = (
    (((-.04, .34), (.09, .25), (.22, .17), (.335, .23), (.425, .19),
      (.48, .06), (.515, -.07)), .050, 5, 1.1, .17, .4, 60),
    (((-.04, .92), (.11, .975), (.29, .955), (.47, .978), (.65, .974),
      (.82, .982), (.930, .92), (.967, .73), (.988, .52), (1.04, .36)),
     .024, 4, 1.8, .19, .9, 96),
)
# ومضاتٌ: (س، ص، نصف القطر، الدورة بالثواني، الطور) — نِسبٌ من النافذة
STARS = ((.050, .070, .016, 11.0, 1.0), (.968, .275, .013, 12.5, 5.2))
# وعلى الذهب نفسه: بنقاط صورة المشهد (1920×1080)
GLINTS = ((634, 503, .020, 11.5, 7.0), (845, 528, .022, 13.0, .4))

_KEYS = ((0.0, (201, 150, 38)), (.22, (221, 176, 62)), (.42, (240, 206, 110)),
         (.50, (255, 240, 190)), (.58, (240, 206, 110)),
         (.80, (214, 168, 52)), (1.0, (201, 150, 38)))


def _lut(n=64):
    """بريق الذهب في نصف دورة: من الكهرمانيّ إلى اللمعة ويعود."""
    out = []
    for i in range(n):
        q = i / n
        for (a, ca), (b, cb) in zip(_KEYS, _KEYS[1:]):
            if a <= q <= b:
                k = (q - a) / (b - a)
                out.append(tuple(round(x + (y - x) * k)
                                 for x, y in zip(ca, cb)))
                break
    return out


GOLD = _lut()


def _spline(pts, n):
    """نقاطٌ على منحنى B-spline يتبع المعطاة: انحناؤه متّصل فلا ركنَ فيه."""
    pts = [tuple(2 * a - b for a, b in zip(pts[0], pts[1])), *pts,
           tuple(2 * a - b for a, b in zip(pts[-1], pts[-2]))]
    out, m = [], len(pts) - 3
    for i in range(n):
        q = i * m / (n - 1)
        k = min(int(q), m - 1)
        f = q - k
        w = ((1 - f) ** 3, 3 * f ** 3 - 6 * f * f + 4,
             3 * (f + f * f - f ** 3) + 1, f ** 3)
        out.append(tuple(sum(q * v for q, v in zip(w, axis)) / 6
                         for axis in zip(*pts[k:k + 4])))
    return out


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class _Ribbon:
    """شريطٌ واحد بمقاس النافذة: ما لا يتغيّر مع الزمن يُحسب مرةً هنا."""

    def __init__(self, spec, w, h):
        pts, half, self.count, turns, self.speed, phase, n = spec
        self.n = n
        base = [(x * w, y * h) for x, y in _spline(pts, n)]
        self.rows, tones = [], []
        for i, (x, y) in enumerate(base):
            (ax, ay), (bx, by) = base[max(i - 1, 0)], base[min(i + 1, n - 1)]
            d = math.hypot(bx - ax, by - ay) or 1.0
            nx, ny = -(by - ay) / d, (bx - ax) / d
            t = i / (n - 1)
            a = phase + turns * math.pi * t
            s = phase * 2 + 5.2 * t
            tones.append(a)
            self.rows.append((x, y, nx * half * h, ny * half * h,
                              math.cos(a), math.sin(a),
                              math.cos(s), math.sin(s)))
        # التدرّج على امتداد الشريط: كل محطةٍ بموضع نقطتها على خطّه
        (x0, y0), (x1, y1) = base[0], base[-1]
        self.ends = (x0, y0, x1, y1)
        ll = (x1 - x0) ** 2 + (y1 - y0) ** 2
        self.stops, last = [], -1.0
        for i in range(0, n, 3):
            q = ((base[i][0] - x0) * (x1 - x0)
                 + (base[i][1] - y0) * (y1 - y0)) / ll
            if last < q <= 1.0:
                last = q
                self.stops.append((max(0.0, q), i / (n - 1), tones[i]))
        self.pen = max(.85, 1.05 * h / 1080.0)      # سماكةٌ بمقاس الشاشة
        self.lean = .35 if y1 < y0 else -.35        # عموديٌّ على ميله

    def lines(self, now):
        """خيوطه في هذه اللحظة: قائمةُ نقاطٍ لكل خيط."""
        c, s = math.cos(self.speed * now), math.sin(self.speed * now)
        c2, s2 = math.cos(.26 * now), math.sin(.26 * now)
        mid, side, arch = [], [], []
        for x, y, nx, ny, ca, sa, cb, sb in self.rows:
            cos, sin = ca * c - sa * s, sa * c + ca * s
            sway = .30 * (sb * c2 - cb * s2)        # تموّجٌ خفيف
            mid.append((x + nx * sway, y + ny * sway))
            side.append((nx * cos, ny * cos))
            arch.append((nx * .55 * sin, ny * .55 * sin))
        out, point = [], QtCore.QPointF
        for j in range(self.count):
            u = 2.0 * j / (self.count - 1) - 1.0
            v = 1.0 - u * u
            out.append([point(mx + sx * u + bx * v, my + sy * u + by * v)
                        for (mx, my), (sx, sy), (bx, by)
                        in zip(mid, side, arch)])
        return out

    def brush(self, now, u, grown):
        """لونُ خيطٍ على امتداده: زاويته الآن تقول أين اللمعة."""
        g = QtGui.QLinearGradient(*self.ends)
        turn, stops = self.speed * now, []
        for q, t, a in self.stops:
            r, gr, b = GOLD[int((a + turn + u * .8) * 20.372) % 64]
            fade = min(1.0, t * 9, (1 - t) * 9, max(0.0, (grown - t) * 6))
            stops.append((q, QtGui.QColor(r, gr, b, int(235 * fade))))
        g.setStops(stops)
        return QtGui.QBrush(g)

    def paint(self, p, now, grown):
        """يرسمه ويعيد مواضعه مستطيلاتٍ صغيرة (ليُعاد رسمها وحدها).

        القلم نقطةُ شاشةٍ واحدة دائماً — مسارُ Qt السريع (أربعة أضعاف) —
        والأعرض خطّان متلاصقان، فتبقى خفيفةً على 4K أيضاً."""
        lines = self.lines(now)
        dot = 1.0 / max(1.0, p.device().devicePixelRatioF())
        wide = 1 if self.pen / dot <= 1.2 else 2
        for j, pts in enumerate(lines):
            brush = self.brush(now, 2.0 * j / (self.count - 1) - 1.0, grown)
            p.setPen(QtGui.QPen(brush, dot, QtCore.Qt.SolidLine,
                                QtCore.Qt.FlatCap, QtCore.Qt.BevelJoin))
            line = QtGui.QPolygonF(pts)
            n = wide + (j in (0, self.count - 1))   # والحافتان أوضح
            for i in range(n):
                k = (2 * i - n + 1) * dot
                p.drawPolyline(line.translated(k * abs(self.lean),
                                               k * self.lean))
        return self.boxes(lines)

    def boxes(self, lines, step=6):
        out = []
        for a in range(0, self.n - 1, step):
            part = [q for pts in lines for q in pts[a:a + step + 1:2]]
            part += [pts[min(a + step, self.n - 1)] for pts in lines]
            xs, ys = [q.x() for q in part], [q.y() for q in part]
            x, y = int(min(xs)) - 5, int(min(ys)) - 5
            out.append(QtCore.QRect(x, y, int(max(xs)) + 6 - x,
                                    int(max(ys)) + 6 - y))
        return out


def _spark(p, x, y, r, light, white):
    """بريقٌ رباعيّ بهالةٍ خفيفة."""
    if white:
        g = QtGui.QRadialGradient(x, y, r)
        g.setColorAt(0, QtGui.QColor(255, 255, 255, int(200 * light)))
        g.setColorAt(.35, QtGui.QColor(255, 246, 208, int(90 * light)))
        g.setColorAt(1, QtGui.QColor(255, 246, 208, 0))
        p.fillRect(QtCore.QRectF(x - r, y - r, 2 * r, 2 * r), g)
    path, slim = QtGui.QPainterPath(), .11 * r
    path.moveTo(x, y - r)
    for ax, ay, bx, by in ((slim, -slim, .72 * r, 0), (slim, slim, 0, r),
                           (-slim, slim, -.72 * r, 0),
                           (-slim, -slim, 0, -r)):
        path.quadTo(x + ax, y + ay, x + bx, y + by)
    p.fillPath(path, QtGui.QColor(255, 255, 255, int(255 * light)) if white
               else QtGui.QColor(224, 178, 60, int(235 * light)))


class Pace:
    """متى الإطار التالي: أربعة أمثال كلفة الأخيرة — و`None` حين يعجز."""

    def __init__(self):
        self.cost = 0.0
        self.seen = 0

    def next(self, ms):
        self.seen += 1
        self.cost = ms if self.seen == 1 else self.cost * .85 + ms * .15
        if self.seen > 40 and self.cost > TOO_SLOW:
            return None
        return int(max(FRAME, self.cost * 4))


class GoldThreads:
    """الأشرطة والومضات بمقاس نافذةٍ واحدة."""

    def __init__(self, w, h, place=None):
        self.size = (w, h)
        self.ribbons = [_Ribbon(s, w, h) for s in RIBBONS]
        self.sparks = [(x * w, y * h, r * h, every, at, False)
                       for x, y, r, every, at in STARS]
        for x, y, r, every, at in GLINTS if place else ():
            gx, gy = place(x, y)
            self.sparks.append((gx, gy, r * h, every, at, True))
        self.region = QtGui.QRegion()       # حيث رُسمت آخر مرة

    def _light(self, now, every, at):
        """الومضة تتّقد لحظةً ثم تخبو بقية دورتها."""
        q = ((now + at) % every) / every
        return math.sin(q / .3 * math.pi) ** 2 if q < .3 else 0.0

    def paint(self, p, now=None):
        """`now` ثوانٍ منذ بدأت — أو بلا قيمةٍ: ساكنةٌ مكتملة."""
        still = now is None
        grown = 1.2 if still else 1.2 * _smooth(now / GROW)
        now = STILL if still else now
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        region = QtGui.QRegion()
        for r in self.ribbons:
            for box in r.paint(p, now, grown):
                region += box
        p.setPen(QtCore.Qt.NoPen)
        for x, y, r, every, at, white in self.sparks:
            k = (.0 if white else .8) if still else self._light(
                now, every, at) * _smooth((now - .8) / 1.5)
            if k > .02:
                _spark(p, x, y, r * (.55 + .45 * k), k, white)
            region += QtCore.QRect(int(x - r) - 2, int(y - r) - 2,
                                   int(2 * r) + 5, int(2 * r) + 5)
        p.restore()
        self.region = region
