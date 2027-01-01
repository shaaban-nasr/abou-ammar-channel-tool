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

DRIVE_REMOVABLE = 2  # قيمة GetDriveTypeW للأقراص القابلة للإزالة (USB)


def pull_from_downloads(cfg: dict[str, Any], downloads_dir: Path | str) -> list[str]:
    """يسحب أحدث ملف مطابق لكل هدف من مجلد التحميلات إلى مجلد القنوات.

    لكل هدف:
    - يبحث بالـ match_pattern عن كل الملفات المطابقة في جذر التحميلات.
    - يختار الأحدث حسب وقت التعديل (mtime).
    - لو الملف الحالي مطابق تماماً (SHA-256) يسجّل ملاحظة، ومع ذلك ياخد
      نسخة احتياطية قبل الاستبدال.

    Args:
        cfg: قاموس الإعدادات (targets / backup_dir).
        downloads_dir: مسار مجلد التحميلات.

    Returns:
        قائمة رسائل لُخّص نتيجة كل هدف.
    """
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

        # أحدث ملف حسب وقت التعديل
        latest = max(matches, key=lambda p: p.stat().st_mtime)
        dest_folder = Path(target["folder"])
        dest_folder.mkdir(parents=True, exist_ok=True)
        dest = dest_folder / target["file_name"]

        if dest.exists():
            if get_file_sha256(dest) == get_file_sha256(latest):
                logs.append(
                    f"ملاحظة: [{target['name']}] الملف الموجود في التحميلات مطابق تماماً للملف الحالي."
                )
            # نسخة احتياطية للملف القديم قبل استبداله
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            bak_path = backup_dir / f"{dest.stem}_old_{stamp}.bin"
            shutil.copy2(dest, bak_path)

        shutil.copy2(latest, dest)
        dt_str = datetime.fromtimestamp(latest.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        logs.append(f"تم استيراد: {latest.name} -> {target['name']} ({dt_str})")

    return logs


def list_backups(backup_dir: Path | str) -> list[Path]:
    """يعيد قائمة ملفات النسخ الاحتياطية .bin مرتّبة من الأحدث للأقدم.

    Args:
        backup_dir: مجلد النسخ الاحتياطية.

    Returns:
        قائمة كائنات Path (فارغة لو المجلد غير موجود).
    """
    b_dir = Path(backup_dir)
    if not b_dir.exists():
        return []
    files = [p for p in b_dir.iterdir() if p.is_file() and p.suffix.lower() == ".bin"]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup(backup_file: Path, targets: list[dict[str, Any]]) -> str:
    """يسترجع نسخة احتياطية إلى مكان الملف الأصلي لها.

    يطابق اسم النسخة مع بداية اسم الملف المستهدف (لأن النسخ تُسمّى
    `{stem}_{timestamp}.bin` أو `{stem}_old_{timestamp}.bin`).

    Args:
        backup_file: مسار النسخة الاحتياطية المختارة.
        targets: قائمة الأهداف من config.json.

    Returns:
        رسالة تأكيد باسم الهدف اللي اتسترجع له.

    Raises:
        ValueError: لو ما اتعرفش أي هدف يطابق اسم النسخة.
    """
    for target in targets:
        base = Path(target["file_name"]).stem
        if backup_file.name.lower().startswith(base.lower()):
            dest = Path(target["folder"]) / target["file_name"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_file, dest)
            return f"تم استرجاع النسخة: {backup_file.name} -> {target['name']}"
    raise ValueError("لم يتم التعرف على الملف الأصلي لهذه النسخة.")


def get_removable_drives() -> list[Path]:
    """يعيد قائمة فلاشات USB الموصلة والجاهزة على ويندوز.

    يستخدم GetLogicalDrives ثم يفلتر الأقراص التي نوعها DRIVE_REMOVABLE.

    Returns:
        قائمة جذور الأقراص (مثل Path('E:\\'))، و lists فارغة على غير ويندوز.
    """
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
    """ينسخ ملفات القنوات الجاهزة إلى فولدر منظّم على الفلاشة.

    اسم الملف الناتج: `{Tag}_AbouAmmar_{تاريخ_الملف}.bin`
    مثال: `DK_AbouAmmar_15-06-2026.bin`

    Args:
        usb_root: جذر الفلاشة المختارة.
        targets: قائمة الأهداف من config.json.

    Returns:
        زوج (مسار الفولدر على الفلاشة، قائمة رسائل الملفات المنسوخة).
    """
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
