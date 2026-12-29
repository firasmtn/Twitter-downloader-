"""
X Video Downloader (Android / Kivy + yt-dlp)
Build to APK with Buildozer or the included GitHub Actions workflow.
"""

import os
import re
import threading
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import get_color_from_hex, platform

TWITTER_URL_RE = re.compile(
    r"^https?://(www\.|mobile\.)?(twitter\.com|x\.com)/[A-Za-z0-9_]+/status/\d+",
    re.IGNORECASE,
)

QUALITY_MAP = {
    "Best Quality (MP4)": "best[ext=mp4]/best",
    "720p HD (MP4)": "best[height<=720][ext=mp4]/best[height<=720]",
    "480p SD (MP4)": "best[height<=480][ext=mp4]/best[height<=480]",
    "Audio Only (M4A)": "bestaudio[ext=m4a]/bestaudio/best",
}


def get_save_directory() -> str:
    if platform == "android":
        target = "/storage/emulated/0/Movies/XDownloader"
    else:
        target = str(Path.home() / "Downloads" / "XDownloader")
    os.makedirs(target, exist_ok=True)
    return target


class DownloaderLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(20), spacing=dp(14), **kwargs)
        Window.clearcolor = get_color_from_hex("#F7F9FA")
        self.is_downloading = False

        if platform == "android":
            self._request_android_permissions()

        # Header
        title = Label(
            text="X Video Downloader",
            font_size=dp(24),
            bold=True,
            color=get_color_from_hex("#0F1419"),
            size_hint_y=None,
            height=dp(44),
        )
        subtitle = Label(
            text="Paste an X / Twitter status link and choose quality",
            font_size=dp(13),
            color=get_color_from_hex("#536471"),
            size_hint_y=None,
            height=dp(24),
        )
        self.add_widget(title)
        self.add_widget(subtitle)

        # URL input row
        self.url_input = TextInput(
            hint_text="https://x.com/user/status/...",
            multiline=False,
            size_hint_y=None,
            height=dp(50),
            padding=[dp(12), dp(14)],
            background_color=get_color_from_hex("#FFFFFF"),
            foreground_color=get_color_from_hex("#0F1419"),
            cursor_color=get_color_from_hex("#1D9BF0"),
        )
        self.add_widget(self.url_input)

        # Paste & Clear buttons row
        action_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        self.paste_btn = Button(
            text="Paste Link",
            background_normal="",
            background_color=get_color_from_hex("#E8F5FD"),
            color=get_color_from_hex("#1D9BF0"),
            bold=True,
        )
        self.paste_btn.bind(on_release=self._paste_link)

        self.clear_btn = Button(
            text="Clear",
            background_normal="",
            background_color=get_color_from_hex("#EFF3F4"),
            color=get_color_from_hex("#536471"),
        )
        self.clear_btn.bind(on_release=self._clear_link)

        action_row.add_widget(self.paste_btn)
        action_row.add_widget(self.clear_btn)
        self.add_widget(action_row)

        # Quality selector
        self.quality_spinner = Spinner(
            text="Best Quality (MP4)",
            values=list(QUALITY_MAP.keys()),
            size_hint_y=None,
            height=dp(48),
            background_normal="",
            background_color=get_color_from_hex("#FFFFFF"),
            color=get_color_from_hex("#0F1419"),
        )
        self.add_widget(self.quality_spinner)

        # Download button
        self.download_btn = Button(
            text="Download Video",
            size_hint_y=None,
            height=dp(54),
            background_normal="",
            background_color=get_color_from_hex("#1D9BF0"),
            color=get_color_from_hex("#FFFFFF"),
            font_size=dp(16),
            bold=True,
        )
        self.download_btn.bind(on_release=self._start_download)
        self.add_widget(self.download_btn)

        # Progress bar
        self.progress_bar = ProgressBar(
            max=100,
            value=0,
            size_hint_y=None,
            height=dp(18),
        )
        self.add_widget(self.progress_bar)

        # Status label
        self.status_label = Label(
            text="Ready",
            font_size=dp(13),
            color=get_color_from_hex("#536471"),
            size_hint_y=None,
            height=dp(60),
            halign="center",
            valign="top",
        )
        self.status_label.bind(size=self.status_label.setter("text_size"))
        self.add_widget(self.status_label)

        # Spacer
        self.add_widget(BoxLayout())

        # Footer path note
        footer = Label(
            text=f"Save folder: {get_save_directory()}",
            font_size=dp(11),
            color=get_color_from_hex("#71767B"),
            size_hint_y=None,
            height=dp(26),
        )
        self.add_widget(footer)

    def _request_android_permissions(self):
        try:
            from android.permissions import Permission, request_permissions

            perms = [
                Permission.INTERNET,
                Permission.WRITE_EXTERNAL_STORAGE,
                Permission.READ_EXTERNAL_STORAGE,
            ]
            request_permissions(perms)
        except Exception:
            pass

    def _paste_link(self, _instance):
        text = (Clipboard.paste() or "").strip()
        if text:
            self.url_input.text = text
            self.status_label.text = "Link pasted."
        else:
            self.status_label.text = "Clipboard is empty."

    def _clear_link(self, _instance):
        self.url_input.text = ""
        self.progress_bar.value = 0
        self.status_label.text = "Ready"

    def _set_status(self, message: str):
        Clock.schedule_once(lambda _dt: setattr(self.status_label, "text", message))

    def _set_progress(self, value: float):
        Clock.schedule_once(lambda _dt: setattr(self.progress_bar, "value", value))

    def _set_busy(self, busy: bool):
        def update(_dt):
            self.is_downloading = busy
            self.download_btn.disabled = busy
            self.download_btn.text = "Downloading..." if busy else "Download Video"

        Clock.schedule_once(update)

    def _start_download(self, _instance):
        if self.is_downloading:
            return

        url = self.url_input.text.strip()
        if not TWITTER_URL_RE.match(url):
            self.status_label.text = "Please enter a valid x.com or twitter.com status URL."
            return

        quality_key = self.quality_spinner.text
        fmt = QUALITY_MAP.get(quality_key, "best[ext=mp4]/best")
        save_dir = get_save_directory()

        self._set_busy(True)
        self._set_progress(0)
        self._set_status("Connecting...")

        threading.Thread(
            target=self._download_worker,
            args=(url, fmt, save_dir),
            daemon=True,
        ).start()

    def _progress_hook(self, data: dict):
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            downloaded = data.get("downloaded_bytes", 0)
            if total:
                pct = (downloaded / total) * 100.0
                self._set_progress(pct)
                self._set_status(f"Downloading... {pct:.1f}%")
        elif status == "finished":
            self._set_progress(100)
            self._set_status("Finalizing file...")

    def _download_worker(self, url: str, fmt: str, save_dir: str):
        try:
            import yt_dlp

            opts = {
                "format": fmt,
                "outtmpl": os.path.join(save_dir, "%(uploader)s_%(id)s.%(ext)s"),
                "progress_hooks": [self._progress_hook],
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])

            self._set_status(f"Saved to {save_dir}")
        except ImportError:
            self._set_status("yt-dlp is not installed. Run: pip install yt-dlp")
        except Exception as exc:
            self._set_status(f"Error: {str(exc)[:140]}")
        finally:
            self._set_busy(False)


class XDownloaderApp(App):
    def build(self):
        self.title = "X Video Downloader"
        return DownloaderLayout()


if __name__ == "__main__":
    XDownloaderApp().run()
