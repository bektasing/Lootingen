#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Çalışma Zamanı Paket ve Kullanıcı Veri Dizini Çözümleyicisi (runtime_paths.py)

Geliştirme ortamı ile PyInstaller donmuş (frozen) masaüstü paketleri (.exe / .app)
arasında salt-okunur paket kaynaklarını, yazılabilir kullanıcı veri dizinlerini ve
paketlenmiş `bin/` (`adb`, `scrcpy`, `scrcpy-server`) ikililerini tutarlı biçimde çözer.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence


def is_frozen() -> bool:
    """Uygulamanın PyInstaller veya benzeri donmuş paketten çalışıp çalışmadığını döndürür."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """
    Salt-okunur paketlenmiş varlıkların (veya geliştirme modunda proje kökünün) dizinini döndürür.
    PyInstaller paketinde `sys._MEIPASS`, geliştirme modunda bu dosyanın bulunduğu dizindir.
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_executable_dir() -> Path:
    """Çalıştırılabilir dosyanın bulunduğu dizini (dev modunda proje kökünü) döndürür."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_data_dir(app_name: str = "Lootingen") -> Path:
    """
    Kullanıcı ayarları, profiller, oturumlar ve loglar için yazılabilir veri dizinini döndürür.
    Geliştirme modunda mevcut davranışı %100 korumak için proje kökünü döndürür.
    """
    if not is_frozen():
        return Path(__file__).resolve().parent

    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / app_name
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / app_name
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / app_name.lower()


def get_bundled_bin_dirs() -> List[Path]:
    """
    Paketlenmiş veya yerel `bin/` aday dizinlerini öncelik sırasıyla (tekilleştirilmiş) döndürür:
    1. `get_bundle_dir() / "bin"` (donmuş pakette `sys._MEIPASS/bin`)
    2. `get_executable_dir() / "bin"` (çalıştırılabilir dosya yanındaki `bin/`)
    3. `Path(__file__).resolve().parent / "bin"` (proje içi `bin/`)
    """
    candidates = [
        get_bundle_dir() / "bin",
        get_executable_dir() / "bin",
        Path(__file__).resolve().parent / "bin",
    ]
    result: List[Path] = []
    seen: set[str] = set()
    for cand in candidates:
        key = os.path.normcase(str(cand.resolve()))
        if key not in seen:
            seen.add(key)
            result.append(cand)
    return result


def find_bundled_binary(
    names: Sequence[str],
    executable_only: bool = False,
) -> Optional[Path]:
    """
    `get_bundled_bin_dirs()` dizinlerinde verilen isimlerden ilk eşleşen dosyayı döndürür.
    `executable_only=True` ise POSIX sistemlerde çalıştırma izni (`os.X_OK`) de aranır.
    """
    search_names = (names,) if isinstance(names, str) else tuple(names)
    for bin_dir in get_bundled_bin_dirs():
        for name in search_names:
            candidate = bin_dir / name
            if not candidate.is_file():
                continue
            if executable_only and os.name != "nt" and not os.access(candidate, os.X_OK):
                continue
            return candidate
    return None
