"""Single-instance entrypoint for Starlight Pet (supports --self-test <png_path>)."""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from pathlib import Path

# Allow running directly as `python pet_app/main.py`
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet_app.config import LOG_PATH, PID_PATH, ensure_data_dir, save_config


def _log_error(text: str) -> None:
    try:
        ensure_data_dir()
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except Exception:
        pass


def _is_pid_running(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == 259  # STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _acquire_pid_lock() -> bool:
    ensure_data_dir()
    if PID_PATH.is_file():
        try:
            old_pid = int(PID_PATH.read_text(encoding="utf-8").strip())
            if _is_pid_running(old_pid):
                return False
        except Exception:
            pass
    try:
        PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass
    return True


def _release_pid_lock() -> None:
    try:
        if PID_PATH.is_file():
            cur = PID_PATH.read_text(encoding="utf-8").strip()
            if cur == str(os.getpid()):
                PID_PATH.unlink(missing_ok=True)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    self_test_out: Path | None = None
    if "--self-test" in args:
        idx = args.index("--self-test")
        if idx + 1 < len(args):
            self_test_out = Path(args[idx + 1])

    if self_test_out is None:
        if not _acquire_pid_lock():
            return 0
        # Launching explicitly clears manual_stopped flag
        try:
            save_config({"manual_stopped": False})
        except Exception:
            pass

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter
    from PySide6.QtWidgets import QApplication

    from pet_app.widget import StarlightPetWidget

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("StarlightPet")

    widget = StarlightPetWidget(self_test_mode=(self_test_out is not None))

    if self_test_out is not None:
        # Render 2x2 showcase grid on dark #130F1F backdrop:
        # (1) Context + Star Aura + Hover toolbar, (2) 7-Day Trend Sparkbars,
        # (3) Bond & Todo + Star Aura, (4) Mirrored left mode + Happy Wave
        from PySide6.QtGui import QImage

        self_test_out.parent.mkdir(parents=True, exist_ok=True)
        widget.override_message = None
        widget.bubble_visible = True
        widget._display_ctx_pct = widget.snap.ctx_pct
        widget._display_today_total = float(widget.snap.today_total)
        widget._hover_pet = True
        widget._anim_t = 0.8
        widget.show()

        def grab_state(page: int, pose: str | None, pill: str, mirrored: bool = False, hover_tb: str = ""):
            widget.bubble_page = page
            widget.override_pose = pose
            widget.override_pose_until = 1e12 if pose else 0.0
            widget.snap.status_pill = pill
            widget._mirrored = mirrored
            widget._hover_toolbar_key = hover_tb
            widget.repaint()
            app.processEvents()
            return widget.grab()

        shots = [
            grab_state(0, "thinking", "✦ 思考中…", False, "feed"),
            grab_state(1, "coding", "✍️ 编写代码…", False, ""),
            grab_state(4, "sleepy", "⏰ 18:20 写接口", False, ""),
            grab_state(5, "happy", "✦ 镜像模式！", True, "todo"),
        ]
        widget.hide()

        dpr = max(1.0, float(shots[0].devicePixelRatio()))
        lw = int(round(shots[0].width() / dpr))
        lh = int(round(shots[0].height() / dpr))
        pad = 22
        cw = lw * 2 + pad * 3
        ch = lh * 2 + pad * 3
        img = QImage(int(round(cw * dpr)), int(round(ch * dpr)), QImage.Format.Format_ARGB32)
        img.setDevicePixelRatio(dpr)
        img.fill(QColor(19, 15, 31, 255))
        painter = QPainter(img)
        for idx, pm in enumerate(shots):
            r, c = divmod(idx, 2)
            ox = pad + c * (lw + pad)
            oy = pad + r * (lh + pad)
            painter.setPen(QColor(216, 184, 250, 120))
            painter.drawLine(ox, oy + lh, ox + lw, oy + lh)
            painter.drawPixmap(ox, oy, pm)
        painter.end()
        img.save(str(self_test_out), "PNG")
        return 0

    widget.show()
    try:
        return app.exec()
    finally:
        _release_pid_lock()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        _log_error(traceback.format_exc())
        raise
