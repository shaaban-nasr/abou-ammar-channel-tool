"""النوافذ الفرعية: حساب مصراوي سات واسترجاع النسخ الاحتياطية."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.credentials import (
    clear_ms_credentials,
    load_ms_credentials,
    save_ms_credentials,
)
from core.file_ops import list_backups, restore_backup
from core.masrawysat import login_masrawysat


class MsAccountDialog(QDialog):
    """نافذة إدخال وحفظ بيانات حساب مصراوي سات مشفرة بـ DPAPI."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """يبني نافذة إدخال الحساب ويملأ اسم المستخدم إن كان محفوظاً مسبقاً."""
        super().__init__(parent)
        self.setWindowTitle("حساب مصراوي سات (العضوية الذهبية)")
        self.setFixedSize(440, 275)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.saved = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        note = QLabel("بيانات حسابك تُحفظ مشفرة على جهازك فقط (Windows DPAPI)")
        note.setStyleSheet("color: #F2B830; font-size: 12px;")
        layout.addWidget(note)

        layout.addWidget(QLabel("اسم المستخدم أو البريد:"))
        self.user_input = QLineEdit()
        layout.addWidget(self.user_input)

        layout.addWidget(QLabel("كلمة المرور:"))
        self.pass_input = QLineEdit()
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.pass_input)

        btn_row = QHBoxLayout()
        self.btn_save = QPushButton("حفظ واختبار الدخول")
        self.btn_save.setObjectName("PrimaryGreen")
        self.btn_clear = QPushButton("مسح الحساب")
        self.btn_clear.setObjectName("DangerBtn")
        self.btn_close = QPushButton("إغلاق")
        self.btn_close.setObjectName("GhostBtn")

        btn_row.addWidget(self.btn_save)
        btn_row.addWidget(self.btn_clear)
        btn_row.addWidget(self.btn_close)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.status_label = QLabel("")
        self.status_label.setObjectName("MutedText")
        layout.addWidget(self.status_label)

        existing = load_ms_credentials()
        if existing:
            self.user_input.setText(existing[0])
            self.status_label.setText(f"يوجد حساب محفوظ حالياً: {existing[0]}")

        self.btn_close.clicked.connect(self.reject)
        self.btn_clear.clicked.connect(self._on_clear)
        self.btn_save.clicked.connect(self._on_save)

    def _on_clear(self) -> None:
        """يمسح بيانات الحساب المشفّرة من الجهاز ويفرغ الحقول."""
        clear_ms_credentials()
        self.user_input.clear()
        self.pass_input.clear()
        self.status_label.setText("تم مسح بيانات الحساب المحفوظة.")

    def _on_save(self) -> None:
        """يختبر تسجيل الدخول أولاً، ولو نجح يحفظ البيانات مشفّرة ويغلق النافذة."""
        user = self.user_input.text().strip()
        pwd = self.pass_input.text()
        if not user or not pwd:
            self.status_label.setText("من فضلك أدخل اسم المستخدم وكلمة المرور.")
            return

        self.status_label.setText("جاري اختبار تسجيل الدخول...")
        self.btn_save.setEnabled(False)
        QApplication.processEvents()

        try:
            login_masrawysat(user, pwd)
            save_ms_credentials(user, pwd)
            self.saved = True
            self.accept()
        except Exception as exc:
            self.status_label.setText(str(exc))
        finally:
            self.btn_save.setEnabled(True)


class RestoreBackupDialog(QDialog):
    """نافذة عرض واسترجاع النسخ الاحتياطية السابقة."""

    def __init__(
        self,
        backup_dir: str | Path,
        targets: list[dict[str, Any]],
        parent: QWidget | None = None,
    ) -> None:
        """يعرض قائمة النسخ الاحتياطية مرتّبة من الأحدث للأقدم لاختيار واحدة."""
        super().__init__(parent)
        self.setWindowTitle("استرجاع نسخة احتياطية")
        self.setMinimumSize(560, 390)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._targets = targets
        self._backups = list_backups(backup_dir)
        self.restored_message: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("اختر النسخة الاحتياطية المطلوب استرجاعها:")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        self.list_widget = QListWidget()
        for bak in self._backups:
            stat = bak.stat()
            kb = round(stat.st_size / 1024, 1)
            dt = datetime.fromtimestamp(stat.st_mtime).strftime("%Y/%m/%d %H:%M")
            self.list_widget.addItem(f"{bak.name}  —  {kb} KB  ({dt})")
        if self._backups:
            self.list_widget.setCurrentRow(0)
        layout.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        btn_restore = QPushButton("استرجاع النسخة المحددة")
        btn_restore.setObjectName("PrimaryGreen")
        btn_cancel = QPushButton("إلغاء")
        btn_cancel.setObjectName("GhostBtn")
        btn_row.addWidget(btn_restore)
        btn_row.addWidget(btn_cancel)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        btn_cancel.clicked.connect(self.reject)
        btn_restore.clicked.connect(self._on_restore)

    def _on_restore(self) -> None:
        """يسترجع النسخة المحددة إلى مسارها الأصلي ويغلق النافذة عند النجاح."""
        idx = self.list_widget.currentRow()
        if idx < 0 or idx >= len(self._backups):
            return
        try:
            self.restored_message = restore_backup(self._backups[idx], self._targets)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "تنبيه", str(exc))
