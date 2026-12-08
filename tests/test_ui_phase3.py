#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 — Faz 3 (Auto-Save Strateji, Kullanıcı Tanımlı Profiller,
Genişletilmiş Analiz Metrikleri ve Sistem Sağlık Merkezi) Doğrulama Testleri
"""

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import ConfigManager, DEFAULT_SETTINGS, SCREEN_HEIGHT, SCREEN_WIDTH, SessionManager
from i18n import LANGUAGE_LABELS
from stats_store import BattleHistoryStore
from ui.pages import AnalyticsPage, DashboardPage, StrategyPage, SystemPage
from ui.profiles import (
    ProfileManager,
    format_loot_millions,
    parse_millions_to_loot,
)


class TestProfilesModule(unittest.TestCase):
    def test_millions_format_and_parse(self) -> None:
        self.assertEqual(format_loot_millions(2_000_000), "2.0")
        self.assertEqual(format_loot_millions(1_800_000), "1.8")
        self.assertEqual(format_loot_millions(1_850_000), "1.85")
        self.assertEqual(format_loot_millions(0), "0.0")

        self.assertEqual(parse_millions_to_loot("2.0"), 2_000_000)
        self.assertEqual(parse_millions_to_loot("2,2"), 2_200_000)
        self.assertEqual(parse_millions_to_loot("1.8 M"), 1_800_000)
        self.assertEqual(parse_millions_to_loot("2.5m"), 2_500_000)
        self.assertEqual(parse_millions_to_loot("0"), 0)

        for bad in ("", "   ", "abc", "-1.5", "55", "1.2.3"):
            self.assertIsNone(parse_millions_to_loot(bad), f"Expected None for {bad!r}")

    def test_user_profile_manager_crud_and_dirty_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            profiles_path = Path(tmp) / "profiles.json"
            cfg = ConfigManager(settings_path=settings_path)
            pm = ProfileManager(profiles_path=profiles_path, cfg=cfg, lang="tr")

            # Initial load creates exactly 1 editable/deletable starter profile
            profs = pm.list_profiles()
            self.assertEqual(len(profs), 1)
            self.assertEqual(profs[0].id, "default")
            self.assertEqual(profs[0].name, "Varsayılan")
            self.assertEqual(pm.get_active_profile_id(), "default")
            self.assertFalse(pm.is_dirty("default", cfg))
            self.assertTrue(profiles_path.exists())

            # Create new user profile with custom settings
            cfg.set("min_total_loot", 2_500_000, persist=True)
            cfg.set("early_exit_sec", 75, persist=True)
            night = pm.create_profile("Gece Tarama", cfg)
            self.assertEqual(night.name, "Gece Tarama")
            self.assertEqual(pm.get_active_profile_id(), night.id)
            self.assertFalse(pm.is_dirty(night.id, cfg))
            self.assertEqual(len(pm.list_profiles()), 2)

            # Mutating tracked settings marks active profile dirty
            cfg.set("early_exit_sec", 90, persist=True)
            self.assertTrue(pm.is_dirty(night.id, cfg))

            # Updating saves new settings and clears dirty flag
            pm.update_profile(night.id, cfg)
            self.assertFalse(pm.is_dirty(night.id, cfg))

            # Reloading from disk preserves all profiles and active selection
            pm_reloaded = ProfileManager(profiles_path=profiles_path, cfg=cfg, lang="tr")
            self.assertEqual([p.name for p in pm_reloaded.list_profiles()], ["Varsayılan", "Gece Tarama"])
            self.assertEqual(pm_reloaded.get_active_profile_id(), night.id)

            # Applying starter profile restores original settings
            pm_reloaded.apply_profile("default", cfg, persist=True)
            self.assertEqual(cfg.get_min_total_loot(), int(DEFAULT_SETTINGS["min_total_loot"]))

            # User can delete both custom and starter profiles
            self.assertTrue(pm_reloaded.delete_profile(night.id))
            self.assertEqual(len(pm_reloaded.list_profiles()), 1)
            self.assertTrue(pm_reloaded.delete_profile("default"))
            self.assertEqual(len(pm_reloaded.list_profiles()), 0)
            self.assertEqual(pm_reloaded.get_active_profile_id(), "")


class TestPhase3Integration(unittest.TestCase):
    def test_autosave_user_profiles_analytics_system_health_and_inplace_i18n(self) -> None:
        from gui import LootingenApp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            settings_path = tmp_dir / "settings.json"
            tmp_cfg = ConfigManager(settings_path=settings_path)
            tmp_cfg.set("language", "tr", persist=True)
            tmp_cfg.set("min_total_loot", 2_000_000, persist=True)

            tmp_sessions = SessionManager(sessions_path=tmp_dir / "sessions.json")
            tmp_store = BattleHistoryStore(
                history_path=tmp_dir / "battle_history.jsonl",
                wall_history_path=tmp_dir / "wall_history.jsonl",
            )

            app = LootingenApp(
                cfg=tmp_cfg,
                sessions=tmp_sessions,
                battle_store=tmp_store,
                lang_override="tr",
            )
            try:
                app.update_idletasks()

                # 1) Manual Save Settings button & handler are completely removed
                self.assertFalse(hasattr(app, "btn_save_settings"))
                self.assertFalse(hasattr(app, "_on_save_settings_clicked"))

                # 2) Millions-based Min Loot entry & invalid input revert + warning toast
                self.assertEqual(app.entry_min_total_loot.get(), "2.0")
                app._set_entry_text(app.entry_min_total_loot, "2.4")
                app._on_min_loot_committed()
                self.assertEqual(tmp_cfg.get_min_total_loot(), 2_400_000)
                persisted = json.loads(settings_path.read_text(encoding="utf-8"))
                self.assertEqual(persisted["min_total_loot"], 2_400_000)

                # Invalid inputs revert cleanly without corrupting config
                app._set_entry_text(app.entry_min_total_loot, "abc")
                app._on_min_loot_committed()
                self.assertEqual(app.entry_min_total_loot.get(), "2.4")
                self.assertEqual(tmp_cfg.get_min_total_loot(), 2_400_000)

                app._set_entry_text(app.entry_early_exit_sec, "999")
                app._on_early_exit_sec_committed()
                self.assertEqual(int(app.entry_early_exit_sec.get()), tmp_cfg.get_early_exit_sec())

                app._set_entry_text(app.entry_wall_thresh, "-5")
                app._on_wall_thresh_committed()
                self.assertEqual(app.entry_wall_thresh.get(), str(tmp_cfg.get_wall_threshold_millions()))

                app._set_entry_text(app.entry_max_walls_batch, "xyz")
                app._on_wall_batch_committed()
                self.assertEqual(int(app.entry_max_walls_batch.get()), tmp_cfg.get_max_walls_per_batch())

                # Dropdown auto-save
                app._on_early_exit_mode_changed(app._early_exit_key_to_label["immediate"])
                self.assertEqual(tmp_cfg.get_early_exit_star_mode(), "immediate")
                app._on_wall_pref_changed(app._wall_pref_key_to_label["gold"])
                self.assertEqual(tmp_cfg.get("wall_resource_pref"), "gold")

                # 3) User Profile Bar CRUD: dirty detection, create, update, delete
                self.assertEqual(len(app.profiles.list_profiles()), 1)
                self.assertEqual(app.btn_profile_update.cget("state"), "normal")

                self.assertTrue(app.strategy_page.create_profile_by_name("Hızlı"))
                self.assertEqual(len(app.profiles.list_profiles()), 2)
                self.assertEqual(app.profile_selector.get(), "Hızlı")
                self.assertEqual(app.btn_profile_update.cget("state"), "disabled")

                # Changing a tracked setting enables Update button and shows modified marker
                app._set_entry_text(app.entry_early_exit_sec, "72")
                app._on_early_exit_sec_committed()
                self.assertEqual(app.btn_profile_update.cget("state"), "normal")
                self.assertIn("Değiştirildi", app.lbl_active_profile.cget("text"))

                # Update clears dirty state
                self.assertTrue(app.strategy_page.update_active_profile())
                self.assertEqual(app.btn_profile_update.cget("state"), "disabled")
                self.assertEqual(app.lbl_active_profile.cget("text"), "")

                # Delete removes active profile cleanly
                self.assertTrue(app.strategy_page.delete_active_profile(confirm=False))
                self.assertEqual(len(app.profiles.list_profiles()), 1)
                self.assertEqual(app.profile_selector.get(), "Varsayılan")

                # 4) Analytics simplified 4-KPI layout, runtime, unified hourly rate & graceful '-' fallback
                app.switch_page("analytics")
                for removed_an_attr in (
                    "lbl_an_gold_total",
                    "lbl_an_elixir_total",
                    "lbl_an_dark_total",
                    "lbl_an_wall_sub",
                ):
                    self.assertFalse(hasattr(app, removed_an_attr), f"Old Analytics attr present: {removed_an_attr}")

                tmp_store.record_battle(
                    pattern="sweep_ltr",
                    gold=1_200_000,
                    elixir=1_100_000,
                    dark_elixir=12_000,
                    bonus_gold=200_000,
                    bonus_elixir=200_000,
                    duration_sec=50.0,
                    exit_reason="smart_exit",
                    session_lph=80_000_000,
                    persist=False,
                )
                tmp_store.record_battle(
                    pattern="pincer_arc",
                    gold=900_000,
                    elixir=800_000,
                    dark_elixir=8_000,
                    duration_sec=70.0,
                    exit_reason="natural",
                    session_lph=75_000_000,
                    persist=False,
                )
                app.refresh_analytics_view(force=True)
                app.update_idletasks()
                self.assertEqual(app.lbl_an_total_loot.cget("text"), "4.40M")
                self.assertIn("/saat", app.lbl_an_loot_rate.cget("text"))
                # Unified hourly rate: top KPI card rate MUST exactly match chart header rate
                self.assertEqual(app.lbl_an_loot_rate.cget("text"), app.lbl_chart_latest.cget("text"))
                self.assertIn("2.70M", app.lbl_an_best_loot.cget("text"))
                self.assertNotEqual(app.lbl_an_runtime_val.cget("text"), "—")
                self.assertIn("60sn", app.lbl_an_avg_dur.cget("text"))
                self.assertIn("2 Savaş", app.lbl_an_battles_val.cget("text"))
                self.assertIn("Pas: —", app.lbl_an_search_sub.cget("text"))
                self.assertIn("Doğal %50", app.lbl_an_exit_sub.cget("text"))

                # When live skip & uptime data exist in session scope, runtime, rate & search update consistently
                app.bot.stats["skipped_villages"] = 8
                app.bot.stats["start_time"] = 1.0
                app.bot.get_live_metrics = lambda: {  # type: ignore[method-assign]
                    "uptime_seconds": 360.0,
                    "uptime_text": "00:06:00",
                    "loot_per_hour": 60_000_000,
                    "capture_engine": "adb",
                }
                app.analytics_page.set_analytics_scope(session_only=True)
                app.update_idletasks()
                self.assertEqual(app.lbl_an_runtime_val.cget("text"), "06dk 00sn")
                self.assertEqual(app.lbl_an_loot_rate.cget("text"), app.lbl_chart_latest.cget("text"))
                self.assertIn("Pas: 8", app.lbl_an_search_sub.cget("text"))
                self.assertIn("sn/köy", app.lbl_an_search_sub.cget("text"))

                # 5) System Page: Device Health, Conditional Checklist, Resolution, Calibration Badges
                app.switch_page("system")
                app.update_idletasks()

                app._apply_stats_to_widgets(
                    {
                        "adb_connected": False,
                        "adb_status_text": "Bağlı Değil",
                        "adb_serial": "",
                        "simulation_mode": False,
                    }
                )
                self.assertTrue(bool(app.sys_checklist_box.winfo_manager()))
                self.assertEqual(app.lbl_sys_serial.cget("text"), "-")
                self.assertIn("2400×1080", app.lbl_sys_res.cget("text"))

                app._apply_stats_to_widgets(
                    {
                        "adb_connected": True,
                        "adb_status_text": "Bağlı (ABC12345)",
                        "adb_serial": "ABC12345",
                        "simulation_mode": False,
                    }
                )
                app._device_resolution = (SCREEN_WIDTH, SCREEN_HEIGHT)
                app._render_device_resolution()
                self.assertFalse(bool(app.sys_checklist_box.winfo_manager()))
                self.assertEqual(app.lbl_sys_serial.cget("text"), "ABC12345")
                self.assertIn("2400×1080", app.lbl_sys_res.cget("text"))

                app._device_resolution = (1920, 1080)
                app._render_device_resolution()
                self.assertIn("1920×1080", app.lbl_sys_res.cget("text"))

                self.assertTrue(bool(app.lbl_cal_empty.winfo_manager()))
                app._apply_calibration_report(
                    {
                        "state_accuracy": "11/11 (100.0%)",
                        "enemy_loot_accuracy": "18/18 (100.0%)",
                        "own_resources_accuracy": "12/12 (100.0%)",
                    },
                    timestamp="14:32:05",
                )
                self.assertFalse(bool(app.lbl_cal_empty.winfo_manager()))
                self.assertEqual(
                    app._cal_badge_values["state_accuracy"].cget("text"),
                    "11/11 (100.0%)",
                )
                self.assertIn("14:32:05", app.lbl_cal_time.cget("text"))

                # 6) Live TR -> EN in-place language switch preserves all Phase 3 widget identities
                ids_before = (
                    id(app.profile_selector),
                    id(app.btn_profile_new),
                    id(app.btn_profile_update),
                    id(app.btn_profile_delete),
                    id(app.sys_checklist_box),
                    id(app.cal_badges_container),
                    id(app.btn_reset_defaults),
                    id(app.entry_min_total_loot),
                )
                app._on_language_changed(LANGUAGE_LABELS["en"])
                app.update_idletasks()
                ids_after = (
                    id(app.profile_selector),
                    id(app.btn_profile_new),
                    id(app.btn_profile_update),
                    id(app.btn_profile_delete),
                    id(app.sys_checklist_box),
                    id(app.cal_badges_container),
                    id(app.btn_reset_defaults),
                    id(app.entry_min_total_loot),
                )
                self.assertEqual(ids_before, ids_after)
                self.assertEqual(app.btn_profile_new.cget("text"), "+ New")
                self.assertIn("Reset", app.btn_reset_defaults.cget("text"))
                self.assertIn("14:32:05", app.lbl_cal_time.cget("text"))
                self.assertIn("/hr", app.lbl_an_loot_rate.cget("text"))
                self.assertEqual(app.lbl_an_loot_rate.cget("text"), app.lbl_chart_latest.cget("text"))
                self.assertEqual(app.lbl_an_runtime_val.cget("text"), "06m 00s")

                # 7) Reset Defaults restores DEFAULT_SETTINGS while keeping active language ('en')
                app.reset_settings_to_defaults()
                self.assertEqual(app.lang, "en")
                self.assertEqual(tmp_cfg.get_language(), "en")
                self.assertEqual(
                    tmp_cfg.get_min_total_loot(),
                    int(DEFAULT_SETTINGS["min_total_loot"]),
                )
                self.assertEqual(
                    app.entry_min_total_loot.get(),
                    format_loot_millions(int(DEFAULT_SETTINGS["min_total_loot"])),
                )

                # 8) Modular ui/pages controller wiring
                self.assertIsInstance(app.dashboard_page, DashboardPage)
                self.assertIsInstance(app.analytics_page, AnalyticsPage)
                self.assertIsInstance(app.strategy_page, StrategyPage)
                self.assertIsInstance(app.system_page, SystemPage)
            finally:
                app._on_close()


class TestModularUiPages(unittest.TestCase):
    def test_gui_shell_is_thin_and_page_modules_have_no_circular_gui_imports(self) -> None:
        gui_lines = (ROOT / "gui.py").read_text(encoding="utf-8").splitlines()
        self.assertLess(len(gui_lines), 1000, f"gui.py too large: {len(gui_lines)} lines")

        for mod_name in ("dashboard", "analytics", "strategy", "system"):
            path = ROOT / "ui" / "pages" / f"{mod_name}.py"
            self.assertTrue(path.exists(), f"Missing {path}")
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotEqual(alias.name, "gui")
                        self.assertFalse(alias.name.startswith("gui."))
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotEqual(node.module, "gui")


if __name__ == "__main__":
    unittest.main()
