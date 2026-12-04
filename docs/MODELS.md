# Local models on an older laptop

The final runs CPU-only on an older Windows laptop, and the RAM and CPU of your whole process tree
count, model servers included. This page collects what we measured with the baseline, the pitfalls we
hit, and the options worth trying.

**About the numbers:** measured on a recent MacBook (Apple M-series, 12 cores) on the synthetic sample
session. The reference laptop is slower. Use them to compare options, not to predict your score, and
measure yourself with `python tools/runner.py --replay <recording>`.

## The budget in practice

- **RAM** is the peak of your whole process tree from start to exit, warm-up included. A model server
  you start is part of the tree; one you did not start (e.g. a background Ollama service) is cheating
  and will not be there on the reference laptop.
- **CPU** is the average share of *all* cores between Record and Stop. Work you postpone until after
  Stop does not count here, but it costs **lag**, the time from Stop to exit relative to session length.
- **Warm-up**: up to 60 s after start to load models, before Record.
- **Offline**: no network at run time, max. 20 GB on disk. Everything comes from `install.bat`.

## OCR

| Setup (sample session, replay) | Peak RAM | Replay time |
|---|---|---|
| RapidOCR, address bar only (`full_ocr_on_step_end = False`) | 0.47 GB | 6.5 s |
| RapidOCR, address bar + full frame once per step (**baseline default**) | 0.8 GB | 11 s |
| same with `ocr_max_side = 960` | 0.74 GB | 9 s |
| same with `ocr_max_side = 960`, `ocr_threads = 1` | 0.69 GB | 15 s |
| RapidOCR library defaults on a 1920×119 address-bar crop | ~1.0 GB | |

- **RapidOCR** (default): PaddleOCR models (PP-OCRv6 small) on ONNX Runtime, pip only, the models ship
  inside the wheel. **Pitfall:** the library's default detector setting (`limit_type: min`) scales thin
  crops *up*: a 1920×119 address bar becomes ~12000 px wide and costs ~1 GB of RAM. The baseline sets
  `Det.limit_type: max` (only ever shrink), see `pipeline/ocr.py`.
- **Tesseract**: a separate process per call, so a small and short-lived footprint, but usually weaker on
  UI text and it needs the binary (`winget install UB-Mannheim.TesseractOCR` in your `install.bat`)
  plus `pip install pytesseract`. Switch with `ocr_engine = "tesseract"`.
- **Cheaper than a better model:** OCR less. Crop to the address bar, title band or the active form;
  skip regions whose hash did not change; OCR the full frame only once per step.

## Vision-language models with llama.cpp

`tools/fetch_model.py` downloads the llama.cpp CPU build for your OS and a GGUF model into `models/`;
`--vlm <name>` (or `vlm_enabled` in `settings.py`) switches it on. Why llama.cpp: one binary without
Python dependencies, quantized models, good CPU kernels, its own process with a fixed thread count, and an
OpenAI-compatible API on 127.0.0.1.

| `fetch_model.py` name | Download | Measured with the baseline |
|---|---|---|
| `smolvlm-256m` | 0.3 GB | ~2.7 s per new key frame on 2 threads; process tree peak 1.2 GB with the baseline OCR (+0.4 GB). Gets the application right, but screen names and details are often wrong, repeated or invented: good for wiring and timing, not for quality. |
| `smolvlm-500m` | 0.5 GB | not measured |
| `lfm2-vl-450m` | 0.5 GB | not measured |
| `qwen3-vl-2b` | 2.3 GB | not measured |
| `qwen2.5-vl-3b` | 2.8 GB | not measured |

Any other GGUF vision model works: put its `.gguf` and `mmproj-*.gguf` into `models/<name>/`.

**How the baseline uses it:** `key_frame()` in `extract.py` calls `vlm.describe()` once per step, on the
step's last frame, and asks for `{application, screen, description}`. The output is constrained to that
JSON schema by the server, so even tiny models answer in the right shape (not necessarily with the right
content). Keep example answers out of the prompt: small models copy them verbatim. The call is **synchronous**: while the model thinks, the capture loop stands still. That is
the first thing to change. Options:

- a worker thread with a queue of key frames (queue only downscaled, non-private frames)
- ask the model only about screens you have not seen before (new URL pattern) and reuse the answer
- batch the key frames after Stop: no CPU during the session, but lag
- smaller images (`vlm_max_side`): fewer image tokens, much faster; fewer threads: lower CPU average, slower answers
- crop instead of downscale: the active form at full resolution reads better than the whole screen shrunk

**Server flags the baseline sets** (`pipeline/vlm.py`), and why:

| Flag | Why |
|---|---|
| `--device none` | CPU only, like the reference laptop. Without it, macOS builds use the GPU and your numbers look far too good. |
| `--cache-ram 0` | The prompt cache defaults to 8 GB of RAM. |
| `-t <vlm_threads>`, `--parallel 1`, `-c 4096` | Predictable CPU, one request at a time, small KV cache. |
| `--host 127.0.0.1` | Never listen on the network. |

The server log goes to `models/llama-server.log`.

**Pitfalls:**

- `llama-server -hf <repo>` downloads the model when it starts, which means network at run time. Download in `install.bat`.
- **Ollama** runs as a background service started by its tray app, outside your process tree. If you use
  it, start `ollama serve` yourself from `run.bat` (with `OLLAMA_MODELS` pointing into your folder) so it
  counts towards your budget and stops with your pipeline.
- **transformers** on CPU: large install (PyTorch), set `HF_HUB_OFFLINE=1` and load from a local folder.
  Florence-2 needs `trust_remote_code`. ONNX exports run on the `onnxruntime` you already have.
- Windows Defender may scan big model files on first load: measure the warm-up on Windows.

## Small LLMs for structuring

The same `llama-server` runs text models too (e.g. Qwen3 0.6B / 1.7B, Llama 3.2 1B / 3B, Gemma 3 1B
as GGUF). One call per workflow after Stop, with the steps as text, can write the workflow name, the
trigger's request, the outcome and readable step descriptions. Measure what it does to the lag. A VLM is
also a text model: you may not need a second one.

## Shipping it

- Put every download into `install.bat` and test it on a clean Windows machine (or one of our test slots).
- Run your pipeline once with Wi-Fi off; `tools/runner.py` also lists outbound connections it saw.
- The hackathon network is shared by every team: download big models early, and only the ones you need.
