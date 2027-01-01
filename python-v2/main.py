"""نقطة التشغيل الرئيسية لأداة تحديث وبصمة ملفات القنوات — مركز ساتلايت أبو عمار."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.bin_patcher import patch_bin_signature
from core.config import get_downloads_dir, load_config
from core.file_ops import pull_from_downloads


def run_cli(args: argparse.Namespace) -> int:
    """يشغّل الأداة من سطر الأوامر بدون واجهة رسومية.

    Args:
        args: معاملات سطر الأوامر بعد تحليلها (pull_downloads/apply_only/dry_run).

    Returns:
        كود الخروج (0 عند اكتمال التنفيذ).
    """
    cfg = load_config()
    # سحب أحدث ملفات القنوات من مجلد التحميلات إلى مجلدات الهدف
    if args.pull_downloads:
        dl = get_downloads_dir(cfg)
        for line in pull_from_downloads(cfg, dl):
            print(line)
    # تطبيق البصمة على الملفات الحالية (أو تجربة بدون تعديل عند --dry-run)
    if args.apply_only:
        for target in cfg["targets"]:
            fp = Path(target["folder"]) / target["file_name"]
            print(
                patch_bin_signature(
                    file_path=fp,
                    backup_dir=cfg["backup_dir"],
                    line1=cfg["line1"],
                    line2=cfg["line2"],
                    line3=cfg["line3"],
                    line4=cfg["line4"],
                    dry_run=args.dry_run,
                )
            )
    return 0


def run_gui() -> int:
    """يشغّل الواجهة الرسومية (PySide6) ويطبّق الثيم المحفوظ قبل إظهار النافذة."""
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow
    from ui.theme import apply_theme

    app = QApplication(sys.argv)
    # تطبيق مظهر البرنامج المحفوظ في config.json (افتراضي: ivory_gold)
    apply_theme(app, load_config().get("theme", "ivory_gold"))
    window = MainWindow()
    window.show()
    return app.exec()


def main() -> int:
    """نقطة الدخول: يختار وضع CLI عند وجود معاملات، وإلا يفتح الواجهة الرسومية."""
    parser = argparse.ArgumentParser(
        description="أداة تحديث وبصمة ملفات القنوات — مركز ساتلايت أبو عمار"
    )
    parser.add_argument("--apply-only", action="store_true", help="تطبيق البصمة على الملفات الحالية")
    parser.add_argument("--pull-downloads", action="store_true", help="سحب أحدث الملفات من التحميلات")
    parser.add_argument("--dry-run", action="store_true", help="تجربة بدون تعديل الملفات")
    args = parser.parse_args()

    # أي معامل CLI يشغّل الوضع النصي، وإلا نفتح الواجهة
    if args.apply_only or args.pull_downloads:
        return run_cli(args)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
