# Lootingen

Lootingen is a desktop farming bot and session tracker for Clash of Clans. I originally built it for my own `2400×1080` Android phone to automate fast multiplayer raids and dump overflow loot into walls without having to babysit the screen.

Everything runs on plain screen captures, OpenCV computer vision, and standard Android ADB touch input. There is no memory reading, no packet tampering, and no modified game client.

![Lootingen Dashboard](docs/screenshots/dashboard.png)

| Analytics & Session Yield | Strategy & Profile Manager |
| :---: | :---: |
| ![Lootingen Analytics](docs/screenshots/analytics.png) | ![Lootingen Strategy](docs/screenshots/strategy.png) |

---

## What it does

- **RAM video capture via `scrcpy`:** Pulls H.264 frames directly into memory over a headless `scrcpy` session (~0.3 ms frame reads) and dispatches touches over the control socket. If `scrcpy` is unavailable or drops, it falls back to standard ADB `screencap` and `input`.
- **Custom OpenCV OCR (no Tesseract):** Uses HSV color masking and digit template matching to read home resources, enemy loot, builder counts, and battle summaries, including gold-tinted `2×`/`3×` event loot digits.
- **Randomized attacks (960+ variations):** Mixes 10 troop deployment patterns, 24 hero orders, alternating spell sweeps, and varied siege timings, with small tap-position and timing jitter on every raid.
- **Marginal-yield early exit:** Tracks remaining enemy Gold + Elixir during a raid and ends the battle early once the live loot rate drops below your session pace, while respecting minimum battle duration and an optional `1+` star guard.
- **Automatic wall upgrader:** Checks free builders and your resource threshold on the home screen, then upgrades walls in batches up to whatever cap you set.
- **Desktop app:** Built with CustomTkinter. Includes a live vision preview, historical loot/hourly-rate charts, reusable strategy profiles, and instant English/Turkish switching.

---

## How it avoids mistakes

- **Multi-frame resource checks:** Compares consecutive home village readings against storage limits so a single misread frame cannot kick off a false wall-upgrade loop.
- **`×2`/`×3` badge trimming:** Strips trailing event multiplier badges next to resource numbers so they are never misread as extra digits.
- **Star Bonus and chest handling:** Detects Star Bonus popups and taps through multi-tap reward chests until the game is back on the home village.
- **Safe Builder Menu scrolling:** Restricts vertical swipes to the safe inner area of the Builder Menu so it doesn't accidentally close the panel or tap buildings behind it, and recovers if a dialog closes mid-batch.
- **USB watchdog:** Watches for frozen frames or dropped USB connections, cleans up stuck processes, brings Clash of Clans back to the foreground, and restarts capture automatically.
- **Offline simulation mode:** Lets you replay local `2400×1080` screenshots through the OCR pipeline, state machine, and UI without connecting a phone or sending any touch input.

If you want the system diagram, module breakdown, and threading details, check [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Real-World Performance Benchmark

Recorded during a continuous live farming session on a **Town Hall 19 (TH19)** account over a stable internet connection (`2400×1080` Android device over USB, headless `scrcpy` at 15 FPS / 2 Mbps):

| Metric | Measured Result |
| :--- | :--- |
| **Session Duration** | `00:58:14` |
| **Hourly Loot Rate (Gold + Elixir)** | `153.66M / hour` |
| **Total Session Loot (Gold + Elixir)** | `149.18M` |
| **Dark Elixir Collected** | `495.5K` |
| **Completed Attacks** | `41 attacks` (~42 / hour) |
| **Auto-Upgraded Walls** | `15 walls` |
| **Capture Latency (`scrcpy`)** | `~0.3 ms` |

---

## Installation & Usage

### Option A: Pre-built Release (Recommended)

1. Download the build for your OS from **GitHub Releases**:
   - **Windows (x64):** `Lootingen-windows-x64.zip`
   - **macOS (Apple Silicon):** `Lootingen-macos-arm64.zip`
2. Extract the archive (`adb` and `scrcpy` are already bundled).
3. Run the app.

> **Unsigned builds:** Releases are not code-signed.
> - **Windows SmartScreen:** Click **More info** -> **Run anyway** if Windows warns you.
> - **macOS Gatekeeper:** Clear the quarantine flag before opening:
>   ```bash
>   xattr -cr Lootingen.app
>   ```

### Option B: Run from Source

You need **Python 3.10+**, `adb`, and `scrcpy` available on your `PATH`.

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Copy the example config
cp settings.example.json settings.json

# 4. Start the GUI
python gui.py
```

### Setup & Quick Start

- **Screen size:** Coordinates and crop boxes are calibrated for a **`2400×1080` (20:9)** landscape Android display.
- **USB debugging:** Enable Developer Options and USB Debugging on your phone, plug it in, and accept the RSA prompt so `adb devices` shows it as `device`.

**Running a live session:**
1. Open Lootingen and make sure the ADB/`scrcpy` status indicator in the sidebar (or **System** page) is green.
2. Set your loot thresholds, army config, attack randomization, early exit rules, and wall upgrade options on the **Strategy** page (or pick a saved profile).
3. Open Clash of Clans on your home village and click **Start**.
4. Watch state transitions, vision snapshots, and hourly loot numbers on **Dashboard** and **Analytics**.

**Testing without a phone (Simulation Mode):**
Turn on **Simulation Mode** before clicking **Start** to test the UI, OCR, and state machine offline. Personal game screenshots are excluded from this repository for privacy, so put your own `2400×1080` `.png` or `.jpg` captures into a local `screenshots/calibration/` folder to feed frames in. No ADB commands or touches are sent in simulation mode.

---

## Current Scope & Limitations

- **Resolution specific:** All screen crops, tap coordinates, and template regions target `2400×1080` (20:9). Running on another resolution or aspect ratio requires adjusting the coordinates in `config.py` and checking them with `calibrate.py`.
- **Farming and walls only:** Building upgrades and laboratory research are intentionally out of scope. Lootingen focuses strictly on fast multiplayer farming, wall dumping, and session analytics.

---

## License & Disclaimer

Released under the MIT License. See [LICENSE](LICENSE).

Lootingen is an independent open-source project written for personal automation and computer-vision experimentation. It only reads screen pixels and sends standard Android input, with no memory inspection, network interception, or game file modification. It is **not affiliated with, endorsed by, or connected to Supercell Oy**. You are responsible for how you use it and for following any applicable terms of service.
