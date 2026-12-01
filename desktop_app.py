from __future__ import annotations

import base64
import socket
import threading
import time
from pathlib import Path

import uvicorn
import webview

from app.main import app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class DesktopApi:
    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._on_top = False

    def attach(self, window: webview.Window) -> None:
        self._window = window

    def close(self) -> None:
        if self._window:
            threading.Thread(target=self._window.destroy, daemon=True).start()

    def minimize(self) -> None:
        if self._window:
            threading.Thread(target=self._window.minimize, daemon=True).start()

    def toggle_top(self) -> bool:
        self._on_top = not self._on_top
        if self._window:
            val = self._on_top
            threading.Thread(
                target=lambda: setattr(self._window, "on_top", val),
                daemon=True,
            ).start()
        return self._on_top

    def open_file(self) -> dict[str, object]:
        if not self._window:
            return {"opened": False}
        was_top = self._on_top
        if was_top:
            self._window.on_top = False
        try:
            result = self._window.create_file_dialog(webview.OPEN_DIALOG)
        finally:
            if was_top:
                self._window.on_top = True
        if not result:
            return {"opened": False, "cancelled": True}
        path = Path(result[0] if isinstance(result, (list, tuple)) else result)
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        return {
            "opened": True,
            "name": path.name,
            "size": path.stat().st_size,
            "b64": b64,
        }

    def save_file(self, filename: str, b64_data: str) -> dict[str, object]:
        if not self._window:
            return {"saved": False, "error": "Window not attached"}

        downloads = str(Path.home() / "Downloads")
        was_top = self._on_top
        if was_top:
            self._window.on_top = False
        try:
            result = self._window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=downloads,
                save_filename=filename,
            )
        finally:
            if was_top:
                self._window.on_top = True

        if not result:
            return {"saved": False, "cancelled": True}

        target = result[0] if isinstance(result, (list, tuple)) else result
        raw = base64.b64decode(b64_data)
        Path(target).write_bytes(raw)
        return {"saved": True, "path": str(target)}


def _start_server(port: int) -> None:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    server.run()


def main() -> None:
    port = _find_free_port()
    t = threading.Thread(target=_start_server, args=(port,), daemon=True)
    t.start()

    for _ in range(40):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.05)

    api = DesktopApi()
    window = webview.create_window(
        title="CYBERCONVERT // DIAL",
        url=f"http://127.0.0.1:{port}",
        width=418,
        height=600,
        resizable=False,
        frameless=True,
        easy_drag=False,
        background_color="#05070e",
        js_api=api,
    )
    api.attach(window)
    webview.start()


if __name__ == "__main__":
    main()
