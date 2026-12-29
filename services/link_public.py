# -*- coding: utf-8 -*-
"""هل يصل الجوال إلى هذا الجهاز؟ — الطريق نفسه الذي يسلكه (5.12.137).

كان «فحص الرابط» يفتح العنوان من هذا الجهاز، وTailscale يجيبه **من داخل
الجهاز** بلا إنترنت — فيقول «يعمل» والجوال لا يصل (عنوانٌ انتقل من كمبيوترٍ
إلى آخر ولم ينتشر بعد). الآن يُسأل دليل العناوين العام في الإنترنت عن العنوان،
ثم يُفتح من هناك كما يفتحه الجوال: بالشهادة نفسها، وبعلامة البرنامج في الرد.

الحكم: True يصل · False لا يصل (ومعه أين وقف) · None تعذّر السؤال (لا إنترنت
أو شبكةٌ تمنعه) — ولا يُحكم حينها بشيء.
"""
import http.client
import ipaddress
import json
import socket
import ssl
import time
import urllib.request
from urllib.parse import quote

DOH = ("https://cloudflare-dns.com/dns-query?type=A&name=",
       "https://dns.google/resolve?type=A&name=")
T_DNS, T_OPEN = 7, 20

TITLES = {
    "ok": "الرابط يُفتح من الإنترنت كما يفتحه الجوال",
    "dns": "العنوان لم يصل إلى الجوالات بعد",
    "relay": "الجوال لا يصل إلى هذا الجهاز بعد",
}
DETAILS = {
    "dns": "دليل العناوين في الإنترنت لا يعرف هذا العنوان بعد — يصل خلال"
           " دقائق عادةً وقد يطول. لا يُغيَّر الرابط: الجوال يعرض آخر نسخةٍ"
           " عليه، ويتحدّث وحده حين يصل.",
    "relay": "العنوان معروفٌ في الإنترنت، لكن الطريق منه إلى البرنامج لم"
             " يكتمل — يعيد البرنامج توجيهه وحده.",
}


def lookup(host):
    """عناوين الاسم في الإنترنت: قائمة (قد تكون فارغة) — أو None إن تعذّر
    السؤال من هذا الجهاز."""
    from services import tls
    asked, out = False, []
    for u in DOH:
        try:
            req = urllib.request.Request(
                u + quote(host), headers={"Accept": "application/dns-json"})
            with tls.urlopen(req, timeout=T_DNS) as r:
                j = json.loads(r.read(65536).decode("utf-8"))
            if j.get("Status") not in (0, 3):
                continue                     # خللٌ في الدليل نفسه، لا جواب
            asked = True
            for a in j.get("Answer") or []:
                if a.get("type") == 1 and _public(a.get("data")) \
                        and a["data"] not in out:
                    out.append(a["data"])
        except Exception:                            # noqa: BLE001
            continue
        if out:
            break
    return out if asked else None


def _public(ip):
    try:
        return ipaddress.ip_address(str(ip)).is_global
    except ValueError:
        return False


class _At(http.client.HTTPSConnection):
    """اتصالٌ بعنوانٍ بعينه في الإنترنت، والاسم والشهادة اسم الرابط."""

    def __init__(self, host, ip, timeout, ctx):
        super().__init__(host, 443, timeout=timeout, context=ctx)
        self._ip, self._c = ip, ctx

    def connect(self):
        s = socket.create_connection((self._ip, 443), self.timeout)
        try:
            self.sock = self._c.wrap_socket(s, server_hostname=self.host)
        except Exception:
            s.close()
            raise


def fetch(host, ip, path, timeout=T_OPEN):
    """(رمز HTTP، رؤوس الرد) من ذلك العنوان — كما يفتحه الجوال."""
    from services import tls
    c = _At(host, ip, timeout, tls.context())
    try:
        c.request("GET", path, headers={"User-Agent": "LinkGuard"})
        r = c.getresponse()
        r.read(4096)
        return r.status, dict(r.getheaders())
    finally:
        c.close()


def probe(host, path):
    """الحكم: {"ok", "step", "title", "detail", "at"}."""
    def out(ok, step, why=""):
        d = DETAILS.get(step, "")
        return {"ok": ok, "step": step, "title": TITLES.get(step, ""),
                "detail": d + (f" ({why})" if why else ""), "at": time.time()}
    ips = lookup(host)
    if ips is None:
        return out(None, "unknown")
    if not ips:
        return out(False, "dns")
    why = ""
    for ip in ips[:2]:
        try:
            code, h = fetch(host, ip, path)
        except ssl.SSLCertVerificationError:
            # برنامج حمايةٍ على هذا الجهاز يعترض الاتصال بشهادته: ليس ما يراه
            # الجوال — فلا يُحكم به
            return out(None, "unknown")
        except Exception as e:                       # noqa: BLE001
            why = type(e).__name__
            continue
        if any(k.lower() == "x-mw" and str(v).strip() == "1"
               for k, v in h.items()):
            return out(True, "ok")
        why = f"HTTP {code}"
    return out(False, "relay", why)
