'''PyWebView native desktop window controller with Windows file/folder dialogs.'''

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import webview


def _resolve_icon_path() -> str | None:
    if getattr(sys, 'frozen', False):
        base_dir = Path(getattr(sys, '_MEIPASS', Path(sys.executable).resolve().parent))
    else:
        base_dir = Path(__file__).resolve().parent.parent

    for candidate in (
        base_dir / 'assets' / 'icon.ico',
        base_dir / 'app' / 'static' / 'favicon.ico',
    ):
        if candidate.exists():
            return str(candidate)
    return None


class DesktopAPI:
    '''JavaScript-callable bridge for native Windows file and folder pickers.'''

    def __init__(self) -> None:
        self._window = None

    def attach(self, window) -> None:
        self._window = window

    def pick_files(self) -> list[str]:
        if self._window is None:
            return []
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=True,
            file_types=('Документы (*.docx;*.txt)', 'Все файлы (*.*)'),
        )
        return list(result) if result else []

    def save_docx_dialog(self, default_name: str = 'poem_punctuated.docx') -> str:
        if self._window is None:
            return ''
        result = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=default_name,
            file_types=('Документ Word (*.docx)',),
        )
        if not result:
            return ''
        path_str = result[0] if isinstance(result, (list, tuple)) else str(result)
        return path_str

    def open_folder(self, path: str) -> bool:
        target = Path(path)
        folder = target.parent if target.is_file() else target
        if not folder.exists():
            return False
        if sys.platform == 'win32':
            if target.is_file():
                subprocess.Popen(['explorer', '/select,', str(target)])
            else:
                os.startfile(str(folder))  # type: ignore[attr-defined]
            return True
        return False


class WindowManager:
    '''Manages the PyWebView Edge WebView2 main window.'''

    def __init__(self, server_url: str):
        self.server_url = server_url
        self.api = DesktopAPI()
        self.main_window = None

    def create_main_window(self):
        self.main_window = webview.create_window(
            title='Пунктуация стихов',
            url=self.server_url,
            width=1120,
            height=740,
            min_size=(900, 620),
            resizable=True,
            text_select=True,
            js_api=self.api,
        )
        self.api.attach(self.main_window)
        return self.main_window

    def start(self) -> None:
        icon_path = _resolve_icon_path()
        if icon_path:
            webview.start(debug=False, icon=icon_path)
        else:
            webview.start(debug=False)
