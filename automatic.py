"""Start a private replay and check it against an approved Telegram sandbox."""
import argparse
import asyncio
import getpass
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from telethon import TelegramClient, events, errors
from telethon.sessions import MemorySession

from engine import build, walk, save
from reat import Live
from runtime import attach
from summary import report


def username(value):
    name = re.sub(r"^(?:https?://)?t\.me/|^@", "", value.strip().lower()).rstrip("/")
    if not re.fullmatch(r"[a-z][a-z0-9_]{3,31}", name):
        raise ValueError("Enter a bot username, @username or t.me/username.")
    return name


def phone(value):
    digits = re.sub(r"[\s()-]", "", value).removeprefix("+")
    if not re.fullmatch(r"[1-9][0-9]{6,14}", digits):
        raise ValueError("Include your country code and 7 to 15 digits.")
    return "+" + digits


def ask(prompt, convert, hidden=False):
    while True:
        try:
            value = getpass.getpass(prompt) if hidden else input(prompt)
            return convert(value.strip())
        except ValueError as exc:
            print(exc)


def field(pattern, hint):
    def convert(value):
        if not re.fullmatch(pattern, value):
            raise ValueError(hint)
        return value
    return convert


def credentials():
    print("API ID, API hash and phone are visible. Keep this window private.")
    number = field(r"[1-9][0-9]{0,9}", "API ID must be a positive number.")
    digest = field(r"[a-fA-F0-9]{32}", "Expected a 32-character hexadecimal hash.")
    secret = field(r"[1-9][0-9]+:[\w-]{20,}", "Enter the separate BotFather token.")
    api_id = os.getenv("TG_API_ID") or ask("API ID (my.telegram.org/apps): ", number)
    api_hash = os.getenv("TG_API_HASH") or ask("API hash: ", digest)
    token = os.getenv("CLONE_TOKEN") or ask("Replay token (hidden): ", secret, True)
    return int(number(api_id)), digest(api_hash), secret(token)


def comparable(trace):
    # Telegram assigns different photo identifiers after a re-upload.
    return [{**reply, "pages": [{k: v for k, v in page.items() if k != "photo"}
                                for page in reply["pages"]]} for reply in trace]


async def verify(replica, folder, paths):
    """Reuse the independent source pass from build, avoiding a third traversal."""
    results = {}
    for key, path in paths.items():
        reference = json.loads((folder / "original" / (key + ".json")).read_text("utf8"))["trace"]
        if not isinstance(reference, list):
            results[key] = {"matched": False, "error": "source check failed"}
        else:
            actual = comparable(reference)
            try:
                copy = await walk(replica, path, expected=actual[:-1])
                results[key] = {"matched": actual == copy, "source": actual, "clone": copy}
            except (TimeoutError, LookupError) as exc:
                results[key] = {"matched": False, "error": type(exc).__name__}
        save(folder / "live.json", results)
    return sum(r["matched"] for r in results.values())


def approve(pin, target, tester, reset):
    if pin.exists() and not reset:
        config = json.loads(pin.read_text("utf8"))
        if config["id"] != target.id or config["tester"] != tester:
            raise ValueError("Target or tester changed. Review identity with --review.")
        return config
    print("Use an authorized sandbox only. Actions can repeat and have real effects.")
    mode = input("YES for ordinary buttons, START for /start only, Enter to cancel: ").strip().upper()
    if mode not in ("YES", "START"):
        return None
    config = {"id": target.id, "tester": tester, "buttons": "*" if mode == "YES" else [],
              "states": 12, "depth": 3, "rounds": 2, "budget": 220}
    save(pin, config)
    return config


async def watch(args):
    name = username(args.target) if args.target else ask("Bot username or t.me link: ", username)
    print(f"\nREAT  /  @{name}  /  private Telegram replay")
    api_id, api_hash, token = credentials()
    home = Path(os.getenv("LOCALAPPDATA", str(Path.home() / ".local" / "share"))) / "REAT"
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    user = TelegramClient(str(home / "tester"), api_id, api_hash, flood_sleep_threshold=0)
    bot = TelegramClient(MemorySession(), api_id, api_hash, sequential_updates=True, flood_sleep_threshold=0)
    try:
        await user.start(phone=lambda: ask("Phone with country code (+ optional): ", phone),
                         code_callback=lambda: getpass.getpass("OTP (hidden): ").strip(),
                         password=lambda: getpass.getpass("Two-step password (hidden): "))
        me = await user.get_me()
        target = await user.get_entity("@" + name)
        if me.bot or not getattr(target, "bot", False) or target.id == int(token.split(":")[0]):
            raise ValueError("Use a test user and a distinct replay bot.")
        await bot.start(bot_token=token)
        identity = await bot.get_me()
        clone = await user.get_entity("@" + identity.username)
        if clone.id != identity.id or clone.id == target.id:
            raise ValueError("Replay identity mismatch.")
        print(f"Target @{target.username} ({target.id})  |  Private replay @{clone.username}")
        config = approve(home / (name + ".json"), target, me.id, args.review)
        if not config:
            return
        config["progress"] = True
        if args.slow:
            config["delay"] = 2.5
            config["timeout"] = 20
        model = {}
        lock = asyncio.Lock()
        handler = None

        async def run():
            nonlocal handler
            if lock.locked():
                print("Already running. Wait for the summary.")
                return
            async with lock:
                started = time.monotonic()
                folder = Path("runs") / name / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                print("Output:", folder.resolve(), flush=True)
                try:
                    original = Live(user, target, config, folder)
                    last = (await build(original, config, folder))[-1]
                    if handler:
                        bot.remove_event_handler(handler)
                    model.clear()
                    model.update(json.loads((folder / "model.json").read_text("utf8")))
                    handler = attach(bot, me.id, model, folder)
                    print("Checking the private bot over Telegram...", flush=True)
                    matches = await verify(Live(user, clone, config), folder, last["paths"])
                    print(f"Live matches {matches}/{last['tested']} | {len(last['skipped'])} skips"
                          f" | {time.monotonic()-started:.1f}s")
                    print("Report:", report(folder).resolve())
                    print(f"Try /start at @{clone.username}. Keep this window open.")
                    if args.audit:
                        from engine import audit
                        await asyncio.to_thread(audit, folder)
                except errors.FloodWaitError as exc:
                    print(f"Telegram rate limit. Wait at least {exc.seconds} seconds before retrying.")
                except TimeoutError:
                    print("No response. Check the target chat and try --slow.")
                except Exception as exc:
                    print("Stopped:", type(exc).__name__, "Check the output folder and account access.")

        @user.on(events.NewMessage(outgoing=True, chats=me.id))
        async def trigger(event):
            if event.raw_text.strip().lower() == "@" + name:
                await run()

        print(f"Listening for @{target.username} in Saved Messages. Ctrl+C to exit.")
        if not args.watch:
            await run()
        await user.run_until_disconnected()
    finally:
        await bot.disconnect()
        await user.disconnect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", help="username, @username or t.me URL")
    parser.add_argument("--watch", action="store_true", help="wait for Saved Messages before first run")
    parser.add_argument("--review", action="store_true", help="review target and choose button access again")
    parser.add_argument("--slow", action="store_true", help="wait longer for delayed replies")
    parser.add_argument("--audit", action="store_true", help="compare artifacts with REA and CraftAnything")
    try:
        asyncio.run(watch(parser.parse_args()))
    except KeyboardInterrupt:
        pass
    except errors.FloodWaitError as exc:
        print(f"Telegram rate limit. Wait {exc.seconds} seconds.")
    except Exception as exc:
        print("Setup stopped:", type(exc).__name__, "Check credentials, target and session access.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
