"""قراءة وتعديل بصمة ملفات القنوات (db15S) بترميز ISO-8859-6.

بنية ملف القنوات:
- أول 5 بايتات هي الهيدر السحري b"db15S".
- سجلات البصمة الخمسة: 0x1B61 .. 0x1B65، كل سجل يحتوي على بادئة ثم نص بطول ثابت 41 بايت.
- الأسطر الأربعة الأولى (0x1B61..0x1B64) هي نصوص البصمة القابلة للتعديل.
- السجل 0x1B65 يحتوي على التاريخ الأصلي للملف ويُترك دون تعديل.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

ENCODING = "iso-8859-6"
MAGIC_HEADER = b"db15S"
SLOT_LEN = 41
MAX_LINE_BYTES = SLOT_LEN - 1  # 40 بايت كحد أقصى لكل سطر (البايت الأخير 0x00 فاصل)


def find_signature_record(data: bytes | bytearray, b0: int, b1: int) -> int:
    """يبحث عن بداية سجل البصمة في بايتات الملف.

    نمط السجل هو بايتان للرقم (مثل 0x61 0x1B) متبوعان بـ 0x46 0x00.

    Args:
        data: محتوى ملف القنوات كبايتات.
        b0: البايت الأول من رقم السجل (مثلاً 0x61).
        b1: البايت الثاني من رقم السجل (مثلاً 0x1B).

    Returns:
        فهرس بداية السجل، أو -1 لو مش موجود أو الملف قصير جداً.
    """
    pattern = bytes((b0, b1, 0x46, 0x00))
    idx = data.find(pattern)
    if idx != -1 and idx < len(data) - 6:
        return idx
    return -1


def find_name_slot(data: bytes | bytearray, rec_start: int, max_scan: int) -> int:
    """يبحث داخل السجل عن بداية خانة اسم القناة/النص.

    يجرّب نمطين:
    1) البادئة 0x01 0x01/0x02 0x02 (اسم عربي مسبوق بعلامات تنسيق).
    2) البادئة 0x01 0x01 ثم بايت نصي قابل للطباعة (>= 0x20، مثل "Test").

    Args:
        data: محتوى الملف.
        rec_start: فهرس بداية السجل.
        max_scan: أقصى مسافة بحث للأمام داخل السجل.

    Returns:
        فهرس أول بايت من النص، أو -1 لو ما اتلاقاش.
    """
    limit = min(len(data) - 42, rec_start + max_scan)
    for i in range(rec_start + 30, limit + 1):
        if data[i] == 0x01 and data[i + 1] in (0x01, 0x02) and data[i + 2] == 0x02:
            return i + 3
    for i in range(rec_start + 30, limit + 1):
        if data[i] == 0x01 and data[i + 1] == 0x01 and data[i + 2] >= 0x20:
            return i + 3
    return -1


def get_bin_file_date(data: bytes | bytearray) -> str | None:
    """يقرأ تاريخ الملف الأصلي من السجل 0x1B65 بدون أي تعديل.

    يعتمد على نفس الإزاحة (pfx_rel) اللي اتحسبت في السجل 0x1B63
    لأن السجلات الخمسة متطابقة البنية.

    Args:
        data: محتوى ملف القنوات.

    Returns:
        نص التاريخ (مثل '15/06/2026')، أو None لو تعذّر قراءته.
    """
    idx63 = find_signature_record(data, 0x63, 0x1B)
    idx64 = find_signature_record(data, 0x64, 0x1B)
    idx65 = find_signature_record(data, 0x65, 0x1B)
    if idx63 < 0 or idx64 < 0 or idx65 < 0:
        return None

    rec_len = idx64 - idx63
    n63 = find_name_slot(data, idx63, min(64, rec_len))
    if n63 < 0:
        return None

    # حساب بُعد البادئة بالنسبة لبداية السجل وتطبيقه على سجل التاريخ
    pfx_rel = (n63 - 1) - idx63
    d_start = idx65 + pfx_rel + 1
    d_end = d_start
    # النص ينتهي عند أول بايت صفر أو بحد أقصى 40 بايت
    while d_end < d_start + MAX_LINE_BYTES and d_end < len(data) and data[d_end] != 0:
        d_end += 1

    if d_end <= d_start:
        return None
    return data[d_start:d_end].decode(ENCODING, errors="replace").strip()


def encode_line_length(text: str) -> int:
    """يحسب عدد البايتات الفعلي للنص بترميز ISO-8859-6 (لبطاقة العدّاد في الواجهة).

    Args:
        text: النص المراد قياسه.

    Returns:
        عدد البايتات بعد الترميز (الأحرف غير المدعومة تُستبدل).
    """
    return len(text.encode(ENCODING, errors="replace"))


def patch_bin_signature(
    file_path: Path | str,
    backup_dir: Path | str,
    line1: str,
    line2: str,
    line3: str,
    line4: str,
    dry_run: bool = False,
) -> str:
    """يطبّق البصمة الخماسية على الملف مع ترك التاريخ (0x1B65) كما هو.

    الخطوات:
    1) يتحقق من الهيدر والسجلات الأربعة وبداية خانة النص.
    2) يترمّز الأسطر الأربعة بـ ISO-8859-6 ويتأكد إن كل سطر <= 40 بايت.
    3) يأخذ نسخة احتياطية قبل التعديل (إلا لو dry_run).
    4) يصفّر خانة كل سطر ثم يكتب النص الجديد متبوعاً بأصفار، ويحفظ الملف.

    Args:
        file_path: مسار ملف القنوات (.bin).
        backup_dir: مجلد حفظ النسخ الاحتياطية.
        line1..line4: نصوص البصمة الأربعة.
        dry_run: لو True يحسب النتيجة بدون ما يكتب أي حاجة على القرص.

    Returns:
        رسالة نصية تُلخّص النتيجة أو سبب الفشل/التخطي.
    """
    fp = Path(file_path)
    if not fp.exists():
        return f"تخطّي: الملف غير موجود -> {fp}"

    data = bytearray(fp.read_bytes())
    if len(data) < 64:
        return f"خطأ: حجم الملف صغير جداً -> {fp.name}"

    magic = bytes(data[:5])
    if magic != MAGIC_HEADER:
        magic_text = magic.decode("ascii", errors="replace")
        return f"خطأ: هيدر غير مدعوم ({magic_text}) في {fp.name}"

    # تحديد مواقع السجلات الخمسة
    idx61 = find_signature_record(data, 0x61, 0x1B)
    idx62 = find_signature_record(data, 0x62, 0x1B)
    idx63 = find_signature_record(data, 0x63, 0x1B)
    idx64 = find_signature_record(data, 0x64, 0x1B)
    idx65 = find_signature_record(data, 0x65, 0x1B)

    if min(idx61, idx62, idx63, idx64) < 0:
        return f"تحذير: لم يتم العثور على جميع سجلات البصمة (0x1B61..0x1B64) في {fp.name}"

    rec_len = idx64 - idx63
    n63 = find_name_slot(data, idx63, min(64, rec_len))
    if n63 < 0:
        return f"خطأ: لم يتم العثور على بداية اسم القناة (0x02) في {fp.name}"

    # الإزاحة الثابتة لبداية النص داخل أي سجل من الخمسة
    pfx_rel = (n63 - 1) - idx63

    # ترميز الأسطر الأربعة والتحقق من الطول
    b_lines = []
    for text in (line1, line2, line3, line4):
        try:
            encoded = text.encode(ENCODING)
        except UnicodeEncodeError:
            return f"خطأ: النص '{text}' يحتوي على أحرف غير مدعومة في ترميز ISO-8859-6."
        if len(encoded) > MAX_LINE_BYTES:
            return f"خطأ: أحد السطور أطول من {MAX_LINE_BYTES} بايت!"
        b_lines.append(encoded)

    # نسخة احتياطية قبل التعديل (خارج وضع التجربة فقط)
    if not dry_run:
        bak_root = Path(backup_dir)
        bak_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak_path = bak_root / f"{fp.stem}_{stamp}.bin"
        shutil.copy2(fp, bak_path)

    orig_len = len(data)
    for rec_idx, encoded in zip((idx61, idx62, idx63, idx64), b_lines):
        pfx_pos = rec_idx + pfx_rel
        txt_pos = pfx_pos + 1
        data[pfx_pos] = 0x02  # بادئة السطر الجديد
        data[txt_pos : txt_pos + SLOT_LEN] = b"\x00" * SLOT_LEN  # تنظيف القديم
        data[txt_pos : txt_pos + len(encoded)] = encoded  # كتابة النص الجديد

    file_date = get_bin_file_date(data) or "غير موجود"

    # عدّ بقايا نصوص مصراوي/ماسراوي داخل الملف للإبلاغ عنها
    check_str = data.decode(ENCODING, errors="ignore")
    old_hits = len(re.findall(r"masrawysat|مصراو", check_str, flags=re.IGNORECASE))

    if not dry_run:
        fp.write_bytes(data)

    mode_tag = "[تجربة] " if dry_run else ""
    return (
        f"{mode_tag}تم: {fp.name} | الحجم={len(data)}/{orig_len} | "
        f"بقايا مصراوي={old_hits} | تاريخ الملف='{file_date}'"
    )


def get_file_status_info(target: dict[str, Any]) -> dict[str, Any]:
    """يعيد حالة ملف القنوات لعرضها في بطاقة الحالة بالواجهة.

    الحالات:
    - missing: الملف غير موجود.
    - stale: عمر الملف >= 30 يوماً (حسب تاريخ الملف الداخلي أو تاريخ التعديل).
    - ok: الملف حديث.

    Args:
        target: قاموس أحد الأهداف من config.json.

    Returns:
        قاموس فيه: state, info (نص العرض), date_text, age_days.
    """
    fp = Path(target["folder"]) / target["file_name"]
    if not fp.exists():
        return {
            "state": "missing",
            "info": "غير موجود",
            "date_text": "--/--/----",
            "age_days": -1,
        }

    stat = fp.stat()
    kb = round(stat.st_size / 1024, 1)
    file_date = get_bin_file_date(fp.read_bytes())

    now = datetime.now()
    modified = datetime.fromtimestamp(stat.st_mtime)
    age_days = (now - modified).total_seconds() / 86400

    # لو التاريخ الداخلي بصيغة يوم/شهر/سنة نفضّله على تاريخ تعديل الملف
    if file_date and re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", file_date):
        try:
            dt = datetime.strptime(file_date, "%d/%m/%Y")
            age_days = (now - dt).total_seconds() / 86400
        except ValueError:
            pass

    state = "stale" if age_days >= 30 else "ok"
    age_label = "  ⚠ يحتاج تحديث" if age_days >= 30 else ""
    dt_show = file_date or modified.strftime("%d/%m/%Y")

    return {
        "state": state,
        "info": f"{kb} KB  •  تاريخ: {dt_show}{age_label}",
        "date_text": dt_show,
        "age_days": int(age_days),
    }
