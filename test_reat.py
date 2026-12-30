import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from telethon import types, Button
from engine import build, study, walk
from reat import demo, page
from runtime import step, keyboard


class Reconstruction(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / "generated"

    async def test_full_demo(self):
        history = await build(demo, {"buttons": "*", "commands": ["/help"]}, self.dest)
        self.assertEqual(history[0]["matched"], 5)
        model = json.loads((self.dest / "model.json").read_text("utf8"))
        self.assertTrue((self.dest / "runtime.py").exists())
        state, reply = step(model, None, "/start")
        action = keyboard(reply["pages"][0])[0][0].type.data.decode()
        state, reply = step(model, state, action)
        self.assertIn("Swifts", reply["pages"][0]["html"])
        self.assertEqual(step(model, state, "unknown"), (state, None))
        self.assertEqual(step(model, state, "/start")[0], "0")

    async def test_drift_relearns(self):
        calls = 0

        async def changing(action):
            nonlocal calls
            calls += 1
            return await demo("/start" if calls == 1 else "/help")

        history = await build(changing, {}, self.dest)
        self.assertEqual([r["matched"] for r in history], [0, 1])

    async def test_changed_prefix_aborts_before_click(self):
        seen = []

        async def changed(action):
            seen.append(action)
            return await demo("/help")

        with self.assertRaises(LookupError):
            await walk(changed, ["#0.0.0"], expected=[await demo("/start")])
        self.assertEqual(seen, ["/start"])

    async def test_limits_and_opt_in(self):
        model, _, skipped = await study(demo, {})
        self.assertEqual(len(model), 1)
        self.assertEqual(len(skipped), 2)
        model, _, skipped = await study(demo, {"buttons": "*", "states": 2})
        self.assertEqual(len(model), 2)
        self.assertTrue(skipped)

    def test_telegram_buttons(self):
        raw = [Button.inline("Help", b"private"),
               Button.url("Site", "https://example.org"),
               Button.request_phone("Phone").button,
               Button.inline("Auth", b"x")]
        raw[-1].type.requires_password = True
        msg = SimpleNamespace(media=None, raw_text="Hi", entities=[types.MessageEntityBold(0, 2)],
                              buttons=[[SimpleNamespace(button=b) for b in raw]])
        result = page(msg, 0, False)
        self.assertEqual(result["html"], "<strong>Hi</strong>")
        self.assertEqual([a for _, a in result["rows"][0]], ["#0.0.0", None, None, None])
        self.assertNotIn("private", str(result))

