# Abou Ammar Satellite Center - أداة أبو عمار لملفات القنوات

أداة لمركز **ساتلايت أبو عمار** لتحديث ملفات قنوات رسيفرات Sunplus وتطبيق بصمة المركز بشكل آمن ومنظم.

هذا الريبو فيه إصدارين:

## v2 (Python + PySide6) — الإصدار المختصر الجديد
المجلد: [python-v2/](./python-v2)

واجهة مينيمالية عاجية/ذهبية:
- 3 بطاقات حالة صغيرة (DK / Vanilla V1 / Vanilla V2)
- 4 سطور بصمة + معاينة حية لشاشة الرسيفر
- 3 أزرار رئيسية: **تحديث تلقائي + بصمة** / **وضع البصمة للحالي** / **نسخ للفلاشة USB**
- شريط حالة مختصر
- زر ⚙ للإعدادات (حساب مصراوي سات، مجلد التحميلات، سحب من التحميلات، استرجاع نسخة، فتح الروابط، فولدر القنوات، المظهر)

### تشغيل v2
`powershell
cd python-v2
pip install -r requirements.txt
python main.py
`
أو تشغيل python-v2\run.bat مباشرة.

CLI:
`powershell
python python-v2\main.py --pull-downloads
python python-v2\main.py --apply-only --dry-run
`

## v1 (PowerShell / WPF) — الإصدار الأصلي
الملفات: AbouAmmar_Tool.ps1 + Launcher.cs

واجهة WPF داكنة (Navy + Gold) مع تحميل تلقائي من مصراوي سات، وضع البصمة، سحب من التحميلات، نسخ للفلاشة، واسترجاع النسخ الاحتياطية.

### تشغيل v1
`powershell
powershell -ExecutionPolicy Bypass -File .\AbouAmmar_Tool.ps1
`

## ملاحظات أمان
- بيانات حساب مصراوي سات تُحفظ مشفرة محلياً (Windows DPAPI) ولا تُرفع للريبو.
- الأداة تأخذ نسخة احتياطية قبل تعديل ملفات القنوات.

## Author
Shaaban Nasr (أبو عمار)
