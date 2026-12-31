# -*- coding: utf-8 -*-
"""بوابة النظام — أول ما يراه المستخدم حين ينقر الأيقونة.

**الفكرة**: شاشةٌ كاملة لا نافذةَ صغيرة. ليلٌ دافئ وغبارُ ذهبٍ يرتفع
وخواتمُ تدور، وفي وسطها سطرُ ترحيبٍ وتحته حقلان وزرّ. ثم — بعد
الدخول — لا تُفتح الواجهة فجأةً كمن يُشعل نوراً في وجه نائم، بل
تتّسع موجةٌ ذهبية وتذوب البوابة فيما يظهر النظام خلفها.

**ولماذا البوابة قبل تجهيز القاعدة**: كان الملف التنفيذي يُنشئ
الجداول ويُرقّيها ويبذر الحسابات **قبل** أن يرسم شيئاً، فيقف
المستخدم أمام شاشةٍ سوداء ثوانيَ يظنّ البرنامج معطّلاً. هنا تظهر
البوابة في أول لحظة، ويجري التجهيز وهو يرى سطر حالةٍ يتقدّم —
فالانتظار نفسه صار جزءاً من العرض لا عطلاً فيه.

**المشهد منذ 4.68 مصوَّرٌ لا مرسوم** (`ui.widgets.cinema_stage`):
سبائكُ ذهبٍ وخاتمٌ على سطحٍ أسود لامع، صُيِّرت بمحرّك تتبّع أشعّةٍ
فيزيائي بإضاءة استوديو وكاميرا تدور ببطء — حلقةٌ صامتة متّصلة، ولها
صورةٌ ساكنة بديلة تحترم «تقليل الحركة». ولوحة الدخول في الجهة اليمنى
فوق فضاءٍ داكن، والذهب يساراً — فلا يتزاحمان. ومنذ 4.70: ‏1920×1080
بـ30 إطاراً في الثانية، يُفكّ ويُجهَّز في خيطٍ خلفي ويُعرض بالساعة —
فلا يزاحم الكتابةَ في الحقول ولا تزاحمه.

**ومنذ 5.3 المشهد حيٌّ ثلاثيّ الأبعاد** (`ui.widgets.gate3d_stage`): سبائكُ
مجسّمة بختمها المحفور على أرضٍ سوداء لامعة تعكسها، وغبارُ ذهب، وكاميرا تدور،
وشعار البرنامج (الخاتم والماسة) مجسّماً مكان صورته — يرسمه كرت الشاشة الآن من ملفّاتٍ محلّية.
والمقطع المصوَّر بديله في كل جهازٍ لا يقدر عليه (انظر `make_stage`).

**والتجهيز على خيط الواجهة بقصد**: لمسُ SQLite من خيطٍ ثانٍ يفتح
باب أعطالٍ لا تُشخَّص، ومكسبُ الثواني لا يساوي ثمنها. تُنفَّذ الخطوة
ثم تُعالَج الأحداث، فتبقى الحركة حيّة والسطر يتقدّم بلا خيوط.
"""
import sys
import threading
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

import config
from services import login_flow
from ui.widgets.cinema_stage import CinemaStage
# 5.3: مشهدٌ ثلاثي الأبعاد حيّ إن أمكن — ويُستورد هنا قبل إنشاء التطبيق
# (محرّك الويب يشترط ذلك)، والمقطع المصوَّر بديله في كل حالٍ أخرى
from ui.widgets.gate3d_stage import make_stage
from ui.widgets.gold_frame import screen_overlay
from ui.widgets.gold_stage import ShineLabel, animations_on
from services import numfmt as _nf

# 4.68: لوحة الدخول في الجهة اليمنى (بداية القراءة) والذهب في يسار
# المشهد. 4.99: **على كل شاشة** — عريضةً كانت أو 4:3 — بهامشٍ ثابت
# من الحافة اليمنى؛ فكانت الكتلة (660 بكسلاً) تبدو في الوسط على شاشات
# 1366 وما دونها. الآن أضيق (HERO_W) وملاصقةٌ لليمين بهامش MARGIN_X.
BLOCK_X = 0.80
HERO_W = 580
MARGIN_X = 0.06

# اسمُ النظام كما يُخاطَب به صاحبه — لا العنوان التقني
WELCOME = "مرحباً بك في نظام إدارة حسابات الذهب"
ASK_LOGIN = "يرجى تسجيل الدخول"

# توقيتُ المشهد بالمللي ثانية — الترحيب يُقرأ قبل أن تُدعى اليد
# للكتابة. أقلُّ من هذا يجعل اللوحة تزاحم الجملة، وأكثرُ منه يجعل
# من يفتح النظام عشرين مرةً في اليوم ينتظر بلا طائل.
# 4.98: الحركة باقية — لكن بما يرسمه الجهاز بلا كلفة:
#  · المشهد الذهبي المتحرّك يُفكّ ويُجهَّز في خيطٍ خلفي (`CinemaStage`).
#  · البوابة تظهر من الشفافية (يرسمها ويندوز نفسه).
#  · الترحيب ثم حقول الدخول **ينزلقان** إلى مكانهما — تحريكُ موضعٍ لا
#    إعادةُ تلوينٍ ولا رسمٌ للّوحة صورةً في كل إطار (وهما ما كان يقطّعها).
#  · وأثناء التحقق خطٌّ ذهبيٌّ يسري تحت الزر، وبعده المشهد يعتم ويقترب
#    والتحية تظهر، ثم يُبنى النظام ويتمازجان.
HERO_DELAY = 0
CARD_DELAY = 80             # الحقول تلحق الترحيب بلحظة
# 5.3 — مع المشهد ثلاثي الأبعاد: المشهد يخرج من العتمة، فالشعار المجسّم
# يستدير إليك، فالترحيب، فالحقول والزر — كلٌّ بعد سابقه بلحظة
LOGO_W_3D = 236             # الشعار المجسّم أكبر قليلاً من الصورة
FADE_IN = 240               # ظهور البوابة نفسها من الشفافية
SLIDE = 26                  # مسافة الانزلاق بالبكسل

# ══ 5.4: إقلاعٌ هادئ ودخولٌ مريح ══
# **الإقلاع**: كانت الحركة كلها تبدأ مع أول إطار — المشهد يخرج من العتمة
# والشعار والترحيب والحقول تنزلق — بينما تُجهَّز القاعدة وتُحمَّل الشاشات
# على الخيط نفسه، فتتقطّع الحركة وتقفز. الآن: ستارةٌ ساكنة ما دام التجهيز
# جارياً (لا شيء يتحرّك فيُرى تقطّعه)، ثم العرض كاملاً بتتابعه والخيط فارغ.
# **الدخول**: كان المشهد يعتم حتى السواد ويُطفأ، ثم يُبنى النظام، ثم يظهر —
# «يخرج كاملاً ثم يدخل». الآن: الحقول تفسح للتحيّة في مكانها، والمشهد يهدأ
# حتى يسكن بإضاءةٍ أخفض قليلاً (لا سواد)، فيُبنى النظام فوق مشهدٍ ساكنٍ
# بطبعه، ثم يتّضح النظام فوقه تدريجاً وتُغلق البوابة من تحته.
BOOT_GRACE = 900            # أقصى انتظارٍ للمشهد الحيّ بعد التجهيز
BOOT_SLOW = 1500            # إقلاعٌ طال: تظهر الستارة وسطر التجهيز (المقطع)
HERO_AT_3D = 220            # الترحيب بعد بدء المشهد الحيّ (المجسّم يستدير)
HERO_AT = 140               # ومع المقطع حين تكون النافذة ظاهرةً أصلاً
CARD_AFTER = 120            # والحقول بعد الترحيب
LEAVE_MS = 420              # الدخول: التحيّة مكان الحقول والمشهد يسكن
INTRO_MS = 480              # 5.12.116: الترحيب والحقول يظهران في نصف ثانية
CARD_MS = 420               # (كانا قرابة ثلاث ثوانٍ من الانتظار في كل فتح)
SETTLE_DIM = 0.24           # إضاءةٌ أخفض قليلاً عند السكون — لا عتمة

GATE_QSS = """
/* أولُ إطارٍ يُرسم قبل أن يبدأ المسرح: لو بقي على لون النظام
   الفاتح لرأى المستخدم ومضةً بيضاء قبل الليل. فيُصبغ هنا بلون
   المسرح نفسه — فما يُرى أولاً هو ما يبقى. */
QDialog#gateWindow { background: #17120C; }
/* 4.97: لا لوحةَ ولا إطار — الحقول على المشهد نفسه بخطٍّ ذهبيٍّ تحتها */
QWidget#gateCard { background: transparent; border: none; }
QLabel#gateIcon { color: #C9A227; font-size: 18px; min-width: 26px; }
QFrame#gateRule { background: rgba(201, 162, 39, 110); max-height: 1px;
                  min-height: 1px; border: none; }
QLabel#gateGem { color: #E6CF98; font-size: 13px; }
QWidget#gateHero { background: transparent; }
QLabel#gateWelcome { color: #F6E7B6; font-size: 30px; font-weight: bold; }
QLabel#gateFarewell { color: #F6E7B6; font-size: 38px; font-weight: bold; }
QLabel#gateFarewellSub { color: #CDBB8A; font-size: 15px; }
QLabel#gateBoot    { color: #A2916A; font-size: 13px; }
QLabel#gateHello   { color: #C9A227; font-size: 15px; font-weight: bold; }
QLabel#gateAsk     { color: #E8D9A8; font-size: 16px; }
QLabel#gateNote    { color: #A2916A; font-size: 12px; }
QLabel#gateState   { color: #E3C96B; font-size: 13px; }
QLabel#gateField   { color: #D9C68E; font-size: 13px; font-weight: bold; }
/* الحقل خطٌّ واحد تحته — لا صندوق: يتّقد ذهباً حين يُكتب فيه */
QLineEdit#gateInput {
    background: transparent; border: none;
    border-bottom: 1px solid rgba(214, 192, 140, 95);
    border-radius: 0; padding: 9px 4px 8px 4px;
    color: #FFF6DC; font-size: 18px;
    selection-background-color: #C9A227; selection-color: #17120C;
}
QLineEdit#gateInput:focus { border-bottom: 2px solid #E6CF98; }
/* زرٌّ شمبانيّ مطفأ: تدرّجٌ هادئ وحافةٌ رفيعة — بلا بريقٍ معدني */
QPushButton#gateEnter {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 #E6CF98, stop:1 #C4A25C);
    color: #241A0A; border: 1px solid rgba(255, 244, 214, 120);
    border-radius: 23px;
    padding: 12px 34px; font-size: 17px; font-weight: bold;
}
QPushButton#gateEnter:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 #EFDBA8, stop:1 #CFAE68);
}
QPushButton#gateEnter:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 #BF9D57, stop:1 #D9BE82);
}
QPushButton#gateEnter:disabled {
    background: #4E4431; color: #A6987A;
    border: 1px solid rgba(255, 244, 214, 40);
}
QPushButton#gateQuit {
    background: transparent; color: #A2916A; border: none;
    padding: 8px 14px; font-size: 13px; font-weight: normal;
}
QPushButton#gateQuit:hover { color: #E8D9A8; }
QPushButton#gateRestore {
    background: transparent; color: #D9C07A; border: none;
    padding: 8px 14px; font-size: 13px; font-weight: bold;
}
QPushButton#gateRestore:hover { color: #FFF0C0; }
QPushButton#gateRestore[hot="yes"] {
    color: #241A0A; background: #E6CF98; border-radius: 14px;
}
QPushButton#gateRestore:disabled { color: #6E6450; }
QPushButton#gateCloud {
    background: transparent; color: #D9C07A; border: none;
    padding: 8px 14px; font-size: 13px; font-weight: bold;
}
QPushButton#gateCloud:hover { color: #FFF0C0; }
QPushButton#gateEye {
    background: transparent; color: #A2916A; border: none;
    padding: 0 8px; font-size: 15px; font-weight: normal;
}
QPushButton#gateEye:hover { color: #F0D98A; }
QCheckBox#gateRemember { color: #A2916A; font-size: 12px;
                         background: transparent; padding: 2px; }
QCheckBox#gateRemember::indicator {
    width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid rgba(201, 162, 39, 120);
    background: rgba(255, 252, 244, 18);
}
QCheckBox#gateRemember::indicator:checked {
    background: #D8B23A; border: 1px solid #E4C665;
}
"""


# ══ 5.12.148: شاشة الدخول الفاتحة ══ مع «فنية»: لا سوادَ ولا عتمة —
# الورقة نفسها بحبرٍ غامق على المشهد العاجي (`LightStage`)
_LIGHT_INK = (
    ("QDialog#gateWindow { background: #17120C; }",
     "QDialog#gateWindow { background: #FFFFFF; }"),
    ("color: #C9A227; font-size: 18px", "color: #7A5A0C; font-size: 18px"),
    ("#gateGem { color: #E6CF98;", "#gateGem { color: #8A6A14;"),
    ("#gateWelcome { color: #F6E7B6;", "#gateWelcome { color: #1C1405;"),
    ("#gateFarewell { color: #F6E7B6;", "#gateFarewell { color: #1C1405;"),
    ("#gateFarewellSub { color: #CDBB8A;", "#gateFarewellSub { color: #453611;"),
    ("#gateBoot    { color: #A2916A;", "#gateBoot    { color: #453611;"),
    ("#gateHello   { color: #C9A227;", "#gateHello   { color: #6B4E08;"),
    ("#gateAsk     { color: #E8D9A8;", "#gateAsk     { color: #33270C;"),
    ("#gateNote    { color: #A2916A;", "#gateNote    { color: #54431C;"),
    ("#gateState   { color: #E3C96B;", "#gateState   { color: #5A4105;"),
    ("#gateField   { color: #D9C68E;", "#gateField   { color: #33270C;"),
    ("border-bottom: 1px solid rgba(214, 192, 140, 95);",
     "border-bottom: 1px solid #C9AE66;"),
    ("color: #FFF6DC; font-size: 18px;", "color: #120E06; font-size: 18px;"),
    ("selection-background-color: #C9A227; selection-color: #17120C;",
     "selection-background-color: #F3DE9C; selection-color: #120E06;"),
    ("border-bottom: 2px solid #E6CF98;", "border-bottom: 2px solid #A97C12;"),
    ("stop:0 #E6CF98, stop:1 #C4A25C", "stop:0 #FFFFFF, stop:.94 #FFFFFF, stop:.945 #D9B653, stop:1 #D9B653"),
    ("color: #241A0A; border: 1px solid rgba(255, 244, 214, 120);",
     "color: #1C1405; border: 1px solid #E3CC8C;"),
    ("stop:0 #EFDBA8, stop:1 #CFAE68", "stop:0 #FFFAEB, stop:.94 #FFFAEB, stop:.945 #C9A443, stop:1 #C9A443"),
    ("stop:0 #BF9D57, stop:1 #D9BE82", "stop:0 #FFF3D2, stop:1 #FFF3D2"),
    ("background: #4E4431; color: #A6987A;",
     "background: #F6F6F4; color: #5C5746;"),
    ("border: 1px solid rgba(255, 244, 214, 40);",
     "border: 1px solid #E6E3DA;"),
    ("background: transparent; color: #A2916A; border: none;\n"
     "    padding: 8px 14px;",
     "background: transparent; color: #54431C; border: none;\n"
     "    padding: 8px 14px;"),
    ("#gateQuit:hover { color: #E8D9A8; }", "#gateQuit:hover { color: #120E06; }"),
    ("QPushButton#gateRestore {\n    background: transparent; color: #D9C07A;",
     "QPushButton#gateRestore {\n    background: transparent; color: #5F4506;"),
    ("#gateRestore:hover { color: #FFF0C0; }",
     "#gateRestore:hover { color: #1C1405; }"),
    ("color: #241A0A; background: #E6CF98;", "color: #1C1405; background: #F6DF9E;"),
    ("#gateRestore:disabled { color: #6E6450; }",
     "#gateRestore:disabled { color: #7C6C44; }"),
    ("QPushButton#gateCloud {\n    background: transparent; color: #D9C07A;",
     "QPushButton#gateCloud {\n    background: transparent; color: #5F4506;"),
    ("#gateCloud:hover { color: #FFF0C0; }",
     "#gateCloud:hover { color: #1C1405; }"),
    ("background: transparent; color: #A2916A; border: none;\n"
     "    padding: 0 8px;",
     "background: transparent; color: #54431C; border: none;\n"
     "    padding: 0 8px;"),
    ("#gateEye:hover { color: #F0D98A; }", "#gateEye:hover { color: #120E06; }"),
    ("QCheckBox#gateRemember { color: #A2916A;",
     "QCheckBox#gateRemember { color: #54431C;"),
    ("border: 1px solid rgba(201, 162, 39, 120);\n"
     "    background: rgba(255, 252, 244, 18);",
     "border: 1px solid #BC9A45;\n    background: #FFFFFF;"),
)


def gate_qss(light=False):
    css = GATE_QSS
    for old, new in _LIGHT_INK if light else ():
        css = css.replace(old, new)
    return css


def _logo_w(width, full_h):
    """مقاس الشعار على هذه الشاشة (5.12.97): كما هو على المقاسات المعتادة،
    وأصغر على الشاشة القصيرة (أقل من `full_h`) — فتبقى «دخول» وما تحتها
    ظاهرةً كاملة."""
    try:
        scr = QtWidgets.QApplication.primaryScreen()
        h = scr.geometry().height()
        return int(max(48, min(width, width - (full_h - h))))
    except Exception:
        return int(width)


def _screen_dpr():
    """نسبة بكسلات الشاشة الفعلية — لرسمٍ حادٍّ على الشاشات عالية الدقة."""
    try:
        scr = QtWidgets.QApplication.primaryScreen()
        return max(1.0, float(scr.devicePixelRatio())) if scr else 1.0
    except Exception:
        return 1.0


def _emblem(size=104):
    """شعار البوابة حين لا شعار للمصنع (4.68): خاتمٌ ذهبيٌّ مصوَّر.

    صُيِّر بالمحرّك الفيزيائي نفسه الذي صُوّر به مشهد البوابة — معدنٌ
    حقيقيٌّ بانعكاساته لا رسمٌ — ويُحمل من `assets/gate/emblem.png`.
    وإن غاب الملف يُرسم البديل القديم أدناه، فلا تظهر البوابة ناقصة.
    """
    try:
        from ui.widgets.cinema_stage import asset
        path = asset("emblem.png")
        if path is not None:
            src = QtGui.QPixmap(str(path))
            if not src.isNull():
                dpr = _screen_dpr()
                pix = src.scaled(int(size * dpr), int(size * dpr),
                                 QtCore.Qt.KeepAspectRatio,
                                 QtCore.Qt.SmoothTransformation)
                pix.setDevicePixelRatio(dpr)
                return pix
    except Exception:
        pass
    return _drawn_emblem(size)


def _drawn_emblem(size=104):
    """خاتمٌ بحجرٍ يُرسم رسماً — شعارٌ لا يضيع مع نقل الملفات.

    الملف التنفيذي قد يُنسخ وحده بلا مجلد الأصول، فيُفتح النظام
    بمربّعٍ فارغٍ مكان الشعار. هذا بديلٌ لا ملفَ له.

    **يُرسم بدقّة الشاشة الفعلية** (نسبة البكسل) فيبقى حادّاً على شاشات
    4K، والخاتم معدنٌ لا لون: تدرّجٌ مخروطيّ يصنع انعكاساً، وخطُّ ضوءٍ
    على حافّته العليا، وهالةٌ خافتة حوله. والحجرُ مقصوصٌ أوجهاً
    (facets) كلُّ وجهٍ بدرجة ضوء — كما يُرى الحجر الحقيقي.
    """
    dpr = _screen_dpr()
    pix = QtGui.QPixmap(int(size * dpr), int(size * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    c = size / 2.0
    r = size * 0.31
    cy = c + size * 0.06
    band = max(2.0, size * 0.072)
    # هالةٌ خافتة حول الخاتم — نصفُ قطرها داخل حدود الصورة كلّها،
    # فلا تُقصّ حافّتها السفلى خطّاً مستقيماً
    hr = size * 0.5 - (cy - c) - 1
    halo = QtGui.QRadialGradient(c, cy, hr)
    halo.setColorAt(0.70, QtGui.QColor(240, 217, 138, 0))
    halo.setColorAt(0.84, QtGui.QColor(240, 217, 138, 52))
    halo.setColorAt(1.00, QtGui.QColor(240, 217, 138, 0))
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QBrush(halo))
    p.drawEllipse(QtCore.QPointF(c, cy), hr, hr)
    # الخاتم: معدنٌ بانعكاسٍ مخروطيّ
    ring = QtGui.QConicalGradient(c, cy, 120)
    for pos, col in ((0.00, "#8A6F1E"), (0.14, "#F0D98A"), (0.22, "#FFF6DC"),
                     (0.32, "#C9A227"), (0.55, "#7A6118"), (0.78, "#D8B23A"),
                     (0.90, "#F0D98A"), (1.00, "#8A6F1E")):
        ring.setColorAt(pos, QtGui.QColor(col))
    pen = QtGui.QPen(QtGui.QBrush(ring), band)
    p.setPen(pen)
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawEllipse(QtCore.QRectF(c - r, cy - r, 2 * r, 2 * r))
    # خطُّ الضوء على الحافّة العليا
    hl = QtGui.QPen(QtGui.QColor(255, 250, 230, 150), max(1.0, band * 0.22))
    hl.setCapStyle(QtCore.Qt.RoundCap)
    p.setPen(hl)
    rr = r + band * 0.28
    p.drawArc(QtCore.QRectF(c - rr, cy - rr, 2 * rr, 2 * rr),
              int(110 * 16), int(70 * 16))
    # الحجر: معيّنٌ مقصوصٌ أربعة أوجه فوق الخاتم
    s = size * 0.15
    top = QtCore.QPointF(c, cy - r - s * 1.25)
    rgt = QtCore.QPointF(c + s, cy - r - s * 0.15)
    bot = QtCore.QPointF(c, cy - r + s * 0.85)
    lft = QtCore.QPointF(c - s, cy - r - s * 0.15)
    mid = QtCore.QPointF(c, cy - r - s * 0.15)
    edge = QtGui.QPen(QtGui.QColor("#8A6F1E"), max(1.0, size * 0.010))
    edge.setJoinStyle(QtCore.Qt.RoundJoin)
    for pts, col in (((top, rgt, mid), "#FFF6DC"), ((top, mid, lft), "#F3DE95"),
                     ((lft, mid, bot), "#C9A227"), ((mid, rgt, bot), "#E0BF4E")):
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(col))
        p.drawPolygon(QtGui.QPolygonF(list(pts)))
    p.setPen(edge)
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawPolygon(QtGui.QPolygonF([top, rgt, bot, lft]))
    # بريقٌ صغير على الوجه الأعلى
    spark = QtGui.QRadialGradient(c - s * 0.25, cy - r - s * 0.7, s * 0.55)
    spark.setColorAt(0.0, QtGui.QColor(255, 255, 255, 230))
    spark.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QBrush(spark))
    p.drawEllipse(QtCore.QPointF(c - s * 0.25, cy - r - s * 0.7),
                  s * 0.55, s * 0.55)
    p.end()
    return pix


def _greeting():
    """تحيّةٌ بحسب الساعة — لمسةٌ صغيرة تجعل الشاشة تُخاطِب لا تُعلن."""
    h = QtCore.QTime.currentTime().hour()
    if 4 <= h < 12:
        return "صباح الخير"
    if 12 <= h < 17:
        return "طاب يومك"
    if 17 <= h < 23:
        return "مساء الخير"
    return "أهلاً بك في هدأة الليل"


RESTORE_TEXT = "♻ استعادة من فلاشة"
OFFER_EVERY = 6000          # البحث عن فلاشةٍ وُصلت وشاشة الدخول ظاهرة


class _LoginWorker(QtCore.QObject):
    """جسرُ الدخول الخلفي — إشاراته تصل خيطَ الواجهة مصفوفةً في دورها.

    **لماذا خيطٌ خلفي**: الدخول تحقّقٌ عبر الإنترنت، وتجزئةُ كلمة
    المرور (PBKDF2 بمئات آلاف الدورات)، وتجهيزُ قاعدة المصنع، وربما
    استرجاعُ نسخةٍ سحابية — ثوانٍ كاملة. على خيط الواجهة كانت تتجمّد
    فيها كلُّ حركة، ولا يُرى أثرٌ للنقرة، فينقر المستخدم مرةً ثانية
    ظانّاً أن الأولى لم تُحسب. الآن يجري ذلك كلُّه خلف المشهد، والمشهد
    حيٌّ، والزرّ يقول فوراً «جارٍ الدخول…».
    """
    progress = QtCore.pyqtSignal(str)
    restored = QtCore.pyqtSignal(object)
    done = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)


class _CardKeys(QtCore.QObject):
    """↑ ↓ تتنقّلان بين خانات لوحة الدخول — كأي نموذجٍ في النظام.

    Enter وحده لا يكفي من يستعمل الأسهم بطبعه؛ ومن أخطأ في كلمة
    المرور يريد الرجوع سطراً لا أن يلتقط الفأرة.
    """

    def __init__(self, chain, parent=None, on_enter=None):
        super().__init__(parent)
        self.chain = list(chain)
        self.on_enter = dict(on_enter or {})
        for w in self.chain:
            w.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() != QtCore.QEvent.KeyPress:
            return False
        if ev.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) \
                and obj in self.on_enter:
            self.on_enter[obj]()
            return True
        if ev.key() not in (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down):
            return False
        try:
            i = self.chain.index(obj)
        except ValueError:
            return False
        nxt = i + (1 if ev.key() == QtCore.Qt.Key_Down else -1)
        if 0 <= nxt < len(self.chain):
            w = self.chain[nxt]
            w.setFocus(QtCore.Qt.OtherFocusReason)
            if hasattr(w, "selectAll"):
                w.selectAll()
            return True
        return False


class _GoldRun(QtWidgets.QWidget):
    """خطٌّ ذهبيٌّ رفيع يسري فيه ضوءٌ ما دام الدخول جارياً (4.98).

    رسمٌ صغير (٣ بكسلات) بمؤقّتٍ لا يعمل إلا وهو ظاهر — حركةٌ تقول
    «يجري التحقق» بلا كلفة، بدل زرٍّ ساكنٍ يُظنّ معه البرنامج متوقّفاً."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(3)
        self._t = QtCore.QElapsedTimer()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)
        self.setVisible(False)

    def run(self, on):
        if on:
            self._t.start()
            self.setVisible(True)
            self._timer.start()
        else:
            self._timer.stop()
            self.setVisible(False)

    def paintEvent(self, _e):
        w, h = self.width(), self.height()
        p = QtGui.QPainter(self)
        light = getattr(self.window(), "light", False)
        p.fillRect(0, 0, w, h, QtGui.QColor(201, 162, 39, 45))
        ms = self._t.elapsed() if self._t.isValid() else 0
        seg = w * 0.32
        x = (ms % 1300) / 1300.0 * (w + seg) - seg
        g = QtGui.QLinearGradient(x, 0, x + seg, 0)
        g.setColorAt(0.0, QtGui.QColor(230, 207, 152, 0))
        g.setColorAt(0.5, QtGui.QColor(176, 128, 20, 235) if light
                     else QtGui.QColor(246, 231, 182, 235))
        g.setColorAt(1.0, QtGui.QColor(230, 207, 152, 0))
        p.fillRect(QtCore.QRectF(x, 0, seg, h), QtGui.QBrush(g))
        p.end()


class GateWindow(QtWidgets.QDialog):
    """شاشة الترحيب والدخول — تُعاد منها الجلسة في `self.user`."""

    # يُطلق **مرةً واحدة** حين يُرسم أول إطارٍ من البوابة فعلاً.
    # به تُغلق شاشة بدء الـexe في لحظتها بالضبط: لا قبلها فيظهر
    # فراغٌ بينهما، ولا بعدها فتبقى طبقةٌ فوق البوابة.
    painted = QtCore.pyqtSignal()
    # يُطلق حين يكتمل ظهور البوابة من الشفافية: شاشة بدء الـexe تُغلق
    # عندها — فوق مشهدٍ داكنٍ مكتمل لا فوق سطح المكتب.
    revealed = QtCore.pyqtSignal()
    # 5.4: يُطلق حين يبدأ العرض بعد التجهيز — شاشة بدء الـexe تبقى حتى
    # هذه اللحظة (بطاقة التحميل)، فلا يُرى سوادٌ بينها وبين المشهد
    curtain = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user = None
        self._painted = False
        self._busy = False
        self._ready = False
        self._queue = []            # طابور خطوات التجهيز
        self._failed = []
        self._prep_running = False
        self._card_shown = False
        self._card_k = 0.0          # نسبة ظهور اللوحة في الكتلة
        self._pending_state = ""    # سطر حالةٍ قيل قبل بناء اللوحة
        self._offer = None          # فلاشةٌ عليها ما يُستعاد (5.12.87)
        self._offer_on = False
        # يُضبط من `main`: يُنادى بالجلسة بعد نجاح الدخول **والبوابة
        # ما زالت على الشاشة**، فيبني النظام تحتها ثم يطلب التسليم.
        self.on_signed_in = None
        self.setWindowTitle(config.APP_NAME)
        self.setObjectName("gateWindow")
        self.setWindowFlags(QtCore.Qt.Window
                            | QtCore.Qt.FramelessWindowHint)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        from ui.widgets import gate3d_stage as _g3
        self.light = _g3.light()        # فاتحةٌ مع «فنية» (5.12.148)
        self.setStyleSheet(gate_qss(self.light))
        try:
            from services import app_icon
            app_icon.apply(window=self)
        except Exception:
            pass

        # ── المسرح: مشهدٌ مصوَّر يملأ الشاشة، وكل شيءٍ بعده فوقه (4.68) ──
        # المقطع الذهبي يدور خلف كل شيء — يُفكّ ويُجهَّز بمقاس الشاشة في خيطٍ
        # خلفي ويُعرض بالساعة، فلا يزاحم الكتابة (و«تقليل الحركة» يُحترم)
        self.stage = make_stage(self)
        self.stage.lower()
        self.stage.first_paint.connect(self._announce_painted)
        self._3d = hasattr(self.stage, "set_logo_rect")
        self._logo3d = False        # الشعار المجسّم مكان صورة الشعار
        self._logo_pix2d = None
        if self._3d:
            self.stage.ready.connect(self._go3d)
            self.stage.failed.connect(self._stage_failed)

        # ══ الترحيب أولاً، ولوحةُ الدخول **لا تُبنى** إلا في وقتها ══
        # إخفاءُ اللوحة لم يكفِ: نوافذ ويندوز تُرسم أول إطارها قبل
        # أن يصل أيُّ أمرٍ منا، فتُلمح اللوحة ثم تختفي. والعلاج
        # الوحيد القاطع أن لا تكون موجودةً أصلاً في تلك اللحظة —
        # فلا شيء يُرسم لِما لم يُخلق بعد.
        #
        # فالمشهد: مسرحٌ داكن، ثم «مرحباً بك…» وحدها، ثم — بعد أن
        # تُقرأ — تُبنى لوحةُ الدخول وتصعد مع موجتها.
        self.hero = QtWidgets.QWidget(self)
        self.hero.setObjectName("gateHero")
        self.hero.setFixedWidth(HERO_W)
        self._build_hero()
        self.hero.hide()
        self.card = None            # تُبنى في `showEvent` قبل أول إطار
        # تحيّةُ الوداع: تظهر وحدها في وسط المشهد الهادئ بعد الموجة،
        # بينما يُبنى النظام خلفها
        self.farewell = QtWidgets.QLabel(self)
        self.farewell.setObjectName("gateFarewell")
        self.farewell.setAlignment(QtCore.Qt.AlignCenter)
        _ff = QtGui.QFont(self.font())
        _ff.setPixelSize(38)
        _ff.setBold(True)
        self.farewell.setFont(_ff)
        self.farewell.hide()
        # 5.4: وتحتها سطرٌ هادئ يقول ما يجري — والنظام يُبنى خلفها
        self.farewell_sub = QtWidgets.QLabel("جارٍ تجهيز النظام…", self)
        self.farewell_sub.setObjectName("gateFarewellSub")
        self.farewell_sub.setAlignment(QtCore.Qt.AlignCenter)
        self.farewell_sub.hide()
        # 5.4: سطر التجهيز على الستارة الساكنة قبل العرض (أسفل الشاشة)
        self.boot = QtWidgets.QLabel("", self)
        self.boot.setObjectName("gateBoot")
        self.boot.setAlignment(QtCore.Qt.AlignCenter)
        self.boot.hide()
        # مراحل المشهد: new ← boot (التجهيز والستارة ساكنة) ← show (العرض)
        # ← leave (الدخول: التحيّة والسكون) ← done (سُلّم النظام)
        self._phase = "new"
        self._steps_given = False
        self._worker = None

        # ومقاس الشاشة يُؤخذ قبل العرض: نافذةٌ تُرسم بمقاسٍ صغير ثم
        # تتمدّد لملء الشاشة ومضةٌ أخرى — والصحيح أن تولد بمقاسها.
        try:
            scr = QtWidgets.QApplication.primaryScreen()
            if scr is not None:
                self.setGeometry(scr.geometry())
        except Exception:
            pass
        # شفّافةٌ قبل أول رسم: تظهر من الشفافية مرةً واحدة فلا يُلمح شيء
        # (مع المشهد ثلاثي الأبعاد لا شفافيةَ للنافذة: هو يخرج من العتمة
        # بنفسه، والنوافذ الشفّافة لا تأتمن عرض كرت الشاشة على كل جهاز)
        if animations_on() and not self._3d:
            try:
                self.setWindowOpacity(0.0)
            except Exception:
                pass

        # حركةُ الدخول: الشعار ثم الترحيب ثم البطاقة — بتتابعٍ لطيف
        self._anims = []
        self._intro = QtCore.QVariantAnimation(self)
        self._intro.setStartValue(0.0)
        self._intro.setEndValue(1.0)
        self._intro.setDuration(INTRO_MS)
        self._intro.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self._intro.valueChanged.connect(self._on_intro)
        # المؤثّرات تُرفع عند اكتمال الظهور: مؤثّرُ شفافيةٍ باقٍ على
        # حقلٍ نشط يعيد رسمَه في كل نبضة مؤشّر بلا داعٍ.
        self._intro.finished.connect(self._intro_done)

        # الموجة: حلقاتٌ تتّسع من موضع البطاقة لحظةَ ظهورها
        self._ripple = QtCore.QVariantAnimation(self)
        self._ripple.setStartValue(0.0)
        self._ripple.setEndValue(1.0)
        self._ripple.setDuration(1250)
        self._ripple.setEasingCurve(QtCore.QEasingCurve.OutQuad)
        self._ripple.valueChanged.connect(self._on_ripple)
        self._ripple.finished.connect(
            lambda: setattr(self.stage, "ripple", -1.0))

        # صعود اللوحة بعد الترحيب
        self._card_in = QtCore.QVariantAnimation(self)
        self._card_in.setStartValue(0.0)
        self._card_in.setEndValue(1.0)
        self._card_in.setDuration(CARD_MS)
        self._card_in.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self._card_in.valueChanged.connect(self._apply_card)
        self._card_in.finished.connect(self._card_done)

        # 5.4: الدخول — التحيّة مكان الحقول، والمشهد يهدأ حتى يسكن. خطّيٌّ
        # هنا: لكل عنصرٍ منحناه في `_on_leave`
        self._exit = QtCore.QVariantAnimation(self)
        self._exit.setStartValue(0.0)
        self._exit.setEndValue(1.0)
        self._exit.setDuration(LEAVE_MS)
        self._exit.setEasingCurve(QtCore.QEasingCurve.Linear)
        self._exit.valueChanged.connect(self._on_leave)
        self._exit.finished.connect(self._exit_done)

    # ─────────────────────────────── البناء
    def _build_hero(self):
        """الترحيب وحده: شعارٌ وتحيّةٌ وعنوانٌ وسطرُ دعوة."""
        lay = QtWidgets.QVBoxLayout(self.hero)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(8)

        self.logo = QtWidgets.QLabel()
        self.logo.setAlignment(QtCore.Qt.AlignCenter)
        pix = None
        # 5.12: البوابة بشعار البرنامج نفسه (خاتمٌ وماسة) — لا شعار شركةٍ
        # بعينها: البرنامج يُباع لأكثر من شركة، واسم المصنع يظهر تحت اللوحة
        for path in (self._product_logo(),):
            if path and Path(str(path)).exists():
                cand = QtGui.QPixmap(str(path))
                if not cand.isNull():
                    # يُصغَّر بدقّة الشاشة الفعلية فيبقى حادّاً على 4K
                    dpr = _screen_dpr()
                    pix = cand.scaledToWidth(
                        int(_logo_w(168, 730) * dpr),
                        QtCore.Qt.SmoothTransformation)
                    pix.setDevicePixelRatio(dpr)
                    break
        # بلا ملف شعار يُرسم خاتمٌ بحجرٍ: البوابة لا تظهر ناقصةً
        # لأن أصلاً لم يُنسخ بجوار الملف التنفيذي.
        self._logo_pix2d = pix if pix is not None else _emblem(118)
        self.logo.setPixmap(self._logo_pix2d)
        # 5.3: شعار البرنامج يُرسم مجسّماً في المشهد — والصورة تُترك
        # مكانها فارغةً بمقاسه (فلا يتغيّر ترتيب ما حوله). شعار مصنعٍ خاص
        # يبقى صورته هو كما هي.
        # 5.3.2: الصورة تبقى ظاهرةً (بمقاس المجسّم) حتى يُرسم المشهد، ثم
        # تذوب والمجسّم يستدير مكانها — فلا انتظار ولا فراغ عند الفتح
        if self._3d and self._is_product_logo():
            self._logo3d = True
            if pix is not None:
                dpr = _screen_dpr()
                big = QtGui.QPixmap(str(self._product_logo())).scaledToWidth(
                    int(_logo_w(LOGO_W_3D, 766) * dpr),
                    QtCore.Qt.SmoothTransformation)
                if not big.isNull():
                    big.setDevicePixelRatio(dpr)
                    self._logo_pix2d = big
            self.logo.setPixmap(self._logo_pix2d)
        lay.addWidget(self.logo)

        self.hello = QtWidgets.QLabel(_greeting())
        self.hello.setObjectName("gateHello")
        self.hello.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.hello)

        self.welcome = ShineLabel(WELCOME)
        if self.light:
            self.welcome.shine = QtGui.QColor("#A97C12")
        self.welcome.start = lambda: None     # بلا لمعةٍ تعبر العنوان
        self.welcome.setObjectName("gateWelcome")
        self.welcome.setWordWrap(True)
        lay.addWidget(self.welcome)

        self.ask = QtWidgets.QLabel(ASK_LOGIN)
        self.ask.setObjectName("gateAsk")
        self.ask.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.ask)

    def _gold_rule(self):
        """«فنية» (5.12.149): الفاصل زخرفةُ ذهبٍ بماسة — تحجز ارتفاع الجوهرة
        الأولى فلا ينزاح ما تحتها، والزخرفة تعلوه وتنزل عنه قليلاً."""
        from ui.widgets import cinema_stage as cs
        path = cs.asset(cs.LIGHT_RULE)
        pix = QtGui.QPixmap(str(path)) if path else QtGui.QPixmap()
        if pix.isNull():
            return None
        dpr = _screen_dpr()
        pix = pix.scaledToWidth(int(428 * dpr),
                                QtCore.Qt.SmoothTransformation)
        pix.setDevicePixelRatio(dpr)
        room = QtWidgets.QLabel("◆", self.card)
        room.setObjectName("gateGem")
        room.ensurePolished()
        tall = room.sizeHint().height()
        room.setText("")
        room.setFixedHeight(tall)
        art = QtWidgets.QLabel(self.card)
        art.setPixmap(pix)
        art.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        size = pix.size() / dpr
        art.setGeometry((self.card.width() - size.width()) // 2,
                        6 + (tall - size.height()) // 2,
                        size.width(), size.height())
        return room

    def _build_card(self):
        """لوحة الدخول — تُبنى عند أوانها لا قبله."""
        # 4.97: لا لوحةَ داخل إطار — الحقول على المشهد نفسه: فاصلٌ ذهبيٌّ
        # بجوهرة، ثم خطّان يُكتب عليهما بأيقونتيهما، ثم زرٌّ كالكبسولة
        self.card = QtWidgets.QWidget(self)
        self.card.setObjectName("gateCard")
        self.card.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self.card.setFixedWidth(500)
        lay = QtWidgets.QVBoxLayout(self.card)
        lay.setContentsMargins(36, 6, 36, 10)
        lay.setSpacing(10)
        rule = QtWidgets.QHBoxLayout()
        rule.setSpacing(10)
        swirl = self._gold_rule() if self.light else None
        if swirl is not None:
            rule.addWidget(swirl)
        for i in range(0 if swirl is not None else 3):
            if i == 1:
                gem = QtWidgets.QLabel("◆")
                gem.setObjectName("gateGem")
                rule.addWidget(gem)
                continue
            ln = QtWidgets.QFrame()
            ln.setObjectName("gateRule")
            rule.addWidget(ln, 1)
        lay.addLayout(rule)
        lay.addSpacing(6)

        self.username = QtWidgets.QLineEdit()
        self.username.setObjectName("gateInput")
        self.username.setPlaceholderText("اسم المستخدم")
        self.password = QtWidgets.QLineEdit()
        self.password.setObjectName("gateInput")
        self.password.setPlaceholderText("كلمة المرور")
        self.password.setEchoMode(QtWidgets.QLineEdit.Password)
        # Enter نفسه تتولّاه سلسلة `enter_chain` آخر `_build_card` —
        # وربطُه هنا كذلك كان يطلب الدخول مرتين في ضغطةٍ واحدة
        for w, icon in ((self.username, "👤"), (self.password, "🔒")):
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            ic = QtWidgets.QLabel(icon)
            ic.setObjectName("gateIcon")
            row.addWidget(ic, 0, QtCore.Qt.AlignBottom)
            row.addWidget(w, 1)
            if w is not self.password:
                lay.addLayout(row)
                lay.addSpacing(4)
                continue
            # عينٌ صغيرة تكشف كلمة المرور ما دامت مضغوطة: الخطأ
            # المطبعي في حقلٍ مُقنَّع يُكتشف بعد الرفض لا قبله،
            # ولوحةُ المفاتيح العربية تجعله أكثر وقوعاً.
            self.eye = QtWidgets.QPushButton("👁")
            self.eye.setObjectName("gateEye")
            self.eye.setCursor(QtCore.Qt.PointingHandCursor)
            self.eye.setToolTip("اضغط مطوّلاً لإظهار كلمة المرور")
            self.eye.setFocusPolicy(QtCore.Qt.NoFocus)
            self.eye.pressed.connect(
                lambda: self.password.setEchoMode(
                    QtWidgets.QLineEdit.Normal))
            self.eye.released.connect(
                lambda: self.password.setEchoMode(
                    QtWidgets.QLineEdit.Password))
            row.addWidget(self.eye, 0, QtCore.Qt.AlignBottom)
            lay.addLayout(row)

        self.remember = QtWidgets.QCheckBox("تذكّر اسمي على هذا الجهاز")
        self.remember.setObjectName("gateRemember")
        last = login_flow.load_last_user()
        if last:
            self.username.setText(last)
            self.remember.setChecked(True)
        lay.addWidget(self.remember)

        self.state = QtWidgets.QLabel(self._pending_state)
        self.state.setObjectName("gateState")
        self.state.setAlignment(QtCore.Qt.AlignCenter)
        self.state.setWordWrap(True)
        self.state.setMinimumHeight(30)
        lay.addWidget(self.state)

        self.btn = QtWidgets.QPushButton("دخول")
        self.btn.setObjectName("gateEnter")
        self.btn.setDefault(True)
        self.btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn.setEnabled(self._ready)
        self.btn.clicked.connect(self.try_login)
        lay.addWidget(self.btn)
        # خطٌّ ذهبيٌّ يسري تحت الزر ما دام التحقق جارياً (4.98)
        self.busy_line = _GoldRun(self.card)
        lay.addWidget(self.busy_line)

        quit_ = QtWidgets.QPushButton("إغلاق البرنامج")
        quit_.setObjectName("gateQuit")
        quit_.setCursor(QtCore.Qt.PointingHandCursor)
        # 5.3.2: **لا يُضغط إلا بالفأرة** — كان التركيز ينتقل إليه حين
        # تُقفل الخانات أثناء «جارٍ التحقق…»، فيضغطه Enter الثاني ويُغلق
        # البرنامج كله
        quit_.setAutoDefault(False)
        quit_.setDefault(False)
        quit_.setFocusPolicy(QtCore.Qt.NoFocus)
        self.quit_btn = quit_
        quit_.clicked.connect(self.reject)
        # 5.12.87: استعادة كل البيانات من فلاشة — قبل الدخول، فالجهاز الجديد
        # لا بيانات عليه بعد ليُدخل إليها. بالفأرة وحدها كزر الإغلاق
        self.restore_btn = QtWidgets.QPushButton(RESTORE_TEXT)
        self.restore_btn.setObjectName("gateRestore")
        self.restore_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.restore_btn.setToolTip(
            "ثبّتّ البرنامج على جهازٍ جديد، أو عملت على جهازٍ آخر؟ صِل الفلاشة "
            "التي نُسخ إليها عملك واستعده هنا كاملاً")
        self.restore_btn.setAutoDefault(False)
        self.restore_btn.setDefault(False)
        self.restore_btn.setFocusPolicy(QtCore.Qt.NoFocus)
        self.restore_btn.clicked.connect(self.open_restore)
        feet = QtWidgets.QHBoxLayout()
        feet.setSpacing(6)
        feet.addStretch(1)
        feet.addWidget(self.restore_btn)
        # 5.12.126: لا يظهر إلا حين لا يعرف هذا الجهاز رابط السحابة
        self.cloud_btn = QtWidgets.QPushButton("🔗 إعدادات السحابة")
        self.cloud_btn.setObjectName("gateCloud")
        self.cloud_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.cloud_btn.setAutoDefault(False)
        self.cloud_btn.setDefault(False)
        self.cloud_btn.setFocusPolicy(QtCore.Qt.NoFocus)
        self.cloud_btn.clicked.connect(self.open_cloud)
        self.cloud_btn.hide()
        feet.addWidget(self.cloud_btn)
        feet.addWidget(quit_)
        feet.addStretch(1)
        lay.addLayout(feet)

        self.stamp = QtWidgets.QLabel("  ·  ".join(x for x in (
            (getattr(config, "COMPANY_NAME", "") or "").strip(),
            f"الإصدار {config.APP_VERSION}", config.BUILD_STAMP) if x))
        self.stamp.setObjectName("gateNote")
        self.stamp.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.stamp)

        # ══ لوحة المفاتيح وحدها تكفي للدخول ══
        # Enter من الاسم إلى كلمة المرور، وEnter بعد كلمة المرور **يدخل
        # فوراً** (4.99). كانت «تذكّر اسمي» آخرَ السلسلة فيذهب أول Enter
        # إليها ويحتاج الدخولُ ضغطةً ثانية. وما زالت الأسهم ↑ ↓ (و← →)
        # تتنقّل بين الخانات كما في شاشات النظام، وEnter على «تذكّر
        # اسمي» يدخل كذلك.
        from ui.widgets.common import enter_chain
        enter_chain(self, [self.username, self.password],
                    on_last=lambda: (self.try_login(), False)[1])
        self._install_card_keys()

    def _install_card_keys(self):
        """↑ ↓ تتنقّلان بين خانات اللوحة — والأسهم الأفقية في السلسلة."""
        self._card_keys = _CardKeys(
            [self.username, self.password, self.remember, self.btn], self,
            on_enter={self.remember: self.try_login})

    # ─────────────────────────────── العرض والحركة
    def showEvent(self, e):
        """المشهد على مرحلتين (5.4): ستارةٌ ساكنة ثم عرضٌ كامل.

        **ما كان يُشكى منه** (5.3): الحركة كلها تبدأ مع أول إطار — المشهد
        يخرج من العتمة والترحيب والحقول تنزلق — وخطوات تجهيز القاعدة
        وتحميل الشاشات تجري على الخيط نفسه بينها، فتتقطّع الحركة وتقفز.
        وقبلها (4.x): اللوحة كانت تُلمح ثم تختفي — فلا تُرسم أبداً قبل وقتها.

        **المشهد الآن**:
          ١) **الستارة**: المسرح في عتمته ساكناً (المشهد الحيّ يُرسم فيها
             بلا حركة فتُبنى مظلّلاته)، والتجهيز يجري خطوةً خطوة. لا شيء
             يتحرّك فلا يُرى تقطّع — وبطاقة بدء الـexe فوقها حتى تنتهي.
          ٢) **العرض** (`_begin_show`) حين يفرغ الخيط: المشهد يخرج من العتمة،
             فالشعار، فالترحيب، فالحقول — كلٌّ بعد سابقه، والزرّ جاهز.
        """
        super().showEvent(e)
        self.stage.setGeometry(self.rect())
        self._build_overlay()
        if self._phase != "new":
            # ظهورٌ ثانٍ (استعادةٌ بعد تصغير): المشهد في مرحلته كما هو
            self._layout_scene()
            return
        if not animations_on():
            self._phase = "show"
            self.hero.show()
            self._ensure_card()
            self.card.show()
            self._card_shown = True
            self._apply_hero(1.0)
            self._clear_effects()
            self._hero_k = 1.0
            self._apply_card(1.0)
            self._card_done()
            self.stage.intro = 1.0
            self.stage.start()
            self._start_prepare()
            QtCore.QTimer.singleShot(0, self.revealed.emit)
            QtCore.QTimer.singleShot(0, self._emit_curtain)
            return
        # ١) الستارة: اللوحة تُبنى الآن (قبل أول إطار) مخفيّةً، والترحيب مخفيّ
        self._phase = "boot"
        self._ensure_card()
        self.card.hide()
        self.hero.hide()
        self._hero_k = 0.0
        self._card_k = 0.0
        self._layout_scene()
        self.stage.intro = 0.0
        if hasattr(self.stage, "hold"):
            self.stage.hold()           # عتمةٌ ساكنة — الحركة مع العرض
        self._place_boot()
        if self._3d:
            # المشهد الحيّ بلا شفافية نافذة: الستارة السوداء تظهر الآن
            self._fade_in()
        else:
            # المقطع: النافذة تبقى شفّافة (بطاقة البدء فوق سطح المكتب) حتى
            # يبدأ العرض فتظهر منها مرةً واحدة — إلا إن طال التجهيز
            QtCore.QTimer.singleShot(BOOT_SLOW, self._boot_slow)
        self._start_prepare()
        # احتياط: بوابةٌ عُرضت بلا خطوات تجهيز (اختبار) لا تبقى ستارةً
        QtCore.QTimer.singleShot(1200, self._boot_without_steps)

    def _place_boot(self):
        """سطر التجهيز أسفل الشاشة في وسطها — هادئٌ لا يلفت."""
        try:
            self.boot.setText(self._pending_state or "جارٍ تجهيز النظام…")
            self.boot.adjustSize()
            w = max(420, self.boot.width() + 40)
            self.boot.resize(w, self.boot.height() + 8)
            self.boot.move(int((self.width() - w) / 2),
                           int(self.height() * 0.90))
            self.boot.show()
            self.boot.raise_()
        except Exception:
            pass

    def _boot_slow(self):
        """تجهيزٌ طال (قاعدةٌ كبيرة تُرقّى): تظهر الستارة بسطرها — لا فراغ."""
        if self._phase == "boot":
            self._fade_in()

    def _boot_without_steps(self):
        if self._phase == "boot" and not self._steps_given \
                and not self._queue and not self._prep_running:
            self._finish_prepare()

    def _maybe_begin_show(self):
        """العرض يبدأ حين يفرغ التجهيز — ومعه المشهد الحيّ إن جهز في وقته."""
        if self._phase != "boot" or not self._ready:
            return
        if self._3d and not getattr(self.stage, "is_ready", False):
            # المشهد الحيّ لم يُرسم أول إطاره بعد: يُنتظر قليلاً لا أكثر
            if not getattr(self, "_grace_armed", False):
                self._grace_armed = True
                QtCore.QTimer.singleShot(BOOT_GRACE, self._begin_show)
            return
        self._begin_show()

    def _begin_show(self):
        """٢) العرض: المشهد يخرج من العتمة، فالشعار، فالترحيب، فالحقول."""
        if self._phase != "boot":
            return
        self._phase = "show"
        self.boot.hide()
        self.stage.intro = 0.0
        self.stage.start()
        # النافذة ظاهرةٌ أصلاً (المشهد الحيّ، أو مقطعٌ طال تجهيزه أو حلّ محلّ
        # المشهد): الترحيب ثم الحقول **يتّضحان** وهما يصعدان — لا ينبثقان
        staged = self._3d or getattr(self, "_revealed_done", False)
        self._staged = staged
        if staged:
            self._emit_curtain()        # وإلا فعند اكتمال ظهور النافذة
            if self._logo3d and getattr(self.stage, "is_ready", False) \
                    and not getattr(self, "_logo_swapped", False):
                self._go3d()            # المجسّم جاهز: لا صورةَ تذوب قبله
            # الترحيب يتّضح وهو يصعد بعد أن يبدأ المشهد خروجه، ثم الحقول
            at = HERO_AT_3D if self._3d else HERO_AT
            QtCore.QTimer.singleShot(at, self._hero_in)
            QtCore.QTimer.singleShot(at + CARD_AFTER, self._card_in_now)
            return
        # المقطع: النافذة تظهر من الشفافية ومعها الترحيب والحقول ينزلقان
        # (تتابع 4.98 كما هو — بعد التجهيز لا أثناءه)
        self.hero.show()
        self._apply_hero(1.0)
        self._clear_effects()
        self._layout_scene()
        self._fade_in()
        self._intro.start()
        QtCore.QTimer.singleShot(CARD_DELAY, self._card_in_now)

    def _hero_in(self):
        """الترحيب يتّضح وهو يصعد — الشعار فالتحية فالعنوان فالدعوة."""
        if self._phase != "show":
            return
        self._hero_fading = True
        self._hero_k = 0.0
        self._apply_hero(0.0)
        self.hero.show()
        self._layout_scene()
        self._intro.start()

    def _intro_done(self):
        if getattr(self, "_hero_fading", False):
            self._hero_fading = False
            self._apply_hero(1.0)
            self._clear_effects()       # تعود اللافتات لورقة الأنماط
        self._layout_scene()

    def _card_in_now(self):
        """الحقول والزر تصعد — والكتابة ممكنةٌ من أول لحظة."""
        if self._phase != "show" or self.card is None:
            return
        self._card_shown = True
        self._card_k = 0.0
        self._apply_card(0.0)
        self.card.show()
        self._layout_scene()
        self._card_in.start()
        try:
            self.raise_()
            self.activateWindow()
            (self.password if self.username.text().strip()
             else self.username).setFocus()
        except Exception:
            pass

    # ─────────────────────────────── المشهد ثلاثي الأبعاد (5.3)
    @staticmethod
    def _product_logo():
        """شعار البرنامج (assets/logo_gold.png) — أو None إن غاب الملف."""
        try:
            from services import branding
            return branding.product_logo()
        except Exception:
            return None

    @staticmethod
    def _is_product_logo():
        """هل للبرنامج شعاره (فيُرسم مجسّماً في المشهد ثلاثي الأبعاد)؟"""
        p = GateWindow._product_logo()
        return bool(p and Path(str(p)).name == "logo_gold.png" and p.exists())

    @staticmethod
    def _blank_like(pix, width):
        """صورةٌ فارغة بمقاس الشعار المجسّم — تحفظ مكانه في الترتيب."""
        dpr = _screen_dpr()
        aspect = 1.0                     # الشعار مربّع (الخاتم والماسة)
        if pix is not None and not pix.isNull() and pix.width() > 0:
            aspect = pix.height() / float(pix.width())
        out = QtGui.QPixmap(int(width * dpr), int(round(width * aspect * dpr)))
        out.setDevicePixelRatio(dpr)
        out.fill(QtCore.Qt.transparent)
        return out

    def _go3d(self):
        """أول إطارٍ من المشهد الحيّ: صورة الشعار تذوب والمجسّم مكانها.

        البوابة ظاهرةٌ كاملةً من أول لحظة (5.3.2) — لا تنتظر المشهد.
        """
        if not self._logo3d or getattr(self, "_logo_swapped", False):
            self._maybe_begin_show()
            return
        self._logo_swapped = True
        blank = self._blank_like(self._logo_pix2d,
                                 _logo_w(LOGO_W_3D, 766))
        if self._phase in ("new", "boot") or not self.hero.isVisible():
            # 5.4: الترحيب لم يظهر بعد — المجسّم يستدير من العتمة في مكانه
            # فلا صورةَ تُرى ثم تذوب قبله
            self.logo._src_pix = None
            self.logo.setPixmap(blank)
            self._layout_scene()
            self._maybe_begin_show()
            return
        self.logo._src_pix = QtGui.QPixmap(self._logo_pix2d)
        fade = QtCore.QVariantAnimation(self)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        fade.setDuration(500)
        fade.setEasingCurve(QtCore.QEasingCurve.InOutSine)
        fade.valueChanged.connect(
            lambda v: self._fade_pixmap(self.logo, float(v)))

        def _done():
            self.logo._src_pix = None
            self.logo.setPixmap(blank)
        fade.finished.connect(_done)
        self._anims.append(fade)
        QtCore.QTimer.singleShot(120, fade.start)

    def _stage_failed(self, why):
        """تعذّر المشهد الحيّ: المقطع المصوَّر مكانه — والدخول كما هو."""
        self._swap_to_movie()
        self._maybe_begin_show()

    def _swap_to_movie(self):
        old = self.stage
        st = CinemaStage(self)
        st.side = getattr(old, "side", "right")
        st.setGeometry(self.rect())
        st.first_paint.connect(self._announce_painted)
        self.stage = st
        st.show()
        st.lower()
        try:
            old.hide()
            if hasattr(old, "dispose"):
                old.dispose()
            old.deleteLater()
        except Exception:
            pass
        self._3d = False
        if self._logo3d:
            self._logo3d = False
            self.logo._src_pix = None
            self.logo.setPixmap(self._logo_pix2d)
        self._layout_scene()
        if self.isVisible():
            st.intro = 0.0
            if self._phase in ("new", "boot"):
                st.hold()               # العرض لم يبدأ: عتمةٌ ساكنة حتى يبدأ
            else:
                st.start()

    def _fade_in(self):
        """البوابة تظهر من الشفافية مرةً واحدة — لا تنبثق دفعةً.

        تُعلن `revealed` عند اكتمالها، فتُغلق شاشة البدء فوق مشهدٍ
        داكنٍ مكتمل. والمنصّات التي لا تدعم شفافية النوافذ تُعلنها
        فوراً بلا انتظار.
        """
        if getattr(self, "_faded", False):
            return
        self._faded = True
        if self._3d:
            # المشهد الحيّ يخرج من العتمة بنفسه، والنوافذ الشفّافة لا
            # تأتمن عرض كرت الشاشة — فتظهر البوابة كاملةً في لحظتها
            QtCore.QTimer.singleShot(0, self._revealed)
            return
        try:
            anim = QtCore.QPropertyAnimation(self, b"windowOpacity", self)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setDuration(FADE_IN)
            anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
            anim.finished.connect(self._revealed)
            self._fade = anim
            anim.start()
        except Exception:
            self._revealed()

    def _revealed(self):
        try:
            self.setWindowOpacity(1.0)
            self.raise_()
            self.activateWindow()
        except Exception:
            pass
        self._revealed_done = True
        self.revealed.emit()
        if self._phase == "show":
            self._emit_curtain()

    def _emit_curtain(self):
        """بدأ العرض (5.4) — مرةً واحدة: تُرفع بطاقة بدء الـexe الآن.

        مع المشهد الحيّ: لحظة يبدأ خروجه من العتمة (الستارة سوداء تحتها).
        ومع المقطع: حين تكتمل النافذة ظاهرةً — فلا يُرى سطح المكتب بينهما.
        """
        if not getattr(self, "_curtain_sent", False):
            self._curtain_sent = True
            self.curtain.emit()

    def paintEvent(self, e):
        """أول رسمٍ حقيقي: تُعلن البوابة أنها صارت على الشاشة.

        شاشةُ بدء الـexe تُغلق على هذه الإشارة — لا على `show()`
        وحده. الفرق ثلاثُ عشرات من الثانية على ويندوز، وهي التي
        كانت تُرى: شعارٌ يختفي ثم سوادٌ ثم البوابة.
        """
        super().paintEvent(e)
        self._announce_painted()

    def _announce_painted(self):
        # المسرح يغطّي البوابة كلها (4.68) فيُرسم هو لا هي — فأول إطارٍ
        # منه أو منها يُعلن مرةً واحدة
        if not self._painted:
            self._painted = True
            try:
                self.painted.emit()
            except Exception:
                pass

    def _ensure_card(self):
        if self.card is None:
            self._build_card()
            self._layout_scene()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.stage.setGeometry(self.rect())
        self._build_overlay()
        self._layout_scene()
        if self._phase == "boot":
            self._place_boot()

    def _build_overlay(self):
        """حواف الشاشة: تعتيمٌ وإطارٌ ذهبي بأركانٍ مزخرفة — مرةً للمقاس."""
        if not getattr(self.stage, "uses_overlay", True):
            return              # المسرح السينمائي يعتّم حوافه بنفسه بلا إطار
        try:
            size = (self.width(), self.height())
            if getattr(self, "_overlay_size", None) == size:
                return
            self._overlay_size = size
            self.stage.overlay = screen_overlay(size[0], size[1],
                                                _screen_dpr())
            self.stage.update()
        except Exception:
            self.stage.overlay = None

    def _layout_scene(self):
        """يرتّب الترحيب واللوحة كتلةً واحدة في وسط الشاشة.

        قبل ظهور اللوحة يتوسّط الترحيبُ الشاشةَ وحده؛ وحين تظهر
        تنزاح الكتلة فيرتفع الترحيب وتأخذ اللوحة مكانها تحته —
        فالحركة انزياحُ مشهدٍ لا قفزةُ عنصرٍ جديد.
        """
        h = max(1, self.height())
        gap = 18
        self.hero.adjustSize()
        hero_h = self.hero.height()
        card_h = self.card.height() if self.card is not None else 0
        if self.card is not None:
            self.card.adjustSize()
            card_h = self.card.height()
        # نسبة ظهور اللوحة: 0 = الترحيب وحده، 1 = الكتلة كاملة
        k = getattr(self, "_card_k", 0.0)
        # الكتلة كاملةً مكانُها ثابت (4.98) — والانزلاق إزاحةٌ تتلاشى
        total = hero_h + gap + card_h
        top = (h - total) / 2.0 - h * 0.015
        cx = self._block_x()
        hk = getattr(self, "_hero_k", 1.0)
        self.hero.move(int(cx - self.hero.width() / 2),
                       int(max(0.0, top + (1.0 - hk) * SLIDE)))
        self.hero.raise_()
        if self.card is not None:
            cy = top + hero_h + gap + (1.0 - k) * SLIDE * 1.3
            self.card.move(int(cx - self.card.width() / 2),
                           int(max(0.0, cy)))
            self.card.raise_()
        self._place_scrim(k)
        self._sync_stage()

    def _place_scrim(self, k):
        """ظلٌّ داكن خلف الترحيب والخانات على الشاشة الضيّقة وحدها —
        هناك يمرّ الذهب تحت الخانات فلا تُقرأ."""
        s = getattr(self, "_scrim", None)
        w = self.width()
        on = (self.card is not None and k > 0
              and (w < 1100 or w < self.height()))
        if not on:
            if s is not None:
                s.hide()
            return
        if s is None:
            s = self._scrim = QtWidgets.QFrame(self)
            s.setObjectName("gateScrim")
            s.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            s.setStyleSheet("#gateScrim{background:rgba(%s);"
                            "border-radius:22px;}" % (
                                "255,255,255,220" if self.light
                                else "8,6,3,200"))
        r = self.hero.geometry().united(self.card.geometry())
        s.setGeometry(r.adjusted(-14, -10, 14, 10).intersected(self.rect()))
        s.show()
        s.stackUnder(self.hero)

    def _block_x(self):
        """مركز الترحيب واللوحة أفقياً: **جانب الشاشة الأيمن** دائماً.

        على اليمين يبقى الذهب في يسار المشهد ظاهراً كاملاً واللوحة فوق
        فضاءٍ داكن هادئ — فلا يتزاحمان. والكتلة ملاصقةٌ لليمين بهامشٍ
        نسبيّ (MARGIN_X) لا تقترب منه من الحافة، ولا تعبر منتصف
        الشاشة إلى يسارها مهما ضاقت.
        """
        w = max(1, self.width())
        if getattr(self.stage, "side", None) != "right":
            self.stage.side = "right"
            self.stage.update()
        half = max(self.hero.width(),
                   self.card.width() if self.card is not None else 0) / 2.0
        if w < self.height():
            return w / 2.0              # لوحيٌّ يُمسك طولياً: الوسط (5.12.97)
        margin = max(40.0, w * MARGIN_X)
        return max(w / 2.0, min(w - half - margin, w * BLOCK_X))

    def _sync_stage(self):
        """يُخبر المسرحَ بموضع الشعار واللوحة: أشعّته خلف الشعار،
        وهالتُه حول اللوحة — مرسومةً تحتها لا مؤثّراً فوق حقولها."""
        try:
            if self._logo3d:
                # الشعار المجسّم مكان صورته بالضبط — يتبع انزلاق الترحيب
                pm = self.logo.pixmap()
                if pm is not None and not pm.isNull():
                    dpr = pm.devicePixelRatio() or 1.0
                    w, h = pm.width() / dpr, pm.height() / dpr
                    c = self.logo.mapTo(self, self.logo.rect().center())
                    self.stage.set_logo_rect(QtCore.QRectF(
                        c.x() - w / 2.0, c.y() - h / 2.0, w, h))
            if self.hero.isVisible():
                c = self.logo.mapTo(self, self.logo.rect().center())
                self.stage.logo_center = QtCore.QPointF(c)
            card = self.card
            if card is not None and card.isVisible():
                # هالة المسرح حول الإطار نفسه لا حول هامش الظلّ — وإلا
                # وقع حدّها الداخلي على حافة الودجت فيُرى مستطيلاً حادّاً
                m = float(getattr(card, "MARGIN", 0))
                self.stage.card_rect = QtCore.QRectF(
                    card.geometry()).adjusted(m, m, -m, -m)
                self.stage.card_k = float(getattr(self, "_card_k", 0.0))
            else:
                self.stage.card_k = 0.0
        except Exception:
            pass

    def _on_intro(self, v):
        """الترحيب ينزلق صاعداً إلى مكانه — ومع المشهد الحيّ يتّضح معه."""
        self._hero_k = float(v)
        if getattr(self, "_hero_fading", False):
            self._apply_hero(float(v))  # يرتّب المشهد بعد التلوين
        else:
            self._layout_scene()

    def _ink(self, name):
        """حبر الترحيب والتحيّة: ذهبيٌّ على الليل، وغامقٌ على العاجي."""
        dark, light = {"hello": ("#C9A227", "#6B4E08"),
                       "title": ("#F6E7B6", "#1C1405"),
                       "ask": ("#E8D9A8", "#33270C"),
                       "sub": ("#CDBB8A", "#453611")}[name]
        return light if self.light else dark

    def _apply_hero(self, v):
        """ظهور الترحيب: الشعار أولاً، فالتحية، فالعنوان، فالدعوة.

        **التدرّج بالألوان لا بمؤثّر الشفافية**: مؤثّر Qt يرسم
        العنصر في صورةٍ وسيطة ويُبقيها مخبّأة، فإن تغيّر حجمه بعد
        تركيبه ظهر النصّ مشوّهاً. تلوينُ النصّ بشفافيةٍ متدرّجة
        يُعطي الأثر نفسه بلا صورةٍ وسيطة.
        """
        def seg(a, b):
            return max(0.0, min(1.0, (v - a) / max(1e-6, b - a)))

        self._fade_pixmap(self.logo, seg(0.00, 0.45),
                          zoom=0.82 + 0.18 * (1 - (1 - seg(0.0, 0.5)) ** 3))
        self._fade_text(self.hello, self._ink("hello"), seg(0.18, 0.58))
        self._fade_text(self.welcome, self._ink("title"), seg(0.28, 0.78))
        self._fade_text(self.ask, self._ink("ask"), seg(0.55, 1.00))
        self._layout_scene()
        self.stage.update()

    def _apply_card(self, v):
        """حقول الدخول تنزلق صاعدةً تحت الترحيب — بلا مؤثّر شفافية (كان
        يرسم الحقول صورةً في كل إطار فيتقطّع الصعود)."""
        self._card_k = max(0.0, min(1.0, float(v)))
        if (self._3d or getattr(self, "_staged", False)) \
                and self.card is not None and self._card_k < 1.0:
            # مع المشهد الحيّ: الحقول والزر تتّضح وهي تصعد (مؤثّرٌ مؤقّت
            # يُرفع عند الاستقرار في `_card_done`)
            self._set_opacity(self.card, min(1.0, self._card_k * 1.25))
        self._layout_scene()

    def _card_done(self):
        """يُرفع مؤثّر الشفافية بعد استقرار اللوحة."""
        self._card_k = 1.0
        if self.card is not None:
            try:
                self.card.setGraphicsEffect(None)
            except Exception:
                pass
            # النافذة نشطةٌ فعلاً قبل أن تُطلب الكتابة: بعد شاشة البدء قد
            # يبقى الإدخالُ عند نافذةٍ أخرى، فتضيع النقرة الأولى في
            # «تنشيط» البوابة — وهي «النقر مرتين» الذي شُكي منه.
            self.raise_()
            self.activateWindow()
            self.username.setFocus()
            if self.username.text().strip():
                self.password.setFocus()
        self._layout_scene()

    @staticmethod
    def _fade_text(label, color, value):
        """يُظهر نصّاً بتلوينه — لا بمؤثّرٍ يُخبّئ رسمه.

        اللون يُكتب في نمطٍ سطري لا في اللوحة (`palette`): ورقة
        الأنماط تحمل لوناً صريحاً لهذه اللافتة، والنمط يغلب اللوحة
        دائماً — فتغييرُ اللوحة وحدها لا يُرى. ويُمحى النمط السطري
        عند اكتمال الظهور فتعود اللافتة لورقة الأنماط.
        """
        c = QtGui.QColor(color)
        v = max(0.0, min(1.0, float(value)))
        label.setStyleSheet(
            f"color: rgba({c.red()}, {c.green()}, {c.blue()}, {_nf.f2(v, sep=False)});")
        pal = label.palette()
        c2 = QtGui.QColor(c)
        c2.setAlphaF(v)
        pal.setColor(QtGui.QPalette.WindowText, c2)
        label.setPalette(pal)
        label.update()

    @staticmethod
    def _fade_pixmap(label, value, zoom=1.0):
        """الشعار يظهر متدرّجاً ويكبر قليلاً إلى مقاسه — لا يُلقى دفعةً.

        الصورة بمقاسها الكامل دائماً (فلا يتحرّك ما حولها)، والرسم
        داخلها يكبر من ٨٢٪ إلى تمامه وهو يتّضح.
        """
        src = getattr(label, "_src_pix", None)
        if src is None:
            src = label.pixmap()
            if src is None:
                return
            label._src_pix = QtGui.QPixmap(src)
            src = label._src_pix
        v = max(0.0, min(1.0, float(value)))
        z = max(0.5, min(1.0, float(zoom)))
        if v >= 0.999 and z >= 0.999:
            label.setPixmap(src)
            return
        out = QtGui.QPixmap(src.size())
        dpr = src.devicePixelRatio()
        out.setDevicePixelRatio(dpr)
        out.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(out)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        p.setOpacity(v)
        w, h = src.width() / dpr, src.height() / dpr
        p.drawPixmap(QtCore.QRectF(w * (1 - z) / 2, h * (1 - z) / 2,
                                   w * z, h * z),
                     src, QtCore.QRectF(src.rect()))
        p.end()
        label.setPixmap(out)

    def _clear_effects(self):
        for w in (self.hello, self.welcome, self.ask):
            try:
                w.setStyleSheet("")      # تعود لورقة الأنماط
            except Exception:
                pass
        self._layout_scene()

    @staticmethod
    def _set_opacity(widget, value):
        eff = widget.graphicsEffect()
        if not isinstance(eff, QtWidgets.QGraphicsOpacityEffect):
            eff = QtWidgets.QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(eff)
        eff.setOpacity(max(0.0, min(1.0, float(value))))

    # ─────────────────────────────── التجهيز قبل الدخول
    def set_state(self, msg):
        """سطر الحالة — يُرسم بلا `processEvents`.

        الخطوات صارت تُنفَّذ خطوةً في كل نبضة، فالأحداث تُعالَج
        بينها من تلقاء نفسها. ونداءُ `processEvents` داخل نداءِ
        مؤقّتٍ يفتح باب إعادة دخولٍ لا داعي له.
        """
        msg = str(msg or "")
        self._pending_state = msg
        if self._phase == "boot" and msg:
            try:
                self.boot.setText(msg)      # سطر الستارة يتقدّم مع الخطوات
            except Exception:
                pass
        if self.card is None:
            return          # اللوحة لم تُبنَ بعد — يُحفظ ليظهر معها
        self.state.setText(msg)
        try:
            self.state.repaint()
        except Exception:
            pass

    def prepare(self, steps):
        """يُجدول خطوات التجهيز — خطوةً في كل نبضة، لا حلقةً خانقة.

        **العلة التي كانت**: الخطوات كانت تُنفَّذ في حلقةٍ واحدة مع
        `processEvents` بينها. والحلقة تحتكر خيط الواجهة، فتُبتر
        حركةُ الظهور وتصل البطاقة إلى مكانها قبل أن تُرى وهي
        تتحرّك — فيبدو الفتح قفزةً لا مشهداً.

        الآن تُوضع الخطوات في طابور، وتُنفَّذ **واحدةً في كل نبضة**
        عبر مؤقّت: بين كل خطوتين تعود الأحداث فتُرسم الموجة والغبار
        ويُقرأ سطرُ الحالة. والنتيجة نفسها، والمشهد سليم.
        """
        self._queue = list(steps or [])
        self._failed = []
        self._ready = False
        self._steps_given = True
        if self.card is not None:
            self.btn.setEnabled(False)
        # 5.4: البوابة ظاهرة (الستارة الساكنة) — يبدأ الطابور فوراً؛ وإلا
        # يبدأ مع ظهورها
        if self.isVisible():
            self._start_prepare()
        return None

    def _start_prepare(self):
        if getattr(self, "_prep_running", False):
            return
        if not self._queue:
            # الستارة لا ترفع نفسها قبل أن تصل خطوات التجهيز (5.4) — تصل من
            # `main` بعد العرض بلحظة
            if self._steps_given or self._phase != "boot":
                self._finish_prepare()
            return
        self._prep_running = True
        QtCore.QTimer.singleShot(0, self._next_step)

    def _next_step(self):
        if not self._queue:
            self._prep_running = False
            self._finish_prepare()
            return
        label, fn = self._queue.pop(0)
        self._prep_msg = label
        self.set_state(label)
        try:
            fn()
        except Exception as e:                   # noqa: BLE001
            self._failed.append(f"{label}: {e}")
        QtCore.QTimer.singleShot(0, self._next_step)

    def _finish_prepare(self):
        """ينهي التجهيز — بلا أن يمسح كلاماً ليس كلامَه.

        التجهيز قد ينتهي بعد أن يكون المستخدم قد ضغط «دخول» (فالقاعدة
        جاهزةٌ أصلاً والخطوات سريعة). فلو مسح السطر على عواهنه لمحا
        رسالة خطأٍ أو ترحيبٍ كُتبت بعده — ولا شيء أسوأ من رسالةٍ
        تومض ثم تختفي بلا سبب.
        """
        self._ready = True
        # 5.4: فرغ الخيط — يبدأ العرض (بعد أن يكتمل ما بعد هذا السطر)
        QtCore.QTimer.singleShot(0, self._maybe_begin_show)
        # 5.11.9: بعد التحديث يفتح النظام مباشرةً لصاحبه (تذكرةٌ لمرةٍ واحدة)
        if not self._busy and not self.user and self._resume_after_update():
            return True
        if self.card is None:
            # اللوحة تُبنى لاحقاً وتُولد بزرٍّ صالح — لا شيء يُلمس
            if self._failed:
                self.set_state("تنبيه أثناء التجهيز — " + self._failed[0])
            self._after_restore()
            return not self._failed
        if not self._busy:
            self.btn.setEnabled(True)
        cur = self.state.text()
        mine = cur == getattr(self, "_prep_msg", None)
        if self._failed:
            self.set_state("تنبيه أثناء التجهيز — " + self._failed[0])
        elif mine or not cur:
            self.set_state("")
        self._after_restore()
        if self._busy or self.user:
            return          # الدخول جارٍ — لا يُسرق منه التركيز
        self.username.setFocus()
        if self.username.text().strip():
            self.password.setFocus()
        cb = getattr(self, "on_ready", None)
        if callable(cb):
            cb(not self._failed)
        return not self._failed

    # ─────────────────────────────── الاستعادة من فلاشة (5.12.87)
    def _after_restore(self):
        """ما بعد التجهيز: نتيجة استعادةٍ رُكّبت الآن، ثم هل على فلاشةٍ
        موصولة عملٌ ليس على هذا الجهاز؟"""
        try:
            from services import usb_restore
            res = usb_restore.take_result()
        except Exception:
            return
        if res:
            self.set_state(usb_restore.result_text(res))
            if res.get("ok"):
                return
        self._look_for_flash()

    def _look_for_flash(self):
        """في خيطٍ جانبي كل بضع ثوانٍ ما دامت شاشة الدخول ظاهرة: توصيل
        الفلاشة وحده يُضيء الزر — بلا نافذةٍ تقفز."""
        if self._offer_on or self.user:
            return
        self._offer_on = True
        w = self._offer_worker = _LoginWorker(self)
        w.done.connect(self._offered)

        def _run():
            try:
                from services import usb_restore
                got = usb_restore.offer()
            except Exception:
                got = None
            try:
                w.done.emit(got or {})
            except RuntimeError:
                pass                            # أُغلقت البوابة
        threading.Thread(target=_run, daemon=True,
                         name="GateFlash").start()

    def _offered(self, got):
        self._offer_on = False
        if self.user or getattr(self, "_handed_off", False):
            return
        self._offer = got or None
        if self.card is not None:
            text = RESTORE_TEXT
            if got:
                text = (f"♻ على الفلاشة {got['drive']} عملٌ أحدث — استعده"
                        if got.get("why") == "newer" else
                        "♻ استعد بياناتك من نسخة رابط المدير"
                        if got.get("kind") == "file"
                        else f"♻ استعد بياناتك من الفلاشة {got['drive']}")
            hot = "yes" if got else "no"
            if self.restore_btn.text() != text \
                    or self.restore_btn.property("hot") != hot:
                self.restore_btn.setText(text)
                self.restore_btn.setProperty("hot", hot)
                self.restore_btn.style().unpolish(self.restore_btn)
                self.restore_btn.style().polish(self.restore_btn)
        QtCore.QTimer.singleShot(OFFER_EVERY, self._look_again)

    def _look_again(self):
        if self.isVisible() and not self.user:
            self._look_for_flash()

    def open_restore(self):
        if self._busy or self.user or not self._ready:
            return None
        from ui import usb_restore_dialog as urd
        return urd.open_dialog(
            self, relaunch=urd.gate_relaunch,
            prefer=(self._offer or {}).get("root"))

    def open_cloud(self):
        """رابط السحابة ومفتاحها العام من شاشة الدخول (5.12.126)."""
        if self._busy or self.user:
            return False
        from ui import cloud_settings_dialog as csd
        if not csd.edit(self):
            return False
        self.cloud_btn.hide()
        self.set_state("حُفظت إعدادات السحابة — ادخل الآن")
        self.password.setFocus()
        return True

    def _on_ripple(self, v):
        self.stage.ripple = float(v)
        self.stage.update()

    # ─────────────────────────────── الدخول
    def try_login(self):
        """يبدأ الدخول **في خيطٍ خلفي** — والمشهد حيٌّ والزرّ يردّ فوراً.

        الفراغ يُرفض في مكانه بلا خيط. وما بعده (السحابة · التجزئة ·
        تجهيز القاعدة) يجري خلف المشهد، وتصل نتيجته إلى `_login_ok` أو
        `_login_failed` على خيط الواجهة. والنقرة الثانية أثناء ذلك لا
        تبدأ دخولاً ثانياً (`_busy`).
        """
        if self._busy or self.card is None:
            return
        user = self.username.text().strip()
        pwd = self.password.text()
        if not user:
            self._reject_shake("أدخل اسم المستخدم")
            self.username.setFocus()
            return
        if not pwd:
            self._reject_shake("أدخل كلمة المرور")
            return
        self._busy = True
        try:
            from services import crash_guard, perf_report
            crash_guard.trace(perf_report.LOGIN_CLICK)
        except Exception:
            pass
        self.btn.setEnabled(False)
        self.busy_line.run(True)
        self._btn_text = self.btn.text()
        self.btn.setText("جارٍ الدخول…")
        for w in (self.username, self.password, self.remember):
            w.setEnabled(False)
        self.set_state("جارٍ التحقق…")
        worker = _LoginWorker(self)
        worker.progress.connect(self.set_state)
        worker.restored.connect(lambda r: self.set_state(
            "استُرجعت بياناتك من النسخة السحابية"
            + (f" — آخر نسخة {r.get('when', '')}"
               if isinstance(r, dict) and r.get("when") else "")))
        worker.done.connect(self._login_ok)
        worker.failed.connect(self._login_failed)
        self._worker = worker

        def _run():
            try:
                session = login_flow.sign_in(
                    user, pwd, on_progress=worker.progress.emit,
                    on_restored=worker.restored.emit)
            except Exception as e:               # noqa: BLE001
                worker.failed.emit(str(e) or "تعذّر الدخول")
                return
            worker.done.emit(session)

        threading.Thread(target=_run, daemon=True,
                         name="GateSignIn").start()

    def _resume_after_update(self):
        """تذكرة «افتح بعد التحديث» صالحة ⇒ يُفتح النظام بلا شاشة دخول."""
        try:
            sess = login_flow.take_resume()
        except Exception:
            sess = None
        if not sess:
            return False
        self._busy = True
        self._resumed = True
        if self.card is not None:
            try:
                self.btn.setEnabled(False)
                for w in (self.username, self.password, self.remember):
                    w.setEnabled(False)
            except Exception:
                pass
        self.set_state("✔ تم التحديث — جارٍ فتح النظام…")
        worker = _LoginWorker(self)
        worker.progress.connect(self.set_state)
        worker.done.connect(self._login_ok)
        worker.failed.connect(self._resume_failed)
        self._worker = worker

        def _run():
            try:
                session = login_flow.resume(sess,
                                            on_progress=worker.progress.emit)
            except Exception as e:               # noqa: BLE001
                worker.failed.emit(str(e) or "تعذّر الفتح")
                return
            worker.done.emit(session)

        threading.Thread(target=_run, daemon=True,
                         name="GateResume").start()
        return True

    def _resume_failed(self, msg):
        """تعذّر الفتح المباشر: شاشة الدخول كالعادة — بلا خسارة شيء."""
        self._busy = False
        self._resumed = False
        if self.card is not None:
            self._unlock_card()
        self.set_state("سجّل الدخول للمتابعة")

    def showFullScreen(self):
        """5.11.9: ملء الشاشة بلا «ملء الشاشة الحصري» على ويندوز.

        مشهد البوابة يرسمه محرّك المتصفّح بالبطاقة الرسومية؛ وفي ملء الشاشة
        الحقيقي يُبدّل ويندوز وضع العرض حين تظهر نافذة النظام فوقه — فتسودّ
        الشاشة لحظةً ويبدو البرنامج «خرج ثم دخل». نافذةٌ بلا إطار تغطّي
        الشاشة وتزيد عليها نقطةً واحدة تبدو هي نفسها ولا تُدخل ذلك الوضع."""
        if not sys.platform.startswith("win"):
            return super().showFullScreen()
        try:
            scr = self.screen() if hasattr(self, "screen") else None
            scr = scr or QtWidgets.QApplication.primaryScreen()
            g = scr.geometry()
            self.setWindowFlags(self.windowFlags()
                                | QtCore.Qt.FramelessWindowHint)
            self.setGeometry(g.adjusted(0, 0, 0, 1))
            self.show()
            # 5.12.116: ويندوز كان يعطيها مقاس نافذةٍ بإطار (1904×953 على
            # شاشة 1920×1080) وتبقى كذلك — يُصحَّح قبل أول رسمٍ لها
            self._cover()
            self.raise_()
            self.activateWindow()
            for ms in (60, 400, 1200):
                QtCore.QTimer.singleShot(ms, self._cover)
        except Exception:
            super().showFullScreen()

    def _cover(self):
        """بعد الفتح (5.12.116): البوابة تغطّي الشاشة كلها — وإن طلعت أصغر
        (تغيّرت الدقة أو تأخّر ويندوز) تُعاد إلى مقاس الشاشة الآن."""
        try:
            from ui.widgets import fill_screen
            if self.isVisible() and not self.isMinimized() \
                    and not fill_screen.fills(self, whole=True):
                self.setGeometry(fill_screen.area(self, whole=True)
                                 .adjusted(0, 0, 0, 1))
        except Exception:
            pass

    def _unlock_card(self):
        try:
            self.busy_line.run(False)
        except Exception:
            pass
        for w in (self.username, self.password, self.remember):
            w.setEnabled(True)
        self.btn.setText(getattr(self, "_btn_text", "دخول"))
        self.btn.setEnabled(True)

    def _login_failed(self, msg):
        self._busy = False
        self._unlock_card()
        try:
            from services import cloud_auth
            self.cloud_btn.setVisible(not cloud_auth.has_settings())
        except Exception:
            pass
        self._reject_shake(str(msg))

    def _login_ok(self, session):
        resumed = getattr(self, "_resumed", False) or self.card is None
        if not resumed:
            login_flow.save_last_user(
                self.username.text() if self.remember.isChecked() else "")
        self.user = session
        name = (session.get("full_name") or session.get("username")
                or (self.username.text().strip() if self.card is not None
                    else ""))
        self._name = name
        self.set_state(f"أهلاً {name} — جارٍ فتح النظام…")
        if self.card is not None:
            self.card.setEnabled(False)

        # ══ لا `accept()` هنا ══
        # `QDialog.accept` يُخفي النافذة في اللحظة نفسها. والبوابة
        # ملءُ الشاشة، فإخفاؤها يكشف سطحَ المكتب بينما يُبنى النظام
        # خلفها — فيرى صاحبُه البرنامجَ **يُغلق ثم يُفتح**، وهو عكس
        # ما وُضعت له البوابة. لذلك تبقى ظاهرةً ويُبلَّغ من ينتظرها
        # (`on_signed_in`)، وهو الذي يبني النظام ثم يطلب التسليم.
        cb = getattr(self, "on_signed_in", None)
        if callable(cb):
            QtCore.QTimer.singleShot(0, lambda: cb(session))
            return
        self.accept()      # مسارٌ احتياطي لمن يستعملها بـ`exec_`

    def fail(self, msg):
        """عطلٌ بعد الدخول: يُقال على البوابة وتُعاد المحاولة منها.

        البديل أن يُغلق كل شيء صامتاً فلا يعرف صاحبُ النظام ما جرى —
        والبوابة أقرب مكانٍ يقرأ فيه الخبر.
        """
        self._busy = False
        self._restore_scene()
        if self.card is not None:
            self.card.setEnabled(True)
            self._unlock_card()
        self._reject_shake(str(msg))

    def _restore_scene(self):
        """بعد دخولٍ لم يُفتح بعده النظام: يعود المشهد كما كان."""
        self._handed_off = False
        try:
            self._exit.stop()
        except Exception:
            pass
        self._after_exit = None
        if self._phase in ("leave", "done"):
            self._phase = "show"
        if getattr(self.stage, "disposed", False):
            self._swap_to_movie()       # أُطلق المشهد الحيّ بعد الخروج
        if hasattr(self.stage, "set_settle"):
            self.stage.set_settle(0.0)
        if hasattr(self.stage, "set_exit"):
            self.stage.set_exit(0.0)
        else:
            self.stage.exit = 0.0
        self.farewell.hide()
        self.farewell_sub.hide()
        self._clear_effects()           # الترحيب بألوانه كما كان
        self.hero.show()
        if self.card is not None:
            try:
                self.card.setGraphicsEffect(None)
            except Exception:
                pass
            self.card.show()
        self._layout_scene()
        self.stage.start()
        self.stage.update()

    def _reject_shake(self, msg):
        """خطأٌ يُقال في مكانه لا في نافذةٍ تقطع المشهد.

        رسالةٌ حمراء تحت الحقول وهزّةٌ خفيفة للبطاقة: الإشارة تصل في
        أقل من ثانية، ولا تُغلق مربعَ حوارٍ لتعيد المحاولة.
        """
        self.set_state(str(msg or "تعذّر الدخول"))
        if self.card is None:
            return          # لم تُبنَ اللوحة بعد — الرسالة محفوظة
        self.state.setStyleSheet("color:#A11313;" if self.light
                                 else "color:#F0A0A0;")
        QtCore.QTimer.singleShot(
            4000, lambda: self.state.setStyleSheet(""))
        self.password.selectAll()
        self.password.setFocus()
        if not animations_on():
            return
        base = self.card.pos()
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(380)
        import math

        def _move(v):
            dx = int(9 * math.sin(float(v) * math.pi * 6)
                     * (1.0 - float(v)))
            self.card.move(base.x() + dx, base.y())

        anim.valueChanged.connect(_move)
        anim.finished.connect(lambda: self.card.move(base))
        self._anims.append(anim)
        anim.start()

    # ─────────────────────────────── التسليم للنظام
    def hand_off(self, on_done):
        """الدخول (5.4): التحيّة مكان الحقول، والمشهد يهدأ حتى يسكن.

        كان المشهد يعتم حتى السواد ويُطفأ ثم يُبنى النظام ثم يظهر — فيرى
        صاحبه البرنامج «يخرج كاملاً ثم يدخل». الآن لا سواد: الحقول والترحيب
        تخفت والتحيّة تتّضح في مكانها، والكاميرا والغبار يتباطآن حتى يسكنا
        والضوء ينخفض قليلاً. وعلى هذا المشهد الساكن بطبعه يُبنى النظام (فلا
        يُرى توقّف)، ثم يتّضح النظام فوقه وتُغلق البوابة من تحته (`main`).

        `on_done()` يُنادى مرةً واحدة عند السكون — ويُنادى ولو كانت الحركة
        مُطفأة، فلا يعتمد فتحُ النظام على زينة.
        """
        self._after_exit = on_done
        self._phase = "leave"
        try:
            self.busy_line.run(False)
        except Exception:
            pass
        if not animations_on():
            self._exit_done()
            return
        name = getattr(self, "_name", "")
        self.farewell.setText(f"أهلاً {name}" if name else "أهلاً بك")
        self._place_farewell()
        self._fade_text(self.farewell, self._ink("title"), 0.0)
        self._fade_text(self.farewell_sub, self._ink("sub"), 0.0)
        self.farewell.show()
        self.farewell_sub.show()
        self.farewell.raise_()
        self.farewell_sub.raise_()
        self._leave_poster = getattr(self.stage, "mode", "movie") == "poster" \
            and not self._3d
        self._exit.start()

    def _place_farewell(self):
        """التحيّة في موضع العنوان نفسه — تحلّ محلّه لا تقفز إلى الوسط."""
        self.farewell.adjustSize()
        self.farewell.resize(max(420, self.farewell.width() + 60),
                             self.farewell.height() + 16)
        try:
            c = self.welcome.mapTo(self, self.welcome.rect().center())
            cy = float(c.y())
        except Exception:
            cy = self.height() * 0.44
        cx = self._block_x()
        self.farewell.move(int(cx - self.farewell.width() / 2),
                           int(cy - self.farewell.height() / 2))
        self.farewell_sub.adjustSize()
        self.farewell_sub.resize(max(360, self.farewell_sub.width() + 40),
                                 self.farewell_sub.height() + 8)
        self.farewell_sub.move(
            int(cx - self.farewell_sub.width() / 2),
            self.farewell.y() + self.farewell.height() + 6)

    def _on_leave(self, v):
        v = float(v)

        def seg(a, b):
            return max(0.0, min(1.0, (v - a) / max(1e-6, b - a)))

        def smooth(x):
            return x * x * (3.0 - 2.0 * x)

        gone = smooth(seg(0.0, 0.42))           # الحقول والترحيب يخفتان
        if self.card is not None:
            self._set_opacity(self.card, 1.0 - gone)
        for lbl, col in ((self.hello, self._ink("hello")),
                         (self.welcome, self._ink("title")),
                         (self.ask, self._ink("ask"))):
            self._fade_text(lbl, col, 1.0 - gone)
        # التحيّة تتّضح مكان العنوان، وسطرها بعدها بلحظة
        self._fade_text(self.farewell, self._ink("title"),
                        smooth(seg(0.38, 0.86)))
        self._fade_text(self.farewell_sub, self._ink("sub"),
                        smooth(seg(0.55, 1.0)))
        if self.card is not None and gone >= 0.999 and self.card.isVisible():
            self.card.hide()
        if getattr(self, "_leave_poster", False):
            return                  # صورةٌ ساكنة أصلاً: لا تعتيمَ يُعاد تحجيمه
        calm = smooth(v)
        if hasattr(self.stage, "set_settle"):
            self.stage.set_settle(calm)     # الزمن يتباطأ حتى يسكن
        if hasattr(self.stage, "set_exit"):
            self.stage.set_exit(SETTLE_DIM * calm)
        else:
            self.stage.exit = SETTLE_DIM * calm
        self.stage.update()

    def _exit_done(self):
        fn = getattr(self, "_after_exit", None)
        self._after_exit = None
        # التسليم اكتمل: الإغلاق صار مسموحاً (5.3.3). منعُ `reject` أثناء
        # الدخول كان يمنع `close()` أيضاً — فـQDialog يُغلق عبر `reject`
        # — فتبقى البوابة سوداء بتحيّتها خلف النظام ولا تختفي
        self._handed_off = True
        self._phase = "done"
        # 5.4: المشهد ساكنٌ أصلاً — يُوقف رسمه ويبقى إطاره الهادئ ظاهراً
        # تحت النظام وهو يتّضح؛ ويُطلق كرت الشاشة مع إغلاق البوابة
        try:
            if hasattr(self.stage, "set_settle"):
                self.stage.set_settle(1.0)
            self.stage.stop()
        except Exception:
            pass
        if callable(fn):
            fn()

    # ─────────────────────────────── إغلاقٌ آمن
    def keyPressEvent(self, e):
        if self._busy or self.user:
            # الدخول جارٍ أو النظام يُفتح: لا مفتاحَ يُغلق أو يعيد شيئاً
            e.accept()
            return
        if e.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            # Enter على البوابة لا يصل إلى زرٍّ غير «دخول» أبداً
            if self.card is not None and self.card.isVisible() \
                    and self.btn.isEnabled():
                self.try_login()
            e.accept()
            return
        if e.key() == QtCore.Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(e)

    def reject(self):
        """الإغلاق لا يقع أثناء الدخول أو فتح النظام — مهما ضُغط.

        إلا بعد التسليم (`_handed_off`): حينها يُغلقها من فتح النظام
        (`gate.close()` يمرّ بـ`reject` في QDialog)."""
        if (self._busy or self.user) and not getattr(self, "_handed_off",
                                                     False):
            return
        super().reject()

    def finish(self):
        """إغلاقٌ نهائي بعد ظهور النظام — لا يمنعه شيء."""
        self._handed_off = True
        self.close()

    def closeEvent(self, e):
        self.stage.stop()
        if hasattr(self.stage, "dispose"):
            self.stage.dispose()
        try:
            self.welcome.stop()
        except Exception:
            pass
        super().closeEvent(e)
