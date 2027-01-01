"""نقطة التشغيل الرئيسية لأداة تحديث وبصمة ملفات القنوات — مركز ساتلايت أبو عمار."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.bin_patcher import patch_bin_signature
from core.config import get_downloads_dir, load_config
from core.file_ops import pull_from_downloads


def run_cli(args: argparse.Namespace) -> int:
    cfg = load_config()
    if args.pull_downloads:
        dl = get_downloads_dir(cfg)
        for line in pull_from_downloads(cfg, dl):
            print(line)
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
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow
    from ui.theme import apply_theme

    app = QApplication(sys.argv)
    apply_theme(app, load_config().get("theme", "ivory_gold"))
    window = MainWindow()
    window.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="أداة تحديث وبصمة ملفات القنوات — مركز ساتلايت أبو عمار"
    )
    parser.add_argument("--apply-only", action="store_true", help="تطبيق البصمة على الملفات الحالية")
    parser.add_argument("--pull-downloads", action="store_true", help="سحب أحدث الملفات من التحميلات")
    parser.add_argument("--dry-run", action="store_true", help="تجربة بدون تعديل الملفات")
    args = parser.parse_args()

    if args.apply_only or args.pull_downloads:
        return run_cli(args)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
