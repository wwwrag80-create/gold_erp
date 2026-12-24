# -*- coding: utf-8 -*-
"""عناوين هذا الجهاز التي يبلغها الجوال — **بإنترنت أو بدونه** (5.12.97).

تصوير الصورة بالجوال يحتاج أن يكون الجوال والكمبيوتر على شبكةٍ واحدة، ولا
يحتاج إنترنت. وكان العنوان يُعرف من «الطريق إلى الإنترنت»: فإن كانت نقطة
الاتصال بلا إنترنت، أو كان الجهاز على سلكٍ له إنترنت وعلى واي فاي الجوال
معاً، حمل الرمز عنواناً لا يبلغه الجوال فقيل «لازم نقطة الاتصال فيها نت».

هنا تُقرأ بطاقات الشبكة نفسها: كل بطاقةٍ عاملة وعنوانها ونوعها، ويُرتَّب ما
يبلغه الجوال أولاً — شبكةٌ يبثّها هذا الجهاز، ثم الواي فاي، ثم السلك — وتُترك
البطاقات الوهمية (VPN · VMware · Hyper-V …).
"""
import ipaddress
import socket
import sys

# نوع البطاقة ← ترتيبها: الجوال يصل بالواي فاي أصلاً، فشبكتُه قبل السلك
RANK = {"direct": 0, "wifi": 1, "cable": 2, "other": 3}
LABELS = {"direct": "شبكة يبثّها هذا الجهاز", "wifi": "شبكة الواي فاي",
          "cable": "شبكة السلك (الراوتر)", "other": "شبكة أخرى"}

_FAKE = ("vmware", "virtualbox", "hyper-v", "vethernet", "wsl", "tap-",
         "tap adapter", "tunnel", "vpn", "tailscale", "wireguard", "zerotier",
         "docker", "npcap", "loopback", "hamachi", "radmin", "wintun",
         "teredo", "isatap", "nordlynx", "openvpn", "anydesk", "sandbox")
_TAILNET = ipaddress.ip_network("100.64.0.0/10")


def kind_of(name, desc, if_type):
    """نوع البطاقة من اسمها ووصفها ورقم نوعها في ويندوز."""
    text = f"{name} {desc}".casefold()
    if "wi-fi direct" in text or "hosted network" in text:
        return "direct"           # بثّ البرنامج أو «نقطة الاتصال» في ويندوز
    if any(w in text for w in _FAKE):
        return "fake"
    if if_type == 71:
        return "wifi"
    if if_type == 6 and "bluetooth" not in text:
        return "cable"
    return "other" if if_type == 6 else "fake"     # بلوتوث: ممكن، أخيراً


def usable(ip):
    """هل يصلح هذا العنوان لجوالٍ على الشبكة نفسها؟"""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return (a.version == 4 and a.is_private and not a.is_loopback
            and not a.is_link_local and a not in _TAILNET)


def rank(adapters):
    """[{ip, name, desc, kind}] الصالحة مرتّبةً بما يبلغه الجوال أولاً."""
    good = [a for a in adapters if a["kind"] != "fake" and usable(a["ip"])]
    return sorted(good, key=lambda a: (RANK[a["kind"]],
                                       not a.get("gateway", False)))


def addresses():
    """عناوين الجهاز التي يبلغها الجوال الآن — الأقرب أولاً."""
    try:
        found = _windows() if sys.platform.startswith("win") else _posix()
    except Exception:                                   # noqa: BLE001
        found = []
    out, seen = [], set()
    for a in rank(found):
        if a["ip"] not in seen:
            seen.add(a["ip"])
            out.append(a)
    return out


def _posix():
    import fcntl
    import struct
    out = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _i, name in socket.if_nameindex():
            try:
                raw = fcntl.ioctl(s.fileno(), 0x8915, struct.pack(
                    "256s", name[:15].encode()))
            except OSError:
                continue
            wifi = name.startswith(("wl", "ap"))
            out.append({"ip": socket.inet_ntoa(raw[20:24]), "name": name,
                        "desc": "", "gateway": False,
                        "kind": "wifi" if wifi else "fake" if name.startswith(
                            ("lo", "docker", "veth", "br-", "tun", "tap",
                             "tailscale", "virbr")) else "cable"})
    finally:
        s.close()
    return out


def _windows():
    import ctypes as C
    from ctypes import wintypes as W

    class SockAddr(C.Structure):
        _fields_ = [("family", C.c_ushort), ("port", C.c_ushort),
                    ("addr", C.c_ubyte * 4), ("rest", C.c_ubyte * 8)]

    class SocketAddress(C.Structure):
        _fields_ = [("sa", C.POINTER(SockAddr)), ("size", C.c_int)]

    class Address(C.Structure):              # عنوانٌ أو بوابة — أولُهما واحد
        pass
    Address._fields_ = [("length", W.ULONG), ("flags", W.DWORD),
                        ("next", C.POINTER(Address)),
                        ("address", SocketAddress)]

    class Adapter(C.Structure):
        pass
    Adapter._fields_ = [
        ("alignment", C.c_ulonglong), ("next", C.POINTER(Adapter)),
        ("adapter", C.c_char_p), ("unicast", C.POINTER(Address)),
        ("anycast", C.c_void_p), ("multicast", C.c_void_p),
        ("dns", C.c_void_p), ("suffix", C.c_wchar_p),
        ("desc", C.c_wchar_p), ("name", C.c_wchar_p),
        ("mac", C.c_ubyte * 8), ("mac_len", W.ULONG), ("flags", W.ULONG),
        ("mtu", W.ULONG), ("if_type", W.DWORD), ("status", C.c_int),
        ("index6", W.DWORD), ("zones", W.ULONG * 16),
        ("prefix", C.c_void_p), ("tx", C.c_ulonglong), ("rx", C.c_ulonglong),
        ("wins", C.c_void_p), ("gateway", C.POINTER(Address))]

    fn = C.WinDLL("iphlpapi").GetAdaptersAddresses
    fn.argtypes = [W.ULONG, W.ULONG, C.c_void_p, C.c_void_p,
                   C.POINTER(W.ULONG)]
    fn.restype = W.ULONG
    size = W.ULONG(32 * 1024)
    for _try in range(4):
        buf = C.create_string_buffer(size.value)
        # IPv4 وحده، ومعه البوابات — وبلا ما لا يلزم
        rc = fn(socket.AF_INET, 0x80 | 0x2 | 0x4 | 0x8, None, buf,
                C.byref(size))
        if rc != 111:                        # ERROR_BUFFER_OVERFLOW
            break
    if rc != 0:
        return []
    out, p = [], C.cast(buf, C.POINTER(Adapter))
    while p:
        a = p.contents
        if a.status == 1:                    # عاملةٌ الآن
            u = a.unicast
            while u:
                sa = u.contents.address.sa
                if sa and sa.contents.family == socket.AF_INET:
                    out.append({
                        "ip": ".".join(str(b) for b in sa.contents.addr),
                        "name": a.name or "", "desc": a.desc or "",
                        "kind": kind_of(a.name or "", a.desc or "",
                                        a.if_type),
                        "gateway": bool(a.gateway)})
                u = u.contents.next
        p = a.next
    return out
