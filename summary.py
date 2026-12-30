"""Generate a self-contained, offline HTML comparison report."""
import json
from html import escape
from pathlib import Path


def read(file):
    return json.loads(file.read_text("utf8"))


def labels(path, model):
    parts = ["/start"]
    node = model["0"]
    for action in path:
        buttons = {a: label for page in node["reply"]["pages"]
                   for row in page["rows"] for label, a in row}
        parts.append(buttons.get(action, action))
        node = model.get(node["edges"].get(action), node)
    return " → ".join(parts)


def report(folder):
    folder = Path(folder)
    history = read(folder / "report.json")
    last = history[-1]
    model = read(folder / "model.json")
    live = read(folder / "live.json") if (folder / "live.json").exists() else None
    rows = []
    count = 0
    for key, path in last["paths"].items():
        if live is not None:
            record = live.get(key, {"matched": False, "error": "incomplete"})
        else:
            record = {"matched": key not in last["failed"],
                      "source": read(folder / "original" / (key + ".json"))["trace"],
                      "clone": read(folder / "replay" / (key + ".json"))["trace"]}
        ok = record["matched"]
        count += int(ok)
        status = "Match" if ok else "Review"
        details = escape(json.dumps(record, indent=2, ensure_ascii=False))
        rows.append(f'<details><summary><b class="{status}">{status}</b>'
                    f'{escape(labels(path, model))}</summary><pre>{details}</pre></details>')
    skips = "".join(f"<li>{escape(str(item))}</li>" for item in last["skipped"])
    mode = "Telegram replay" if live is not None else "Local replay"
    doc = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>REAT | Comparison</title>
<style>
body{{background:#101622;color:#e4ecf9;max-width:850px;margin:6vh auto;padding:0 22px;font:16px/1.55 system-ui}}
header,.Match{{color:#63e5c6}} .Review{{color:#ffbf76}} h1{{font-size:clamp(32px,6vw,54px);margin:16px 0}}
summary{{cursor:pointer;padding:16px 0}} details{{border-top:1px solid #364152}}
b{{display:inline-block;width:90px}} pre,li,summary{{white-space:pre-wrap;overflow-wrap:anywhere}}
pre{{background:#192235;padding:18px;border-radius:10px}} p,li{{color:#b1c0d8}}
</style><header>REAT &nbsp; / &nbsp; {mode} &nbsp; / &nbsp; {escape(folder.parent.name)}</header>
<h1>{count} of {last["tested"]} paths matched</h1>
<p>{len(history)} discovery pass(es) · {len(last["skipped"])} skipped items.
Select a path to inspect its replies. Photo content and timing are outside the live comparison.</p>
{''.join(rows)}<h2>Skipped items</h2><ul>{skips or '<li>None recorded</li>'}</ul>
<p>Private capture · Results apply only to the tested paths.</p></html>"""
    output = folder / "index.html"
    output.write_text(doc, "utf8")
    return output
