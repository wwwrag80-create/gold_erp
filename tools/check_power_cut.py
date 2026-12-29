# -*- coding: utf-8 -*-
"""انقطاع الكهرباء في أي لحظةٍ لا يُضيع ما حُفظ (5.12.134).

    python3 tools/check_power_cut.py

**كيف**: يعمل البرنامج في عمليةٍ أخرى تُسجَّل كل كتابةٍ له على القرص بترتيبها
(`tools/power_cut.c`)، ثم يُعاد بناء القرص كما يكون لو انقطعت الكهرباء عند مئات
اللحظات: ما أُكّد وصوله (`fsync`) موجود، وما لم يُؤكَّد يصل بعضه أو لا يصل —
قطاعاً قطاعاً. وفي كل لحظة:

  · قاعدة البيانات سليمة، وكل ما قيل «حُفظ» موجودٌ كاملاً، ولا نصف عملية.
  · ملفات النظام (الإعدادات · مفتاح الهيئة · الصور) القديمُ أو الجديد كاملاً.

والعكس يُثبَت: لو أُطفئ التأكيد لكشفه الفحص. ثم قتلُ البرنامج وهو يحفظ،
وامتلاءُ القرص. (المحاكاة على لينكس وحده؛ والقتل على كل نظام.)
"""
import collections
import hashlib
import json
import os
import pathlib
import random
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SECTOR = 512
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{info}]"), flush=True)
    return cond


# ══════════════════ البرنامج الذي يُقطع عنه (عمليةٌ أخرى) ══════════════════

def _photo(n):
    return b"\xff\xd8\xff" + hashlib.sha256(str(n).encode()).digest() * 260 \
        + b"\xff\xd9"


def child(what, n):
    from database.database import close_thread_connection, db
    base = pathlib.Path(os.environ["JADEITE_DATA_DIR"])
    fd = os.open(str(base / "_ack"), os.O_WRONLY | os.O_CREAT | os.O_APPEND)

    def ack(key):
        os.write(fd, (key + "\n").encode())
    if os.environ.get("PC_NOSYNC"):              # لإثبات أن الفحص يرى
        import database.database as dd
        real = dd.get_connection

        def weak():
            c = real()
            c.execute("PRAGMA synchronous=OFF")
            return c
        dd.get_connection = weak
        os.fsync = lambda _fd: None

    def books(tag):
        with db(readonly=True) as c:
            a = [r[0] for r in c.execute(
                "SELECT id FROM accounts WHERE is_postable=1 AND code LIKE"
                " '1%' ORDER BY code LIMIT 2")]
        for i in range(n):
            with db() as c:
                for z in range(6):
                    e = c.execute(
                        "INSERT INTO journal_entries(doc_no, entry_date,"
                        " description, created_by) VALUES(?,?,?,?)",
                        (f"PC-{tag}{i}-{z}", "2026-12-20", "ب" * 300, "x")
                    ).lastrowid
                    c.execute("INSERT INTO journal_lines(entry_id, account_id,"
                              " cash_debit) VALUES(?,?,100)", (e, a[0]))
                    c.execute("INSERT INTO journal_lines(entry_id, account_id,"
                              " cash_credit) VALUES(?,?,100)", (e, a[1]))
            ack(f"{tag}{i}")
        close_thread_connection()

    def files():
        from models import line_photos, models_catalog
        from services import cloud_auth, tenant, tenant_db
        from services.fatoora import profile
        src = pathlib.Path(os.environ["PC_SRC"])
        for i in range(n):
            tenant.update(factory_name=f"اسم {i} " + "ط" * 900)
            ack(f"tenant:{i}")
            cloud_auth._cache_write({"users": {"a": {"n": i, "x": "س" * 700}}})
            ack(f"auth:{i}")
            tenant_db.remember_link_tenant(f"T-{i}")
            ack(f"link:{i}")
            profile.save_keys("production", {"n": i, "key": "K" * 1500})
            ack(f"keys:{i}")
            f = src / f"m{i}{('.jpg', '.png')[i % 2]}"
            f.write_bytes(_photo(i))
            models_catalog.set_image("PC1", f)
            ack(f"image:{i}")
            f = src / f"l{i}.jpg"
            f.write_bytes(_photo(f"l{i}"))
            with db() as c:
                line_photos.attach(c, 1, 1, f, "x")
            ack(f"line:{i}")
    if what == "files":
        files()
    else:
        import threading
        ts = [threading.Thread(target=books, args=(t,)) for t in "AB"]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    os._exit(0)


# ══════════════════ القرص بعد الانقطاع ══════════════════

def _ops(log):
    raw, i = pathlib.Path(log).read_bytes(), 0
    while i + 21 <= len(raw):
        op = chr(raw[i])
        a, b = struct.unpack_from("<II", raw, i + 1)
        off, n = struct.unpack_from("<qI", raw, i + 9)
        i += 21
        p, q = raw[i:i + a].decode(), raw[i + a:i + a + b].decode()
        i += a + b
        yield op, p, q, off, raw[i:i + n]
        i += n


class _File:
    __slots__ = ("sure", "wait")

    def __init__(self, data=b""):
        self.sure, self.wait = bytearray(data), []


def _put(buf, at, data):
    if len(buf) < at:
        buf.extend(bytes(at - len(buf)))
    buf[at:at + len(data)] = data


def _cut(buf, n):
    if len(buf) > n:
        del buf[n:]
    else:
        buf.extend(bytes(n - len(buf)))


class Disk:
    """ما وصل القرص يقيناً، وما كُتب ولم يُؤكَّد (لكل ملفٍّ ولأسمائها)."""

    def __init__(self, base):
        self.names, self.live, self.meta = {}, {}, []
        for r, _d, fs in os.walk(base):
            for f in fs:
                p = os.path.join(r, f)
                self.live[p] = self.names[p] = _File(
                    pathlib.Path(p).read_bytes())

    def step(self, op, p, q, off, data):
        f = self.live.get(p)
        if op in "WOC" and f is None:
            f = self.live[p] = _File()
            self.meta.append(("C", p, f))
        elif op == "O":
            f.wait.append(("T", 0, b""))
        if op == "W":
            f.wait.append(("W", off, data))
        elif op == "T" and f is not None:
            f.wait.append(("T", off, b""))
        elif op == "S":
            for m in self.meta:                  # سجلّ نظام الملفات بترتيبه
                self._name(self.names, m)
            self.meta.clear()
            for k, o, d in f.wait if f else ():
                _put(f.sure, o, d) if k == "W" else _cut(f.sure, o)
            if f:
                f.wait.clear()
        elif op == "R" and f is not None:
            self.live[q] = self.live.pop(p)
            self.meta.append(("R", p, f, q))
        elif op == "U":
            self.live.pop(p, None)
            self.meta.append(("U", p))

    @staticmethod
    def _name(names, m):
        if m[0] == "C":
            names[m[1]] = m[2]
        else:
            names.pop(m[1], None)
            if m[0] == "R":
                names[m[3]] = m[2]

    def cut(self, rnd, out, base):
        names = dict(self.names)
        for m in self.meta[:rnd.randint(0, len(self.meta))]:
            self._name(names, m)
        odds = rnd.choice((0, 0, 1, .5, .5, .1))
        grow = rnd.random() < .7                 # الطول وصل ولم يصل المحتوى
        for p, f in names.items():
            b = bytearray(f.sure)
            for k, o, d in f.wait:
                if k == "T":
                    if odds != 0 or grow:
                        _cut(b, o)
                    continue
                if grow and len(b) < o + len(d):
                    _cut(b, o + len(d))
                i = 0
                while i < len(d):
                    j = min(len(d), i + SECTOR - (o + i) % SECTOR)
                    if rnd.random() < odds:
                        _put(b, o + i, d[i:j])
                    i = j
            t = pathlib.Path(out + p[len(base):])
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(b)


# ══════════════════ ما يجب أن يبقى ══════════════════

def _books(out, acks):
    c = sqlite3.connect(next(pathlib.Path(out).rglob("gold_erp.db")))
    try:
        st = c.execute("PRAGMA integrity_check").fetchone()[0]
        if st != "ok":
            return st[:90]
        have = collections.Counter(r[0].rsplit("-", 1)[0][3:] for r in c.execute(
            "SELECT doc_no FROM journal_entries WHERE doc_no LIKE 'PC-%'"))
        if [a for a in acks if have.get(a) != 6]:
            return "ضاع ما قيل إنه حُفظ"
        if [k for k, v in have.items() if v != 6]:
            return "نصف عملية"
        if c.execute("SELECT 1 FROM journal_lines GROUP BY entry_id HAVING"
                     " ABS(SUM(cash_debit)-SUM(cash_credit))>1e-6").fetchone():
            return "قيدٌ غير متوازن"
    except sqlite3.DatabaseError as e:
        return str(e)
    finally:
        c.close()
    return ""


def _files(out, acks):
    out = pathlib.Path(out)
    last = {}
    for a in acks:
        k, v = a.split(":")
        last[k] = int(v)

    def num(k, path, get):
        if k not in last:
            return ""
        try:
            n = get(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError) as e:
            return f"{k}: {type(e).__name__}"
        return "" if n >= last[k] else f"{k}: عاد إلى {n} بعد {last[k]}"
    data = out / "data"
    bad = [num("tenant", data / "tenant.json",
               lambda t: int(json.loads(t)["factory_name"].split()[1])),
           num("auth", data / "auth_cache.json",
               lambda t: json.loads(t)["users"]["a"]["n"]),
           num("link", out / ".link_tenant", lambda t: int(t[2:]))]
    if "keys" in last:
        k = next(out.rglob("egs_production.json"), out / "x")
        bad.append(num("keys", k, lambda t: json.loads(t)["n"]))
    if "image" in last:
        im = [f for f in out.rglob("model_images/PC1.*")
              if f.suffix in (".jpg", ".png")]
        good = {_photo(i) for i in range(last["image"], last["image"] + 2)}
        if not any(f.read_bytes() in good for f in im):
            bad.append("صورة الموديل")
    if "line" in last:
        c = sqlite3.connect(next(out.rglob("gold_erp.db")))
        r = c.execute("SELECT file FROM invoice_photos").fetchone()
        c.close()
        f = next(out.rglob(f"invoice_photos/{r[0]}"), None) if r else None
        if f is None or f.read_bytes() not in {
                _photo(f"l{i}") for i in range(last["line"], last["line"] + 2)}:
            bad.append("صورة سطر الفاتورة")
    return " · ".join(b for b in bad if b)


def simulate(tmp, lib, what, n, points, seed, **env):
    """يعيد (عدد اللحظات، ما فسد فيها، عدد ما حُفظ)."""
    d, base = tmp / "Data", tmp / "base"
    shutil.copytree(TEMPLATE, d)
    shutil.copytree(TEMPLATE, base)
    (tmp / "src").mkdir()
    r = subprocess.run(
        [sys.executable, __file__, "--child", what, str(n)], cwd=str(ROOT),
        env=dict(ENV, JADEITE_DATA_DIR=str(d), GOLD_ERP_DATA_DIR=str(d),
                 LD_PRELOAD=str(lib), PC_LOG=str(tmp / "log"), PC_DIR=str(d),
                 PC_SRC=str(tmp / "src"), **env),
        capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    ops, rnd = list(_ops(tmp / "log")), random.Random(seed)
    at = set(rnd.sample(range(1, len(ops) + 1), min(points, len(ops))))
    disk, acks, bad = Disk(str(base)), [], []
    out, look = str(tmp / "out"), _files if what == "files" else _books

    def here(p):
        return str(base) + p[len(str(d)):] if p.startswith(str(d)) else p
    for i, (op, p, q, off, data) in enumerate(ops, 1):
        disk.step(op, here(p), here(q), off, data)
        if op == "W" and p.endswith("/_ack"):
            acks += data.decode().split()
        if i in at:
            shutil.rmtree(out, ignore_errors=True)
            disk.cut(rnd, out, str(base))
            w = look(out, acks)
            if w:
                bad.append(f"{i}: {w}")
    shutil.rmtree(tmp, ignore_errors=True)
    return len(at), bad, len(acks)


def killed(tmp, times):
    """يُقتل البرنامج وهو يحفظ — ثم يُفحص ما بقي."""
    d, bad, saved = tmp / "Data", [], 0
    shutil.copytree(TEMPLATE, d)
    rnd = random.Random(7)
    for i in range(times):
        (d / "_ack").unlink(missing_ok=True)
        c = sqlite3.connect(next(d.rglob("gold_erp.db")))
        c.execute("DELETE FROM journal_lines WHERE entry_id IN (SELECT id FROM"
                  " journal_entries WHERE doc_no LIKE 'PC-%')")
        c.execute("DELETE FROM journal_entries WHERE doc_no LIKE 'PC-%'")
        c.commit()
        c.close()
        p = subprocess.Popen(
            [sys.executable, __file__, "--child", "books", "100000"],
            cwd=str(ROOT), env=dict(ENV, JADEITE_DATA_DIR=str(d),
                                    GOLD_ERP_DATA_DIR=str(d)))
        end = time.monotonic() + 60
        while not (d / "_ack").exists() and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(rnd.uniform(0.05, 0.9))
        p.kill()
        p.wait()
        acks = (d / "_ack").read_text().split("\n")[:-1]
        saved += len(acks)
        w = _books(str(d), acks)
        if w:
            bad.append(f"{i}: {w}")
    return bad, saved


def full_disk(tmp):
    """القرص يمتلئ أثناء الكتابة: يُقال الخطأ، ويبقى ما قبله كاملاً."""
    code = (
        "import sys, resource, signal, os; sys.path.insert(0, sys.argv[2])\n"
        "from core import safefile\n"
        "p = sys.argv[1]\n"
        "safefile.write_json(p, {'n': 1}, keep=True)\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))\n"
        "try:\n    safefile.write_json(p, {'n': 2, 'x': 'y' * 9000})\n"
        "except OSError:\n    print('refused')\n"
        "print(safefile.read_json(p), sorted(os.listdir(os.path.dirname(p))))")
    r = subprocess.run([sys.executable, "-c", code, str(tmp / "s.json"),
                        str(ROOT)], capture_output=True, text=True)
    return r.stdout.split("\n"), r.stderr[-300:]


if __name__ == "__main__" and "--child" in sys.argv:
    child(sys.argv[2], int(sys.argv[3]))

if __name__ == "__main__":
    T = pathlib.Path(tempfile.mkdtemp(prefix="power_"))
    TEMPLATE, HOME = T / "template", T / "home"
    HOME.mkdir()
    ENV = dict(os.environ, HOME=str(HOME), USERPROFILE=str(HOME),
               JADEITE_DATA_DIR=str(TEMPLATE), GOLD_ERP_DATA_DIR=str(TEMPLATE),
               QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, '.')\n"
         "import main\n"
         "for _l, f in main.prepare_steps()[:-1]: f()\n"
         "from database.database import db\n"
         "from models import line_photos\n"
         "with db() as c: line_photos.ensure_schema(c)"],
        env=ENV, cwd=str(ROOT), check=True, stdout=subprocess.DEVNULL)
    c0 = sqlite3.connect(next(TEMPLATE.rglob("gold_erp.db")))
    c0.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c0.close()
    lib = T / "power_cut.so"
    can = sys.platform.startswith("linux") and shutil.which("gcc")
    if can:
        subprocess.run(["gcc", "-shared", "-fPIC", "-O1", "-w",
                        "-D_LARGEFILE64_SOURCE", "-o", str(lib),
                        str(ROOT / "tools" / "power_cut.c"), "-ldl",
                        "-lpthread"], check=True)
        with ThreadPoolExecutor(3) as ex:
            run = {
                "انقطاعٌ أثناء حفظ القيود (مستخدمان معاً)":
                    ex.submit(simulate, T / "a", lib, "books", 150, 260, 1),
                "وبحارس المحرّك القديم":
                    ex.submit(simulate, T / "b", lib, "books", 150, 260, 2,
                              JADEITE_WAL_GUARD="1"),
                "انقطاعٌ أثناء حفظ الإعدادات والمفاتيح والصور":
                    ex.submit(simulate, T / "c", lib, "files", 14, 420, 3)}
            weak = [ex.submit(simulate, T / "d", lib, "books", 40, 60, 4,
                              PC_NOSYNC="1"),
                    ex.submit(simulate, T / "e", lib, "files", 6, 60, 5,
                              PC_NOSYNC="1")]
            for name, f in run.items():
                k, bad, n = f.result()
                check(f"{name}: {k} لحظة · {n} عملية — لم يضع شيء",
                      not bad and k > 200 and n > 50, (len(bad), bad[:4], n))
            for f in weak:
                k, bad, n = f.result()
                check(f"والفحص يرى الضياع لو أُطفئ التأكيد ({len(bad)} من {k})",
                      len(bad) > k // 4, (k, len(bad)))
        out, e = full_disk(T)
        check("امتلأ القرص: يُقال، ويبقى الملف القديم كاملاً بلا بقايا",
              out[0] == "refused" and out[1].startswith("{'n': 1}")
              and ".tmp" not in out[1], (out, e))
    else:
        print("  (محاكاة الانقطاع على لينكس وحده — هنا القتل أثناء الحفظ)")
    bad, n = killed(T / "k", 8)
    check(f"قُتل البرنامج 8 مراتٍ وهو يحفظ ({n} عملية): لم يضع شيء",
          not bad and n > 20, (bad, n))
    shutil.rmtree(T, ignore_errors=True)
    print(f"\n{'✔' if not BAD else '✘'} ناجح {len(OK)} · فاشل {len(BAD)}")
    sys.exit(1 if BAD else 0)
