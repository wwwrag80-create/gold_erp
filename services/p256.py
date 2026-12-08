# -*- coding: utf-8 -*-
"""منحنى P-256 وتوقيع ES256 بلا أي مكتبة خارجية (5.12.28).

لـ«طرقة» التحديث في الخلفية (`services.link_push`): خدمة إشعارات الجوال
(Google لأندرويد · Apple لآيفون) لا تقبل الطرقة إلا موقَّعةً بمفتاح الرابط
(VAPID · RFC 8292) بتوقيع ECDSA على المنحنى P-256 مع SHA-256.

**لماذا بلا مكتبة**: كختم الفوترة (`services.fatoora.ec`) — الملف التنفيذي
يُبنى بـPyQt5 وحده، ومكتبة `cryptography` قد تغيب. والمطلوب محدود:
  · مفتاحٌ خاص ونقطته العامة (غير مضغوطة 65 بايت)
  · توقيعٌ خام r‖s (64 بايت) بـ«k» حتميّ (RFC 6979) — لا يعتمد على جودة
    مولّد العشوائية، ويُعاد إنتاجه للفحص
  · تحقّقٌ من التوقيع (للفحص)
مُختبرٌ بمقابلٍ مستقل في tools/check_link_push.py.
"""
import hashlib
import hmac
import secrets

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _inv(a, m=P):
    return pow(a, m - 2, m)


def _jdbl(p1):
    if p1 is None:
        return None
    x, y, z = p1
    if y == 0:
        return None
    ysq = y * y % P
    s = 4 * x * ysq % P
    z2 = z * z % P
    m = 3 * (x - z2) * (x + z2) % P            # a = −3
    x3 = (m * m - 2 * s) % P
    y3 = (m * (s - x3) - 8 * ysq * ysq) % P
    return (x3, y3, 2 * y * z % P)


def _jadd(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    z1s, z2s = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2s % P, x2 * z1s % P
    s1, s2 = y1 * z2s * z2 % P, y2 * z1s * z1 % P
    if u1 == u2:
        if s1 != s2:
            return None
        return _jdbl(p1)
    h, r = (u2 - u1) % P, (s2 - s1) % P
    h2 = h * h % P
    h3 = h * h2 % P
    u1h2 = u1 * h2 % P
    x3 = (r * r - h3 - 2 * u1h2) % P
    y3 = (r * (u1h2 - x3) - s1 * h3) % P
    return (x3, y3, h * z1 * z2 % P)


def _affine(p1):
    if p1 is None:
        return None
    x, y, z = p1
    zi = _inv(z)
    zi2 = zi * zi % P
    return (x * zi2 % P, y * zi2 * zi % P)


def _mul(k, point=(GX, GY)):
    acc, add = None, (point[0], point[1], 1)
    while k:
        if k & 1:
            acc = _jadd(acc, add)
        add = _jdbl(add)
        k >>= 1
    return _affine(acc)


def on_curve(pt):
    x, y = pt
    return (y * y - (x * x * x + A * x + B)) % P == 0


def new_private():
    """مفتاحٌ خاص جديد (عدد صحيح في [1, N−1])."""
    return secrets.randbelow(N - 1) + 1


def public_point(d):
    return _mul(int(d))


def public_bytes(d):
    """النقطة العامة غير مضغوطة: 0x04 ‖ X ‖ Y (65 بايت)."""
    x, y = public_point(d)
    return b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")


def point_from_bytes(raw):
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError("نقطةٌ غير صالحة")
    pt = (int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big"))
    if not on_curve(pt):
        raise ValueError("النقطة ليست على المنحنى")
    return pt


def _rfc6979_k(d, h1):
    x = d.to_bytes(32, "big")
    h = (int.from_bytes(h1, "big") % N).to_bytes(32, "big")
    v, k = b"\x01" * 32, b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x + h, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x + h, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        cand = int.from_bytes(v, "big")
        if 1 <= cand < N:
            return cand
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def sign(d, message):
    """ES256: توقيع ECDSA-SHA256 على `message` — r ‖ s خام (64 بايت)."""
    d = int(d)
    h1 = hashlib.sha256(message).digest()
    e = int.from_bytes(h1, "big")
    k = _rfc6979_k(d, h1)
    while True:
        r = _mul(k)[0] % N
        s = _inv(k, N) * (e + r * d) % N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")
        k = (k + 1) % N or 1


def verify(pub, message, sig):
    """تحقّقٌ من توقيع r ‖ s — `pub` نقطةٌ (x, y) أو 65 بايت."""
    if isinstance(pub, (bytes, bytearray)):
        pub = point_from_bytes(bytes(pub))
    if len(sig) != 64:
        return False
    r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
    if not (1 <= r < N and 1 <= s < N):
        return False
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = _inv(s, N)
    u1, u2 = e * w % N, r * w % N
    a = (GX, GY, 1)
    b = (pub[0], pub[1], 1)
    acc = None
    # جمع u1·G + u2·Q دفعةً واحدة (Shamir)
    ab = _jadd(a, b)
    for i in range(max(u1.bit_length(), u2.bit_length()) - 1, -1, -1):
        acc = _jdbl(acc)
        b1, b2 = (u1 >> i) & 1, (u2 >> i) & 1
        if b1 and b2:
            acc = _jadd(acc, ab)
        elif b1:
            acc = _jadd(acc, a)
        elif b2:
            acc = _jadd(acc, b)
    pt = _affine(acc)
    return pt is not None and pt[0] % N == r
