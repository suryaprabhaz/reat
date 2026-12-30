import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from automatic import approve, credentials, phone, username, verify
from engine import build, study
from reat import demo, settle, page
from runtime import step, keyboard, attach
from telethon import events
from summary import report
from telethon import types


class Setup(unittest.TestCase):
    def test_phone(self):
        for value in ("919876543210", "+91 98765 43210", "(91) 98765-43210"):
            self.assertEqual(phone(value), "+919876543210")
        for invalid in ("", "abc", "++12345678", "00000000", "1"*16):
            with self.assertRaises(ValueError):
                phone(invalid)

    def test_visible_and_hidden_prompts(self):
        with patch.dict("os.environ", {}, clear=True), \
                patch("builtins.input", side_effect=["bad", "100", "a"*32]) as visible, \
                patch("getpass.getpass", return_value="100:"+"x"*30) as hidden:
            self.assertEqual(credentials()[:2], (100, "a"*32))
            self.assertEqual(visible.call_count, 3)
            hidden.assert_called_once()

    def test_names(self):
        for value in ("ExampleBot", "@examplebot", "https://t.me/ExampleBot/"):
            self.assertEqual(username(value), "examplebot")
        for value in ("../../private", "https://example.org/ExampleBot", "a/b", "t.me/x?start=foo"):
            with self.assertRaises(ValueError):
                username(value)

    def test_start_only_and_identity_pin(self):
        with tempfile.TemporaryDirectory() as temp, patch("builtins.input", return_value="start"):
            path = Path(temp) / "test.json"
            self.assertEqual(approve(path, SimpleNamespace(id=1), 2, False)["buttons"], [])
            with self.assertRaises(ValueError):
                approve(path, SimpleNamespace(id=3), 2, False)

    def test_photo_caption(self):
        msg = SimpleNamespace(media=types.MessageMediaPhoto(), raw_text="Caption", buttons=[], entities=[])
        self.assertEqual(page(msg, 0, False)["media"], "MessageMediaPhoto")

    def test_button_positions(self):
        rows = keyboard({"rows": [[["URL", None], ["Next", "#0.0.1"]]]})
        self.assertEqual(rows[0][1].type.data, b"#0.0.1")
        self.assertIsNone(step({}, None, "/start")[1])


class FastReplay(unittest.IsolatedAsyncioTestCase):
    async def test_private_callback_replay(self):
        model, _, _ = await study(demo, {"buttons": "*"})
        client = SimpleNamespace(on=lambda _: lambda fn: fn,
                                 send_message=AsyncMock(), edit_message=AsyncMock())
        handler = attach(client, 12, model)
        await handler(SimpleNamespace(sender_id=99, chat_id=99, raw_text="/start"))
        client.send_message.assert_not_called()
        await handler(SimpleNamespace(sender_id=12, chat_id=12, raw_text="/start"))
        client.send_message.assert_awaited_once()
        query = types.UpdateBotCallbackQuery(1, 12, types.PeerUser(12), 42, 2, data=b"#0.0.0")
        event = events.CallbackQuery.build(query)
        event.answer = AsyncMock()
        await handler(event)
        event.answer.assert_awaited_once()
        self.assertEqual(client.edit_message.await_args.args, (12, 42, "Swifts sleep in flight."))

    async def test_cycles(self):
        async def loop(action):
            return {"pages": [{"rows": [[["Back", "#0.0.0"]]], "html": "Menu", "edit": False}]}
        model, paths, skips = await study(loop, {"buttons": "*", "depth": 10})
        self.assertEqual(len(paths), 2)
        self.assertIn("repeated", skips[0][-1])
        self.assertEqual(model["1"]["edges"], model["0"]["edges"])

    async def test_response_window(self):
        event = asyncio.Event()
        with self.assertRaises(TimeoutError):
            await settle(event, 0.01, 0.02)
        event.set()
        await settle(event, 0.01, 0.1)
        self.assertFalse(event.is_set())

    async def test_replay_reuses_source_and_reports(self):
        calls = []
        async def source(action):
            calls.append(action)
            return await demo(action)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "demo"
            last = (await build(source, {"buttons": "*", "commands": ["/help"]}, folder))[-1]
            self.assertEqual(len(calls), 20)
            self.assertEqual(await verify(demo, folder, last["paths"]), 5)
            self.assertEqual(len(calls), 20)
            html = report(folder).read_text("utf8")
            self.assertIn("5 of 5", html)
            self.assertIn("Birds → More", html)
            async def different(action):
                return await demo("/help")
            self.assertEqual(await verify(different, folder, last["paths"]), 0)
            self.assertIn("0 of 5", report(folder).read_text("utf8"))

    async def test_report_escapes_bot_content(self):
        async def untrusted(action):
            return {"pages": [{"rows": [], "html": "<script>bad()</script>", "edit": False}]}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "demo"
            await build(untrusted, {}, folder)
            self.assertNotIn("<script>", report(folder).read_text("utf8"))
