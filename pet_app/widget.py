"""Starlight Pet v2.5 PySide6 transparent peeking/full-body widget:
- 6-page Violet Starlight HUD with model badge, multi-segment model bar,
  clickable topic tag, bubble collapse toggle, and adjustable opacity
- Hover 5-button glassmorphic pill toolbar with tooltips & continuous hit zone
- Anti-gravity floating bob synced with dual violet-gold orbital rings
- Idle micro-action rotation, drag soft-landing, double-click feeding drawer
- Long-task desktop notification, auto-exit with Antigravity (auto-wake ready),
  Windows autostart toggle, and pose pinning preview
"""

from __future__ import annotations

import math
import os
import random
import time
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .config import (
    CONFIG_PATH,
    DATA_DIR,
    DEFAULT_CONFIG,
    LOGO_PATH,
    PET_STATE_PATH,
    SPRITES_DIR,
    TODOS_PATH,
    is_autostart_enabled,
    load_config,
    save_config,
    set_autostart_enabled,
)
from .dialogue import (
    MOVED_POS_LINE,
    RESET_POS_LINE,
    TOPIC_LABELS,
    DialogueManager,
)
from .pet_state import FOOD_ITEMS, PetStateManager
from .sound import SoundManager
from .telemetry import TelemetryService, format_tokens
from .todos import TodoManager
from .win32_tracker import Win32Tracker

# Base logical dimensions at scale=1.0 for full-body chibi standing atop dual starlight rings
BASE_CANVAS_W = 400
BASE_CANVAS_H = 196
BASE_SPRITE_H = 160
BASE_BUBBLE_W = 224
BASE_BUBBLE_H = 128
BASE_BUBBLE_Y = 34
BASE_EDGE_PAD = 6
BASE_TOOLBAR_W = 34

# Violet Starlight palette (matches violet-starlight.json theme)
COL_BORDER = QColor(216, 184, 250, 132)     # #D8B8FA
COL_TEXT = QColor(242, 238, 250, 255)       # #F2EEFA
COL_SUBTEXT = QColor(192, 180, 220, 235)
COL_PRIMARY = QColor(198, 155, 248, 255)    # #C69BF8
COL_PINK = QColor(244, 169, 206, 255)       # #F4A9CE
COL_GOLD = QColor(245, 201, 123, 255)       # #F5C97B
COL_MINT = QColor(125, 217, 184, 255)       # #7DD9B8
COL_BLUE = QColor(148, 198, 255, 255)       # Helium ice blue
COL_WARN = QColor(245, 130, 166, 255)       # #F582A6
COL_TRACK = QColor(255, 255, 255, 30)

POSE_NAMES = ("idle", "happy", "thinking", "coding", "sleepy", "alert")
POSE_LABELS = {
    "": "自动联动（推荐）",
    "idle": "指尖点星 (idle)",
    "happy": "开心招手 (happy)",
    "thinking": "托腮思考 (thinking)",
    "coding": "云垫敲码 (coding)",
    "sleepy": "抱猫打盹 (sleepy)",
    "alert": "举星提醒 (alert)",
}
TOPIC_ORDER = ("all", "companion", "fullstack", "security")
PAGE_TITLES = (
    "上下文 Context",
    "今日用量 Usage",
    "本轮 & 会话",
    "7 日趋势 Trend",
    "羁绊 & 待办",
    "星月锦囊 Chat",
)
NUM_PAGES = len(PAGE_TITLES)

TOOLBAR_ITEMS = [
    ("feed", "🍰", "投喂零食"),
    ("todo", "📝", "待办倒计时"),
    ("teaser", "🪶", "逗猫棒"),
    ("bubble", "💬", "收起/展开"),
    ("menu", "☰", "更多设置"),
]

MODEL_BAR_COLORS = [COL_PRIMARY, COL_GOLD, COL_BLUE, COL_MINT, COL_PINK]


def _model_badge_color(label: str) -> QColor:
    low = (label or "").lower()
    if "neon" in low:
        return COL_PINK
    if "carbon" in low:
        return COL_GOLD
    if "helium" in low:
        return COL_BLUE
    if "hydrogen" in low:
        return COL_MINT
    return COL_PRIMARY


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    kind: str  # "star" | "heart" | "dot"
    color: QColor


def _draw_four_point_star(painter: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
    path = QPainterPath()
    inner = r * 0.28
    pts = [
        QPointF(cx, cy - r),
        QPointF(cx + inner, cy - inner),
        QPointF(cx + r, cy),
        QPointF(cx + inner, cy + inner),
        QPointF(cx, cy + r),
        QPointF(cx - inner, cy + inner),
        QPointF(cx - r, cy),
        QPointF(cx - inner, cy - inner),
    ]
    path.moveTo(pts[0])
    for p in pts[1:]:
        path.lineTo(p)
    path.closeSubpath()
    painter.fillPath(path, color)


def _draw_heart(painter: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
    path = QPainterPath()
    path.moveTo(cx, cy + r * 0.8)
    path.cubicTo(cx - r * 1.25, cy + r * 0.05, cx - r * 0.75, cy - r * 0.95, cx, cy - r * 0.25)
    path.cubicTo(cx + r * 0.75, cy - r * 0.95, cx + r * 1.25, cy + r * 0.05, cx, cy + r * 0.8)
    path.closeSubpath()
    painter.fillPath(path, color)


class FoodDrawerPopup(QWidget):
    """Floating snack-feeding drawer styled in Violet Starlight glass."""

    snack_chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(218)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("🍰 投喂星月小零食")
        title.setStyleSheet("color:#F5C97B; font-family:'Microsoft YaHei UI'; font-size:12px; font-weight:700;")
        close_btn = QPushButton("×")
        close_btn.setFixedSize(20, 20)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            "QPushButton{background:transparent;color:#C0B4DC;border:none;font-size:15px;}"
            "QPushButton:hover{color:#FFFFFF;}"
        )
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(title)
        hdr.addStretch(1)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        for fid, item in FOOD_ITEMS.items():
            btn = QPushButton(f"{item['emoji']}  {item['name']}   +{item['exp']}♡")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton{"
                "background:rgba(42,31,66,214);color:#F2EEFA;"
                "border:1px solid rgba(216,184,250,0.28);border-radius:9px;"
                "padding:7px 10px;text-align:left;font-family:'Microsoft YaHei UI';font-size:12px;"
                "}"
                "QPushButton:hover{background:rgba(198,155,248,0.34);border-color:#F4A9CE;color:#FFFFFF;}"
            )
            btn.clicked.connect(lambda _=False, key=fid: self._pick(key))
            root.addWidget(btn)

    def _pick(self, food_id: str) -> None:
        self.snack_chosen.emit(food_id)
        self.hide()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 13, 13)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(29, 23, 46, 244))
        grad.setColorAt(1.0, QColor(19, 15, 31, 248))
        p.fillPath(path, grad)
        p.setPen(QPen(COL_BORDER, 1.15))
        p.drawPath(path)
        p.end()


class TodoPopup(QWidget):
    """Focusable purple-crystal quick todo & natural-language countdown popup."""

    todo_changed = Signal(str)

    def __init__(self, todo_mgr: TodoManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.todo_mgr = todo_mgr
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(268)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(7)

        hdr = QHBoxLayout()
        title = QLabel("📝 星月待办 & 倒计时")
        title.setStyleSheet("color:#C69BF8; font-family:'Microsoft YaHei UI'; font-size:12px; font-weight:700;")
        clear_btn = QPushButton("清已完成")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setStyleSheet(
            "QPushButton{background:transparent;color:#9E92BF;border:none;font-size:10px;padding:2px 4px;}"
            "QPushButton:hover{color:#F4A9CE;}"
        )
        clear_btn.clicked.connect(self._clear_done)
        close_btn = QPushButton("×")
        close_btn.setFixedSize(20, 20)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            "QPushButton{background:transparent;color:#C0B4DC;border:none;font-size:15px;}"
            "QPushButton:hover{color:#FFFFFF;}"
        )
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(title)
        hdr.addStretch(1)
        hdr.addWidget(clear_btn)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        in_row = QHBoxLayout()
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("如：25m 写报告 或 修登录bug")
        self.input_edit.setStyleSheet(
            "QLineEdit{background:#130F1F;color:#F2EEFA;border:1px solid rgba(216,184,250,0.34);"
            "border-radius:8px;padding:6px 9px;font-family:'Microsoft YaHei UI';font-size:12px;}"
            "QLineEdit:focus{border-color:#F4A9CE;}"
        )
        self.input_edit.returnPressed.connect(self._add_item)
        add_btn = QPushButton("＋")
        add_btn.setFixedSize(30, 30)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(
            "QPushButton{background:#C69BF8;color:#180E29;border:none;border-radius:8px;font-weight:800;font-size:14px;}"
            "QPushButton:hover{background:#F4A9CE;}"
        )
        add_btn.clicked.connect(self._add_item)
        in_row.addWidget(self.input_edit, 1)
        in_row.addWidget(add_btn)
        root.addLayout(in_row)

        tip = QLabel("支持前缀：15m / 1.5h / 20分钟 自动变倒计时")
        tip.setStyleSheet("color:#9B8FC0; font-family:'Microsoft YaHei UI'; font-size:10px;")
        root.addWidget(tip)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedHeight(148)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget{background:transparent;}")
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(5)
        self.scroll.setWidget(self.list_container)
        root.addWidget(self.scroll)
        self.refresh_list()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def _add_item(self) -> None:
        raw = self.input_edit.text().strip()
        if not raw:
            return
        item = self.todo_mgr.add(raw)
        if item is not None:
            self.input_edit.clear()
            self.refresh_list()
            self.todo_changed.emit("added_timer" if item.get("due_ts") else "added")

    def _toggle_item(self, item_id: str) -> None:
        it = self.todo_mgr.toggle_done(item_id)
        self.refresh_list()
        if it and it.get("done"):
            self.todo_changed.emit("done")

    def _delete_item(self, item_id: str) -> None:
        if self.todo_mgr.delete(item_id):
            self.refresh_list()
            self.todo_changed.emit("deleted")

    def _clear_done(self) -> None:
        if self.todo_mgr.clear_done():
            self.refresh_list()

    def refresh_list(self) -> None:
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()

        items = self.todo_mgr.items
        if not items:
            empty = QLabel("暂时没有待办哦～记一条试试吧 ✦")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color:#8D81B0;font-family:'Microsoft YaHei UI';font-size:11px;padding:24px 0;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return

        now = time.time()
        for it in items[:20]:
            row = QWidget()
            row.setStyleSheet("background:rgba(42,31,66,184);border-radius:8px;")
            hl = QHBoxLayout(row)
            hl.setContentsMargins(7, 5, 6, 5)
            hl.setSpacing(6)
            done = bool(it.get("done", False))
            txt = str(it.get("text") or "")
            due_ts = it.get("due_ts")
            suffix = ""
            if isinstance(due_ts, (int, float)) and not done:
                rem = int(due_ts - now)
                if rem > 0:
                    mm, ss = divmod(rem, 60)
                    suffix = f" ({mm:02d}:{ss:02d})"
                else:
                    suffix = " (到点)"
            cb_btn = QPushButton(f"{'☑' if done else '☐'}  {txt}{suffix}")
            cb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cb_btn.setStyleSheet(
                f"QPushButton{{background:transparent;border:none;text-align:left;"
                f"font-family:'Microsoft YaHei UI';font-size:11.5px;"
                f"color:{'#857AA3' if done else '#F2EEFA'};"
                f"{'text-decoration:line-through;' if done else ''}}}"
                f"QPushButton:hover{{color:#F5C97B;}}"
            )
            iid = str(it.get("id") or "")
            cb_btn.clicked.connect(lambda _=False, key=iid: self._toggle_item(key))
            del_btn = QPushButton("✕")
            del_btn.setFixedSize(18, 18)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setStyleSheet(
                "QPushButton{background:transparent;border:none;color:#8D81B0;font-size:11px;}"
                "QPushButton:hover{color:#F582A6;}"
            )
            del_btn.clicked.connect(lambda _=False, key=iid: self._delete_item(key))
            hl.addWidget(cb_btn, 1)
            hl.addWidget(del_btn)
            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(29, 23, 46, 244))
        grad.setColorAt(1.0, QColor(19, 15, 31, 248))
        p.fillPath(path, grad)
        p.setPen(QPen(COL_BORDER, 1.15))
        p.drawPath(path)
        p.end()


class StarlightPetWidget(QWidget):
    def __init__(self, self_test_mode: bool = False) -> None:
        super().__init__()
        self.self_test_mode = self_test_mode
        self.cfg: dict[str, Any] = load_config()
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self._last_state_mtime = self._get_mtime(PET_STATE_PATH)
        self._last_todos_mtime = self._get_mtime(TODOS_PATH)

        self.telemetry = TelemetryService()
        self.tracker = Win32Tracker()
        self.dialogue = DialogueManager()
        self.pet_state = PetStateManager()
        self.todos = TodoManager()
        self.sound = SoundManager(
            enabled=bool(self.cfg.get("sound_enabled", True)),
            volume=float(self.cfg.get("sound_volume", 0.28)),
        )

        self.sprites: dict[str, QPixmap] = {}
        self._load_sprites()

        self.snap = self.telemetry.poll(
            ctx_limit=int(self.cfg["context_limit"]),
            daily_budget=int(self.cfg["daily_token_budget"]),
            force_save=True,
        )

        # Bubble / interaction state
        self.bubble_page: int = int(self.cfg.get("bubble_page", 0)) % NUM_PAGES
        self.bubble_visible: bool = True if self_test_mode else bool(self.cfg.get("auto_bubble", False))
        self._bubble_auto_reopen_prev: bool = self.bubble_visible
        self.override_message: str | None = None
        self.override_title: str | None = None
        self.override_until: float = 0.0
        self.override_pose: str | None = None
        self.override_pose_until: float = 0.0
        self.greeting_text: str = self.dialogue.chat_or_greeting(str(self.cfg.get("quote_topic", "all")))
        self._last_turn_seq: str = self.snap.turn_seq_id
        self._last_compact_bucket: int = 0
        self._last_chatter_at: float = time.monotonic()

        # Idle micro-action & lifecycle tracking
        self._next_idle_action_at: float = time.monotonic() + random.uniform(32.0, 52.0)
        self._seated_pose_name: str = "coding"
        self._next_seated_switch_at: float = time.monotonic() + random.uniform(28.0, 45.0)
        self._last_active_ts: float = time.monotonic()
        self._last_seen_hook_ts: float = float(self.snap.last_hook_ts or 0.0)
        self._stood_up_from_idle: bool = False
        self._work_started_at: float = 0.0
        self._was_working: bool = False
        self._agy_missing_since: float = 0.0
        self._session_active_start: float = time.monotonic()
        self._last_break_prompt_at: float = time.monotonic()

        # Pomodoro timer
        self.pomodoro_end_ts: float = 0.0
        self.pomodoro_label: str = ""

        # Mirroring state
        self._mirrored: bool = False
        self._toolbar_inset: bool = False

        # Animation state
        self._anim_t: float = 0.0
        self._float_y: float = 0.0
        self._squash_y: float = 1.0
        self._squash_v: float = 0.0
        self._cursor_tilt_deg: float = 0.0
        self._teaser_mode: bool = False
        self._teaser_hop_y: float = 0.0
        self._last_teaser_sound: float = 0.0
        self._hover_pet: bool = False
        self._hover_toolbar_key: str = ""
        self._hover_bubble_close: bool = False
        self._particles: list[Particle] = []
        self._aura_motes: list[Particle] = []
        self._poke_times: list[float] = []

        # Drag state
        self._press_pos_global: QPoint | None = None
        self._press_win_pos: QPoint | None = None
        self._press_on_pet: bool = False
        self._press_on_bubble: bool = False
        self._dragging: bool = False

        # Display numbers smoothing
        self._display_ctx_pct: float = self.snap.ctx_pct
        self._display_today_total: float = float(self.snap.today_total)

        # Cached hit rects
        self._pet_rect = QRectF()
        self._bubble_rect = QRectF()
        self._bubble_close_rect = QRectF()
        self._topic_hit_rect = QRectF()
        self._dot_rects: list[QRectF] = []
        self._toolbar_pill_rect = QRectF()
        self._toolbar_rects: list[tuple[str, str, str, QRectF]] = []
        self._hover_union_rect = QRectF()

        # Sub-popups
        self._food_popup = FoodDrawerPopup()
        self._food_popup.snack_chosen.connect(self._on_feed_snack)
        self._todo_popup = TodoPopup(self.todos)
        self._todo_popup.todo_changed.connect(self._on_todo_event)

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setWindowTitle("Starlight Pet")
        if LOGO_PATH.is_file():
            self.setWindowIcon(QIcon(str(LOGO_PATH)))

        self._apply_scale_geometry()

        self._tray: QSystemTrayIcon | None = None
        if not self.self_test_mode:
            self._setup_tray()

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1200)
        self._poll_timer.timeout.connect(self._on_telemetry_tick)

        self._track_timer = QTimer(self)
        self._track_timer.setInterval(80)
        self._track_timer.timeout.connect(self._on_track_tick)

        self._hidden_by_occlusion = False
        self._force_exit = False

        if not self.self_test_mode:
            self._anim_timer.start()
            self._poll_timer.start()
            self._track_timer.start()
            self._reposition_to_anchor(force=True)
            if self.cfg.get("auto_bubble", False):
                self.show_temp_message("✦ 星月上线啦", self.dialogue.greeting(), duration=5.5, pose="happy")

    def _get_mtime(self, path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    def _load_sprites(self) -> None:
        for name in POSE_NAMES:
            p = SPRITES_DIR / f"{name}.png"
            if p.is_file():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    self.sprites[name] = pm

    def _scale(self) -> float:
        return max(0.6, min(1.6, float(self.cfg.get("scale", 0.95))))

    def _compute_mirrored(self) -> bool:
        side = str(self.cfg.get("bubble_side", "auto"))
        if side == "right":
            return True
        if side == "left":
            return False
        scr = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        if scr is None:
            return False
        geo = scr.availableGeometry()
        return self.geometry().center().x() < geo.left() + geo.width() * 0.32

    def _apply_scale_geometry(self) -> None:
        s = self._scale()
        self.setFixedSize(int(round(BASE_CANVAS_W * s)), int(round(BASE_CANVAS_H * s)))
        self._update_hit_rects()

    def _update_hit_rects(self) -> None:
        s = self._scale()
        pose = self._current_pose()
        pm = self.sprites.get(pose) or self.sprites.get("idle")
        target_h = BASE_SPRITE_H * s
        target_w = pm.width() * (target_h / pm.height()) if (pm and pm.height() > 0) else target_h

        btn_sz = 22.0 * s
        gap = 4.0 * s
        tb_pad = 4.0 * s
        total_h = btn_sz * len(TOOLBAR_ITEMS) + gap * (len(TOOLBAR_ITEMS) - 1)
        tb_top = max(8.0 * s, self.height() - total_h - 14.0 * s)

        # Edge-overflow guard: if right edge is flush against screen edge, tuck toolbar neatly inside
        self._toolbar_inset = False
        if not self.self_test_mode and not self._mirrored:
            scr = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
            if scr and (self.x() + self.width() > scr.availableGeometry().right() + 6):
                self._toolbar_inset = True

        if self._mirrored:
            tb_x = 5.0 * s
            pet_x = BASE_TOOLBAR_W * s + 2.0 * s
            bubble_x = self.width() - (BASE_BUBBLE_W + BASE_EDGE_PAD) * s
        else:
            bubble_x = BASE_EDGE_PAD * s
            if self._toolbar_inset:
                pet_x = self.width() - target_w - 14.0 * s
                tb_x = self.width() - btn_sz - 6.0 * s
            else:
                pet_x = self.width() - BASE_TOOLBAR_W * s - target_w - 2.0 * s
                tb_x = self.width() - btn_sz - 5.0 * s

        pet_y = self.height() - target_h - 5.0 * s
        self._pet_rect = QRectF(pet_x, pet_y, target_w, target_h)
        self._bubble_rect = QRectF(bubble_x, BASE_BUBBLE_Y * s, BASE_BUBBLE_W * s, BASE_BUBBLE_H * s)

        self._toolbar_pill_rect = QRectF(
            tb_x - tb_pad,
            tb_top - tb_pad,
            btn_sz + tb_pad * 2,
            total_h + tb_pad * 2,
        )
        self._toolbar_rects = []
        for idx, (key, icon, tip) in enumerate(TOOLBAR_ITEMS):
            self._toolbar_rects.append((key, icon, tip, QRectF(tb_x, tb_top + idx * (btn_sz + gap), btn_sz, btn_sz)))

        # Continuous hover union rect across pet + gap + toolbar so moving cursor never flickers
        self._hover_union_rect = self._pet_rect.united(self._toolbar_pill_rect).adjusted(-4 * s, -4 * s, 4 * s, 4 * s)

        inner = self._bubble_rect.adjusted(12.0 * s, 9.0 * s, -12.0 * s, -8.0 * s)
        # Bubble collapse `−` button at far top-right inside bubble
        self._bubble_close_rect = QRectF(inner.right() - 12.0 * s, inner.top() + 0.5 * s, 14.0 * s, 15.0 * s)
        # Page dots placed neatly left of the collapse button
        dot_y = inner.top() + 8.0 * s
        self._dot_rects = []
        dots_right = inner.right() - 17.0 * s
        for i in range(NUM_PAGES):
            dx = dots_right - (NUM_PAGES - 1 - i) * 9.0 * s - 3.0 * s
            self._dot_rects.append(QRectF(dx - 4.2 * s, dot_y - 6.0 * s, 8.4 * s, 12.0 * s))
        self._topic_hit_rect = QRectF(inner.left(), inner.bottom() - 19.0 * s, inner.width() * 0.72, 18.0 * s)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            self.tracker.apply_no_activate(int(self.winId()))
        except Exception:
            pass

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(LOGO_PATH)) if LOGO_PATH.is_file() else self.windowIcon()
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("Starlight Pet · 星月桌宠 v2.5")
        tray.setContextMenu(self._build_context_menu())
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.reset_to_composer_top_right()
            self.show()
            self.raise_()

    def _mark_active(self) -> None:
        now = time.monotonic()
        self._last_active_ts = now
        self._stood_up_from_idle = False
        self._seated_pose_name = "coding"
        self._next_seated_switch_at = now + random.uniform(28.0, 45.0)

    def _rotate_seated_pose(self, now: float | None = None) -> str:
        t = time.monotonic() if now is None else now
        self._seated_pose_name = "sleepy" if self._seated_pose_name == "coding" else "coding"
        self._next_seated_switch_at = t + random.uniform(28.0, 45.0)
        self._squash_y = 0.93
        self._squash_v = 1.1
        self.update()
        return self._seated_pose_name

    def _idle_duration(self) -> float:
        return max(0.0, time.monotonic() - self._last_active_ts)

    def _is_long_idle(self) -> bool:
        threshold = max(30.0, float(self.cfg.get("idle_stand_after_sec", 300)))
        return self._idle_duration() >= threshold

    def _seated_pose(self) -> str:
        if self.cfg.get("dnd_mode", False) or self.snap.work_state == "sleepy":
            return "sleepy"
        if self.snap.work_state in ("thinking", "coding"):
            return "coding"
        return self._seated_pose_name if self._seated_pose_name in self.sprites else "coding"

    def _current_pose(self) -> str:
        pinned = str(self.cfg.get("pinned_pose", ""))
        if pinned in self.sprites:
            return pinned
        now = time.monotonic()
        if self.override_pose and now < self.override_pose_until and self.override_pose in self.sprites:
            return self.override_pose
        if self._teaser_mode:
            return "happy"
        if self.cfg.get("prefer_seated", True):
            # High-context alert stands up gently so the warning catches the eye
            if self.snap.work_state == "alert" and "alert" in self.sprites:
                return "alert"
            if self.snap.work_state in ("thinking", "coding"):
                return self._seated_pose()
            if self._is_long_idle():
                return "idle"
            return self._seated_pose()
        if self.snap.work_state in self.sprites:
            return self.snap.work_state
        return "idle"

    def spawn_particles(self, count: int = 7, kind: str = "star") -> None:
        cx = self._pet_rect.center().x()
        top_y = self._pet_rect.top() + self._pet_rect.height() * 0.25
        palette = [COL_PRIMARY, COL_PINK, COL_GOLD]
        for _ in range(count):
            ang = random.uniform(-math.pi * 0.88, -math.pi * 0.12)
            spd = random.uniform(35.0, 96.0) * self._scale()
            self._particles.append(
                Particle(
                    x=cx + random.uniform(-24, 24) * self._scale(),
                    y=top_y + random.uniform(-8, 12) * self._scale(),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 14.0,
                    life=0.0,
                    max_life=random.uniform(0.55, 1.0),
                    size=random.uniform(4.5, 8.8) * self._scale(),
                    kind=kind if random.random() < 0.72 else "star",
                    color=random.choice(palette),
                )
            )

    def show_temp_message(
        self,
        title: str,
        text: str,
        duration: float = 5.0,
        pose: str | None = None,
        force: bool = False,
    ) -> None:
        if not force and not self.cfg.get("auto_bubble", False) and not self.bubble_visible:
            if pose:
                self.override_pose = pose
                self.override_pose_until = time.monotonic() + min(duration, 4.5)
                self.update()
            return
        now = time.monotonic()
        self.override_title = title
        self.override_message = text
        self.override_until = now + duration
        if pose:
            self.override_pose = pose
            self.override_pose_until = now + min(duration, 4.5)
        self._bubble_auto_reopen_prev = self.bubble_visible
        self.bubble_visible = True
        self.update()

    def _on_anim_tick(self) -> None:
        dt = 0.016
        self._anim_t += dt
        s = self._scale()
        self._float_y = math.sin(self._anim_t * 2.05) * 2.6 * s

        # Spring damper back to squash_y = 1.0
        force = (1.0 - self._squash_y) * 260.0
        self._squash_v = (self._squash_v + force * dt) * 0.76
        self._squash_y += self._squash_v * dt
        if abs(1.0 - self._squash_y) < 0.002 and abs(self._squash_v) < 0.002:
            self._squash_y = 1.0
            self._squash_v = 0.0

        self._display_ctx_pct += (self.snap.ctx_pct - self._display_ctx_pct) * 0.14
        self._display_today_total += (self.snap.today_total - self._display_today_total) * 0.14

        if not self.self_test_mode:
            cur = QCursor.pos()
            pet_center_global = self.mapToGlobal(self._pet_rect.center().toPoint())
            dx = cur.x() - pet_center_global.x()
            dy = cur.y() - pet_center_global.y()
            dist = math.hypot(dx, dy)
            target_tilt = 0.0
            if dist < 240:
                target_tilt = max(-4.8, min(4.8, dx / 42.0))
                if self._teaser_mode and dist < 175:
                    self._teaser_hop_y = -abs(math.sin(self._anim_t * 11.5)) * 11.0 * s
                    if dist < 95 and time.monotonic() - self._last_teaser_sound > 1.8:
                        self._last_teaser_sound = time.monotonic()
                        self.sound.play("purr")
                        self.spawn_particles(6, kind="star")
                        self.show_temp_message("🪶 扑抓成功", self.dialogue.teaser_catch(), duration=3.0, pose="happy", force=True)
                else:
                    self._teaser_hop_y *= 0.84
            else:
                self._teaser_hop_y *= 0.84
            self._cursor_tilt_deg += (target_tilt - self._cursor_tilt_deg) * 0.14

        # Rising gentle aura motes
        if self.cfg.get("star_aura", True) and len(self._aura_motes) < 6 and random.random() < 0.055:
            self._aura_motes.append(
                Particle(
                    x=self._pet_rect.left() + random.uniform(6, max(8, self._pet_rect.width() - 6)),
                    y=self._pet_rect.bottom() - random.uniform(2, 10) * s,
                    vx=random.uniform(-6, 6) * s,
                    vy=random.uniform(-22, -10) * s,
                    life=0.0,
                    max_life=random.uniform(1.4, 2.3),
                    size=random.uniform(2.2, 4.2) * s,
                    kind="star",
                    color=random.choice([COL_PRIMARY, COL_GOLD, COL_PINK]),
                )
            )

        self._aura_motes = [
            Particle(m.x + m.vx * dt, m.y + m.vy * dt, m.vx, m.vy, m.life + dt, m.max_life, m.size, m.kind, m.color)
            for m in self._aura_motes
            if m.life + dt < m.max_life
        ]

        alive: list[Particle] = []
        for p in self._particles:
            p.life += dt
            if p.life < p.max_life:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vy += 85.0 * dt
                p.vx *= 0.96
                alive.append(p)
        self._particles = alive

        now = time.monotonic()
        if self.override_message and now >= self.override_until:
            self.override_message = None
            self.override_title = None
            if not self._bubble_auto_reopen_prev:
                self.bubble_visible = False
        if self.override_pose and now >= self.override_pose_until:
            self.override_pose = None

        # Stand up gently after long idle when prefer_seated is enabled
        prefer_seated = bool(self.cfg.get("prefer_seated", True))
        is_calm_idle = self.snap.work_state in ("idle", "sleepy")
        if (
            not self.self_test_mode
            and prefer_seated
            and not self.cfg.get("pinned_pose")
            and not self.override_pose
            and not self._teaser_mode
            and not self.cfg.get("dnd_mode", False)
            and self.snap.work_state == "idle"
            and not self._is_long_idle()
            and not self._stood_up_from_idle
            and now >= self._next_seated_switch_at
        ):
            self._rotate_seated_pose(now)

        if (
            not self.self_test_mode
            and prefer_seated
            and not self.cfg.get("pinned_pose")
            and not self._teaser_mode
            and is_calm_idle
            and self._is_long_idle()
            and not self._stood_up_from_idle
        ):
            self._stood_up_from_idle = True
            self._squash_y = 0.89
            self._squash_v = 1.9
            self.spawn_particles(5, kind="star")
            self._next_idle_action_at = now + random.uniform(35.0, 55.0)

        # Idle playful micro-action rotation:
        # When standing (prefer_seated=False or long idle reached), rotate standing stretch poses.
        if (
            not self.self_test_mode
            and not self.cfg.get("pinned_pose")
            and not self.override_pose
            and is_calm_idle
            and (not prefer_seated or self._stood_up_from_idle)
            and now >= self._next_idle_action_at
        ):
            self._next_idle_action_at = now + random.uniform(32.0, 52.0)
            self.override_pose = random.choice(("happy", "thinking", "alert"))
            self.override_pose_until = now + 3.6

        if self.pomodoro_end_ts > 0 and time.time() >= self.pomodoro_end_ts:
            label = self.pomodoro_label or "专注时间"
            self.pomodoro_end_ts = 0.0
            self.pomodoro_label = ""
            if not self.cfg.get("dnd_mode", False):
                self.sound.play("chime")
            self.spawn_particles(12, kind="star")
            self.show_temp_message("🍅 倒计时到啦", f"「{label}」完成啦～站起来喝口水、活动下肩颈吧。", duration=10.0, pose="happy", force=True)

        self.update()

    def _on_telemetry_tick(self) -> None:
        mt = self._get_mtime(CONFIG_PATH)
        if mt > self._last_cfg_mtime:
            self._last_cfg_mtime = mt
            old_scale = self._scale()
            self.cfg = load_config()
            self.sound.enabled = bool(self.cfg.get("sound_enabled", True))
            self.sound.set_volume(float(self.cfg.get("sound_volume", 0.28)))
            if abs(self._scale() - old_scale) > 0.01:
                self._apply_scale_geometry()
            self._mirrored = self._compute_mirrored()
            self._reposition_to_anchor(force=True)
            if self.cfg.get("manual_stopped", False):
                self._quit_app(set_manual_stopped=True)
                return

        smt = self._get_mtime(PET_STATE_PATH)
        if smt > self._last_state_mtime:
            self._last_state_mtime = smt
            pending = self.pet_state.consume_pending_feed()
            if pending:
                self._on_feed_snack(pending)

        tmt = self._get_mtime(TODOS_PATH)
        if tmt > self._last_todos_mtime:
            self._last_todos_mtime = tmt
            self.todos.reload()
            if self._todo_popup.isVisible():
                self._todo_popup.refresh_list()

        due_items = self.todos.pop_due_alerts()
        if due_items:
            first_txt = str(due_items[0].get("text") or "待办提醒")
            if not self.cfg.get("dnd_mode", False):
                self.sound.play("chime")
            self.spawn_particles(10, kind="star")
            self.show_temp_message("⏰ 待办时间到！", f"记得：「{first_txt}」哦～", duration=10.0, pose="alert", force=True)
            if self._todo_popup.isVisible():
                self._todo_popup.refresh_list()

        prev_event = self.snap.last_event
        prev_turn = self._last_turn_seq
        self.snap = self.telemetry.poll(
            ctx_limit=int(self.cfg.get("context_limit", 524_288)),
            daily_budget=int(self.cfg.get("daily_token_budget", 30_000_000)),
        )

        # Track live hook activity & working span for idle-stand timer and long-task notification
        now_m = time.monotonic()
        is_working = self.snap.work_state in ("thinking", "coding")
        if self.snap.last_hook_ts > self._last_seen_hook_ts:
            self._last_seen_hook_ts = self.snap.last_hook_ts
            self._mark_active()
        elif is_working:
            self._mark_active()
        if is_working and not self._was_working:
            self._work_started_at = now_m
        self._was_working = is_working

        turn_changed = (
            self.snap.turn_seq_id != prev_turn
            and self.snap.turn_steps > 0
            and (self.snap.last_event == "Stop" and prev_event != "Stop")
        )
        if turn_changed:
            self._last_turn_seq = self.snap.turn_seq_id
            work_dur = (now_m - self._work_started_at) if self._work_started_at > 0 else 0.0
            self._work_started_at = 0.0
            lvl_up, lvl, title = self.pet_state.record_turn()
            self._last_state_mtime = self._get_mtime(PET_STATE_PATH)
            total_turn = self.snap.turn_in + self.snap.turn_cache + self.snap.turn_out
            if not self.cfg.get("dnd_mode", False) and self.cfg.get("auto_bubble", False):
                self.sound.play("chime")
                self.spawn_particles(12 if lvl_up else 9, kind="star")
                extra = f"\n🎉 羁绊升级：Lv.{lvl} {title}！" if lvl_up else "  (+5 好感度)"
                self.show_temp_message(
                    "✦ 本轮完成结算",
                    f"共消耗 {format_tokens(total_turn)} token{extra}\n"
                    f"In {format_tokens(self.snap.turn_in)} · Cache {format_tokens(self.snap.turn_cache)} · Out {format_tokens(self.snap.turn_out)}",
                    duration=6.8,
                    pose="happy",
                )
            # Desktop toast notification when a long task finishes while Antigravity is unfocused
            if (
                self._tray
                and self.cfg.get("notify_on_complete", True)
                and not self.cfg.get("dnd_mode", False)
                and work_dur >= 25.0
            ):
                bounds = self.tracker.find_antigravity_window(ignore_hwnds=(int(self.winId()),))
                if bounds is None or not self.tracker.is_window_foreground(bounds.hwnd):
                    self._tray.showMessage(
                        "✦ 星月桌宠 · 任务完成",
                        f"本轮耗时约 {int(work_dur)}s，共 {format_tokens(total_turn)} token，快回来看看成果吧～",
                        QSystemTrayIcon.MessageIcon.Information,
                        5000,
                    )
        elif self.snap.turn_seq_id:
            self._last_turn_seq = self.snap.turn_seq_id

        bucket = 90 if self.snap.ctx_pct >= 90.0 else (75 if self.snap.ctx_pct >= 75.0 else 0)
        if bucket > self._last_compact_bucket:
            self._last_compact_bucket = bucket
            if not self.cfg.get("dnd_mode", False) and self.cfg.get("auto_bubble", False):
                self.show_temp_message("✦ 记忆槽提醒", self.dialogue.compact_alert(self.snap.ctx_pct), duration=7.5, pose="alert")
        elif bucket < self._last_compact_bucket:
            self._last_compact_bucket = bucket

        if (
            self.cfg.get("break_reminder", True)
            and not self.cfg.get("dnd_mode", False)
            and self.cfg.get("auto_bubble", False)
            and (now_m - self._last_break_prompt_at) >= 3600.0
            and (now_m - self._session_active_start) >= 3600.0
        ):
            self._last_break_prompt_at = now_m
            self.sound.play("purr")
            self.show_temp_message("☕ 护眼小提醒", self.dialogue.break_reminder(), duration=9.0, pose="sleepy")

        interval = max(45.0, float(self.cfg.get("chatter_interval_sec", 110)))
        if (
            not self.cfg.get("dnd_mode", False)
            and self.cfg.get("auto_bubble", False)
            and not self.override_message
            and self.snap.work_state == "idle"
            and now_m - self._last_chatter_at >= interval
        ):
            self._last_chatter_at = now_m
            self.greeting_text = self.dialogue.chat_or_greeting(str(self.cfg.get("quote_topic", "all")))
            if self.bubble_page == 5:
                self.update()

    def _on_track_tick(self) -> None:
        if self._dragging or self.self_test_mode:
            return
        self._reposition_to_anchor(force=False)

    def _reposition_to_anchor(self, force: bool = False) -> None:
        mode = str(self.cfg.get("anchor_mode", "composer_top_right"))
        if mode == "free_desktop":
            self._agy_missing_since = 0.0
            if force:
                fx = self.cfg.get("free_x")
                fy = self.cfg.get("free_y")
                if isinstance(fx, (int, float)) and isinstance(fy, (int, float)):
                    self.move(int(fx), int(fy))
                else:
                    geo = QApplication.primaryScreen().availableGeometry()
                    self.move(geo.right() - self.width() - 28, geo.bottom() - self.height() - 28)
            self._mirrored = self._compute_mirrored()
            if self._hidden_by_occlusion:
                self._hidden_by_occlusion = False
                self.show()
            return

        bounds = self.tracker.find_antigravity_window(ignore_hwnds=(int(self.winId()),))
        if bounds is None:
            if self._agy_missing_since == 0.0:
                self._agy_missing_since = time.monotonic()
            if self.cfg.get("follow_antigravity_only", True) and not self.cfg.get("always_on_top_global", False):
                if self.isVisible():
                    self._hidden_by_occlusion = True
                    self.hide()
                    self._food_popup.hide()
                    self._todo_popup.hide()
            # Graceful auto-exit (NOT setting manual_stopped) so next Antigravity launch wakes pet cleanly
            if self.cfg.get("auto_exit_with_antigravity", True) and (time.monotonic() - self._agy_missing_since) > 8.0:
                self._quit_app(set_manual_stopped=False)
            return

        self._agy_missing_since = 0.0
        screens = QApplication.screens()
        lx, ly, lw, lh = self.tracker.physical_to_logical(bounds, screens)

        if mode == "window_bottom_right":
            off_r, off_b = 18, 14
        else:
            off_r = int(self.cfg.get("offset_right", 75))
            off_b = int(self.cfg.get("offset_bottom", 114))

        target_x = lx + lw - off_r - self.width()
        target_y = ly + lh - off_b - self.height()
        target_x = max(lx - self.width() + 100, min(target_x, lx + lw - 40))
        target_y = max(ly - 20, min(target_y, ly + lh - 40))

        if not self.cfg.get("always_on_top_global", False):
            probe_lx = target_x + int(self._pet_rect.center().x())
            probe_ly = target_y + int(self._pet_rect.center().y())
            px, py = self.tracker.logical_to_physical_point(bounds, screens, probe_lx, probe_ly)
            if self.tracker.is_point_occluded(bounds.hwnd, px, py, ignore_hwnd=int(self.winId())):
                if self.isVisible():
                    self._hidden_by_occlusion = True
                    self.hide()
                    self._food_popup.hide()
                    self._todo_popup.hide()
                return

        if self._hidden_by_occlusion or not self.isVisible():
            self._hidden_by_occlusion = False
            self.move(target_x, target_y)
            self._mirrored = self._compute_mirrored()
            self.show()
            try:
                self.tracker.apply_no_activate(int(self.winId()))
            except Exception:
                pass
        elif force or abs(self.x() - target_x) > 1 or abs(self.y() - target_y) > 1:
            self.move(target_x, target_y)
            self._mirrored = self._compute_mirrored()

    # ===== Painting =====

    def paintEvent(self, _event) -> None:
        self._update_hit_rects()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        s = self._scale()
        if bool(self.cfg.get("dnd_mode", False)):
            painter.setOpacity(0.55)

        if self.cfg.get("star_aura", True):
            self._draw_star_aura(painter, s)

        pill_text = self._current_pill_text()
        if pill_text:
            self._draw_status_pill(painter, pill_text, s)

        if self.bubble_visible:
            self._draw_bubble(painter, s)

        self._draw_pet_sprite(painter, s)

        if (
            self._hover_pet
            or self._hover_toolbar_key
            or self._teaser_mode
            or self._food_popup.isVisible()
            or self._todo_popup.isVisible()
        ):
            self._draw_hover_toolbar(painter, s)

        self._draw_particles(painter)
        painter.end()

    def _current_pill_text(self) -> str:
        if self._teaser_mode:
            return "🪶 晃晃逗我玩～"
        if self.pomodoro_end_ts > 0:
            rem = max(0, int(self.pomodoro_end_ts - time.time()))
            mm, ss = divmod(rem, 60)
            return f"🍅 {mm:02d}:{ss:02d}"
        next_cd = self.todos.next_active_countdown()
        if next_cd is not None:
            txt, rem = next_cd
            mm, ss = divmod(rem, 60)
            short = txt[:7] + ("…" if len(txt) > 7 else "")
            return f"⏰ {mm:02d}:{ss:02d} {short}"
        if self.snap.status_pill:
            return self.snap.status_pill
        if self._stood_up_from_idle and self.cfg.get("prefer_seated", True) and not self.cfg.get("pinned_pose"):
            return "✦ 站起来活动一下"
        if self.cfg.get("dnd_mode", False):
            return "🌙 免打扰"
        return ""

    def _draw_star_aura(self, painter: QPainter, s: float) -> None:
        cx = self._pet_rect.center().x()
        by = self._pet_rect.bottom() - 2.5 * s
        # Subtle breathing link with anti-gravity float height
        bob_norm = (self._float_y / max(0.1, 2.6 * s))  # -1..+1
        rx = self._pet_rect.width() * (0.46 - 0.03 * bob_norm)
        ry = 8.5 * s
        pulse = 0.72 + 0.28 * math.sin(self._anim_t * 2.2)

        grad = QRadialGradient(cx, by, rx)
        grad.setColorAt(0.0, QColor(198, 155, 248, int(102 * pulse)))
        grad.setColorAt(0.55, QColor(244, 169, 206, int(58 * pulse)))
        grad.setColorAt(1.0, QColor(198, 155, 248, 0))
        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - rx, by - ry, rx * 2, ry * 2))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(245, 201, 123, int(142 * pulse)), 1.05))
        painter.drawEllipse(QRectF(cx - rx * 0.86, by - ry * 0.56, rx * 1.72, ry * 1.12))
        painter.setPen(QPen(QColor(198, 155, 248, int(110 * pulse)), 0.85))
        painter.drawEllipse(QRectF(cx - rx * 0.66, by - ry * 0.36, rx * 1.32, ry * 0.72))

        for phase in (0.0, math.pi):
            ang = self._anim_t * 1.2 + phase
            sx = cx + math.cos(ang) * rx * 0.82
            sy = by + math.sin(ang) * ry * 0.45
            _draw_four_point_star(painter, sx, sy, 3.0 * s, QColor(245, 201, 123, int(205 * pulse)))

        for m in self._aura_motes:
            ratio = 1.0 - (m.life / m.max_life)
            col = QColor(m.color)
            col.setAlpha(int(180 * max(0.0, ratio)))
            _draw_four_point_star(painter, m.x, m.y, m.size, col)

    def _draw_status_pill(self, painter: QPainter, text: str, s: float) -> None:
        font = QFont("Microsoft YaHei UI", max(7, int(round(8.2 * s))))
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(text)
        pw = min(self._pet_rect.width() + 34 * s, tw + 16.0 * s)
        ph = 20.0 * s
        cx = self._pet_rect.center().x()
        px = max(4.0, min(self.width() - pw - 4.0, cx - pw * 0.5))
        py = max(1.0, self._pet_rect.top() - ph + 2.0 * s)
        rect = QRectF(px, py, pw, ph)

        path = QPainterPath()
        path.addRoundedRect(rect, ph * 0.5, ph * 0.5)
        painter.fillPath(path, QColor(24, 18, 42, 238))
        painter.setPen(QPen(QColor(198, 155, 248, 168), 1.0))
        painter.drawPath(path)

        painter.setPen(COL_GOLD if ("🍅" in text or "⏰" in text or "🪶" in text) else COL_TEXT)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_pet_sprite(self, painter: QPainter, s: float) -> None:
        pose = self._current_pose()
        pm = self.sprites.get(pose) or self.sprites.get("idle")
        if pm is None or pm.isNull():
            return
        breath = 1.0 + 0.015 * math.sin(self._anim_t * 2.4)
        sy = self._squash_y * breath
        sx = (1.0 / max(0.75, min(1.3, self._squash_y))) * (1.0 - 0.008 * math.sin(self._anim_t * 2.4))
        sway_deg = 0.75 * math.sin(self._anim_t * 1.35) + self._cursor_tilt_deg

        anchor_x = self._pet_rect.center().x()
        anchor_y = self._pet_rect.bottom() + self._teaser_hop_y + self._float_y

        painter.save()
        glow = QRadialGradient(anchor_x, anchor_y - self._pet_rect.height() * 0.48, self._pet_rect.width() * 0.56)
        glow.setColorAt(0.0, QColor(198, 155, 248, 52))
        glow.setColorAt(1.0, QColor(198, 155, 248, 0))
        painter.setBrush(glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(
            QRectF(
                anchor_x - self._pet_rect.width() * 0.6,
                anchor_y - self._pet_rect.height() * 1.04,
                self._pet_rect.width() * 1.2,
                self._pet_rect.height() * 1.12,
            )
        )

        painter.translate(anchor_x, anchor_y)
        painter.rotate(sway_deg)
        painter.scale(-sx if self._mirrored else sx, sy)
        draw_rect = QRectF(
            -self._pet_rect.width() * 0.5,
            -self._pet_rect.height(),
            self._pet_rect.width(),
            self._pet_rect.height(),
        )
        painter.drawPixmap(draw_rect.toRect(), pm)
        painter.restore()

    def _draw_hover_toolbar(self, painter: QPainter, s: float) -> None:
        # Frosted dark-violet pill container backdrop
        pill = self._toolbar_pill_rect
        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill, pill.width() * 0.5, pill.width() * 0.5)
        painter.fillPath(pill_path, QColor(20, 15, 34, 212))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(216, 184, 250, 96), 1.0))
        painter.drawPath(pill_path)

        emoji_font = QFont("Segoe UI Emoji", max(7, int(round(7.8 * s))))
        sym_font = QFont("Segoe UI Symbol", max(8, int(round(9.0 * s))))
        tip_font = QFont("Microsoft YaHei UI", max(7, int(round(7.8 * s))))

        for key, icon, tip, rect in self._toolbar_rects:
            active = (
                key == self._hover_toolbar_key
                or (key == "teaser" and self._teaser_mode)
                or (key == "bubble" and not self.bubble_visible)
            )
            bg = QColor(198, 155, 248, 128) if active else QColor(36, 28, 56, 200)
            border = COL_PINK if active else QColor(216, 184, 250, 110)
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawEllipse(rect)
            painter.setPen(COL_TEXT)
            painter.setFont(sym_font if key == "menu" else emoji_font)
            painter.drawText(rect.adjusted(0, -0.5 * s, 0, 0.5 * s), Qt.AlignmentFlag.AlignCenter, icon)

            if key == self._hover_toolbar_key:
                painter.setFont(tip_font)
                fm = QFontMetricsF(tip_font)
                tw = fm.horizontalAdvance(tip) + 12 * s
                th = 19 * s
                if self._mirrored:
                    tx = rect.right() + 6 * s
                else:
                    tx = rect.left() - tw - 6 * s
                ty = rect.center().y() - th * 0.5
                t_rect = QRectF(tx, ty, tw, th)
                tp = QPainterPath()
                tp.addRoundedRect(t_rect, 6 * s, 6 * s)
                painter.fillPath(tp, QColor(19, 15, 31, 242))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(COL_PINK, 0.9))
                painter.drawPath(tp)
                painter.setPen(COL_TEXT)
                painter.drawText(t_rect, Qt.AlignmentFlag.AlignCenter, tip)

    def _draw_particles(self, painter: QPainter) -> None:
        for p in self._particles:
            ratio = 1.0 - (p.life / p.max_life)
            col = QColor(p.color)
            col.setAlpha(int(255 * max(0.0, ratio)))
            if p.kind == "heart":
                _draw_heart(painter, p.x, p.y, p.size * 0.85, col)
            else:
                _draw_four_point_star(painter, p.x, p.y, p.size, col)

    def _draw_bubble(self, painter: QPainter, s: float) -> None:
        rect = self._bubble_rect
        rad = 13.0 * s
        alpha_f = max(0.60, min(1.0, float(self.cfg.get("bubble_alpha", 0.94))))
        a_top = int(round(255 * alpha_f * 0.98))
        a_bot = int(round(255 * alpha_f))

        path = QPainterPath()
        path.addRoundedRect(rect, rad, rad)
        tail = QPainterPath()
        tail_y = rect.top() + 56.0 * s
        if self._mirrored:
            tail.moveTo(rect.left() + 1.5, tail_y - 6.0 * s)
            tail.lineTo(rect.left() - 9.5 * s, tail_y + 2.0 * s)
            tail.lineTo(rect.left() + 1.5, tail_y + 8.5 * s)
        else:
            tail.moveTo(rect.right() - 1.5, tail_y - 6.0 * s)
            tail.lineTo(rect.right() + 9.5 * s, tail_y + 2.0 * s)
            tail.lineTo(rect.right() - 1.5, tail_y + 8.5 * s)
        tail.closeSubpath()
        bubble_shape = path.united(tail)

        painter.fillPath(bubble_shape.translated(0, 3.0 * s), QColor(8, 5, 16, int(110 * alpha_f)))
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(29, 23, 46, a_top))
        grad.setColorAt(1.0, QColor(19, 15, 31, a_bot))
        painter.fillPath(bubble_shape, grad)

        painter.save()
        painter.setClipPath(path)
        shimmer = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
        shimmer.setColorAt(0.0, QColor(244, 169, 206, 145))
        shimmer.setColorAt(0.5, QColor(198, 155, 248, 200))
        shimmer.setColorAt(1.0, QColor(245, 201, 123, 145))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 2.2 * s), shimmer)
        painter.restore()

        painter.setPen(QPen(COL_BORDER, 1.15))
        painter.drawPath(bubble_shape)

        inner = rect.adjusted(12.0 * s, 9.0 * s, -12.0 * s, -8.0 * s)
        f_title = QFont("Microsoft YaHei UI", max(8, int(round(8.9 * s))))
        f_title.setWeight(QFont.Weight.DemiBold)
        f_big = QFont("Microsoft YaHei UI", max(11, int(round(14.0 * s))))
        f_big.setWeight(QFont.Weight.Bold)
        f_body = QFont("Microsoft YaHei UI", max(8, int(round(8.7 * s))))
        f_small = QFont("Microsoft YaHei UI", max(7, int(round(8.0 * s))))

        if self.override_message:
            painter.setFont(f_title)
            painter.setPen(COL_GOLD)
            painter.drawText(QRectF(inner.left(), inner.top(), inner.width() - 18 * s, 18 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.override_title or "✦ 星月提示")
            self._draw_bubble_close_btn(painter, s)
            painter.setFont(f_body)
            painter.setPen(COL_TEXT)
            painter.drawText(
                QRectF(inner.left(), inner.top() + 21 * s, inner.width(), inner.height() - 22 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                self.override_message,
            )
            return

        title = PAGE_TITLES[self.bubble_page % NUM_PAGES]
        painter.setFont(f_title)
        painter.setPen(COL_PRIMARY)
        painter.drawText(
            QRectF(inner.left(), inner.top(), inner.width() - 78 * s, 16 * s),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"✦ {title}",
        )
        dot_y = inner.top() + 8.0 * s
        dots_right = inner.right() - 17.0 * s
        for i in range(NUM_PAGES):
            dx = dots_right - (NUM_PAGES - 1 - i) * 9.0 * s - 3.0 * s
            active = i == (self.bubble_page % NUM_PAGES)
            painter.setBrush(COL_PINK if active else QColor(255, 255, 255, 58))
            painter.setPen(Qt.PenStyle.NoPen)
            r_dot = 2.7 * s if active else 1.9 * s
            painter.drawEllipse(QPointF(dx, dot_y), r_dot, r_dot)
        self._draw_bubble_close_btn(painter, s)

        y_cur = inner.top() + 20 * s
        pg = self.bubble_page % NUM_PAGES

        if pg == 0:
            # Page 0: Context HUD with colorful model badge
            pct = max(0.0, min(100.0, self._display_ctx_pct))
            painter.setFont(f_big)
            painter.setPen(COL_WARN if pct >= 80 else (COL_GOLD if pct >= 60 else COL_TEXT))
            painter.drawText(QRectF(inner.left(), y_cur, inner.width() * 0.48, 23 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{pct:.1f}%")

            badge_col = _model_badge_color(self.snap.model_label)
            painter.setFont(f_small)
            fm_m = QFontMetricsF(f_small)
            bw = min(inner.width() * 0.56, fm_m.horizontalAdvance(self.snap.model_label) + 12 * s)
            bh = 17.5 * s
            brect = QRectF(inner.right() - bw, y_cur + 2.5 * s, bw, bh)
            bp = QPainterPath()
            bp.addRoundedRect(brect, bh * 0.5, bh * 0.5)
            bg_c = QColor(badge_col)
            bg_c.setAlpha(42)
            bd_c = QColor(badge_col)
            bd_c.setAlpha(155)
            painter.fillPath(bp, bg_c)
            painter.setPen(QPen(bd_c, 0.9))
            painter.drawPath(bp)
            painter.setPen(badge_col)
            painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, self.snap.model_label)

            bar_y = y_cur + 27 * s
            self._draw_progress_bar(painter, QRectF(inner.left(), bar_y, inner.width(), 8.0 * s), pct / 100.0, warn=(pct >= 80))
            meta_y = bar_y + 13 * s
            painter.setFont(f_body)
            painter.setPen(COL_TEXT)
            painter.drawText(QRectF(inner.left(), meta_y, inner.width(), 18 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{format_tokens(self.snap.ctx_used)} / {format_tokens(self.snap.ctx_limit)}")
            painter.setPen(COL_MINT)
            painter.drawText(QRectF(inner.left(), meta_y, inner.width(), 18 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"Cache {self.snap.cache_hit_pct:.0f}%")
            painter.setFont(f_small)
            painter.setPen(COL_WARN if pct >= 75 else QColor(205, 194, 232, 235))
            hint = "建议输入 /compact 轻装上阵～" if pct >= 75 else (f"官方额度 {self.snap.quota_summary}" if self.snap.quota_available else "滚轮切页 · 双击猫娘喂零食")
            painter.drawText(QRectF(inner.left(), inner.bottom() - 17 * s, inner.width(), 17 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hint)

        elif pg == 1:
            # Page 1: Today Usage Ledger + stacked per-model color bar
            budget = max(1, self.snap.daily_budget)
            ratio = min(1.0, self._display_today_total / budget)
            painter.setFont(f_big)
            painter.setPen(COL_TEXT)
            painter.drawText(QRectF(inner.left(), y_cur, inner.width() * 0.65, 23 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, format_tokens(int(round(self._display_today_total))))
            painter.setFont(f_small)
            painter.setPen(COL_GOLD)
            painter.drawText(QRectF(inner.left() + inner.width() * 0.52, y_cur + 2 * s, inner.width() * 0.48, 20 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"≈ ${self.snap.today_cost_usd:.2f}")
            bar_y = y_cur + 26 * s
            self._draw_progress_bar(painter, QRectF(inner.left(), bar_y, inner.width(), 7.5 * s), ratio, warn=(ratio >= 0.9))

            # Stacked per-model breakdown thin strip when today has multi/any model usage
            models = list((self.snap.today_by_model or {}).items())
            if models:
                strip_y = bar_y + 10.5 * s
                strip_h = 3.5 * s
                m_sum = max(1, sum(v for _, v in models))
                sx = inner.left()
                for idx, (m_name, m_val) in enumerate(models[:5]):
                    sw = max(3.0 * s, inner.width() * (m_val / m_sum))
                    seg_col = _model_badge_color(m_name) if m_name else MODEL_BAR_COLORS[idx % len(MODEL_BAR_COLORS)]
                    painter.fillRect(QRectF(sx, strip_y, min(inner.right() - sx, sw - 1.0), strip_h), seg_col)
                    sx += sw
                    if sx >= inner.right():
                        break

            meta_y = bar_y + 16 * s
            painter.setFont(f_body)
            painter.setPen(COL_TEXT)
            painter.drawText(QRectF(inner.left(), meta_y, inner.width(), 17 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"今日 {self.snap.today_turns} 轮对话")
            painter.setPen(COL_MINT)
            painter.drawText(QRectF(inner.left(), meta_y, inner.width(), 17 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"省 ${self.snap.today_cache_saved_usd:.2f}")
            painter.setFont(f_small)
            painter.setPen(QColor(205, 194, 232, 235))
            painter.drawText(QRectF(inner.left(), inner.bottom() - 16 * s, inner.width(), 16 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"In {format_tokens(self.snap.today_in)} · Cache {format_tokens(self.snap.today_cache)} · Out {format_tokens(self.snap.today_out)}")

        elif pg == 2:
            t_tot = self.snap.turn_in + self.snap.turn_cache + self.snap.turn_out
            painter.setFont(f_big)
            painter.setPen(COL_TEXT)
            painter.drawText(QRectF(inner.left(), y_cur, inner.width() * 0.62, 23 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, format_tokens(t_tot))
            painter.setFont(f_small)
            painter.setPen(COL_PINK)
            painter.drawText(QRectF(inner.left() + inner.width() * 0.54, y_cur + 2 * s, inner.width() * 0.46, 20 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{self.snap.turn_steps} 步推理")
            rows = [
                ("Input / Out", f"{format_tokens(self.snap.turn_in)} / {format_tokens(self.snap.turn_out)}", COL_GOLD),
                ("Cache 命中", format_tokens(self.snap.turn_cache), COL_MINT),
                ("本会话累计", format_tokens(self.snap.session_total_tokens), COL_PRIMARY),
            ]
            ry = y_cur + 27 * s
            painter.setFont(f_body)
            for lbl, val, col in rows:
                painter.setPen(COL_SUBTEXT)
                painter.drawText(QRectF(inner.left(), ry, inner.width() * 0.5, 17 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lbl)
                painter.setPen(col)
                painter.drawText(QRectF(inner.left() + inner.width() * 0.45, ry, inner.width() * 0.55, 17 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, val)
                ry += 17.5 * s

        elif pg == 3:
            hist = self.snap.history_7d or []
            total_7d = sum(int(h.get("total", 0)) for h in hist)
            max_val = max([int(h.get("total", 0)) for h in hist] or [1])
            painter.setFont(f_small)
            painter.setPen(COL_TEXT)
            painter.drawText(QRectF(inner.left(), y_cur - 1 * s, inner.width() * 0.58, 15 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"7日合计 {format_tokens(total_7d)}")
            painter.setPen(COL_GOLD)
            painter.drawText(QRectF(inner.left() + inner.width() * 0.52, y_cur - 1 * s, inner.width() * 0.48, 15 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"峰值 {format_tokens(max_val)}")

            chart_top = y_cur + 17 * s
            chart_h = 48 * s
            n = max(1, len(hist))
            gap = 6.0 * s
            bw = (inner.width() - gap * (n - 1)) / n
            f_lbl = QFont("Microsoft YaHei UI", max(6, int(round(6.9 * s))))
            painter.setFont(f_lbl)
            for idx, h in enumerate(hist):
                val = int(h.get("total", 0))
                bx = inner.left() + idx * (bw + gap)
                bh = max(4.0 * s, (val / max(1, max_val)) * chart_h)
                by = chart_top + chart_h - bh
                is_today = idx == n - 1
                is_peak = val == max_val and val > 0
                bar_path = QPainterPath()
                bar_path.addRoundedRect(QRectF(bx, by, bw, bh), 3.0 * s, 3.0 * s)
                bg_grad = QLinearGradient(bx, by, bx, by + bh)
                if is_peak:
                    bg_grad.setColorAt(0.0, COL_GOLD)
                    bg_grad.setColorAt(1.0, COL_PINK)
                elif is_today:
                    bg_grad.setColorAt(0.0, COL_MINT)
                    bg_grad.setColorAt(1.0, COL_PRIMARY)
                else:
                    bg_grad.setColorAt(0.0, QColor(198, 155, 248, 225))
                    bg_grad.setColorAt(1.0, QColor(138, 112, 204, 150))
                painter.fillPath(bar_path, bg_grad)
                painter.setPen(COL_TEXT if is_today else COL_SUBTEXT)
                lbl = str(h.get("label", ""))[-2:]
                painter.drawText(QRectF(bx - 2, chart_top + chart_h + 2 * s, bw + 4, 13 * s), Qt.AlignmentFlag.AlignCenter, lbl)

        elif pg == 4:
            info = self.pet_state.summary()
            rem_exp = max(0, int(info["exp_needed"] - info["exp_in_level"]))
            painter.setFont(f_body)
            painter.setPen(COL_GOLD)
            painter.drawText(QRectF(inner.left(), y_cur, inner.width() * 0.65, 19 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"Lv.{info['level']} {info['title']}")
            painter.setFont(f_small)
            painter.setPen(COL_PINK)
            next_txt = f"距Lv.{info['level']+1} 差{rem_exp}♡" if info["level"] < 5 else f"满级 ♡{info['exp']}"
            painter.drawText(QRectF(inner.left() + inner.width() * 0.54, y_cur, inner.width() * 0.46, 19 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, next_txt)

            bar_y = y_cur + 22 * s
            self._draw_progress_bar(painter, QRectF(inner.left(), bar_y, inner.width(), 7.5 * s), info["progress"], warn=False)

            painter.setFont(f_small)
            painter.setPen(COL_SUBTEXT)
            painter.drawText(QRectF(inner.left(), bar_y + 11 * s, inner.width(), 16 * s), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"摸头 {info['pats']} · 投喂 {info['feeds']} · 陪伴 {info['turns_accompanied']} 轮")

            open_todo = self.todos.next_open_todo()
            todo_txt = f"📝 {open_todo['text']}" if open_todo else "📝 无待办 · 点右侧笔图标添加"
            painter.setFont(f_body)
            painter.setPen(COL_MINT if open_todo else QColor(186, 174, 214, 210))
            painter.drawText(
                QRectF(inner.left(), inner.bottom() - 21 * s, inner.width(), 20 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                todo_txt[:18] + ("…" if len(todo_txt) > 18 else ""),
            )

        else:
            topic = str(self.cfg.get("quote_topic", "all"))
            painter.setFont(f_body)
            painter.setPen(COL_TEXT)
            painter.drawText(
                QRectF(inner.left(), y_cur + 1 * s, inner.width(), inner.height() - 40 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                self.greeting_text,
            )
            painter.setFont(f_small)
            painter.setPen(COL_GOLD)
            painter.drawText(
                self._topic_hit_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"频道：{TOPIC_LABELS.get(topic, '全部混合')} ▾  (点切换)",
            )

    def _draw_bubble_close_btn(self, painter: QPainter, s: float) -> None:
        painter.setPen(COL_PINK if self._hover_bubble_close else QColor(192, 180, 220, 175))
        f = QFont("Microsoft YaHei UI", max(8, int(round(10.0 * s))))
        f.setWeight(QFont.Weight.Bold)
        painter.setFont(f)
        painter.drawText(self._bubble_close_rect, Qt.AlignmentFlag.AlignCenter, "−")

    def _draw_progress_bar(self, painter: QPainter, rect: QRectF, ratio: float, warn: bool = False) -> None:
        r = rect.height() * 0.5
        track = QPainterPath()
        track.addRoundedRect(rect, r, r)
        painter.fillPath(track, COL_TRACK)
        clamped = max(0.0, min(1.0, ratio))
        if clamped > 0.005:
            fill_w = max(rect.height(), rect.width() * clamped)
            fill_rect = QRectF(rect.left(), rect.top(), min(rect.width(), fill_w), rect.height())
            fill_path = QPainterPath()
            fill_path.addRoundedRect(fill_rect, r, r)
            grad = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            if warn:
                grad.setColorAt(0.0, COL_GOLD)
                grad.setColorAt(1.0, COL_WARN)
            else:
                grad.setColorAt(0.0, COL_PRIMARY)
                grad.setColorAt(0.6, COL_PINK)
                grad.setColorAt(1.0, COL_GOLD)
            painter.fillPath(fill_path, grad)

    # ===== Mouse & Wheel Interaction =====

    def leaveEvent(self, _event) -> None:
        self._hover_pet = False
        self._hover_toolbar_key = ""
        self._hover_bubble_close = False
        self.update()

    def _toolbar_hit(self, pos: QPointF) -> str:
        for key, _icon, _tip, rect in self._toolbar_rects:
            if rect.contains(pos):
                return key
        return ""

    def wheelEvent(self, event) -> None:
        if self.bubble_visible and self._bubble_rect.contains(event.position()):
            delta = event.angleDelta().y()
            if delta != 0:
                self._mark_active()
                self.override_message = None
                self.override_title = None
                step = -1 if delta > 0 else 1
                self.bubble_page = (self.bubble_page + step) % NUM_PAGES
                if self.bubble_page == 5:
                    self.greeting_text = self.dialogue.chat_or_greeting(str(self.cfg.get("quote_topic", "all")))
                self.cfg = save_config({"bubble_page": self.bubble_page})
                self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
                self.update()
                event.accept()
                return
        super().wheelEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        self._hover_toolbar_key = self._toolbar_hit(pos)
        self._hover_pet = self._hover_union_rect.contains(pos)
        self._hover_bubble_close = self.bubble_visible and self._bubble_close_rect.contains(pos)

        if self._press_pos_global is not None and self._press_win_pos is not None and self._press_on_pet:
            delta = event.globalPosition().toPoint() - self._press_pos_global
            if delta.manhattanLength() > 5:
                self._dragging = True
                self._food_popup.hide()
                self._todo_popup.hide()
                self.move(self._press_win_pos + delta)
                self._mirrored = self._compute_mirrored()
                return

        if self._hover_toolbar_key or self._hover_bubble_close or (self.bubble_visible and self._bubble_rect.contains(pos)):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._pet_rect.contains(pos):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._pet_rect.contains(event.position()):
            self._toggle_food_drawer()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            if self._hover_union_rect.contains(pos) or (self.bubble_visible and self._bubble_rect.contains(pos)):
                self._popup_menu(event.globalPosition().toPoint())
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if self.bubble_visible and self._bubble_close_rect.contains(pos):
                self.override_message = None
                self.bubble_visible = False
                self._bubble_auto_reopen_prev = False
                self.sound.play("pop")
                self.update()
                return

            tb_key = self._toolbar_hit(pos)
            if tb_key:
                self._handle_toolbar_action(tb_key, event.globalPosition().toPoint())
                return

            if self.bubble_visible and not self.override_message:
                # Clickable topic label on Page 5 cycles quote channels directly
                if self.bubble_page == 5 and self._topic_hit_rect.contains(pos):
                    cur_t = str(self.cfg.get("quote_topic", "all"))
                    idx = TOPIC_ORDER.index(cur_t) if cur_t in TOPIC_ORDER else 0
                    nxt = TOPIC_ORDER[(idx + 1) % len(TOPIC_ORDER)]
                    self._set_quote_topic(nxt)
                    self.sound.play("pop")
                    return
                for i, d_rect in enumerate(self._dot_rects):
                    if d_rect.contains(pos):
                        self.sound.play("pop")
                        self.bubble_page = i
                        if i == 5:
                            self.greeting_text = self.dialogue.chat_or_greeting(str(self.cfg.get("quote_topic", "all")))
                        self.cfg = save_config({"bubble_page": i})
                        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
                        self.update()
                        return

            self._press_pos_global = event.globalPosition().toPoint()
            self._press_win_pos = self.pos()
            self._press_on_pet = self._pet_rect.contains(pos)
            self._press_on_bubble = self.bubble_visible and self._bubble_rect.contains(pos)
            self._dragging = False
            if self._press_on_pet:
                self._squash_y = 0.85
                self._squash_v = 0.0
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        was_dragging = self._dragging
        on_pet = self._press_on_pet
        on_bubble = self._press_on_bubble
        self._press_pos_global = None
        self._press_win_pos = None
        self._press_on_pet = False
        self._press_on_bubble = False
        self._dragging = False
        self.setCursor(Qt.CursorShape.OpenHandCursor if self._hover_pet else Qt.CursorShape.ArrowCursor)

        if was_dragging and on_pet:
            self._squash_y = 0.87
            self._squash_v = 2.1
            self._save_dragged_position()
            return
        if on_pet:
            if self._teaser_mode:
                self._teaser_mode = False
                self.show_temp_message("🪶 收起逗猫棒", "玩得好开心呀～继续陪你工作咯。", duration=3.0, pose="happy", force=True)
            else:
                self._on_pat_pet()
        elif on_bubble:
            self._on_click_bubble()

    def _handle_toolbar_action(self, key: str, global_pos: QPoint) -> None:
        if key == "menu":
            self._popup_menu(global_pos)
        elif key == "feed":
            self._toggle_food_drawer()
        elif key == "todo":
            self._toggle_todo_popup()
        elif key == "teaser":
            self._toggle_teaser_mode()
        elif key == "bubble":
            self._toggle_bubble()

    def _place_popup_near_pet(self, popup: QWidget) -> None:
        popup.adjustSize()
        scr = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        geo = scr.availableGeometry() if scr else None
        px = self.x() + int(self._pet_rect.center().x()) - popup.width() // 2
        py = self.y() - popup.height() - 6
        if geo:
            px = max(geo.left() + 8, min(px, geo.right() - popup.width() - 8))
            if py < geo.top() + 8:
                py = self.y() + int(self._pet_rect.bottom()) + 6
        popup.move(px, py)

    def _toggle_food_drawer(self) -> None:
        if self._food_popup.isVisible():
            self._food_popup.hide()
            return
        self._todo_popup.hide()
        self._place_popup_near_pet(self._food_popup)
        self._food_popup.show()
        self._food_popup.raise_()

    def _toggle_todo_popup(self) -> None:
        if self._todo_popup.isVisible():
            self._todo_popup.hide()
            return
        self._food_popup.hide()
        self.todos.reload()
        self._todo_popup.refresh_list()
        self._place_popup_near_pet(self._todo_popup)
        self._todo_popup.show()
        self._todo_popup.raise_()
        self._todo_popup.activateWindow()
        self._todo_popup.input_edit.setFocus()

    def _toggle_teaser_mode(self) -> None:
        self._mark_active()
        self._teaser_mode = not self._teaser_mode
        self.sound.play("pop")
        if self._teaser_mode:
            self.show_temp_message("🪶 逗猫棒模式", "在姐姐身边晃晃鼠标试试看，再点我一次收起～", duration=4.0, pose="happy", force=True)
        self.update()

    def _on_feed_snack(self, food_id: str) -> None:
        self._mark_active()
        item, line, lvl_up, lvl, title = self.pet_state.feed(food_id)
        self._last_state_mtime = self._get_mtime(PET_STATE_PATH)
        self._squash_y = 0.78
        self._squash_v = 3.2
        if not self.cfg.get("dnd_mode", False):
            self.sound.play(item["sound"])
        self.spawn_particles(14 if item["id"] == "star_candy" else 10, kind=item["particle"])
        extra = f"\n🎉 羁绊升级：Lv.{lvl} {title}！" if lvl_up else ""
        self.show_temp_message(f"{item['emoji']} {item['name']}", line + extra, duration=4.8, pose=item["pose"], force=True)

    def _on_todo_event(self, kind: str) -> None:
        self._mark_active()
        self._last_todos_mtime = self._get_mtime(TODOS_PATH)
        if kind == "done":
            lvl_up, lvl, title = self.pet_state.record_todo_done()
            self._last_state_mtime = self._get_mtime(PET_STATE_PATH)
            self.sound.play("chime")
            self.spawn_particles(10, kind="star")
            extra = f"\n🎉 羁绊升级：Lv.{lvl} {title}！" if lvl_up else ""
            self.show_temp_message("✦ 待办完成！", self.dialogue.todo_done() + extra, duration=4.2, pose="happy", force=True)
        elif kind == "added_timer":
            self.sound.play("pop")
            self.show_temp_message("⏰ 倒计时已挂起", "到点姐姐会举星牌提醒你的哦～", duration=3.2, pose="alert", force=True)
        elif kind == "added":
            self.sound.play("pop")

    def _save_dragged_position(self) -> None:
        self._mark_active()
        mode = str(self.cfg.get("anchor_mode", "composer_top_right"))
        if mode == "free_desktop":
            self.cfg = save_config({"free_x": self.x(), "free_y": self.y()})
            self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
            self.show_temp_message("✦ 位置已保存", "记住这个桌面位置啦～", duration=3.0, pose="happy", force=True)
            return
        bounds = self.tracker.find_antigravity_window(ignore_hwnds=(int(self.winId()),))
        if bounds is None:
            return
        lx, ly, lw, lh = self.tracker.physical_to_logical(bounds, QApplication.screens())
        new_off_r = lx + lw - (self.x() + self.width())
        new_off_b = ly + lh - (self.y() + self.height())
        self.cfg = save_config({
            "anchor_mode": "composer_top_right",
            "offset_right": int(new_off_r),
            "offset_bottom": int(new_off_b),
        })
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self._mirrored = self._compute_mirrored()
        self.show_temp_message("✦ 已记住位置", MOVED_POS_LINE, duration=3.2, pose="happy", force=True)

    def _on_pat_pet(self) -> None:
        self._mark_active()
        now = time.monotonic()
        self._poke_times = [t for t in self._poke_times if now - t < 2.2]
        self._poke_times.append(now)
        self._squash_y = 0.80
        self._squash_v = 2.6
        lvl_up, lvl, title = self.pet_state.record_pat()
        self._last_state_mtime = self._get_mtime(PET_STATE_PATH)
        extra = f"\n🎉 羁绊升级：Lv.{lvl} {title}！" if lvl_up else ""

        # Click-only mode (default): clicking the pet cleanly toggles the left HUD bubble
        if not self.cfg.get("auto_bubble", False):
            if len(self._poke_times) >= 3:
                self._poke_times.clear()
                self.sound.play("purr")
                self.spawn_particles(12, kind="heart")
                self.bubble_visible = True
                self._bubble_auto_reopen_prev = True
                self.show_temp_message("✦ 连戳彩蛋！", self.dialogue.poke_combo() + extra, duration=4.2, pose="alert", force=True)
                return
            self.sound.play("pop")
            self.spawn_particles(6, kind="heart")
            if self.bubble_visible:
                self.bubble_visible = False
                self._bubble_auto_reopen_prev = False
                self.override_message = None
                self.override_title = None
            else:
                self.bubble_visible = True
                self._bubble_auto_reopen_prev = True
                self.override_message = None
                self.override_title = None
                self.override_pose = "happy"
                self.override_pose_until = now + 2.2
            self.update()
            return

        if len(self._poke_times) >= 3:
            self._poke_times.clear()
            self.sound.play("purr")
            self.spawn_particles(12, kind="heart")
            self.show_temp_message("✦ 连戳彩蛋！", self.dialogue.poke_combo() + extra, duration=4.2, pose="alert")
        else:
            self.sound.play("pop")
            self.spawn_particles(6, kind="heart")
            self.show_temp_message("✦ 摸头互动 (+1♡)", self.dialogue.pat() + extra, duration=3.6, pose="happy")

    def _on_click_bubble(self) -> None:
        self._mark_active()
        self.sound.play("pop")
        if self.override_message:
            self.override_message = None
            self.override_title = None
            self.update()
            return
        self.bubble_page = (self.bubble_page + 1) % NUM_PAGES
        if self.bubble_page == 5:
            self.greeting_text = self.dialogue.chat_or_greeting(str(self.cfg.get("quote_topic", "all")))
        self.cfg = save_config({"bubble_page": self.bubble_page})
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self.update()

    # ===== Context Menu =====

    def _popup_menu(self, global_pos: QPoint) -> None:
        self._build_context_menu().exec(global_pos)

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #1D172E;
                color: #F2EEFA;
                border: 1px solid rgba(216, 184, 250, 0.35);
                border-radius: 10px;
                padding: 6px 4px;
                font-family: "Microsoft YaHei UI";
                font-size: 12px;
            }
            QMenu::item { padding: 6px 20px 6px 14px; border-radius: 6px; }
            QMenu::item:selected { background-color: rgba(198, 155, 248, 0.25); color: #FFFFFF; }
            QMenu::separator { height: 1px; background: rgba(216, 184, 250, 0.18); margin: 4px 10px; }
        """)

        act_feed = QAction("🍰 投喂小零食抽屉", menu)
        act_feed.triggered.connect(self._toggle_food_drawer)
        menu.addAction(act_feed)

        act_todo = QAction("📝 紫晶待办 & 倒计时", menu)
        act_todo.triggered.connect(self._toggle_todo_popup)
        menu.addAction(act_todo)

        act_teaser = QAction(("✓ " if self._teaser_mode else "   ") + "🪶 星光逗猫棒模式", menu)
        act_teaser.triggered.connect(self._toggle_teaser_mode)
        menu.addAction(act_teaser)

        pose_menu = menu.addMenu("🎭 点播动作姿态")
        cur_pin = str(self.cfg.get("pinned_pose", ""))
        for key, label in POSE_LABELS.items():
            a = QAction(("● " if cur_pin == key else "○ ") + label, pose_menu)
            a.triggered.connect(lambda _=False, k=key: self._set_cfg_value("pinned_pose", k))
            pose_menu.addAction(a)

        stand_menu = menu.addMenu("⏱️ 待机站立时间")
        cur_stand = int(self.cfg.get("idle_stand_after_sec", 300))
        for sec, label in ((120, "2 分钟"), (300, "5 分钟（默认）"), (600, "10 分钟"), (900, "15 分钟")):
            a = QAction(("● " if abs(cur_stand - sec) < 15 else "○ ") + label, stand_menu)
            a.triggered.connect(lambda _=False, v=sec: self._set_cfg_value("idle_stand_after_sec", v))
            stand_menu.addAction(a)

        menu.addSeparator()

        act_reset = QAction("🎯 复位到对话框右上角", menu)
        act_reset.triggered.connect(self.reset_to_composer_top_right)
        menu.addAction(act_reset)

        mode_menu = menu.addMenu("⚓ 锚定模式")
        cur_mode = str(self.cfg.get("anchor_mode", "composer_top_right"))
        for label, key in (
            ("对话框右上角（推荐）", "composer_top_right"),
            ("窗口右下角", "window_bottom_right"),
            ("桌面自由停靠", "free_desktop"),
        ):
            a = QAction(("● " if cur_mode == key else "○ ") + label, mode_menu)
            a.triggered.connect(lambda _=False, k=key: self._set_cfg_value("anchor_mode", k, reposition=True))
            mode_menu.addAction(a)

        side_menu = menu.addMenu("🪞 气泡展开方向")
        cur_side = str(self.cfg.get("bubble_side", "auto"))
        for label, key in (("自动（靠左镜像）", "auto"), ("固定朝左", "left"), ("固定朝右", "right")):
            a = QAction(("● " if cur_side == key else "○ ") + label, side_menu)
            a.triggered.connect(lambda _=False, k=key: self._set_cfg_value("bubble_side", k, reposition=True))
            side_menu.addAction(a)

        alpha_menu = menu.addMenu("🪟 气泡透明度")
        cur_a = float(self.cfg.get("bubble_alpha", 0.94))
        for label, val in (("清透 (78%)", 0.78), ("标准 (94%)", 0.94), ("浓紫 (99%)", 0.99)):
            a = QAction(("● " if abs(cur_a - val) < 0.04 else "○ ") + label, alpha_menu)
            a.triggered.connect(lambda _=False, v=val: self._set_cfg_value("bubble_alpha", v))
            alpha_menu.addAction(a)

        topic_menu = menu.addMenu("💬 锦囊台词频道")
        cur_topic = str(self.cfg.get("quote_topic", "all"))
        for key, label in TOPIC_LABELS.items():
            a = QAction(("● " if cur_topic == key else "○ ") + label, topic_menu)
            a.triggered.connect(lambda _=False, k=key: self._set_quote_topic(k))
            topic_menu.addAction(a)

        scale_menu = menu.addMenu("🔍 缩放大小")
        cur_scale = self._scale()
        for val in (0.65, 0.8, 0.95, 1.15, 1.35):
            a = QAction(("● " if abs(cur_scale - val) < 0.05 else "○ ") + f"{val:.2f}x", scale_menu)
            a.triggered.connect(lambda _=False, v=val: self._set_scale(v))
            scale_menu.addAction(a)

        pomo_menu = menu.addMenu("🍅 番茄专注倒计时")
        for mins, lbl in ((25, "25 分钟专注"), (45, "45 分钟深度"), (15, "15 分钟小憩")):
            a = QAction(lbl, pomo_menu)
            a.triggered.connect(lambda _=False, m=mins, l=lbl: self._start_pomodoro(m, l))
            pomo_menu.addAction(a)
        if self.pomodoro_end_ts > 0:
            a_cancel = QAction("取消当前倒计时", pomo_menu)
            a_cancel.triggered.connect(self._cancel_pomodoro)
            pomo_menu.addAction(a_cancel)

        menu.addSeparator()

        for key, label in (
            ("auto_bubble", "自动弹出左侧数据气泡"),
            ("star_aura", "反重力星轨底座光环"),
            ("prefer_seated", "🪑 自动保持坐姿（久闲才站）"),
            ("break_reminder", "60分钟久坐护眼提醒"),
            ("notify_on_complete", "长任务后台完成通知"),
            ("auto_launch_with_antigravity", "✨ 点开 Antigravity 自动出现"),
            ("auto_exit_with_antigravity", "随 Antigravity 自动休眠"),
            ("always_on_top_global", "全局常驻置顶"),
            ("dnd_mode", "专注免打扰模式"),
            ("sound_enabled", "轻柔互动音效"),
        ):
            checked = bool(self.cfg.get(key, False))
            a = QAction(("✓ " if checked else "   ") + label, menu)
            a.triggered.connect(lambda _=False, k=key, v=not checked: self._toggle_flag(k, v))
            menu.addAction(a)

        autostart = is_autostart_enabled()
        act_auto = QAction(("✓ " if autostart else "   ") + "随 Windows 开机自启", menu)
        act_auto.triggered.connect(lambda: self._toggle_autostart(not autostart))
        menu.addAction(act_auto)

        act_bubble = QAction(("✓ " if self.bubble_visible else "   ") + "显示数据气泡", menu)
        act_bubble.triggered.connect(self._toggle_bubble)
        menu.addAction(act_bubble)

        menu.addSeparator()

        act_refresh = QAction("🔄 立即刷新统计", menu)
        act_refresh.triggered.connect(self._manual_refresh)
        menu.addAction(act_refresh)

        act_folder = QAction("📂 打开数据与账本目录", menu)
        act_folder.triggered.connect(lambda: os.startfile(str(DATA_DIR)))
        menu.addAction(act_folder)

        act_quit = QAction("🚪 退出星月桌宠", menu)
        act_quit.triggered.connect(lambda: self._quit_app(set_manual_stopped=True))
        menu.addAction(act_quit)
        return menu

    def reset_to_composer_top_right(self) -> None:
        self.cfg = save_config({
            "anchor_mode": "composer_top_right",
            "offset_right": DEFAULT_CONFIG["offset_right"],
            "offset_bottom": DEFAULT_CONFIG["offset_bottom"],
            "manual_stopped": False,
        })
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self._reposition_to_anchor(force=True)
        self.spawn_particles(8, kind="star")
        self.show_temp_message("✦ 位置已复位", RESET_POS_LINE, duration=3.5, pose="happy", force=True)

    def _set_cfg_value(self, key: str, value: Any, reposition: bool = False) -> None:
        self.cfg = save_config({key: value})
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self._mirrored = self._compute_mirrored()
        if reposition:
            self._reposition_to_anchor(force=True)
        self.update()

    def _set_quote_topic(self, topic: str) -> None:
        self.cfg = save_config({"quote_topic": topic, "bubble_page": 5})
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self.bubble_page = 5
        self.override_message = None
        self.greeting_text = self.dialogue.chat_or_greeting(topic)
        self.update()

    def _toggle_flag(self, key: str, new_val: bool) -> None:
        self.cfg = save_config({key: new_val})
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        if key == "sound_enabled":
            self.sound.enabled = new_val
            if new_val:
                self.sound.play("pop")
        elif key == "always_on_top_global":
            self._reposition_to_anchor(force=True)
        self.update()

    def _toggle_autostart(self, enable: bool) -> None:
        ok = set_autostart_enabled(enable)
        msg = "已开启随 Windows 开机自启～" if (enable and ok) else ("已关闭开机自启～" if not enable else "注册表写入被系统阻止啦")
        self.show_temp_message("🚀 开机自启", msg, duration=3.2, force=True)

    def _set_scale(self, value: float) -> None:
        self.cfg = save_config({"scale": value})
        self._last_cfg_mtime = self._get_mtime(CONFIG_PATH)
        self._apply_scale_geometry()
        self._reposition_to_anchor(force=True)

    def _start_pomodoro(self, mins: int, label: str) -> None:
        self.pomodoro_end_ts = time.time() + mins * 60
        self.pomodoro_label = label
        self.sound.play("pop")
        self.show_temp_message("🍅 专注开始", f"已开启「{label}」，到点姐姐会提醒你休息哦～", duration=4.0, pose="coding", force=True)

    def _cancel_pomodoro(self) -> None:
        self.pomodoro_end_ts = 0.0
        self.pomodoro_label = ""
        self.show_temp_message("🍅 已取消", "倒计时已清空～", duration=2.5, force=True)

    def _toggle_bubble(self) -> None:
        self.bubble_visible = not self.bubble_visible
        self._bubble_auto_reopen_prev = self.bubble_visible
        self.sound.play("pop")
        self.update()

    def _manual_refresh(self) -> None:
        self.snap = self.telemetry.poll(
            ctx_limit=int(self.cfg.get("context_limit", 524_288)),
            daily_budget=int(self.cfg.get("daily_token_budget", 30_000_000)),
            force_save=True,
        )
        self.override_message = None
        self.sound.play("pop")
        self.update()

    def _quit_app(self, set_manual_stopped: bool = False) -> None:
        self._force_exit = True
        self._food_popup.hide()
        self._todo_popup.hide()
        if set_manual_stopped:
            try:
                save_config({"manual_stopped": True})
            except Exception:
                pass
        if self._tray:
            self._tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if not self._force_exit and self._tray and self._tray.isVisible():
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
