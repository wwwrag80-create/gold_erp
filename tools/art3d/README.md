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

زخرفة الأركان والرخام (5.12.147) — `assets/art/frame`:

    python frame.py orn <مجلد>/orn.png 96 48     # زخرفة الأركان الأربعة
    python3 stone.py dark <مجلد>/stone.png       # وlight → marble.png
    python3 pack_frame.py <مجلد>                 # يقصّ ويضبط السطوع ويحفظ

(`stone.py` و`pack_frame.py` ببايثون النظام: يلزمهما numpy وPillow لا Blender.)
`frame.py` يرسم أيضاً إطارين كاملين (`bead` بحبّات و`thin` سادة) — رآهما صاحب
النظام واختار الأركان وحدها، فلا يستعملهما البرنامج.

البرواز والجداول (5.12.148) — `assets/art/frame/{mould,rod,crest}.webp`:

    python frame.py mould <مجلد>/mould.png 32 48   # برواز النافذة والجداول
    python frame.py parts <مجلد>/parts.png 32 64   # قضيب الأعمدة وتاج النافذة
    python3 pack_frame.py <مجلد>                   # يقصّها ويحفظها مع ما سبق

يستعملها `ui/widgets/art_frame.py`: البرواز صورةٌ مربّعة 12 وحدة (الوحدة = عرض
البرواز) يُقصّ ركنها 4.5 وحدة؛ والقضيب تاجٌ وساقٌ وحجرٌ وقاعدة.
