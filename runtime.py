"""Standalone private Telegram replay bot."""
import asyncio
import json
import os
import re
from pathlib import Path

from telethon import TelegramClient, Button, events
from telethon.sessions import MemorySession


def step(model, state, action):
    if action == "/start" and "0" in model:
        return "0", model["0"]["reply"]
    dest = model[state]["edges"].get(action) if state in model else None
    if dest is None:
        return state, None
    return dest, model[dest]["reply"]


def keyboard(page):
    rows = []
    inline = any(a and a.startswith("#") for row in page["rows"] for _, a in row)
    for i, row in enumerate(page["rows"]):
        buttons = []
        for j, (label, action) in enumerate(row):
            if action is None:
                if inline:
                    buttons.append(Button.inline(label, f"disabled:{i}.{j}".encode()))
                continue
            if action.startswith("#"):
                buttons.append(Button.inline(label, action.encode()))
            else:
                buttons.append(Button.text(label, resize=True))
        if buttons:
            rows.append(buttons)
    return rows or None


def attach(client, tester, model, folder=None):
    state = None

    @client.on(events.NewMessage(incoming=True))
    @client.on(events.CallbackQuery())
    async def handle(event):
        nonlocal state
        if event.sender_id != tester or event.chat_id != tester:
            return
        callback = isinstance(event, events.CallbackQuery.Event)
        action = event.data.decode() if callback else event.raw_text
        if callback and action.startswith("disabled:"):
            await event.answer("This button is disabled in the replay.")
            return
        target, reply = step(model, state, action)
        if callback:
            await event.answer((reply or {}).get("toast") or None,
                               alert=bool(reply and reply.get("alert")))
        if reply is None:
            await client.send_message(tester, "Unrecorded path. Try /start.")
            return
        for page in reply["pages"]:
            options = dict(buttons=keyboard(page), parse_mode="html", link_preview=False)
            text = page["html"]
            photo = page.get("photo", "")
            if re.fullmatch(r"[0-9]+[.]jpg", photo):
                root = folder or Path(__file__).parent
                options["file"] = str(root / "photos" / photo)
            elif page.get("media"):
                text = (text + "\n[Attachment omitted]").strip()
            if callback and page["edit"]:
                await client.edit_message(tester, event.message_id, text, **options)
            else:
                await client.send_message(tester, text, **options)
        state = target

    return handle


async def serve():
    model = json.loads(Path(__file__).with_name("model.json").read_text("utf8"))
    tester = int(os.environ["TESTER_ID"])
    client = TelegramClient(MemorySession(), int(os.environ["TG_API_ID"]),
                            os.environ["TG_API_HASH"], sequential_updates=True)
    attach(client, tester, model)
    await client.start(bot_token=os.environ["CLONE_TOKEN"])
    print("Private replay running. Send /start from your tester account.")
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(serve())
