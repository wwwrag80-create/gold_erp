رسوم الأشرطة الفنية (5.12.145) — سبائك 18/21/22/24، والنقد، وطقم البيع والشراء.
لا يحتاجها البرنامج ولا أجهزة العملاء: هذه مصادر رسمها فقط، والناتج جاهزٌ في
`assets/art/*.webp`. لإعادة رسمها يلزم Blender 4.2 (`pip install bpy==4.2`):

    python gold.py 21 gold21.png 128     # العيار · الملف · الدقّة
    python cash.py cash.png 128
    python jewel.py sale sale.png 128    # sale أو buy

ثم تُحفظ WebP (جودة 88) في `assets/art`.
