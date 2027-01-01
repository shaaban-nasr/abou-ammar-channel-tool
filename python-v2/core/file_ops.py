"""عمليات الملفات: السحب من التحميلات، النسخ الاحتياطي، وكشف فلاشات USB."""

from __future__ import annotations

import ctypes
import fnmatch
import os
import shutil
import string
from datetime import datetime
from pathlib import Path
from typing import Any

from core.bin_patcher import get_file_status_info
from core.config import get_file_sha256, get_short_tag

DRIVE_REMOVABLE = 2


def pull_from_downloads(cfg: dict[str, Any], downloads_dir: Path | str) -> list[str]:
    """يسحب أحدث الملفات المطابقة من فولدر التحميلات مع فحص التكرار SHA-256."""
    dl_path = Path(downloads_dir)
    if not dl_path.exists():
        return [f"خطأ: فولدر التحميلات غير موجود: {dl_path}"]

    logs: list[str] = []
    backup_dir = Path(cfg["backup_dir"])
    all_files = [p for p in dl_path.iterdir() if p.is_file()]

    for target in cfg["targets"]:
        pattern = target["match_pattern"].lower()
        matches = [p for p in all_files if fnmatch.fnmatch(p.name.lower(), pattern)]
        if not matches:
            logs.append(
                f"لم يُعثر في التحميلات على ملف يطابق ({target['match_pattern']}) لـ [{target['name']}]"
            )
            continue

        latest = max(matches, key=lambda p: p.stat().st_mtime)
        dest_folder = Path(target["folder"])
        dest_folder.mkdir(parents=True, exist_ok=True)
        dest = dest_folder / target["file_name"]

        if dest.exists():
            if get_file_sha256(dest) == get_file_sha256(latest):
                logs.append(
                    f"ملاحظة: [{target['name']}] الملف الموجود في التحميلات مطابق تماماً للملف الحالي."
                )
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            bak_path = backup_dir / f"{dest.stem}_old_{stamp}.bin"
            shutil.copy2(dest, bak_path)

        shutil.copy2(latest, dest)
        dt_str = datetime.fromtimestamp(latest.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        logs.append(f"تم استيراد: {latest.name} -> {target['name']} ({dt_str})")

    return logs


def list_backups(backup_dir: Path | str) -> list[Path]:
    """يعيد قائمة النسخ الاحتياطية مرتبة من الأحدث للأقدم."""
    b_dir = Path(backup_dir)
    if not b_dir.exists():
        return []
    files = [p for p in b_dir.iterdir() if p.is_file() and p.suffix.lower() == ".bin"]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup(backup_file: Path, targets: list[dict[str, Any]]) -> str:
    """يسترجع نسخة احتياطية إلى مكان الملف الأصلي."""
    for target in targets:
        base = Path(target["file_name"]).stem
        if backup_file.name.lower().startswith(base.lower()):
            dest = Path(target["folder"]) / target["file_name"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_file, dest)
            return f"تم استرجاع النسخة: {backup_file.name} -> {target['name']}"
    raise ValueError("لم يتم التعرف على الملف الأصلي لهذه النسخة.")


def get_removable_drives() -> list[Path]:
    """يعيد قائمة فلاشات USB الموصلة والجاهزة على ويندوز."""
    if os.name != "nt":
        return []
    drives: list[Path] = []
    kernel32 = ctypes.windll.kernel32
    bitmask = kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if bitmask & (1 << i):
            root = f"{letter}:\\"
            if kernel32.GetDriveTypeW(root) == DRIVE_REMOVABLE and Path(root).exists():
                drives.append(Path(root))
    return drives


def copy_targets_to_usb(usb_root: Path, targets: list[dict[str, Any]]) -> tuple[Path, list[str]]:
    """ينسخ ملفات القنوات إلى فولدر منظم على الفلاشة."""
    dest_dir = usb_root / "ملفات قنوات أبو عمار"
    dest_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []

    for target in targets:
        src = Path(target["folder"]) / target["file_name"]
        if not src.exists():
            continue
        status = get_file_status_info(target)
        safe_date = status["date_text"].replace("/", "-")
        tag = get_short_tag(target)
        out_name = f"{tag}_AbouAmmar_{safe_date}.bin"
        shutil.copy2(src, dest_dir / out_name)
        logs.append(f"تم النسخ للفلاشة: {out_name}")

    return dest_dir, logs
