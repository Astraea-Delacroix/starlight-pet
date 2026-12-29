"""Read-only local telemetry parser for Antigravity transcripts, hooks, and 90-day ledger."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import (
    AGY_BRAIN_DIR,
    LEDGER_PATH,
    LIVE_HOOK_PATH,
    atomic_write_json,
    ensure_data_dir,
)

LEDGER_RETENTION_DAYS = 90
HOOK_ACTIVE_TIMEOUT_SEC = 90.0

# Approximate per-1M token pricing (USD) for reference API-equivalent value display
DEFAULT_PRICING = {
    "carbon": (2.50, 0.25, 15.00),     # (input, cache_read, output)
    "neon": (2.00, 0.20, 12.00),
    "helium": (1.00, 0.10, 6.00),
    "hydrogen": (0.30, 0.03, 2.50),
    "claude": (3.00, 0.30, 15.00),
    "default": (1.50, 0.15, 10.00),
}

TOOL_ACTIVITY_MAP = {
    "read_file": ("reading", "📖 研读源码…"),
    "view_file": ("reading", "📖 研读源码…"),
    "write_file": ("coding", "✍️ 编写代码…"),
    "edit_file": ("coding", "✍️ 编辑代码中…"),
    "replace_file_content": ("coding", "✍️ 修改代码中…"),
    "multi_replace_file_content": ("coding", "✍️ 重构代码中…"),
    "run_command": ("coding", "⚡ 执行命令…"),
    "search_web": ("searching", "🌐 联网检索…"),
    "grep_search": ("searching", "🔍 检索代码…"),
    "find_by_name": ("searching", "🔍 查找文件…"),
    "invoke_subagent": ("thinking", "✨ 调度分身…"),
    "list_plugin_accounts": ("reading", "🔑 检查账户…"),
    "call_mcp_tool": ("coding", "🧩 调用工具…"),
}


@dataclass
class TelemetrySnapshot:
    conversation_id: str = ""
    model_raw: str = ""
    model_label: str = "Gemini"
    # Context window
    ctx_used: int = 0
    ctx_limit: int = 524_288
    ctx_pct: float = 0.0
    cache_hit_pct: float = 0.0
    # Last turn usage
    turn_in: int = 0
    turn_cache: int = 0
    turn_out: int = 0
    turn_steps: int = 0
    turn_cost_usd: float = 0.0
    turn_cache_saved_usd: float = 0.0
    turn_seq_id: str = ""
    session_total_tokens: int = 0
    last_step_output_tokens: int = 0
    today_by_model: dict[str, int] = field(default_factory=dict)
    # Today cumulative usage
    today_date: str = ""
    today_in: int = 0
    today_cache: int = 0
    today_out: int = 0
    today_total: int = 0
    today_turns: int = 0
    today_cost_usd: float = 0.0
    today_cache_saved_usd: float = 0.0
    daily_budget: int = 5_000_000
    # 7-day history for sidecar chart
    history_7d: list[dict[str, Any]] = field(default_factory=list)
    # Live status from hook / transcript
    work_state: str = "idle"  # idle | thinking | coding | alert | sleepy | happy
    status_pill: str = ""
    active_tool: str = ""
    last_event: str = ""
    last_hook_ts: float = 0.0
    # Optional official agy quota snapshot
    quota_available: bool = False
    quota_summary: str = ""
    quota_pct: float | None = None
    updated_at: float = 0.0


def format_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        if n >= 100_000:
            return f"{n / 1_000:.0f}K"
        return f"{n / 1_000:.1f}K"
    return str(max(0, int(n)))


def friendly_model_name(raw: str) -> str:
    if not raw:
        return "Gemini"
    low = raw.lower()
    effort = ""
    for e in ("xhigh", "high", "medium", "low"):
        if re.search(rf"[-_\s\(]{e}\b", low):
            effort = f" ({e.capitalize()})"
            break
    if "carbon" in low:
        return f"Carbon{effort}"
    if "neon" in low:
        return f"Neon{effort}"
    if "helium" in low:
        return f"Helium{effort}"
    if "hydrogen" in low:
        return f"Hydrogen{effort}"
    if "argon" in low:
        return f"Argon{effort}"
    if "claude" in low:
        return f"Claude{effort}"
    if "gpt" in low:
        return f"GPT{effort}"
    return raw.strip()[:20]


def pricing_for_model(raw: str) -> tuple[float, float, float]:
    low = (raw or "").lower()
    for key, prices in DEFAULT_PRICING.items():
        if key != "default" and key in low:
            return prices
    return DEFAULT_PRICING["default"]


def calc_cost_and_saving(model: str, inp: int, cache: int, out: int) -> tuple[float, float]:
    p_in, p_cache, p_out = pricing_for_model(model)
    cost = (inp * p_in + cache * p_cache + out * p_out) / 1_000_000.0
    saved = (cache * max(0.0, p_in - p_cache)) / 1_000_000.0
    return cost, saved


def _local_date_from_iso(iso_str: str | None) -> str:
    if not iso_str:
        return datetime.now().strftime("%Y-%m-%d")
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d")
    except Exception:
        return datetime.now().strftime("%Y-%m-%d")


def _safe_int(val: Any) -> int:
    try:
        n = int(val)
        return n if n > 0 else 0
    except (TypeError, ValueError):
        return 0


class TelemetryService:
    def __init__(self, brain_dir: Path | None = None, ledger_path: Path | None = None) -> None:
        self.brain_dir = brain_dir or AGY_BRAIN_DIR
        self.ledger_path = ledger_path or LEDGER_PATH
        self._file_cache: dict[str, tuple[float, int, list[dict[str, Any]]]] = {}
        self._ledger: dict[str, Any] = self._load_ledger()
        self._last_ledger_save = 0.0
        self._last_quota_check = 0.0
        self._cached_quota: tuple[bool, str, float | None] = (False, "", None)

    def _load_ledger(self) -> dict[str, Any]:
        ensure_data_dir()
        if self.ledger_path.is_file():
            try:
                data = json.loads(self.ledger_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("days"), dict):
                    return data
            except Exception:
                pass
        return {"version": 1, "days": {}, "seen_steps": [], "seen_turns": []}

    def _prune_and_save_ledger(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_ledger_save < 10.0:
            return
        cutoff = (datetime.now() - timedelta(days=LEDGER_RETENTION_DAYS)).strftime("%Y-%m-%d")
        days = self._ledger.setdefault("days", {})
        for d in list(days.keys()):
            if d < cutoff:
                days.pop(d, None)
        # Keep seen sets bounded so ledger stays tiny
        if len(self._ledger.get("seen_steps", [])) > 15_000:
            self._ledger["seen_steps"] = self._ledger["seen_steps"][-10_000:]
        if len(self._ledger.get("seen_turns", [])) > 5_000:
            self._ledger["seen_turns"] = self._ledger["seen_turns"][-3_000:]
        try:
            atomic_write_json(self.ledger_path, self._ledger)
            self._last_ledger_save = now
        except Exception:
            pass

    def _read_live_hook(self) -> dict[str, Any]:
        if not LIVE_HOOK_PATH.is_file():
            return {}
        try:
            raw = json.loads(LIVE_HOOK_PATH.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _parse_transcript(self, path: Path) -> list[dict[str, Any]]:
        try:
            st = path.stat()
        except OSError:
            return []
        key = str(path)
        cached = self._file_cache.get(key)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return cached[2]

        steps: list[dict[str, Any]] = []
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict) and isinstance(obj.get("type"), str):
                        steps.append(obj)
        except OSError:
            return []
        self._file_cache[key] = (st.st_mtime, st.st_size, steps)
        return steps

    def _find_transcripts(self, hook: dict[str, Any]) -> tuple[list[tuple[str, Path, float]], str]:
        candidates: list[tuple[str, Path, float]] = []
        if self.brain_dir.is_dir():
            try:
                for entry in self.brain_dir.iterdir():
                    if not entry.is_dir():
                        continue
                    log_dir = entry / ".system_generated" / "logs"
                    t_path = log_dir / "transcript.jsonl"
                    if t_path.is_file():
                        try:
                            mt = t_path.stat().st_mtime
                            candidates.append((entry.name, t_path, mt))
                        except OSError:
                            pass
            except OSError:
                pass

        candidates.sort(key=lambda item: item[2], reverse=True)
        active_conv = str(hook.get("conversationId") or "").strip()
        hook_tpath = str(hook.get("transcriptPath") or "").strip()
        if hook_tpath and Path(hook_tpath).is_file() and active_conv:
            if not any(cid == active_conv for cid, _, _ in candidates):
                try:
                    candidates.insert(0, (active_conv, Path(hook_tpath), Path(hook_tpath).stat().st_mtime))
                except OSError:
                    pass
        if not active_conv and candidates:
            active_conv = candidates[0][0]
        elif active_conv and not any(cid == active_conv for cid, _, _ in candidates) and candidates:
            active_conv = candidates[0][0]
        return candidates, active_conv

    def _ingest_ledger(self, transcripts: list[tuple[str, Path, float]], today: str) -> bool:
        days = self._ledger.setdefault("days", {})
        seen_steps_list = self._ledger.setdefault("seen_steps", [])
        seen_steps = set(seen_steps_list)
        seen_turns_list = self._ledger.setdefault("seen_turns", [])
        seen_turns = set(seen_turns_list)
        changed = False

        # Only scan transcripts touched in the last 8 days to stay ultra fast
        min_mtime = time.time() - 8 * 86400
        for conv_id, t_path, mtime in transcripts:
            if mtime < min_mtime:
                continue
            steps = self._parse_transcript(t_path)
            for idx, st in enumerate(steps):
                s_idx = st.get("step_index", idx)
                s_type = st.get("type")
                created = st.get("created_at")
                day = _local_date_from_iso(created)
                if s_type == "USER_INPUT":
                    tkey = f"{conv_id}:u:{s_idx}"
                    if tkey not in seen_turns:
                        seen_turns.add(tkey)
                        seen_turns_list.append(tkey)
                        bucket = days.setdefault(
                            day,
                            {"in": 0, "cache": 0, "out": 0, "turns": 0, "cost_usd": 0.0, "saved_usd": 0.0},
                        )
                        bucket["turns"] = _safe_int(bucket.get("turns")) + 1
                        changed = True
                elif s_type == "PLANNER_RESPONSE":
                    inp = _safe_int(st.get("input_tokens"))
                    cache = _safe_int(st.get("cache_read_tokens"))
                    out = _safe_int(st.get("output_tokens"))
                    if inp + cache + out == 0:
                        continue
                    skey = f"{conv_id}:p:{s_idx}"
                    if skey not in seen_steps:
                        seen_steps.add(skey)
                        seen_steps_list.append(skey)
                        cost, saved = calc_cost_and_saving(str(st.get("model") or ""), inp, cache, out)
                        bucket = days.setdefault(
                            day,
                            {"in": 0, "cache": 0, "out": 0, "turns": 0, "cost_usd": 0.0, "saved_usd": 0.0},
                        )
                        bucket["in"] = _safe_int(bucket.get("in")) + inp
                        bucket["cache"] = _safe_int(bucket.get("cache")) + cache
                        bucket["out"] = _safe_int(bucket.get("out")) + out
                        bucket["cost_usd"] = round(float(bucket.get("cost_usd", 0.0)) + cost, 6)
                        bucket["saved_usd"] = round(float(bucket.get("saved_usd", 0.0)) + saved, 6)
                        changed = True

        days.setdefault(
            today,
            {"in": 0, "cache": 0, "out": 0, "turns": 0, "cost_usd": 0.0, "saved_usd": 0.0},
        )
        return changed

    def _maybe_check_agy_quota(self) -> tuple[bool, str, float | None]:
        now = time.monotonic()
        if now - self._last_quota_check < 300.0:
            return self._cached_quota
        self._last_quota_check = now
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe",
            Path.home() / ".gemini" / "bin" / "agy.exe",
        ]
        agy_bin = next((p for p in candidates if p.is_file()), None)
        if not agy_bin:
            self._cached_quota = (False, "", None)
            return self._cached_quota
        try:
            proc = subprocess.run(
                [str(agy_bin), "usage", "--json"],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                payload = json.loads(proc.stdout)
                if payload.get("status") == "SUCCESS":
                    groups = payload.get("command", {}).get("data", {}).get("groups", [])
                    lowest = None
                    label = ""
                    for g in groups:
                        for b in g.get("buckets", []):
                            frac = b.get("remainingFraction")
                            if isinstance(frac, (int, float)) and 0.0 <= frac <= 1.0:
                                if lowest is None or frac < lowest:
                                    lowest = float(frac)
                                    label = str(b.get("id") or g.get("name") or "")
                    if lowest is not None:
                        self._cached_quota = (True, f"{lowest * 100:.0f}% 剩余", lowest * 100.0)
                        return self._cached_quota
        except Exception:
            pass
        self._cached_quota = (False, "", None)
        return self._cached_quota

    def poll(self, ctx_limit: int = 524_288, daily_budget: int = 5_000_000, force_save: bool = False) -> TelemetrySnapshot:
        now_ts = time.time()
        today = datetime.now().strftime("%Y-%m-%d")
        hook = self._read_live_hook()
        transcripts, active_conv = self._find_transcripts(hook)
        changed = self._ingest_ledger(transcripts, today)
        if changed or force_save:
            self._prune_and_save_ledger(force=force_save)

        snap = TelemetrySnapshot(
            conversation_id=active_conv,
            ctx_limit=ctx_limit,
            daily_budget=daily_budget,
            today_date=today,
            updated_at=now_ts,
        )

        # Active conversation context & last turn breakdown
        active_path = next((p for cid, p, _ in transcripts if cid == active_conv), None)
        if active_path is not None:
            steps = self._parse_transcript(active_path)
            last_user_pos = -1
            for i, st in enumerate(steps):
                if st.get("type") == "USER_INPUT":
                    last_user_pos = i

            last_model_step: dict[str, Any] | None = None
            for st in reversed(steps):
                if st.get("type") == "PLANNER_RESPONSE" and (
                    _safe_int(st.get("input_tokens"))
                    + _safe_int(st.get("cache_read_tokens"))
                    + _safe_int(st.get("output_tokens"))
                    > 0
                ):
                    last_model_step = st
                    break

            if last_model_step is not None:
                inp = _safe_int(last_model_step.get("input_tokens"))
                cache = _safe_int(last_model_step.get("cache_read_tokens"))
                out = _safe_int(last_model_step.get("output_tokens"))
                snap.model_raw = str(last_model_step.get("model") or "")
                snap.model_label = friendly_model_name(snap.model_raw)
                snap.ctx_used = inp + cache + out
                snap.ctx_pct = min(100.0, (snap.ctx_used / max(1, ctx_limit)) * 100.0)
                snap.cache_hit_pct = (cache / max(1, inp + cache)) * 100.0 if (inp + cache) > 0 else 0.0

            turn_slice = steps[last_user_pos + 1 :] if last_user_pos >= 0 else steps
            sess_total = 0
            last_out_tok = 0
            for st in steps:
                if st.get("type") == "PLANNER_RESPONSE":
                    i_s = _safe_int(st.get("input_tokens"))
                    c_s = _safe_int(st.get("cache_read_tokens"))
                    o_s = _safe_int(st.get("output_tokens"))
                    sess_total += i_s + c_s + o_s
                    if o_s > 0:
                        last_out_tok = o_s
            snap.session_total_tokens = sess_total
            snap.last_step_output_tokens = last_out_tok
            t_in = t_cache = t_out = t_steps = 0
            t_cost = t_saved = 0.0
            for st in turn_slice:
                if st.get("type") == "PLANNER_RESPONSE":
                    i_t = _safe_int(st.get("input_tokens"))
                    c_t = _safe_int(st.get("cache_read_tokens"))
                    o_t = _safe_int(st.get("output_tokens"))
                    if i_t + c_t + o_t > 0:
                        t_in += i_t
                        t_cache += c_t
                        t_out += o_t
                        t_steps += 1
                        c_u, s_u = calc_cost_and_saving(str(st.get("model") or ""), i_t, c_t, o_t)
                        t_cost += c_u
                        t_saved += s_u
            snap.turn_in = t_in
            snap.turn_cache = t_cache
            snap.turn_out = t_out
            snap.turn_steps = t_steps
            snap.turn_cost_usd = t_cost
            snap.turn_cache_saved_usd = t_saved
            snap.turn_seq_id = f"{active_conv}:{last_user_pos}:{t_steps}"

        # Today ledger & 7-day history
        days = self._ledger.get("days", {})
        today_bucket = days.get(today, {})
        snap.today_in = _safe_int(today_bucket.get("in"))
        snap.today_cache = _safe_int(today_bucket.get("cache"))
        snap.today_out = _safe_int(today_bucket.get("out"))
        snap.today_total = snap.today_in + snap.today_cache + snap.today_out
        snap.today_turns = _safe_int(today_bucket.get("turns"))
        snap.today_cost_usd = float(today_bucket.get("cost_usd", 0.0))
        snap.today_cache_saved_usd = float(today_bucket.get("saved_usd", 0.0))

        # Per-model today breakdown (lightweight scan of cached transcripts touched recently)
        model_totals: dict[str, int] = {}
        recent_cutoff = time.time() - 86400 * 2
        for _, t_path, mtime in transcripts:
            if mtime < recent_cutoff:
                continue
            for st in self._parse_transcript(t_path):
                if st.get("type") == "PLANNER_RESPONSE" and _local_date_from_iso(st.get("created_at")) == today:
                    tot = _safe_int(st.get("input_tokens")) + _safe_int(st.get("cache_read_tokens")) + _safe_int(st.get("output_tokens"))
                    if tot > 0:
                        lbl = friendly_model_name(str(st.get("model") or ""))
                        model_totals[lbl] = model_totals.get(lbl, 0) + tot
        snap.today_by_model = dict(sorted(model_totals.items(), key=lambda kv: kv[1], reverse=True)[:5])

        hist: list[dict[str, Any]] = []
        for offset in range(6, -1, -1):
            d_str = (datetime.now() - timedelta(days=offset)).strftime("%Y-%m-%d")
            b = days.get(d_str, {})
            tot = _safe_int(b.get("in")) + _safe_int(b.get("cache")) + _safe_int(b.get("out"))
            hist.append({
                "date": d_str,
                "label": d_str[5:],
                "total": tot,
                "turns": _safe_int(b.get("turns")),
                "cost_usd": round(float(b.get("cost_usd", 0.0)), 4),
            })
        snap.history_7d = hist

        # Work state from live hook
        hook_ts = float(hook.get("updatedAt", 0.0) or 0.0)
        if hook_ts > 1e12:
            hook_ts /= 1000.0
        snap.last_hook_ts = hook_ts
        snap.last_event = str(hook.get("event") or "")
        snap.active_tool = str(hook.get("toolName") or "")
        hook_model = str(hook.get("modelName") or "")
        if hook_model and (not snap.model_raw or hook_model.lower() != "auto"):
            snap.model_label = friendly_model_name(hook_model)

        age = now_ts - hook_ts if hook_ts > 0 else 9999.0
        if age < HOOK_ACTIVE_TIMEOUT_SEC:
            ev = snap.last_event
            if ev == "PreInvocation":
                snap.work_state = "thinking"
                snap.status_pill = "✦ 思考中…"
            elif ev == "PreToolUse":
                mapped_state, pill = TOOL_ACTIVITY_MAP.get(snap.active_tool, ("coding", f"执行 {snap.active_tool}…" if snap.active_tool else "处理中…"))
                snap.work_state = "coding" if mapped_state in ("coding", "reading", "searching") else mapped_state
                snap.status_pill = pill
            elif ev == "PostToolUse":
                snap.work_state = "thinking"
                snap.status_pill = "✦ 整理结果…"
            elif ev == "Stop":
                if age < 6.0:
                    snap.work_state = "happy"
                    snap.status_pill = "✦ 本轮完成！"
                else:
                    snap.work_state = "idle"
                    snap.status_pill = ""
            else:
                snap.work_state = "idle"
                snap.status_pill = ""
        else:
            # Late night sleepy visual cue if completely idle
            hour = datetime.now().hour
            snap.work_state = "sleepy" if (hour >= 1 and hour < 6) else "idle"
            snap.status_pill = ""

        # High context gentle alert state when idle
        if snap.work_state == "idle" and snap.ctx_pct >= 80.0:
            snap.work_state = "alert"

        q_ok, q_sum, q_pct = self._maybe_check_agy_quota()
        snap.quota_available = q_ok
        snap.quota_summary = q_sum
        snap.quota_pct = q_pct
        return snap
