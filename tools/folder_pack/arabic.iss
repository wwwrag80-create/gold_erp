; لغة ملفّي التثبيت (setup.iss · online.iss) — العربية من اليمين
[Languages]
Name: "ar"; MessagesFile: "compiler:Default.isl"

[LangOptions]
LanguageName=العربية
LanguageID=$0401
RightToLeft=yes

[Messages]
WinVersionTooLowError=هذا البرنامج يحتاج ويندوز 10 أو 11.%n%nويندوز على هذا الجهاز أقدم من ذلك — حدّثه ثم أعد التثبيت.
WindowsVersionNotSupported=هذا البرنامج يحتاج ويندوز 10 أو 11.%n%nويندوز على هذا الجهاز أقدم من ذلك — حدّثه ثم أعد التثبيت.
SetupAppTitle=تثبيت
SetupWindowTitle=تثبيت - %1
UninstallAppTitle=إزالة
UninstallAppFullTitle=إزالة %1
ButtonBack=&السابق
ButtonNext=&التالي
ButtonInstall=&تثبيت
ButtonOK=موافق
ButtonCancel=إلغاء
ButtonYes=&نعم
ButtonYesToAll=نعم للكل
ButtonNo=&لا
ButtonNoToAll=لا للكل
ButtonFinish=&إنهاء
ButtonBrowse=&استعراض...
ExitSetupTitle=إنهاء التثبيت
ExitSetupMessage=لم يكتمل التثبيت. إن خرجت الآن فلن يُثبَّت البرنامج.%n%nيمكنك تشغيل ملف التثبيت مرة أخرى لاحقاً.%n%nهل تريد الخروج؟
WizardReady=جاهز للتثبيت
#ifdef Online
ReadyLabel1=سيُنزَّل [name] من الإنترنت (نحو 150 ميجا) ويُثبَّت على هذا الجهاز، ويوضع اختصاره على سطح المكتب.
#else
ReadyLabel1=سيُثبَّت [name] على هذا الجهاز، ويوضع اختصاره على سطح المكتب.
#endif
CannotContinue=لا يمكن المتابعة الآن. اضغط «إلغاء» للخروج.
ReadyLabel2a=اضغط «تثبيت» للمتابعة.%n%nإن كان البرنامج مثبَّتاً من قبل فسيُحدَّث، وبياناتك تبقى كما هي.
ReadyLabel2b=اضغط «تثبيت» للمتابعة.%n%nإن كان البرنامج مثبَّتاً من قبل فسيُحدَّث، وبياناتك تبقى كما هي.
ReadyMemoDir=مكان البرنامج:
WizardPreparing=التحضير للتثبيت
PreparingDesc=يجري التحضير لتثبيت [name] على هذا الجهاز.
ApplicationsFound=البرنامج مفتوحٌ الآن. يُستحسن أن يُغلق تلقائياً ليكتمل التثبيت.
ApplicationsFound2=البرنامج مفتوحٌ الآن. يُستحسن أن يُغلق تلقائياً ليكتمل التثبيت، ويمكنك فتحه بعد الانتهاء.
CloseApplications=&أغلق البرنامج تلقائياً
DontCloseApplications=&لا تغلقه
ErrorCloseApplications=تعذّر إغلاق البرنامج تلقائياً. أغلقه بنفسك ثم اضغط «التالي».
WizardInstalling=جارٍ التثبيت
InstallingLabel=انتظر قليلاً حتى يُثبَّت [name] على هذا الجهاز.
StatusClosingApplications=إغلاق البرنامج المفتوح...
StatusCreateDirs=إنشاء المجلدات...
StatusExtractFiles=نسخ ملفات البرنامج...
StatusCreateIcons=إنشاء الاختصارات...
StatusCreateIniEntries=حفظ الإعدادات...
StatusCreateRegistryEntries=حفظ الإعدادات...
StatusRegisterFiles=تسجيل الملفات...
StatusSavingUninstall=حفظ معلومات الإزالة...
StatusRunProgram=إنهاء التثبيت...
StatusRestartingApplications=إعادة تشغيل البرنامج...
StatusRollback=التراجع عن التغييرات...
FinishedHeadingLabel=اكتمل التثبيت
FinishedLabelNoIcons=تم تثبيت [name] على هذا الجهاز.
FinishedLabel=تم تثبيت [name] على هذا الجهاز.%n%nتجده على سطح المكتب باسم «نظام محاسبة الذهب».
ClickFinish=اضغط «إنهاء» للخروج.
RunEntryExec=تشغيل %1
ConfirmUninstall=هل تريد إزالة %1 من هذا الجهاز؟%n%nبياناتك لن تُحذف — تبقى في مجلد البيانات كما هي.
UninstallStatusLabel=انتظر قليلاً حتى تُزال %1 من هذا الجهاز.
UninstalledAll=أُزيل %1 من هذا الجهاز. بياناتك باقية كما هي.
UninstalledMost=اكتملت إزالة %1.%n%nبعض الملفات لم تُحذف ويمكنك حذفها بنفسك.
UninstallOpenError=تعذّر فتح الملف "%1". لا يمكن الإزالة.
UninstallNotFound=الملف "%1" غير موجود. لا يمكن الإزالة.
#ifdef Online
DownloadingLabel2=جارٍ التنزيل...
ButtonStopDownload=&إيقاف التنزيل
StopDownload=هل تريد إيقاف التنزيل؟
ErrorDownloadAborted=أُوقف التنزيل
ErrorDownloadFailed=تعذّر التنزيل: %1 %2
ErrorDownloadSizeFailed=تعذّر معرفة حجم الملف: %1 %2
ErrorProgress=انقطع التنزيل: %1 من %2
ErrorFileSize=حجم الملف غير متوقع: المطلوب %1 والموجود %2
#endif
