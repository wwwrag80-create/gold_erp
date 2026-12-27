# -*- coding: utf-8 -*-
"""أزرار النوافذ الجاهزة بالعربية: حفظ · إلغاء · موافق · إغلاق (5.12.116).

أزرار Qt الجاهزة («Save» و«Cancel» في «تعديل السطر» وغيرها، و«OK» في نوافذ
كتابة الاسم) كانت تظهر بالإنجليزية ما لم تكتب كل نافذةٍ نصّها بنفسها. هنا
مترجمٌ واحد من Qt نفسه (بلا نداءٍ لبايثون من داخل بناء النوافذ) يعطيها
عباراتِ النظام — وما كتبت له نافذةٌ نصاً خاصاً يبقى كما كتبته.
"""
import struct

from PyQt5 import QtCore

_P = "QPlatformTheme"
WORDS = {
    (_P, "OK"): "موافق", (_P, "Save"): "حفظ", (_P, "Save All"): "حفظ الكل",
    (_P, "Open"): "فتح", (_P, "&Yes"): "نعم", (_P, "Yes to &All"):
    "نعم للكل", (_P, "&No"): "لا", (_P, "N&o to All"): "لا للكل",
    (_P, "Abort"): "إيقاف", (_P, "Retry"): "إعادة المحاولة",
    (_P, "Ignore"): "تجاهل", (_P, "Close"): "إغلاق", (_P, "Cancel"): "إلغاء",
    (_P, "Discard"): "بلا حفظ", (_P, "Help"): "مساعدة",
    (_P, "Apply"): "تطبيق", (_P, "Reset"): "إعادة ضبط",
    (_P, "Restore Defaults"): "استعادة الأصل",
    ("QMessageBox", "Show Details..."): "إظهار التفاصيل…",
    ("QMessageBox", "Hide Details..."): "إخفاء التفاصيل…",
    ("QGuiApplication", "QT_LAYOUT_DIRECTION"): "RTL",
}
_KEEP = {}             # الترجمة في الذاكرة: Qt يقرأ منها ولا ينسخها


def _hash(raw):
    h = 0
    for b in raw:
        h = ((h << 4) + b) & 0xFFFFFFFF
        g = h & 0xF0000000
        if g:
            h ^= g >> 24
        h &= ~g & 0xFFFFFFFF
    return h or 1


def _qm():
    """ملف الترجمة (صيغة Qt نفسها) من القاموس أعلاه."""
    msgs, rows = b"", []
    for (ctx, src), text in WORDS.items():
        rows.append((_hash(src.encode()), len(msgs)))
        t = text.encode("utf-16-be")
        msgs += b"\x03" + struct.pack(">I", len(t)) + t
        for tag, v in ((b"\x06", src), (b"\x07", ctx)):
            v = v.encode()
            msgs += tag + struct.pack(">I", len(v)) + v
        msgs += b"\x01"
    hashes = b"".join(struct.pack(">II", *r) for r in sorted(rows))
    return (bytes.fromhex("3cb86418caef9c95cd211cbf60a1bddd")
            + b"\x42" + struct.pack(">I", len(hashes)) + hashes
            + b"\x69" + struct.pack(">I", len(msgs)) + msgs)


def install(app):
    """مرةً واحدة قبل أول نافذة — واتجاه النظام يبقى كما هو."""
    if app is None or _KEEP:
        return bool(_KEEP)
    data = _qm()
    tr = QtCore.QTranslator(app)
    if not tr.loadFromData(data):
        return False
    _KEEP.update(data=data, tr=tr)
    direction = app.layoutDirection()
    app.installTranslator(tr)
    app.setLayoutDirection(direction)
    return True
