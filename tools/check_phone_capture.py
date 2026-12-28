"""تصوير صورةٍ بالجوال لخانة الصورة (5.12.68).

    python3 tools/check_phone_capture.py

النقر على خانة الصورة: «📁 من ملفات الجهاز» أو «📱 تصوير بالجوال (QR)».
الثاني يُظهر رمز QR يُمسح بالجوال فتُفتح صفحةٌ على خادم الجهاز: الكاميرا ←
المعاينة ← «✔ موافق» ← تظهر الصورة في الخانة. يُفحص الخادم وأمانه (رمزٌ
لصورةٍ واحدة · صلاحية · صورةٌ حقيقية فقط · حدّ الحجم)، والنافذتان، وشاشة
المبيعات — وصفحة الجوال نفسها في متصفّحٍ حقيقي بمقاس جوال إن وُجد.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="phone_cap_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from services import phone_capture as pc, photo_server  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


# طلباتٌ محلية مباشرة — بلا وسيط الشبكة
_OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(method, url, body=None, ctype="image/jpeg"):
    req = urllib.request.Request(url, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", ctype)
    try:
        with _OPEN.open(req, timeout=15) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read()
        except ConnectionError:      # رُفض الكبير وأُغلق الاتصال أثناء رفعه
            return e.code, b""
    except (urllib.error.URLError, ConnectionError) as e:
        # الخادم يرفض الطلب الكبير ويغلق الاتصال قبل قراءته
        return -1, str(e).encode()


def png_bytes(color="#c8a040", size=(320, 240)):
    img = QtGui.QImage(size[0], size[1], QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor(color))
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


T = pathlib.Path(os.environ["JADEITE_DATA_DIR"])
PNG = png_bytes()

print("── 1) الرمز والصفحة")
tok = pc.new_session()
urls = pc.urls(tok)
check("رابطٌ على الشبكة نفسها يحمل الرمز", urls and urls[0][1].startswith(
    "http://") and urls[0][1].endswith(f"/cap/{tok}"), urls)
addr = photo_server.current()
LOCAL = f"http://127.0.0.1:{addr[1]}/cap/"
code, page = http("GET", LOCAL + tok)
page = page.decode("utf-8", "replace")
check("الصفحة تُفتح على الجوال: كاميرا · اختيار من الصور · موافق",
      code == 200 and 'capture="environment"' in page
      and "افتح الكاميرا" in page and "موافق" in page
      and "اختر من صور الجوال" in page, code)
check("وتُصغَّر الصورة في الجوال قبل الإرسال (1600 بكسل JPEG)",
      "max=1600" in page and "image/jpeg" in page)
check("رمزٌ لا وجود له: «انتهت صلاحية الرمز»",
      http("GET", LOCAL + "xyz")[0] == 410)

print("── 1ب) العنوان بلا إنترنت (5.12.97)")
from services import hotspot, lan  # noqa: E402


def card(ip, name, desc, t, gw=False):
    return {"ip": ip, "name": name, "desc": desc, "gateway": gw,
            "kind": lan.kind_of(name, desc, t)}


WIFI = ("Wi-Fi", "Intel(R) Wi-Fi 6 AX201 160MHz", 71)
CABLE = ("Ethernet", "Realtek PCIe GbE Family Controller", 6)
FAKES = [card("172.29.16.1", "vEthernet (WSL)", "Hyper-V Virtual Ethernet", 6),
         card("192.168.56.1", "Ethernet 3", "VirtualBox Host-Only", 6),
         card("100.101.5.6", "Tailscale", "Tailscale Tunnel", 53),
         card("10.8.0.2", "NordLynx", "NordLynx Tunnel", 53),
         card("169.254.10.9", *WIFI), card("127.0.0.1", "Loopback", "", 24)]


def first(*cards):
    return [a["ip"] for a in lan.rank(FAKES + list(cards))]


check("نقطة اتصال الجوال بلا إنترنت: عنوان الواي فاي وحده بلا الوهمية",
      first(card("172.20.10.4", *WIFI)) == ["172.20.10.4"],
      first(card("172.20.10.4", *WIFI)))
check("سلكٌ له إنترنت مع واي فاي الجوال بلا إنترنت: الواي فاي أولاً والسلك"
      " بديلٌ بزرّ", first(card("192.168.1.9", *CABLE, gw=True),
                           card("192.168.43.7", *WIFI))
      == ["192.168.43.7", "192.168.1.9"])
check("والشبكة التي يبثّها الجهاز قبل الاثنين",
      first(card("192.168.1.9", *CABLE, gw=True), card("192.168.0.5", *WIFI),
            card("192.168.137.1", "Local Area Connection* 2",
                 "Microsoft Wi-Fi Direct Virtual Adapter", 71))[0]
      == "192.168.137.1")
check("سلكٌ وحده: عنوان الراوتر", first(card("10.0.0.8", *CABLE, gw=True))
      == ["10.0.0.8"])
check("بلا شبكة: لا عنوان وهمي", first() == [])
_old_net = lan.addresses
NET = {"now": [card("172.20.10.4", *WIFI)]}      # انتقل إلى نقطة اتصال الجوال
lan.addresses = lambda: lan.rank(NET["now"])
check("الجهاز انتقل إلى نقطة اتصال الجوال بعد فتح البرنامج: الرمز بعنوانه الجديد",
      pc.urls(tok)[0][1].startswith("http://172.20.10.4:"), pc.urls(tok))
check("رمز الاتصال بالشبكة تفهمه الكاميرا (والرموز الخاصة مهرَّبة)",
      hotspot.wifi_qr({"ssid": "A;b", "password": "2345,678"})
      == "WIFI:T:WPA;S:A\\;b;P:2345\\,678;;")
_c = hotspot.credentials()
check("اسم شبكة الجهاز وكلمتها ثابتان له", _c == hotspot.credentials()
      and len(_c["password"]) == 8 and _c["ssid"].startswith("Jadeite-"), _c)
check("معرّف مستقبِل الاتصال محسوبٌ بقواعد ويندوز",
      hotspot.handler_iid() == "d04b0403-1fe2-532f-8e47-4823a14e624f",
      hotspot.handler_iid())
if not sys.platform.startswith("win"):
    check("خارج ويندوز: لا بثّ، وبلا خطأ", hotspot.start() is False
          and hotspot.status()["state"] == "failed")
lan.addresses = _old_net

print("── 1ج) جدار حماية ويندوز (5.12.98)")
from services import firewall, models_web  # noqa: E402
EXE = r"C:\Users\a\Program\gold_erp.exe"
ON = {"Private": (True, False), "Public": (True, False)}
RANGE = "v2.31|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort2_10=8733-8742|"
APP = f"v2.31|Action=%s|Active=TRUE|Dir=In|Protocol=6|Profile=%s|App={EXE}|"


def wall(*rules, prof=None, port=8733):
    return firewall.verdict([firewall.parse(r) for r in rules], port,
                            EXE.lower(), prof or ON)


check("بلا قاعدة: ممنوعٌ في النوعين", wall()
      == {"Private": "no_rule", "Public": "no_rule"})
check("سماحٌ في الخاصة وحدها: يعمل بإنترنت ولا يعمل بلا إنترنت (العطل نفسه)",
      wall(APP % ("Allow", "Private")) == {"Private": "ok",
                                           "Public": "no_rule"})
check("قاعدة البرنامج (كل الشبكات، مدى منافذ): يعمل في الاثنين",
      wall(RANGE) == {"Private": "ok", "Public": "ok"})
check("وقاعدة منعٍ من سؤال ويندوز الأول تغلب السماح",
      wall(RANGE, APP % ("Block", "Public"))
      == {"Private": "ok", "Public": "blocked"})
check("«احظر كل الاتصالات»: يُعرف أنه الإعداد لا القاعدة",
      wall(RANGE, prof={"Public": (True, True)}) == {"Public": "closed"})
check("جدارٌ مطفأ: لا مانع", wall(prof={"Public": (False, False)})
      == {"Public": "ok"})
check("وقواعد غيرنا لا تُحسب (منفذٌ آخر · برنامجٌ آخر · معطّلة · صادرة · UDP)",
      wall(RANGE.replace("8733-8742", "9000-9100"),
           (APP % ("Allow", "Public")).replace("gold_erp", "chrome"),
           RANGE.replace("TRUE", "FALSE"), RANGE.replace("Dir=In", "Dir=Out"),
           RANGE.replace("Protocol=6", "Protocol=17"),
           RANGE + "Svc=upnphost|", RANGE + "RA4=10.0.0.9|")["Public"]
      == "no_rule")
check("وخارج ويندوز لا يُقال شيء", sys.platform.startswith("win")
      or firewall.now(8733) is None)

print("── 2) الاستلام وأمانه")
check("طلبٌ بلا صورة: مرفوض", http("POST", LOCAL + tok, b"")[0] == 400)
c, b = http("POST", LOCAL + tok, b"not an image at all", "text/plain")
check("ملفٌّ ليس صورة: مرفوض برسالة", c == 415
      and "ليس صورة" in json.loads(b)["msg"], (c, b))
check("وما زال الرمز ينتظر الصورة", pc.status(tok)[0] == "waiting")
c, b = http("POST", LOCAL + tok, PNG, "image/png")
st, path = pc.status(tok)
check("صورةٌ حقيقية: تُستلم وتُحفظ على الجهاز",
      c == 200 and json.loads(b)["ok"] and st == "done"
      and pathlib.Path(path).read_bytes() == PNG, (c, b, st))
check("والرمز لصورةٍ واحدة: الثانية مرفوضة والصفحة تقول انتهى",
      http("POST", LOCAL + tok, PNG)[0] == 410
      and http("GET", LOCAL + tok)[0] == 410)
t2 = pc.new_session()
pc.cancel(t2)
check("نافذةٌ أُغلقت: رمزها لا يقبل شيئاً",
      http("POST", LOCAL + t2, PNG)[0] == 410)
t3 = pc.new_session()
with pc._lock:
    pc._sessions[t3]["created"] -= pc.TTL + 1
check("بعد عشر دقائق: الرمز منتهٍ", pc.status(t3)[0] == "expired"
      and http("POST", LOCAL + t3, PNG)[0] == 410)
t4 = pc.new_session()
big = b"\xff\xd8\xff" + b"0" * (pc.MAX_BYTES + 10)
check("صورةٌ أكبر من الحد: مرفوضة قبل قراءتها",
      http("POST", LOCAL + t4, big)[0] in (413, -1)
      and pc.status(t4)[0] == "waiting")
check("وحدّ بقية الطلبات كما هو (128 كيلو)",
      http("POST", f"http://127.0.0.1:{addr[1]}/m/x", b"0" * 200000)[0]
      in (413, -1))
c, b = http("POST", LOCAL + t4, png_bytes("#1a5276"))
check("صورة JPEG/PNG/WebP وحدها (وبعد المرفوض يقبل الصحيح)",
      c == 200 and pc.status(t4)[0] == "done", (c, b))

print("── 3) نافذة الاختيار ونافذة QR")
from ui.widgets import phone_capture_dialog as pcd  # noqa: E402
src = pcd.ImageSourceDialog(None, "إضافة صورة")
btns = [b.text() for b in src.findChildren(QtWidgets.QAbstractButton)]
check("خياران: من ملفات الجهاز · تصوير بالجوال (QR)",
      any("من ملفات الجهاز" in t for t in btns)
      and any("تصوير بالجوال" in t for t in btns), btns)
dlg = pcd.PhoneCaptureDialog(None, "صورة السطر")
qp = dlg.qr.pixmap()
check("الرمز مرسوم والرابط ظاهر تحته", qp is not None and not qp.isNull()
      and dlg.url_lbl.text().endswith(f"/cap/{dlg.tok}"),
      dlg.url_lbl.text())
check("وحالة الانتظار ومدة الصلاحية", "بانتظار الصورة" in dlg.state.text()
      and "صالح" in dlg.state.text(), dlg.state.text())
http("POST", LOCAL + dlg.tok, PNG)
dlg._poll()
check("«موافق» على الجوال ⇒ النافذة تُغلق بالصورة",
      dlg.result() == QtWidgets.QDialog.Accepted
      and pathlib.Path(dlg.path).is_file(), (dlg.result(), dlg.path))

# ── بلا شبكة: يتبع الشبكة حين تأتي، ويبثّ شبكته عند الطلب ──
lan.addresses = lambda: lan.rank(NET["now"])
SPOT = {"state": "off", "error": "", "clients": 0, "until": 0}
_hs = (hotspot.supported, hotspot.start, hotspot.status, hotspot.running)
hotspot.supported = lambda: True
hotspot.start = lambda: SPOT.update(state="starting") or True
hotspot.status = lambda: dict(SPOT)
hotspot.running = lambda: SPOT["state"] == "on"


# جدار حماية الجهاز الذي يجري عليه الفحص لا شأن له بهذا القسم (له قسمُه 5.12.98)
_real_ask = pcd.PhoneCaptureDialog._ask_firewall
pcd.PhoneCaptureDialog._ask_firewall = lambda self: self._fw_seen(True)


def beat(d, n=1):
    for _ in range(n * d.NET_EVERY):
        d._poll()


NET["now"] = []
_old_ip = photo_server.lan_ip
photo_server.lan_ip = lambda: "127.0.0.1"
d = pcd.PhoneCaptureDialog(None, "صورة")
check("الجهاز بلا شبكة: تقول ذلك وتعرض الطريقين بلا رمزٍ لا يفتح",
      "غير متصل" in d.qr.text() and "نقطة اتصال الجوال" in d.state.text()
      and not d.btn_cast.isHidden(), (d.qr.text(), d.state.text()))
NET["now"] = [card("192.168.43.7", *WIFI)]
beat(d)
check("اتصل بنقطة الجوال (بلا إنترنت) والنافذة مفتوحة: ظهر الرمز وحده",
      d.url_lbl.text().startswith("http://192.168.43.7:")
      and "بانتظار الصورة" in d.state.text(), d.url_lbl.text())
d.btn_cast.click()
check("«📶»: جارٍ التشغيل", not d.btn_cast.isEnabled())
SPOT.update(state="on")
beat(d)
check("ثم رمز الاتصال بشبكة الجهاز باسمها وكلمتها", d._cast == "join"
      and _c["ssid"] in d.url_lbl.text() and _c["password"]
      in d.url_lbl.text() and "ابقَ متصلاً" in d.state.text(),
      (d._cast, d.url_lbl.text()))
if os.environ.get("SHOT_JOIN"):
    d.grab().save(os.environ["SHOT_JOIN"])
NET["now"] = [card("192.168.137.1", "Local Area Connection* 2",
                   "Microsoft Wi-Fi Direct Virtual Adapter", 71)] + NET["now"]
SPOT.update(clients=1)
beat(d)
check("واتصل الجوال: رمز الصورة بعنوان شبكة الجهاز وحده بلا ضغط",
      d._cast == "page"
      and d.url_lbl.text().startswith("http://192.168.137.1:"),
      d.url_lbl.text())
if os.environ.get("SHOT_PAGE"):
    d.grab().save(os.environ["SHOT_PAGE"])
http("POST", LOCAL + d.tok, PNG)
d._poll()
check("والصورة تصل منها", pathlib.Path(d.path or "x").is_file())
SPOT.update(state="off", clients=0)
d = pcd.PhoneCaptureDialog(None, "صورة")
d.btn_cast.click()
SPOT.update(state="failed", error="aborted")
beat(d)
check("جهازٌ لا يستطيع البثّ: يقول السبب والبديل والرمز باقٍ",
      "لا يستطيع" in d.state.text() and d.url_lbl.text().startswith("http")
      and d.btn_cast.isEnabled(), d.state.text())
d.reject()

# ── 5.12.98: جدار الحماية يمنع الجوال في الشبكة «العامة» (بلا إنترنت) ──
_ask, _allow = _real_ask, models_web.firewall_allow
WALL = {"ok": False, "asked": 0}
pcd.PhoneCaptureDialog._ask_firewall = lambda self: self._fw_seen(WALL["ok"])
models_web.firewall_allow = lambda *_a: WALL.update(
    asked=WALL["asked"] + 1, ok=True) or True
d = pcd.PhoneCaptureDialog(None, "صورة")
beat(d)
check("ويندوز يمنع الجوال على هذه الشبكة: يُطلب السماح قبل الرمز لا بعده",
      "يمنع" in d.qr.text() and not d.btn_fw.isHidden()
      and d.url_lbl.text() == "" and WALL["asked"] == 0, d.qr.text())
if os.environ.get("SHOT_GATE"):
    d.show()
    app.processEvents()
    d.grab().save(os.environ["SHOT_GATE"])
d.btn_other.click()
check("و«تخطَّ» يعرض الرمز بلا سماح", d.url_lbl.text().startswith("http://")
      and d.btn_fw.isHidden(), d.url_lbl.text())
d.reject()
d = pcd.PhoneCaptureDialog(None, "صورة")
beat(d)
d.btn_fw.click()
import threading  # noqa: E402
for _t in threading.enumerate():
    if _t is not threading.main_thread() and "photo" not in _t.name:
        _t.join(0.5)
beat(d)
check("وبعد «نعم»: الرمز يظهر وحده", WALL["asked"] == 1
      and d.url_lbl.text().startswith("http://") and d.btn_fw.isHidden(),
      (WALL, d.url_lbl.text()))
d._hold = 0
d._tick()
check("ينتظر الصورة", "بانتظار الصورة" in d.state.text(), d.state.text())
d._shown -= d.HINT_AFTER + 1
d._tick()
check("ولم يفتحها الجوال: يُقال ما يفعله في شبكةٍ بلا إنترنت",
      "بيانات الجوال" in d.state.text(), d.state.text())
http("GET", LOCAL + d.tok)
d._tick()
check("وفتحها: تقول ذلك", "فتح الجوال الصفحة" in d.state.text(),
      d.state.text())
WALL["ok"] = False
NET["now"] = [card("192.168.44.9", *WIFI)]
beat(d)
check("وانتقل إلى شبكةٍ يمنعها ويندوز والنافذة مفتوحة: يُطلب السماح من جديد",
      not d.btn_fw.isHidden() and "يمنع" in d.qr.text(), d.qr.text())
d.reject()
WALL["ok"] = None
NET["now"] = []
_fx0 = models_web.fixed_url
models_web.fixed_url = lambda conn=None: "https://factory.tail1234.ts.net/m/q"
d = pcd.PhoneCaptureDialog(None, "صورة")
check("بلا شبكة ومعه رابط المدير الثابت: لا يُعرض رمزٌ يلزمه إنترنت",
      d.url_lbl.text() == "" and "غير متصل" in d.qr.text()
      and "يلزمه إنترنت" in d.btn_other.text(), d.url_lbl.text())
NET["now"] = [card("172.20.10.4", *WIFI)]
beat(d)
check("ثم اتصل بنقطة اتصال الآيفون: الرمز بعنوانها لا بالرابط الثابت",
      d.url_lbl.text().startswith("http://172.20.10.4:"), d.url_lbl.text())
d.reject()
models_web.fixed_url = _fx0
pcd.PhoneCaptureDialog._ask_firewall, models_web.firewall_allow = _ask, _allow
hotspot.supported, hotspot.start, hotspot.status, hotspot.running = _hs
photo_server.lan_ip = _old_ip
lan.addresses = _old_net

dlg2 = pcd.PhoneCaptureDialog(None, "صورة")
tk2 = dlg2.tok
dlg2.reject()
check("«إلغاء» يُبطل رمزها", pc.status(tk2)[0] == "cancelled")
dlg3 = pcd.PhoneCaptureDialog(None, "صورة")
with pc._lock:
    pc._sessions[dlg3.tok]["created"] -= pc.TTL + 1
dlg3._poll()
check("انتهت المهلة: رسالة وزرّ «رمزٌ جديد»",
      "انتهت صلاحية" in dlg3.state.text() and not dlg3.btn_new.isHidden())
old = dlg3.tok
dlg3._start()
check("و«رمزٌ جديد» يرسم رمزاً آخر صالحاً", dlg3.tok != old
      and pc.status(dlg3.tok)[0] == "waiting")
dlg3.reject()
_fx = models_web.fixed_url
models_web.fixed_url = lambda conn=None: "https://factory.tail1234.ts.net/m/q"
dlg4 = pcd.PhoneCaptureDialog(None, "صورة")
check("ورابط المدير الثابت بديلٌ بزرّ (من أي مكان)",
      len(dlg4._urls) == 2 and not dlg4.btn_other.isHidden()
      and dlg4._urls[1][1] == f"https://factory.tail1234.ts.net/cap/"
                             f"{dlg4.tok}", dlg4._urls)
dlg4._switch()
check("التبديل يرسم رمز الرابط الآخر",
      dlg4.url_lbl.text().startswith("https://factory"))
dlg4.reject()
models_web.fixed_url = _fx

print("── 4) خانة الصورة: الملفات أو الجوال")
FILE_IMG = T / "from_disk.png"
FILE_IMG.write_bytes(png_bytes("#7fb3d5"))
_choice = {"v": None}


def _src_exec(self):
    self.choice = _choice["v"]
    return QtWidgets.QDialog.Accepted if self.choice else 0


def _cap_exec(self):
    http("POST", LOCAL + self.tok, png_bytes("#d98880"))
    end = time.time() + 5
    while time.time() < end and not self.path:
        self._poll()
        time.sleep(0.05)
    return self.result()


pcd.ImageSourceDialog.exec_ = _src_exec
pcd.PhoneCaptureDialog.exec_ = _cap_exec
QtWidgets.QFileDialog.getOpenFileName = staticmethod(
    lambda *a, **k: (str(FILE_IMG), ""))
from ui.widgets import common as cm  # noqa: E402
_choice["v"] = "file"
check("«من الملفات»: نافذة اختيار الملف المعتادة",
      cm.pick_image_file(None, "x") == str(FILE_IMG))
_choice["v"] = "phone"
got = cm.pick_image_file(None, "x")
check("«تصوير بالجوال»: مسار الصورة المصوَّرة",
      got and pathlib.Path(got).is_file() and "phone_capture" in got, got)
_choice["v"] = None
check("والتراجع لا يُرجع شيئاً", cm.pick_image_file(None, "x") == "")

import services.invoice_share as _ish  # noqa: E402
_ish.ensure_published = lambda *a, **k: None
import ui.sales_screen as ss  # noqa: E402
from services import plan  # noqa: E402
plan.set_current(None)
scr = ss.SalesScreen({"id": 1, "username": "admin", "full_name": "م",
                      "role": "admin", "role_local": "accountant"})
_choice["v"] = "phone"
staged = scr._line_photo_dialog(None)
check("شاشة المبيعات: صورة السطر من الجوال تُجهَّز للحفظ مع الفاتورة",
      staged and pathlib.Path(staged).is_file()
      and pathlib.Path(staged).parent.name == "pending", staged)
check("وتلميح الخانة يذكر الخيارين", "تصويرها بالجوال" in
      ss.__dict__.get("__file__", "") or "تصويرها بالجوال" in
      pathlib.Path(ss.__file__).read_text(encoding="utf-8"))

print("── 5) صفحة الجوال في متصفّحٍ حقيقي (مقاس جوال)")
node = shutil.which("node")
probe = subprocess.run([node, "-e", "require('playwright')"],
                       capture_output=True) if node else None
if not node or probe.returncode != 0:
    print("  (لا متصفّح على هذا الجهاز — تُفحص الصفحة في CI)")
else:
    tk = pc.new_session()
    shot = T / "phone_page.png"
    img = T / "camera_shot.png"
    img.write_bytes(png_bytes("#2e86c1", (3000, 2000)))
    js = T / "e2e.js"
    js.write_text("""
const { chromium, devices } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({...devices['Pixel 5'], locale: 'ar'});
  const p = await ctx.newPage();
  await p.goto(process.argv[2]);
  await p.screenshot({path: process.argv[4]});
  await p.setInputFiles('#cam', process.argv[3]);
  await p.waitForSelector('#s-rev:not(.hide)', {timeout: 10000});
  const w = await p.evaluate(() => document.getElementById('prev').naturalWidth);
  await p.click('#send');
  await p.waitForSelector('#s-done:not(.hide)', {timeout: 10000});
  console.log(JSON.stringify({ok: true, w}));
  await b.close();
})().catch(e => { console.log(JSON.stringify({ok: false, e: String(e)})); process.exit(1); });
""", encoding="utf-8")
    r = subprocess.run([node, str(js), LOCAL + tk, str(img), str(shot)],
                       capture_output=True, text=True, timeout=120,
                       cwd=str(T))
    out = (r.stdout or "").strip().splitlines()
    res = json.loads(out[-1]) if out else {"ok": False, "e": r.stderr[-300:]}
    st, path = pc.status(tk)
    check("الكاميرا ← المعاينة ← «موافق» ← «وصلت الصورة»", res.get("ok")
          and st == "done", (res, st))
    if path:
        q = QtGui.QImage(path)
        check("صورةٌ 3000×2000 تصل مصغّرةً 1600×1067 بصيغة JPEG",
              res.get("w") == 1600 and q.width() == 1600
              and pathlib.Path(path).suffix == ".jpg",
              (res.get("w"), q.width(), path))
    if os.environ.get("SHOT"):
        shutil.copy(shot, os.environ["SHOT"])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
