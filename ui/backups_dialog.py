# -*- coding: utf-8 -*-
"""نافذة «النسخ الاحتياطية والاسترجاع» — لكل مستخدمٍ على جهازه.

بيانات المصنع على جهازه وحده (لا سحابة منذ 4.29)، فالنسخ المحلية هي
شبكة الأمان الوحيدة، ويجب أن يصل إليها صاحب المصنع نفسه لا المدير:
آخر 20 نسخة بتاريخها وسببها، و«استرجاع» أيٍّ منها بضغطة — مع نسخةٍ
«قبل الاسترجاع» تُؤخذ تلقائياً فيُتراجَع عن الاسترجاع نفسه إن لزم.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from services import storage
from ui.widgets.common import ask, err, fill, info, make_table, run_bg
from ui.widgets.table_fit import fit_columns

COLS = ["#", "التاريخ والوقت", "النوع", "الحجم (ك.ب)", "الملف"]


class BackupsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, user=None):
        super().__init__(parent)
        self.user = user or {}
        self.rows = []
        self.restored = False
        self.setWindowTitle("النسخ الاحتياطية والاسترجاع")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(980, 640)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        self.head = QtWidgets.QLabel()
        self.head.setWordWrap(True)
        self.head.setObjectName("cardSub")
        lay.addWidget(self.head)

        self.table = make_table()
        self.table.itemDoubleClicked.connect(lambda *_: self.restore())
        lay.addWidget(self.table, 1)

        row = QtWidgets.QHBoxLayout()
        self.btn_now = kit.PushButton("💾 نسخة الآن")
        self.btn_now.setObjectName("primary")
        self.btn_now.setMinimumHeight(40)
        self.btn_now.clicked.connect(self.backup_now)
        self.btn_restore = kit.PushButton("♻ استرجاع النسخة المحددة")
        self.btn_restore.setMinimumHeight(40)
        self.btn_restore.clicked.connect(self.restore)
        self.btn_folder = kit.PushButton("📂 فتح مجلد النسخ")
        self.btn_folder.clicked.connect(self.open_folder)
        self.btn_close = kit.PushButton("إغلاق")
        self.btn_close.clicked.connect(self.reject)
        row.addWidget(self.btn_now)
        row.addWidget(self.btn_restore)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.load()

    def load(self):
        self.rows = storage.list_backups()
        fill(self.table, COLS,
             [(i + 1, r["when"], r.get("reason_label", ""),
               f"{r['size_kb']:,.1f}", r["name"])
              for i, r in enumerate(self.rows)])
        fit_columns(self.table, [5, 22, 16, 12, 45])
        if self.rows:
            # setCurrentCell لا selectRow: في الواجهة العربية (RTL) لا يحدّد
            # selectRow في Qt 5 شيئاً (يقيس عموده من خارج الجدول)
            self.table.setCurrentCell(0, 0)
        st = storage.status()
        last = (f"آخر نسخة تلقائية: {st['when']}" if st.get("when")
                else "النسخة التلقائية الأولى بعد دقيقة من التشغيل")
        self.head.setText(
            f"بياناتك محفوظة على هذا الجهاز وحده. تُؤخذ نسخة تلقائياً كل "
            f"{storage.BACKUP_EVERY_SEC // 60} دقيقة وعند الإغلاق — ويُحتفظ "
            f"بآخر {storage.KEEP_LAST} نسخة (المطابقة لسابقتها لا تُكرَّر). "
            f"المحفوظ الآن: {len(self.rows)} نسخة.  ·  {last}\n"
            f"المجلد: {storage.backup_dir()}")
        self.btn_restore.setEnabled(bool(self.rows))

    def backup_now(self):
        try:
            p = storage.make_backup("manual")
            if not p:
                raise ValueError("لا توجد قاعدة بيانات لنسخها")
            self.load()
            info(self, "أُخذت نسخة احتياطية الآن.")
        except Exception as e:                        # noqa: BLE001
            err(self, e)

    def restore(self):
        i = self.table.currentRow()
        if not (0 <= i < len(self.rows)):
            err(self, "اختر نسخة من الجدول أولاً")
            return
        r = self.rows[i]
        ok, why = storage.verify_backup(r["path"])
        if not ok:
            err(self, f"هذه النسخة لا تصلح للاسترجاع:\n{why}")
            return
        # 5.0.7: نسخةٌ أقدم من آخر فاتورةٍ إلكترونية رسمية — تحذيرٌ صريح
        try:
            cur_icv, bak_icv = storage.einvoice_rollback(r["path"])
        except Exception:
            cur_icv = bak_icv = 0
        if cur_icv > bak_icv and not ask(
                self,
                "⚠ هذه النسخة أقدم من فواتير إلكترونية أُرسلت للهيئة.\n\n"
                f"آخر مستندٍ رسمي في النظام الآن: العدّاد {cur_icv}، وفي هذه "
                f"النسخة: {bak_icv or 'لا شيء'}.\n\nاسترجاعها يُعيد العدّاد "
                "وأرقام الفواتير إلى الوراء، فتصدر فواتير جديدة بأرقامٍ سبق "
                "أن أُبلغت بها الهيئة — وهذا مخالف.\n\nلا تسترجعها إلا لسببٍ "
                "قاهر وبعد مراجعة محاسبك. متابعة رغم ذلك؟"):
            return
        if not ask(self,
                   f"استرجاع نسخة {r['when']} ({r.get('reason_label', '')})؟"
                   f"\n\nفيها: {why}.\n\n"
                   "• تُستبدل بيانات النظام الحالية بمحتوى هذه النسخة.\n"
                   "• قبل الاستبدال تُؤخذ نسخة «قبل الاسترجاع» من الحالية، "
                   "فتستطيع الرجوع إليها من هذه القائمة.\n"
                   "• يُعاد تشغيل النظام بعدها ليقرأ البيانات المسترجعة."):
            return
        # 5.12.119: تُجهَّز وتُفحص هنا، وتوضع مكان البيانات عند الفتح التالي
        # قبل أن يلمسها شيء — فلا يفشل الاسترجاع بقفلٍ ولا يقف في منتصفه
        done, res, ex = run_bg(
            lambda: storage.restore(r["path"], staged=True), self,
            "جارٍ تجهيز النسخة وفحصها…")
        if ex is not None:
            err(self, ex)
            return
        if not done:
            return
        self.restored = True
        info(self, ("النسخة جاهزة وسليمة.\n\nيُعاد تشغيل النظام الآن فتظهر "
                    "بياناتها." if (res or {}).get("pending") else
                    "تم الاسترجاع بنجاح.\n\nسيُعاد تشغيل النظام الآن."))
        self.accept()
        restart_app()

    def open_folder(self):
        try:
            from PyQt5 import QtGui
            QtGui.QDesktopServices.openUrl(
                QtCore.QUrl.fromLocalFile(str(storage.backup_dir())))
        except Exception as e:                        # noqa: BLE001
            err(self, e)


def restart_app():
    """يُعيد تشغيل البرنامج — فتُقرأ البيانات المسترجعة من أولها.

    بالطريقة نفسها التي للاستعادة من الفلاشة (5.12.119): النافذة تُغلق
    إغلاقها العادي، والجديد لا يبدأ إلا بعد خروج هذا تماماً."""
    from ui import usb_restore_dialog
    usb_restore_dialog.default_relaunch()


def open_dialog(parent=None, user=None):
    dlg = BackupsDialog(parent, user)
    dlg.exec_()
    return dlg
