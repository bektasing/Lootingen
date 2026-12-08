#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 — Aşama 2 Motor & OCR Stabilite Testleri (tests/test_motor_stability.py)
1) 2x/3x Altın Sarısı rakip ganimet OCR + x2/x3 rozet kırpması
2) Yıldız Bonusu modalı (STAR_BONUS) & 4 vuruşluk sandık/oklava ekranı (STAR_BONUS_CHEST) + kurtarma döngüsü
3) Ana köy kaynaklarında geçici 0 / ani düşüş koruması (yeniden doğrulama ve mutabakat)
4) İnşaatçı öneri menüsünde güvenli iç eksen kaydırması ve menü kapanınca yeniden açma kurtarması
"""

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot import LootingenBot
from config import (
    BUILDER_MENU_MAX_SCROLLS,
    BUILDER_MENU_SAFE_X_MAX,
    BUILDER_MENU_SAFE_X_MIN,
    BUTTON_COORDS,
    WALL_SCROLL_DURATION_MAX_MS,
    WALL_SCROLL_DURATION_MIN_MS,
    WALL_SCROLL_END_HOLD_MAX_MS,
    WALL_SCROLL_END_HOLD_MIN_MS,
    ConfigManager,
)
from reader import GameReader
from wall_upgrader import WallUpgrader

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "motor_stability"


def _has_fixtures(*names: str) -> bool:
    return all((FIXTURES_DIR / n).is_file() for n in names)


class TestGoldenLootFoodOCR(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reader = GameReader()

    @unittest.skipUnless(
        _has_fixtures("loot_x3_1.jpg", "loot_x3_2.jpg", "loot_x3_3.jpg"),
        "Private screenshot fixtures not included in public repository",
    )
    def test_reads_all_three_x3_golden_loot_screenshots_exactly(self) -> None:
        cases = [
            ("loot_x3_1.jpg", (4_323_603, 5_811_324, 45_255)),
            ("loot_x3_2.jpg", (1_145_346, 2_283_882, 33_591)),
            ("loot_x3_3.jpg", (5_518_221, 5_878_242, 33_774)),
        ]
        for fname, expected in cases:
            fpath = FIXTURES_DIR / fname
            self.assertTrue(fpath.exists(), f"Missing fixture: {fpath}")
            self.assertEqual(self.reader.detect_screen_state(fpath), "SCOUT", fname)
            loot = self.reader.read_enemy_loot(fpath)
            got = (loot["gold"], loot["elixir"], loot["dark_elixir"])
            self.assertEqual(got, expected, f"Mismatch on {fname}: got={got}, expected={expected}")

    @unittest.skipUnless(
        _has_fixtures("loot_x3_1.jpg", "loot_x3_2.jpg", "loot_x3_3.jpg"),
        "Private screenshot fixtures not included in public repository",
    )
    def test_wide_roi_with_full_food_icon_and_x3_never_appends_3(self) -> None:
        cases = [
            ("loot_x3_1.jpg", (4_323_603, 5_811_324, 45_255)),
            ("loot_x3_2.jpg", (1_145_346, 2_283_882, 33_591)),
            ("loot_x3_3.jpg", (5_518_221, 5_878_242, 33_774)),
        ]
        wide_boxes = [
            (180, 134, 300, 42),
            (180, 195, 300, 42),
            (180, 258, 250, 40),
        ]
        for fname, expected in cases:
            im = self.reader.to_rgb_array(FIXTURES_DIR / fname)
            vals = []
            for box in wide_boxes:
                roi = self.reader.crop_region(im, box)
                info = self.reader.read_number_from_roi_detailed(
                    roi,
                    right_aligned=False,
                    include_gold_yellow=True,
                    max_inter_digit_gap=16,
                    max_top_y=15,
                )
                vals.append(int(info["value"]))
            self.assertEqual(tuple(vals), expected, f"Wide ROI badge leaked on {fname}: {vals}")

    def test_trim_trailing_multiplier_badge_cuts_after_horizontal_gap(self) -> None:
        # 5 digits ending at x=108, then '3' from x3 badge starting at x=132 (gap=24 > 16)
        boxes = [
            (5, 9, 16, 22),
            (24, 9, 16, 22),
            (52, 9, 16, 22),  # thousands gap = 12 <= 16 (kept)
            (71, 9, 16, 22),
            (92, 9, 16, 22),
            (132, 9, 15, 22),  # badge '3' after gap=24 > 16 (must be trimmed)
        ]
        trimmed = GameReader._trim_trailing_multiplier_badge(boxes, max_inter_digit_gap=16)
        self.assertEqual(len(trimmed), 5)
        self.assertEqual(trimmed[-1][0], 92)


class TestStarBonusAndChestRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reader = GameReader()

    @unittest.skipUnless(
        _has_fixtures(
            "star_bonus_modal.jpg",
            "star_bonus_chest_1.jpg",
            "star_bonus_chest_2.jpg",
            "star_bonus_chest_3.jpg",
        ),
        "Private screenshot fixtures not included in public repository",
    )
    def test_detects_star_bonus_modal_and_three_chest_screenshots(self) -> None:
        modal_path = FIXTURES_DIR / "star_bonus_modal.jpg"
        self.assertEqual(self.reader.detect_screen_state(modal_path), "STAR_BONUS")
        info = self.reader.last_star_bonus_info
        self.assertTrue(info["found"])
        self.assertGreaterEqual(info["big_stars"], 5)
        cx, cy = info["claim_center"]
        self.assertTrue(1055 <= cx <= 1345 and 795 <= cy <= 905, f"Unexpected claim_center={cx},{cy}")

        for idx in (1, 2, 3):
            cpath = FIXTURES_DIR / f"star_bonus_chest_{idx}.jpg"
            st = self.reader.detect_screen_state(cpath)
            self.assertEqual(st, "STAR_BONUS_CHEST", f"{cpath.name} -> {st}")

    def test_bot_claims_star_bonus_and_opens_chest_until_home_with_bilingual_logs(self) -> None:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        for lang, expected_modal_tok, expected_chest_tok in (
            ("tr", "[Yıldız Bonusu]", "[Yıldız Bonusu Sandık]"),
            ("en", "[Star Bonus]", "[Star Bonus Chest]"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
                cfg.set("language", lang, persist=False)
                logs: List[str] = []
                bot = LootingenBot(cfg=cfg, on_log=logs.append)
                bot._running = True
                bot.adb.simulation_mode = False
                taps: List[Tuple[int, int, str]] = []

                def fake_tap(x: int, y: int, **kwargs: Any) -> None:
                    taps.append((int(x), int(y), str(kwargs.get("label", ""))))

                bot.adb.tap = fake_tap  # type: ignore[method-assign]
                bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]

                # 1) Modal -> Claim button -> STAR_BONUS_CHEST
                bot.reader.last_star_bonus_info = {"found": True, "claim_center": (1205, 854)}
                bot._wait_for_states = lambda *_a, **_kw: (dummy_frame, "STAR_BONUS_CHEST")  # type: ignore[method-assign]
                nxt_frame, nxt_state = bot._handle_star_bonus_modal(dummy_frame)
                self.assertEqual(nxt_state, "STAR_BONUS_CHEST")
                self.assertIsNotNone(nxt_frame)
                self.assertEqual(taps[0], (1205, 854, "star_bonus_claim"))

                # 2) Chest -> 4 taps on chest + 1 tap on reward card -> HOME_VILLAGE on 5th capture
                seq_states = iter(
                    [
                        "STAR_BONUS_CHEST",
                        "STAR_BONUS_CHEST",
                        "STAR_BONUS_CHEST",
                        "UNKNOWN",
                        "HOME_VILLAGE",
                    ]
                )
                bot.adb.capture_screen = lambda **_kw: dummy_frame  # type: ignore[method-assign]
                bot.reader.detect_screen_state = lambda _fr: next(seq_states)  # type: ignore[method-assign]

                taps.clear()
                end_frame, end_state, tap_count = bot._handle_star_bonus_chest(dummy_frame, max_taps=12)
                self.assertEqual(end_state, "HOME_VILLAGE")
                self.assertEqual(tap_count, 5)
                self.assertEqual(len(taps), 5)
                exp_cx, exp_cy = BUTTON_COORDS["star_bonus_chest_tap"]
                for tx, ty, lbl in taps:
                    self.assertEqual((tx, ty), (exp_cx, exp_cy))
                    self.assertTrue(lbl.startswith("star_chest_tap_"))

                self.assertTrue(any(expected_modal_tok in ln for ln in logs))
                self.assertTrue(any(expected_chest_tok in ln for ln in logs))

    def test_chest_recovery_respects_safety_max_taps_cap(self) -> None:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "en", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot.adb.tap = lambda *_a, **_kw: None  # type: ignore[method-assign]
            bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]
            bot.adb.capture_screen = lambda **_kw: dummy_frame  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: "STAR_BONUS_CHEST"  # type: ignore[method-assign]

            _, last_state, tap_count = bot._handle_star_bonus_chest(dummy_frame, max_taps=10)
            self.assertEqual(tap_count, 10)
            self.assertEqual(last_state, "STAR_BONUS_CHEST")
            self.assertTrue(any("safety tap limit" in ln for ln in logs))


class TestHomeResourceZeroGuard(unittest.TestCase):
    def test_transient_zero_gold_reads_are_filtered_out_via_recheck_consensus(self) -> None:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "tr", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot._last_trusted_own_resources = {
                "gold": 18_328_000,
                "elixir": 22_377_474,
                "dark_elixir": 372_566,
            }

            # Initial 4 frames read gold=0 (transient coin animation), then zero-recheck frames recover 18_328_890
            readings = iter(
                [
                    ({"gold": 0, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": False, "elixir": True, "dark_elixir": True}),
                    ({"gold": 0, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": False, "elixir": True, "dark_elixir": True}),
                    ({"gold": 0, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": False, "elixir": True, "dark_elixir": True}),
                    ({"gold": 0, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": False, "elixir": True, "dark_elixir": True}),
                    ({"gold": 18_328_890, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": True, "elixir": True, "dark_elixir": True}),
                    ({"gold": 18_328_890, "elixir": 22_377_474, "dark_elixir": 372_566}, {"gold": True, "elixir": True, "dark_elixir": True}),
                ]
            )
            sleep_calls: List[float] = []
            bot._sleep_interruptible = lambda sec: (sleep_calls.append(float(sec)) or False)  # type: ignore[method-assign]
            bot.adb.capture_screen = lambda **_kw: dummy_frame  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: "HOME_VILLAGE"  # type: ignore[method-assign]
            bot.reader.read_builder_status = lambda _fr, **_kw: (1, 6)  # type: ignore[method-assign]
            bot._read_home_sample_with_validity = lambda _fr: next(readings)  # type: ignore[method-assign]

            _, st, own, bld, meta = bot._read_settled_home_state(dummy_frame, from_transition=False)
            self.assertEqual(st, "HOME_VILLAGE")
            self.assertEqual(own["gold"], 18_328_890)
            self.assertEqual(own["elixir"], 22_377_474)
            self.assertEqual(bld, (1, 6))
            self.assertTrue(meta["zero_rechecked"])
            self.assertTrue(meta["resources_verified"])
            self.assertTrue(any(0.35 <= s <= 0.50 for s in sleep_calls))
            self.assertTrue(any("Geçici 0 okuma elendi" in ln for ln in logs))

    def test_persistent_zero_gold_marks_resources_unverified(self) -> None:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "en", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]
            bot.adb.capture_screen = lambda **_kw: dummy_frame  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: "HOME_VILLAGE"  # type: ignore[method-assign]
            bot.reader.read_builder_status = lambda _fr, **_kw: (1, 6)  # type: ignore[method-assign]
            bot._read_home_sample_with_validity = lambda _fr: (  # type: ignore[method-assign]
                {"gold": 0, "elixir": 22_000_000, "dark_elixir": 300_000},
                {"gold": False, "elixir": True, "dark_elixir": True},
            )

            _, st, own, _, meta = bot._read_settled_home_state(dummy_frame, from_transition=False)
            self.assertEqual(st, "HOME_VILLAGE")
            self.assertEqual(own["gold"], 0)
            self.assertTrue(meta["zero_rechecked"])
            self.assertFalse(meta["resources_verified"])
            self.assertTrue(any("remained unverified" in ln for ln in logs))


class TestWallUpgraderSafeScrollAndReopen(unittest.TestCase):
    def test_safe_builder_scroll_coords_stay_on_inner_axis_with_controlled_timing(self) -> None:
        self.assertGreaterEqual(BUILDER_MENU_MAX_SCROLLS, 24)
        for _ in range(60):
            x1, y1, x2, y2, dur, end_hold = WallUpgrader._compute_safe_builder_scroll_coords()
            self.assertEqual(x1, x2, "Scroll must be strictly vertical on inner axis")
            self.assertGreaterEqual(x1, BUILDER_MENU_SAFE_X_MIN)
            self.assertLessEqual(x1, BUILDER_MENU_SAFE_X_MAX)
            self.assertGreaterEqual(y1 - y2, 500, "Scroll travel must be long enough to reach bottom rows")
            self.assertTrue(WALL_SCROLL_DURATION_MIN_MS <= dur <= WALL_SCROLL_DURATION_MAX_MS)
            self.assertTrue(WALL_SCROLL_END_HOLD_MIN_MS <= end_hold <= WALL_SCROLL_END_HOLD_MAX_MS)

    def test_menu_exit_during_scroll_triggers_reopen_and_resumes_wall_search(self) -> None:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "en", persist=False)
            cfg.set("auto_wall_upgrade", True, persist=False)
            cfg.set("wall_upgrade_threshold_millions", 15, persist=False)
            cfg.set("max_walls_per_batch", 1, persist=False)

            logs: List[str] = []
            swipes: List[Tuple[int, int, int, int, int, int, int]] = []
            button_taps: List[str] = []

            class FakeADB:
                simulation_mode = False

                def swipe(
                    self,
                    x1: int,
                    y1: int,
                    x2: int,
                    y2: int,
                    duration_ms: int = 400,
                    jitter_px: int = 8,
                    end_hold_ms: int = 0,
                    **_kw: Any,
                ) -> None:
                    swipes.append((x1, y1, x2, y2, duration_ms, jitter_px, end_hold_ms))

                def tap_button(self, name: str, **_kw: Any) -> None:
                    button_taps.append(name)

                def tap(self, *_a: Any, **_kw: Any) -> None:
                    pass

                def capture_screen(self, **_kw: Any) -> np.ndarray:
                    return dummy_frame

            class FakeReader:
                last_wall_row_best_score = 0.42

                def __init__(self) -> None:
                    # 1: initial_state check (BUILDER_MENU)
                    # 2: while-loop entry state check (BUILDER_MENU)
                    # 3: After swipe 1 -> accidentally exited to HOME_VILLAGE!
                    # 4: Inside _reopen_builder_menu_after_exit wait -> BUILDER_MENU reopened!
                    # 5: After swipe 2 -> stays in BUILDER_MENU and finds wall row!
                    self._states = iter(
                        [
                            "BUILDER_MENU",
                            "BUILDER_MENU",
                            "HOME_VILLAGE",
                            "BUILDER_MENU",
                            "BUILDER_MENU",
                            "BUILDER_MENU",
                        ]
                    )
                    self._row_calls = 0

                def detect_screen_state(self, _fr: Any) -> str:
                    try:
                        return next(self._states)
                    except StopIteration:
                        return "BUILDER_MENU"

                def read_home_resources(self, _fr: Any, **_kw: Any) -> Dict[str, int]:
                    return {"gold": 22_000_000, "elixir": 20_000_000, "dark_elixir": 300_000}

                def read_builder_status(self, _fr: Any, **_kw: Any) -> Tuple[int, int]:
                    return (1, 6)

                def compare_builder_menu_list(self, _a: Any, _b: Any) -> float:
                    return 45.0

                def find_wall_rows_in_builder_menu(self, _fr: Any, **_kw: Any) -> List[Dict[str, Any]]:
                    self._row_calls += 1
                    # Call 1 (initial) -> none; Call 2 (right after reopen) -> none; Call 3 (after swipe 2) -> found!
                    if self._row_calls >= 3:
                        # Return a row whose cost exceeds budget so loop exits cleanly right after finding it
                        return [{"center": (1950, 500), "cost": 25_000_000, "affordable": False, "score": 0.91}]
                    return []

            upgrader = WallUpgrader(adb=FakeADB(), reader=FakeReader(), cfg=cfg, log_callback=logs.append)  # type: ignore[arg-type]
            upgrader._sleep_anim = lambda *_a, **_kw: False  # type: ignore[method-assign]
            upgrader._ensure_builder_list_settled = lambda fr, **_kw: fr  # type: ignore[method-assign]

            upgrader.check_and_upgrade_walls(
                initial_frame=dummy_frame,
                already_settled=True,
                initial_resources={"gold": 22_000_000, "elixir": 20_000_000, "dark_elixir": 300_000},
            )

            # Swipe 1 exited menu -> builder_menu_open was tapped to reopen -> Swipe 2 ran and found wall row!
            self.assertEqual(len(swipes), 2)
            for x1, y1, x2, y2, dur, jitter, end_hold in swipes:
                self.assertEqual(x1, x2)
                self.assertTrue(BUILDER_MENU_SAFE_X_MIN <= x1 <= BUILDER_MENU_SAFE_X_MAX)
                self.assertEqual(jitter, 0)
                self.assertTrue(WALL_SCROLL_END_HOLD_MIN_MS <= end_hold <= WALL_SCROLL_END_HOLD_MAX_MS)
            self.assertIn("builder_menu_open", button_taps)
            self.assertTrue(any("Builder menu closed during scroll" in ln for ln in logs))
            self.assertTrue(any("Builder menu reopened" in ln for ln in logs))


if __name__ == "__main__":
    unittest.main()
