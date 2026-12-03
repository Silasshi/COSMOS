"""Human spot-check check: a local browser page.

Machine checks check format; this check checks judgement. For a frozen layer
it samples every kill class with a fixed seed (>=20 per class, everything
when a class is smaller) plus, for the pairing layer, a sample of admitted
pairs whose quotes a human reads for genuine causality. Each human verdict
is a write-once receipt; overturns additionally land in corrections.csv as
open flags - the receipt records the judgement, a human routes the
consequence.
"""

from __future__ import annotations

import html
import json
import random
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from cosmos import config, csvio


def sample_rows(rows: list[dict], seed_tag: str, size: int) -> list[dict]:
    ordered = sorted(rows, key=lambda r: r.get("phen_id", r.get("variable", "")))
    if len(ordered) <= size:
        return ordered
    return random.Random(f"{config.SPOTCHECK_SEED}:{seed_tag}").sample(ordered, size)


def build_queue(ws: Path, layer: str) -> list[dict]:
    """Deterministic queue: one item per sampled row, tagged by class."""
    layer_dir = config.layer_dir(ws, layer)
    items: list[dict] = []
    for path in sorted(layer_dir.glob("discarded-*.csv")):
        cls = path.stem[len("discarded-") :]
        rows = csvio.read_csv(path)
        for row in sample_rows(rows, f"{layer}:{cls}", config.SPOTCHECK_SAMPLE_SIZE):
            # Collection discards never received a phen_id; their title is the id.
            items.append({"class": cls, "id": row.get("phen_id") or row["title"], "row": row})
    if layer == "03-law-pairing":
        pairs = csvio.read_csv(ws / "data-filtering" / "pair.csv")
        for row in sample_rows(pairs, f"{layer}:admitted-pairs", config.SPOTCHECK_SAMPLE_SIZE):
            items.append(
                {"class": "admitted-pairs", "id": f"{row['phen_id']}:{row['variable']}", "row": row}
            )
    return items


def receipts_path(ws: Path, layer: str) -> Path:
    return config.receipts_dir(ws) / f"{layer}.jsonl"


def read_receipts(ws: Path, layer: str) -> dict[str, dict]:
    path = receipts_path(ws, layer)
    receipts: dict[str, dict] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    entry = json.loads(line)
                    receipts[f"{entry['class']}:{entry['id']}"] = entry
    return receipts


def write_receipt(ws: Path, layer: str, cls: str, item_id: str, verdict: str, note: str) -> None:
    if f"{cls}:{item_id}" in read_receipts(ws, layer):
        raise RuntimeError(f"receipt already exists for {cls}:{item_id}; receipts are write-once")
    config.receipts_dir(ws).mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "layer": layer,
        "class": cls,
        "id": item_id,
        "verdict": verdict,
        "note": note,
    }
    with receipts_path(ws, layer).open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if verdict == "overturn":
        corrections = config.receipts_dir(ws) / "corrections.csv"
        new = not corrections.exists()
        with corrections.open("a", encoding="utf-8", newline="\n") as fh:
            if new:
                fh.write("ts,layer,class,id,note\n")
            fh.write(
                ",".join(
                    '"' + field.replace('"', '""') + '"'
                    for field in (entry["ts"], layer, cls, item_id, note)
                )
                + "\n"
            )


def _render_item(item: dict, done: int, total: int) -> str:
    row = item["row"]
    fields = "".join(
        f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>"
        for k, v in row.items()
        if v
    )
    url = row.get("url") or row.get("source_url", "")
    return f"""<!doctype html><meta charset="utf-8">
<title>spot-check</title>
<style>body{{font:15px system-ui;margin:2rem auto;max-width:60rem}}
th{{text-align:left;padding-right:1rem;vertical-align:top}}
td{{padding-bottom:.4rem}}textarea{{width:100%}}</style>
<p>{done} / {total} receipted &middot; class <b>{html.escape(item['class'])}</b></p>
<h2><a href="{html.escape(url)}" target="_blank">{html.escape(row.get('title', row.get('phenomenon', item['id'])))}</a></h2>
<table>{fields}</table>
<form method="post" action="/judge">
<input type="hidden" name="class" value="{html.escape(item['class'])}">
<input type="hidden" name="id" value="{html.escape(item['id'])}">
<p><textarea name="note" rows="2" placeholder="note (required for overturn)"></textarea></p>
<button name="verdict" value="confirm">Confirm</button>
<button name="verdict" value="overturn">Overturn</button>
</form>"""


def serve(ws: Path, layer: str, port: int = 8377) -> None:
    queue = build_queue(ws, layer)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, status: int = 200) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            receipts = read_receipts(ws, layer)
            pending = [i for i in queue if f"{i['class']}:{i['id']}" not in receipts]
            if not pending:
                self._send(f"<h1>Layer {html.escape(layer)}: all {len(queue)} items receipted.</h1>")
                return
            self._send(_render_item(pending[0], len(queue) - len(pending), len(queue)))

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
            verdict = form.get("verdict", [""])[0]
            note = form.get("note", [""])[0].strip()
            if verdict not in ("confirm", "overturn") or (verdict == "overturn" and not note):
                self._send("<p>Overturns require a note. <a href='/'>back</a></p>", 400)
                return
            write_receipt(ws, layer, form["class"][0], form["id"][0], verdict, note)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    print(f"spot-check for {layer}: http://127.0.0.1:{port}/  ({len(queue)} items)")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
