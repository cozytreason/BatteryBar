"""Colours and the Qt style sheet, matched to the owner's design mockup."""

BG = "#0f1115"          # window
CARD = "#181b21"        # cards
CARD_HOVER = "#1d2128"
TAB_BG = "#181b21"
TAB_ACTIVE = "#262b33"
BORDER = "#23272f"
TRACK = "#2b3039"       # progress bar track
TEXT = "#e8eaed"
MUTED = "#9aa1ab"
FAINT = "#6b727c"
GREEN = "#6fcf97"
AMBER = "#f0a26b"
RED = "#ef6b6b"
BLUE = "#6aa8f0"
ICON_BG = "#24292f"
BRAND_BG = "#1d3a2b"

FONT = '"Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif'

STYLE = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: {FONT};
    font-size: 13px;
}}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 20px; font-weight: 600; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 12px; }}
QLabel#status {{ color: {GREEN}; font-size: 12px; }}
QLabel#section {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#faint {{ color: {FAINT}; font-size: 12px; }}
QLabel#statTitle {{ color: {MUTED}; font-size: 12px; }}
QLabel#statValue {{ font-size: 24px; font-weight: 600; }}
QLabel#deviceName {{ font-size: 15px; font-weight: 600; }}
QLabel#percent {{ font-size: 20px; font-weight: 600; }}

QFrame#card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#iconBox {{ background: {ICON_BG}; border-radius: 8px; }}
QFrame#divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; }}

QPushButton#tab {{
    background: {TAB_BG};
    color: {MUTED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 9px 0px;
    font-size: 13px;
}}
QPushButton#tab:hover {{ color: {TEXT}; }}
QPushButton#tab:checked {{ background: {TAB_ACTIVE}; color: {TEXT}; border-color: #30363f; }}

QPushButton#small, QPushButton#range {{
    background: {CARD};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 6px 12px;
}}
QPushButton#small:hover, QPushButton#range:hover {{ background: {CARD_HOVER}; }}
QPushButton#range:checked {{ background: {TAB_ACTIVE}; }}
QToolButton#refresh {{
    background: transparent; border: none; color: {MUTED}; font-size: 15px; padding: 2px 6px;
}}
QToolButton#refresh:hover {{ color: {TEXT}; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {TRACK}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QComboBox, QSpinBox {{
    background: {CARD_HOVER};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 10px;
    min-width: 90px;
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{
    background: {CARD}; border: 1px solid {BORDER}; selection-background-color: {TAB_ACTIVE};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; border: none; }}
QCheckBox {{ background: transparent; spacing: 10px; }}
QCheckBox::indicator {{
    width: 34px; height: 18px; border-radius: 9px; background: {TRACK}; border: 1px solid {BORDER};
}}
QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; }}
QCheckBox:disabled {{ color: {FAINT}; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {TAB_ACTIVE}; }}
QMessageBox {{ background: {CARD}; }}
"""
