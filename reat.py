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
from summary import report


def page(message, index, edited):
    media = message.media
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
    result = {"html": html.unparse(message.raw_text or "", message.entities or []),
              "rows": rows, "edit": edited}
    if media and not isinstance(media, types.MessageMediaWebPage):
        result["media"] = type(media).__name__
    return result


async def settle(changed, quiet, timeout):
    """Wait for a first update and a quiet interval, even for multipart replies."""
    clock = asyncio.get_running_loop()
    deadline = clock.time() + timeout
    await asyncio.wait_for(changed.wait(), timeout)
    while True:
        changed.clear()
        remaining = deadline - clock.time()
        if remaining <= 0:
            return
        try:
            await asyncio.wait_for(changed.wait(), min(quiet, remaining))
        except asyncio.TimeoutError:
            return


class Live:
    def __init__(self, client, peer, config, folder=None):
        self.client, self.peer = client, peer
        self.messages = []
        self.remaining = config.get("budget", 180)
        self.delay = max(0.3, config.get("delay", 0.65))
        self.timeout = max(self.delay, config.get("timeout", 10))
        self.folder = folder
        self.photos = {}
        self.verbose = config.get("progress", False)
        self.used = 0
        self.last_action = 0

    async def __call__(self, action):
        if self.remaining <= 0:
            raise RuntimeError("Interaction budget exhausted")
        self.remaining -= 1
        self.used += 1
        if self.verbose:
            print(f"  @{self.peer.username}  action {self.used}  ({self.remaining} remaining)", flush=True)
        clock = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.last_action + 1.0 - clock.time()))
        self.last_action = clock.time()
        inbox = {}
        changed = asyncio.Event()
        async def receive(event):
            if event.sender_id == self.peer.id and not event.out:
                edited = inbox.get(event.id, (None, isinstance(event, events.MessageEdited.Event)))[1]
                inbox[event.id] = (event.message, edited)
                changed.set()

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
            if getattr(answer, "message", None):
                changed.set()
            await settle(changed, self.delay, self.timeout)
        finally:
            client.remove_event_handler(receive)
        self.messages = [m for m, _ in inbox.values()]
        pages = []
        for k, (message, edited) in enumerate(inbox.values()):
            item = page(message, k, edited)
            if (self.folder and isinstance(message.media, types.MessageMediaPhoto)
                    and message.photo and not message.noforwards and not message.media.ttl_seconds
                    and not message.media.spoiler):
                photo_id = message.photo.id
                if photo_id not in self.photos:
                    path = self.folder / "photos" / f"{len(self.photos)}.jpg"
                    path.parent.mkdir(exist_ok=True)
                    if await client.download_media(message, file=str(path)):
                        self.photos[photo_id] = path.name
                if photo_id in self.photos:
                    item["photo"] = self.photos[photo_id]
            pages.append(item)
        return {"pages": pages,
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
        print("Report:", report(folder).resolve())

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

