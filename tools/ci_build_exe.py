# -*- coding: utf-8 -*-
"""بناءٌ تجريبي للملف التنفيذي في GitHub Actions (ويندوز) — للفحص لا للتوزيع.

يبني بأداة البناء نفسها (`core/build.py`) وبالمكتبات نفسها التي يثبّتها
`MAKE_EXE.bat`، لكن **بلا إعدادات السحابة** (لا ملف .env على المشغّل)؛ فالملف
الناتج لا يصلح لتسجيل دخول المصانع ولا يُوزَّع. غرضه أن يثبت على ويندوز
نفسه أن محرّك الويب يُضمّ في الملف الواحد وأن مشهد الدخول يُحمَّل منه.

    python tools/ci_build_exe.py            # ملفٌّ واحد
    python tools/ci_build_exe.py --onedir   # نسخة المجلد
    python tools/ci_build_exe.py --onedir --no-webengine --same-name   # 32-بت
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import core.build as b  # noqa: E402

b._bundled_env = lambda: None
if "--no-webengine" in sys.argv:
    # نسخة مقارنة بلا محرّك الويب: لقياس ما يضيفه المشهد للحجم والإقلاع
    ex = []
    for m in ("PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngineCore",
              "PyQt5.QtWebEngine", "PyQt5.QtWebChannel", "PyQt5.QtQuick",
              "PyQt5.QtQml", "PyQt5.QtQuickWidgets",
              "qframelesswindow.webengine"):
        ex += ["--exclude-module", m]
    b._webengine_args = lambda: ex
    # 5.12.97: بناء 32-بت هو نفسه بلا محرّك الويب (أجهزةٌ ذاكرتها صغيرة):
    # البوابة بمقطعها المصوَّر، وكل ما سواها كما هو — وباسم البرنامج نفسه
    if "--same-name" not in sys.argv:
        b.APP_NAME = "gold_erp_noweb"
# 5.11.1: «--onedir» نسخة المجلد (dist/gold_erp/) — تُقاس مع الملف الواحد
b.build_app(onefile="--onedir" not in sys.argv)
