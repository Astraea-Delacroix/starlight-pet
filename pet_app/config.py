"""Configuration and persistent runtime paths for Starlight Pet."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = APP_ROOT / "assets"
SPRITES_DIR = ASSETS_DIR / "sprites"
LOGO_PATH = ASSETS_DIR / "logo.png"

DATA_DIR = Path(os.environ.get("STARLIGHT_PET_DATA_DIR") or (Path.home() / ".starlight-pet"))
CONFIG_PATH = DATA_DIR / "config.json"
LIVE_HOOK_PATH = DATA_DIR / "live_hook_state.json"
LEDGER_PATH = DATA_DIR / "ledger.json"
PET_STATE_PATH = DATA_DIR / "pet_state.json"
TODOS_PATH = DATA_DIR / "todos.json"
PID_PATH = DATA_DIR / "pet.pid"
SOUNDS_DIR = DATA_DIR / "sounds"
LOG_PATH = DATA_DIR / "pet.log"

AGY_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"

DEFAULT_CONFIG: dict[str, Any] = {
    "pet_name": "星月猫娘",
    "anchor_mode": "composer_top_right",  # composer_top_right | window_bottom_right | free_desktop
    "offset_right": 75,
    "offset_bottom": 114,
    "free_x": None,
    "free_y": None,
    "scale": 0.95,
    "follow_antigravity_only": True,
    "always_on_top_global": False,
    "sound_enabled": True,
    "sound_volume": 0.28,
    "auto_bubble": False,
    "dnd_mode": False,
    "manual_stopped": False,
    "daily_token_budget": 30_000_000,
    "context_limit": 524_288,
    "bubble_page": 0,  # 0=context, 1=usage, 2=turn, 3=trend, 4=bond, 5=chat
    "chatter_interval_sec": 110,
    "star_aura": True,
    "bubble_side": "auto",  # auto | left | right
    "break_reminder": True,
    "quote_topic": "all",  # all | companion | fullstack | security
    "bubble_alpha": 0.94,  # 0.78 | 0.94 | 0.99
    "notify_on_complete": True,
    "auto_launch_with_antigravity": True,
    "auto_exit_with_antigravity": True,
    "prefer_seated": True,
    "idle_stand_after_sec": 300,
    "pinned_pose": "",  # "" for auto, or idle|happy|thinking|coding|sleepy|alert
}

RUN_REG_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "StarlightPet"
LAUNCH_VBS_PATH = APP_ROOT / "launch_silent.vbs"


def ensure_data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically to avoid torn reads between Node hooks/sidecar and Python."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config() -> dict[str, Any]:
    ensure_data_dir()
    cfg = deepcopy(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, val in raw.items():
                    if key in DEFAULT_CONFIG:
                        cfg[key] = val
        except Exception:
            pass
    else:
        try:
            atomic_write_json(CONFIG_PATH, cfg)
        except Exception:
            pass
    # Clamp sensible bounds
    try:
        cfg["scale"] = max(0.6, min(1.6, float(cfg.get("scale", 0.95))))
    except (TypeError, ValueError):
        cfg["scale"] = 0.95
    try:
        cfg["sound_volume"] = max(0.0, min(1.0, float(cfg.get("sound_volume", 0.28))))
    except (TypeError, ValueError):
        cfg["sound_volume"] = 0.28
    try:
        cfg["daily_token_budget"] = max(100_000, int(cfg.get("daily_token_budget", 5_000_000)))
    except (TypeError, ValueError):
        cfg["daily_token_budget"] = 5_000_000
    try:
        cfg["context_limit"] = max(32_768, int(cfg.get("context_limit", 524_288)))
    except (TypeError, ValueError):
        cfg["context_limit"] = 524_288
    if cfg.get("anchor_mode") not in ("composer_top_right", "window_bottom_right", "free_desktop"):
        cfg["anchor_mode"] = "composer_top_right"
    if cfg.get("bubble_side") not in ("auto", "left", "right"):
        cfg["bubble_side"] = "auto"
    if cfg.get("quote_topic") not in ("all", "companion", "fullstack", "security"):
        cfg["quote_topic"] = "all"
    try:
        cfg["bubble_alpha"] = max(0.60, min(1.0, float(cfg.get("bubble_alpha", 0.94))))
    except (TypeError, ValueError):
        cfg["bubble_alpha"] = 0.94
    try:
        cfg["idle_stand_after_sec"] = max(30, min(3600, int(cfg.get("idle_stand_after_sec", 300))))
    except (TypeError, ValueError):
        cfg["idle_stand_after_sec"] = 300
    valid_poses = ("", "idle", "happy", "thinking", "coding", "sleepy", "alert")
    if cfg.get("pinned_pose") not in valid_poses:
        cfg["pinned_pose"] = ""
    try:
        cfg["idle_stand_after_sec"] = max(30, min(3600, int(cfg.get("idle_stand_after_sec", 300))))
    except (TypeError, ValueError):
        cfg["idle_stand_after_sec"] = 300
    try:
        cfg["bubble_page"] = int(cfg.get("bubble_page", 0)) % 6
    except (TypeError, ValueError):
        cfg["bubble_page"] = 0
    return cfg


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        res = subprocess.run(
            ["reg", "query", RUN_REG_KEY, "/v", RUN_REG_NAME],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False


def set_autostart_enabled(enabled: bool) -> bool:
    if sys.platform != "win32":
        return False
    try:
        if enabled:
            cmd = f'wscript.exe "{LAUNCH_VBS_PATH}"'
            subprocess.run(
                ["reg", "add", RUN_REG_KEY, "/v", RUN_REG_NAME, "/t", "REG_SZ", "/d", cmd, "/f"],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            subprocess.run(
                ["reg", "delete", RUN_REG_KEY, "/v", RUN_REG_NAME, "/f"],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        return is_autostart_enabled()
    except Exception:
        return False


def save_config(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    cfg.update(patch)
    # Enforce bounds again
    cfg["scale"] = max(0.6, min(1.6, float(cfg.get("scale", 0.95))))
    cfg["sound_volume"] = max(0.0, min(1.0, float(cfg.get("sound_volume", 0.28))))
    cfg["daily_token_budget"] = max(100_000, int(cfg.get("daily_token_budget", 5_000_000)))
    cfg["context_limit"] = max(32_768, int(cfg.get("context_limit", 524_288)))
    try:
        cfg["bubble_alpha"] = max(0.60, min(1.0, float(cfg.get("bubble_alpha", 0.94))))
    except (TypeError, ValueError):
        cfg["bubble_alpha"] = 0.94
    try:
        cfg["idle_stand_after_sec"] = max(30, min(3600, int(cfg.get("idle_stand_after_sec", 300))))
    except (TypeError, ValueError):
        cfg["idle_stand_after_sec"] = 300
    atomic_write_json(CONFIG_PATH, cfg)
    return cfg
