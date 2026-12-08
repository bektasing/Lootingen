#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen — Çalışma Zamanı Yolları ve Temiz Başlangıç Testleri (tests/test_runtime_paths.py)
- Geliştirme ve PyInstaller donmuş (frozen) modda `runtime_paths` davranışı
- Windows / macOS / Linux kullanıcı veri dizini çözümlemeleri
- Paketlenmiş `bin/` (`adb`, `scrcpy-server`) ikili bulma ve yokluk durumu
- `settings.json` / `profiles.json` yokken temiz ilk başlatma
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import runtime_paths
from config import DEFAULT_SETTINGS, ConfigManager
from ui.profiles import ProfileManager


class TestRuntimePaths(unittest.TestCase):
    def test_get_data_dir_dev_mode_returns_project_root(self) -> None:
        with patch.object(sys, "frozen", False, create=True):
            self.assertFalse(runtime_paths.is_frozen())
            self.assertEqual(runtime_paths.get_data_dir(), ROOT)
            self.assertEqual(runtime_paths.get_bundle_dir(), ROOT)

    def test_get_data_dir_frozen_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_app_data = Path(tmp) / "LocalAppData"
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", "win32"),
                patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}, clear=False),
            ):
                self.assertTrue(runtime_paths.is_frozen())
                self.assertEqual(runtime_paths.get_data_dir(), local_app_data / "Lootingen")

    def test_get_data_dir_frozen_macos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", "darwin"),
                patch.object(Path, "home", return_value=fake_home),
            ):
                self.assertEqual(
                    runtime_paths.get_data_dir(),
                    fake_home / "Library" / "Application Support" / "Lootingen",
                )

    def test_get_data_dir_frozen_linux_xdg_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            xdg_dir = Path(tmp) / "xdg_data"

            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", "linux"),
                patch.object(Path, "home", return_value=fake_home),
                patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg_dir)}, clear=False),
            ):
                self.assertEqual(runtime_paths.get_data_dir(), xdg_dir / "lootingen")

            env_without_xdg = dict(os.environ)
            env_without_xdg.pop("XDG_DATA_HOME", None)
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "platform", "linux"),
                patch.object(Path, "home", return_value=fake_home),
                patch.dict(os.environ, env_without_xdg, clear=True),
            ):
                self.assertEqual(
                    runtime_paths.get_data_dir(),
                    fake_home / ".local" / "share" / "lootingen",
                )

    def test_find_bundled_binary_in_meipass_and_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "_meipass"
            bin_dir = meipass / "bin"
            bin_dir.mkdir(parents=True)

            fake_adb = bin_dir / "adb"
            fake_adb.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_adb.chmod(0o755)

            fake_scrcpy_server = bin_dir / "scrcpy-server"
            fake_scrcpy_server.write_bytes(b"scrcpy-server-stub")

            fake_exe = tmp_path / "dist" / "Lootingen"
            fake_module_file = tmp_path / "isolated_root" / "runtime_paths.py"

            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", str(meipass), create=True),
                patch.object(sys, "executable", str(fake_exe)),
                patch.object(runtime_paths, "__file__", str(fake_module_file)),
            ):
                self.assertEqual(runtime_paths.find_bundled_binary(("adb",)), fake_adb)
                self.assertEqual(
                    runtime_paths.find_bundled_binary(("adb.exe", "adb"), executable_only=True),
                    fake_adb,
                )
                self.assertEqual(
                    runtime_paths.find_bundled_binary(("scrcpy-server",)),
                    fake_scrcpy_server,
                )
                self.assertIsNone(runtime_paths.find_bundled_binary(("missing-tool",)))

            # When fake binaries are removed from _MEIPASS/bin/, find_bundled_binary returns None
            fake_adb.unlink()
            fake_scrcpy_server.unlink()
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", str(meipass), create=True),
                patch.object(sys, "executable", str(fake_exe)),
                patch.object(runtime_paths, "__file__", str(fake_module_file)),
            ):
                self.assertIsNone(runtime_paths.find_bundled_binary(("adb",)))
                self.assertIsNone(runtime_paths.find_bundled_binary(("scrcpy-server",)))


class TestCleanStartupConfigAndProfiles(unittest.TestCase):
    def test_clean_startup_without_settings_or_profiles_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            settings_path = tmp_dir / "settings.json"
            profiles_path = tmp_dir / "profiles.json"
            self.assertFalse(settings_path.exists())
            self.assertFalse(profiles_path.exists())

            cfg = ConfigManager(settings_path=settings_path)
            pm = ProfileManager(profiles_path=profiles_path, cfg=cfg)

            self.assertTrue(settings_path.is_file())
            self.assertTrue(profiles_path.is_file())
            for key, default_val in DEFAULT_SETTINGS.items():
                self.assertEqual(cfg.get(key), default_val)

            profiles = pm.list_profiles()
            self.assertEqual(len(profiles), 1)
            self.assertEqual(profiles[0].id, "default")
            self.assertEqual(pm.get_active_profile_id(), "default")


if __name__ == "__main__":
    unittest.main()
