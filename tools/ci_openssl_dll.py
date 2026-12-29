# -*- coding: utf-8 -*-
"""مكتبة التشفير الأحدث (OpenSSL) في نسخة ويندوز (5.12.134).

    python tools/ci_openssl_dll.py                   قبل البناء: يضعها في بايثون
    python tools/ci_openssl_dll.py --verify مجلد     بعده: هل دخلت البناء وحدها؟

آخر مثبّتٍ لبايثون 3.11 يأتي بالإصدار 3.0.13 (يناير 2024). هذا يضع مكانه أحدث
إصدارٍ من الفرع طويل الدعم (3.5 — حتى أبريل 2030) من ملفات مؤسسة بايثون نفسها،
موقّعةً منها، وببصمةٍ مثبتة هنا: أي ملفٍ غيرها يوقف البناء. ونسخ Qt القديمة
(1.1.1 وما يلتقطه البناء من الجهاز) لا يستعملها البرنامج — تُحذف من البناء
(`core/build.py`: `drop_old_ssl`).
"""
import hashlib
import pathlib
import re
import shutil
import ssl
import struct
import subprocess
import sys
import time
import urllib.request

VERSION = "3.5.10"
URL = ("https://raw.githubusercontent.com/python/cpython-bin-deps/"
       "openssl-bin-%s/%s/%s")
SHA256 = {
    "amd64": {
        "libcrypto-3.dll": "2e9c9fc7863e9eeb8bc5a75b6e149425"
                           "fe89e55bd6215928daeedba495baa01a",
        "libssl-3.dll": "bb341d208efc9bd568ee39200c7fe590"
                        "057a4ffc08f1553978e11cd740e0caa9"},
    "win32": {
        "libcrypto-3.dll": "8301e30f78bbe94ad5d7cf25d6ae3a9e"
                           "6a9874c23adad70f499280073079aeca",
        "libssl-3.dll": "d0308af9a8709cd4b8252237bd28a7ef"
                        "632d5304c99ff1990d69ea643d80795b"},
}
# ما يستعمله البرنامج من التشفير، ثم اتصالٌ حقيقي بكل موقعٍ يتصل به
TRY = """
import hashlib, hmac, ssl, sys, urllib.request, urllib.error
assert hashlib.sha256("ذهب".encode()).hexdigest() == \
    "%s"
assert hashlib.pbkdf2_hmac("sha256", b"p", b"s", 1000).hex()[:16] == "%s"
assert len(hashlib.scrypt(b"p", salt=b"s", n=16384, r=8, p=1)) == 64
assert hmac.new(b"k", b"m", "sha512").digest_size == 64
bad = []
for u in ("https://gw-fatoora.zatca.gov.sa/", "https://supabase.com/",
          "https://github.com/", "https://api.cloudflare.com/"):
    for again in (1, 2, 3):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    u, headers={"User-Agent": "Mozilla/5.0"}),
                    timeout=30, context=ssl.create_default_context()) as r:
                say = r.status
        except urllib.error.HTTPError as e:
            say = e.code
        except Exception as e:
            say = "FAILED " + repr(e)
        if not str(say).startswith("FAILED"):
            break
    print("  ", u, say, file=sys.stderr)
    bad += [u] if str(say).startswith("FAILED") else []
assert len(bad) < 3, bad
print(ssl.OPENSSL_VERSION.split()[1])
""" % (hashlib.sha256("ذهب".encode()).hexdigest(),
       hashlib.pbkdf2_hmac("sha256", b"p", b"s", 1000).hex()[:16])


def sha(b):
    return hashlib.sha256(b).hexdigest()


def folder():
    return pathlib.Path(sys.base_prefix) / "DLLs"


def fetch(url):
    for i in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except OSError as e:
            if i == 3:
                raise SystemExit(f"✘ لم تُنزَّل: {url} — {e}")
            time.sleep(5 * (i + 1))


def install():
    arch = "amd64" if struct.calcsize("P") == 8 else "win32"
    new = {n: fetch(URL % (VERSION, arch, n)) for n in SHA256[arch]}
    for n, b in new.items():
        if sha(b) != SHA256[arch][n]:
            raise SystemExit(f"✘ بصمة {n} غير المثبتة: {sha(b)}")
    before = ssl.OPENSSL_VERSION
    for n in new:                        # المحمَّلة لا يُكتب فوقها: تُنقل جانباً
        old = folder() / (n + ".old")
        if not old.exists():
            (folder() / n).rename(old)
    for n, b in new.items():
        (folder() / n).write_bytes(b)
    got = subprocess.run([sys.executable, "-X", "utf8", "-c", TRY],
                         capture_output=True, text=True, encoding="utf-8")
    print(got.stderr)
    if got.returncode or got.stdout.strip() != VERSION:
        for n in new:
            shutil.copy2(folder() / (n + ".old"), folder() / n)
        raise SystemExit(f"✘ لم تعمل: {got.stdout}")
    print(f"✔ مكتبة التشفير OpenSSL {VERSION} ({arch}) — كانت {before}")


def verify(built):
    """في البناء هذه المكتبة وحدها، ولا ملفّ يطلب غيرها."""
    import pefile
    built = pathlib.Path(built)
    arch = "amd64" if struct.calcsize("P") == 8 else "win32"
    ours = re.compile(r"(lib(crypto|ssl)|ssleay|libeay|libpq)", re.I)
    found = {f.name.lower(): sha(f.read_bytes())
             for f in built.rglob("*") if f.is_file() and ours.match(f.name)}
    if found != SHA256[arch]:
        raise SystemExit(f"✘ مكتبات التشفير في البناء: {found}")
    want = set()
    for f in built.rglob("*"):
        if f.suffix.lower() not in (".dll", ".pyd", ".exe"):
            continue
        try:
            pe = pefile.PE(str(f), fast_load=True)
        except pefile.PEFormatError:
            continue
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        for x in (getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
                  + getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])):
            n = x.dll.decode("ascii", "replace").lower()
            if ours.match(n):
                want.add((n, f.name))
        pe.close()
    lost = [x for x in want if x[0] not in found]
    if lost or not want:
        raise SystemExit(f"✘ ملفّاتٌ تطلب مكتبةً ليست في البناء: {lost}")
    print(f"✔ البناء يحمل OpenSSL {VERSION} وحده — يستعمله: "
          + "، ".join(sorted({f for _n, f in want})))


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    if "--verify" in sys.argv:
        verify(sys.argv[sys.argv.index("--verify") + 1])
    else:
        install()
