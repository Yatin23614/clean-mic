"""Look and custom controls: a warm, dark, terminal-like style with rounded boxes."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

GROUND, BOX, LINE = "#1f1d1b", "#2a2724", "#4d4841"
INK, SOFT, ACCENT = "#f2ede4", "#b5ad9f", "#e8895f"
GOOD, WARN = "#8fc98a", "#f0c065"
RADIUS = 20

STYLE = f"""
* {{ color: {INK}; font-size: 14px; }}
QPushButton {{ min-height: 20px; }}
QLabel[role="title"] {{ font-size: 17px; font-weight: 600; }}
QLabel[role="big"] {{ font-size: 22px; }}
QLabel[role="soft"] {{ color: {SOFT}; }}
QLabel[role="warn"] {{ color: {WARN}; }}
QFrame[role="box"] {{ background: {BOX}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame[role="hero"] {{ background: {BOX}; border: 1px solid {ACCENT}; border-radius: 12px; }}
QPushButton {{ background: transparent; border: 1px solid {LINE}; border-radius: 10px; padding: 9px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:focus {{ border: 2px solid {ACCENT}; padding: 8px 13px; }}
QPushButton:disabled {{ color: #857d71; }}
QPushButton[role="main"] {{ background: {ACCENT}; color: #1b1512; border-color: {ACCENT}; font-weight: 600; }}
QPushButton[role="main"]:hover {{ background: #f29a72; }}
QPushButton[role="main"]:disabled {{ background: transparent; border-color: {LINE}; color: #857d71; }}
QPushButton[role="main"]:focus {{ border: 2px solid {INK}; }}
QPushButton[role="window"] {{ border: none; font-size: 16px; padding: 2px; }}
QPushButton[role="window"]:hover {{ background: {LINE}; }}
QComboBox {{ background: {BOX}; border: 1px solid {LINE}; border-radius: 10px; padding: 9px 12px; }}
QComboBox:focus, QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{ background: {BOX}; border: 1px solid {LINE}; selection-background-color: {LINE}; }}
"""


def terminal_font() -> QFont:
    have = set(QFontDatabase.families())
    name = next((f for f in ("Cascadia Mono", "Cascadia Code", "Consolas", "JetBrains Mono") if f in have), "")
    font = QFont(name) if name else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPixelSize(14)
    return font


def label(text: str = "", role: str = "") -> QLabel:
    made = QLabel(text)
    made.setWordWrap(True)
    made.setProperty("role", role)
    return made


def button(text: str, action, role: str = "") -> QPushButton:
    made = QPushButton(text)
    made.setProperty("role", role)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a mouse click must not steal the Space key
    made.clicked.connect(lambda: action())
    return made


def box(*children: QWidget, role: str = "box") -> QFrame:
    frame = QFrame()
    frame.setProperty("role", role)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(6)
    for child in children:
        layout.addWidget(child)
    return frame


class Switch(QAbstractButton):
    """A whole-row on/off switch with an explanation and its shortcut key."""

    def __init__(self, title: str, note: str, key: str):
        super().__init__()
        self._title, self._note, self._key = title, note, key
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(title)
        self.setAccessibleDescription(note)
        self.setToolTip(f"Press {key}")

    def sizeHint(self) -> QSize:
        return QSize(460, 78)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, area = self.isChecked(), QRectF(self.rect()).adjusted(1, 1, -1, -1)
        lit = on or self.hasFocus() or self.underMouse()
        p.setPen(QPen(QColor(ACCENT if lit else LINE), 2 if self.hasFocus() else 1))
        p.setBrush(QColor(BOX))
        p.drawRoundedRect(area, 12, 12)

        font = QFont(self.font())
        p.setPen(QColor(ACCENT if on else SOFT))
        p.drawText(QRectF(18, 14, 20, 24), Qt.AlignmentFlag.AlignVCenter, ">")
        font.setPixelSize(16)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(QRectF(40, 14, area.width() - 170, 24), Qt.AlignmentFlag.AlignVCenter, self._title)
        font.setPixelSize(13)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(SOFT))
        p.drawText(QRectF(40, 40, area.width() - 140, 22), Qt.AlignmentFlag.AlignVCenter, self._note)

        right, middle = area.right() - 18, area.center().y()
        track = QRectF(right - 48, middle - 13, 48, 26)
        p.setPen(QPen(QColor(ACCENT if on else SOFT), 1))
        p.setBrush(QColor(ACCENT if on else GROUND))
        p.drawRoundedRect(track, 13, 13)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1b1512" if on else SOFT))
        p.drawEllipse(QRectF(track.right() - 23 if on else track.left() + 3, middle - 10, 20, 20))
        p.setPen(QColor(INK if on else SOFT))
        p.drawText(QRectF(right - 92, middle - 13, 36, 26), Qt.AlignmentFlag.AlignCenter, "on" if on else "off")


class Meter(QWidget):
    """Loudness as terminal-style blocks, with a mark at the user's usual level."""

    BLOCKS = 34

    def __init__(self):
        super().__init__()
        self.setFixedHeight(22)
        self._level, self._usual = 0.0, None
        self.setAccessibleName("Microphone level")

    @staticmethod
    def _share(db: float) -> float:
        return min(1.0, max(0.0, (db + 65) / 55))

    def show_level(self, db: float, usual_db: float | None) -> None:
        now = self._share(db)
        self._level = max(now, self._level * 0.8)
        self._usual = None if usual_db is None else self._share(usual_db)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        step = self.width() / self.BLOCKS
        for i in range(self.BLOCKS):
            p.setBrush(QColor(ACCENT if (i + 0.5) / self.BLOCKS <= self._level else LINE))
            p.drawRoundedRect(QRectF(i * step, 5, step - 3, 12), 2, 2)
        if self._usual is not None:
            p.setBrush(QColor(INK))
            p.drawRoundedRect(QRectF(self._usual * self.width() - 1.5, 0, 3, 22), 1.5, 1.5)


class Panel(QWidget):
    """The window's curved background."""

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(GROUND))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
