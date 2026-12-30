"""Bounded exploration and independent replay checks."""
import json
import shutil
import subprocess
import os
from collections import deque
from pathlib import Path
from runtime import step


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), "utf8")


def choices(reply, allowed):
    for page in reply["pages"]:
        for row in page["rows"]:
            for label, action in row:
                if action and (allowed == "*" or label in allowed):
                    yield action


async def walk(source, path, model=None, expected=()):
    result = []
    state = None
    for action in ("/start", *path):
        if model is None:
            reply = await source(action)
        else:
            state, reply = step(model, state, action)
        result.append(reply)
        if len(result) <= len(expected) and reply != expected[len(result)-1]:
            raise LookupError("prefix changed")
        if not reply:
            break
    return result


async def study(source, config):
    model, paths, skipped = {}, {}, []
    queue = deque([ ((), None, []) ])
    while queue and len(paths) < config.get("states", 20):
        path, parent, ancestors = queue.popleft()
        try:
            trace = await walk(source, path, expected=[model[n]["reply"] for n in ancestors])
        except (TimeoutError, LookupError) as error:
            skipped.append([path, type(error).__name__])
            if not path:
                raise
            continue
        reply = trace[-1]
        key = str(len(paths))
        paths[key] = path
        if parent is not None:
            model[parent]["edges"][path[-1]] = key
        model[key] = {"reply": reply, "edges": {}}
        if config.get("fold_cycles", True):
            cycle = next((n for n in reversed(ancestors) if model[n]["reply"] == reply), None)
            if cycle is not None:
                model[key]["edges"] = model[cycle]["edges"]
                skipped.append([path, "repeated ancestor menu, reused edges"])
                continue
        actions = list(choices(reply, config.get("buttons", [])))
        for page in reply["pages"]:
            if page.get("media") and not page.get("photo"):
                skipped.append([path, page["media"], "attachment omitted"])
            for row in page["rows"]:
                for label, action in row:
                    if not action or action not in actions:
                        skipped.append([path, label, "unsupported or disabled"])
        if not path:
            actions.extend(config.get("commands", []))
        actions.extend(config.get("inputs", {}).get(str(len(path)), []))
        for action in dict.fromkeys(actions):
            if action == "/start":
                model[key]["edges"][action] = "0"
            elif len(path) >= config.get("depth", 4):
                skipped.append([path, action, "depth"])
            else:
                queue.append((path + (action,), key, ancestors + [key]))
    skipped.extend([p, "state limit"] for p, _, _ in queue)
    return model, paths, skipped


def audit(folder):
    left, right = [str((folder / x).resolve()) for x in ("original", "replay")]
    request = folder / "compare.json"
    save(request, {k: {"kind": "path", "path": v}
                   for k, v in zip(("left", "right"), (left, right))})
    tools = {
        "rea": [os.getenv("REA", "rea"), "compare-artifacts", str(request), "--format", "json"],
        "craft": [os.getenv("CRAFT", "craft-anything-cli"), "--deep", "core-archives-compare",
                  "--left", left, "--right", right],
    }
    for name, args in tools.items():
        args[0] = shutil.which(args[0]) or args[0]
        with (folder / (name + ".json")).open("wb") as output:
            subprocess.run(args, stdout=output, check=True, timeout=120)
        json.loads((folder / (name + ".json")).read_text("utf8"))


async def build(source, config, folder, external=False):
    folder.mkdir(parents=True, exist_ok=False)
    for sub in ("original", "replay"):
        (folder / sub).mkdir()
    for file in ("runtime.py", "requirements.txt"):
        shutil.copy(Path(__file__).with_name(file), folder)
    history = []
    for iteration in range(config.get("rounds", 3)):
        if config.get("progress"):
            print(f"Discovery pass {iteration + 1}", flush=True)
        model, paths, skipped = await study(source, config)
        save(folder / "model.json", model)
        generated = json.loads((folder / "model.json").read_text("utf8"))
        failed = []
        if config.get("progress"):
            print(f"Checking {len(paths)} paths against fresh replies", flush=True)
        for key, path in paths.items():
            try:
                predicted = await walk(None, path, generated)
                observed = await walk(source, path, expected=predicted[:-1])
            except (TimeoutError, LookupError) as error:
                observed = {"failure": type(error).__name__}
            for sub, data in (("original", observed), ("replay", predicted)):
                save(folder / sub / (key + ".json"), {"path": path, "trace": data})
            if observed != predicted:
                failed.append(key)
        for sub in ("original", "replay"):
            for old in (folder / sub).glob("*.json"):
                if old.stem not in paths:
                    old.unlink()
        history.append({"tested": len(paths), "matched": len(paths)-len(failed),
                        "failed": failed, "paths": paths, "skipped": skipped})
        save(folder / "report.json", history)
        if not failed:
            break
    if external:
        audit(folder)
    return history
