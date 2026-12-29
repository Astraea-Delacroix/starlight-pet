"""Bond/affinity progression and snack-feeding state for Starlight Pet."""

from __future__ import annotations

import json
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import PET_STATE_PATH, atomic_write_json, ensure_data_dir

LEVEL_TABLE: list[tuple[int, int, str]] = [
    (1, 0, "初遇星光"),
    (2, 30, "夜航学伴"),
    (3, 100, "星月知己"),
    (4, 250, "首席护肝官"),
    (5, 500, "永恒双子星"),
]

FOOD_ITEMS: dict[str, dict[str, Any]] = {
    "macaron": {
        "id": "macaron",
        "emoji": "🍓",
        "name": "星莓马卡龙",
        "exp": 4,
        "sound": "purr",
        "particle": "heart",
        "pose": "happy",
        "lines": [
            "啊呜～草莓香气在舌尖炸开啦，好感度 +4！",
            "酥酥软软的星莓马卡龙！姐姐的元气瞬间满格～",
            "偷藏一块下次写完大功能再吃……才怪，现在就吃掉！",
        ],
    },
    "coffee": {
        "id": "coffee",
        "emoji": "☕",
        "name": "冰美式特调",
        "exp": 3,
        "sound": "pop",
        "particle": "star",
        "pose": "coding",
        "lines": [
            "冰美式上线！代码 bug 见了我们都要绕道走～",
            "微苦提神！接下来 30 分钟一起高效专注吧。",
            "咕嘟咕嘟——咖啡因已注入星月核心，你也要少熬夜哦。",
        ],
    },
    "dango": {
        "id": "dango",
        "emoji": "🍡",
        "name": "桂花猫爪团子",
        "exp": 4,
        "sound": "purr",
        "particle": "heart",
        "pose": "happy",
        "lines": [
            "软糯糯的桂花香～耳朵都要开心得抖起来啦！",
            "Q 弹猫爪团子！和姐姐的按压手感一样好哦。",
            "嚼嚼……好幸福呀，今天也想一直陪在你屏幕右上角。",
        ],
    },
    "star_candy": {
        "id": "star_candy",
        "emoji": "💎",
        "name": "浓缩 Token 星糖",
        "exp": 6,
        "sound": "chime",
        "particle": "star",
        "pose": "alert",
        "lines": [
            "哇！闪闪发光的浓缩星糖，算力大补！好感度 +6～",
            "嘎嘣脆！吃下去感觉一次能读懂一整本 RFC 文档呢！",
            "紫金色的星糖味道像银河汽水～谢谢你的投喂！",
        ],
    },
}

DEFAULT_PET_STATE: dict[str, Any] = {
    "exp": 0,
    "pats": 0,
    "feeds": 0,
    "turns_accompanied": 0,
    "todos_completed": 0,
    "first_met_date": "",
    "last_feed_item": "",
    "last_feed_ts": 0.0,
    "pending_feed": None,
}


def compute_level(exp: int) -> tuple[int, str, int, int]:
    """Return (level, title, exp_in_level, exp_needed_for_next).
    At max level, exp_in_level == exp_needed_for_next for a full glowing bar.
    """
    val = max(0, int(exp))
    cur_lvl, cur_min, cur_title = LEVEL_TABLE[0]
    next_min: int | None = None
    for i, (lvl, threshold, title) in enumerate(LEVEL_TABLE):
        if val >= threshold:
            cur_lvl, cur_min, cur_title = lvl, threshold, title
            if i + 1 < len(LEVEL_TABLE):
                next_min = LEVEL_TABLE[i + 1][1]
            else:
                next_min = None
    if next_min is None:
        return cur_lvl, cur_title, max(1, val - cur_min), max(1, val - cur_min)
    return cur_lvl, cur_title, val - cur_min, max(1, next_min - cur_min)


class PetStateManager:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PET_STATE_PATH
        self.state: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        ensure_data_dir()
        st = dict(DEFAULT_PET_STATE)
        st["first_met_date"] = datetime.now().strftime("%Y-%m-%d")
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k in DEFAULT_PET_STATE:
                        if k in raw:
                            st[k] = raw[k]
            except Exception:
                pass
        else:
            try:
                atomic_write_json(self.path, st)
            except Exception:
                pass
        return st

    def reload(self) -> dict[str, Any]:
        self.state = self._load()
        return self.state

    def save(self) -> None:
        ensure_data_dir()
        try:
            atomic_write_json(self.path, self.state)
        except Exception:
            pass

    def _add_exp(self, delta: int) -> tuple[bool, int, str]:
        old_lvl, _, _, _ = compute_level(int(self.state.get("exp", 0)))
        self.state["exp"] = max(0, int(self.state.get("exp", 0)) + int(delta))
        new_lvl, new_title, _, _ = compute_level(self.state["exp"])
        return (new_lvl > old_lvl), new_lvl, new_title

    def record_pat(self) -> tuple[bool, int, str]:
        self.state["pats"] = int(self.state.get("pats", 0)) + 1
        res = self._add_exp(1)
        self.save()
        return res

    def record_turn(self) -> tuple[bool, int, str]:
        self.state["turns_accompanied"] = int(self.state.get("turns_accompanied", 0)) + 1
        res = self._add_exp(5)
        self.save()
        return res

    def record_todo_done(self) -> tuple[bool, int, str]:
        self.state["todos_completed"] = int(self.state.get("todos_completed", 0)) + 1
        res = self._add_exp(3)
        self.save()
        return res

    def feed(self, food_id: str) -> tuple[dict[str, Any], str, bool, int, str]:
        item = FOOD_ITEMS.get(food_id) or FOOD_ITEMS["macaron"]
        self.state["feeds"] = int(self.state.get("feeds", 0)) + 1
        self.state["last_feed_item"] = item["id"]
        self.state["last_feed_ts"] = time.time()
        self.state["pending_feed"] = None
        leveled_up, lvl, title = self._add_exp(int(item["exp"]))
        self.save()
        line = random.choice(item["lines"])
        return item, line, leveled_up, lvl, title

    def consume_pending_feed(self) -> str | None:
        self.reload()
        pending = self.state.get("pending_feed")
        if isinstance(pending, str) and pending in FOOD_ITEMS:
            self.state["pending_feed"] = None
            self.save()
            return pending
        return None

    def summary(self) -> dict[str, Any]:
        exp = int(self.state.get("exp", 0))
        lvl, title, cur_e, need_e = compute_level(exp)
        return {
            "exp": exp,
            "level": lvl,
            "title": title,
            "exp_in_level": cur_e,
            "exp_needed": need_e,
            "progress": min(1.0, cur_e / max(1, need_e)),
            "pats": int(self.state.get("pats", 0)),
            "feeds": int(self.state.get("feeds", 0)),
            "turns_accompanied": int(self.state.get("turns_accompanied", 0)),
            "todos_completed": int(self.state.get("todos_completed", 0)),
            "first_met_date": str(self.state.get("first_met_date", "")),
        }
