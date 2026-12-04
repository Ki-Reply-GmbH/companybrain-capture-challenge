"""All tuning knobs of the baseline in one place. Change them, measure, repeat."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Settings:
    # --- capture -------------------------------------------------------------
    interval_s: float = 2.0
    """Seconds between screenshots. Lower = better coverage, more CPU."""

    hash_size: int = 16
    """Side length of the thumbnail used to detect visual change (difference hash)."""

    change_threshold: int = 6
    """How many of hash_size**2 bits must differ (whole screen or top bar) to count as a visual change."""

    refresh_s: float = 10.0
    """Re-read the top bar at least this often, even if nothing seemed to change."""

    # --- text extraction (OCR) -----------------------------------------------
    ocr_engine: str = "rapidocr"
    """'rapidocr' (default, pip only), 'tesseract' (needs the binary) or 'none' (window titles only)."""

    ocr_threads: int = 2
    """CPU threads for OCR inference. Fewer threads = lower CPU peaks, slower OCR."""

    ocr_max_side: int = 1280
    """RapidOCR: longest image side for text detection. Smaller = less RAM and faster, misses small text."""

    address_bar_fraction: float = 0.11
    """Top part of the screen OCR'd for the URL (browser tabs + address bar at 1080p)."""

    full_ocr_on_step_end: bool = True
    """OCR the whole last frame of each step once, to find entities (#42, dates, ...)."""

    # --- screen understanding with a local VLM (optional) ----------------------
    vlm_enabled: bool = False
    """Describe the last frame of each step with a small vision-language model. See docs/MODELS.md."""

    vlm_model: str = "smolvlm-256m"
    """Folder under models/ with the .gguf files, as downloaded by tools/fetch_model.py."""

    vlm_threads: int = 2
    """CPU threads for the model server."""

    vlm_max_side: int = 896
    """Key frames are downscaled to this longest side before they go to the model."""

    vlm_port: int = 0
    """Local port of the model server (127.0.0.1 only). 0 = pick a free one."""

    # --- privacy -------------------------------------------------------------
    private_keywords: tuple[str, ...] = (
        "whatsapp", "telegram", "signal", "instagram", "facebook", "tinder",
        "banking", "online-banking", "sparkasse", "volksbank", "comdirect", "ing.de", "dkb", "n26",
        "paypal", "private", "privat", "gmail.com", "web.de", "gmx",
    )
    """A frame whose window title, process or address bar contains one of these is dropped."""

    # --- structuring ---------------------------------------------------------
    min_step_s: float = 3.0
    """Steps shorter than this are merged into the previous step (flicker, alt-tab)."""

    message_apps: dict[str, str] = field(default_factory=lambda: {
        "outlook": "email", "mail": "email", "webmail": "email", "thunderbird": "email",
        "teams": "chat", "slack": "chat",
    })
    """Application name fragments that count as a trigger channel, and the trigger type they map to."""
