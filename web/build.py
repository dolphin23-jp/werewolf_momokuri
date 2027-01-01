"""Produce one self-contained HTML file. No network requests at run time."""

import base64
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = ROOT / "node_modules" / "pyodide"
OUTPUT = ROOT / "dist" / "index.html"


def package():
    runtime = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
    if not (RUNTIME / "pyodide.js").is_file():
        raise SystemExit("Run npm ci first to install the pinned browser runtime.")
    engine = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "momokuri").glob("*.py"))}
    files = {name: (RUNTIME / name).read_bytes() for name in runtime}
    files["engine.json"] = json.dumps(engine, ensure_ascii=False).encode()
    files["bridge.py"] = (HERE / "bridge.py").read_bytes()
    return {name: base64.b64encode(gzip.compress(data, compresslevel=6, mtime=0)).decode()
            for name, data in files.items()}


def main():
    page = (HERE / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js", "archive.js", "worker.js"):
        page = page.replace(f"@@{name}@@", (HERE / name).read_text(encoding="utf-8"))
    for name in ("village", "day", "faces"):
        image = (HERE / "assets" / f"{name}.webp").read_bytes()
        page = page.replace(f"@@{name}@@", "data:image/webp;base64," + base64.b64encode(image).decode())
    notices = ["Pyodide 0.27.7 — https://github.com/pyodide/pyodide/tree/0.27.7",
               "CPython 3.12 — https://github.com/python/cpython/tree/3.12"]
    notices.extend(p.read_text(encoding="utf-8") for p in sorted((HERE / "licenses").glob("*.txt")))
    page = page.replace("@@licenses@@", "\n\n".join(notices))
    page = page.replace("@@bundle@@", json.dumps(package(), separators=(",", ":")))
    if "@@" in page:
        raise ValueError("Unresolved placeholder")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(page, encoding="utf-8")
    print(f"{OUTPUT} ({OUTPUT.stat().st_size / 1024**2:.1f} MiB)")


if __name__ == "__main__":
    main()
