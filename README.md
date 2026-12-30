# REAT

**Reverse Engineer Any Telegram Bot** · Capture an authorized conversation, run a private replay, and see exactly which paths match.

[![Tests](https://github.com/suryaprabhaz/reat/actions/workflows/test.yml/badge.svg)](https://github.com/suryaprabhaz/reat/actions/workflows/test.yml)
![Python 3.12–3.14](https://img.shields.io/badge/Python-3.12%E2%80%933.14-3776AB)
![Telethon 1.46.0](https://img.shields.io/badge/Telethon-1.46.0-229ED9)

[Quick start](#quick-start) · [Offline demo](#try-it-offline) · [Reports](#read-the-results) · [Advanced settings](#advanced-settings) · [Troubleshooting](#troubleshooting)

Give REAT a username like `@YourTestBot`. It follows menus from `/start`, builds a runnable replay, queries the source again and checks the private replay over Telegram. Open a local HTML report to inspect each conversation step.

> [!IMPORTANT]
> Use an isolated bot you own or have permission to test repeatedly. A button can make a purchase, send a notification or change account data. Disable real integrations before enabling automatic clicks. REAT uses your Telegram user session for exploration and a separate bot for private replay.

## Quick start

### Windows

1. [Download the source ZIP](https://github.com/suryaprabhaz/reat/archive/refs/heads/main.zip) and extract it, or clone this repository.
2. Install Python 3.12–3.14 with `python` on PATH. Double-click **Start-REAT.cmd** in the project folder. It creates a local virtual environment and installs the pinned dependency on first use.
3. Enter a username, `@username` or `https://t.me/username`. Follow the login prompts below.

Already in a terminal? Start directly with a username.

```powershell
git clone https://github.com/suryaprabhaz/reat.git
cd reat
.\Start-REAT.cmd "@YourTestBot"
```

### macOS and Linux

```bash
git clone https://github.com/suryaprabhaz/reat.git
cd reat
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python automatic.py @YourTestBot
```

### First login

| Prompt | What to enter | Display |
| --- | --- | --- |
| API ID | Numeric application ID from [Telegram API development tools](https://my.telegram.org/apps) | Visible |
| API hash | The 32-character hash for that application | Visible |
| Replay token | Create a separate, clearly labeled test bot using [@BotFather](https://t.me/BotFather) and `/newbot` | Hidden |
| Phone | Test user number with country code, e.g. `919876543210` or `+919876543210` | Visible |
| OTP | Login code from Telegram | Hidden |
| Two-step password | If enabled on your test account | Hidden |

The API hash is sensitive even though it appears on screen. Avoid screen sharing, terminal recordings and screenshots during setup. Hidden prompts accept typing without displaying characters. **Never paste credentials into an issue or chat.**

Confirm the target and replay identities. Type **START** to exercise only `/start`, **YES** to enable ordinary callback and text buttons in a safe sandbox, or press Enter to cancel. The launcher remembers your choice for that target and test user. Use `--review` to change it.

The first capture starts immediately. Keep the window open while testing the replay. After the summary appears, send `/start` privately to your replay bot. Only your signed-in test user can operate it.

### Repeat with one message

Send the selected `@YourTestBot` to **Saved Messages** from your Telegram account. REAT runs the full check again and creates a new timestamped folder. It ignores other chats, unrelated messages and overlapping runs. Restart with a different username to switch targets.

| Command | Behavior |
| --- | --- |
| `python automatic.py @YourTestBot` | Start immediately and keep listening |
| `python automatic.py @YourTestBot --watch` | Wait for the username in Saved Messages before starting |
| `python automatic.py @YourTestBot --slow` | Allow longer pauses between replies |
| `python automatic.py @YourTestBot --review` | Review identity and button permissions |
| `python automatic.py @YourTestBot --audit` | Run optional REA and CraftAnything comparisons |
| `Ctrl+C` | Stop the local watcher and replay |

On Windows, substitute `.\Start-REAT.cmd` for `python automatic.py` outside the virtual environment. For unattended prompts, supply `TG_API_ID`, `TG_API_HASH` and `CLONE_TOKEN` through your own local secret manager. REAT reuses a valid Telegram user session. The replay token and app credentials are requested each launch unless supplied through the environment.

## Try it offline

No Telegram account, token or external analysis tools are required. From the project directory with dependencies installed, run

```bash
python -m unittest -v
python reat.py --demo
```

The demo explores a field guide with five paths. Open the printed `index.html` path to inspect the local comparison.

| Conversation | Expected response |
| --- | --- |
| /start | Field guide |
| /start → Birds | Swifts sleep in flight. |
| /start → Trees | Aspens can share roots. |
| /start → /help | Choose a topic. |
| /start → Birds → More | Swifts eat airborne insects. |

## How it works

```mermaid
flowchart LR
    A[Username] --> B[Check target identity]
    B --> C[Explore approved paths]
    C --> D[Generate model and runtime]
    D --> E[Compare with fresh source replies]
    E -->|Mismatch and rounds left| C
    E -->|Finish| F[Run private Telegram replay]
    F --> G[HTML report and JSON traces]
```

- **Discovery** uses breadth-first traversal. It starts each path with `/start` and stops before the next click if an earlier response changed. Telegram bots may preserve state across resets.
- **Speed** comes from waiting for a quiet period after updates, folding repeated ancestor menus and reusing the independent source check for the Telegram comparison. The five-path fixture takes 20 source actions instead of 30 with a third traversal. Live timing depends on Telegram and the source.
- **Refinement** rebuilds the model when a local replay disagrees with a fresh source pass, up to the configured round limit. The final Telegram check reports remaining differences. It does not modify the source or automatically resolve every mismatch.
- **Privacy** keeps the replay restricted to your tester ID. Your test account sends actual messages to the source and replay bots. Optional analysis tools compare local trace folders.

## Read the results

Each run creates `runs/<username>/<timestamp>/`. Start with **index.html**. Expand a path to see the normalized source and replay replies side by side in the same record.

| Output | Purpose |
| --- | --- |
| `index.html` | Offline match summary, conversation labels and skipped items |
| `runtime.py`, `model.json`, `requirements.txt` | Standalone private replay |
| `photos/` | Eligible photos captured in automatic mode, if present |
| `report.json` | Discovery passes, model checks, failures and skips |
| `original/`, `replay/` | Fresh source traces and locally predicted traces |
| `live.json` | Telegram replay comparison, when run |
| `rea.json`, `craft.json` | Optional independent inventory comparisons |

**A match applies only to the tested conversation.** The report compares text, supported HTML formatting, button labels and positions, message edit flags, callback notices and media types. It does not compare image pixels, timing, server state or identity. A perfect score can coexist with skipped paths.

Automatic mode can replay ordinary photos and captions. It skips downloading protected, expiring and spoiler photos. Other attachments use a placeholder. Unsupported URL, payment, authentication, location, phone and web app actions are never executed. Disabled inline buttons can remain visible to preserve the layout. Dynamic data, hidden commands, arbitrary free text, external integrations and persistent account logic require separate implementation.

### Run a saved version

Stop the watcher before using the same replay token elsewhere. Keep the generated Python file, model, requirements and any photos together. Set `TG_API_ID`, `TG_API_HASH`, `CLONE_TOKEN` and `TESTER_ID` to your local app credentials, separate replay token and numeric test user ID. Run `python runtime.py` inside the trusted capture folder. Do not run scripts from untrusted captures.

## Advanced settings

The automatic launcher stores `tester.session` and an identity-pinned `<username>.json` under `%LOCALAPPDATA%\REAT` on Windows or `~/.local/share/REAT` elsewhere. Stop REAT before editing the JSON. Keep the generated `id` and `tester` values. Session files grant account access. Keep them and all captures private.

| Key | Default for a new automatic profile | Meaning |
| --- | --- | --- |
| `buttons` | `[]` or `"*"` per approval | Use a list such as `["Help","Back"]` for exact label selection |
| `commands` | `[]` | Approved root commands, e.g. `["/help"]` |
| `inputs` | `{}` | Synthetic replies by depth, e.g. `{"1":["sample"]}` after each first action |
| `states` / `depth` | 12 / 3 | Bounds on captured paths and actions after /start |
| `rounds` / `budget` | 2 / 220 | Maximum rebuild passes and action cap per live adapter |
| `delay` / `timeout` | 0.65 s / 10 s | Quiet interval and response window |
| `fold_cycles` | true | Reuse a matching ancestor menu. Disable for identical menus with different hidden state |

Use synthetic input only. Do not enter real credentials as test messages. A leading `#` is reserved for callback coordinates. A live adapter spaces action starts by at least one second. Rate limits stop the current job.

### Separate capture and verification

For manual control, copy [targets.example.json](targets.example.json) to `targets.json`, use lowercase target names and verify the numeric bot ID. With ID 0 the CLI stops after resolving the target. This separate CLI uses `reat.session` in the project folder.

```bash
python reat.py @YourTestBot
python reat.py --watch
python reat.py @YourTestBot --verify runs/yourtestbot/RUN_TIMESTAMP
```

Use one command at a time. The last command requires a running replay and the environment variables `CLONE_USERNAME` and `CLONE_ID`. Use only a trusted folder captured from that target. Manual capture does not download photos.

### Optional artifact audits

Install [REA](https://github.com/morluto/rea) and [CraftAnything](https://github.com/storytold/craft-anything) on PATH or set `REA` and `CRAFT` to their executable paths. Run `python reat.py --demo --audit` to check the setup. REA's `compare-artifacts` and CraftAnything's `core-archives-compare --deep` compare the local trace directories. Tested with REA 7.2.0 and CraftAnything 0.7.0.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| No OTP prompt | Telegram may already have a valid local session. |
| No actions after the welcome message | Check START mode, unsupported buttons and skipped paths. Use `--review` if appropriate. |
| A reply is cut short or missing | Retry with `--slow`. Avoid interacting with either bot during a check. |
| Target or tester changed | Verify the numeric ID and account before using `--review`. |
| Telegram requests a wait | Let the indicated interval expire before retrying. |
| Session database is locked | Close any other REAT process using the same session. |
| A run has no final report | Check terminal errors, the action budget and partial traces. |

[GitHub Actions](https://github.com/suryaprabhaz/reat/actions/workflows/test.yml) runs the offline tests and fixture on Python 3.12 and 3.14. No Telegram secrets are required in CI.
