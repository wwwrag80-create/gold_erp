# -*- coding: utf-8 -*-
"""Proof on real Windows (CI only): the ZATCA gateway connects even when the
machine lacks its root certificate (GlobalSign Root R46).

    python tools/win_zatca_tls.py

Removes that root from the runner's stores, shows that Python's default
context then fails exactly like the user's PC, and that the app's own
context (services/tls.py) connects and passes the whole sandbox cycle.
Destructive to the machine's certificate store — refuses to run outside CI.
"""
import hashlib
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
if sys.platform != "win32" or not os.environ.get("CI"):
    sys.exit("CI on Windows only")
os.environ["GOLD_ERP_DATA_DIR"] = tempfile.mkdtemp(prefix="wz_")
HOST = "https://gw-fatoora.zatca.gov.sa/"
R46 = "53A2B04BCA6BD645E6398A8EC40DD2BF77C3A290"


def in_store():
    return [s for s in ("ROOT", "CA") for der, enc, _t in
            ssl.enum_certificates(s) if enc == "x509_asn"
            and hashlib.sha1(der).hexdigest().upper() == R46]


print("root in this machine:", in_store() or "no")
for store in ("Root", "AuthRoot", "CA"):
    for user in ([], ["-user"]):
        subprocess.run(["certutil", *user, "-delstore", store, R46],
                       capture_output=True)
print("after removal:", in_store() or "no")


def attempt(ctx):
    try:
        with urllib.request.urlopen(urllib.request.Request(
                HOST, headers={"User-Agent": "GoldERP-EGS/ci"}),
                timeout=30, context=ctx) as r:
            return f"connected {r.status}"
    except urllib.error.HTTPError as e:
        return f"connected {e.code}"
    except Exception as e:                           # noqa: BLE001
        return f"FAILED {e}"


before = attempt(ssl.create_default_context())
print("python default context :", before)
from services import tls  # noqa: E402
after = attempt(tls.context())
print("app context           :", after)
from services.fatoora import onboard, profile as pf  # noqa: E402
keys = pathlib.Path(tempfile.mkdtemp())
pf.keys_dir = lambda: keys
res = onboard.quick_test()
for _ in range(3):
    # خادم الهيئة التجريبي يحدّ الطلبات (429) حين تسأله أجهزة الفحص معاً:
    # تُعاد الدورة كاملةً بعد المهلة التي يطلبها — ولا تُعدّ ناجحةً بلا نجاحها
    if res["ok"] or not any("طلباتٌ كثيرة" in str(s["detail"])
                            for s in res["steps"] if not s["ok"]):
        break
    print("   sandbox is rate limiting (429) - waiting 70s")
    time.sleep(70)
    res = onboard.quick_test()
for s in res["steps"]:
    print("  ", "OK " if s["ok"] else "BAD", s["title"], "|", s["detail"])
ok = not in_store() and "unable to get local issuer" in before \
    and after.startswith("connected") and res["ok"]
print("RESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
