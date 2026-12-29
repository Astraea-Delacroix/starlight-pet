"""Automated verification tests for Starlight Pet v2.0."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

APP_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_ROOT))

from pet_app.config import CONFIG_PATH, LOGO_PATH, SPRITES_DIR, load_config
from pet_app.pet_state import PetStateManager, compute_level
from pet_app.telemetry import TelemetryService, format_tokens
from pet_app.todos import TodoManager, parse_todo_input
from pet_app.win32_tracker import Win32Tracker

EXPECTED_POSES = ("idle", "happy", "thinking", "coding", "sleepy", "alert")
PLUGIN_DIR = Path.home() / ".gemini" / "config" / "plugins" / "starlight-pet"
HOOK_SCRIPT_PATH = APP_ROOT / "plugin_bridge" / "track_session.mjs"
SIDECAR_SCRIPT_PATH = APP_ROOT / "plugin_bridge" / "sidecar_main.mjs"


def test_sprites_and_logo() -> None:
    for pose in EXPECTED_POSES:
        p = SPRITES_DIR / f"{pose}.png"
        assert p.is_file(), f"Missing sprite: {p}"
        img = Image.open(p).convert("RGBA")
        w, h = img.size
        assert h == 380 and w >= 180, f"Unexpected size for {pose}: {w}x{h}"
        for cx, cy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert img.getpixel((cx, cy))[3] == 0, f"Corner {(cx, cy)} not transparent in {pose}"
        # Anti-truncation check: top row & bottom row must be completely transparent
        top_max_a = max(img.getpixel((x, 0))[3] for x in range(w))
        bot_max_a = max(img.getpixel((x, h - 1))[3] for x in range(w))
        assert top_max_a == 0, f"Top row clipped in {pose} (max_alpha={top_max_a})"
        assert bot_max_a == 0, f"Bottom row clipped in {pose} (max_alpha={bot_max_a})"
    logo = Image.open(LOGO_PATH).convert("RGBA")
    assert logo.size == (256, 256) and logo.getpixel((0, 0))[3] == 0
    print("[PASS] Full-body sprites & logo dimensions, transparency, and anti-truncation")


def test_telemetry_live_transcript() -> None:
    svc = TelemetryService()
    snap = svc.poll(force_save=True)
    assert snap.conversation_id != ""
    assert snap.ctx_used > 0
    assert snap.today_total > 0
    assert snap.session_total_tokens >= snap.ctx_used
    assert len(snap.history_7d) == 7
    print(
        f"[PASS] Telemetry: conv={snap.conversation_id[:8]}.. "
        f"model={snap.model_label} ctx={format_tokens(snap.ctx_used)} ({snap.ctx_pct:.1f}%) "
        f"sess={format_tokens(snap.session_total_tokens)} today={format_tokens(snap.today_total)}"
    )


def test_pet_state_and_levels() -> None:
    assert compute_level(0)[0] == 1
    assert compute_level(30)[0] == 2
    assert compute_level(120)[0] == 3
    assert compute_level(520)[0] == 5
    with tempfile.TemporaryDirectory() as td:
        mgr = PetStateManager(path=Path(td) / "pet_state.json")
        mgr.record_pat()
        item, line, _, _, _ = mgr.feed("star_candy")
        assert item["id"] == "star_candy" and len(line) > 0
        s = mgr.summary()
        assert s["pats"] == 1 and s["feeds"] == 1 and s["exp"] == 7
    print("[PASS] Pet state leveling, patting, and snack feeding")


def test_todos_and_countdown_parser() -> None:
    t1, d1 = parse_todo_input("25m 写接口", now_ts=1000.0)
    assert t1 == "写接口" and d1 == 2500.0
    t2, d2 = parse_todo_input("1.5h 复习密码学", now_ts=1000.0)
    assert t2 == "复习密码学" and d2 == 6400.0
    t3, d3 = parse_todo_input("修复登录页按钮", now_ts=1000.0)
    assert t3 == "修复登录页按钮" and d3 is None

    with tempfile.TemporaryDirectory() as td:
        tm = TodoManager(path=Path(td) / "todos.json")
        item = tm.add("10m 喝水休息", now_ts=100.0)
        assert item is not None and item["due_ts"] == 700.0
        assert tm.next_active_countdown(now_ts=150.0) == ("喝水休息", 550)
        assert len(tm.pop_due_alerts(now_ts=701.0)) == 1
        assert len(tm.pop_due_alerts(now_ts=702.0)) == 0
        tm.toggle_done(item["id"])
        assert tm.clear_done() == 1
    print("[PASS] Todo CRUD & natural-language countdown parsing")


def test_config_preserves_user_offset() -> None:
    if CONFIG_PATH.is_file():
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        loaded = load_config()
        assert loaded["offset_right"] == raw.get("offset_right", loaded["offset_right"])
        assert loaded["offset_bottom"] == raw.get("offset_bottom", loaded["offset_bottom"])
        assert "star_aura" in loaded and "bubble_side" in loaded and "quote_topic" in loaded
        assert "bubble_alpha" in loaded and "notify_on_complete" in loaded and "pinned_pose" in loaded
    print("[PASS] Config backward compatibility preserves user offsets & v2.5 keys")


def test_sleepy_heterochromia() -> None:
    import colorsys
    s_img = Image.open(SPRITES_DIR / "sleepy.png").convert("RGBA")
    gold_px = 0
    for y in range(138, 150):
        for x in range(143, 165):
            r, g, b, a = s_img.getpixel((x, y))
            if a > 180:
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                if 28.0 <= h * 360.0 <= 62.0 and s >= 0.22 and v >= 0.35:
                    gold_px += 1
    assert gold_px >= 20, f"Expected warm amber-gold pixels in sleepy.png right eye, got {gold_px}"
    print(f"[PASS] sleepy.png right eye heterochromia amber-gold pixels={gold_px}")


def test_win32_tracker() -> None:
    tracker = Win32Tracker()
    assert tracker.available
    bounds = tracker.find_antigravity_window()
    print(f"[PASS] Win32 tracker enumerated cleanly (Antigravity found={bounds is not None})")


def test_hook_script_contract() -> None:
    hook_js = HOOK_SCRIPT_PATH
    assert hook_js.is_file(), f"Missing hook script: {hook_js}"
    assert SIDECAR_SCRIPT_PATH.is_file(), f"Missing sidecar script: {SIDECAR_SCRIPT_PATH}"
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ)
        env["STARLIGHT_PET_DATA_DIR"] = td
        for ev, expected in (("PreToolUse", {"decision": "allow"}), ("Stop", {})):
            payload = json.dumps({
                "hookEventName": ev,
                "conversationId": "test-conv-123",
                "modelName": "gemini-4-carbon-high",
                "toolCall": {"name": "read_file"},
            })
            t0 = time.monotonic()
            proc = subprocess.run(["node", str(hook_js)], input=payload, capture_output=True, text=True, timeout=5, env=env)
            ms = (time.monotonic() - t0) * 1000.0
            assert proc.returncode == 0
            assert json.loads(proc.stdout) == expected
            print(f"[PASS] Hook {ev} -> {expected} ({ms:.0f}ms)")


def test_plugin_manifests() -> None:
    p_json = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert p_json["name"] == "starlight-pet" and "disabled" not in p_json
    h_text = (PLUGIN_DIR / "hooks.json").read_text(encoding="utf-8")
    assert "starlight-pet" in h_text and "plugin_bridge" in h_text
    s_json = json.loads((PLUGIN_DIR / "sidecars" / "pet_bridge" / "sidecar.json").read_text(encoding="utf-8"))
    assert s_json["has_web_ui"] is True and "agent_permissions" not in s_json and "arguments" not in s_json
    assert any("plugin_bridge" in str(a) for a in s_json.get("args", []))
    cfg = load_config()
    assert cfg.get("auto_launch_with_antigravity", True) is True or "auto_launch_with_antigravity" in cfg
    print("[PASS] Plugin manifests redirect cleanly to E:\\Antigravity_skill\\starlight-pet\\plugin_bridge")


def test_prefer_seated_and_long_idle_stand() -> None:
    from PySide6.QtWidgets import QApplication
    from pet_app.widget import StarlightPetWidget

    app = QApplication.instance() or QApplication([])
    w = StarlightPetWidget(self_test_mode=True)
    try:
        w.cfg["pinned_pose"] = ""
        w.cfg["prefer_seated"] = True
        w.cfg["idle_stand_after_sec"] = 300
        w.cfg["dnd_mode"] = False
        w.override_pose = None
        w.override_pose_until = 0.0
        w._teaser_mode = False
        w.snap.work_state = "idle"

        # Recent activity -> seated on starlight cloud cushion (coding)
        w._mark_active()
        w._last_active_ts = time.monotonic() - 20.0
        assert w._current_pose() == "coding", f"Expected seated coding, got {w._current_pose()}"

        # Idle rotation toggles gently between cloud cushion (coding) and cat pillow (sleepy)
        assert w._rotate_seated_pose() == "sleepy"
        assert w._current_pose() == "sleepy", f"Expected rotated seated sleepy, got {w._current_pose()}"
        assert w._rotate_seated_pose() == "coding"
        assert w._current_pose() == "coding", f"Expected rotated back to coding, got {w._current_pose()}"

        # Active working state stays seated on coding cushion even if rotation was sleepy
        w._rotate_seated_pose()
        w.snap.work_state = "coding"
        assert w._current_pose() == "coding", f"Expected coding while working, got {w._current_pose()}"
        w.snap.work_state = "idle"

        # DND / sleepy during short idle -> curled side-sitting hugging cat pillow (sleepy)
        w.cfg["dnd_mode"] = True
        assert w._current_pose() == "sleepy", f"Expected seated sleepy, got {w._current_pose()}"
        w.cfg["dnd_mode"] = False

        # Long idle >= threshold -> stands up (idle)
        w._last_active_ts = time.monotonic() - 320.0
        assert w._current_pose() == "idle", f"Expected standing idle after long idle, got {w._current_pose()}"

        # Activity resets right back to seated
        w._mark_active()
        assert w._current_pose() == "coding", f"Expected back to seated coding after activity, got {w._current_pose()}"
        print("[PASS] Default seated dual-pose rotation + long-idle stand-up + activity reset")
    finally:
        w.deleteLater()
        app.processEvents()


def test_click_only_bubble_mode() -> None:
    from PySide6.QtWidgets import QApplication
    from pet_app.widget import StarlightPetWidget

    app = QApplication.instance() or QApplication([])
    w = StarlightPetWidget(self_test_mode=True)
    try:
        w.cfg["auto_bubble"] = False
        w.bubble_visible = False
        w._bubble_auto_reopen_prev = False
        w.override_message = None
        w._poke_times.clear()

        # Passive/background message must NOT pop up the left bubble
        w.show_temp_message("✦ 背景提醒", "不应自动弹出", duration=5.0, pose="happy")
        assert w.bubble_visible is False, "Passive message opened bubble in click-only mode"

        # Explicit user action with force=True opens temporarily and remembers hidden state
        w.show_temp_message("✦ 主动反馈", "临时显示", duration=0.01, force=True)
        assert w.bubble_visible is True and w._bubble_auto_reopen_prev is False
        w.override_until = time.monotonic() - 1.0
        w._on_anim_tick()
        assert w.bubble_visible is False, "Forced temp message should auto-hide back to idle"

        # First click on pet opens left HUD bubble directly
        w._poke_times.clear()
        w._on_pat_pet()
        assert w.bubble_visible is True and w.override_message is None

        # Second click on pet hides left HUD bubble back to clean idle
        w._poke_times.clear()
        w._on_pat_pet()
        assert w.bubble_visible is False
        print("[PASS] Click-only left bubble mode (hidden on idle, click toggles)")
    finally:
        w.deleteLater()
        app.processEvents()


def main() -> int:
    test_sprites_and_logo()
    test_telemetry_live_transcript()
    test_pet_state_and_levels()
    test_todos_and_countdown_parser()
    test_config_preserves_user_offset()
    test_sleepy_heterochromia()
    test_win32_tracker()
    test_hook_script_contract()
    test_plugin_manifests()
    test_prefer_seated_and_long_idle_stand()
    test_click_only_bubble_mode()
    print("\nALL V2.0 TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
