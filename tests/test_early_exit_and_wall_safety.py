#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 — Erken Çıkış Onay Modalı & Duvar Seçim Güvenliği Birim Testleri
1) Erken çıkış modal dedektörü: çimen yanlış pozitiflerinin ((1565, 590) dahil) reddi
   ve gerçek modalın (beyaz panel + turuncu İptal + yeşil Tamam) doğrulanması.
2) Erken çıkış polling & retry: modal zaten açıkken tekrar `end_battle` basmadan
   doğrudan 'Tamam' butonuna basılması; modal açılmadıysa kör tıklama yapılmaması.
3) Duvar seçim güvenlik polling'i: ilk 1–2 animasyon karesinde başarısız olup 3. taze
   karede doğrulandığında yükseltmenin iptal edilmeden devam etmesi; tüm denemeler
   başarısızsa güvenli şekilde bloklanıp deneme sayısı/süresinin loglanması.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot import LootingenBot
from config import (
    CALIBRATION_DIR,
    WALL_VERIFY_MAX_POLL_ATTEMPTS,
    ConfigManager,
)
from reader import GameReader
from wall_upgrader import WallUpgrader

_REAL_BATTLE_CALIBRATION_FIXTURES: Tuple[str, ...] = (
    "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg",
    "Screenshot_2026-11-19-05-25-45-968_com.supercell.clashofclans.jpg",
)


def _has_calibration_fixtures(*names: str) -> bool:
    return all((CALIBRATION_DIR / name).is_file() for name in names)


def _make_grass_battle_frame() -> np.ndarray:
    """Modal kapalıyken (1565, 590) dahil yeşil çimen dokulu 2400x1080 savaş karesi üretir."""
    frame = np.full((1080, 2400, 3), (88, 126, 46), dtype=np.uint8)
    # Eski ROI'de yanlış pozitif üreten parlak çimen yamasını (1565, 590) civarına yerleştir
    frame[510:680, 1450:1660] = (118, 168, 52)
    # Yeni ROI içinde de çimen parçası bulunsun (modal çerçevesi ve turuncu İptal yok!)
    frame[625:772, 1231:1587] = (115, 166, 50)
    return frame


def _make_surrender_modal_frame() -> np.ndarray:
    """2400x1080 ekranda gerçek 'Savaşı bitirelim mi?' modal geometrisini üretir."""
    frame = np.full((1080, 2400, 3), (45, 62, 26), dtype=np.uint8)  # Karartılmış arka plan
    # Beyaz/açık-gri modal gövdesi
    frame[245:815, 725:1675] = (232, 232, 228)
    # Sol turuncu 'İptal' butonu
    frame[643:768, 813:1167] = (242, 126, 42)
    # Sağ yeşil 'Tamam' butonu (merkez ≈ (1409, 698))
    frame[625:772, 1231:1587] = (138, 212, 54)
    return frame


class TestSurrenderConfirmModalDetection(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reader = GameReader()

    def test_rejects_grass_false_positive_around_1565_590(self) -> None:
        grass_frame = _make_grass_battle_frame()
        res = self.reader.find_surrender_confirm_button(grass_frame)
        self.assertFalse(res["found"], f"Grass false positive must be rejected: {res}")

    @unittest.skipUnless(
        _has_calibration_fixtures(*_REAL_BATTLE_CALIBRATION_FIXTURES),
        "Private calibration screenshot fixtures not included in public repository",
    )
    def test_rejects_real_battle_calibration_frames(self) -> None:
        # Gerçek kalibrasyon BATTLE_ACTIVE kareleri de (önceden yanlış pozitif veriyordu) reddedilmeli
        for fname in _REAL_BATTLE_CALIBRATION_FIXTURES:
            fpath = CALIBRATION_DIR / fname
            real_res = self.reader.find_surrender_confirm_button(fpath)
            self.assertFalse(
                real_res["found"],
                f"Real closed-modal BATTLE_ACTIVE frame falsely matched: {fname} -> {real_res}",
            )

    def test_detects_verified_modal_at_expected_ok_center(self) -> None:
        modal_frame = _make_surrender_modal_frame()
        res = self.reader.find_surrender_confirm_button(modal_frame)
        self.assertTrue(res["found"], f"Valid confirm modal must be detected: {res}")
        self.assertEqual(res["reason"], "modal_verified")
        self.assertTrue(res["cancel_found"])
        cx, cy = res["center"]
        self.assertTrue(1385 <= cx <= 1435, f"Unexpected ok center x={cx}")
        self.assertTrue(675 <= cy <= 720, f"Unexpected ok center y={cy}")

    def test_rejects_partial_modal_without_cancel_button_or_white_panel(self) -> None:
        # Beyaz panel var ama sol turuncu 'İptal' yok -> reddedilmeli
        no_cancel = _make_surrender_modal_frame()
        no_cancel[643:768, 813:1167] = (80, 110, 48)
        res_nc = self.reader.find_surrender_confirm_button(no_cancel)
        self.assertFalse(res_nc["found"])
        self.assertEqual(res_nc["reason"], "no_cancel_button")

        # Turuncu ve yeşil var ama beyaz modal paneli yok -> reddedilmeli
        no_panel = _make_surrender_modal_frame()
        no_panel[380:595, 800:1600] = (75, 115, 42)
        res_np = self.reader.find_surrender_confirm_button(no_panel)
        self.assertFalse(res_np["found"])
        self.assertEqual(res_np["reason"], "no_modal_panel")


class TestEarlyExitPollingAndRetry(unittest.TestCase):
    def test_early_exit_polls_fresh_frames_until_modal_opens(self) -> None:
        grass = _make_grass_battle_frame()
        modal = _make_surrender_modal_frame()
        end_screen = np.zeros((1080, 2400, 3), dtype=np.uint8)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "tr", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]

            btn_taps: List[str] = []
            coord_taps: List[Tuple[int, int, str]] = []
            bot.adb.tap_button = lambda name, **_kw: btn_taps.append(name)  # type: ignore[method-assign]
            bot.adb.tap = lambda x, y, **kw: coord_taps.append((int(x), int(y), str(kw.get("label", ""))))  # type: ignore[method-assign]

            # 1: pre_frame (modal kapalı) -> end_battle basılır
            # 2, 3: ilk 2 polling karesinde modal henüz animasyonda (kapalı çimen)
            # 4: 3. polling karesinde modal açılır -> Tamam basılır
            # 5: verify_frame -> BATTLE_END
            frames = iter([grass, grass, grass, modal, end_screen])
            states = iter(["BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_END"])
            bot.adb.capture_screen = lambda **_kw: next(frames)  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: next(states)  # type: ignore[method-assign]

            _, final_state = bot._perform_early_exit(
                frame=grass,
                elapsed_sec=35.0,
                configured_sec=45,
                star_mode="one_star",
            )

            self.assertEqual(final_state, "BATTLE_END")
            self.assertEqual(btn_taps, ["end_battle"])
            self.assertEqual(len(coord_taps), 1)
            tx, ty, lbl = coord_taps[0]
            self.assertEqual(lbl, "early_exit_confirm_ok")
            self.assertTrue(1385 <= tx <= 1435 and 675 <= ty <= 720, f"Unexpected tap {(tx, ty)}")

    def test_retry_skips_end_battle_when_modal_is_already_open(self) -> None:
        grass = _make_grass_battle_frame()
        modal = _make_surrender_modal_frame()
        end_screen = np.zeros((1080, 2400, 3), dtype=np.uint8)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "en", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]

            btn_taps: List[str] = []
            coord_taps: List[Tuple[int, int, str]] = []
            bot.adb.tap_button = lambda name, **_kw: btn_taps.append(name)  # type: ignore[method-assign]
            bot.adb.tap = lambda x, y, **kw: coord_taps.append((int(x), int(y), str(kw.get("label", ""))))  # type: ignore[method-assign]

            # Deneme 1:
            #   pre_frame: grass (kapalı) -> end_battle basılır
            #   poll #1: modal (açıldı) -> Tamam #1 basılır
            #   verify_frame: modal (tıklama gecikti/tutulmadı, hâlâ BATTLE_ACTIVE & modal AÇIK)
            #   _wait_for_states -> (modal, BATTLE_ACTIVE)
            # Deneme 2 (retry):
            #   pre_frame: modal (ZATEN AÇIK!) -> end_battle ASLA tekrar basılmamalı, doğrudan Tamam #2 basılmalı!
            #   verify_frame: end_screen -> BATTLE_END
            frames = iter([grass, modal, modal, modal, end_screen])
            states = iter(["BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_ACTIVE", "BATTLE_END"])
            bot.adb.capture_screen = lambda **_kw: next(frames)  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: next(states)  # type: ignore[method-assign]
            bot._wait_for_states = lambda *_a, **_kw: (modal, "BATTLE_ACTIVE")  # type: ignore[method-assign]

            _, final_state = bot._perform_early_exit(
                frame=grass,
                elapsed_sec=40.0,
                configured_sec=45,
                star_mode="one_star",
            )

            self.assertEqual(final_state, "BATTLE_END")
            # Kritik kontrol: 2 deneme olmasına rağmen end_battle yalnızca 1 kez basılmış olmalı!
            self.assertEqual(btn_taps, ["end_battle"])
            self.assertEqual(len(coord_taps), 2)
            for tx, ty, lbl in coord_taps:
                self.assertEqual(lbl, "early_exit_confirm_ok")
                self.assertTrue(1385 <= tx <= 1435 and 675 <= ty <= 720)
            self.assertTrue(any("already open" in ln.lower() for ln in logs))

    def test_no_blind_tap_when_modal_does_not_open_then_recovers_on_retry(self) -> None:
        grass = _make_grass_battle_frame()
        modal = _make_surrender_modal_frame()
        end_screen = np.zeros((1080, 2400, 3), dtype=np.uint8)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            cfg.set("language", "tr", persist=False)
            logs: List[str] = []
            bot = LootingenBot(cfg=cfg, on_log=logs.append)
            bot._running = True
            bot.adb.simulation_mode = False
            bot._sleep_interruptible = lambda _sec: False  # type: ignore[method-assign]

            btn_taps: List[str] = []
            coord_taps: List[Tuple[int, int, str]] = []
            bot.adb.tap_button = lambda name, **_kw: btn_taps.append(name)  # type: ignore[method-assign]
            bot.adb.tap = lambda x, y, **kw: coord_taps.append((int(x), int(y), str(kw.get("label", ""))))  # type: ignore[method-assign]

            # Deneme 1: end_battle tıklaması yutuldu -> tüm 10 poll karesi grass -> kör tıklama YOK
            # Deneme 2: pre_frame grass -> end_battle tekrar basılır -> poll #1 modal -> Tamam -> BATTLE_END
            frame_list = [grass] + [grass] * 10 + [grass, modal, end_screen]
            state_list = ["BATTLE_ACTIVE"] * (len(frame_list) - 1) + ["BATTLE_END"]
            frames = iter(frame_list)
            states = iter(state_list)
            bot.adb.capture_screen = lambda **_kw: next(frames)  # type: ignore[method-assign]
            bot.reader.detect_screen_state = lambda _fr: next(states)  # type: ignore[method-assign]

            _, final_state = bot._perform_early_exit(
                frame=grass,
                elapsed_sec=35.0,
                configured_sec=45,
                star_mode="one_star",
            )

            self.assertEqual(final_state, "BATTLE_END")
            self.assertEqual(btn_taps, ["end_battle", "end_battle"])
            # İlk denemede kör tıklama yapılmadığı için toplam yalnızca 1 kez Tamam tıklanmış olmalı
            self.assertEqual(len(coord_taps), 1)
            self.assertTrue(any("kör tıklama atlanıyor" in ln for ln in logs))


class TestWallSelectionVerificationPolling(unittest.TestCase):
    def _build_wall_harness(
        self,
        verify_sequence: List[Dict[str, Any]],
        *,
        lang: str = "tr",
    ) -> Tuple[WallUpgrader, List[str], List[Tuple[int, int, str]], List[int]]:
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)

        cfg = ConfigManager(settings_path=Path(tmp_dir.name) / "settings.json")
        cfg.set("language", lang, persist=False)
        cfg.set("auto_wall_upgrade", True, persist=False)
        cfg.set("wall_upgrade_threshold_millions", 15, persist=False)
        cfg.set("max_walls_per_batch", 1, persist=False)
        cfg.set("wall_resource_preference", "both", persist=False)

        logs: List[str] = []
        taps: List[Tuple[int, int, str]] = []
        verify_calls: List[int] = [0]

        class FakeADB:
            simulation_mode = False

            def tap(self, x: int, y: int, **kw: Any) -> None:
                taps.append((int(x), int(y), str(kw.get("label", ""))))

            def tap_button(self, name: str, **_kw: Any) -> None:
                taps.append((0, 0, f"btn:{name}"))

            def swipe(self, *_a: Any, **_kw: Any) -> None:
                pass

            def capture_screen(self, **_kw: Any) -> np.ndarray:
                return dummy_frame

        class FakeReader:
            last_wall_row_best_score = 0.985
            last_yukselt_best_score = 0.91

            def __init__(self) -> None:
                self._stage = "bmenu"  # bmenu -> wall_selected -> confirm_modal -> done

            def detect_screen_state(self, _fr: Any) -> str:
                if any(lbl == "wall_confirm_okay" for _, _, lbl in taps):
                    return "BUILDER_MENU"
                if any(lbl.startswith("wall_yukselt_") for _, _, lbl in taps):
                    return "WALL_CONFIRM_MODAL"
                if any(lbl == "bmenu_select_duvar_row" for _, _, lbl in taps):
                    return "BUILDER_MENU_WALL_SELECTED"
                return "BUILDER_MENU"

            def read_home_resources(self, _fr: Any, **_kw: Any) -> Dict[str, int]:
                return {"gold": 22_000_000, "elixir": 21_000_000, "dark_elixir": 300_000}

            def read_builder_status(self, _fr: Any, **_kw: Any) -> Tuple[int, int]:
                return (2, 6)

            def find_wall_rows_in_builder_menu(self, _fr: Any, **_kw: Any) -> List[Dict[str, Any]]:
                return [
                    {
                        "center": (1950, 480),
                        "bbox": (1750, 430, 450, 100),
                        "cost": 5_000_000,
                        "affordable": True,
                        "score": 0.985,
                    }
                ]

            def find_wall_upgrade_buttons(self, _fr: Any) -> Dict[str, Tuple[int, int, float, Tuple[int, int, int, int]]]:
                return {
                    "gold": (938, 855, 0.92, (853, 770, 170, 170)),
                    "elixir": (1147, 855, 0.91, (1062, 770, 170, 170)),
                }

            def is_wall_upgrade_button_affordable(self, _fr: Any, _bbox: Any) -> bool:
                return True

            def verify_selected_object_is_wall(self, _fr: Any) -> Dict[str, Any]:
                idx = verify_calls[0]
                verify_calls[0] += 1
                if idx < len(verify_sequence):
                    return verify_sequence[idx]
                return verify_sequence[-1]

            def find_wall_confirm_button(self, _fr: Any) -> Dict[str, Any]:
                return {
                    "found": True,
                    "center": (1585, 940),
                    "bbox": (1432, 875, 306, 130),
                    "score": 0.94,
                }

            def verify_wall_confirm_modal(self, _fr: Any, _bbox: Any, **_kw: Any) -> Dict[str, Any]:
                return {
                    "is_wall": True,
                    "reason": "modal_duvar_and_yok_verified",
                    "modal_duvar_score": 0.91,
                    "yok_score": 0.93,
                    "has_build_timer": False,
                }

            def read_wall_confirm_cost(self, _fr: Any, _bbox: Any) -> int:
                return 5_000_000

        upgrader = WallUpgrader(
            adb=FakeADB(),  # type: ignore[arg-type]
            reader=FakeReader(),  # type: ignore[arg-type]
            cfg=cfg,
            log_callback=logs.append,
        )
        upgrader._sleep_anim = lambda *_a, **_kw: False  # type: ignore[method-assign]
        upgrader._ensure_builder_list_settled = lambda fr, **_kw: fr  # type: ignore[method-assign]
        return upgrader, logs, taps, verify_calls

    def test_first_wall_recovers_on_third_fresh_frame_without_safety_abort(self) -> None:
        anim_fail = {
            "is_wall": False,
            "reason": "selected_object_not_wall",
            "banner_duvar_score": 0.279,
            "select_row_score": 0.612,
            "dual_resource": False,
        }
        settled_ok = {
            "is_wall": True,
            "reason": "duvar_banner_verified",
            "banner_duvar_score": 0.892,
            "select_row_score": 0.910,
            "dual_resource": True,
        }
        upgrader, logs, taps, verify_calls = self._build_wall_harness(
            [anim_fail, anim_fail, settled_ok],
            lang="tr",
        )
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        upgraded_count = upgrader.check_and_upgrade_walls(
            initial_frame=dummy_frame,
            already_settled=True,
            initial_resources={"gold": 22_000_000, "elixir": 21_000_000, "dark_elixir": 300_000},
        )

        self.assertEqual(verify_calls[0], 3, "Must verify on initial + 2 animation frames until 3rd frame passes")
        self.assertEqual(upgraded_count, 1)
        self.assertTrue(any(lbl.startswith("wall_yukselt_") for _, _, lbl in taps))
        self.assertTrue(any(lbl == "wall_confirm_okay" for _, _, lbl in taps))
        self.assertFalse(any("yanlış bina yükseltmesi engellendi" in ln for ln in logs))

    def test_persistent_non_wall_still_blocks_safely_and_logs_attempts_and_wait(self) -> None:
        not_wall = {
            "is_wall": False,
            "reason": "selected_object_not_wall",
            "banner_duvar_score": 0.210,
            "select_row_score": 0.415,
            "dual_resource": False,
        }
        upgrader, logs, taps, verify_calls = self._build_wall_harness([not_wall], lang="en")
        dummy_frame = np.zeros((1080, 2400, 3), dtype=np.uint8)
        upgraded_count = upgrader.check_and_upgrade_walls(
            initial_frame=dummy_frame,
            already_settled=True,
            initial_resources={"gold": 22_000_000, "elixir": 21_000_000, "dark_elixir": 300_000},
        )

        expected_attempts = 1 + WALL_VERIFY_MAX_POLL_ATTEMPTS
        self.assertEqual(verify_calls[0], expected_attempts)
        self.assertEqual(upgraded_count, 0)
        # Yanlış nesneye ASLA Yükselt / Onayla basılmamalı
        self.assertFalse(any(lbl.startswith("wall_yukselt_") for _, _, lbl in taps))
        self.assertFalse(any(lbl == "wall_confirm_okay" for _, _, lbl in taps))
        safety_logs = [ln for ln in logs if "blocked accidental building upgrade" in ln]
        self.assertTrue(safety_logs, f"Expected safety block log, got: {logs}")
        self.assertIn(f"attempts={expected_attempts}", safety_logs[0])
        self.assertIn("waited=", safety_logs[0])


if __name__ == "__main__":
    unittest.main()
