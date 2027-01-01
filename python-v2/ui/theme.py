"""ثيمات الواجهة المختصرة: عاجي وذهبي (افتراضي) وكحلي وذهبي."""

from __future__ import annotations

_IVORY = {
    "bg": "#F5F1EB",
    "card": "#FFFFFF",
    "card_border": "#EAE3D8",
    "text": "#1E1B18",
    "muted": "#8A8175",
    "accent": "#C89B54",
    "accent_text": "#B0833E",
    "input_bg": "#F9F6F1",
    "input_border": "#E5DDD0",
    "primary_bg": "#1E1B18",
    "primary_hover": "#322D28",
    "primary_press": "#12100E",
    "primary_fg": "#FFFFFF",
    "osd_bg": "#1E1B18",
    "osd_row": "#2A2622",
    "osd_row_hi": "#362F24",
    "osd_title": "#E8C47E",
    "osd_text": "#FFFFFF",
    "osd_num": "#8A8175",
    "strip_text": "#3A352F",
    "ok": "#10B981",
    "warn": "#C89B54",
    "err": "#DC2626",
}

_NAVY = {
    "bg": "#0F172A",
    "card": "#16213A",
    "card_border": "#27354F",
    "text": "#F1E9D8",
    "muted": "#94A3B8",
    "accent": "#D4A44C",
    "accent_text": "#E8C47E",
    "input_bg": "#1E2B45",
    "input_border": "#354462",
    "primary_bg": "#D4A44C",
    "primary_hover": "#E0B25E",
    "primary_press": "#BE9040",
    "primary_fg": "#121826",
    "osd_bg": "#0B1220",
    "osd_row": "#172238",
    "osd_row_hi": "#26314A",
    "osd_title": "#E8C47E",
    "osd_text": "#F8F4EA",
    "osd_num": "#94A3B8",
    "strip_text": "#D8D2C5",
    "ok": "#10B981",
    "warn": "#D4A44C",
    "err": "#F87171",
}


def _build_qss(c: dict[str, str]) -> str:
    """يبني ورقة تنسيق QSS كاملة من لوحة ألوان واحدة.

    Args:
        c: قاموس ألوان الثيم (خلفية، بطاقات، نص، ذهبي، معاينة داكنة...).

    Returns:
        نص QSS يُطبّق على QApplication.
    """
    return f"""
QWidget {{
    background-color: {c['bg']};
    color: {c['text']};
    font-family: "Segoe UI";
    font-size: 13px;
}}

QFrame#Card, QFrame#StatusCard, QFrame#StatusStrip {{
    background-color: {c['card']};
    border: 1px solid {c['card_border']};
    border-radius: 14px;
}}
QFrame#Hairline {{
    background-color: {c['accent']};
    border: none;
}}

QLabel {{ background-color: transparent; }}
QLabel#AppTitle {{ color: {c['text']}; font-size: 16px; font-weight: 700; }}
QLabel#AppSubtitle {{ color: {c['muted']}; font-size: 11px; }}
QLabel#ClockText {{
    color: {c['muted']};
    font-family: "Consolas", "Segoe UI";
    font-size: 12px;
    font-weight: 600;
}}
QLabel#CardTitle {{ color: {c['text']}; font-size: 12.5px; font-weight: 700; }}
QLabel#SectionTitle {{ color: {c['text']}; font-size: 13px; font-weight: 700; }}
QLabel#AccentNote {{ color: {c['accent_text']}; font-size: 11px; font-weight: 600; }}
QLabel#MutedText {{ color: {c['muted']}; font-size: 11.5px; }}
QLabel#CounterText {{
    color: {c['accent_text']};
    font-family: "Consolas", "Segoe UI";
    font-size: 11px;
    font-weight: 600;
}}
QLabel#StripText {{ color: {c['strip_text']}; font-size: 12px; }}

QLabel#StatusDot[state="ok"], QLabel#StripDot[level="ok"] {{ color: {c['ok']}; font-size: 11px; }}
QLabel#StatusDot[state="stale"], QLabel#StripDot[level="warn"] {{ color: {c['warn']}; font-size: 11px; }}
QLabel#StatusDot[state="missing"], QLabel#StripDot[level="err"] {{ color: {c['err']}; font-size: 11px; }}
QLabel#StatusDot, QLabel#StripDot {{ color: {c['ok']}; font-size: 11px; }}

QFrame#OsdPreview {{
    background-color: {c['osd_bg']};
    border: 1px solid {c['accent']};
    border-radius: 14px;
}}
QFrame#OsdRow {{ background-color: {c['osd_row']}; border-radius: 8px; }}
QFrame#OsdRowHighlight {{
    background-color: {c['osd_row_hi']};
    border: 1px solid {c['accent']};
    border-radius: 8px;
}}
QLabel#OsdTitle {{ color: {c['osd_title']}; font-size: 11.5px; font-weight: 700; }}
QLabel#OsdNum {{ color: {c['osd_num']}; font-size: 11px; font-family: "Consolas", "Segoe UI"; }}
QLabel#OsdText {{ color: {c['osd_text']}; font-size: 13px; font-weight: 600; }}
QLabel#OsdTextHighlight {{ color: {c['osd_title']}; font-size: 13px; font-weight: 700; }}
QLabel#OsdDate {{ color: {c['osd_num']}; font-size: 12px; font-weight: 400; }}

QLineEdit, QComboBox {{
    background-color: {c['input_bg']};
    color: {c['text']};
    border: 1px solid {c['input_border']};
    border-radius: 10px;
    padding: 7px 11px;
    font-size: 13px;
    selection-background-color: {c['accent']};
    selection-color: #FFFFFF;
}}
QLineEdit:hover, QComboBox:hover {{ border-color: {c['accent']}; }}
QLineEdit:focus, QComboBox:focus {{ border: 1.5px solid {c['accent']}; }}

QPushButton {{
    font-family: "Segoe UI";
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton#PrimaryPill, QPushButton#PrimaryGreen {{
    background-color: {c['primary_bg']};
    color: {c['primary_fg']};
    border: none;
    border-radius: 12px;
    padding: 11px 18px;
}}
QPushButton#PrimaryPill:hover, QPushButton#PrimaryGreen:hover {{ background-color: {c['primary_hover']}; }}
QPushButton#PrimaryPill:pressed, QPushButton#PrimaryGreen:pressed {{ background-color: {c['primary_press']}; }}
QPushButton#PrimaryPill:disabled {{ background-color: {c['muted']}; color: {c['card']}; }}

QPushButton#SecondaryPill {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1.5px solid {c['accent']};
    border-radius: 12px;
    padding: 11px 16px;
}}
QPushButton#SecondaryPill:hover {{ background-color: {c['input_bg']}; }}

QPushButton#SoftPill {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['input_border']};
    border-radius: 12px;
    padding: 11px 16px;
}}
QPushButton#SoftPill:hover {{ border-color: {c['accent']}; }}

QPushButton#IconCircle {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['input_border']};
    border-radius: 18px;
    font-size: 15px;
}}
QPushButton#IconCircle:hover {{ border-color: {c['accent']}; }}

QPushButton#GhostBtn {{
    background-color: {c['input_bg']};
    color: {c['text']};
    border: 1px solid {c['input_border']};
    border-radius: 9px;
    padding: 8px 12px;
    font-weight: 500;
}}
QPushButton#GhostBtn:hover {{ border-color: {c['accent']}; }}
QPushButton#GhostBtn[checked="true"] {{
    background-color: {c['accent']};
    border-color: {c['accent']};
    color: #FFFFFF;
}}

QPushButton#DangerBtn {{
    background-color: #991B1B;
    color: #FFFFFF;
    border: none;
    border-radius: 9px;
    padding: 8px 12px;
}}
QPushButton#DangerBtn:hover {{ background-color: #7F1D1D; }}

QListWidget {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['input_border']};
    border-radius: 10px;
    padding: 4px;
    font-size: 12px;
}}
QListWidget::item {{ padding: 7px 10px; border-radius: 6px; }}
QListWidget::item:selected {{ background-color: {c['primary_bg']}; color: {c['primary_fg']}; }}
"""


THEMES = {
    "ivory_gold": _build_qss(_IVORY),
    "navy_gold": _build_qss(_NAVY),
}
THEME_LABELS = {
    "ivory_gold": "عاجي وذهبي",
    "navy_gold": "كحلي وذهبي",
}
APP_STYLE = THEMES["ivory_gold"]


def get_theme_qss(name: str = "ivory_gold") -> str:
    """يعيد تنسيق الثيم المطلوب، مع الرجوع للعاجي عند أي اسم غير معروف.

    Args:
        name: مفتاح الثيم ('ivory_gold' أو 'navy_gold').

    Returns:
        نص QSS للثيم.
    """
    return THEMES.get(name, APP_STYLE)


def apply_theme(app, name: str) -> None:
    """يطبّق الثيم على التطبيق ويعيد تحميل تنسيقات كل النوافذ المفتوحة.

    إعادة الـ polish لازمة عشان تتحدّث ألوان خصائص QSS مثل `[state=...]`
    على الويدجتات اللي ظاهرة بالفعل دون إعادة تشغيل البرنامج.

    Args:
        app: كائن QApplication.
        name: مفتاح الثيم المطلوب.
    """
    app.setStyleSheet(get_theme_qss(name))
    style = app.style()
    for widget in app.allWidgets():
        style.unpolish(widget)
        style.polish(widget)
        widget.update()
