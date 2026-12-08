# -*- coding: utf-8 -*-
"""
Lootingen - Kullanıcı Tanımlı Strateji Profili Yöneticisi (ui/profiles.py)

Kullanıcının kendi strateji profillerini oluşturabildiği, isimlendirebildiği,
güncelleyebildiği ve silebildiği kalıcı JSON profil yöneticisi (`profiles.json`)
ile milyon bazlı ganimet eşiği biçimlendirici/ayrıştırıcı yardımcıları.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import DATA_DIR, DEFAULT_SETTINGS, ConfigManager
from i18n import tr

PROFILES_FILE = DATA_DIR / "profiles.json"

TRACKED_PROFILE_KEYS: Tuple[str, ...] = (
    "min_total_loot",
    "army_type",
    "use_event_troop",
    "randomize_attack_pattern",
    "smart_early_exit",
    "early_exit_sec",
    "early_exit_star_mode",
    "auto_wall_upgrade",
    "wall_upgrade_threshold_millions",
    "max_walls_per_batch",
    "wall_resource_pref",
)


def _normalize_threshold_m(val: Any) -> float:
    try:
        return round(float(val), 2)
    except (TypeError, ValueError):
        return 20.0


def _sanitize_settings(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "min_total_loot": max(0, int(raw.get("min_total_loot", DEFAULT_SETTINGS["min_total_loot"]))),
        "army_type": str(raw.get("army_type", DEFAULT_SETTINGS["army_type"]) or "dragon"),
        "use_event_troop": bool(raw.get("use_event_troop", DEFAULT_SETTINGS["use_event_troop"])),
        "randomize_attack_pattern": bool(
            raw.get("randomize_attack_pattern", DEFAULT_SETTINGS["randomize_attack_pattern"])
        ),
        "smart_early_exit": bool(raw.get("smart_early_exit", DEFAULT_SETTINGS["smart_early_exit"])),
        "early_exit_sec": max(0, min(180, int(raw.get("early_exit_sec", DEFAULT_SETTINGS["early_exit_sec"])))),
        "early_exit_star_mode": str(
            raw.get("early_exit_star_mode", DEFAULT_SETTINGS["early_exit_star_mode"]) or "wait_one_star"
        ),
        "auto_wall_upgrade": bool(raw.get("auto_wall_upgrade", DEFAULT_SETTINGS["auto_wall_upgrade"])),
        "wall_upgrade_threshold_millions": _normalize_threshold_m(
            raw.get("wall_upgrade_threshold_millions", DEFAULT_SETTINGS["wall_upgrade_threshold_millions"])
        ),
        "max_walls_per_batch": max(
            0, int(raw.get("max_walls_per_batch", DEFAULT_SETTINGS["max_walls_per_batch"]))
        ),
        "wall_resource_pref": str(
            raw.get("wall_resource_pref", DEFAULT_SETTINGS["wall_resource_pref"]) or "both"
        ),
    }


def extract_strategy_settings(cfg: ConfigManager) -> Dict[str, Any]:
    """ConfigManager üzerinden izlenen tüm strateji ayarlarını çıkarır."""
    return _sanitize_settings(
        {
            "min_total_loot": cfg.get_min_total_loot(),
            "army_type": cfg.get("army_type", DEFAULT_SETTINGS["army_type"]),
            "use_event_troop": cfg.get_use_event_troop(),
            "randomize_attack_pattern": cfg.get_randomize_attack_pattern(),
            "smart_early_exit": cfg.get_smart_early_exit(),
            "early_exit_sec": cfg.get_early_exit_sec(),
            "early_exit_star_mode": cfg.get_early_exit_star_mode(),
            "auto_wall_upgrade": cfg.get("auto_wall_upgrade", True),
            "wall_upgrade_threshold_millions": cfg.get_wall_threshold_millions(),
            "max_walls_per_batch": cfg.get_max_walls_per_batch(),
            "wall_resource_pref": cfg.get("wall_resource_pref", "both"),
        }
    )


@dataclass
class UserProfile:
    """Kullanıcı tarafından oluşturulup düzenlenebilen strateji profili."""

    id: str
    name: str
    settings: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "settings": dict(self.settings),
        }


class ProfileManager:
    """Kullanıcı tanımlı strateji profillerinin kalıcı CRUD yöneticisi."""

    def __init__(
        self,
        profiles_path: Path = PROFILES_FILE,
        cfg: Optional[ConfigManager] = None,
        lang: str = "tr",
    ) -> None:
        self.profiles_path = Path(profiles_path)
        self._lang = lang if lang in ("tr", "en") else "tr"
        self._profiles: List[UserProfile] = []
        self._active_id: str = ""
        self.load(cfg=cfg)

    def _starter_name(self) -> str:
        return tr(self._lang, "profile_default_name")

    @staticmethod
    def _slugify(name: str) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
        return cleaned or "profile"

    def _next_unique_id(self, name: str) -> str:
        base = self._slugify(name)
        existing = {p.id for p in self._profiles}
        if base not in existing:
            return base
        idx = 2
        while f"{base}_{idx}" in existing:
            idx += 1
        return f"{base}_{idx}"

    def _persist(self) -> None:
        self.profiles_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_id": self._active_id,
            "profiles": [p.to_dict() for p in self._profiles],
        }
        with open(self.profiles_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def load(self, cfg: Optional[ConfigManager] = None) -> List[UserProfile]:
        """Profilleri JSON dosyasından yükler; boşsa 1 adet başlangıç profili oluşturur."""
        loaded_profiles: List[UserProfile] = []
        loaded_active = ""
        if self.profiles_path.exists():
            try:
                with open(self.profiles_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    loaded_active = str(raw.get("active_id", "") or "")
                    items = raw.get("profiles", [])
                elif isinstance(raw, list):
                    items = raw
                else:
                    items = []
                if isinstance(items, list):
                    seen_ids = set()
                    for entry in items:
                        if not isinstance(entry, dict):
                            continue
                        pid = str(entry.get("id", "") or "").strip()
                        name = str(entry.get("name", "") or "").strip()
                        if not pid or not name or pid in seen_ids:
                            continue
                        seen_ids.add(pid)
                        raw_settings = entry.get("settings")
                        settings = _sanitize_settings(
                            raw_settings if isinstance(raw_settings, dict) else {}
                        )
                        loaded_profiles.append(UserProfile(id=pid, name=name, settings=settings))
            except Exception:
                loaded_profiles = []
                loaded_active = ""

        if not loaded_profiles:
            init_settings = (
                extract_strategy_settings(cfg)
                if cfg is not None
                else _sanitize_settings(dict(DEFAULT_SETTINGS))
            )
            starter = UserProfile(id="default", name=self._starter_name(), settings=init_settings)
            self._profiles = [starter]
            self._active_id = starter.id
            try:
                self._persist()
            except OSError:
                pass
        else:
            self._profiles = loaded_profiles
            if any(p.id == loaded_active for p in self._profiles):
                self._active_id = loaded_active
            else:
                self._active_id = self._profiles[0].id
        return self.list_profiles()

    def list_profiles(self) -> List[UserProfile]:
        return [UserProfile(id=p.id, name=p.name, settings=dict(p.settings)) for p in self._profiles]

    def get_profile(self, profile_id: str) -> Optional[UserProfile]:
        for p in self._profiles:
            if p.id == profile_id:
                return UserProfile(id=p.id, name=p.name, settings=dict(p.settings))
        return None

    def get_active_profile_id(self) -> str:
        if any(p.id == self._active_id for p in self._profiles):
            return self._active_id
        return self._profiles[0].id if self._profiles else ""

    def set_active_profile_id(self, profile_id: str, *, persist: bool = True) -> bool:
        if profile_id and not any(p.id == profile_id for p in self._profiles):
            return False
        self._active_id = profile_id
        if persist:
            self._persist()
        return True

    def create_profile(
        self,
        name: str,
        cfg: ConfigManager,
        *,
        set_active: bool = True,
        persist: bool = True,
    ) -> UserProfile:
        """Mevcut ConfigManager ayarlarıyla yeni bir kullanıcı profili oluşturur."""
        cleaned = str(name or "").strip()
        if not cleaned:
            raise ValueError("Profile name cannot be empty")
        pid = self._next_unique_id(cleaned)
        prof = UserProfile(id=pid, name=cleaned, settings=extract_strategy_settings(cfg))
        self._profiles.append(prof)
        if set_active:
            self._active_id = prof.id
        if persist:
            self._persist()
        return UserProfile(id=prof.id, name=prof.name, settings=dict(prof.settings))

    def update_profile(
        self,
        profile_id: str,
        cfg: ConfigManager,
        *,
        new_name: Optional[str] = None,
        persist: bool = True,
    ) -> UserProfile:
        """Mevcut profilin ayarlarını (ve istenirse adını) ConfigManager'dan günceller."""
        for p in self._profiles:
            if p.id == profile_id:
                if new_name is not None:
                    cleaned = str(new_name).strip()
                    if not cleaned:
                        raise ValueError("Profile name cannot be empty")
                    p.name = cleaned
                p.settings = extract_strategy_settings(cfg)
                if persist:
                    self._persist()
                return UserProfile(id=p.id, name=p.name, settings=dict(p.settings))
        raise ValueError(f"Unknown profile: {profile_id}")

    def delete_profile(self, profile_id: str, *, persist: bool = True) -> bool:
        """Profili siler; aktif profil silindiyse sıradakine geçer."""
        before = len(self._profiles)
        self._profiles = [p for p in self._profiles if p.id != profile_id]
        if len(self._profiles) == before:
            return False
        if self._active_id == profile_id:
            self._active_id = self._profiles[0].id if self._profiles else ""
        if persist:
            self._persist()
        return True

    def apply_profile(
        self,
        profile_id: str,
        cfg: ConfigManager,
        *,
        persist: bool = True,
    ) -> UserProfile:
        """Seçili profilin ayarlarını ConfigManager'a uygular ve aktif profili günceller."""
        target: Optional[UserProfile] = None
        for p in self._profiles:
            if p.id == profile_id:
                target = p
                break
        if target is None:
            raise ValueError(f"Unknown profile: {profile_id}")
        self._active_id = target.id
        if persist:
            cfg.save(dict(target.settings))
            self._persist()
        else:
            for k, v in target.settings.items():
                cfg.set(k, v, persist=False)
        return UserProfile(id=target.id, name=target.name, settings=dict(target.settings))

    def is_dirty(self, profile_id: str, cfg: ConfigManager) -> bool:
        """Mevcut ayarlar verilen profilden farklıysa True döndürür."""
        if not profile_id:
            return False
        prof = self.get_profile(profile_id)
        if prof is None:
            return False
        cur = extract_strategy_settings(cfg)
        saved = _sanitize_settings(prof.settings)
        return any(cur.get(k) != saved.get(k) for k in TRACKED_PROFILE_KEYS)


def format_loot_millions(value_int: int) -> str:
    """
    Tam sayı ganimet eşiğini milyon bazlı okunaklı ondalık dizgeye çevirir:
    - 2_000_000 -> '2.0'
    - 1_800_000 -> '1.8'
    - 1_850_000 -> '1.85'
    """
    m = max(0, int(value_int)) / 1_000_000.0
    if abs(m * 10.0 - round(m * 10.0)) < 1e-4:
        return f"{m:.1f}"
    return f"{m:.2f}".rstrip("0")


def parse_millions_to_loot(raw: str) -> Optional[int]:
    """
    Milyon bazlı kullanıcı girdisini (`'2.0'`, `'2,0'`, `'1.8 M'`, `'2.2M'`) tam sayı
    `min_total_loot` değerine dönüştürür. Geçersiz veya negatif girişte `None` döndürür.
    """
    txt = str(raw or "").strip().upper()
    if txt.endswith("M"):
        txt = txt[:-1].strip()
    txt = txt.replace(",", ".").replace(" ", "")
    if not txt:
        return None
    try:
        val = float(txt)
    except ValueError:
        return None
    if val < 0.0 or val > 50.0:
        return None
    return int(round(val * 1_000_000))
