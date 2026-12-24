# -*- coding: utf-8 -*-
"""أجزاء ملف التثبيت الواحد: المشترك بين بناءي 64 و32 مرةً واحدة (5.12.97).

    python tools/ci_setup_parts.py <مجلد بناء 64> <مجلد بناء 32> <الناتج>

الناتج ثلاثة مجلدات: common (ملفٌّ بالمسار نفسه والمحتوى نفسه في الاثنين)
وx64 وx86 (ما يخصّ كل بناء) — كما ينتظرها tools/folder_pack/setup.iss.
"""
import filecmp
import pathlib
import shutil
import sys


def files(root):
    return {p.relative_to(root).as_posix(): p
            for p in root.rglob("*") if p.is_file()}


def split(a, b, out):
    """يوزّع الملفات، ويعيد {الجزء: (عددها، حجمها)}."""
    fa, fb = files(a), files(b)
    for name in ("gold_erp.exe",):
        if name not in fa or name not in fb:
            raise SystemExit(f"✘ {name} غير موجود في أحد البناءين")
    same = {r for r in fa.keys() & fb.keys()
            if filecmp.cmp(fa[r], fb[r], shallow=False)}
    if out.exists():
        shutil.rmtree(out)
    res = {}
    for part, src in (("common", {r: fa[r] for r in same}),
                      ("x64", {r: p for r, p in fa.items() if r not in same}),
                      ("x86", {r: p for r, p in fb.items()
                               if r not in same})):
        size = 0
        for r, p in src.items():
            d = out / part / r
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, d)
            size += p.stat().st_size
        res[part] = (len(src), size)
    return res


if __name__ == "__main__":
    a, b, out = (pathlib.Path(x) for x in sys.argv[1:4])
    for part, (n, size) in split(a, b, out).items():
        print(f"{part}: {n} files, {size / 1048576:.1f} MB")
