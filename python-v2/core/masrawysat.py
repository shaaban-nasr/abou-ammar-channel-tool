"""تسجيل الدخول والتحميل التلقائي لملفات القنوات من موقع مصراوي سات.

التفاعل يتم عبر جلسة requests تحمل كوكيز تسجيل الدخول:
1) POST إلى login.php باسم المستخدم وMD5 كلمة المرور.
2) GET صفحة الملف لاستخراج رمز CSRF.
3) POST بنموذج التحميل، ثم التحقق من الهيدر db15S قبل الاستبدال.
"""

from __future__ import annotations

import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from core.bin_patcher import MAGIC_HEADER

LOGIN_URL = "https://masrawysat.com/vb/login.php?do=login"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


def _md5_hex(text: str) -> str:
    """يحسب MD5 بنص صغير (vBulletin يستعمل MD5 لتسجيل الدخول)."""
    return hashlib.md5(text.encode("utf-8")).hexdigest().lower()


def login_masrawysat(username: str, plain_password: str) -> requests.Session:
    """يسجّل الدخول إلى مصراوي سات ويعيد جلسة جاهزة للتحميل.

    Args:
        username: اسم المستخدم أو البريد.
        plain_password: كلمة المرور (تُحوّل لـ MD5 ولا تُرسل كنص صريح).

    Returns:
        كائن requests.Session يحتوي على كوكيز الجلسة المسجّلة.

    Raises:
        ValueError: لو ردّ الموقع يحتوي على رسالة خطأ في البيانات.
        requests.HTTPError: لو فشل الطلب على مستوى HTTP.
    """
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    md5_hex = _md5_hex(plain_password)
    body = {
        "vb_login_username": username,
        "vb_login_password": "",
        "vb_login_md5password": md5_hex,
        "vb_login_md5password_utf": md5_hex,
        "cookieuser": "1",
        "do": "login",
        "securitytoken": "guest",
        "s": "",
        "url": "https://masrawysat.com/",
    }

    resp = session.post(LOGIN_URL, data=body, timeout=25)
    resp.raise_for_status()
    if re.search(
        r"خاطئ|غير صحيح|invalid|wrong|you have entered an invalid",
        resp.text,
        flags=re.IGNORECASE,
    ):
        raise ValueError("فشل تسجيل الدخول: اسم المستخدم أو كلمة المرور غير صحيحة.")
    return session


def download_ms_file(
    session: requests.Session,
    target: dict[str, Any],
    backup_dir: Path | str,
) -> str:
    """يحمّل ملف القنوات من صفحة الهدف ويتحقق من صيغته db15S قبل الاستبدال.

    الخطوات:
    1) يجلب صفحة التحميل ويستخرج رمز CSRF.
    2) يرسل طلب التحميل (POST) بنفس الجلسة المسجّلة.
    3) يرفض الملف لو صغير جداً أو مش بادئاً بـ b"db15S" (لتفادي حفظ صفحة خطأ).
    4) ياخد نسخة احتياطية للملف القديم ثم يكتب الملف الجديد.

    Args:
        session: جلسة مسجّلة من login_masrawysat.
        target: قاموس أحد الأهداف من config.json (url / folder / file_name).
        backup_dir: مجلد النسخ الاحتياطية.

    Returns:
        رسالة تأكيد فيها اسم الهدف وحجم الملف بالـ KB.

    Raises:
        PermissionError: لو الموقع طلب تسجيل الدخول أو انتهت الجلسة.
        ValueError: لو الملف المحمّل غير صالح.
    """
    url = target["url"]
    page = session.get(url, timeout=25)
    page.raise_for_status()

    if re.search(r"<title>\s*تسجيل الدخول", page.text):
        raise PermissionError("انتهت الجلسة أو لم يتم تسجيل الدخول على مصراوي سات.")

    csrf_match = re.search(r'name="csrf"\s+value="([^"]*)"', page.text)
    csrf = csrf_match.group(1) if csrf_match else ""

    form = {
        "do": "dl",
        "csrf": csrf,
        "lang": "ar",
        "ns": "kash",
        "ord": "def",
        "base": "0",
        "ms": "n",
        "cat_ids": "",
        "del_cats": "",
    }

    dl = session.post(url, data=form, timeout=45)
    dl.raise_for_status()
    data = dl.content

    if len(data) < 1024:
        raise ValueError(f"الملف المحمّل صغير جداً ({len(data)} بايت).")

    if data[:5] != MAGIC_HEADER:
        peek = data[:200].decode("utf-8", errors="ignore")
        if re.search(r"تسجيل الدخول|login", peek, flags=re.IGNORECASE):
            raise PermissionError(
                "الموقع طلب تسجيل الدخول عند التحميل (تحقق من العضوية أو بيانات الحساب)."
            )
        raise ValueError("الملف المحمّل ليس بصيغة db15S (تأكد من إعدادات التحميل على الموقع).")

    folder = Path(target["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / target["file_name"]

    if dest.exists():
        bak_root = Path(backup_dir)
        bak_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak_path = bak_root / f"{dest.stem}_old_{stamp}.bin"
        shutil.copy2(dest, bak_path)

    dest.write_bytes(data)
    kb = round(len(data) / 1024, 1)
    return f"تم التحميل المباشر: {target['name']} ({kb} KB)"
