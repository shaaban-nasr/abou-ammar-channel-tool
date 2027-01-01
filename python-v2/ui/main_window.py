"""النافذة الرئيسية المختصرة — ٣ بطاقات حالة + ٤ سطور بصمة + ٣ أزرار رئيسية."""

from __future__ import annotations

import os
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.bin_patcher import (
    MAX_LINE_BYTES,
    encode_line_length,
    get_file_status_info,
    patch_bin_signature,
)
from core.config import ASSETS_DIR, get_downloads_dir, load_config, save_config
from core.credentials import load_ms_credentials
from core.file_ops import (
    copy_targets_to_usb,
    get_removable_drives,
    list_backups,
    pull_from_downloads,
)
from core.masrawysat import download_ms_file, login_masrawysat
from ui.dialogs import MsAccountDialog, RestoreBackupDialog
from ui.theme import THEME_LABELS, apply_theme


def _add_soft_shadow(widget: QWidget, blur: int = 18, y_offset: int = 4, alpha: int = 16) -> None:
    """يضيف ظلاً ناعماً للبطاقات البيضاء بدون إطار ثقيل.

    Args:
        widget: الويدجت المراد إضافة الظل له.
        blur: نسبة تشتّت الظل.
        y_offset: إزاحة الظل رأسياً.
        alpha: شفافية الظل (0..255).
    """
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(30, 27, 24, alpha))
    widget.setGraphicsEffect(shadow)


class AutoDownloadWorker(QThread):
    """خيط خلفي لتسجيل الدخول والتحميل التلقائي بدون تجميد الواجهة."""

    log_signal = Signal(str)
    finished_signal = Signal(int, int)

    def __init__(self, cfg: dict[str, Any], username: str, password: str) -> None:
        """يجهّز الخيط بنسخة الإعدادات وبيانات الدخول (بدون لمس الواجهة)."""
        super().__init__()
        self.cfg = cfg
        self.username = username
        self.password = password

    def run(self) -> None:
        """يسجّل الدخول ثم لكل هدف: يحمّل الملف ويطبّق البصمة، مع إرسال رسائل للواجهة.

        يُرسل log_signal لكل خطوة، و finished_signal(نجح، فشل) في النهاية دائماً.
        """
        succeeded = 0
        failed = 0
        try:
            self.log_signal.emit(f"جاري تسجيل الدخول إلى مصراوي سات ({self.username})...")
            session = login_masrawysat(self.username, self.password)
            self.log_signal.emit("تم الدخول بنجاح — جاري تحميل الملفات وتطبيق البصمة...")

            for target in self.cfg["targets"]:
                try:
                    msg = download_ms_file(session, target, self.cfg["backup_dir"])
                    self.log_signal.emit(msg)
                    fp = Path(target["folder"]) / target["file_name"]
                    res = patch_bin_signature(
                        file_path=fp,
                        backup_dir=self.cfg["backup_dir"],
                        line1=self.cfg["line1"],
                        line2=self.cfg["line2"],
                        line3=self.cfg["line3"],
                        line4=self.cfg["line4"],
                        dry_run=False,
                    )
                    self.log_signal.emit(res)
                    succeeded += 1
                except Exception as exc:
                    self.log_signal.emit(f"خطأ في [{target['name']}]: {exc}")
                    failed += 1
        except Exception as exc:
            self.log_signal.emit(f"خطأ: {exc}")
            failed = len(self.cfg.get("targets", []))
        finally:
            self.finished_signal.emit(succeeded, failed)


class SettingsDialog(QDialog):
    """نافذة الإعدادات والأدوات الإضافية كلها جوه زر ⚙ واحد."""

    def __init__(self, parent: MainWindow) -> None:
        """يبني نافذة الإعدادات: الحساب، مجلد التحميلات، الأدوات، والمظهر."""
        super().__init__(parent)
        self._main = parent
        self.setWindowTitle("الإعدادات")
        self.setFixedSize(440, 445)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("الإعدادات والأدوات")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        # حساب مصراوي سات
        btn_account = QPushButton("👤  حساب مصراوي سات")
        btn_account.setObjectName("GhostBtn")
        creds = load_ms_credentials()
        if creds:
            btn_account.setText(f"👤  حساب مصراوي سات ({creds[0]})")
        btn_account.clicked.connect(lambda: (self.accept(), parent._on_ms_account()))
        layout.addWidget(btn_account)

        # مجلد التحميلات
        dl_label = QLabel("مجلد التحميلات:")
        dl_label.setObjectName("MutedText")
        layout.addWidget(dl_label)

        dl_row = QHBoxLayout()
        self.dl_edit = QLineEdit(str(get_downloads_dir(parent.cfg)))
        self.dl_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        btn_browse = QPushButton("استعراض")
        btn_browse.setObjectName("GhostBtn")
        btn_browse.clicked.connect(self._browse_dl)
        dl_row.addWidget(self.dl_edit, 1)
        dl_row.addWidget(btn_browse)
        layout.addLayout(dl_row)

        # الأدوات السريعة
        tools_title = QLabel("أدوات إضافية")
        tools_title.setObjectName("MutedText")
        layout.addWidget(tools_title)

        grid = QGridLayout()
        grid.setSpacing(7)
        actions = [
            ("📥  سحب من التحميلات", parent._on_pull_and_patch),
            ("⏪  استرجاع نسخة", parent._on_restore_backup),
            ("🌐  فتح روابط التحميل", parent._on_open_links),
            ("📂  فولدر القنوات", parent._on_open_output_folder),
        ]
        for idx, (label, handler) in enumerate(actions):
            btn = QPushButton(label)
            btn.setObjectName("GhostBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, h=handler: (self.accept(), h()))
            grid.addWidget(btn, idx // 2, idx % 2)
        layout.addLayout(grid)

        # المظهر
        look_title = QLabel("مظهر البرنامج")
        look_title.setObjectName("MutedText")
        layout.addWidget(look_title)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(7)
        self.theme_buttons: dict[str, QPushButton] = {}
        for key, label in THEME_LABELS.items():
            btn = QPushButton(label)
            btn.setObjectName("GhostBtn")
            btn.setCheckable(True)
            btn.setChecked(parent.cfg.get("theme", "ivory_gold") == key)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_theme(k))
            theme_row.addWidget(btn)
            self.theme_buttons[key] = btn
        layout.addLayout(theme_row)

        layout.addStretch()
        btn_close = QPushButton("تم")
        btn_close.setObjectName("PrimaryPill")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

    def _browse_dl(self) -> None:
        """يفتح منتقي مجلد ويحفظ مجلد التحميلات الجديد في config.json."""
        chosen = QFileDialog.getExistingDirectory(self, "اختر مجلد التحميلات", self.dl_edit.text())
        if chosen:
            self.dl_edit.setText(chosen)
            self._main.cfg["downloads_dir"] = chosen
            save_config(self._main.cfg)
            self._main.set_status(f"تم تغيير مجلد التحميلات إلى: {chosen}", "ok")

    def _set_theme(self, key: str) -> None:
        """يبدّل مظهر البرنامج فورياً ويحفظ الاختيار في config.json.

        Args:
            key: مفتاح الثيم ('ivory_gold' أو 'navy_gold').
        """
        for name, btn in self.theme_buttons.items():
            btn.setChecked(name == key)
        self._main.cfg["theme"] = key
        save_config(self._main.cfg)
        apply_theme(QApplication.instance(), key)
        self._main.set_status(f"تم تغيير المظهر إلى: {THEME_LABELS[key]}", "ok")


class MainWindow(QMainWindow):
    """النافذة الرئيسية المختصرة: ٣ بطاقات حالة + بصمة + ٣ أزرار + شريط حالة."""

    def __init__(self) -> None:
        """يحمّل الإعدادات، يبني الواجهة، يحدّث البطاقات والمعاينة، ويشغّل الساعة."""
        super().__init__()
        self.cfg = load_config()
        self._worker: AutoDownloadWorker | None = None

        self.setWindowTitle("مركز ساتلايت أبو عمار")
        self.resize(860, 580)
        self.setMinimumSize(760, 520)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        icon_path = ASSETS_DIR / "abou_ammar_icon_preview.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._build_ui()
        self._load_initial_values()
        self.update_preview_and_counters()
        self.update_status_cards()
        self.set_status("جاهز — اضغط «تحديث تلقائي + بصمة» للبدء", "ok")

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start(1000)
        self._update_clock()

    def _build_ui(self) -> None:
        """يرتّب عناصر الواجهة من الأعلى للأسفل بدون بانر أو أزرار مكررة."""
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(22, 16, 22, 14)
        main_layout.setSpacing(12)

        # 1) هيدر صغير بدون بانر
        header = QHBoxLayout()
        header.setSpacing(10)

        emblem = QLabel("📡")
        emblem.setStyleSheet("font-size: 18px;")
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        app_title = QLabel("مركز ساتلايت أبو عمار")
        app_title.setObjectName("AppTitle")
        app_sub = QLabel("تحديث وبصمة ملفات القنوات • صن بلص وفانيلا")
        app_sub.setObjectName("AppSubtitle")
        title_box.addWidget(app_title)
        title_box.addWidget(app_sub)

        header.addWidget(emblem)
        header.addLayout(title_box)
        header.addStretch()

        self.clock_label = QLabel("00:00:00")
        self.clock_label.setObjectName("ClockText")
        header.addWidget(self.clock_label)

        btn_settings = QPushButton("⚙")
        btn_settings.setObjectName("IconCircle")
        btn_settings.setFixedSize(34, 34)
        btn_settings.setToolTip("الإعدادات والأدوات")
        btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_settings.clicked.connect(lambda: SettingsDialog(self).exec())
        header.addWidget(btn_settings)
        main_layout.addLayout(header)

        line = QFrame()
        line.setObjectName("Hairline")
        line.setFixedHeight(1)
        main_layout.addWidget(line)

        # 2) ٣ بطاقات حالة صغيرة
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.status_dots: list[QLabel] = []
        self.status_infos: list[QLabel] = []
        card_titles = ["DK", "Vanilla V1", "Vanilla V2"]

        for title in card_titles:
            card = QFrame()
            card.setObjectName("StatusCard")
            _add_soft_shadow(card, blur=14, y_offset=3, alpha=14)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(3)

            top = QHBoxLayout()
            top.setSpacing(6)
            dot = QLabel("●")
            dot.setObjectName("StatusDot")
            dot.setProperty("state", "ok")
            lbl_title = QLabel(title)
            lbl_title.setObjectName("CardTitle")
            top.addWidget(dot)
            top.addWidget(lbl_title)
            top.addStretch()

            info = QLabel("...")
            info.setObjectName("MutedText")
            info.setContentsMargins(12, 0, 0, 0)

            cl.addLayout(top)
            cl.addWidget(info)
            cards_row.addWidget(card)
            self.status_dots.append(dot)
            self.status_infos.append(info)

        main_layout.addLayout(cards_row)

        # 3) محرر البصمة + معاينة الرسيفر الحية
        center_row = QHBoxLayout()
        center_row.setSpacing(12)

        editor_card = QFrame()
        editor_card.setObjectName("Card")
        _add_soft_shadow(editor_card)
        ev = QVBoxLayout(editor_card)
        ev.setContentsMargins(16, 14, 16, 14)
        ev.setSpacing(9)

        ed_title = QLabel("نصوص البصمة")
        ed_title.setObjectName("SectionTitle")
        ev.addWidget(ed_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        self.line_inputs: list[QLineEdit] = []
        self.line_counters: list[QLabel] = []
        labels = ["السطر الأول", "السطر الثاني", "السطر الثالث", "السطر الرابع"]

        for i, text in enumerate(labels):
            lbl = QLabel(text)
            lbl.setObjectName("MutedText")
            inp = QLineEdit()
            inp.setMaxLength(MAX_LINE_BYTES)
            inp.textChanged.connect(self.update_preview_and_counters)
            cnt = QLabel(f"0/{MAX_LINE_BYTES}")
            cnt.setObjectName("CounterText")
            cnt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cnt.setFixedWidth(46)

            grid.addWidget(lbl, i, 0)
            grid.addWidget(inp, i, 1)
            grid.addWidget(cnt, i, 2)
            self.line_inputs.append(inp)
            self.line_counters.append(cnt)

        note_lbl = QLabel("تاريخ الملف الأصلي (0x1B65) يُترك كما هو دون تعديل")
        note_lbl.setObjectName("AccentNote")
        grid.addWidget(note_lbl, 4, 0, 1, 3)
        ev.addLayout(grid)
        ev.addStretch()
        center_row.addWidget(editor_card, 13)

        osd = QFrame()
        osd.setObjectName("OsdPreview")
        _add_soft_shadow(osd, blur=22, y_offset=6, alpha=34)
        ol = QVBoxLayout(osd)
        ol.setContentsMargins(13, 13, 13, 13)
        ol.setSpacing(7)

        osd_title = QLabel("معاينة البصمة على الرسيفر")
        osd_title.setObjectName("OsdTitle")
        ol.addWidget(osd_title)

        self.preview_labels: list[QLabel] = []
        row_styles = [
            ("OsdRow", "OsdText"),
            ("OsdRow", "OsdText"),
            ("OsdRowHighlight", "OsdTextHighlight"),
            ("OsdRow", "OsdText"),
            ("OsdRow", "OsdDate"),
        ]
        for idx, (frame_id, text_id) in enumerate(row_styles, start=1):
            row = QFrame()
            row.setObjectName(frame_id)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 7, 10, 7)
            rl.setSpacing(9)

            num = QLabel(f"0{idx}")
            num.setObjectName("OsdNum")
            num.setFixedWidth(20)
            txt = QLabel("—")
            txt.setObjectName(text_id)

            rl.addWidget(num)
            rl.addWidget(txt, 1)
            ol.addWidget(row)
            self.preview_labels.append(txt)

        ol.addStretch()
        center_row.addWidget(osd, 10)
        main_layout.addLayout(center_row, 1)

        # 4) ٣ أزرار رئيسية فقط
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_auto = QPushButton("تحديث تلقائي + بصمة")
        self.btn_auto.setObjectName("PrimaryPill")
        self.btn_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto.clicked.connect(self._on_auto_download)

        self.btn_patch = QPushButton("وضع البصمة للحالي")
        self.btn_patch.setObjectName("SecondaryPill")
        self.btn_patch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_patch.clicked.connect(self._on_patch_only)

        self.btn_usb = QPushButton("نسخ للفلاشة USB")
        self.btn_usb.setObjectName("SoftPill")
        self.btn_usb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_usb.clicked.connect(self._on_copy_usb)

        btn_row.addWidget(self.btn_auto, 12)
        btn_row.addWidget(self.btn_patch, 10)
        btn_row.addWidget(self.btn_usb, 10)
        main_layout.addLayout(btn_row)

        # 5) شريط حالة مختصر (سطر واحد)
        strip = QFrame()
        strip.setObjectName("StatusStrip")
        _add_soft_shadow(strip, blur=10, y_offset=2, alpha=10)
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(12, 7, 12, 7)
        sl.setSpacing(7)

        self.strip_dot = QLabel("●")
        self.strip_dot.setObjectName("StripDot")
        self.strip_dot.setProperty("level", "ok")
        self.strip_text = QLabel("")
        self.strip_text.setObjectName("StripText")

        sl.addWidget(self.strip_dot)
        sl.addWidget(self.strip_text, 1)
        main_layout.addWidget(strip)

    def _update_clock(self) -> None:
        """يحدّث الساعة الحية في الهيدر كل ثانية."""
        self.clock_label.setText(datetime.now().strftime("%H:%M:%S"))

    def set_status(self, message: str, level: str = "ok") -> None:
        """يكتب رسالة مختصرة في شريط الحالة ويلوّن النقطة حسب الخطورة.

        Args:
            message: نص الرسالة.
            level: 'ok' (أخضر) أو 'warn' (ذهبي) أو 'err' (أحمر).
        """
        self.strip_dot.setProperty("level", level)
        style = self.style()
        style.unpolish(self.strip_dot)
        style.polish(self.strip_dot)
        self.strip_dot.update()
        ts = datetime.now().strftime("%H:%M:%S")
        self.strip_text.setText(f"[{ts}]  {message}")

    def _load_initial_values(self) -> None:
        """يملأ حقول البصمة الأربعة بالقيم المحفوظة في config.json عند التشغيل."""
        for i in range(4):
            self.line_inputs[i].setText(self.cfg.get(f"line{i + 1}", ""))

    def _save_ui_to_config(self) -> None:
        """يحفظ نصوص البصمة الحالية من الحقول إلى config.json قبل أي عملية."""
        for i in range(4):
            self.cfg[f"line{i + 1}"] = self.line_inputs[i].text().strip()
        save_config(self.cfg)

    def update_preview_and_counters(self) -> None:
        """يحدّث عدّاد البايتات ومعاينة الرسيفر الحية فور كتابة أي سطر.

        لون العدّاد: أخضر/ذهبي طبيعي، برتقالي فوق 32 بايت، أحمر فوق 38 بايت.
        """
        for i in range(4):
            text = self.line_inputs[i].text()
            byte_len = encode_line_length(text)
            cnt = self.line_counters[i]
            cnt.setText(f"{byte_len}/{MAX_LINE_BYTES}")

            if byte_len > 38:
                color = "#DC2626"
            elif byte_len > 32:
                color = "#D97706"
            else:
                color = "#B0833E"
            cnt.setStyleSheet(f"color: {color}; font-family: Consolas; font-size: 11px; font-weight: 600;")
            self.preview_labels[i].setText(text if text else "—")

    def update_status_cards(self) -> None:
        """يقرأ حالة ملفات القنوات الثلاثة ويحدّث ألوان النقاط وسطر التاريخ في المعاينة."""
        first_date = ""

        for i in range(min(3, len(self.status_dots))):
            if i < len(self.cfg.get("targets", [])):
                st = get_file_status_info(self.cfg["targets"][i])
                self.status_infos[i].setText(st["info"])
                dot = self.status_dots[i]
                dot.setProperty("state", st["state"])
                style = self.style()
                style.unpolish(dot)
                style.polish(dot)
                dot.update()
                if not first_date and st["date_text"] != "--/--/----":
                    first_date = st["date_text"]

        self.preview_labels[4].setText(first_date or datetime.now().strftime("%d/%m/%Y"))

    def _on_ms_account(self) -> None:
        """يفتح نافذة حساب مصراوي سات (تُستدعى من زر ⚙)."""
        dlg = MsAccountDialog(self)
        if dlg.exec() and dlg.saved:
            creds = load_ms_credentials()
            if creds:
                self.set_status(f"تم حفظ حساب مصراوي سات ({creds[0]}) مشفراً محلياً", "ok")

    def _on_auto_download(self) -> None:
        """يبدأ التحميل التلقائي + البصمة في خيط خلفي، ويطلب الحساب لو مش محفوظ."""
        if self._worker and self._worker.isRunning():
            return
        self._save_ui_to_config()
        creds = load_ms_credentials()
        if creds is None:
            dlg = MsAccountDialog(self)
            if not dlg.exec() or not dlg.saved:
                return
            creds = load_ms_credentials()
            if creds is None:
                return

        self.btn_auto.setEnabled(False)
        self.btn_patch.setEnabled(False)
        self.set_status("جاري التحديث التلقائي من مصراوي سات...", "warn")
        self._worker = AutoDownloadWorker(self.cfg, creds[0], creds[1])
        self._worker.log_signal.connect(lambda msg: self.set_status(msg, "warn"))
        self._worker.finished_signal.connect(self._on_download_finished)
        self._worker.start()

    def _on_download_finished(self, succeeded: int, failed: int) -> None:
        """يستقبل نتيجة AutoDownloadWorker: يعيد تفعيل الأزرار ويحدّث البطاقات والحالة.

        Args:
            succeeded: عدد الملفات اللي اتحمّلت واتبصمت بنجاح.
            failed: عدد الملفات اللي فشلت.
        """
        self.btn_auto.setEnabled(True)
        self.btn_patch.setEnabled(True)
        self.update_status_cards()
        if failed == 0:
            self.set_status(f"تم التحديث ووضع البصمة بنجاح ({succeeded} ملفات)", "ok")
        else:
            self.set_status(f"انتهت العملية: نجح {succeeded} / فشل {failed}", "err")

    def _on_open_links(self) -> None:
        """يفتح صفحات تحميل الملفات الثلاثة على مصراوي سات في المتصفح."""
        self._save_ui_to_config()
        for target in self.cfg["targets"]:
            webbrowser.open(target["url"])
        self.set_status("تم فتح صفحات التحميل في المتصفح", "ok")

    def _on_pull_and_patch(self) -> None:
        """يسحب أحدث الملفات من التحميلات ثم يطبّق البصمة على كل الأهداف."""
        try:
            self._save_ui_to_config()
            logs = pull_from_downloads(self.cfg, str(get_downloads_dir(self.cfg)))
            self._apply_patch_to_all()
            self.update_status_cards()
            self.set_status(logs[-1] if logs else "تم سحب الملفات وتطبيق البصمة", "ok")
        except Exception as exc:
            self.set_status(f"خطأ: {exc}", "err")

    def _on_patch_only(self) -> None:
        """يطبّق البصمة على الملفات الحالية بس بدون تحميل (الزر الثاني)."""
        try:
            self._save_ui_to_config()
            self._apply_patch_to_all()
            self.update_status_cards()
            self.set_status("تم تطبيق البصمة على الملفات الحالية", "ok")
        except Exception as exc:
            self.set_status(f"خطأ: {exc}", "err")

    def _apply_patch_to_all(self) -> None:
        """يمرّ على الأهداف الثلاثة ويستدعي patch_bin_signature لكل ملف مع نسخة احتياطية."""
        for target in self.cfg["targets"]:
            fp = Path(target["folder"]) / target["file_name"]
            patch_bin_signature(
                file_path=fp,
                backup_dir=self.cfg["backup_dir"],
                line1=self.cfg["line1"],
                line2=self.cfg["line2"],
                line3=self.cfg["line3"],
                line4=self.cfg["line4"],
                dry_run=False,
            )

    def _on_copy_usb(self) -> None:
        """يكتشف فلاشات USB وينسخ ملفات القنوات داخل فولدر منظّم، ثم يفتحه."""
        try:
            usbs = get_removable_drives()
            if not usbs:
                QMessageBox.warning(
                    self, "نسخ للفلاشة", "لم يتم العثور على أي فلاشة USB موصلة بالجهاز."
                )
                self.set_status("لا توجد فلاشة USB موصلة", "warn")
                return

            usb_root = usbs[0]
            if len(usbs) > 1:
                chosen = QFileDialog.getExistingDirectory(
                    self, "اختر الفلاشة التي تريد النسخ إليها", str(usbs[0])
                )
                if not chosen:
                    return
                usb_root = Path(chosen)

            dest_dir, logs = copy_targets_to_usb(usb_root, self.cfg["targets"])
            if logs:
                self.set_status(f"تم نسخ {len(logs)} ملفات إلى الفلاشة", "ok")
                if os.name == "nt":
                    os.startfile(str(dest_dir))  # type: ignore[attr-defined]
            else:
                self.set_status("لا توجد ملفات جاهزة للنسخ حالياً", "warn")
        except Exception as exc:
            self.set_status(f"خطأ أثناء النسخ للفلاشة: {exc}", "err")

    def _on_restore_backup(self) -> None:
        """يفتح نافذة استرجاع النسخ الاحتياطية (تُستدعى من زر ⚙)."""
        try:
            if not list_backups(self.cfg["backup_dir"]):
                QMessageBox.information(self, "استرجاع نسخة", "لا توجد نسخ احتياطية حتى الآن.")
                return
            dlg = RestoreBackupDialog(self.cfg["backup_dir"], self.cfg["targets"], self)
            if dlg.exec() and dlg.restored_message:
                self.set_status(dlg.restored_message, "ok")
                self.update_status_cards()
        except Exception as exc:
            self.set_status(f"خطأ أثناء الاسترجاع: {exc}", "err")

    def _on_open_output_folder(self) -> None:
        """يفتح مجلد AbouAmmarChannels في مستكشف ويندوز."""
        folder = Path(self.cfg["targets"][0]["folder"]).parent if self.cfg.get("targets") else None
        if folder and folder.exists() and os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            self.set_status("مجلد القنوات غير موجود حالياً", "warn")
