رسوم الأشرطة الفنية (5.12.145) — سبائك 18/21/22/24، والنقد، وطقم البيع والشراء.
لا يحتاجها البرنامج ولا أجهزة العملاء: هذه مصادر رسمها فقط، والناتج جاهزٌ في
`assets/art/*.webp`. لإعادة رسمها يلزم Blender 4.2 (`pip install bpy==4.2`):

    python gold.py 21 gold21.png 128     # العيار · الملف · الدقّة
    python cash.py cash.png 128
    python jewel.py sale sale.png 128    # sale أو buy

ثم تُحفظ WebP (جودة 88) في `assets/art`.

مجسّمات أسماء الشاشات (5.12.146) — 45 مجسّماً في `assets/art/screens`:

    python screens.py <مجلد> 96            # كلها
    python screens.py <مجلد> 96 vault bank # بعضها

(WebP جودة 90). أي شاشةٍ جديدة: دالة `s_<اسم>` هنا، واسمها في `SCREENS` من
`ui/widgets/title_plaque.py` — و`tools/check_title_plaque.py` يطلبها.

شاشة الدخول البيضاء (5.12.149) — `assets/gate/gold_light.jpg`:

    python gate.py <مجلد>/gate.png 96                     # بـBlender، 1920×1080
    python3 pack_gate.py <مجلد>/gate.png ../../assets/gate/gold_light.jpg
    python rule.py <مجلد>/rule.png 48                     # زخرفة الفاصل
    python3 pack_gate.py rule <مجلد>/rule.png ../../assets/gate/gold_rule.webp

وخيوطها المتحركة ليست صورةً: `ui/widgets/gold_threads.py` يرسمها حيّة.

(`pack_gate.py` ببايثون النظام: يلزمه numpy وPillow لا Blender.)

الألوان نفسها ليست صوراً: «فنية» لوحةُ ألوانٍ فاتحة في `ui/theme.py` (`CLEAR`)
وقواعد `ui/widgets/art_look.py` — بلا إطاراتٍ ولا أركانٍ ولا رخام.
