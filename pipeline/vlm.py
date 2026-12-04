"""Optional: screen understanding with a small vision-language model, served locally by llama.cpp.

Off by default. To try it:

    python tools/fetch_model.py smolvlm-256m     # once, needs network: llama.cpp + model into models/
    python -m pipeline --replay recordings/sample --vlm smolvlm-256m

The model server (llama-server) is started as a child process of the pipeline, listens on 127.0.0.1
only and stops with the pipeline, so its RAM and CPU count towards your budget, exactly as in the final.
The client below speaks the OpenAI-compatible chat API, so other local servers work too.
"""

from __future__ import annotations

import atexit
import base64
import io
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from .settings import Settings

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"

PROMPT = (
    "Look at this screenshot of a work computer. Which application is shown, which page or view is open, "
    "and what is the user doing? Answer briefly."
)
# No example answers in the prompt: small models copy them verbatim.

# Constrained decoding: the server only lets the model produce JSON of this shape, even tiny models.
SCHEMA = {
    "type": "object",
    "properties": {
        "application": {"type": "string", "maxLength": 60},
        "screen": {"type": "string", "maxLength": 80},
        "description": {"type": "string", "maxLength": 240},
    },
    "required": ["application", "screen", "description"],
}


def find_server() -> Path:
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    hits = sorted((MODELS_DIR / "llama.cpp").rglob(name))
    if not hits:
        raise SystemExit(f"{name} not found under {MODELS_DIR / 'llama.cpp'}: run python tools/fetch_model.py <model>")
    return hits[0]


def find_model_files(model: str) -> tuple[Path, Path]:
    folder = MODELS_DIR / model
    ggufs = sorted(folder.glob("*.gguf"))
    mmproj = [p for p in ggufs if "mmproj" in p.name.lower()]
    weights = [p for p in ggufs if "mmproj" not in p.name.lower()]
    if not (mmproj and weights):
        raise SystemExit(f"need a model .gguf and an mmproj-*.gguf in {folder}: run python tools/fetch_model.py {model}")
    return weights[0], mmproj[0]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalVLM:
    def __init__(self, settings: Settings, startup_timeout_s: float = 60.0):
        self.s = settings
        port = settings.vlm_port or _free_port()
        self.base = f"http://127.0.0.1:{port}"
        weights, mmproj = find_model_files(settings.vlm_model)
        cmd = [
            str(find_server()), "-m", str(weights), "--mmproj", str(mmproj),
            "--host", "127.0.0.1", "--port", str(port),
            "-t", str(settings.vlm_threads), "-c", "4096", "--parallel", "1",
            "--device", "none",   # CPU only, like the reference laptop (macOS builds would use the GPU)
            "--cache-ram", "0",   # the prompt cache defaults to 8 GB of RAM
        ]
        self._log = open(MODELS_DIR / "llama-server.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self._log, stderr=subprocess.STDOUT)
        atexit.register(self.close)
        deadline = time.time() + startup_timeout_s
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise SystemExit(f"llama-server exited, see {MODELS_DIR / 'llama-server.log'}")
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=1) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.5)
        raise SystemExit(f"llama-server not ready after {startup_timeout_s:.0f}s, see {MODELS_DIR / 'llama-server.log'}")

    def describe(self, image: Image.Image) -> dict:
        """{'application', 'screen', 'description'} for one frame, or {} if the model gave nothing usable."""
        img = image.convert("RGB")
        img.thumbnail((self.s.vlm_max_side, self.s.vlm_max_side))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        data_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        body = {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": data_url}},
                {"type": "text", "text": PROMPT},
            ]}],
            "temperature": 0,
            "max_tokens": 200,
            "response_format": {"type": "json_schema", "json_schema": {"name": "screen", "schema": SCHEMA}},
        }
        req = urllib.request.Request(self.base + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                answer = json.load(r)["choices"][0]["message"]["content"]
            parsed = json.loads(answer)
        except (urllib.error.URLError, OSError, KeyError, ValueError) as exc:
            print(f"[vlm] no answer: {exc}", file=sys.stderr)
            return {}
        return {k: " ".join(str(v).split()) for k, v in parsed.items() if k in SCHEMA["properties"] and str(v).strip()}

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self._log.close()
