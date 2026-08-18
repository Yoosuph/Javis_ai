# Javis

A private holographic voice aide for a Linux desktop. Say **javis**, he wakes, a thin cyan orb appears on the glass, and he answers. When a figure would help more than speech, a slate grows out of the orb and writes — charts, steps, code, lists — while he talks.

He is **Javis**, not Jarvis. The voice is a dry British systems officer. He is not a film clone.

## What he does

- **Wake on “javis”** — local ear (faster-whisper tiny.en), then a short follow-up window. Sleeps after idle. Say *stand by* or *goodbye* to dismiss him.
- **Speak** — local Piper (British) or an xAI voice via your existing Grok / X login.
- **Holographic slate** — charts (bar, line, area, pie, donut, radar, scatter), gauges, flows, tables, code, and written walkthroughs. The slate sizes itself to the content and appears from the orb.
- **Desk control** on Hyprland — find files, launch apps, focus or close windows, workspaces, volume, brightness, screenshot, lock, clipboard, music, network and machine status.
- **Memory** — he keeps standing facts (name, preferences, projects) across sleep and restart. He skips jokes, one-off commands, and secrets. *Remember that…*, *what do you remember?*, *forget that*.
- **Hush** — say *stop* / *enough* / *quiet*, or run `javis --hush`. Speech dies immediately. `javis --stop` also kills leftover players.

## Requirements

- Linux desktop. The transparent orb and slate are built for **Hyprland** (GTK 3 + gtk-layer-shell + WebKit2 + Cairo).
- Python 3.11+ (a conda env named `javis` or a project `.venv` is fine).
- PipeWire (or Pulse) for the microphone and playback.
- Optional system tools he will use if present: `hyprctl`, `wpctl`, `brightnessctl`, `grim`, `hyprlock`, `wl-copy` / `wl-paste`, `playerctl`, `ffplay` / `pw-play`, `gtk-launch`, `xdg-open`, `notify-send`, `nmcli`.

Python packages are listed in `requirements.txt`:

```
fastapi, uvicorn, numpy, sounddevice, faster-whisper, piper-tts, openai, httpx, python-dotenv
```

## Install

```bash
git clone https://github.com/Yoosuph/Javis_ai.git
cd Javis_ai

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Link the command (adjust the path):

```bash
ln -sf "$(pwd)/javis.sh" ~/.local/bin/javis
```

`javis.sh` installs missing Python deps on first run and prefers `~/miniconda3/envs/javis/bin/python` if that env exists.

### Brain (Grok)

Javis uses the **Grok CLI session** already on the machine (`~/.grok/auth.json`). Sign in with the Grok CLI the same way you use Grok in the terminal. You can also add any OpenAI-compatible API from the HUD Faculties page.

Without a cloud brain he still does time, status, and desk actions locally.

### Overlay packages (Arch)

```bash
sudo pacman -S gtk3 gtk-layer-shell webkit2gtk python-gobject cairo ffmpeg
```

## Run

```bash
javis --start      # background service on http://127.0.0.1:7749
javis --status
javis --hush       # cut current speech, keep him running
javis --restart
javis --stop       # stop the service and any leftover speech
```

Foreground (opens the HUD unless you pass `--no-browser`):

```bash
./javis.sh --no-browser
```

Then say **javis**.

## Talking to him

| You say | He does |
|---|---|
| *javis* | Wakes. Orb appears. |
| *javis, what’s the weather in Lagos* | Speaks, slate only if a figure helps. |
| *put those numbers on the board as a bar chart* | Speaks a short line; slate draws the chart. |
| *explain neural networks on the board* | Teaching slate (flow, steps, a small figure). |
| *do it again* / *show it again* | Replays the last real slate. |
| *volume down*, *lock the screen*, *what windows are open* | Desk actions. |
| *remember that I take tea without sugar* | Files it. |
| *stop* / *enough* / *quiet* | Cuts speech, keeps listening. |
| *stand by* / *goodbye* | Sleeps. Orb goes. |

The slate is **not** a transcript of the question. Speech is one to three sentences; figures live on the board.

## Layout

```
javis/                 service, overlay, brain, audio, desk tools
  audio/               wake, VAD, STT, TTS, barge-in hush
  brain/               persona, Grok router, memory, visual CARD repair
  tools/               files, music, Hyprland ops, live desk briefing
  overlay_host.py      native Cairo orb + WebKit slate
frontend/              HUD, overlay preview, panel.html (the slate)
data/                  local settings, memory, last visual (not committed)
models/                Piper + whisper caches (not committed)
```

Local state stays on the machine, mode `600`:

- `data/settings.json` — voice and providers
- `data/memory.json` — long-term notes
- `data/session.json` — recent turns
- `data/last_visual.json` — last slate, for “again”

## HTTP

| Path | Role |
|---|---|
| `GET /` | HUD |
| `GET /overlay` | Browser orb (desktop uses the native host) |
| `GET /panel` | Slate |
| `GET /api/health` | Status |
| `GET /api/pulse` | Orb/slate pulse (state, RMS, card) |
| `POST /api/hush` | Cut speech |
| `POST /api/summon` | Show the overlay |
| `POST /api/card` | Inject a slate payload (debug) |
| `WS /ws` | HUD events, typed questions, cancel |

## Licence and naming

Use it as a private aide. Do not present it as Marvel’s J.A.R.V.I.S. or clone a copyrighted voice. The name on this desk is **Javis**.
