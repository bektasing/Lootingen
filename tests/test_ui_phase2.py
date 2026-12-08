#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Faz 2 Doğrulama Testleri (tests/test_ui_phase2.py):
- 5 adımlı Canlı Durum Hattı (State Pipeline) durum eşleme testleri
- Hızlı Oturum şeridinin & strateji özet rozetinin kaldırıldığını doğrulama
- Özet Zaman Tüneli filtreleme, çift etiket düzeltmesi & Geliştirici Konsolu geçiş testleri
- Vision HUD varsayılan kapalı / sıfır render yükü ve RAM önizleme testi
- Widget ID'leri korunarak in-place TR ↔ EN dil değişimi doğrulaması
"""

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import ConfigManager
from ui.dashboard_widgets import (
    PIPELINE_STEPS,
    extract_summary_event,
    resolve_pipeline_stage,
)


class TestStatePipelineMapping(unittest.TestCase):
    def test_all_pipeline_stages(self) -> None:
        self.assertEqual(len(PIPELINE_STEPS), 5)

        # Idle / calm neutral states
        for st, bs, run in [
            ("HOME", "Hazır", True),
            ("HOME_VILLAGE", "Hazır", False),
            ("WAITING", "Ready", True),
            ("BEKLENİYOR", "Hazır", True),
            ("SCOUT", "Ganimet Taranıyor", False),
            ("BATTLE_ACTIVE", "Savaş Devam Ediyor", False),
            ("DISCONNECTED", "Bağlantı Koptu", True),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=run), -1, (st, bs, run))

        # Step 0: Searching
        for st, bs in [
            ("SEARCHING", "Rakip Aranıyor (Bulut)"),
            ("CLOUD", ""),
            ("ATTACK_MENU", "Eşleşme Aranıyor"),
            ("ARMY_MODAL", "Ordu Onaylanıyor"),
            ("HOME_VILLAGE", "Preparing Battle"),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=True), 0, (st, bs))

        # Step 1: Loot Scan
        for st, bs in [
            ("SCOUT", "Ganimet Taranıyor"),
            ("SCOUTING", "Scanning Loot"),
            ("ATTACK_MATCH", ""),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=True), 1, (st, bs))

        # Step 2: Attacking
        for st, bs in [
            ("BATTLE", ""),
            ("BATTLE_ACTIVE", "Savaş Devam Ediyor"),
            ("BATTLE_ACTIVE", "Battle Active (4x)"),
            ("UNKNOWN", "Saldırıda (Dragon)"),
            ("UNKNOWN", "Early Exit — Waiting for 1 Star"),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=True), 2, (st, bs))

        # Step 3: Victory & Bonus
        for st, bs in [
            ("BATTLE_END", "Savaş Bitti (Eve Dönülüyor)"),
            ("RETURNING_HOME", "Returning Home"),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=True), 3, (st, bs))

        # Step 4: Auto Wall
        for st, bs in [
            ("WALL_UPGRADE", ""),
            ("BUILDER_MENU", "Duvar Basılıyor"),
            ("BUILDER_MENU_WALL_SELECTED", "Upgrading Walls"),
            ("WALL_CONFIRM_MODAL", "Upgrading Walls"),
            ("HOME_VILLAGE", "Duvar Kontrolü"),
        ]:
            self.assertEqual(resolve_pipeline_stage(st, bs, is_running=True), 4, (st, bs))


class TestSummaryEventExtractor(unittest.TestCase):
    def test_filters_out_low_level_and_coordinate_spam(self) -> None:
        noisy_lines = [
            "[12:00:01] [Dağıtım | Dragon | sweep_ltr] 16 birlik bırakılıyor...",
            "[12:00:02] [Deploy | Event Troop | spread] Deployed 30/30 event troops in 1.20s.",
            "[12:00:03] [Duvar #1/10] Altın 'Yükselt' butonu @ (1200, 840) [skor=0.91] -> Tıklanıyor...",
            "[12:00:04] [Erken Çıkış] Onay penceresi 'Tamam' tıklanıyor @ (1320, 680)",
            "[12:00:05] [Geçildi #4] Yetersiz Toplam Ganimet -> 'İleri' butonuna tıklanıyor...",
            "[12:00:06] [Skipped #5] Insufficient Total Loot -> Tapping 'Next'...",
            "[12:00:07] [Bulut] Rakip köy aranıyor...",
            "[12:00:08] [Clouds] Searching for opponent village...",
            "[12:00:09] [Büyü | Dragon | ltr] Öfke kemeri: [(900, 400)]",
            "[12:00:10] [Savaş] Savaş sürüyor (12sn) | Kalan Ganimet G:500,000",
        ]
        for ln in noisy_lines:
            self.assertIsNone(extract_summary_event(ln), f"Noisy line should be filtered: {ln!r}")

    def test_captures_meaningful_events_tr_and_en_without_double_badge(self) -> None:
        cases = [
            (
                "[12:00:00] [Sistem] Lootingen v2.4 hazır.",
                "ev_badge_system",
                "info",
                "Lootingen v2.4 hazır.",
            ),
            (
                "[12:01:00] [Zafer] Savaş tamamlandı! Ganimet -> Altın: 1,200,000 | İksir: 1,100,000 | 42.0sn",
                "ev_badge_battle",
                "success",
                "Savaş tamamlandı!",
            ),
            (
                "[12:01:05] [Victory] Battle complete! Loot -> Gold: 1,200,000 | Elixir: 1,100,000 | 42.0s",
                "ev_badge_battle",
                "success",
                "Battle complete!",
            ),
            (
                "[12:01:10] [Oto Duvar] Duvar #3 yükseltildi (Altın) | Kalan: A=14.0M, İ=18.0M",
                "ev_badge_wall",
                "wall",
                "Duvar #3 yükseltildi",
            ),
            (
                "[12:01:12] [Auto Wall] Wall #3 upgraded (Gold) | Remaining: G=14.0M, E=18.0M",
                "ev_badge_wall",
                "wall",
                "Wall #3 upgraded",
            ),
            (
                "[12:01:15] [Watchdog] USB/scrcpy bağlantısı koptu, cihazın geri gelmesi bekleniyor...",
                "ev_badge_watchdog",
                "warning",
                "USB/scrcpy bağlantısı koptu",
            ),
            (
                "[12:01:20] [Watchdog] Connection and game screen verified (HOME_VILLAGE), resuming automation.",
                "ev_badge_watchdog",
                "success",
                "Connection and game screen verified",
            ),
            (
                "[12:01:25] [Hedef] 500.0M hedefine ulaşıldı! Otomasyon güvenle durduruldu.",
                "ev_badge_goal",
                "success",
                "500.0M hedefine ulaşıldı!",
            ),
            (
                "[12:01:30] [Target] Reached 500.0M target! Automation safely stopped.",
                "ev_badge_goal",
                "success",
                "Reached 500.0M target!",
            ),
            (
                "[12:01:35] [KRİTİK UYARI] 60 saniyedir ilerleme kaydedilemedi!",
                "ev_badge_warning",
                "warning",
                "60 saniyedir ilerleme kaydedilemedi!",
            ),
            (
                "[12:01:40] [CRITICAL WARNING] No progress for 60s!",
                "ev_badge_warning",
                "warning",
                "No progress for 60s!",
            ),
        ]
        for line, expected_badge, expected_tag, expected_prefix in cases:
            ev = extract_summary_event(line, last_pattern="pincer_arc")
            self.assertIsNotNone(ev, f"Expected summary event for: {line!r}")
            assert ev is not None
            self.assertEqual(ev.badge_key, expected_badge)
            self.assertEqual(ev.tag, expected_tag)
            self.assertFalse(ev.text.startswith("["), f"Double badge prefix leaked: {ev.text!r}")
            self.assertTrue(ev.text.startswith(expected_prefix), ev.text)
            if expected_badge == "ev_badge_battle":
                self.assertIn("pincer_arc", ev.text)


class TestDashboardPhase2Integration(unittest.TestCase):
    def test_minimal_dashboard_summary_console_vision_hud_and_in_place_i18n(self) -> None:
        from gui import LootingenApp

        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            tmp_cfg = ConfigManager(settings_path=settings_path)
            tmp_cfg.set("language", "tr", persist=True)
            tmp_cfg.set("min_total_loot", 2_000_000, persist=True)
            tmp_cfg.set("loot_target_millions", 0, persist=True)

            app = LootingenApp(cfg=tmp_cfg, lang_override="tr")
            try:
                app.update_idletasks()

                # 1) Quick Session bar and strategy summary strip are completely removed
                for removed_attr in (
                    "entry_quick_min_loot",
                    "entry_quick_target",
                    "sw_quick_wall",
                    "sw_quick_event",
                    "lbl_strategy_summary",
                    "lbl_tot_dark",
                    "_sync_quick_session_inputs",
                    "_refresh_strategy_summary",
                ):
                    self.assertFalse(hasattr(app, removed_attr), f"Old attribute still present: {removed_attr}")

                # 2) Vision HUD defaults to OFF with ZERO renders
                self.assertFalse(bool(app.vision_hud_var.get()))
                self.assertFalse(app.vision_hud.is_active)
                self.assertEqual(app.vision_hud.render_count, 0)
                self.assertFalse(bool(app.vision_hud.winfo_manager()))
                self.assertFalse(app.vision_hud.render_once())
                self.assertEqual(app.vision_hud.render_count, 0)

                # 3) Two-tier Activity Stream: Summary default + Dev Console toggle + single badge
                self.assertEqual(app._activity_mode, "summary")
                app._clear_logs()
                app._last_pattern_name = "flank_split"
                app._append_log_line("[12:09:59] [Sistem] Lootingen v2.4 hazır.")
                app._append_log_line("[12:10:00] [Dağıtım | Dragon | flank_split] 16 birlik @ (800, 400)")
                app._append_log_line("[12:10:45] [Zafer] Savaş tamamlandı! Ganimet -> Altın: 900,000 | İksir: 950,000")
                app._append_log_line("[12:11:00] [Oto Duvar] Duvar #1 yükseltildi (Altın) | Kalan: A=16.0M, İ=18.0M")
                self.assertEqual(len(app._log_history), 4)
                self.assertEqual(len(app._summary_events), 3)
                summary_txt = app.summary_textbox.get("1.0", "end")
                self.assertIn("[SİSTEM] Lootingen v2.4 hazır.", summary_txt)
                self.assertNotIn("[SİSTEM] [Sistem]", summary_txt)
                self.assertIn("[SAVAŞ] Savaş tamamlandı!", summary_txt)
                self.assertNotIn("[SAVAŞ] [Zafer]", summary_txt)
                self.assertIn("flank_split", summary_txt)
                self.assertIn("[DUVAR] Duvar #1 yükseltildi", summary_txt)
                self.assertNotIn("@ (800, 400)", summary_txt)

                app._set_activity_mode("console")
                self.assertEqual(app._activity_mode, "console")
                console_txt = app.log_textbox.get("1.0", "end")
                self.assertIn("@ (800, 400)", console_txt)
                app._set_activity_mode("summary")

                # 4) State Pipeline live update
                app.state_pipeline.set_stage(resolve_pipeline_stage("SCOUT", "Ganimet Taranıyor", is_running=True))
                self.assertEqual(app.state_pipeline.active_stage, 1)
                app.state_pipeline.set_stage(resolve_pipeline_stage("BATTLE_ACTIVE", "Savaş Devam Ediyor", is_running=True))
                self.assertEqual(app.state_pipeline.active_stage, 2)

                # 5) Vision HUD toggled ON renders RAM frame, toggled OFF stops cleanly
                dummy_rgb = np.zeros((1080, 2400, 3), dtype=np.uint8)
                app.bot.adb._last_frame = dummy_rgb
                app.vision_hud_var.set(True)
                app._on_vision_hud_toggled()
                app.update_idletasks()
                self.assertTrue(app.vision_hud.is_active)
                self.assertGreaterEqual(app.vision_hud.render_count, 1)
                self.assertTrue(bool(app.vision_hud.winfo_manager()))

                app.vision_hud_var.set(False)
                app._on_vision_hud_toggled()
                app.update_idletasks()
                self.assertFalse(app.vision_hud.is_active)
                self.assertFalse(bool(app.vision_hud.winfo_manager()))

                # 6) In-place TR <-> EN switch preserves ALL Phase 2 widget IDs
                p2_ids_before = (
                    id(app.state_pipeline),
                    id(app.lbl_hero_lph),
                    id(app.lbl_bot_status),
                    id(app.summary_textbox),
                    id(app.log_textbox),
                    id(app.vision_hud),
                )
                app.set_language("en", persist=False)
                app.update_idletasks()
                p2_ids_after = (
                    id(app.state_pipeline),
                    id(app.lbl_hero_lph),
                    id(app.lbl_bot_status),
                    id(app.summary_textbox),
                    id(app.log_textbox),
                    id(app.vision_hud),
                )
                self.assertEqual(p2_ids_before, p2_ids_after)
                self.assertEqual(app.btn_mode_summary.cget("text"), "Summary")
                self.assertEqual(app.btn_mode_console.cget("text"), "Dev Console")
                self.assertEqual(app.sw_vision_hud.cget("text"), "Vision HUD")
                self.assertIn("[BATTLE]", app.summary_textbox.get("1.0", "end"))
                self.assertIn("[WALL]", app.summary_textbox.get("1.0", "end"))

                app.set_language("tr", persist=False)
                app.update_idletasks()
                self.assertEqual(app.btn_mode_summary.cget("text"), "Özet")
                self.assertEqual(app.btn_mode_console.cget("text"), "Geliştirici Konsolu")
                self.assertEqual(app.sw_vision_hud.cget("text"), "Canlı Görüş")
            finally:
                app._on_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
