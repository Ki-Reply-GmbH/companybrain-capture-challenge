"""Privacy filter. Runs on window title, process and the visible top bar, before any heavier extraction.

The baseline is a keyword blocklist. Ideas: an allow-list of work apps and domains instead of a
blocklist, a small text classifier on OCR text, a VLM check on key frames, blurring regions.
Whatever you do: nothing from a private frame may reach workflow.json.
"""

from __future__ import annotations

from .settings import Settings


class PrivacyFilter:
    def __init__(self, settings: Settings):
        self.keywords = tuple(k.lower() for k in settings.private_keywords)

    def is_private(self, window_title: str | None, process: str | None, visible_text: str = "") -> bool:
        haystack = " ".join(filter(None, [window_title, process, visible_text])).lower()
        return any(k in haystack for k in self.keywords)
