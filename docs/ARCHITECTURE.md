# Lootingen Architecture

Lootingen is structured as a decoupled desktop automation pipeline: low-latency screen capture feeds a deterministic computer-vision state machine, which drives modular attack, early-exit, and wall-upgrade controllers while persisting analytics and syncing state to a CustomTkinter desktop shell.

---

## System Pipeline

```mermaid
flowchart LR
    Stream["ADB / scrcpy Stream\n(scrcpy_client.py, adb_controller.py)"]
    Reader["GameReader\n(HSV/OCR & State Machine — reader.py)"]
    Bot["Bot Engine (bot.py)\nAttackPatternPlanner · MarginalYieldTracker · WallUpgrader"]
    Store["BattleHistoryStore & ConfigManager\n(stats_store.py, config.py)"]
    UI["CustomTkinter Modular UI\n(gui.py & ui/pages/)"]

    Stream -->|"RGB NumPy frame (~0.3 ms RAM)"| Reader
    Reader -->|"Screen state, loot & UI coords"| Bot
    Bot -->|"Tap / swipe / pinch-zoom"| Stream
    Bot -->|"Battle & wall records"| Store
    Store -->|"Settings, sessions & history"| UI
    UI -->|"Start / Pause / Stop & config"| Bot
```

---

## Module Responsibility Map

| Module | Primary Responsibility |
| :--- | :--- |
| [`gui.py`](../gui.py) | Thin CustomTkinter application shell (`LootingenApp`). Coordinates the sidebar, page switching, live log queue polling, toast notifications, and live in-place TR/EN language updates. |
| [`bot.py`](../bot.py) | Core automation orchestrator (`LootingenBot`). Executes the state-driven farming loop, multi-frame home resource consensus (`resolve_home_resource_consensus`), Star Bonus & chest recovery, USB Watchdog recovery (`_run_usb_watchdog_recovery`), and attack lifecycle. |
| [`reader.py`](../reader.py) | Computer-vision & OCR engine (`GameReader`). Implements screen-state classification (`detect_screen_state`), white & 2×/3× golden-yellow HSV preprocessing, trailing `xN` badge trimming, digit template classification, and OpenCV template matching for wall/modal landmarks. |
| [`adb_controller.py`](../adb_controller.py) | Hybrid transport layer (`ADBController`). Serves RAM frames from `ScrcpyClient` with automatic fallback to ADB `screencap`/`input`, runs the compiled multi-touch pinch-zoom helper (`zoom_out`), enforces safe foreground/device checks, and powers `simulation_mode`. |
| [`scrcpy_client.py`](../scrcpy_client.py) | Headless `scrcpy` client (`ScrcpyClient`). Pushes/starts `scrcpy-server`, decodes the H.264 stream in-memory via PyAV into thread-safe RGB frames, sends TCP control-socket touch/key events, and cleans up sockets/processes on exit. |
| [`wall_upgrader.py`](../wall_upgrader.py) | 3-tier automatic wall upgrader (`WallUpgrader`). Verifies threshold & builder availability, safely scrolls the Builder Menu along its inner axis, matches `"Duvar"` rows, `"Yükselt"` buttons, and `"Onayla"` modals, and deducts costs from the active budget. |
| [`attack_patterns.py`](../attack_patterns.py) | Anti-ban attack planner (`AttackPatternPlanner`, `AttackPlan`, `TroopWave`). Generates 960+ combinations across 10 weighted troop patterns, 24 hero permutations, 2 spell sweep directions, and 2 siege timings with bounded playfield micro-jitter. |
| [`marginal_exit.py`](../marginal_exit.py) | Mathematical early-exit engine (`MarginalYieldTracker`, `MarginalExitDecision`). Tracks filtered `Gold+Elixir/sec` over a sliding window, compares against session/cold-start rates, and enforces min-battle, low-loot, and `1+` star guards. |
| [`config.py`](../config.py) | Central configuration & session state (`ConfigManager`, `SessionManager`). Defines `2400×1080` `CROP_BOXES`, `BUTTON_COORDS`, `TROOP_SLOTS`, `ARMY_PROFILES`, deployment timings, and persistent `settings.json` / `sessions.json` I/O. |
| `runtime_paths.py` | Runtime path resolver for both source execution and frozen desktop bundles (PyInstaller), locating bundled `adb`/`scrcpy` binaries and resolving writable user data paths (`settings.json`, `sessions.json`, `profiles.json`, `logs/`). |
| [`stats_store.py`](../stats_store.py) | Persistent analytics store (`BattleHistoryStore`). Appends normalized battle and wall-upgrade records to `logs/battle_history.jsonl` and `logs/wall_history.jsonl`, and computes hourly yield trends, pattern efficiency, and loot target progress. |
| [`i18n.py`](../i18n.py) | Bilingual TR/EN localization dictionary and runtime helpers (`tr`, `translate_bot_status`, `translate_screen_state`, `translate_adb_status`, `translate_army_label`, `translate_auxiliary_log`, `casefold_tr`). |
| [`calibrate.py`](../calibrate.py) | Visual calibration & verification tool (`generate_calibration_outputs`). Renders `CROP_BOXES`, target coordinates, and OCR readouts across calibration screenshots into `debug_crops/` for `2400×1080` validation. |
| [`ui/`](../ui/) | Modular presentation layer: carbon-graphite tokens & component factories ([`ui/theme.py`](../ui/theme.py)), navigation shell ([`ui/sidebar.py`](../ui/sidebar.py)), 16 ms frame-coalesced `ScrollRouter` ([`ui/scroll.py`](../ui/scroll.py)), user strategy profile CRUD (`ProfileManager` in [`ui/profiles.py`](../ui/profiles.py)), stacked toasts ([`ui/toast.py`](../ui/toast.py)), live pipeline & Vision HUD widgets ([`ui/dashboard_widgets.py`](../ui/dashboard_widgets.py)), and page controllers in [`ui/pages/`](../ui/pages/) (`dashboard.py`, `analytics.py`, `strategy.py`, `system.py`). |

---

## Threading & Data Flow Notes

- **Capture & Bot Loop:** `LootingenBot` executes on a dedicated worker thread (`_run_loop`), polling RAM frames from `ADBController.capture_screen()` and emitting thread-safe stat snapshots to `gui.py` via callbacks/queues.
- **UI Main Thread:** `LootingenApp` remains non-blocking on the Tkinter main thread, batching log appends, updating `StatePipelineBar` / `VisionHUDCard`, and routing wheel/trackpad events through `ScrollRouter` at 16 ms (~60 FPS) intervals.
- **Persistence Boundary:** Configuration (`settings.json`), saved session summaries (`sessions.json`), user profiles (`profiles.json`), and append-only battle/wall telemetry (`logs/*.jsonl`) are isolated behind `ConfigManager`, `SessionManager`, `ProfileManager`, and `BattleHistoryStore`.
