#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Arayüz, Yerelleştirme, Log ve Analiz Doğrulama Testleri (tests/test_ui_phase1.py):
- Cmd+K komut paleti kalıntısı olmadığını doğrular
- i18n TR/EN anahtar ve placeholder eşitliği + UI dosyalarında çevrilmemiş metin/emoji taraması
- Genel Bakış / Dashboard isimlendirmesi ve başlık sarmalama doğrulaması
- bot.py, wall_upgrader.py, scrcpy_client.py, attack_patterns.py, config.py ve gui.py loglarının TR/EN üretimi
- macOS kaydırma hassasiyeti ve Analiz sayfası hedef/filtre davranışı
- Widget yok etmeden (in-place) titremesiz anlık TR ↔ EN dil geçişi
"""

import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config
import i18n
from attack_patterns import AttackPlan
from bot import LootingenBot
from config import ConfigManager
from ui import theme

UI_FILES = [ROOT_DIR / "gui.py", *sorted((ROOT_DIR / "ui").rglob("*.py"))]


class TestNoPaletteRemnantsAndNaming(unittest.TestCase):
    def test_command_palette_completely_removed(self) -> None:
        self.assertFalse((ROOT_DIR / "ui" / "command_palette.py").exists())
        forbidden = re.compile(r"(CommandPalette|command_palette|sidebar_search|Cmd\+K|Ctrl\+K|palette_placeholder)")
        for path in [ROOT_DIR / "i18n.py", *UI_FILES]:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(forbidden.search(text), f"Palette remnant found in {path.name}")

    def test_dashboard_naming(self) -> None:
        self.assertEqual(i18n.tr("tr", "nav_dashboard"), "Genel Bakış")
        self.assertEqual(i18n.tr("tr", "page_dashboard_title"), "Genel Bakış")
        self.assertEqual(i18n.tr("en", "nav_dashboard"), "Dashboard")
        self.assertEqual(i18n.tr("en", "page_dashboard_title"), "Dashboard")
        for lang in ("tr", "en"):
            for k, v in i18n.TRANSLATIONS[lang].items():
                self.assertNotIn("Komuta", v, f"Old name 'Komuta' in {lang}.{k}")
                self.assertNotIn("Command Center", v, f"Old name 'Command Center' in {lang}.{k}")


class TestI18nCoverage(unittest.TestCase):
    def test_tr_en_key_parity(self) -> None:
        tr_keys = set(i18n.TRANSLATIONS["tr"].keys())
        en_keys = set(i18n.TRANSLATIONS["en"].keys())
        self.assertEqual(tr_keys - en_keys, set(), "Keys missing in EN")
        self.assertEqual(en_keys - tr_keys, set(), "Extra keys in EN missing in TR")

    def test_placeholder_parity(self) -> None:
        ph_re = re.compile(r"\{([a-zA-Z0-9_]+)\}")
        for key in i18n.TRANSLATIONS["tr"]:
            tr_ph = set(ph_re.findall(i18n.TRANSLATIONS["tr"][key]))
            en_ph = set(ph_re.findall(i18n.TRANSLATIONS["en"][key]))
            self.assertEqual(tr_ph, en_ph, f"Placeholder mismatch for key '{key}'")

    def test_all_ui_and_motor_translation_keys_exist(self) -> None:
        tr_keys = set(i18n.TRANSLATIONS["tr"].keys())
        files_to_check = [*UI_FILES, ROOT_DIR / "bot.py", ROOT_DIR / "wall_upgrader.py", ROOT_DIR / "scrcpy_client.py"]
        for path in files_to_check:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                if isinstance(fn, ast.Attribute) and fn.attr == "_t" and node.args:
                    if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        self.assertIn(node.args[0].value, tr_keys, f"{path.name}:{node.lineno}")
                elif isinstance(fn, ast.Name) and fn.id == "tr" and len(node.args) >= 2:
                    if isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                        self.assertIn(node.args[1].value, tr_keys, f"{path.name}:{node.lineno}")

    def test_no_hardcoded_turkish_strings_in_ui(self) -> None:
        tr_char_re = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
        tr_word_re = re.compile(
            r"\b(Durduruldu|Savaş|Akıllı|Düşük|Doğal|Verimli|Duvar|Hedef|Kaydır|Temizle|Sıfırla|"
            r"Ayarlar|Başlat|Duraklat|Durdur|Genel Bakış|Analiz|Strateji|Sistem|Ordu|Ganimet|İksir|Altın)\b"
        )
        for path in UI_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            doc_ids = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if (
                        node.body
                        and isinstance(node.body[0], ast.Expr)
                        and isinstance(node.body[0].value, ast.Constant)
                        and isinstance(node.body[0].value.value, str)
                    ):
                        doc_ids.add(id(node.body[0].value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
                    self.assertIsNone(
                        tr_char_re.search(node.value),
                        f"Hardcoded Turkish char in {path.name}:{node.lineno}: {node.value!r}",
                    )
                    self.assertIsNone(
                        tr_word_re.search(node.value),
                        f"Hardcoded Turkish UI word in {path.name}:{node.lineno}: {node.value!r}",
                    )

    def test_no_scattered_emojis_in_ui_or_i18n(self) -> None:
        emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u2604\u2606-\u26FF\u2700-\u2712\u2714-\u27BF]")
        for path in [ROOT_DIR / "i18n.py", *UI_FILES]:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(emoji_re.search(text), f"Stray emoji found in {path.name}")

    def test_no_legacy_loot_abbreviations_or_specific_event_troop_names(self) -> None:
        forbidden = re.compile(r"(A\+İ|G\+E|Buz Yetisi|Ice Yeti|x30)")
        for path in [ROOT_DIR / "i18n.py", *UI_FILES]:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(forbidden.search(text), f"Legacy label remnant found in {path.name}")
        self.assertEqual(i18n.tr("tr", "cfg_event_troop_switch"), "Etkinlik Askeri Kullan")
        self.assertEqual(i18n.tr("en", "cfg_event_troop_switch"), "Use Event Troop")


class TestBilingualOperationalLogs(unittest.TestCase):
    def test_bot_wall_config_pattern_logs_in_tr_and_en(self) -> None:
        tr_chars = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            captured = []
            bot = LootingenBot(cfg=cfg, on_log=captured.append)

            # English mode
            cfg.set("language", "en", persist=False)
            cfg.set("auto_wall_upgrade", False, persist=False)
            captured.clear()
            bot.reset_session_stats()
            bot.wall_upgrader.check_and_upgrade_walls(initial_frame=None)
            passed, reason_ok = cfg.check_loot_threshold(1_500_000, 1_500_000, 10_000)
            _, reason_low = cfg.check_loot_threshold(100_000, 100_000, 0)
            plan_en = AttackPlan(
                pattern="sweep_ltr",
                hero_slots=("hero_1", "hero_2"),
                spell_direction="ltr",
                siege_timing="early",
                randomized=True,
            ).format_log_line(lang="en")
            scrcpy_en = i18n.tr("en", "scrcpy_log_version_detected", detected="3.1")
            gui_init_en = i18n.tr("en", "init_log_v2_msg", version=config.APP_VERSION_LABEL)

            self.assertTrue(passed)
            self.assertIn("Total Loot:", reason_ok)
            self.assertIn("Insufficient Total Loot", reason_low)
            self.assertIn("Spell:", plan_en)
            self.assertIn("Heroes:", plan_en)
            self.assertIn("Server version detected", scrcpy_en)
            self.assertIn("[System]", gui_init_en)
            self.assertTrue(any("[Stats]" in m for m in captured))
            self.assertTrue(any("[Wall]" in m and "disabled" in m for m in captured))
            for line in [*captured, reason_ok, reason_low, plan_en, scrcpy_en, gui_init_en]:
                self.assertIsNone(tr_chars.search(line), f"Turkish char leaked in EN log: {line!r}")

            # Turkish mode
            cfg.set("language", "tr", persist=False)
            captured.clear()
            bot.reset_session_stats()
            bot.wall_upgrader.check_and_upgrade_walls(initial_frame=None)
            _, reason_tr = cfg.check_loot_threshold(1_500_000, 1_500_000, 10_000)
            plan_tr = AttackPlan(
                pattern="sweep_ltr",
                hero_slots=("hero_1", "hero_2"),
                spell_direction="ltr",
                siege_timing="early",
                randomized=True,
            ).format_log_line(lang="tr")
            self.assertIn("Toplam Ganimet:", reason_tr)
            self.assertIn("Büyü:", plan_tr)
            self.assertTrue(any("[İstatistik]" in m for m in captured))
            self.assertTrue(any("[Duvar]" in m and "kapalı" in m for m in captured))

    def test_log_tag_classification_both_languages(self) -> None:
        from gui import _classify_log_tag

        pairs = [
            ("[Pattern] sweep_ltr | Büyü: ltr", "[Pattern] sweep_ltr | Spell: ltr", "pattern"),
            ("[Oto Duvar] Duvar #1 yükseltildi", "[Auto Wall] Wall #1 upgraded", "wall"),
            ("[Zafer] Savaş tamamlandı!", "[Victory] Battle complete!", "success"),
            ("[Erken Çıkış] Sabit üst süre tetiklendi", "[Early Exit] Hard timeout triggered", "warning"),
            ("[Uyarı] ADB bağlantısı yok", "[Warning] No physical ADB device found!", "warning"),
        ]
        for tr_line, en_line, expected in pairs:
            self.assertEqual(_classify_log_tag(tr_line), expected)
            self.assertEqual(_classify_log_tag(en_line), expected)


class TestThemeVersionAndScroll(unittest.TestCase):
    def test_single_app_version_and_tokens(self) -> None:
        self.assertEqual(config.APP_VERSION_LABEL, f"v{config.APP_VERSION}")
        self.assertEqual(theme.BG, "#0C0C0D")
        self.assertEqual(theme.SURFACE, "#141416")
        self.assertEqual(theme.SURFACE_ELEVATED, "#1B1B1E")
        self.assertEqual(theme.SURFACE_HOVER, "#232327")
        self.assertEqual(theme.BORDER, "#27272A")
        self.assertEqual(theme.TEXT_PRIMARY, "#F4F4F5")
        self.assertEqual(theme.TEXT_SECONDARY, "#A1A1AA")
        self.assertEqual(theme.TEXT_MUTED, "#71717A")
        self.assertEqual(theme.ACCENT, "#F4F4F5")
        self.assertEqual(theme.ACCENT_HOVER, "#E4E4E7")
        self.assertEqual(theme.TEXT_ON_ACCENT, "#09090B")
        self.assertEqual(theme.SWITCH_ACTIVE, "#E4E4E7")
        self.assertEqual(theme.SWITCH_OFF, "#27272A")

    def test_macos_scroll_sensitivity_is_controlled(self) -> None:
        from gui import LootingenApp

        self.assertEqual(LootingenApp._compute_scroll_units(1, platform="darwin"), -1)
        self.assertEqual(LootingenApp._compute_scroll_units(-1, platform="darwin"), 1)
        self.assertEqual(LootingenApp._compute_scroll_units(2, platform="darwin"), -1)
        self.assertEqual(abs(LootingenApp._compute_scroll_units(12, platform="darwin")), 2)

    def test_frame_coalesced_16ms_scroll(self) -> None:
        import tkinter as tk
        from types import SimpleNamespace
        from ui.scroll import FRAME_INTERVAL_MS, ScrollRouter

        self.assertEqual(FRAME_INTERVAL_MS, 16)

        class DummyApp:
            def __init__(self) -> None:
                self.scheduled = []
                self._scrollable_canvas_map = {}

            def after(self, ms, fn):
                self.scheduled.append((ms, fn))
                return f"timer_{len(self.scheduled)}"

            def after_cancel(self, _tid):
                pass

        class DummyCanvas(tk.Canvas):
            def __init__(self) -> None:
                self.lo = 0.2
                self.hi = 0.6
                self.moveto_calls = []

            def winfo_exists(self):
                return True

            def winfo_ismapped(self):
                return True

            def winfo_height(self):
                return 400

            def cget(self, key):
                if key == "scrollregion":
                    return "0 0 800 1000"
                return ""

            def bbox(self, _tag):
                return (0, 0, 800, 1000)

            def yview(self):
                return (self.lo, self.hi)

            def yview_moveto(self, frac):
                self.moveto_calls.append(frac)
                span = self.hi - self.lo
                self.lo = frac
                self.hi = frac + span

        app = DummyApp()
        router = ScrollRouter(app)
        canvas = DummyCanvas()
        router.find_scrollable_target = lambda _w, units=0: canvas  # type: ignore[method-assign]
        router.resolve_pointer_widget = lambda _e: canvas  # type: ignore[method-assign]

        # Multiple touchpad events in <16ms should coalesce into ONE scheduled 16ms timer and 0 immediate moveto calls
        for _ in range(4):
            res = router.on_global_touchpad_scroll(SimpleNamespace(delta=(-10 & 0xFFFF), widget=canvas))
            self.assertEqual(res, "break")

        self.assertEqual(len(app.scheduled), 1)
        self.assertEqual(app.scheduled[0][0], 16)
        self.assertEqual(len(canvas.moveto_calls), 0)

        # Flushing applies coalesced scroll via yview_moveto
        router.flush_pending()
        self.assertEqual(len(canvas.moveto_calls), 1)
        self.assertGreater(canvas.lo, 0.2)


class TestInPlaceLanguageAndAnalytics(unittest.TestCase):
    def test_in_place_language_switch_and_analytics_features(self) -> None:
        from gui import LootingenApp, PAGE_KEYS

        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = ConfigManager(settings_path=Path(tmp) / "settings.json")
            tmp_cfg.set("language", "tr", persist=False)
            tmp_cfg.set("loot_target_millions", 0, persist=False)

            app = LootingenApp(cfg=tmp_cfg, lang_override="tr")
            try:
                app.update_idletasks()
                self.assertIn(config.APP_VERSION_LABEL, app.title())
                self.assertEqual(app.sidebar.nav_buttons["dashboard"].cget("text"), "Genel Bakış")
                self.assertEqual(app.lbl_dashboard_title.cget("text"), "Genel Bakış")
                self.assertEqual(app.lbl_dashboard_sub.cget("anchor"), "w")
                self.assertEqual(app.lbl_dashboard_sub.cget("justify"), "left")

                # Snapshot widget identities BEFORE language switch (must NOT be destroyed/rebuilt!)
                ids_before = (
                    id(app.sidebar),
                    id(app.lbl_dashboard_title),
                    id(app.lbl_dashboard_sub),
                    id(app.battles_tree),
                    id(app.target_progress_card),
                    id(app.entry_loot_target),
                    id(app.entry_an_filter),
                )

                # Switch across all 4 pages
                for page_key in PAGE_KEYS:
                    app.switch_page(page_key)
                    app.update_idletasks()
                    self.assertEqual(app._active_page, page_key)

                # Target card stays visible (compact) even when target == 0
                app.switch_page("analytics")
                app.update_idletasks()
                self.assertTrue(bool(app.target_progress_card.winfo_manager()))
                self.assertEqual(app.lbl_target_badge.cget("text"), i18n.tr("tr", "an_target_off_badge"))

                # Set target > 0 and verify progress bar activates
                tmp_cfg.set("loot_target_millions", 500, persist=False)
                app.refresh_analytics_view(force=True)
                app.update_idletasks()
                self.assertTrue(bool(app.target_progress_bar.winfo_manager()))

                # Switch language live to EN (must be IN-PLACE!)
                app.set_language("en", persist=False)
                app.update_idletasks()
                ids_after_en = (
                    id(app.sidebar),
                    id(app.lbl_dashboard_title),
                    id(app.lbl_dashboard_sub),
                    id(app.battles_tree),
                    id(app.target_progress_card),
                    id(app.entry_loot_target),
                    id(app.entry_an_filter),
                )
                self.assertEqual(ids_before, ids_after_en, "Widgets were destroyed instead of updated in-place!")
                self.assertEqual(app.lang, "en")
                self.assertEqual(app.sidebar.nav_buttons["dashboard"].cget("text"), "Dashboard")
                self.assertEqual(app.lbl_dashboard_title.cget("text"), "Dashboard")
                self.assertEqual(app.sidebar.nav_buttons["strategy"].cget("text"), "Strategy")
                self.assertEqual(app.sidebar.nav_buttons["system"].cget("text"), "System")
                self.assertEqual(app.battles_tree.heading("exit", "text"), "Exit")
                self.assertEqual(app.an_exit_filter_menu.get(), "All Exits")
                self.assertTrue(any("Language switched" in msg for msg in app.toasts.history))

                # Switch back live to TR (still IN-PLACE!)
                app.set_language("tr", persist=False)
                app.update_idletasks()
                self.assertEqual(id(app.sidebar), ids_before[0])
                self.assertEqual(app.sidebar.nav_buttons["dashboard"].cget("text"), "Genel Bakış")
                self.assertEqual(app.lbl_dashboard_title.cget("text"), "Genel Bakış")
                self.assertEqual(app.battles_tree.heading("exit", "text"), "Çıkış")
                self.assertEqual(app.an_exit_filter_menu.get(), "Tüm Çıkışlar")
            finally:
                app._on_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
