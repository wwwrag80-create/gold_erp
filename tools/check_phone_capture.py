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
        return e.code, e.read()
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

_old_ip = photo_server.lan_ip
photo_server.lan_ip = lambda: "172.20.10.4"      # انتقل إلى نقطة اتصال الجوال
check("الجهاز انتقل إلى نقطة اتصال الجوال بعد فتح البرنامج: الرمز بعنوانه الجديد",
      pc.urls(tok)[0][1].startswith("http://172.20.10.4:"), pc.urls(tok))
photo_server.lan_ip = _old_ip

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
from services import models_web  # noqa: E402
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
