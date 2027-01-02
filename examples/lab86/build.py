"""Bundle offline research studio with sealed cases and an on-demand Pyodide worker."""

import argparse
import base64
import gzip
import json
from pathlib import Path

from web.build import package, HERE
from . import arena, trial
from .audit import read_case
from examples.lab81 import fast

WEB = HERE / "studio86"


def pack(b):
    return base64.b64encode(gzip.compress(b, mtime=0)).decode()


def runtime():
    bundle = package()
    engine = json.loads(gzip.decompress(base64.b64decode(bundle["engine.json"])))
    engine["bots86.py"] = Path(fast.__file__).read_text()
    source = Path(arena.__file__).read_text().split("def position(")[0]
    engine["arena86.py"] = source.replace(
        "from concurrent.futures import ProcessPoolExecutor", ""
    ).replace("from examples.lab81.fast", "from momokuri.bots86")
    engine["trial86.py"] = (
        Path(trial.__file__)
        .read_text()
        .replace("from examples.lab86.arena", "from momokuri.arena86")
    )
    bundle["engine.json"] = pack(json.dumps(engine).encode())
    bundle["bridge.py"] = pack((WEB / "bridge.py").read_bytes())
    return bundle


def build(queue, pairs, output):
    data = json.loads(queue.read_text())
    for d in data["cases"]:
        results = []
        for i, mode in [(0, 0), (0, 1), (1, 0), (1, 1), (0, 2), (0, 3), (1, 3)]:
            results.append(read_case(pairs, d, i, mode))
        d["results"] = results
    page = (WEB / "index.html").read_text()

    def js(x):
        return json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    for key, value in dict(
        style=(WEB / "style.css").read_text(),
        app=(WEB / "app.js").read_text(),
        faces=base64.b64encode((HERE / "assets/faces.webp").read_bytes()).decode(),
        cases=js(data),
        worker=js((HERE / "worker.js").read_text()),
        bundle=js(runtime()),
    ).items():
        page = page.replace("@@" + key + "@@", value)
    notices = ["Pyodide 0.27.7 · CPython 3.12"] + [
        p.read_text() for p in sorted((HERE / "licenses").glob("*.txt"))
    ]
    from html import escape

    page = page.replace("@@licenses@@", escape("\n".join(notices)))
    if "@@" in page:
        raise ValueError("unknown template variable")
    output.write_text(page)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("queue", "pairs", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    build(a.queue, a.pairs, a.output)
