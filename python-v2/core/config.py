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
    """يحوّل المسار المخزّن إلى مسار صالح على الجهاز الحالي.

    - يستبدل العنصر النائب {DOWNLOADS} بمجلد التحميلات الفعلي.
    - لو القرص المكتوب في المسار غير موجود (مثلاً نقل المشروع لجهاز تاني)،
      يرجع لمسار افتراضي داخل مجلد التحميلات / AbouAmmarChannels / subfolder.

    Args:
        raw: المسار الخام من config.json (قد يكون فارغاً أو يحتوي {DOWNLOADS}).
        downloads_root: جذر مجلد التحميلات على هذا الجهاز.
        subfolder: اسم المجلد الافتراضي عند تعذّر استخدام المسار الأصلي.

    Returns:
        مسار نصي آمن يمكن استخدامه على الجهاز الحالي.
    """
    if not raw:
        return str(downloads_root / "AbouAmmarChannels" / subfolder)
    expanded = raw.replace("{DOWNLOADS}", str(downloads_root))
    p = Path(expanded)
    # فحص وجود القرص (D: مثلاً) قبل اعتماد المسار
    if p.drive and not Path(p.drive + "\\").exists():
        return str(downloads_root / "AbouAmmarChannels" / subfolder)
    return str(p)


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """يقرأ config.json ويضمن أن كل المسارات صالحة على الجهاز الحالي.

    Args:
        path: مسار ملف الإعدادات (افتراضياً بجانب main.py).

    Returns:
        قاموس الإعدادات بعد تصحيح downloads_dir و backup_dir ومجلدات الأهداف.

    Raises:
        FileNotFoundError: لو ملف config.json غير موجود.
    """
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
    # تصحيح مسار كل ملف قنوات مستهدف بشكل مستقل
    for target in cfg.get("targets", []):
        target["folder"] = _expand_portable_path(
            target.get("folder", ""), downloads_root, target.get("name", "channels")
        )
    return cfg


def save_config(cfg: dict[str, Any], path: Path = CONFIG_PATH) -> None:
    """يحفظ الإعدادات في config.json بترميز UTF-8 منسّق (بدون ASCII escaping).

    Args:
        cfg: قاموس الإعدادات المراد حفظه.
        path: مسار الملف اللي هيُكتب فيه.
    """
    text = json.dumps(cfg, ensure_ascii=False, indent=4)
    path.write_text(text, encoding="utf-8")


def get_downloads_dir(cfg: dict[str, Any]) -> Path:
    """يعيد مجلد التحميلات المحدد في الإعدادات، أو افتراضي المستخدم، أو المنزل.

    Args:
        cfg: قاموس الإعدادات.

    Returns:
        كائن Path لمجلد تحميلات موجود فعلياً.
    """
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
    """يحدد اسماً مختصراً لملف القنوات عند نسخه للفلاشة USB.

    Args:
        target: قاموس أحد الأهداف من config.json (يُقرأ منه file_name).

    Returns:
        'VanillaV2' أو 'VanillaV1' أو 'DK' حسب اسم الملف.
    """
    name = target.get("file_name", "")
    if "V2" in name:
        return "VanillaV2"
    if "V1" in name:
        return "VanillaV1"
    return "DK"


def get_file_sha256(path: Path | str) -> str:
    """يحسب بصمة SHA-256 للملف على دفعات لتجنب تحميل ملفات كبيرة كلها في الذاكرة.

    تُستخدم لمقارنة ملف التحميلات بالملف الحالي ومنع النسخ المكرر.

    Args:
        path: مسار الملف المطلوب حساب البصمة له.

    Returns:
        البصمة بحروف كبيرة، أو سلسلة فارغة لو الملف غير موجود.
    """
    p = Path(path)
    if not p.exists():
        return ""
    sha = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest().upper()
