"""تخزين بيانات حساب مصراوي سات محلياً ومشفرة عبر Windows DPAPI."""

from __future__ import annotations

import base64
import ctypes
import json
import os
from ctypes import wintypes
from pathlib import Path


def get_cred_file_path() -> Path:
    """مسار ملف البيانات المشفّرة داخل %APPDATA%\\AbouAmmarTool."""
    appdata = os.environ.get("APPDATA") or str(Path.home())
    folder = Path(appdata) / "AbouAmmarTool"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "ms_cred_py.dat"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(raw: bytes) -> bytes:
    """يشفّر البيانات باستخدام Windows DPAPI للمستخدم الحالي فقط."""
    if os.name != "nt":
        return raw
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    ):
        raise OSError("فشل تشفير كلمة المرور عبر Windows DPAPI.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(encrypted: bytes) -> bytes:
    """يفك تشفير البيانات المحفوظة عبر Windows DPAPI."""
    if os.name != "nt":
        return encrypted
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(encrypted, len(encrypted))
    in_blob = _DATA_BLOB(len(encrypted), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    ):
        raise OSError("فشل فك تشفير كلمة المرور.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def save_ms_credentials(username: str, plain_password: str) -> None:
    """يحفظ اسم المستخدم وكلمة المرور مشفّرة محلياً."""
    enc_bytes = _dpapi_protect(plain_password.encode("utf-8"))
    payload = {
        "user": username,
        "pass": base64.b64encode(enc_bytes).decode("ascii"),
    }
    get_cred_file_path().write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def load_ms_credentials() -> tuple[str, str] | None:
    """يعيد (username, password) أو None إن لم يوجد حساب محفوظ."""
    path = get_cred_file_path()
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        user = str(obj.get("user", "")).strip()
        enc_b64 = obj.get("pass", "")
        if not user or not enc_b64:
            return None
        plain = _dpapi_unprotect(base64.b64decode(enc_b64)).decode("utf-8")
        return user, plain
    except Exception:
        return None


def clear_ms_credentials() -> None:
    """يحذف ملف بيانات الحساب المحفوظ."""
    path = get_cred_file_path()
    if path.exists():
        path.unlink()
