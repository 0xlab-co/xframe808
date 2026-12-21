"""Shared paper, surface, ink and interaction roles for xFRAME808."""
from pathlib import Path

from PySide6.QtGui import QFontDatabase

ASSETS = Path(__file__).resolve().parents[1] / "assets"
BG_BASE = "#FBF4E6"
BG_PANEL = "#EEE7DA"
BG_ELEVATED = "#F2ECDF"
BG_HOVER = "#F2ECDF"
BG_ACTIVE = "#D8D0BF"
BORDER = "#D8D0BF"
BORDER_STRONG = "#9CA991"
TEXT_PRIMARY = "#28302B"
TEXT_SECONDARY = TEXT_MUTED = "#596255"
INK = "#242D29"
YELLOW, PINK, GREEN, BLUE = "#F5D867", "#F5B8DB", "#9AAB63", "#B6CAEB"
ACCENT = "#2D7158"
ACCENT_DIM = "#235942"
ACCENT_ON = "#EEF1E7"
SUCCESS, DANGER = "#2B7350", "#AA3E52"
PREVIEW_MATTE = BG_ELEVATED
PREVIEW_CHECKER = BG_PANEL
RADIUS_SM, RADIUS, RADIUS_LG = 16, 20, 24

_font = None


def resolve_fonts():
    global _font
    if _font is None:
        fid = QFontDatabase.addApplicationFont(str(ASSETS / "Rubik-Latin.ttf"))
        families = QFontDatabase.applicationFontFamilies(fid)
        _font = "Rubik" if "Rubik" in QFontDatabase.families() else (families[0] if families else "Helvetica Neue")
    return _font, _font


def mono_family():
    return resolve_fonts()[0]


def build_global_stylesheet():
    display, _ = resolve_fonts()
    cjk = next((f for f in ("PingFang TC", "Microsoft JhengHei UI", "Noto Sans TC") if f in QFontDatabase.families()), display)
    return f"""
    QWidget {{
        background: transparent;
        color: {TEXT_PRIMARY};
        font-family: "{display}", "{cjk}";
        font-size: 14px;
    }}
    QMainWindow, QDialog, QMessageBox, QMenu {{ background: {BG_BASE}; }}
    QFrame[card="true"] {{ background: {BG_PANEL}; border: none; border-radius: 20px; }}
    QFrame[rule="true"] {{ background: {BORDER}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ width: 6px; margin: 0px; background: transparent; }}
    QScrollBar:horizontal {{ height: 8px; margin: 0px; background: transparent; }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {BORDER_STRONG}; border-radius: 3px; min-height: 24px; min-width: 24px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QPushButton {{
        border: 2px solid transparent; border-radius: 18px; background: {BG_BASE};
        font-size: 13px; font-weight: 500; padding: 0 12px; min-height: 32px;
    }}
    QPushButton:hover {{ background: {BG_HOVER}; }}
    QPushButton:pressed {{ background: {BG_ACTIVE}; }}
    QPushButton:disabled, QLabel:disabled {{ color: #827F74; }}
    QPushButton:focus, QSlider:focus {{ border: 2px solid {ACCENT}; }}
    QMenu {{ border: 1px solid {BORDER}; padding: 6px; }}
    QMenu::item {{ padding: 8px 22px 8px 12px; border-radius: 8px; }}
    QMenu::item:selected {{ background: {BG_PANEL}; }}
    QMenu::separator {{ height: 1px; margin: 4px 8px; background: {BORDER}; }}
    QToolTip {{ background: {INK}; color: {BG_BASE}; border: none; padding: 6px; }}
    QSlider {{ border: 2px solid transparent; border-radius: 10px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -5px 0; border-radius: 7px; }}
    """
