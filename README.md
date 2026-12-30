# REAT · Reverse Engineer a Telegram Bot

Send an approved **@username** to Telegram Saved Messages. REAT maps the bot's menus, generates a private replay bot and checks it against fresh responses. No GitHub template search or target source code required.

```text
Saved Messages → Telethon test user → /start → breadth-first path discovery
                                               ↓
fresh conversations → response comparison ← model.json + runtime.py
                              ↓
                report.json · optional REA and CraftAnything audits
```

## Try it offline

Use Python 3.12–3.14. In PowerShell run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest -v
python reat.py --demo
```

The field guide example exercises five paths, including nested callbacks and a typed command. Inspect the printed run folder. No Telegram login is needed for this example.

## Set up a test account once

Use only isolated bots you own or have permission to exercise repeatedly. Each branch starts with /start. This can create records and does not reset persistent server data. Disable real payments, notifications and external integrations in the test environment.

1. Obtain your app credentials from [Telegram](https://my.telegram.org/apps). Set TG_API_ID and TG_API_HASH locally. Use a dedicated test user and enter login codes only in your local terminal.
2. Copy targets.example.json to targets.json. Replace yourtestbot with the lowercase username without @. Set id to the bot's numeric ID. With id set to 0 the CLI resolves the ID and stops before sending a message. Verify the ID independently before saving it.
3. Specify exact safe button labels, commands and optional synthetic text inputs. To automatically follow **all** regular callback and text buttons in a disposable sandbox, set `"buttons": "*"`. Even harmless-looking callbacks can perform irreversible actions. URL, payment, password, web app, location and phone request buttons are excluded. Use `"inputs": {"1": ["sample"]}` to try sample after every first-level action. Keep test strings synthetic and avoid a leading #, reserved for callback coordinates.
4. Start the watcher and send just @YourTestBot in your own Saved Messages. Progress and output paths appear in the terminal. Leave it running. A second job arriving while busy is ignored.

```powershell
$env:TG_API_ID = "your-api-id"
$env:TG_API_HASH = "your-api-hash"
Copy-Item targets.example.json targets.json
# Edit targets.json before running
python reat.py "@YourTestBot"
python reat.py --watch
```

## Run the generated bot

Create a separate, clearly labeled test bot with [BotFather](https://t.me/BotFather). Use the tester ID printed at login. In another terminal with the same Python environment and app credentials, run

```powershell
$env:CLONE_TOKEN = "test-bot-token"
$env:TESTER_ID = "your-numeric-user-id"
python runs/yourtestbot/RUN_TIMESTAMP/runtime.py
```

Replace RUN_TIMESTAMP with the printed folder name. Send /start privately to the new bot. Only the configured tester can use it. The portable files are runtime.py, model.json and requirements.txt. A new capture creates a separate version.

To compare both bots over Telegram, stop the watcher so only one process uses reat.session. Start the clone once from the tester account, then run the following from the explorer terminal with a trusted run folder from this target.

```powershell
$env:CLONE_USERNAME = "@YourReplayBot"
$env:CLONE_ID = "numeric-bot-id"
python reat.py "@YourTestBot" --verify runs/yourtestbot/RUN_TIMESTAMP
```

This writes live.json. Review differences before recapturing. Deployed bot verification is a separate check and does not automatically restart your bot.

## How to read the results

- **report.json** records each pass, tested paths, matches, failures and skipped branches. A path includes the complete sequence from /start. The normal check queries the source again and compares normalized replies with the generated model through the runtime's step function. A mismatch triggers fresh exploration up to rounds. Each round replaces the model. Check skipped paths as coverage may change.
- **original/** and **replay/** contain final-pass JSON traces. Matching all tested paths only establishes agreement on those samples. The code records HTML text, button labels and positions, message edits, callback notices and groups of replies. Timing, identity, original callback payloads and visual rendering are outside the comparison.
- **--audit** runs [REA](https://github.com/morluto/rea) compare-artifacts and [CraftAnything](https://github.com/storytold/craft-anything) core-archives-compare on those local folders. Install rea and craft-anything-cli on PATH or set REA and CRAFT to their executable paths. Tested with REA 7.2.0 and CraftAnything 0.7.0. CraftAnything uses --deep for this invocation to read the two folders. Inspect rea.json and craft.json. Both tools audit the artifacts independently of the Python reconstruction loop.

```powershell
python reat.py --demo --audit
python reat.py --watch --audit
```

## Boundaries

States and depth bound exploration including loops. Budget caps source actions including retries and verification per live adapter. Budget exhaustion or a Telegram flood limit stops capture. Increase delay for slow or multipart responses. Keep other interactions out of the same chat while capturing. A changed prefix halts that branch before the next action.

This is deterministic replay. It cannot infer hidden commands, private data, arbitrary free text, AI logic, personalized values or external services. Unsupported media can stop a branch or the initial capture. Unsupported buttons are omitted during playback. Earlier keyboards, delayed edits and layouts with omitted buttons can diverge. Captured text may contain sensitive account data and links. Review it before use. Keep session files, credentials, targets and runs private. Never run a generated script or verify a capture from an untrusted source.
 
## Continuous integration

[GitHub Actions](https://github.com/suryaprabhaz/reat/actions/workflows/test.yml) runs the offline tests and demo on Python 3.12 and 3.14 without Telegram secrets.
