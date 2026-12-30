"""Run with --demo, @username or --watch."""
import argparse
import asyncio
import json
import os
import re
from datetime import datetime
from pathlib import Path

from telethon import TelegramClient, events, types
from telethon.extensions import html
from engine import build, walk, save


def page(message, index, edited):
    if message.media and not isinstance(message.media, types.MessageMediaWebPage):
        raise LookupError("Unsupported media")
    rows = []
    for i, row in enumerate(message.buttons or []):
        line = []
        for j, button in enumerate(row):
            raw = button.button
            action = None
            if isinstance(raw.type, types.InlineButtonTypeCallback) and not raw.type.requires_password:
                action = f"#{index}.{i}.{j}"
            elif isinstance(raw.type, types.ButtonTypeDefault) and not raw.text.startswith("#"):
                action = raw.text
            line.append([raw.text, action])
        rows.append(line)
    return {"html": html.unparse(message.raw_text, message.entities or []),
            "rows": rows, "edit": edited}


class Live:
    def __init__(self, client, peer, config):
        self.client, self.peer = client, peer
        self.messages = []
        self.remaining = config.get("budget", 180)
        self.delay = max(1.5, config.get("delay", 2))

    async def __call__(self, action):
        if self.remaining <= 0:
            raise RuntimeError("Interaction budget exhausted")
        self.remaining -= 1
        inbox = {}
        async def receive(event):
            if event.sender_id == self.peer.id and not event.out:
                inbox[event.id] = (event.message, isinstance(event, events.MessageEdited.Event))

        client = self.client
        client.add_event_handler(receive, events.NewMessage(chats=self.peer))
        client.add_event_handler(receive, events.MessageEdited(chats=self.peer))
        answer = None
        try:
            if action.startswith("#"):
                m, i, j = map(int, action[1:].split("."))
                button = self.messages[m].buttons[i][j]
                raw = button.button
                if not isinstance(raw.type, types.InlineButtonTypeCallback) or raw.type.requires_password:
                    raise LookupError("Button changed")
                answer = await button.click()
            else:
                await client.send_message(self.peer, action, parse_mode=None, link_preview=False)
            await asyncio.sleep(self.delay)
            for _ in range(12):
                if inbox or getattr(answer, "message", None):
                    break
                await asyncio.sleep(0.5)
            if not inbox and not getattr(answer, "message", None):
                raise TimeoutError
        finally:
            client.remove_event_handler(receive)
        self.messages = [m for m, _ in inbox.values()]
        return {"pages": [page(m, k, edited) for k, (m, edited) in enumerate(inbox.values())],
                "toast": getattr(answer, "message", None), "alert": bool(getattr(answer, "alert", False))}


async def demo(action):
    pages = {
        "/start": ("<b>Field guide</b>", [[["Birds", "#0.0.0"], ["Trees", "#0.0.1"]]]),
        "#0.0.0": ("Swifts sleep in flight.", [[["More", "#0.0.2"]]]),
        "#0.0.1": ("Aspens can share roots.", []),
        "#0.0.2": ("Swifts eat airborne insects.", []),
        "/help": ("Choose a topic.", []),
    }
    body, rows = pages[action]
    return {"pages": [{"html": body, "rows": rows, "edit": action.startswith("#")}],
            "toast": None, "alert": False}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--verify", metavar="RUN_DIR", type=Path,
                        help="Compare an existing run with a deployed private replay bot")
    args = parser.parse_args()
    if args.verify and (args.watch or args.demo or not args.target):
        parser.error("--verify requires a single live target")

    async def run(name, source, config):
        folder = Path("runs") / name / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        print("Building", folder, flush=True)
        last = (await build(source, config, folder, args.audit))[-1]
        print(f"{last['matched']}/{last['tested']} paths matched, {len(last['skipped'])} skipped")

    if args.demo:
        return await run("demo", demo, {"buttons": ["Birds", "Trees", "More"], "commands": ["/help"]})
    if not (args.target or args.watch):
        parser.error("Supply @username, --demo or --watch")
    targets = json.loads(Path("targets.json").read_text("utf-8-sig"))
    async with TelegramClient("reat", int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"],
                              flood_sleep_threshold=0) as client:
        me = await client.get_me()
        if me.bot:
            raise ValueError("Use a test user session")
        print("TESTER_ID =", me.id)
        lock = asyncio.Lock()

        async def capture(token):
            name = token.removeprefix("@").lower()
            if not re.fullmatch("[a-z][a-z0-9_]{3,31}", name) or name not in targets:
                raise ValueError("Target missing from targets.json")
            config = targets[name]
            peer = await client.get_entity("@" + name)
            if not getattr(peer, "bot", False) or peer.id != config["id"]:
                raise ValueError(f"Verify the bot identity. Resolved ID {peer.id}")
            if lock.locked():
                print("Busy. Send the username again after completion.")
                return
            async with lock:
                if args.verify:
                    clone = await client.get_entity(os.environ["CLONE_USERNAME"])
                    if (not getattr(clone, "bot", False) or clone.id == peer.id
                            or clone.id != int(os.environ["CLONE_ID"])):
                        raise ValueError("Use a separate bot for replay")
                    original, replica = Live(client, peer, config), Live(client, clone, config)
                    report = json.loads((args.verify / "report.json").read_text("utf8"))[-1]
                    results = {}
                    for key, path in report["paths"].items():
                        if not key.isdecimal():
                            raise ValueError("Invalid trace index")
                        record = json.loads((args.verify / "original" / (key + ".json")).read_text("utf8"))
                        expected = record["trace"]
                        if not isinstance(expected, list) or path != record["path"]:
                            results[key] = {"matched": False, "error": "missing reference"}
                            continue
                        try:
                            actual = await walk(original, path, expected=expected[:-1])
                            copy = await walk(replica, path, expected=actual[:-1])
                            results[key] = {"matched": actual == copy, "source": actual, "clone": copy}
                        except (TimeoutError, LookupError) as exc:
                            results[key] = {"matched": False, "error": type(exc).__name__}
                    save(args.verify / "live.json", results)
                    print(sum(r["matched"] for r in results.values()), "of", len(results), "live matches")
                    return
                await run(name, Live(client, peer, config), config)

        if args.watch:
            @client.on(events.NewMessage(outgoing=True, chats=me.id, pattern=r"^@[A-Za-z0-9_]+$"))
            async def watch(event):
                if event.raw_text[1:].lower() in targets:
                    try:
                        await capture(event.raw_text)
                    except Exception as exc:
                        print("Capture stopped:", type(exc).__name__, str(exc))
            print("Watching Saved Messages for approved @usernames")
            await client.run_until_disconnected()
        else:
            await capture(args.target)


if __name__ == "__main__":
    asyncio.run(main())

