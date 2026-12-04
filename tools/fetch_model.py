"""Download llama.cpp (CPU build for this OS) and a small vision-language model into models/, for offline use.

    python tools/fetch_model.py --list
    python tools/fetch_model.py smolvlm-256m
    python -m pipeline --replay recordings/sample --vlm smolvlm-256m

Run it at install time: install.bat may use the network, the final run may not.
Any other GGUF vision model works too: put its .gguf and mmproj-*.gguf into models/<name>/ and pass --vlm <name>.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

MODELS = Path(__file__).resolve().parent.parent / "models"
HF = "https://huggingface.co/{repo}/resolve/main/{file}"
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
HEADERS = {"User-Agent": "companybrain-starter-kit"}

# name: (Hugging Face repo, [model file, mmproj file], download size)
CATALOG = {
    "smolvlm-256m": ("ggml-org/SmolVLM-256M-Instruct-GGUF",
                     ["SmolVLM-256M-Instruct-Q8_0.gguf", "mmproj-SmolVLM-256M-Instruct-Q8_0.gguf"], "0.3 GB"),
    "smolvlm-500m": ("ggml-org/SmolVLM-500M-Instruct-GGUF",
                     ["SmolVLM-500M-Instruct-Q8_0.gguf", "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"], "0.5 GB"),
    "lfm2-vl-450m": ("ggml-org/LFM2-VL-450M-GGUF",
                     ["LFM2-VL-450M-Q8_0.gguf", "mmproj-LFM2-VL-450M-Q8_0.gguf"], "0.5 GB"),
    "qwen3-vl-2b": ("ggml-org/Qwen3-VL-2B-Instruct-GGUF",
                    ["Qwen3-VL-2B-Instruct-Q8_0.gguf", "mmproj-Qwen3-VL-2B-Instruct-Q8_0.gguf"], "2.3 GB"),
    "qwen2.5-vl-3b": ("ggml-org/Qwen2.5-VL-3B-Instruct-GGUF",
                      ["Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf", "mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf"], "2.8 GB"),
}


def download(url: str, target: Path) -> None:
    if target.exists():
        print(f"  have {target.relative_to(MODELS.parent)}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r, open(part, "wb") as out:
        total, done, shown = int(r.headers.get("Content-Length") or 0), 0, -1
        while chunk := r.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            pct = int(100 * done / total) if total else -1
            if pct // 10 != shown // 10:
                print(f"  {target.name}: {done / 1e6:.0f} MB" + (f" ({pct}%)" if total else ""), flush=True)
                shown = pct
    part.replace(target)


def asset_suffix() -> str:
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    if sys.platform == "win32":
        return f"-bin-win-cpu-{arch}.zip"
    if sys.platform == "darwin":
        return f"-bin-macos-{arch}.tar.gz"
    return f"-bin-ubuntu-{arch}.tar.gz"


def fetch_llama_cpp(build: str | None) -> None:
    dest = MODELS / "llama.cpp"
    exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    if any(dest.rglob(exe)):
        print(f"llama.cpp: already in {dest.relative_to(MODELS.parent)}")
        return
    url = f"{RELEASES}/tags/{build}" if build else f"{RELEASES}?per_page=10"
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
        releases = json.load(r)
    suffix = asset_suffix()
    for rel in releases if isinstance(releases, list) else [releases]:
        assets = [a for a in rel.get("assets", []) if a["name"].startswith("llama-") and a["name"].endswith(suffix)]
        if assets:
            break
    else:
        raise SystemExit(f"no llama.cpp release asset ending in {suffix}; download one by hand into {dest}")
    print(f"llama.cpp {rel['tag_name']}: {assets[0]['name']}")
    archive = MODELS / assets[0]["name"]
    download(assets[0]["browser_download_url"], archive)
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    archive.unlink()
    (dest / "VERSION").write_text(rel["tag_name"] + "\n", encoding="utf-8")
    if not any(dest.rglob(exe)):
        raise SystemExit(f"{exe} not found after unpacking {archive.name}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", choices=sorted(CATALOG), help="model to download")
    parser.add_argument("--list", action="store_true", help="show the available models")
    parser.add_argument("--llama-build", help="pin a llama.cpp release tag, e.g. b12977 (default: latest)")
    args = parser.parse_args(argv)
    if args.list or not args.model:
        for name, (repo, _, size) in CATALOG.items():
            print(f"  {name:<14} {size:>7}   {repo}")
        return 0
    fetch_llama_cpp(args.llama_build)
    repo, files, size = CATALOG[args.model]
    print(f"{args.model}: {size} from {repo}")
    for f in files:
        download(HF.format(repo=repo, file=f), MODELS / args.model / f)
    free_gb = shutil.disk_usage(MODELS).free / 1e9
    print(f"\ndone ({free_gb:.0f} GB disk left). Try:  python -m pipeline --replay recordings/sample --vlm {args.model}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
