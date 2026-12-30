# -*- coding: utf-8 -*-
"""نافذةُ تعديلٍ لمستندٍ شاشته ليست في القائمة (سند الصب والتصفية).

تعرض شاشته الأصلية نفسها بالمستند معبّأً، وتُغلق بعد حفظه أو إلغائه —
فلا يُقال «لا توجد شاشة تعديل» لمستندٍ رُحّل من قبل (5.12.144)."""
from PyQt5 import QtCore, QtWidgets


class DocHostDialog(QtWidgets.QDialog):
    def __init__(self, parent, screen, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.screen = screen
        lay = QtWidgets.QVBoxLayout(self)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setWidget(screen)
        lay.addWidget(area)
        room = QtWidgets.QApplication.primaryScreen().availableGeometry()
        self.resize(min(980, room.width() - 40), min(680, room.height() - 60))
        # انتهاء التعديل (حُفظ أو أُلغي) يغلق النافذة — بعد أن تُكمل
        # الشاشة عملها لا في وسطه
        done = screen.on_edit_cancelled

        def finished():
            done()
            QtCore.QTimer.singleShot(0, self.accept)
        screen.on_edit_cancelled = finished

    def open_doc(self, source_id):
        """يحمّل المستند ثم يعرض النافذة — ولا تُفتح إن رُفض تحميله."""
        self.screen.load_document(source_id)
        if self.screen.is_editing:
            self.exec_()
