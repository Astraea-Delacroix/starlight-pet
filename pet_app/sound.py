"""Synthesized gentle chime/pop WAV sound effects played via PySide6 QSoundEffect."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from .config import SOUNDS_DIR

SAMPLE_RATE = 44100


def _write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            val = max(-1.0, min(1.0, s))
            frames += struct.pack("<h", int(val * 32767))
        wf.writeframes(bytes(frames))


def _gen_pop() -> list[float]:
    """Cute soft bubble pop for clicking / pressing the pet."""
    dur = 0.085
    n = int(SAMPLE_RATE * dur)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        u = i / n
        freq = 390.0 + 340.0 * (u ** 0.7)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.sin(math.pi * min(1.0, u / 0.14)) * math.exp(-u * 5.2)
        out.append(0.38 * env * math.sin(phase))
    return out


def _gen_purr() -> list[float]:
    """Soft twinkling bell chirp for headpats."""
    dur = 0.22
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.008) * math.exp(-t * 14.0)
        sig = 0.55 * math.sin(2.0 * math.pi * 880.0 * t) + 0.35 * math.sin(2.0 * math.pi * 1318.5 * t)
        if t > 0.055:
            t2 = t - 0.055
            env2 = min(1.0, t2 / 0.008) * math.exp(-t2 * 13.0)
            sig = sig * 0.45 + 0.65 * env2 * math.sin(2.0 * math.pi * 1567.98 * t2)
        out.append(0.28 * env * sig)
    return out


def _gen_chime() -> list[float]:
    """Gentle starlight arpeggio chime when a turn completes or timer ends."""
    notes = [(0.0, 587.33), (0.075, 880.0), (0.15, 1174.66)]  # D5 -> A5 -> D6
    dur = 0.55
    n = int(SAMPLE_RATE * dur)
    out = [0.0] * n
    for start, freq in notes:
        s_idx = int(start * SAMPLE_RATE)
        for i in range(s_idx, n):
            t = (i - s_idx) / SAMPLE_RATE
            env = min(1.0, t / 0.01) * math.exp(-t * 6.5)
            out[i] += 0.22 * env * (
                math.sin(2.0 * math.pi * freq * t)
                + 0.25 * math.sin(2.0 * math.pi * freq * 2.0 * t)
            )
    return out


def ensure_sound_files() -> dict[str, Path]:
    paths = {
        "pop": SOUNDS_DIR / "pop.wav",
        "purr": SOUNDS_DIR / "purr.wav",
        "chime": SOUNDS_DIR / "chime.wav",
    }
    if not paths["pop"].is_file():
        _write_wav(paths["pop"], _gen_pop())
    if not paths["purr"].is_file():
        _write_wav(paths["purr"], _gen_purr())
    if not paths["chime"].is_file():
        _write_wav(paths["chime"], _gen_chime())
    return paths


class SoundManager:
    """Zero-dependency QtMultimedia sound player with safe fallback if audio device is missing."""

    def __init__(self, enabled: bool = True, volume: float = 0.28) -> None:
        self.enabled = enabled
        self.volume = max(0.0, min(1.0, volume))
        self._effects: dict[str, object] = {}
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            files = ensure_sound_files()
            for name, path in files.items():
                eff = QSoundEffect()
                eff.setSource(QUrl.fromLocalFile(str(path)))
                eff.setVolume(self.volume)
                self._effects[name] = eff
        except Exception:
            self._effects = {}

    def set_volume(self, volume: float) -> None:
        self.volume = max(0.0, min(1.0, float(volume)))
        for eff in self._effects.values():
            try:
                eff.setVolume(self.volume)
            except Exception:
                pass

    def play(self, name: str) -> None:
        if not self.enabled or self.volume <= 0.01:
            return
        eff = self._effects.get(name)
        if eff is None:
            return
        try:
            eff.stop()
            eff.play()
        except Exception:
            pass
