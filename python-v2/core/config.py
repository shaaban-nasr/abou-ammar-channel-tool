"""إدارة الإعدادات (config.json) والمسارات وبصمة الملفات SHA-256."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"
ASSETS_DIR = BASE_DIR / "assets"


def _expand_portable_path(raw: str, downloads_root: Path, subfolder: str) -> str:
    """يحوّل {DOWNLOADS} إلى مجلد التحميلات الحالي، ويعالج الأقراص غير الموجودة."""
    if not raw:
        return str(downloads_root / "AbouAmmarChannels" / subfolder)
    expanded = raw.replace("{DOWNLOADS}", str(downloads_root))
    p = Path(expanded)
    if p.drive and not Path(p.drive + "\\").exists():
        return str(downloads_root / "AbouAmmarChannels" / subfolder)
    return str(p)


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """يقرأ ملف الإعدادات config.json ويضمن صلاحية المسارات على أي جهاز."""
    if not path.exists():
        raise FileNotFoundError(f"ملف الإعدادات غير موجود: {path}")
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))

    downloads_root = Path.home() / "Downloads"
    cfg["downloads_dir"] = _expand_portable_path(
        cfg.get("downloads_dir", ""), downloads_root, ""
    ).rstrip("\\/")
    if not cfg["downloads_dir"] or not Path(cfg["downloads_dir"]).exists():
        cfg["downloads_dir"] = str(downloads_root)

    cfg["backup_dir"] = _expand_portable_path(
        cfg.get("backup_dir", ""), downloads_root, "_نسخ_أصلية_قبل_التعديل"
    )
    for target in cfg.get("targets", []):
        target["folder"] = _expand_portable_path(
            target.get("folder", ""), downloads_root, target.get("name", "channels")
        )
    return cfg


def save_config(cfg: dict[str, Any], path: Path = CONFIG_PATH) -> None:
    """يحفظ الإعدادات في config.json بترميز UTF-8 منسّق."""
    text = json.dumps(cfg, ensure_ascii=False, indent=4)
    path.write_text(text, encoding="utf-8")


def get_downloads_dir(cfg: dict[str, Any]) -> Path:
    """يعيد فولدر التحميلات المحدد أو الفولدر الافتراضي للمستخدم."""
    configured = cfg.get("downloads_dir", "")
    if configured:
        p = Path(configured)
        if p.exists():
            return p
    default_dl = Path.home() / "Downloads"
    if default_dl.exists():
        return default_dl
    return Path.home()


def get_short_tag(target: dict[str, Any]) -> str:
    """يحدد اسماً مختصراً لملف القنوات عند النسخ للفلاشة."""
    name = target.get("file_name", "")
    if "V2" in name:
        return "VanillaV2"
    if "V1" in name:
        return "VanillaV1"
    return "DK"


def get_file_sha256(path: Path | str) -> str:
    """يحسب بصمة SHA-256 للملف للمقارنة ومنع التكرار."""
    p = Path(path)
    if not p.exists():
        return ""
    sha = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest().upper()
