#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Ana Otomasyon Motoru (bot.py)
- Ganimet eşiği sağlanana kadar 'İleri' (Sonraki) döngüsünü çalıştırır.
- Eşik sağlandığında:
  1) Saldırı öncesinde iki parmakla kamera uzaklaştırma (`adb.zoom_out()`) uygular ve
     öncesi/sonrası kareleri `debug_live/` klasörüne kaydeder.
  2) Askerleri haritanın açık yeşil dış sınır çizgisi boyunca bırakır ve
     tüm bırakma koordinatlarını `debug_live/` üzerinde nişangahla işaretler.
  3) Asker bırakma sonrasında `reader.get_slot_status()` ile slotta kalan asker olup olmadığını
     kontrol eder; kalan asker varsa yedek dış sınır noktalarına tamamlayıcı bırakma yapar.
- Savaş sonunda 'Eve Dön' butonuna tıklayarak ana köye döner ve `auto_wall_upgrade`
  açıksa `wall_upgrader.py` üzerinden duvar yükseltme döngüsünü tetikler.
"""

import math
import random
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import numpy as np

from adb_controller import ADBController
from i18n import tr, translate_adb_status, translate_army_label, translate_auxiliary_log
from attack_patterns import (
    AttackPatternPlanner,
    apply_playfield_jitter,
    apply_siege_jitter,
    build_event_troop_waves,
    build_troop_pattern_waves,
)
from config import (
    ARMY_PROFILES,
    BATTLE_END_BONUS_MAX_WAIT_SEC,
    BATTLE_END_BONUS_POLL_INTERVAL_SEC,
    BATTLE_END_SETTLE_DELAY_SEC,
    BATTLE_FALSE_LOCK_TIMEOUT_SEC,
    BUTTON_COORDS,
    COC_PACKAGE_NAME,
    ConfigManager,
    DISCONNECT_BACKOFF_SCHEDULE_SEC,
    DISCONNECT_MAX_RETRY_TAPS,
    DISCONNECT_RELAUNCH_WAIT_SEC,
    DISCONNECT_RETRY_WAIT_SEC,
    EARLY_EXIT_MAX_RETRIES,
    EARLY_EXIT_MODAL_POLL_INTERVAL_SEC,
    EARLY_EXIT_MODAL_POLL_TIMEOUT_SEC,
    EARLY_EXIT_MODAL_WAIT_MAX_SEC,
    EARLY_EXIT_MODAL_WAIT_MIN_SEC,
    EARLY_EXIT_OK_HOLD_MAX_MS,
    EARLY_EXIT_OK_HOLD_MIN_MS,
    EARLY_EXIT_VERIFY_DELAY_SEC,
    EVENT_TROOP_COUNT,
    EVENT_TROOP_DEPLOY_TARGET_MAX_SEC,
    EVENT_TROOP_DEPLOY_TARGET_MIN_SEC,
    EVENT_TROOP_SLOT_STEP_PX,
    FAST_DEPLOY_HOLD_MAX_MS,
    FAST_DEPLOY_HOLD_MIN_MS,
    FAST_DEPLOY_HOLD_MS,
    FAST_DEPLOY_SLOT_PAUSE_MS,
    HERO_ABILITY_DELAY_MAX_SEC,
    HERO_ABILITY_DELAY_MIN_SEC,
    HERO_ABILITY_INTER_TAP_MAX_MS,
    HERO_ABILITY_INTER_TAP_MIN_MS,
    HERO_DEPLOY_INTER_TAP_MAX_MS,
    HERO_DEPLOY_INTER_TAP_MIN_MS,
    HERO_DEPLOY_POINTS,
    HERO_SLOT_PAUSE_MAX_MS,
    HERO_SLOT_PAUSE_MIN_MS,
    HOME_CONSENSUS_MAX_DIFF,
    HOME_RESOURCE_MAX_DARK_ELIXIR,
    HOME_RESOURCE_MAX_GOLD_ELIXIR,
    HOME_SETTLE_DELAY_SEC,
    HOME_SETTLE_MAX_WAIT_SEC,
    HOME_SETTLE_POLL_INTERVAL_SEC,
    HOME_ZERO_RECHECK_INTERVAL_MAX_SEC,
    HOME_ZERO_RECHECK_INTERVAL_MIN_SEC,
    HOME_ZERO_RECHECK_MAX_ATTEMPTS,
    SCOUT_OCR_CONFIRM_INTERVAL_SEC,
    SCOUT_OCR_MAX_SETTLE_ATTEMPTS,
    SCOUT_OCR_SETTLE_DELAY_SEC,
    SIEGE_DEPLOY_POINT,
    SIEGE_SLOT_PAUSE_MAX_MS,
    SIEGE_SLOT_PAUSE_MIN_MS,
    SPELL_CORE_BOUNDS,
    SPELL_DEPLOY_INTER_TAP_MAX_MS,
    SPELL_DEPLOY_INTER_TAP_MIN_MS,
    SPELL_DEPLOY_POINTS,
    SPELL_FREEZE_MIN_SPACING_PX,
    SPELL_RAGE_MIN_SPACING_PX,
    SPELL_SLOT_PAUSE_MAX_MS,
    SPELL_SLOT_PAUSE_MIN_MS,
    STAR_BONUS_CHEST_MAX_TAPS,
    STAR_BONUS_CHEST_TAP_INTERVAL_MAX_SEC,
    STAR_BONUS_CHEST_TAP_INTERVAL_MIN_SEC,
    TROOP_DEPLOY_GAP_JITTER_RATIO,
    TROOP_DEPLOY_TARGET_MAX_SEC,
    TROOP_DEPLOY_TARGET_MIN_SEC,
    TROOP_DEPLOY_WAVE_SIZE,
    TROOP_NE_LINE,
    TROOP_NW_LINE,
    TROOP_SLOTS,
    UNKNOWN_RELAUNCH_COOLDOWN_SEC,
    UNKNOWN_RELAUNCH_THRESHOLD,
    UNKNOWN_STALL_WARN_SEC,
    VILLAGE_CORE_CENTER,
    WATCHDOG_POST_RECONNECT_SETTLE_SEC,
    WATCHDOG_RECONNECT_POLL_SEC,
    WATCHDOG_STALE_FRAME_TIMEOUT_SEC,
    config,
)
from marginal_exit import MarginalExitDecision, MarginalYieldTracker
from reader import GameReader
from stats_store import BattleHistoryStore, battle_history_store, normalize_exit_reason
from wall_upgrader import WallUpgrader


class LootingenBot:
    """Arka plan iş parçacığında (thread) çalışan Clash of Clans otomasyon motoru."""

    def __init__(
        self,
        cfg: ConfigManager = config,
        on_log: Optional[Callable[[str], None]] = None,
        on_stats_update: Optional[Callable[[Dict[str, Any]], None]] = None,
        battle_store: BattleHistoryStore = battle_history_store,
    ) -> None:
        self.cfg = cfg
        self.on_log = on_log
        self.on_stats_update = on_stats_update
        self.battle_store = battle_store

        self.reader = GameReader()
        self.adb = ADBController(cfg=self.cfg, log_callback=self.log)
        self.wall_upgrader = WallUpgrader(
            adb=self.adb,
            reader=self.reader,
            cfg=self.cfg,
            log_callback=self.log,
            on_wall_upgraded=self._handle_wall_upgraded,
        )

        self._running = False
        self._paused = False
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._in_active_battle: bool = False
        self._returning_home: bool = False
        self._battle_4x_clicked: bool = False
        self._battle_loot_recorded: bool = False
        self._battle_initial_enemy_loot: Optional[Tuple[int, int, int]] = None
        self._consecutive_zoom_failures: int = 0
        self._force_precision_zoom: bool = False
        self._hero_deploy_completed_at: Optional[float] = None
        self._siege_deployed_in_battle: bool = False
        self._battle_had_star: bool = False
        self._battle_deploy_finished_at: Optional[float] = None
        self.marginal_tracker = MarginalYieldTracker()
        self.pattern_planner = AttackPatternPlanner()
        self._current_battle_pattern: str = ""
        self._current_battle_exit_reason: str = "natural"

        # Aktif çalışma süresi (uptime) ve tamamlanan tur süresi izleyicileri
        self._uptime_accumulated_sec: float = 0.0
        self._uptime_segment_started_at: Optional[float] = None
        self._completed_rounds_count: int = 0
        self._completed_rounds_total_sec: float = 0.0
        self._last_trusted_own_resources: Dict[str, int] = {
            "gold": 0,
            "elixir": 0,
            "dark_elixir": 0,
        }

        # Canlı istatistikler ve durum verisi
        self.stats: Dict[str, Any] = {
            "bot_status": "Hazır",
            "screen_state": "BEKLENİYOR",
            "enemy_gold": 0,
            "enemy_elixir": 0,
            "enemy_dark_elixir": 0,
            "own_gold": 0,
            "own_elixir": 0,
            "own_dark_elixir": 0,
            "builders": "-/-",
            "total_attacks": 0,
            "skipped_villages": 0,
            "walls_upgraded": 0,
            "raid_loot_gold": 0,
            "raid_loot_elixir": 0,
            "raid_loot_dark_elixir": 0,
            "raid_loot_combined": 0,
            "bonus_loot_gold": 0,
            "bonus_loot_elixir": 0,
            "bonus_loot_dark_elixir": 0,
            "bonus_loot_combined": 0,
            "total_loot_gold": 0,
            "total_loot_elixir": 0,
            "total_loot_dark_elixir": 0,
            "total_loot_combined": 0,
            "loot_per_minute": 0,
            "loot_per_minute_text": "0 A+İ/dk",
            "loot_per_hour": 0,
            "loot_per_hour_text": "0 A+İ/saat",
            "avg_loot_per_attack": 0,
            "avg_loot_per_attack_text": "0",
            "avg_round_sec": 0.0,
            "avg_round_text": "0.0 sn",
            "attack_rate_pct": 0.0,
            "attack_rate_text": "%0.0",
            "uptime_seconds": 0,
            "uptime_text": "00:00:00",
            "adb_connected": False,
            "adb_serial": "",
            "adb_status_text": "Kontrol Ediliyor...",
            "simulation_mode": False,
            "capture_engine": "scrcpy_idle" if self.cfg.get_use_scrcpy() else "adb",
            "capture_engine_label": "scrcpy (Hazır)" if self.cfg.get_use_scrcpy() else "ADB",
            "capture_avg_ms": 0.0,
            "capture_last_ms": 0.0,
            "scrcpy_active": False,
            "scrcpy_control_active": False,
            "scrcpy_fps": 0.0,
            "fallback_reason": "",
            "last_pattern": "-",
            "battle_history_version": 0,
        }

    @staticmethod
    def format_uptime(seconds: float) -> str:
        """Verilen saniye cinsinden süreyi HH:MM:SS formatına çevirir."""
        total_sec = max(0, int(seconds))
        hours, rem = divmod(total_sec, 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    @staticmethod
    def format_duration_short(seconds: float) -> str:
        """Ortalama tur süresi gibi kısa süreleri okunaklı biçimde formatlar."""
        sec = max(0.0, float(seconds))
        if sec < 0.05:
            return "0.0 sn"
        if sec < 60.0:
            return f"{sec:.1f} sn"
        mins, rem_s = divmod(int(round(sec)), 60)
        return f"{mins}dk {rem_s:02d}sn"

    def _get_uptime_seconds_locked(self) -> float:
        elapsed = self._uptime_accumulated_sec
        if self._running and not self._paused and self._uptime_segment_started_at is not None:
            elapsed += max(0.0, time.monotonic() - self._uptime_segment_started_at)
        return elapsed

    def get_uptime_seconds(self) -> float:
        """Botun duraklatma süreleri hariç aktif çalışma süresini (sn) döndürür."""
        with self._lock:
            return self._get_uptime_seconds_locked()

    def get_uptime_formatted(self) -> str:
        """Botun aktif çalışma süresini HH:MM:SS formatında döndürür."""
        return self.format_uptime(self.get_uptime_seconds())

    @staticmethod
    def compute_loot_per_minute(total_combined: int, uptime_seconds: float) -> int:
        """
        `(toplam_altin + toplam_iksir) / gecen_dakika` formülüyle dakikada toplanan
        ganimeti (`A+İ/dk`) sıfıra bölme korumalı olarak hesaplar.
        """
        comb = max(0, int(total_combined))
        sec = float(uptime_seconds)
        if comb <= 0 or sec < 1.0:
            return 0
        elapsed_minutes = sec / 60.0
        return int(round(comb / elapsed_minutes))

    @staticmethod
    def compute_loot_per_hour(total_combined: int, uptime_seconds: float) -> int:
        """`(toplam_altin + toplam_iksir) / gecen_saat` ile saatlik hızı (`A+İ/saat`) hesaplar."""
        comb = max(0, int(total_combined))
        sec = float(uptime_seconds)
        if comb <= 0 or sec < 1.0:
            return 0
        elapsed_hours = sec / 3600.0
        return int(round(comb / elapsed_hours))

    @staticmethod
    def compute_avg_loot_per_attack(total_combined: int, total_attacks: int) -> int:
        """Saldırı başına ortalama `A+İ` kazancını sıfıra bölme korumalı hesaplar."""
        comb = max(0, int(total_combined))
        attacks = max(0, int(total_attacks))
        if comb <= 0 or attacks <= 0:
            return 0
        return int(round(comb / attacks))

    @staticmethod
    def compute_attack_rate_pct(total_attacks: int, skipped_villages: int) -> float:
        """Taranan köyler içinde saldırı yapılanların yüzdesini hesaplar."""
        attacks = max(0, int(total_attacks))
        skipped = max(0, int(skipped_villages))
        scanned = attacks + skipped
        if scanned <= 0:
            return 0.0
        return round((attacks / scanned) * 100.0, 1)

    @staticmethod
    def format_loot_per_minute(loot_per_min: int) -> str:
        return f"{max(0, int(loot_per_min)):,} A+İ/dk"

    @staticmethod
    def format_loot_per_hour(loot_per_hour: int) -> str:
        return f"{max(0, int(loot_per_hour)):,} A+İ/saat"

    def _compute_enriched_metrics_locked(self) -> Dict[str, Any]:
        """Aktif çalışma süresi ve sayaçlardan tüm türetilmiş oturum metriklerini hesaplar."""
        up_sec = self._get_uptime_seconds_locked()
        tot_comb = int(self.stats.get("total_loot_combined", 0))
        attacks = int(self.stats.get("total_attacks", 0))
        skipped = int(self.stats.get("skipped_villages", 0))

        lpm = self.compute_loot_per_minute(tot_comb, up_sec)
        lph = self.compute_loot_per_hour(tot_comb, up_sec)
        avg_loot = self.compute_avg_loot_per_attack(tot_comb, attacks)
        atk_rate = self.compute_attack_rate_pct(attacks, skipped)

        if self._completed_rounds_count > 0:
            avg_round = round(self._completed_rounds_total_sec / self._completed_rounds_count, 1)
        elif attacks > 0 and up_sec >= 1.0:
            avg_round = round(up_sec / attacks, 1)
        else:
            avg_round = 0.0

        return {
            "uptime_seconds": int(up_sec),
            "uptime_text": self.format_uptime(up_sec),
            "loot_per_minute": lpm,
            "loot_per_minute_text": self.format_loot_per_minute(lpm),
            "loot_per_hour": lph,
            "loot_per_hour_text": self.format_loot_per_hour(lph),
            "avg_loot_per_attack": avg_loot,
            "avg_loot_per_attack_text": f"{avg_loot:,}",
            "avg_round_sec": avg_round,
            "avg_round_text": self.format_duration_short(avg_round),
            "attack_rate_pct": atk_rate,
            "attack_rate_text": f"%{atk_rate:.1f}",
        }

    def get_live_metrics(self) -> Dict[str, Any]:
        """Arayüz zamanlayıcısı için canlı türetilmiş metrikleri ve yakalama gecikmesini döndürür."""
        with self._lock:
            metrics = self._compute_enriched_metrics_locked()
        metrics.update(self.adb.get_capture_metrics())
        return metrics

    def get_loot_per_minute(self) -> int:
        """Aktif çalışma süresine göre canlı `A+İ/dk` değerini döndürür."""
        with self._lock:
            up_sec = self._get_uptime_seconds_locked()
            tot_comb = int(self.stats.get("total_loot_combined", 0))
        return self.compute_loot_per_minute(tot_comb, up_sec)

    def get_session_loot_per_second(self) -> Tuple[float, int]:
        """Marjinal verim karşılaştırması için `(oturum_ort_A+İ/sn, tamamlanan_tur_sayisi)` döndürür."""
        with self._lock:
            up_sec = self._get_uptime_seconds_locked()
            tot_comb = int(self.stats.get("total_loot_combined", 0))
            completed = int(self._completed_rounds_count)
        if tot_comb <= 0 or up_sec < 1.0:
            return 0.0, completed
        return round(tot_comb / up_sec, 1), completed

    def has_session_activity(self) -> bool:
        """Mevcut oturumda kaydedilmeye değer bir etkinlik (süre, saldırı, ganimet, duvar) olup olmadığını döndürür."""
        with self._lock:
            up_sec = self._get_uptime_seconds_locked()
            attacks = int(self.stats.get("total_attacks", 0))
            skipped = int(self.stats.get("skipped_villages", 0))
            walls = int(self.stats.get("walls_upgraded", 0))
            tot_comb = int(self.stats.get("total_loot_combined", 0))
            tot_de = int(self.stats.get("total_loot_dark_elixir", 0))
        return (
            up_sec >= 5.0
            or attacks > 0
            or skipped > 0
            or walls > 0
            or tot_comb > 0
            or tot_de > 0
        )

    def get_session_signature(self) -> Tuple[int, ...]:
        """Aynı oturumun Durdur + Sıfırla ardışığında çift kaydedilmesini önleyen özet imza."""
        with self._lock:
            return (
                int(self.stats.get("total_attacks", 0)),
                int(self.stats.get("skipped_villages", 0)),
                int(self.stats.get("walls_upgraded", 0)),
                int(self.stats.get("raid_loot_combined", 0)),
                int(self.stats.get("bonus_loot_combined", 0)),
                int(self.stats.get("total_loot_dark_elixir", 0)),
                int(self._get_uptime_seconds_locked()),
            )

    def build_session_record(self, name: str = "") -> Dict[str, Any]:
        """Aktif oturumun tüm istatistiklerini ve kullanılan bot ayarlarını kayıt sözlüğü olarak üretir."""
        army_key, army_profile = self._get_army_profile()
        ee_sec = self.cfg.get_early_exit_sec()
        ee_mode = self.cfg.get_early_exit_star_mode()
        ee_label = (
            f"{ee_sec}sn ({'1+ yıldız' if ee_mode == 'wait_one_star' else 'anında'})"
            if ee_sec > 0
            else "Kapalı"
        )
        with self._lock:
            metrics = self._compute_enriched_metrics_locked()
            snap = dict(self.stats)
        return {
            "name": str(name).strip(),
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "uptime_seconds": metrics["uptime_seconds"],
            "uptime_text": metrics["uptime_text"],
            "army_type": army_key,
            "army_label": str(army_profile.get("label", army_key)),
            "min_total_loot": self.cfg.get_min_total_loot(),
            "early_exit_sec": ee_sec,
            "early_exit_star_mode": ee_mode,
            "early_exit_label": ee_label,
            "auto_wall_upgrade": bool(self.cfg.get("auto_wall_upgrade", True)),
            "total_attacks": int(snap.get("total_attacks", 0)),
            "skipped_villages": int(snap.get("skipped_villages", 0)),
            "walls_upgraded": int(snap.get("walls_upgraded", 0)),
            "raid_loot_gold": int(snap.get("raid_loot_gold", 0)),
            "raid_loot_elixir": int(snap.get("raid_loot_elixir", 0)),
            "raid_loot_dark_elixir": int(snap.get("raid_loot_dark_elixir", 0)),
            "raid_loot_combined": int(snap.get("raid_loot_combined", 0)),
            "bonus_loot_gold": int(snap.get("bonus_loot_gold", 0)),
            "bonus_loot_elixir": int(snap.get("bonus_loot_elixir", 0)),
            "bonus_loot_dark_elixir": int(snap.get("bonus_loot_dark_elixir", 0)),
            "bonus_loot_combined": int(snap.get("bonus_loot_combined", 0)),
            "total_loot_gold": int(snap.get("total_loot_gold", 0)),
            "total_loot_elixir": int(snap.get("total_loot_elixir", 0)),
            "total_loot_dark_elixir": int(snap.get("total_loot_dark_elixir", 0)),
            "total_loot_combined": int(snap.get("total_loot_combined", 0)),
            "loot_per_minute": metrics["loot_per_minute"],
            "loot_per_hour": metrics["loot_per_hour"],
            "avg_loot_per_attack": metrics["avg_loot_per_attack"],
            "avg_round_sec": metrics["avg_round_sec"],
            "attack_rate_pct": metrics["attack_rate_pct"],
        }

    def _lang(self) -> str:
        return self.cfg.get_language()

    def _t(self, key: str, /, **kwargs: Any) -> str:
        return tr(self._lang(), key, **kwargs)

    def log(self, message: str) -> None:
        """Zaman damgalı işlem günlüğü mesajı üretir ve arayüze iletir."""
        ts = datetime.now().strftime("%H:%M:%S")
        localized = translate_auxiliary_log(self._lang(), str(message))
        formatted = f"[{ts}] {localized}"
        if self.on_log:
            try:
                self.on_log(formatted)
            except Exception:
                pass

    def _emit_stats(self, **updates: Any) -> None:
        """İstatistikleri ve aktif yakalama motoru metriklerini günceller ve arayüze iletir."""
        capture_metrics = self.adb.get_capture_metrics()
        with self._lock:
            self.stats.update(updates)
            self.stats.update(self._compute_enriched_metrics_locked())
            self.stats.update(capture_metrics)
            snapshot = dict(self.stats)
        if self.on_stats_update:
            try:
                self.on_stats_update(snapshot)
            except Exception:
                pass

    def get_vision_snapshot(self) -> Dict[str, Any]:
        """
        Vision HUD için RAM'de hâlihazırda tutulan son kareyi ve anlık ekran/ganimet
        özetini salt-okunur döndürür (ekstra ADB screencap çağrısı yapmaz).
        """
        frame = self.adb.get_last_frame()
        with self._lock:
            return {
                "frame": frame,
                "screen_state": str(self.stats.get("screen_state", "BEKLENİYOR")),
                "bot_status": str(self.stats.get("bot_status", "Hazır")),
                "enemy_gold": int(self.stats.get("enemy_gold", 0)),
                "enemy_elixir": int(self.stats.get("enemy_elixir", 0)),
                "enemy_dark_elixir": int(self.stats.get("enemy_dark_elixir", 0)),
                "is_running": bool(self._running),
            }

    def _record_collected_loot(
        self,
        gold: int,
        elixir: int,
        dark_elixir: int,
        bonus_gold: int = 0,
        bonus_elixir: int = 0,
        bonus_dark_elixir: int = 0,
        source: str = "zafer",
    ) -> None:
        """
        Kazanılan saldırı ganimetini ve savaş bonusunu ayrı ayrı tutar ve genel toplama
        (Ganimet + Bonus) kümülatif olarak ekler.
        """
        g_add = max(0, int(gold))
        e_add = max(0, int(elixir))
        d_add = max(0, int(dark_elixir))
        bg_add = max(0, int(bonus_gold))
        be_add = max(0, int(bonus_elixir))
        bd_add = max(0, int(bonus_dark_elixir))
        if (g_add + e_add + d_add + bg_add + be_add + bd_add) == 0:
            return
        with self._lock:
            raid_g = int(self.stats.get("raid_loot_gold", 0)) + g_add
            raid_e = int(self.stats.get("raid_loot_elixir", 0)) + e_add
            raid_d = int(self.stats.get("raid_loot_dark_elixir", 0)) + d_add
            raid_comb = raid_g + raid_e

            bon_g = int(self.stats.get("bonus_loot_gold", 0)) + bg_add
            bon_e = int(self.stats.get("bonus_loot_elixir", 0)) + be_add
            bon_d = int(self.stats.get("bonus_loot_dark_elixir", 0)) + bd_add
            bon_comb = bon_g + bon_e

            tot_g = raid_g + bon_g
            tot_e = raid_e + bon_e
            tot_d = raid_d + bon_d
            tot_comb = tot_g + tot_e

        self._emit_stats(
            raid_loot_gold=raid_g,
            raid_loot_elixir=raid_e,
            raid_loot_dark_elixir=raid_d,
            raid_loot_combined=raid_comb,
            bonus_loot_gold=bon_g,
            bonus_loot_elixir=bon_e,
            bonus_loot_dark_elixir=bon_d,
            bonus_loot_combined=bon_comb,
            total_loot_gold=tot_g,
            total_loot_elixir=tot_e,
            total_loot_dark_elixir=tot_d,
            total_loot_combined=tot_comb,
        )
        bonus_note = (
            self._t("bot_log_bonus_note", bg_add=bg_add, be_add=be_add, bd_add=bd_add)
            if (bg_add > 0 or be_add > 0 or bd_add > 0)
            else " | Bonus: 0"
        )
        self.log(
            self._t(
                "bot_log_session_earnings",
                source=source,
                g_add=g_add,
                e_add=e_add,
                d_add=d_add,
                bonus_note=bonus_note,
                tot_g=tot_g,
                tot_e=tot_e,
                tot_d=tot_d,
                tot_ge=tot_comb,
            )
        )

    def _record_battle_history(
        self,
        *,
        gold: int,
        elixir: int,
        dark_elixir: int,
        bonus_gold: int = 0,
        bonus_elixir: int = 0,
        bonus_dark_elixir: int = 0,
        duration_sec: float = 0.0,
    ) -> None:
        """Tamamlanan savaşı hafif analitik geçmişine (`logs/battle_history.jsonl`) kaydeder."""
        with self._lock:
            metrics = self._compute_enriched_metrics_locked()
            next_ver = int(self.stats.get("battle_history_version", 0)) + 1
        pat = self._current_battle_pattern or str(self.stats.get("last_pattern") or "sweep_ltr")
        if pat == "-":
            pat = "sweep_ltr"
        exit_reason = normalize_exit_reason(self._current_battle_exit_reason)
        self.battle_store.record_battle(
            pattern=pat,
            gold=gold,
            elixir=elixir,
            dark_elixir=dark_elixir,
            bonus_gold=bonus_gold,
            bonus_elixir=bonus_elixir,
            bonus_dark_elixir=bonus_dark_elixir,
            duration_sec=duration_sec,
            exit_reason=exit_reason,
            session_lph=int(metrics.get("loot_per_hour", 0)),
        )
        self._current_battle_exit_reason = "natural"
        self._emit_stats(battle_history_version=next_ver)

    def check_loot_target_reached(self, *, trigger_stop: bool = True) -> bool:
        """
        Ganimet hedefi (`loot_target_millions > 0`) ve otomatik durdurma (`stop_on_loot_target=True`)
        etkinse toplam toplanan `A+İ` miktarını kontrol eder.
        Hedefe ulaşıldığında güvenli noktada (savaş dışı / ana köyde) botu temizce durdurur.
        `stop_on_loot_target=False` iken her zaman False döndürür (yalnızca görsel takip).
        """
        target_m = float(self.cfg.get_loot_target_millions())
        if target_m <= 0.0 or not self.cfg.get_stop_on_loot_target():
            return False

        target_val = self.cfg.get_loot_target()
        if target_val <= 0:
            return False

        hist_total = int(self.battle_store.get_summary_stats(session_only=False).get("total_ge", 0))
        with self._lock:
            sess_total = int(self.stats.get("total_loot_combined", 0))
        collected_total = max(hist_total, sess_total)

        if collected_total < target_val:
            return False

        self.log(
            self._t(
                "bot_log_target_reached",
                target_m=target_m,
                collected_m=collected_total / 1_000_000.0,
            )
        )
        self._emit_stats(bot_status="Hedefe Ulaşıldı — Durduruldu")
        if trigger_stop:
            self.stop()
        return True

    def reset_session_stats(self) -> None:
        """Oturum istatistiklerini (ganimet, bonus, hız, saldırı, geçilen köy, duvar ve çalışma süresi) sıfırlar."""
        self.battle_store.clear_session()
        with self._lock:
            self._uptime_accumulated_sec = 0.0
            self._uptime_segment_started_at = (
                time.monotonic() if (self._running and not self._paused) else None
            )
            self._completed_rounds_count = 0
            self._completed_rounds_total_sec = 0.0
            next_ver = int(self.stats.get("battle_history_version", 0)) + 1
        self._current_battle_pattern = ""
        self._current_battle_exit_reason = "natural"
        self._emit_stats(
            total_attacks=0,
            skipped_villages=0,
            walls_upgraded=0,
            raid_loot_gold=0,
            raid_loot_elixir=0,
            raid_loot_dark_elixir=0,
            raid_loot_combined=0,
            bonus_loot_gold=0,
            bonus_loot_elixir=0,
            bonus_loot_dark_elixir=0,
            bonus_loot_combined=0,
            total_loot_gold=0,
            total_loot_elixir=0,
            total_loot_dark_elixir=0,
            total_loot_combined=0,
            loot_per_minute=0,
            loot_per_minute_text="0 A+İ/dk",
            loot_per_hour=0,
            loot_per_hour_text="0 A+İ/saat",
            avg_loot_per_attack=0,
            avg_loot_per_attack_text="0",
            avg_round_sec=0.0,
            avg_round_text="0.0 sn",
            attack_rate_pct=0.0,
            attack_rate_text="%0.0",
            last_pattern="-",
            battle_history_version=next_ver,
        )
        self.log(self._t("bot_log_stats_reset"))

    def _handle_wall_upgraded(self, resource_used: str, gold_before: int, elixir_before: int) -> None:
        self.battle_store.record_wall_upgrade(resource=resource_used)
        with self._lock:
            new_count = int(self.stats.get("walls_upgraded", 0)) + 1
            next_ver = int(self.stats.get("battle_history_version", 0)) + 1
        self._emit_stats(walls_upgraded=new_count, battle_history_version=next_ver)
        self.log(self._t("bot_log_walls_updated", count=new_count, resource=self.wall_upgrader._res_display(resource_used)))

    def refresh_adb_status(self) -> Tuple[bool, str, str]:
        """ADB cihaz bağlantısını kontrol eder ve durumu arayüze bildirir."""
        ok, serial, status_text = self.adb.check_connection()
        self._emit_stats(
            adb_connected=ok,
            adb_serial=serial,
            adb_status_text=status_text,
            simulation_mode=self.adb.simulation_mode,
        )
        return ok, serial, status_text

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    def start(self, simulation_mode: Optional[bool] = None) -> bool:
        """Bot döngüsünü arka plan thread'inde başlatır."""
        if self._running:
            if self._paused:
                self.resume()
            return True

        if simulation_mode is not None:
            self.adb.simulation_mode = simulation_mode
        else:
            ok, _, _ = self.adb.check_connection()
            if not ok and not self.adb.simulation_mode:
                self.log(self._t("bot_log_sim_fallback"))
                self.adb.simulation_mode = True

        self.refresh_adb_status()
        with self._lock:
            self._running = True
            self._paused = False
            self._uptime_accumulated_sec = 0.0
            self._uptime_segment_started_at = time.monotonic()
        self._in_active_battle = False
        self._returning_home = False
        self._battle_4x_clicked = False
        self._battle_loot_recorded = False
        self._battle_initial_enemy_loot = None
        self._consecutive_zoom_failures = 0
        self._force_precision_zoom = False
        self._hero_deploy_completed_at = None
        self._siege_deployed_in_battle = False
        self._battle_had_star = False
        self._battle_deploy_finished_at = None
        self.marginal_tracker.reset()
        self._stop_event.clear()

        wall_m = self.cfg.get_wall_threshold_millions()
        wall_batch = self.cfg.get_max_walls_per_batch()
        wall_eff = self.cfg.get_effective_wall_batch_limit()
        wall_batch_str = (
            self._t("wall_limit_unlimited", max_w=wall_eff)
            if wall_batch == 0
            else self._t("wall_limit_per_round", val=wall_batch)
        )
        wall_pref = str(self.cfg.get("wall_resource_pref", "both"))
        wall_label = (
            f"{self._t('state_on')} ({wall_m}M, {wall_batch_str}, {wall_pref})"
            if self.cfg.get("auto_wall_upgrade")
            else self._t("state_off")
        )
        army_key, army_profile = self._get_army_profile()
        army_disp = translate_army_label(self._lang(), army_key, str(army_profile["label"]))
        min_total_loot = self.cfg.get_min_total_loot()
        ee_sec = self.cfg.get_early_exit_sec()
        ee_mode = self.cfg.get_early_exit_star_mode()
        smart_ee = self.cfg.get_smart_early_exit()
        star_short = self._t("ee_star_short" if ee_mode == "wait_one_star" else "ee_instant_short")
        if smart_ee:
            ee_label = (
                self._t("ee_pill_smart_cap", sec=ee_sec, star=star_short)
                if ee_sec > 0
                else self._t("ee_pill_smart_nocap", star=star_short)
            )
        elif ee_sec > 0:
            ee_label = self._t("ee_desc_active", sec=ee_sec, mode=star_short)
        else:
            ee_label = self._t("state_off")
        self.log(
            self._t(
                "bot_log_started",
                army_label=army_disp,
                army_key=army_key,
                troop_count=army_profile["default_troop_count"],
                min_tot=min_total_loot,
                wall_label=wall_label,
                ee_label=ee_label,
                source=translate_adb_status(self._lang(), str(self.stats["adb_status_text"])),
            )
        )
        self._emit_stats(bot_status="Çalışıyor")

        self._worker_thread = threading.Thread(
            target=self._run_loop,
            name="LootingenBotWorker",
            daemon=True,
        )
        self._worker_thread.start()
        return True

    def pause(self) -> None:
        """Çalışan bot döngüsünü duraklatır."""
        with self._lock:
            if not self._running or self._paused:
                return
            if self._uptime_segment_started_at is not None:
                self._uptime_accumulated_sec += max(
                    0.0, time.monotonic() - self._uptime_segment_started_at
                )
                self._uptime_segment_started_at = None
            self._paused = True
        self._emit_stats(bot_status="Duraklatıldı")
        self.log(self._t("bot_log_paused", uptime=self.get_uptime_formatted()))

    def resume(self) -> None:
        """Duraklatılmış bot döngüsünü devam ettirir."""
        with self._lock:
            if not self._running or not self._paused:
                return
            self._paused = False
            self._uptime_segment_started_at = time.monotonic()
        self._emit_stats(bot_status="Çalışıyor")
        self.log(self._t("bot_log_resumed"))

    def toggle_pause(self) -> bool:
        """Duraklat / Devam Et geçişini yapar. Yeni paused durumunu döndürür."""
        if self._paused:
            self.resume()
        else:
            self.pause()
        return self._paused

    def stop(self) -> None:
        """Bot döngüsünü ve arka plandaki scrcpy süreçlerini güvenli şekilde sonlandırır."""
        with self._lock:
            was_running = self._running
            if self._uptime_segment_started_at is not None:
                self._uptime_accumulated_sec += max(
                    0.0, time.monotonic() - self._uptime_segment_started_at
                )
                self._uptime_segment_started_at = None
            self._running = False
            self._paused = False
        self._stop_event.set()
        self.adb.stop_scrcpy()
        if not was_running:
            self._emit_stats()
            return
        self._emit_stats(bot_status="Durduruldu")
        self.log(self._t("bot_log_stopped", uptime=self.get_uptime_formatted()))

    def _should_abort(self) -> bool:
        return not self._running or self._stop_event.is_set()

    def _wait_if_paused(self) -> bool:
        """Duraklatılmışsa çözülene veya durdurulana kadar bekler."""
        while self._paused and self._running and not self._stop_event.is_set():
            time.sleep(0.2)
        return self._should_abort()

    @staticmethod
    def _slot_center(slot_name: str, slot_x_shift: int = 0) -> Tuple[int, int]:
        x, y, w, h = TROOP_SLOTS[slot_name]
        return (x + int(slot_x_shift) + w // 2, y + h // 2)

    @staticmethod
    def _box_center(box: Tuple[int, int, int, int]) -> Tuple[int, int]:
        x, y, w, h = box
        return (x + w // 2, y + h // 2)

    def _get_army_profile(self) -> Tuple[str, Dict[str, Any]]:
        """Seçili ordu tipinin (`dragon` / `electro_dragon`) profilini döndürür."""
        army_key = str(self.cfg.get("army_type", "dragon"))
        if army_key not in ARMY_PROFILES:
            army_key = "dragon"
        return army_key, ARMY_PROFILES[army_key]

    @staticmethod
    def _sample_segment_evenly(
        p0: Tuple[int, int],
        p1: Tuple[int, int],
        count: int,
        edge_pad: float = 0.0,
    ) -> List[Tuple[int, int]]:
        """Bir doğru parçası boyunca tam eşit aralıklı `count` adet (x, y) noktası üretir."""
        if count <= 0:
            return []
        if count == 1:
            return [((p0[0] + p1[0]) // 2, (p0[1] + p1[1]) // 2)]
        pad = max(0.0, min(0.35, float(edge_pad)))
        pts: List[Tuple[int, int]] = []
        for idx in range(count):
            t = pad + (1.0 - 2.0 * pad) * (idx / float(count - 1))
            px = int(round(p0[0] + (p1[0] - p0[0]) * t))
            py = int(round(p0[1] + (p1[1] - p0[1]) * t))
            pts.append((px, py))
        return pts

    @classmethod
    def _compute_symmetric_wing_plan(
        cls,
        total_count: int,
        edge_pad: float = 0.0,
        nw_line: Tuple[Tuple[int, int], Tuple[int, int]] = TROOP_NW_LINE,
        ne_line: Tuple[Tuple[int, int], Tuple[int, int]] = TROOP_NE_LINE,
    ) -> Dict[str, Any]:
        """
        "Tek Köşeden Diğer Uca Ardışık/Lineer Süpürme" dağıtım planı üretir.
        - `nw_line` (Sol Köşe -> Üst Tepe Sol) boyunca eşit aralıklı noktalar üretilir.
        - `ne_line` (Sağ Köşe -> Üst Tepe Sağ) ters çevrilerek (Üst Tepe Sağ -> Sağ Köşe)
          devam ettirilir; böylece tüm birlikler dönüşümlü sağ-sol zikzak yapmadan
          TEK KÖŞEDEN başlayıp kesintisiz biçimde diğer uca doğru sırayla bırakılır
          (örn. 16 Ejderha -> 8 NW [sol köşe->tepe] + 8 NE [tepe->sağ köşe]).
        """
        n = max(1, int(total_count))
        if n == 1:
            pt = nw_line[0]
            return {
                "nw_points": [pt],
                "ne_points": [],
                "pairs": [],
                "singles": [pt],
                "ordered": [pt],
            }

        n_nw = (n + 1) // 2
        n_ne = n // 2
        # Tek sayıda (örn. 6+5) NE kanadına ufak kenar boşluğu vererek yayılımı dengeli tut
        ne_pad = max(edge_pad, 0.06) if n_ne < n_nw and n_ne >= 2 else edge_pad

        nw_pts = cls._sample_segment_evenly(nw_line[0], nw_line[1], n_nw, edge_pad=edge_pad)
        # NE kanadını üst tepeden sağ dış köşeye doğru sırala (kesintisiz soldan sağa süpürme)
        ne_pts_from_corner = cls._sample_segment_evenly(ne_line[0], ne_line[1], n_ne, edge_pad=ne_pad)
        ne_sweep = list(reversed(ne_pts_from_corner))

        ordered: List[Tuple[int, int]] = list(nw_pts) + ne_sweep

        pair_count = min(len(nw_pts), len(ne_pts_from_corner))
        pairs: List[Tuple[Tuple[int, int], Tuple[int, int]]] = [
            (nw_pts[i], ne_pts_from_corner[i]) for i in range(pair_count)
        ]
        singles: List[Tuple[int, int]] = list(nw_pts[pair_count:]) + list(ne_pts_from_corner[pair_count:])

        return {
            "nw_points": nw_pts,
            "ne_points": ne_sweep,
            "pairs": pairs,
            "singles": singles,
            "ordered": ordered,
        }

    @staticmethod
    def _enforce_min_spell_spacing(
        points: List[Tuple[int, int]],
        min_dist_px: float,
        bounds: Tuple[int, int, int, int],
        fixed_anchors: Optional[List[Tuple[int, int]]] = None,
        anchor_min_dist_px: Optional[float] = None,
        iterations: int = 24,
    ) -> List[Tuple[int, int]]:
        """
        Büyü koordinatlarının kendi aralarında ve sabit referans büyülerle (`fixed_anchors`)
        etki alanı (AoE) çakışması yapmaması için minimum piksel mesafesini iteratif olarak garanti eder.
        """
        if not points:
            return []
        x_min, y_min, x_max, y_max = bounds
        pts: List[List[float]] = [[float(px), float(py)] for px, py in points]
        anchors = [(float(ax), float(ay)) for ax, ay in (fixed_anchors or [])]
        a_min = float(anchor_min_dist_px if anchor_min_dist_px is not None else min_dist_px)

        for _ in range(max(1, iterations)):
            moved = False
            # 1) Kendi aralarında minimum mesafe (çift taraflı itme)
            for i in range(len(pts)):
                for j in range(i + 1, len(pts)):
                    dx = pts[j][0] - pts[i][0]
                    dy = pts[j][1] - pts[i][1]
                    dist = math.hypot(dx, dy)
                    if dist < min_dist_px:
                        if dist < 1e-3:
                            ux, uy = (1.0, 0.0) if (i + j) % 2 == 0 else (0.0, 1.0)
                        else:
                            ux, uy = dx / dist, dy / dist
                        push = 0.5 * (min_dist_px - dist) + 1.0
                        pts[i][0] = max(x_min, min(x_max, pts[i][0] - ux * push))
                        pts[i][1] = max(y_min, min(y_max, pts[i][1] - uy * push))
                        pts[j][0] = max(x_min, min(x_max, pts[j][0] + ux * push))
                        pts[j][1] = max(y_min, min(y_max, pts[j][1] + uy * push))
                        moved = True

            # 2) Sabit büyülerle (örn. Dondurma vs Öfke) çakışmama kontrolü
            if anchors:
                for i in range(len(pts)):
                    for ax, ay in anchors:
                        dx = pts[i][0] - ax
                        dy = pts[i][1] - ay
                        dist = math.hypot(dx, dy)
                        if dist < a_min:
                            if dist < 1e-3:
                                ux, uy = 0.0, 1.0
                            else:
                                ux, uy = dx / dist, dy / dist
                            push = (a_min - dist) + 1.5
                            pts[i][0] = max(x_min, min(x_max, pts[i][0] + ux * push))
                            pts[i][1] = max(y_min, min(y_max, pts[i][1] + uy * push))
                            moved = True

            if not moved:
                break

        return [(int(round(px)), int(round(py))) for px, py in pts]

    @classmethod
    def _compute_directional_spell_points(
        cls,
        troop_points: List[Tuple[int, int]],
        rage_count: int = 5,
        freeze_count: int = 1,
        rage_progress: float = 0.37,
        freeze_progress: float = 0.96,
        lateral_spread: int = 20,
    ) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]]]:
        """
        Büyüleri ejderhaların soldan sağa ilerleme hattı boyunca düzenli hizalanmış ve
        etki alanları (AoE) birbirine değmeyecek/çakışmayacak mesafede hesaplar.
        - Öfke büyüleri: Sol köşe -> Üst tepe -> Sağ köşe hattı boyunca orta-iç derinlikte
          sırayla konumlanır (komşu Öfke büyülerinin merkezleri >= SPELL_RAGE_MIN_SPACING_PX).
        - Dondurma büyüleri: Öfke kemerinin önündeki iç çekirdek savunmalarına (tüm Öfke
          büyüleriyle >= SPELL_FREEZE_MIN_SPACING_PX ayrık olacak şekilde) hizalanır.
        """
        if not troop_points:
            return list(SPELL_DEPLOY_POINTS[:rage_count]), list(
                SPELL_DEPLOY_POINTS[rage_count : rage_count + freeze_count]
            )

        cx, cy = VILLAGE_CORE_CENTER
        x_min, y_min, x_max, y_max = SPELL_CORE_BOUNDS

        def clamp_bounds(px: float, py: float) -> Tuple[int, int]:
            return (
                int(max(x_min, min(x_max, round(px)))),
                int(max(y_min, min(y_max, round(py)))),
            )

        nw_p0, nw_p1 = TROOP_NW_LINE
        ne_p0, ne_p1 = TROOP_NE_LINE
        apex = (float(cx), 0.5 * (nw_p1[1] + ne_p1[1]))

        def _perimeter_point(u: float) -> Tuple[float, float]:
            """u in [0, 1]: 0=sol dış köşe, 0.5=üst tepe, 1.0=sağ dış köşe."""
            uc = max(0.0, min(1.0, float(u)))
            if uc <= 0.5:
                t = uc * 2.0
                return (
                    nw_p0[0] + (apex[0] - nw_p0[0]) * t,
                    nw_p0[1] + (apex[1] - nw_p0[1]) * t,
                )
            t = (uc - 0.5) * 2.0
            return (
                apex[0] + (ne_p0[0] - apex[0]) * t,
                apex[1] + (ne_p0[1] - apex[1]) * t,
            )

        def _push_toward_core(ax: float, ay: float, depth_t: float) -> Tuple[int, int]:
            return clamp_bounds(ax + (cx - ax) * depth_t, ay + (cy - ay) * depth_t)

        # 1) Öfke büyülerini ejderha süpürme yönünde (soldan sağa) eşit aralıklı kemere yerleştir
        n_rage = max(1, int(rage_count))
        base_depth = max(0.32, min(0.46, float(rage_progress)))
        if n_rage == 1:
            u_vals = [0.50]
        elif n_rage == 5:
            # 5 Öfke için tam simetrik, çakışmasız (~256-270px aralıklı) soldan sağa hizalı kemer
            u_vals = [0.05, 0.26, 0.50, 0.74, 0.95]
        else:
            u_vals = [0.05 + 0.90 * (i / float(n_rage - 1)) for i in range(n_rage)]

        raw_rages: List[Tuple[int, int]] = []
        for u in u_vals:
            ax, ay = _perimeter_point(u)
            # Tepeye yaklaştıkça hafifçe daha içe (0.34 -> 0.39) yerleşerek dairesel/kemer hizasını koru
            center_weight = 1.0 - abs(2.0 * u - 1.0)
            depth_t = max(0.31, min(0.46, base_depth - 0.03 + 0.05 * center_weight))
            raw_rages.append(_push_toward_core(ax, ay, depth_t))

        rage_targets = cls._enforce_min_spell_spacing(
            raw_rages,
            min_dist_px=float(SPELL_RAGE_MIN_SPACING_PX),
            bounds=SPELL_CORE_BOUNDS,
        )
        # Soldan sağa süpürme sırasını koru
        rage_targets.sort(key=lambda pt: pt[0])

        # 2) Dondurma büyülerini Öfke kemerinin önündeki iç çekirdeğe çakışmasız yerleştir
        n_freeze = max(1, int(freeze_count))
        f_depth = max(0.84, min(1.02, float(freeze_progress)))
        raw_freezes: List[Tuple[int, int]] = []
        if n_freeze == 1:
            fx = float(cx)
            fy = apex[1] + (cy - apex[1]) * f_depth
            raw_freezes.append(clamp_bounds(fx, fy))
        else:
            span = min(460.0, float(SPELL_FREEZE_MIN_SPACING_PX) * (n_freeze - 1))
            fy = apex[1] + (cy - apex[1]) * f_depth
            for idx_f in range(n_freeze):
                frac = idx_f / float(n_freeze - 1) - 0.5
                raw_freezes.append(clamp_bounds(cx + span * frac, fy))

        freeze_targets = cls._enforce_min_spell_spacing(
            raw_freezes,
            min_dist_px=float(SPELL_FREEZE_MIN_SPACING_PX),
            bounds=SPELL_CORE_BOUNDS,
            fixed_anchors=rage_targets,
            anchor_min_dist_px=float(SPELL_FREEZE_MIN_SPACING_PX),
        )
        freeze_targets.sort(key=lambda pt: pt[0])

        return rage_targets, freeze_targets

    def _ensure_screen_touchable(
        self,
        frame: Optional[np.ndarray],
        allowed_states: Tuple[str, ...] = ("SCOUT", "BATTLE_ACTIVE"),
        context: str = "birlik_birakma",
    ) -> Tuple[bool, Optional[np.ndarray], str]:
        """
        Birlik bırakma öncesinde veya kritik grup sınırlarında ekranın dokunulabilir ve
        kilitli/pop-up altında olmadığını tek bir anlık kare analiziyle doğrular.
        Kilitli/engellenmişse hızlı 'boş alana tıkla' + 'geri tuşu' kurtarması uygular.
        """
        cur = frame if frame is not None else self.adb.capture_screen()
        if cur is None:
            return False, None, "UNKNOWN"

        chk = self.reader.check_screen_touchable(cur, allowed_states=allowed_states)
        if chk["touchable"]:
            return True, cur, str(chk["state"])

        if chk["state"] == "DISCONNECTED":
            self.log(self._t("bot_log_screen_guard_disc", context=context))
            return False, cur, "DISCONNECTED"

        # Hızlı kurtarma: önce güvenli boş alana tıkla, pop-up/modal varsa Geri tuşuna bas
        self.log(
            self._t(
                "bot_log_screen_guard_unready",
                context=context,
                reason=chk["reason"],
                state=chk["state"],
            )
        )
        if chk["reason"] == "modal_overlay" or chk["state"] not in allowed_states:
            self.adb.press_back(label=f"unlock_back_{context}")
        self.adb.tap_button(
            "safe_grass_tap",
            min_delay=0.06,
            max_delay=0.10,
            save_debug=False,
            base_frame=cur,
        )

        if self.adb.simulation_mode:
            return True, cur, str(chk["state"])

        recheck = self.adb.capture_screen()
        if recheck is None:
            return False, None, "UNKNOWN"
        chk2 = self.reader.check_screen_touchable(recheck, allowed_states=allowed_states)
        if chk2["touchable"]:
            self.log(self._t("bot_log_screen_guard_ok", context=context, state=chk2["state"]))
            return True, recheck, str(chk2["state"])

        self.log(
            self._t(
                "bot_log_screen_guard_locked",
                context=context,
                reason=chk2["reason"],
                state=chk2["state"],
            )
        )
        return False, recheck, str(chk2["state"])

    @staticmethod
    def _build_natural_troop_gaps_ms(
        count: int,
        wave_size: int = TROOP_DEPLOY_WAVE_SIZE,
    ) -> Tuple[List[int], float]:
        """
        Toplam asker dağıtımını önceki tempoya göre ~%40 daha seri (~4.2–6.2sn) ama hâlâ
        doğal ve akıcı bir ritme yayacak şekilde her dokunuş arası için bireysel rastgele
        jitter'lı bekleme süreleri (ms) üretir.
        """
        n = max(1, int(count))
        if n <= 1:
            return [], 0.25

        # 11 Elektro Ejder (~2.8–3.9sn), 16 Ejder (~3.0–4.15sn) — sıkı & akıcı sürü/kahraman/büyü sinerjisi
        lo_sec = TROOP_DEPLOY_TARGET_MIN_SEC + (0.20 if n >= 14 else 0.0)
        hi_sec = min(4.3, TROOP_DEPLOY_TARGET_MAX_SEC + (0.25 if n >= 14 else 0.0))
        target_sec = random.uniform(lo_sec, hi_sec)

        num_waves = max(1, (n + max(1, wave_size) - 1) // max(1, wave_size))
        est_overhead_sec = num_waves * 0.20 + (n * FAST_DEPLOY_HOLD_MS) / 1000.0
        gap_budget_ms = max(900.0, (target_sec - est_overhead_sec) * 1000.0)
        base_gap_ms = gap_budget_ms / float(n - 1)
        jitter = max(0.08, min(0.30, float(TROOP_DEPLOY_GAP_JITTER_RATIO)))

        gaps_ms: List[int] = []
        for _ in range(n - 1):
            factor = random.uniform(1.0 - jitter, 1.0 + jitter)
            g_ms = int(round(max(95.0, min(320.0, base_gap_ms * factor))))
            gaps_ms.append(g_ms)

        planned_sec = round(est_overhead_sec + sum(gaps_ms) / 1000.0, 2)
        return gaps_ms, planned_sec

    def deploy_event_troops_fast(
        self,
        slot_box: Tuple[int, int, int, int],
        *,
        count: int = EVENT_TROOP_COUNT,
        x1: int = TROOP_NW_LINE[0][0],
        x2: int = TROOP_NW_LINE[1][0],
        y1: int = TROOP_NW_LINE[0][1],
        y2: int = TROOP_NW_LINE[1][1],
        pattern: str = "sweep_ltr",
        apply_micro_jitter: bool = True,
        reverse: bool = False,
    ) -> Dict[str, Any]:
        """
        Etkinlik Askeri Modunda (`use_event_troop=True`) 30 Buz Yetisini seçilen 10 anti-ban
        pattern'ından biriyle mevcut NW+NE saldırı hattı boyunca ~2.5–3.5 sn içinde bırakır.
        - Dalgalı pattern'larda kısa ara nefesler (0.18–0.35 sn) uygulanır.
        - Tüm noktalar ±6–12 px mikro-sapma ve `(420, 140, 2020, 740)` sınırına sabitlenir.
        """
        t0 = time.monotonic()
        n = max(1, int(count))
        slot_pt = self._box_center(slot_box)
        eff_pattern = "sweep_rtl" if (reverse and pattern == "sweep_ltr") else pattern

        plan = self._compute_symmetric_wing_plan(
            total_count=n,
            edge_pad=0.02,
            nw_line=((x1, y1), (x2, y2)),
            ne_line=TROOP_NE_LINE,
        )
        waves = build_event_troop_waves(
            plan["ordered"],
            pattern=eff_pattern,
            count=n,
            wave_size=15,
            apply_jitter=apply_micro_jitter,
        )
        total_pts = sum(len(w.points) for w in waves)
        total_wave_pauses = sum(
            w.pause_after_sec for i, w in enumerate(waves) if i < len(waves) - 1
        )

        # ~2.5–3.5 sn toplam hedef süre (dalga nefesleri dahil) için akıcı ara boşluklar
        hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
        target_sec = random.uniform(EVENT_TROOP_DEPLOY_TARGET_MIN_SEC, EVENT_TROOP_DEPLOY_TARGET_MAX_SEC)
        overhead_sec = (FAST_DEPLOY_SLOT_PAUSE_MS / 1000.0) + (total_pts * hold_ms) / 1000.0 + total_wave_pauses
        gap_budget_ms = max(700.0, (target_sec - overhead_sec) * 1000.0)
        base_gap_ms = gap_budget_ms / float(max(1, total_pts - 1))
        all_gaps = [
            int(round(max(28.0, min(105.0, base_gap_ms * random.uniform(0.82, 1.18)))))
            for _ in range(max(0, total_pts - 1))
        ]

        markers: List[Tuple[int, int, str]] = []
        cursor = 0
        for wave_idx, wave in enumerate(waves, start=1):
            if self._should_abort() or self._wait_if_paused():
                break
            wave_pts = wave.points
            if not wave_pts:
                continue
            wave_len = len(wave_pts)
            intra_gaps = all_gaps[cursor : max(cursor, cursor + wave_len - 1)]

            if wave_idx == 1:
                seq_pts = [slot_pt] + wave_pts
                seq_gaps = [FAST_DEPLOY_SLOT_PAUSE_MS] + intra_gaps
                raw = self.adb.tap_series_async(
                    seq_pts,
                    jitter_px=2,
                    hold_ms=hold_ms,
                    label_prefix="IY",
                    slot_pause_indices=[0],
                    slot_pause_ms=FAST_DEPLOY_SLOT_PAUSE_MS,
                    per_gap_delays_ms=seq_gaps,
                )
                wave_markers = raw[1:]
            else:
                wave_markers = self.adb.tap_series_async(
                    wave_pts,
                    jitter_px=2,
                    hold_ms=hold_ms,
                    label_prefix=f"IYw{wave_idx}_",
                    per_gap_delays_ms=intra_gaps,
                )

            for offset, (mx, my, _) in enumerate(wave_markers, start=cursor + 1):
                markers.append((mx, my, f"IY{offset}"))
            cursor += wave_len

            if wave_idx < len(waves) and not self.adb.simulation_mode:
                if wave.pause_after_sec > 0.0:
                    if self._sleep_interruptible(wave.pause_after_sec):
                        break
                else:
                    if self._sleep_interruptible(random.uniform(0.05, 0.09)):
                        break

        coords = [(mx, my) for mx, my, _ in markers]
        elapsed = round(time.monotonic() - t0, 3)
        self.log(
            self._t(
                "bot_log_deploy_yeti",
                pattern=eff_pattern,
                placed=len(markers),
                total=n,
                waves=len(waves),
                elapsed=elapsed,
            )
        )
        return {
            "ok": True,
            "markers": markers,
            "coords": coords,
            "elapsed_sec": elapsed,
            "slot_point": slot_pt,
            "pattern": eff_pattern,
            "waves": len(waves),
        }

    def deploy_troops_fast(
        self,
        troop_type: str,
        count: int,
        x1: int,
        x2: int,
        y1: int,
        y2: int,
        *,
        dual_wing_symmetric: bool = True,
        edge_pad: float = 0.0,
        slot_name: str = "slot_1_main_troop",
        slot_box_override: Optional[Tuple[int, int, int, int]] = None,
        current_frame: Optional[np.ndarray] = None,
        pattern: str = "sweep_ltr",
        apply_micro_jitter: bool = True,
    ) -> Dict[str, Any]:
        """
        Köyün ÜST tarafında (NW + NE) kalibre edilmiş güvenli sınırları bozmadan, seçilen 10
        anti-ban pattern'dan biri (`sweep_ltr`, `sweep_rtl`, `funnel_first`, `center_out`,
        `split_wave`, `pincer_in`, `left_heavy`, `right_heavy`, `triple_clusters`, `zigzag_sweep`)
        ve clamped ±6–12 px mikro-sapma ile birlik dağıtım motoru.
        """
        t0 = time.monotonic()
        n = max(1, int(count))

        touch_ok, checked_frame, touch_state = self._ensure_screen_touchable(
            current_frame,
            allowed_states=("SCOUT", "BATTLE_ACTIVE"),
            context=f"deploy_{troop_type}",
        )
        if not touch_ok:
            return {
                "ok": False,
                "aborted_state": touch_state,
                "markers": [],
                "coords": [],
                "elapsed_sec": round(time.monotonic() - t0, 3),
                "frame": checked_frame,
                "nw_count": 0,
                "ne_count": 0,
                "gaps_ms": [],
                "pattern": pattern,
            }

        slot_pt = (
            self._box_center(slot_box_override)
            if slot_box_override is not None
            else self._slot_center(slot_name)
        )
        label_prefix = "ED" if troop_type == "electro_dragon" else "D"

        if dual_wing_symmetric:
            plan = self._compute_symmetric_wing_plan(
                total_count=n,
                edge_pad=edge_pad,
                nw_line=((x1, y1), (x2, y2)),
                ne_line=TROOP_NE_LINE,
            )
            ordered_pts: List[Tuple[int, int]] = list(plan["ordered"])
            nw_cnt = len(plan["nw_points"])
            ne_cnt = len(plan["ne_points"])
        else:
            ordered_pts = self._sample_segment_evenly((x1, y1), (x2, y2), n, edge_pad=edge_pad)
            nw_cnt = len(ordered_pts)
            ne_cnt = 0

        wave_size = max(2, int(TROOP_DEPLOY_WAVE_SIZE))
        waves = build_troop_pattern_waves(
            ordered_pts,
            pattern=pattern,
            wave_size=wave_size,
            apply_jitter=apply_micro_jitter,
        )
        total_pts = sum(len(w.points) for w in waves)
        gaps_ms, planned_sec = self._build_natural_troop_gaps_ms(total_pts, wave_size=wave_size)
        min_g = min(gaps_ms) if gaps_ms else 0
        max_g = max(gaps_ms) if gaps_ms else 0

        self.log(
            self._t(
                "bot_log_deploy_start",
                troop=troop_type,
                pattern=pattern,
                total=total_pts,
                nw=nw_cnt,
                ne=ne_cnt,
                waves=len(waves),
                planned=planned_sec,
                min_g=min_g,
                max_g=max_g,
            )
        )

        markers: List[Tuple[int, int, str]] = []
        cursor = 0
        for wave_idx, wave in enumerate(waves, start=1):
            if self._should_abort() or self._wait_if_paused():
                break
            wave_pts = wave.points
            if not wave_pts:
                continue
            wave_len = len(wave_pts)
            intra_gaps = gaps_ms[cursor : max(cursor, cursor + wave_len - 1)]

            wave_hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
            if wave_idx == 1:
                seq_pts = [slot_pt] + wave_pts
                seq_gaps = [FAST_DEPLOY_SLOT_PAUSE_MS] + intra_gaps
                raw = self.adb.tap_series_async(
                    seq_pts,
                    jitter_px=2,
                    hold_ms=wave_hold_ms,
                    label_prefix=f"{label_prefix}w1_",
                    slot_pause_indices=[0],
                    slot_pause_ms=FAST_DEPLOY_SLOT_PAUSE_MS,
                    per_gap_delays_ms=seq_gaps,
                )
                wave_markers = raw[1:]
            else:
                wave_markers = self.adb.tap_series_async(
                    wave_pts,
                    jitter_px=2,
                    hold_ms=wave_hold_ms,
                    label_prefix=f"{label_prefix}w{wave_idx}_",
                    per_gap_delays_ms=intra_gaps,
                )

            for offset, (mx, my, _) in enumerate(wave_markers, start=cursor + 1):
                markers.append((mx, my, f"{label_prefix}{offset}"))

            cursor += wave_len

            # Bir sonraki dalga varsa pattern özel beklemesini (örn. 0.8–1.2 sn) veya normal dalga aralığını uygula
            if wave_idx < len(waves) and not self.adb.simulation_mode:
                if wave.pause_after_sec > 0.0:
                    if self._sleep_interruptible(wave.pause_after_sec):
                        break
                else:
                    inter_idx = cursor - 1
                    inter_sec = (
                        gaps_ms[inter_idx] / 1000.0
                        if 0 <= inter_idx < len(gaps_ms)
                        else random.uniform(0.28, 0.45)
                    )
                    adjusted_sec = max(0.05, inter_sec - 0.12)
                    if self._sleep_interruptible(adjusted_sec):
                        break

        elapsed = round(time.monotonic() - t0, 3)
        coords = [(mx, my) for mx, my, _ in markers]
        self.log(
            self._t(
                "bot_log_deploy_done",
                troop=troop_type,
                pattern=pattern,
                placed=len(markers),
                total=n,
                elapsed=elapsed,
            )
        )
        return {
            "ok": True,
            "aborted_state": "BATTLE_ACTIVE",
            "markers": markers,
            "coords": coords,
            "elapsed_sec": elapsed,
            "frame": checked_frame,
            "nw_count": nw_cnt,
            "ne_count": ne_cnt,
            "gaps_ms": gaps_ms,
            "pattern": pattern,
        }

    def _siege_slot_tap_point(self, slot_x_shift: int = 0) -> Tuple[int, int]:
        """
        Slot 2 (Kuşatma Makinesi; etkinlik modunda +1 kaydırılarak Slot 3) için alt yarıdaki
        yeşil değiştirme oklarına (`⬇⬆`, y=1024..1055) değmeden güvenli üst-orta dokunma
        noktasını `(731 + slot_x_shift, 976)` döndürür.
        """
        x, y, w, h = TROOP_SLOTS["slot_2_siege"]
        return (x + int(slot_x_shift) + w // 2, y + int(round(h * 0.36)))

    def deploy_heroes_fast(
        self,
        siege_point: Tuple[int, int] = SIEGE_DEPLOY_POINT,
        hero_points: Optional[List[Tuple[int, int]]] = None,
        *,
        hero_slots: Optional[List[str]] = None,
        siege_timing: str = "before_heroes",
        siege_insert_index: int = 0,
        apply_micro_jitter: bool = True,
        slot_x_shift: int = 0,
    ) -> Dict[str, Any]:
        """
        Ana birliklerin hemen ardından Kuşatma Makinesi (Slot 2) + 4 Kahramanı
        (Slot 3..6) seçilen anti-ban kombinasyonuna göre (karıştırılmış kahraman sırası,
        `before_heroes` veya `mid_heroes` kuşatma zamanlaması; kahraman ±6–12 px, kuşatma ±4–6 px)
        insansı ve güvenilir aralıklarla bırakır.
        - Kuşatma Makinesi (Slot 2) her iki zamanlamada da savaş başına KESİNLİKLE
          YALNIZCA 1 KEZ seçilip 1 KEZ bırakılır (`_siege_deployed_in_battle` koruması).
        """
        t0 = time.monotonic()
        pts = list(hero_points) if hero_points else list(HERO_DEPLOY_POINTS)
        raw_hero_slots = list(hero_slots) if hero_slots else [
            "slot_3_hero_1",
            "slot_4_hero_2",
            "slot_5_hero_3",
            "slot_6_hero_4",
        ]
        safe_hero_slots = [s for s in raw_hero_slots if s != "slot_2_siege" and "siege" not in s.lower()]
        hero_pairs = list(zip(safe_hero_slots, pts))

        deployed_slots: Set[str] = set()
        unit_seq: List[Tuple[int, int]] = []
        drop_index_tags: List[Tuple[int, str]] = []
        per_gaps: List[int] = []

        # Kuşatma makinesi ekleme sırasını belirle (`before_heroes` -> 0, `mid_heroes` -> 1..len-1)
        if siege_timing == "mid_heroes" and len(hero_pairs) >= 2:
            insert_at = max(1, min(len(hero_pairs) - 1, int(siege_insert_index)))
        else:
            insert_at = 0

        siege_dropped = False
        siege_target_final: Optional[Tuple[int, int]] = None

        def _append_siege_once() -> None:
            nonlocal siege_dropped, siege_target_final
            if siege_dropped or self._siege_deployed_in_battle or "slot_2_siege" in deployed_slots or not siege_point:
                return
            deployed_slots.add("slot_2_siege")
            siege_target_final = apply_siege_jitter(siege_point, enabled=apply_micro_jitter)
            unit_seq.append(self._siege_slot_tap_point(slot_x_shift=slot_x_shift))
            per_gaps.append(random.randint(SIEGE_SLOT_PAUSE_MIN_MS, SIEGE_SLOT_PAUSE_MAX_MS))
            drop_index_tags.append((len(unit_seq), "Siege"))
            unit_seq.append(siege_target_final)
            per_gaps.append(
                random.randint(HERO_DEPLOY_INTER_TAP_MIN_MS, HERO_DEPLOY_INTER_TAP_MAX_MS)
            )
            siege_dropped = True

        for h_idx, (h_slot, h_pt) in enumerate(hero_pairs):
            if h_idx == insert_at:
                _append_siege_once()
            if h_slot in deployed_slots or h_slot == "slot_2_siege":
                continue
            deployed_slots.add(h_slot)
            drop_pt = apply_playfield_jitter(h_pt, enabled=apply_micro_jitter)
            unit_seq.append(self._slot_center(h_slot, slot_x_shift=slot_x_shift))
            per_gaps.append(random.randint(HERO_SLOT_PAUSE_MIN_MS, HERO_SLOT_PAUSE_MAX_MS))
            drop_index_tags.append((len(unit_seq), f"H{h_idx + 1}"))
            unit_seq.append(drop_pt)
            per_gaps.append(
                random.randint(HERO_DEPLOY_INTER_TAP_MIN_MS, HERO_DEPLOY_INTER_TAP_MAX_MS)
            )

        # Eğer hiç kahraman yoksa yine de kuşatmayı 1 kez bırak
        if not siege_dropped and insert_at >= len(hero_pairs):
            _append_siege_once()

        # Son öğeden sonraki fazla gap'i kırp (len(per_gaps) == len(unit_seq) - 1)
        if len(per_gaps) >= len(unit_seq):
            per_gaps = per_gaps[: max(0, len(unit_seq) - 1)]

        hero_hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
        raw_taps = self.adb.tap_series_async(
            unit_seq,
            jitter_px=2,
            hold_ms=hero_hold_ms,
            label_prefix="HU",
            slot_pause_indices=None,
            slot_pause_ms=FAST_DEPLOY_SLOT_PAUSE_MS,
            per_gap_delays_ms=per_gaps,
        )
        if siege_dropped:
            self._siege_deployed_in_battle = True

        self._hero_deploy_completed_at = time.monotonic()
        markers: List[Tuple[int, int, str]] = []
        for drop_i, tag in drop_index_tags:
            if drop_i < len(raw_taps):
                djx, djy, _ = raw_taps[drop_i]
                markers.append((djx, djy, tag))

        elapsed = round(time.monotonic() - t0, 3)
        siege_txt = (
            f"Kuşatma 1x ({siege_timing} @ {siege_target_final})"
            if siege_dropped
            else "Kuşatma zaten bırakıldı (atlandı)"
        )
        self.log(
            self._t(
                "bot_log_heroes_siege",
                siege=siege_txt,
                heroes=len(safe_hero_slots),
                elapsed=elapsed,
                gaps=per_gaps,
            )
        )
        return {
            "markers": markers,
            "deployed_slots": deployed_slots,
            "elapsed_sec": elapsed,
            "hero_slots": safe_hero_slots,
        }

    def activate_hero_abilities(
        self,
        hero_slots: Optional[List[str]] = None,
        delay_target_sec: Optional[float] = None,
        *,
        slot_x_shift: int = 0,
    ) -> Dict[str, Any]:
        """
        Kahramanlar sahaya indikten kısa bir yerleşim/hedef alma gecikmesinin (1.6–2.8sn)
        ardından, büyülerle çakışmadan yalnızca kahraman yeteneklerini (Slot 3..6)
        insansı jitter'lı aralıklarla sırayla tetikler.
        Kuşatma Makinesi (Slot 2) kesinlikle bu döngüden hariç tutulur.
        """
        raw_slots = list(hero_slots) if hero_slots else [
            "slot_3_hero_1",
            "slot_4_hero_2",
            "slot_5_hero_3",
            "slot_6_hero_4",
        ]
        # Kuşatma Makinesi slotunun (slot_2_siege) erken patlatılmaması için kesin filtre
        slots = [s for s in raw_slots if s != "slot_2_siege" and "siege" not in s.lower()]
        target_delay = (
            float(delay_target_sec)
            if delay_target_sec is not None
            else random.uniform(HERO_ABILITY_DELAY_MIN_SEC, HERO_ABILITY_DELAY_MAX_SEC)
        )

        waited_sec = 0.0
        if self._hero_deploy_completed_at is not None and not self.adb.simulation_mode:
            since_heroes = time.monotonic() - self._hero_deploy_completed_at
            remaining = max(0.0, target_delay - since_heroes)
            if remaining > 0.05:
                waited_sec = round(remaining, 2)
                if self._sleep_interruptible(remaining):
                    return {
                        "activated": False,
                        "count": 0,
                        "since_heroes_sec": round(since_heroes, 2),
                        "gaps_ms": [],
                    }

        t0 = time.monotonic()
        since_heroes_actual = (
            round(time.monotonic() - self._hero_deploy_completed_at, 2)
            if self._hero_deploy_completed_at is not None
            else round(target_delay, 2)
        )
        ability_pts = [self._slot_center(s, slot_x_shift=slot_x_shift) for s in slots]
        ability_gaps = [
            random.randint(HERO_ABILITY_INTER_TAP_MIN_MS, HERO_ABILITY_INTER_TAP_MAX_MS)
            for _ in range(max(0, len(ability_pts) - 1))
        ]

        ability_hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
        self.adb.tap_series_async(
            ability_pts,
            jitter_px=4,
            hold_ms=ability_hold_ms,
            label_prefix="AB",
            per_gap_delays_ms=ability_gaps,
        )

        elapsed = round(time.monotonic() - t0, 3)
        self.log(
            self._t(
                "bot_log_hero_abilities",
                since=since_heroes_actual,
                waited=waited_sec,
                count=len(slots),
            )
        )
        return {
            "activated": True,
            "count": len(slots),
            "since_heroes_sec": since_heroes_actual,
            "waited_sec": waited_sec,
            "gaps_ms": ability_gaps,
            "elapsed_sec": elapsed,
        }

    def _execute_attack_sequence(
        self,
        scout_frame: Optional[np.ndarray] = None,
    ) -> Tuple[bool, Optional[np.ndarray]]:
        """
        Görsel doğrulamalı, üst-köy odaklı, doğal ritimli ve planlı yetenek tetiklemeli saldırı motoru:
        1) Görsel doğrulamalı Pinch-Zoom (`adb.zoom_out(verify_visual=True)`):
           Ardışık 2 denemede başarısız olursa asker harcamadan köye dönüp sıfırdan dener.
        2) Pinch-Zoom hemen ardından kamerayı köyün ÜST tarafına kaydırır (`adb.pan_camera_to_top()`).
        3) `deploy_troops_fast()`: Köyün üst NW + NE hatlarından dış köşeden merkeze doğru
           ~6–10 saniyelik doğal ve hafif jitter'lı ritimde tüm ana birlikleri indirir.
        4) `deploy_heroes_fast()`: Ana birliklerin hemen ardından Kuşatma + 4 Kahramanı
           üst cepheden merkeze odaklı bırakır.
        5) İç çekirdek Öfke + Dondurma büyülerini köy merkezine (`VILLAGE_CORE_CENTER`) bırakır.
        6) `activate_hero_abilities()`: Kahramanlar indikten ~1.5–2.6sn sonra, büyülerle
           çakışmadan 4 kahraman yeteneğini sırayla aktif eder.
        7) Sonda TEK bir birleşik `screencap` ile Slot 1 kalan birlik kontrolü ve özet haritası alır.
        Dönüş: `(saldiri_gerceklesti_mi, guncel_kare_varsa)`
        """
        if self._should_abort():
            return False, None

        deploy_t0 = time.monotonic()
        save_debug_live = bool(self.cfg.get("save_debug_live", True))
        army_key, army_profile = self._get_army_profile()
        army_label = str(army_profile["label"])
        troop_name = str(army_profile["troop_name"])
        profile_backup_pts: List[Tuple[int, int]] = list(army_profile["backup_points"])
        flank_edge_pad = float(army_profile.get("flank_edge_pad", 0.0))

        # Seçili ordu profilinin tam birlik adedini kullan (Ejderha=16 [8 NW + 8 NE], Elektro Ejder=11 [6 NW + 5 NE])
        troop_count = int(army_profile["default_troop_count"])

        # Anti-Ban çoklu saldırı kombinasyonunu (10 pattern × 24 kahraman × 2 büyü × 2 kuşatma = 960) seç
        attack_plan = self.pattern_planner.next_plan(
            randomize=self.cfg.get_randomize_attack_pattern()
        )
        self._current_battle_pattern = attack_plan.pattern
        self._current_battle_exit_reason = "natural"
        self.log(attack_plan.format_log_line(lang=self._lang()))

        self._battle_4x_clicked = False
        self._siege_deployed_in_battle = False
        self._battle_had_star = False
        self._emit_stats(
            bot_status=f"Kamera Uzaklaştırılıyor ({army_label})",
            last_pattern=attack_plan.pattern,
        )

        # 1. İKİ PARMAKLI PINCH-IN UZAKLAŞTIRMA (Doğrulanmazsa 1 kez daha dener, takılmadan devam eder)
        use_precision_zoom = self._force_precision_zoom
        self.log(
            self._t(
                "bot_log_attack_zoom",
                army=translate_army_label(self._lang(), army_key, army_label),
                precision=self._t("state_on" if use_precision_zoom else "state_off"),
            )
        )
        zoomed_frame = self.adb.zoom_out(
            passes=2,
            reason="pre_attack_zoom_out",
            save_debug=False,
            before_frame=scout_frame,
            capture_after=True,
            verify_visual=True,
            max_attempts=2,
            high_precision=use_precision_zoom,
        )
        zoom_info = dict(self.adb.last_zoom_info)

        if not zoom_info.get("verified", False) and not self.adb.simulation_mode:
            self._consecutive_zoom_failures += 1
            self._force_precision_zoom = True
            self.log(
                self._t(
                    "bot_log_camera_warn",
                    attempts=zoom_info.get("attempts", 1),
                    reason=zoom_info.get("reason", "unknown"),
                )
            )
        else:
            self._consecutive_zoom_failures = 0
            self._force_precision_zoom = False

        if self._should_abort() or self._wait_if_paused():
            return False, None

        # 1b. PİNCH-ZOOM SONRASI EKRANI KÖYÜN ÜST TARAFINA KAYDIR
        self.adb.pan_camera_to_top(save_debug=False)

        pre_deploy_frame = zoomed_frame if zoomed_frame is not None else scout_frame
        self._emit_stats(bot_status=f"Saldırıda ({army_label})")

        # 1c. ETKİNLİK ASKERİ MODU (Buz Yetisi x30): Slot 1/2 tespiti ve +1 slot kaydırması
        use_event_troop = self.cfg.get_use_event_troop()
        slot_x_shift = 0
        dragon_slot_box: Optional[Tuple[int, int, int, int]] = None
        event_markers: List[Tuple[int, int, str]] = []
        (nw_x1, nw_y1), (nw_x2, nw_y2) = TROOP_NW_LINE

        if use_event_troop:
            detect_frame = (
                self.adb.capture_screen(min_timestamp=time.monotonic())
                if not self.adb.simulation_mode
                else pre_deploy_frame
            )
            if detect_frame is None:
                detect_frame = pre_deploy_frame
            if detect_frame is not None:
                pre_deploy_frame = detect_frame

            # Dokunulabilirlik doğrulaması (bağlantı kopması/pop-up koruması)
            touch_ok, checked_ev_frame, _ = self._ensure_screen_touchable(
                pre_deploy_frame,
                allowed_states=("SCOUT", "BATTLE_ACTIVE"),
                context="deploy_event_yeti",
            )
            if not touch_ok:
                return False, checked_ev_frame
            if checked_ev_frame is not None:
                pre_deploy_frame = checked_ev_frame

            ev_slots = self.reader.detect_event_troop_slots(pre_deploy_frame)
            yeti_slot = int(ev_slots["yeti_slot"])
            dragon_slot = int(ev_slots["dragon_slot"])
            yeti_slot_box = ev_slots["yeti_box"]
            dragon_slot_box = ev_slots["dragon_box"]
            slot_x_shift = EVENT_TROOP_SLOT_STEP_PX
            event_pattern = self.pattern_planner.next_event_pattern(
                randomize=attack_plan.randomized
            )
            fallback_note = "" if ev_slots["confident"] else " [varsayılan]"
            self.log(
                self._t(
                    "bot_log_event_slots",
                    yeti_slot=yeti_slot,
                    yeti_cnt=EVENT_TROOP_COUNT,
                    yeti_pat=event_pattern,
                    troop=troop_name,
                    dragon_slot=dragon_slot,
                    dragon_cnt=troop_count,
                    dragon_pat=attack_plan.pattern,
                )
            )

            # 2a. ÖNCE 30 BUZ YETİSİ (Bağımsız 10 anti-ban pattern'ıyla NW+NE ön cepheye yayılım)
            yeti_res = self.deploy_event_troops_fast(
                slot_box=yeti_slot_box,
                count=EVENT_TROOP_COUNT,
                x1=nw_x1,
                x2=nw_x2,
                y1=nw_y1,
                y2=nw_y2,
                pattern=event_pattern,
                apply_micro_jitter=attack_plan.randomized,
            )
            event_markers = list(yeti_res["markers"])

            if self._should_abort() or self._wait_if_paused():
                return True, None

        # 2. SEÇİLEN ANTI-BAN PATTERN İLE KÖYÜN ÜST TARAFINA SİMETRİK BİRLİK DAĞITIMI
        troop_res = self.deploy_troops_fast(
            troop_type=army_key,
            count=troop_count,
            x1=nw_x1,
            x2=nw_x2,
            y1=nw_y1,
            y2=nw_y2,
            dual_wing_symmetric=True,
            edge_pad=flank_edge_pad,
            slot_name="slot_1_main_troop",
            slot_box_override=dragon_slot_box,
            current_frame=pre_deploy_frame,
            pattern=attack_plan.pattern,
            apply_micro_jitter=attack_plan.randomized,
        )
        if not troop_res["ok"]:
            return False, troop_res.get("frame")

        deployed_markers: List[Tuple[int, int, str]] = event_markers + list(troop_res["markers"])
        deployed_troop_coords: List[Tuple[int, int]] = list(troop_res["coords"])

        if self._should_abort() or self._wait_if_paused():
            return True, None

        # 3. KAHRAMAN & KUŞATMA DESTEĞİ (Karıştırılmış kahraman sırası + seçili kuşatma zamanlaması, 1x garanti)
        hero_res = self.deploy_heroes_fast(
            siege_point=SIEGE_DEPLOY_POINT,
            hero_points=HERO_DEPLOY_POINTS,
            hero_slots=attack_plan.hero_slots,
            siege_timing=attack_plan.siege_timing,
            siege_insert_index=attack_plan.siege_insert_index,
            apply_micro_jitter=attack_plan.randomized,
            slot_x_shift=slot_x_shift,
        )
        hero_markers: List[Tuple[int, int, str]] = list(hero_res["markers"])
        hero_slots: List[str] = list(hero_res["hero_slots"])

        if self._should_abort() or self._wait_if_paused():
            return True, None

        # 4. ÇAKIŞMASIZ (NON-OVERLAPPING AoE) HİZALI BÜYÜ YAYILIMI (LTR/RTL yön + clamped ±6–12 px sapma)
        rage_points, freeze_points = self._compute_directional_spell_points(
            troop_points=deployed_troop_coords,
            rage_count=5,
            freeze_count=1,
            rage_progress=float(army_profile.get("rage_progress", 0.37)),
            freeze_progress=float(army_profile.get("freeze_progress", 0.96)),
            lateral_spread=int(army_profile.get("spell_lateral_spread", 20)),
        )
        if attack_plan.spell_direction == "RTL":
            rage_points = list(reversed(rage_points))
            freeze_points = list(reversed(freeze_points))
        rage_points = [
            apply_playfield_jitter(pt, enabled=attack_plan.randomized) for pt in rage_points
        ]
        freeze_points = [
            apply_playfield_jitter(pt, enabled=attack_plan.randomized) for pt in freeze_points
        ]
        all_sp = rage_points + freeze_points
        min_sp_dist = min(
            (
                math.hypot(all_sp[i][0] - all_sp[j][0], all_sp[i][1] - all_sp[j][1])
                for i in range(len(all_sp))
                for j in range(i + 1, len(all_sp))
            ),
            default=0.0,
        )
        sp1_x, sp1_y = self._slot_center("slot_7_spell_1", slot_x_shift=slot_x_shift)
        sp2_x, sp2_y = self._slot_center("slot_8_spell_2", slot_x_shift=slot_x_shift)
        combined_spell_seq: List[Tuple[int, int]] = (
            [(sp1_x, sp1_y)] + rage_points + [(sp2_x, sp2_y)] + freeze_points
        )
        spell_slot_pauses = {0, 1 + len(rage_points)}
        spell_gaps = [
            random.randint(SPELL_SLOT_PAUSE_MIN_MS, SPELL_SLOT_PAUSE_MAX_MS)
            if idx in spell_slot_pauses
            else random.randint(SPELL_DEPLOY_INTER_TAP_MIN_MS, SPELL_DEPLOY_INTER_TAP_MAX_MS)
            for idx in range(len(combined_spell_seq) - 1)
        ]
        self.log(
            self._t(
                "bot_log_spells",
                army=translate_army_label(self._lang(), army_key, army_label),
                direction=attack_plan.spell_direction,
                rage=rage_points,
                freeze=freeze_points,
                min_dist=min_sp_dist,
                gaps=spell_gaps,
            )
        )
        spell_hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
        spell_taps = self.adb.tap_series_async(
            combined_spell_seq,
            jitter_px=2,
            hold_ms=spell_hold_ms,
            label_prefix="SP",
            slot_pause_indices=None,
            slot_pause_ms=FAST_DEPLOY_SLOT_PAUSE_MS,
            per_gap_delays_ms=spell_gaps,
        )
        spell_markers: List[Tuple[int, int, str]] = []
        r_end = 1 + len(rage_points)
        for r_idx, (jx, jy, _) in enumerate(spell_taps[1:r_end], start=1):
            spell_markers.append((jx, jy, f"R{r_idx}"))
        for f_idx, (fx, fy, _) in enumerate(spell_taps[r_end + 1 :], start=1):
            spell_markers.append((fx, fy, f"F{f_idx}"))

        if self._should_abort() or self._wait_if_paused():
            return True, None

        # 5. KAHRAMAN YETENEKLERİNİ PLANLI ZAMANLAMAYLA AKTİF ET (Kuşatma hariç; etkinlikte +1 kaydırılır)
        ability_res = self.activate_hero_abilities(
            hero_slots=hero_slots,
            slot_x_shift=slot_x_shift,
        )

        # 6. TEK BİRLEŞİK DOĞRULAMA KARESİ (Yalnızca ana Ejderha slotu kalan asker kontrolü;
        #    Kuşatma Makinesine erken patlatma riskine karşı bir daha kesinlikle dokunulmaz)
        s1_x, s1_y = (
            self._box_center(dragon_slot_box)
            if dragon_slot_box is not None
            else self._slot_center("slot_1_main_troop")
        )
        verify_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
        if verify_frame is not None and not self.adb.simulation_mode:
            post_chk = self.reader.check_screen_touchable(
                verify_frame, allowed_states=("BATTLE_ACTIVE", "SCOUT", "BATTLE_END")
            )
            if post_chk["state"] == "DISCONNECTED":
                return True, verify_frame
            if not post_chk["touchable"]:
                _, verify_frame, _ = self._ensure_screen_touchable(
                    verify_frame,
                    allowed_states=("BATTLE_ACTIVE", "SCOUT", "BATTLE_END"),
                    context="post_deploy_verify",
                )

            if verify_frame is not None:
                s1_status = self.reader.get_slot_status(
                    verify_frame,
                    "slot_1_main_troop",
                    slot_box=dragon_slot_box,
                )
                if s1_status["active"]:
                    self.log(
                        self._t(
                            "bot_log_slot1_leftover",
                            army=translate_army_label(self._lang(), army_key, army_label),
                            troop=troop_name,
                            sat=s1_status["saturation"],
                        )
                    )
                    backup_pts = profile_backup_pts[:6]
                    backup_seq = [(s1_x, s1_y)] + backup_pts
                    backup_gaps = [FAST_DEPLOY_SLOT_PAUSE_MS] + [
                        random.randint(150, 260) for _ in range(max(0, len(backup_pts) - 1))
                    ]
                    backup_hold_ms = random.randint(FAST_DEPLOY_HOLD_MIN_MS, FAST_DEPLOY_HOLD_MAX_MS)
                    backup_raw = self.adb.tap_series_async(
                        backup_seq,
                        jitter_px=3,
                        hold_ms=backup_hold_ms,
                        label_prefix="B",
                        slot_pause_indices=[0],
                        slot_pause_ms=FAST_DEPLOY_SLOT_PAUSE_MS,
                        per_gap_delays_ms=backup_gaps,
                    )
                    deployed_markers.extend(backup_raw[1:])

        # Canlı debug kaydı açıksa tek bir birleşik özet haritası kaydet
        if save_debug_live and verify_frame is not None and (deployed_markers or spell_markers):
            all_extra = deployed_markers + hero_markers + spell_markers
            self.adb.save_debug_tap_image(
                frame_rgb=verify_frame,
                x=all_extra[0][0],
                y=all_extra[0][1],
                label=f"attack_upper_natural_{army_key}_map",
                stage="AFTER",
                extra_points=all_extra[1:],
            )

        deploy_elapsed = time.monotonic() - deploy_t0
        self.log(
            self._t(
                "bot_log_attack_done",
                army=translate_army_label(self._lang(), army_key, army_label),
                count=troop_count,
                troop=troop_name,
                elapsed=deploy_elapsed,
                nw=troop_res["nw_count"],
                ne=troop_res["ne_count"],
            )
        )

        self._in_active_battle = True
        self._returning_home = False
        self._battle_deploy_finished_at = time.monotonic()
        init_g, init_e = (
            (self._battle_initial_enemy_loot[0], self._battle_initial_enemy_loot[1])
            if self._battle_initial_enemy_loot is not None
            else (0, 0)
        )
        self.marginal_tracker.reset(initial_gold=init_g, initial_elixir=init_e)

        if self.adb.simulation_mode:
            if not self._sleep_interruptible(0.20):
                self.adb.advance_simulation_step(target_index=8)

        return True, verify_frame

    def _perform_early_exit(
        self,
        frame: Optional[np.ndarray],
        elapsed_sec: float,
        configured_sec: int,
        star_mode: str,
        star_info: Optional[Dict[str, Any]] = None,
        decision: Optional[MarginalExitDecision] = None,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        Savaşta erken çıkış akışını yürütür:
        `Teslim Ol / Savaşı Bitir` -> Onay penceresinde yeşil `Tamam` -> `BATTLE_END` ('Eve Dön')
        ekranının gelmesini kısa polling ile bekler.
        """
        self._current_battle_exit_reason = normalize_exit_reason(
            decision.reason if decision is not None else "timeout"
        )
        if star_mode == "immediate":
            star_txt = "Yıldız beklemeden (immediate)"
        else:
            st_method = (star_info or {}).get("method", "dogrulandi")
            star_txt = f"1+★ onaylı ({st_method})"

        if decision is not None and decision.reason in ("marginal_yield", "low_remaining_loot"):
            rem_str = f"{decision.remaining_ge:,}" if decision.remaining_ge is not None else "?"
            inst_str = (
                f"{decision.instant_rate:,.0f} A+İ/sn"
                if decision.instant_rate is not None
                else "hesaplanmadı"
            )
            if decision.used_cold_start:
                bench_str = (
                    f"Eşik: {decision.threshold_rate:,.0f} A+İ/sn "
                    f"(Cold Start taban | Oturum Ort: {decision.session_rate:,.0f} A+İ/sn)"
                )
            else:
                bench_str = (
                    f"Eşik: {decision.threshold_rate:,.0f} A+İ/sn "
                    f"(Oturum Ort: {decision.session_rate:,.0f} A+İ/sn × {self.marginal_tracker.rate_multiplier:.2f})"
                )
            if decision.reason == "low_remaining_loot":
                status_lbl = f"Marjinal Çıkış (<60K, {int(elapsed_sec)}sn)"
                self.log(
                    self._t(
                        "bot_log_marginal_low_loot",
                        rem=rem_str,
                        thresh=self.marginal_tracker.low_loot_threshold,
                        inst=inst_str,
                        bench=bench_str,
                        star=star_txt,
                    )
                )
            else:
                status_lbl = f"Marjinal Çıkış ({int(elapsed_sec)}sn)"
                self.log(
                    self._t(
                        "bot_log_marginal_rate",
                        inst=inst_str,
                        bench=bench_str,
                        streak=decision.low_rate_streak,
                        window=decision.window_span_sec,
                        rem=rem_str,
                        star=star_txt,
                    )
                )
            self._emit_stats(bot_status=status_lbl)
        else:
            self._emit_stats(bot_status=f"Erken Çıkış Yapılıyor ({int(elapsed_sec)}sn)")
            self.log(
                self._t(
                    "bot_log_ee_timeout",
                    elapsed=elapsed_sec,
                    configured=configured_sec,
                    star=star_txt,
                )
            )

        if self.adb.simulation_mode:
            self.adb.tap_button(
                "end_battle",
                delay_after=False,
                save_debug=False,
                base_frame=frame,
                hold_ms=random.randint(EARLY_EXIT_OK_HOLD_MIN_MS, EARLY_EXIT_OK_HOLD_MAX_MS),
            )
            self.log(self._t("bot_log_ee_sim_ok"))
            self.adb.advance_simulation_step(target_index=8)
            return None, "BATTLE_END"

        total_attempts = 1 + max(0, int(EARLY_EXIT_MAX_RETRIES))
        end_frame: Optional[np.ndarray] = frame
        end_state: str = "BATTLE_ACTIVE"
        exit_targets = ("BATTLE_END", "HOME_VILLAGE", "DISCONNECTED")
        poll_interval = max(0.05, float(EARLY_EXIT_MODAL_POLL_INTERVAL_SEC))
        poll_timeout = max(poll_interval, float(EARLY_EXIT_MODAL_POLL_TIMEOUT_SEC))
        max_modal_polls = max(2, int(round(poll_timeout / poll_interval)))

        for attempt in range(1, total_attempts + 1):
            if self._should_abort() or self._wait_if_paused():
                return end_frame, "UNKNOWN"

            if attempt > 1:
                self.log(
                    self._t(
                        "bot_log_ee_retry",
                        retry=attempt - 1,
                        max_retries=EARLY_EXIT_MAX_RETRIES,
                        state=end_state,
                    )
                )

            # 0) Her denemenin başında önce taze bir kare alıp:
            #    - Savaş zaten bittiyse hemen dön
            #    - Onay modalı ZATEN açıksa tekrar 'end_battle' basma (tekrar basmak modalı kapatır!)
            confirm_frame: Optional[np.ndarray] = None
            ok_btn: Optional[Dict[str, Any]] = None
            modal_already_open = False
            modal_wait_elapsed = 0.0

            pre_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
            if pre_frame is not None:
                end_frame = pre_frame
                pre_state = self.reader.detect_screen_state(pre_frame)
                end_state = pre_state
                if pre_state in exit_targets:
                    self.log(self._t("bot_log_ee_result", state=pre_state))
                    return pre_frame, pre_state
                pre_ok = self.reader.find_surrender_confirm_button(pre_frame)
                if pre_ok.get("found"):
                    modal_already_open = True
                    confirm_frame = pre_frame
                    ok_btn = pre_ok
                    self.log(
                        self._t(
                            "bot_log_ee_modal_open",
                            attempt=attempt,
                            total=total_attempts,
                        )
                    )

            # 1) Yalnızca onay modalı gerçekten kapalıysa 'end_battle' ('Teslim Ol' / 'Savaşı Bitir') bas
            #    ve taze kareler üzerinden kısa polling ile modalın açılmasını bekle
            if not modal_already_open:
                end_btn_hold = random.randint(EARLY_EXIT_OK_HOLD_MIN_MS, EARLY_EXIT_OK_HOLD_MAX_MS)
                self.adb.tap_button(
                    "end_battle",
                    delay_after=False,
                    save_debug=False,
                    base_frame=end_frame,
                    hold_ms=end_btn_hold,
                )
                end_tap_ts = time.monotonic()

                # 2) Sabit tek bekleme / bayat kare yerine taze kare polling döngüsü (~1.8sn, ~0.18sn aralık)
                poll_start = time.monotonic()
                poll_deadline = poll_start + poll_timeout
                for poll_idx in range(1, max_modal_polls + 1):
                    if self._should_abort() or self._wait_if_paused():
                        return end_frame, "UNKNOWN"
                    rem_wait = min(poll_interval, max(0.03, poll_deadline - time.monotonic()))
                    if self._sleep_interruptible(rem_wait):
                        return end_frame, "UNKNOWN"
                    cand_frame = self.adb.capture_screen(min_timestamp=max(end_tap_ts, time.monotonic()))
                    if cand_frame is not None:
                        confirm_frame = cand_frame
                        end_frame = cand_frame
                        st_now = self.reader.detect_screen_state(cand_frame)
                        end_state = st_now
                        if st_now in exit_targets:
                            self.log(self._t("bot_log_ee_result", state=st_now))
                            return cand_frame, st_now
                        cand_ok = self.reader.find_surrender_confirm_button(cand_frame)
                        if cand_ok.get("found"):
                            ok_btn = cand_ok
                            break
                    if time.monotonic() >= poll_deadline:
                        break
                modal_wait_elapsed = time.monotonic() - poll_start

            # 3) Onay modalı doğrulandıysa yeşil 'Tamam' butonuna bas; doğrulanmadıysa kör tıklama yapma
            ok_hold = random.randint(EARLY_EXIT_OK_HOLD_MIN_MS, EARLY_EXIT_OK_HOLD_MAX_MS)
            if ok_btn is not None and ok_btn.get("found"):
                tx, ty = ok_btn["center"]
                reason_tag = "modal_already_open" if modal_already_open else "found=True"
                self.log(
                    self._t(
                        "bot_log_ee_confirm_tap",
                        x=tx,
                        y=ty,
                        attempt=attempt,
                        total=total_attempts,
                        hold=ok_hold,
                        wait=modal_wait_elapsed,
                        reason=reason_tag,
                    )
                )
                self.adb.tap(
                    tx,
                    ty,
                    jitter_px=4,
                    delay_after=False,
                    label="early_exit_confirm_ok",
                    save_debug=False,
                    base_frame=confirm_frame,
                    bbox=ok_btn["bbox"],
                    hold_ms=ok_hold,
                )
            elif confirm_frame is None:
                self.adb.tap_button(
                    "surrender_confirm_ok",
                    jitter_px=4,
                    delay_after=False,
                    save_debug=False,
                    hold_ms=ok_hold,
                )
            else:
                self.log(
                    self._t(
                        "bot_log_ee_modal_not_found",
                        attempt=attempt,
                        total=total_attempts,
                        wait=modal_wait_elapsed,
                    )
                )
                continue
            confirm_done_ts = time.monotonic()

            # 4) Onay sonrası ~0.80sn bekle ve taze kareyle savaştan çıkıldığını doğrula
            if self._sleep_interruptible(EARLY_EXIT_VERIFY_DELAY_SEC):
                return end_frame, "UNKNOWN"

            verify_frame = self.adb.capture_screen(min_timestamp=max(confirm_done_ts, time.monotonic()))
            if verify_frame is not None:
                verify_state = self.reader.detect_screen_state(verify_frame)
                end_frame, end_state = verify_frame, verify_state
                if verify_state in exit_targets:
                    self.log(
                        self._t("bot_log_ee_verified", attempt=attempt, total=total_attempts, state=verify_state)
                    )
                    return verify_frame, verify_state

            # Henüz geçiş animasyonundaysa kısa taze-kare polling yap
            end_frame, end_state = self._wait_for_states(
                exit_targets,
                max_wait_sec=1.6,
                interval_sec=0.20,
                min_timestamp=confirm_done_ts,
            )
            if end_state in exit_targets:
                self.log(
                    self._t("bot_log_ee_verified", attempt=attempt, total=total_attempts, state=end_state)
                )
                return end_frame, end_state

        self.log(self._t("bot_log_ee_warn", total=total_attempts, state=end_state))
        return end_frame, end_state

    def _sleep_interruptible(self, total_sec: float) -> bool:
        """Durdurma ve duraklatma sinyallerine duyarlı bekleme; iptal edildiyse True döner."""
        end_time = time.monotonic() + max(0.03, total_sec)
        while time.monotonic() < end_time:
            if self._should_abort() or self._wait_if_paused():
                return True
            time.sleep(min(0.10, max(0.03, end_time - time.monotonic())))
        return self._should_abort()

    def _wait_for_states(
        self,
        target_states: Tuple[str, ...],
        max_wait_sec: float = 2.5,
        interval_sec: float = 0.18,
        min_timestamp: Optional[float] = None,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        Hedef ekran durumlarından biri oluşana kadar kısa aralıklı erken-çıkışlı bekleme yapar.
        Hedef durum yakalandığı anda alınan kareyi döndürerek ana döngüde ekstra `screencap`
        çağrısını önler.
        """
        deadline = time.monotonic() + max(0.1, max_wait_sec)
        last_frame: Optional[np.ndarray] = None
        last_state = "UNKNOWN"
        first_iter = True
        while True:
            if self._should_abort() or self._wait_if_paused():
                return last_frame, last_state
            req_ts = min_timestamp if first_iter else None
            first_iter = False
            frame = self.adb.capture_screen(min_timestamp=req_ts)
            if frame is None:
                return None, "UNKNOWN"
            last_frame = frame
            last_state = self.reader.detect_screen_state(frame)
            if last_state in target_states:
                return frame, last_state
            if self.adb.simulation_mode:
                return frame, last_state
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return last_frame, last_state
            if self._sleep_interruptible(min(interval_sec, remaining)):
                return last_frame, last_state

    def _wait_after_next_village(
        self,
        prev_loot: Tuple[int, int, int],
        max_wait_sec: float = 4.5,
        interval_sec: float = 0.22,
        min_timestamp: Optional[float] = None,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        'İleri' butonuna tıklandıktan sonra bulut geçişini ve yeni köyün açılmasını kısa aralıklı
        polling ile izler. Eski köyde çift tıklamayı önler, yeni köy gelir gelmez erken döner.
        `min_timestamp` ile `scrcpy` tamponundaki tıklama öncesi eski karelerin dönmesini engeller.
        """
        if self.adb.simulation_mode:
            return None, "UNKNOWN"

        deadline = time.monotonic() + max(0.3, max_wait_sec)
        saw_transition = False
        last_frame: Optional[np.ndarray] = None
        last_state = "UNKNOWN"
        next_min_ts = min_timestamp

        while True:
            if self._should_abort() or self._wait_if_paused():
                return last_frame, last_state
            frame = self.adb.capture_screen(min_timestamp=next_min_ts)
            next_min_ts = None
            if frame is None:
                return None, "UNKNOWN"
            last_frame = frame
            last_state = self.reader.detect_screen_state(frame)

            if last_state in ("SEARCHING", "UNKNOWN"):
                saw_transition = True
            elif last_state == "SCOUT":
                faded = float(self.reader.last_state_scores.get("FADED_CLOUD", 0.0))
                if saw_transition and faded <= 0.20:
                    return frame, "SCOUT"
                if not saw_transition and faded <= 0.16:
                    cur = self.reader.read_enemy_loot(frame)
                    cur_tuple = (cur["gold"], cur["elixir"], cur["dark_elixir"])
                    if cur_tuple != prev_loot and cur["gold"] > 0 and cur["elixir"] > 0:
                        return frame, "SCOUT"
            else:
                return frame, last_state

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return last_frame, last_state
            if self._sleep_interruptible(min(interval_sec, remaining)):
                return last_frame, last_state

    def _read_stable_scout_loot(
        self,
        initial_frame: np.ndarray,
        from_transition: bool = False,
    ) -> Tuple[np.ndarray, str, Dict[str, int], Dict[str, Any], str, bool]:
        """
        Bulut geçişi sonrası `scrcpy` yüksek kare hızında rakamlar tam oturmadan karar verilmesini
        önler. Ardışık 2 taze karede (~200 ms arayla) tutarlı ve net ganimet okunana kadar
        (en fazla `SCOUT_OCR_MAX_SETTLE_ATTEMPTS` deneme) bekler.
        Dönüş: `(guncel_kare, durum, loot_dict, loot_dbg, ocr_summary, stabil_mi)`
        """
        cur_frame = initial_frame
        if self.adb.simulation_mode:
            loot = self.reader.read_enemy_loot(cur_frame)
            return (
                cur_frame,
                "SCOUT",
                loot,
                dict(self.reader.last_enemy_loot_debug),
                self.reader.get_enemy_loot_debug_summary(),
                True,
            )

        # Buluttan yeni çıkıldıysa veya ilk karede sis/bulut oranı yüksekse kısa oturma beklemesi yap
        first_faded = float(self.reader.last_state_scores.get("FADED_CLOUD", 0.0))
        if from_transition or first_faded > 0.12:
            if not self._sleep_interruptible(SCOUT_OCR_SETTLE_DELAY_SEC):
                fresh = self.adb.capture_screen(min_timestamp=time.monotonic())
                if fresh is not None:
                    cur_frame = fresh
                    st_chk = self.reader.detect_screen_state(cur_frame)
                    if st_chk != "SCOUT":
                        return cur_frame, st_chk, {"gold": 0, "elixir": 0, "dark_elixir": 0}, {}, "durum_degisti", False

        def _pick_better_field(
            v1: int, info1: Dict[str, Any], v2: int, info2: Dict[str, Any]
        ) -> Tuple[int, Dict[str, Any]]:
            if v2 <= 0:
                return v1, info1
            if v1 <= 0:
                return v2, info2
            c1, s1 = int(info1.get("box_count", 0)), float(info1.get("min_score", 0.0))
            c2, s2 = int(info2.get("box_count", 0)), float(info2.get("min_score", 0.0))
            if c2 > c1 and s2 >= 0.58:
                return v2, info2
            if c2 == c1 and s2 > s1 + 0.04:
                return v2, info2
            return v1, info1

        prev_loot = self.reader.read_enemy_loot(cur_frame)
        first_loot_tuple = (prev_loot["gold"], prev_loot["elixir"], prev_loot["dark_elixir"])
        prev_dbg = dict(self.reader.last_enemy_loot_debug)
        prev_summary = self.reader.get_enemy_loot_debug_summary()
        best_g, best_g_info = prev_loot["gold"], dict(prev_dbg.get("gold", {}))
        best_e, best_e_info = prev_loot["elixir"], dict(prev_dbg.get("elixir", {}))
        best_d, best_d_info = prev_loot["dark_elixir"], dict(prev_dbg.get("dark_elixir", {}))
        best_frame = cur_frame
        best_dbg = prev_dbg
        best_summary = prev_summary
        stable = False

        max_attempts = max(1, int(SCOUT_OCR_MAX_SETTLE_ATTEMPTS))
        for attempt in range(1, max_attempts + 1):
            if self._sleep_interruptible(SCOUT_OCR_CONFIRM_INTERVAL_SEC):
                break
            next_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
            if next_frame is None:
                break
            st_now = self.reader.detect_screen_state(next_frame)
            if st_now != "SCOUT":
                return next_frame, st_now, {"gold": 0, "elixir": 0, "dark_elixir": 0}, {}, "durum_degisti", False

            cur_loot = self.reader.read_enemy_loot(next_frame)
            cur_dbg = dict(self.reader.last_enemy_loot_debug)
            cur_summary = self.reader.get_enemy_loot_debug_summary()
            faded_now = float(self.reader.last_state_scores.get("FADED_CLOUD", 0.0))
            hud_cloud = float(cur_dbg.get("loot_cloud_ratio", 0.0))

            # En temiz/eksiksiz alan değerlerini koru (bulut dağılırken 0 veya kırpık okumayı üstte tutma)
            new_g, new_g_info = _pick_better_field(best_g, best_g_info, cur_loot["gold"], cur_dbg.get("gold", {}))
            new_e, new_e_info = _pick_better_field(best_e, best_e_info, cur_loot["elixir"], cur_dbg.get("elixir", {}))
            new_d, new_d_info = _pick_better_field(best_d, best_d_info, cur_loot["dark_elixir"], cur_dbg.get("dark_elixir", {}))
            if (new_g, new_e, new_d) != (best_g, best_e, best_d):
                best_g, best_g_info = new_g, new_g_info
                best_e, best_e_info = new_e, new_e_info
                best_d, best_d_info = new_d, new_d_info
                best_frame = next_frame
                best_dbg = cur_dbg
                best_summary = cur_summary

            # Ardışık 2 taze karede Altın + İksir birebir tutarlı, sıfırdan büyük ve bulutsuzsa karar verilebilir
            same_ge = (cur_loot["gold"] == prev_loot["gold"]) and (cur_loot["elixir"] == prev_loot["elixir"])
            clean_now = (
                cur_loot["gold"] > 0
                and cur_loot["elixir"] > 0
                and not bool(cur_dbg.get("uncertain", False))
                and faded_now <= 0.14
                and hud_cloud <= 0.24
            )
            if same_ge and clean_now:
                stable = True
                best_g, best_e, best_d = cur_loot["gold"], cur_loot["elixir"], cur_loot["dark_elixir"]
                best_frame = next_frame
                best_dbg = cur_dbg
                best_summary = cur_summary
                if (best_g, best_e, best_d) != first_loot_tuple or attempt > 1:
                    self.log(
                        self._t(
                            "bot_log_ocr_settled",
                            attempt=attempt + 1,
                            gold=best_g,
                            elixir=best_e,
                            dark=best_d,
                            summary=best_summary,
                        )
                    )
                break

            prev_loot = cur_loot
            prev_dbg = cur_dbg
            prev_summary = cur_summary
            cur_frame = next_frame

        final_loot = {"gold": best_g, "elixir": best_e, "dark_elixir": best_d}
        return best_frame, "SCOUT", final_loot, best_dbg, best_summary, stable

    def _read_settled_victory_summary(
        self,
        initial_frame: np.ndarray,
        had_battle_star: bool = False,
    ) -> Tuple[np.ndarray, Dict[str, Any], Dict[str, Any]]:
        """
        `BATTLE_END` (Zafer / Savaş Sonu) ekranında `scrcpy` yüksek kare hızında animasyonlar
        tamamlanmadan 'Eve Dön'e basılmasını ve Lig Bonusunun 0 okunmasını engeller:
        1) Önce `BATTLE_END_SETTLE_DELAY_SEC` (1.35 sn) bekleyip `min_timestamp` ile taze kare alır.
        2) İlk okumada bonus 0 görünüyorsa (veya henüz 2 ardışık taze karede stabilleşmediyse)
           `BATTLE_END_BONUS_POLL_INTERVAL_SEC` (0.35 sn) arayla en fazla `BATTLE_END_BONUS_MAX_WAIT_SEC`
           (2.8 sn) ek taze kareler okuyarak ganimet + bonusun oturmasını doğrular.
        3) Gerçekten 0 yıldız alınmışsa (ne savaşta ne zafer ekranında yıldız yoksa ve bonus kartı
           görünmüyorsa) gereksiz tam bekleme yapmadan tek kısa teyit sonrası temizce döner.
        """
        t0 = time.monotonic()
        if self.adb.simulation_mode:
            summary = self.reader.read_victory_summary(initial_frame)
            return initial_frame, summary, {
                "waited_sec": 0.0,
                "polls": 0,
                "has_star": had_battle_star or bool(summary["bonus"].get("present")),
                "stable": True,
            }

        cur_frame = initial_frame
        # 1) İlk oturma beklemesi: zafer şeridi, yıldızlar, ganimet sayacı ve bonus kartı animasyonu
        if not self._sleep_interruptible(BATTLE_END_SETTLE_DELAY_SEC):
            fresh = self.adb.capture_screen(min_timestamp=time.monotonic())
            if fresh is not None and self.reader.detect_screen_state(fresh) == "BATTLE_END":
                cur_frame = fresh

        def _summary_sig(s: Dict[str, Any]) -> Tuple[int, int, int, int, int, int]:
            lt = s["loot"]
            bn = s["bonus"]
            return (
                int(lt["gold"]),
                int(lt["elixir"]),
                int(lt["dark_elixir"]),
                int(bn["gold"]),
                int(bn["elixir"]),
                int(bn["dark_elixir"]),
            )

        def _bonus_sum(s: Dict[str, Any]) -> int:
            bn = s["bonus"]
            return int(bn["gold"]) + int(bn["elixir"]) + int(bn["dark_elixir"])

        def _loot_sum(s: Dict[str, Any]) -> int:
            lt = s["loot"]
            return int(lt["gold"]) + int(lt["elixir"]) + int(lt["dark_elixir"])

        prev_sum = self.reader.read_victory_summary(cur_frame)
        best_frame = cur_frame
        best_sum = prev_sum
        prev_sig = _summary_sig(prev_sum)

        star_chk = self.reader.has_victory_stars(cur_frame)
        has_any_star = (
            bool(had_battle_star)
            or bool(star_chk["has_star"])
            or bool(prev_sum["bonus"].get("present"))
            or (_bonus_sum(prev_sum) > 0)
        )

        # 2) Ardışık taze karelerle bonus + 2-kare stabilite doğrulaması
        poll_deadline = time.monotonic() + max(0.35, float(BATTLE_END_BONUS_MAX_WAIT_SEC))
        polls = 0
        stable = False

        while time.monotonic() < poll_deadline:
            remaining = poll_deadline - time.monotonic()
            wait_step = min(float(BATTLE_END_BONUS_POLL_INTERVAL_SEC), remaining)
            if wait_step <= 0.02 or self._sleep_interruptible(wait_step):
                break

            re_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
            if re_frame is None or self.reader.detect_screen_state(re_frame) != "BATTLE_END":
                break

            polls += 1
            re_sum = self.reader.read_victory_summary(re_frame)
            re_sig = _summary_sig(re_sum)
            re_star = self.reader.has_victory_stars(re_frame)
            if re_star["has_star"] or re_sum["bonus"].get("present") or _bonus_sum(re_sum) > 0:
                has_any_star = True

            # Daha eksiksiz/yüksek ganimet+bonus okumasını koru
            if (
                _bonus_sum(re_sum) > _bonus_sum(best_sum)
                or (_bonus_sum(re_sum) == _bonus_sum(best_sum) and _loot_sum(re_sum) > _loot_sum(best_sum))
            ):
                best_frame = re_frame
                best_sum = re_sum

            same_as_prev = (re_sig == prev_sig)
            has_nonzero_bonus = bool(re_sum["bonus"].get("present")) and (
                int(re_sum["bonus"]["gold"]) > 0 or int(re_sum["bonus"]["elixir"]) > 0
            )
            has_nonzero_loot = int(re_sum["loot"]["gold"]) > 0 or int(re_sum["loot"]["elixir"]) > 0

            # Durum A: Bonus geldi VE ardışık 2 taze karede ganimet + bonus birebir stabil -> hazır!
            if same_as_prev and has_nonzero_bonus and has_nonzero_loot:
                best_frame = re_frame
                best_sum = re_sum
                stable = True
                break

            # Durum B: Gerçekten 0 yıldız (bonus hakkı yok) ve ardışık 2 taze karede stabil -> uzun beklemeden çık!
            if same_as_prev and not has_any_star and not bool(re_sum["bonus"].get("present")):
                best_frame = re_frame
                best_sum = re_sum
                stable = True
                break

            prev_sig = re_sig

        waited_sec = round(time.monotonic() - t0, 2)
        return best_frame, best_sum, {
            "waited_sec": waited_sec,
            "polls": polls,
            "has_star": has_any_star,
            "stable": stable,
        }

    @staticmethod
    def _fmt_resource_m(value: int) -> str:
        """Kaynak miktarını sade M/K biçiminde formatlar (örn. 22_400_000 -> '22.4M')."""
        v = max(0, int(value))
        if v >= 1_000_000:
            return f"{v / 1_000_000:.1f}M"
        if v >= 1_000:
            return f"{v / 1_000:.0f}K"
        return str(v)

    @staticmethod
    def resolve_home_resource_consensus(
        samples: List[Tuple[int, bool]],
        *,
        max_diff: int = HOME_CONSENSUS_MAX_DIFF,
        max_cap: int = HOME_RESOURCE_MAX_GOLD_ELIXIR,
    ) -> Tuple[int, bool]:
        """
        Çoklu kare kaynak okumalarından (`[(değer, geçerli_mi), ...]`) çift kare mutabakatı
        (2-frame consensus) veya 3. kare medyan/çift uyumuyla güvenilir değeri çıkarır:
        - Fiziksel depo üst sınırını (`> max_cap`, örn. 30M) veya düşük güvenli (`valid=False`)
          okumaları kesinlikle eler.
        - Farkı `<= max_diff` (500K) olan en güçlü uyumlu çift/kümeyi seçer; böylece tek karelik
          sahte sıçrama (`2.4M -> 24M`) veya basamak yutma (`22.5M -> 2.5M`) %100 elenir.
        - Dönüş: `(uzlaşılmış_değer, mutabakat_sağlandı_mı)`
        """
        valid_vals = [
            int(v)
            for v, is_ok in samples
            if bool(is_ok) and 0 < int(v) <= int(max_cap)
        ]
        if not valid_vals:
            return 0, False
        if len(valid_vals) == 1:
            return valid_vals[0], False

        best_cluster: List[int] = []
        best_last_idx = -1
        for anchor in valid_vals:
            cluster = [v for v in valid_vals if abs(v - anchor) <= max_diff]
            last_idx = max(idx for idx, v in enumerate(valid_vals) if abs(v - anchor) <= max_diff)
            if len(cluster) > len(best_cluster) or (
                len(cluster) == len(best_cluster) and last_idx > best_last_idx
            ):
                best_cluster = cluster
                best_last_idx = last_idx

        if len(best_cluster) >= 2:
            ordered = sorted(best_cluster)
            mid = len(ordered) // 2
            val = ordered[mid] if len(ordered) % 2 == 1 else int(round((ordered[mid - 1] + ordered[mid]) / 2.0))
            return int(val), True

        ordered_all = sorted(valid_vals)
        if len(ordered_all) >= 3:
            return int(ordered_all[len(ordered_all) // 2]), False
        return int(ordered_all[0]), False

    def _read_home_sample_with_validity(self, frame: np.ndarray) -> Tuple[Dict[str, int], Dict[str, bool]]:
        """Ana köy karesinden kaynak değerlerini ve her kaynak için OCR geçerlilik bayrağını okur."""
        if hasattr(self.reader, "read_home_resources_detailed"):
            det = self.reader.read_home_resources_detailed(frame, builder_menu_open=False)
            vals = {
                "gold": int(det.get("gold", 0)),
                "elixir": int(det.get("elixir", 0)),
                "dark_elixir": int(det.get("dark_elixir", 0)),
            }
            valids = {
                "gold": bool(det.get("gold_valid", 0 < vals["gold"] <= HOME_RESOURCE_MAX_GOLD_ELIXIR)),
                "elixir": bool(det.get("elixir_valid", 0 < vals["elixir"] <= HOME_RESOURCE_MAX_GOLD_ELIXIR)),
                "dark_elixir": bool(det.get("dark_valid", 0 < vals["dark_elixir"] <= HOME_RESOURCE_MAX_DARK_ELIXIR)),
            }
            return vals, valids

        raw = self.reader.read_home_resources(frame, builder_menu_open=False)
        vals = {
            "gold": int(raw.get("gold", 0)) if int(raw.get("gold", 0)) <= HOME_RESOURCE_MAX_GOLD_ELIXIR else 0,
            "elixir": int(raw.get("elixir", 0)) if int(raw.get("elixir", 0)) <= HOME_RESOURCE_MAX_GOLD_ELIXIR else 0,
            "dark_elixir": int(raw.get("dark_elixir", 0)) if int(raw.get("dark_elixir", 0)) <= HOME_RESOURCE_MAX_DARK_ELIXIR else 0,
        }
        valids = {
            "gold": 0 < vals["gold"] <= HOME_RESOURCE_MAX_GOLD_ELIXIR,
            "elixir": 0 < vals["elixir"] <= HOME_RESOURCE_MAX_GOLD_ELIXIR,
            "dark_elixir": 0 < vals["dark_elixir"] <= HOME_RESOURCE_MAX_DARK_ELIXIR,
        }
        return vals, valids

    def _read_settled_home_state(
        self,
        initial_frame: np.ndarray,
        from_transition: bool = False,
    ) -> Tuple[np.ndarray, str, Dict[str, int], Tuple[int, int], Dict[str, Any]]:
        """
        Ana köyde (`HOME_VILLAGE`) çift kare mutabakatı (2-Frame Consensus) ile kaynak ve
        inşaatçı okur:
        - Geçişten gelindiyse önce `HOME_SETTLE_DELAY_SEC` (0.65 sn) oturma bekler.
        - Aralarında `~250ms` olan en az 2 taze kare (`min_timestamp`) okur; iki kare tutarlıysa
          (`fark <= 500K` ve fiziksel sınır `<= 30M` + güven skoru OK) hemen kabul eder.
        - İki kare tutarsızsa (ör. `2.4M -> 24M` sıçraması veya `22.5M -> 2.5M` basamak yutma)
          3. (gerekirse 4.) taze kareyi okuyup medyan/uyumlu çift değerini alır; asla tek karelik
          yüksek sıçramaya (`max`) kanmaz.
        """
        t0 = time.monotonic()
        frame = initial_frame
        own0, valid0 = self._read_home_sample_with_validity(frame)
        builders0 = self.reader.read_builder_status(frame, builder_menu_open=False)

        if self.adb.simulation_mode:
            return frame, "HOME_VILLAGE", own0, builders0, {
                "waited_sec": 0.0,
                "polls": 0,
                "stable": True,
                "consensus": True,
            }

        gold_samples: List[Tuple[int, bool]] = []
        elixir_samples: List[Tuple[int, bool]] = []
        dark_samples: List[Tuple[int, bool]] = []
        builder_samples: List[Tuple[int, int]] = []
        best_frame = frame
        polls = 0

        if from_transition:
            if self._sleep_interruptible(HOME_SETTLE_DELAY_SEC):
                return best_frame, "HOME_VILLAGE", own0, builders0, {
                    "waited_sec": round(time.monotonic() - t0, 2),
                    "polls": polls,
                    "stable": False,
                    "consensus": False,
                }
            fresh = self.adb.capture_screen(min_timestamp=time.monotonic())
            if fresh is not None:
                polls += 1
                st = self.reader.detect_screen_state(fresh)
                if st != "HOME_VILLAGE":
                    return fresh, st, own0, builders0, {
                        "waited_sec": round(time.monotonic() - t0, 2),
                        "polls": polls,
                        "stable": False,
                        "consensus": False,
                    }
                frame = fresh
                best_frame = fresh
                own0, valid0 = self._read_home_sample_with_validity(frame)
                builders0 = self.reader.read_builder_status(frame, builder_menu_open=False)

        gold_samples.append((own0["gold"], valid0["gold"]))
        elixir_samples.append((own0["elixir"], valid0["elixir"]))
        dark_samples.append((own0["dark_elixir"], valid0["dark_elixir"]))
        if builders0[1] > 0:
            builder_samples.append(builders0)

        stable = False
        deadline = t0 + max(HOME_SETTLE_DELAY_SEC + 0.8, HOME_SETTLE_MAX_WAIT_SEC)
        max_extra_frames = 3
        extra_taken = 0

        while extra_taken < max_extra_frames and time.monotonic() < deadline:
            if self._sleep_interruptible(HOME_SETTLE_POLL_INTERVAL_SEC):
                break
            re_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
            if re_frame is None:
                break
            polls += 1
            extra_taken += 1
            re_state = self.reader.detect_screen_state(re_frame)
            if re_state != "HOME_VILLAGE":
                g_cur, _ = self.resolve_home_resource_consensus(gold_samples)
                e_cur, _ = self.resolve_home_resource_consensus(elixir_samples)
                d_cur, _ = self.resolve_home_resource_consensus(
                    dark_samples, max_diff=25_000, max_cap=HOME_RESOURCE_MAX_DARK_ELIXIR
                )
                bld_cur = builder_samples[-1] if builder_samples else builders0
                return re_frame, re_state, {"gold": g_cur, "elixir": e_cur, "dark_elixir": d_cur}, bld_cur, {
                    "waited_sec": round(time.monotonic() - t0, 2),
                    "polls": polls,
                    "stable": False,
                    "consensus": False,
                }

            re_own, re_valid = self._read_home_sample_with_validity(re_frame)
            re_bld = self.reader.read_builder_status(re_frame, builder_menu_open=False)
            best_frame = re_frame

            gold_samples.append((re_own["gold"], re_valid["gold"]))
            elixir_samples.append((re_own["elixir"], re_valid["elixir"]))
            dark_samples.append((re_own["dark_elixir"], re_valid["dark_elixir"]))
            if re_bld[1] > 0:
                builder_samples.append(re_bld)

            g_val, g_ok = self.resolve_home_resource_consensus(gold_samples)
            e_val, e_ok = self.resolve_home_resource_consensus(elixir_samples)
            bld_ok = len(builder_samples) >= 1

            if g_ok and e_ok and bld_ok:
                stable = True
                break
            if extra_taken >= 2 and g_val > 0 and e_val > 0 and (g_ok or e_ok) and bld_ok:
                stable = g_ok and e_ok
                break

        final_gold, g_cons = self.resolve_home_resource_consensus(gold_samples)
        final_elixir, e_cons = self.resolve_home_resource_consensus(elixir_samples)
        final_dark, _ = self.resolve_home_resource_consensus(
            dark_samples, max_diff=25_000, max_cap=HOME_RESOURCE_MAX_DARK_ELIXIR
        )

        # Şüpheli 0 / ani düşüş koruması: Altın veya İksir 0 okunduysa (ya da bir önceki güvenilir
        # okumadan imkânsız biçimde 0'a düştüyse) 360–480ms aralıkla 3 taze kare daha doğrula.
        prev_trusted_g = int(self._last_trusted_own_resources.get("gold", 0))
        prev_trusted_e = int(self._last_trusted_own_resources.get("elixir", 0))
        suspicious_zero = (
            final_gold == 0
            or final_elixir == 0
            or (prev_trusted_g > 0 and final_gold == 0)
            or (prev_trusted_e > 0 and final_elixir == 0)
        )
        zero_rechecked = False
        if suspicious_zero:
            zero_rechecked = True
            self.log(
                self._t(
                    "bot_log_home_zero_recheck",
                    gold=final_gold,
                    elixir=final_elixir,
                    attempts=HOME_ZERO_RECHECK_MAX_ATTEMPTS,
                )
            )
            for _ in range(HOME_ZERO_RECHECK_MAX_ATTEMPTS):
                wait_s = random.uniform(
                    HOME_ZERO_RECHECK_INTERVAL_MIN_SEC, HOME_ZERO_RECHECK_INTERVAL_MAX_SEC
                )
                if self._sleep_interruptible(wait_s):
                    break
                z_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                if z_frame is None:
                    break
                polls += 1
                z_state = self.reader.detect_screen_state(z_frame)
                if z_state != "HOME_VILLAGE":
                    bld_cur = builder_samples[-1] if builder_samples else builders0
                    return (
                        z_frame,
                        z_state,
                        {"gold": final_gold, "elixir": final_elixir, "dark_elixir": final_dark},
                        bld_cur,
                        {
                            "waited_sec": round(time.monotonic() - t0, 2),
                            "polls": polls,
                            "stable": False,
                            "consensus": False,
                            "resources_verified": False,
                        },
                    )
                z_own, z_valid = self._read_home_sample_with_validity(z_frame)
                z_bld = self.reader.read_builder_status(z_frame, builder_menu_open=False)
                best_frame = z_frame
                gold_samples.append((z_own["gold"], z_valid["gold"]))
                elixir_samples.append((z_own["elixir"], z_valid["elixir"]))
                dark_samples.append((z_own["dark_elixir"], z_valid["dark_elixir"]))
                if z_bld[1] > 0:
                    builder_samples.append(z_bld)

                final_gold, g_cons = self.resolve_home_resource_consensus(gold_samples)
                final_elixir, e_cons = self.resolve_home_resource_consensus(elixir_samples)
                final_dark, _ = self.resolve_home_resource_consensus(
                    dark_samples, max_diff=25_000, max_cap=HOME_RESOURCE_MAX_DARK_ELIXIR
                )
                if final_gold > 0 and final_elixir > 0 and (g_cons or e_cons):
                    break

            if final_gold > 0 and final_elixir > 0:
                self.log(
                    self._t(
                        "bot_log_home_zero_recovered",
                        gold=final_gold,
                        elixir=final_elixir,
                    )
                )
            else:
                self.log(
                    self._t(
                        "bot_log_home_zero_unverified",
                        attempts=HOME_ZERO_RECHECK_MAX_ATTEMPTS,
                        gold=final_gold,
                        elixir=final_elixir,
                    )
                )

        if builder_samples:
            final_builders = max(set(builder_samples), key=lambda b: (builder_samples.count(b), b[1]))
        else:
            final_builders = builders0

        resources_verified = bool(final_gold > 0 and final_elixir > 0)
        if final_gold > 0:
            self._last_trusted_own_resources["gold"] = final_gold
        if final_elixir > 0:
            self._last_trusted_own_resources["elixir"] = final_elixir
        if final_dark > 0:
            self._last_trusted_own_resources["dark_elixir"] = final_dark

        final_own = {
            "gold": final_gold,
            "elixir": final_elixir,
            "dark_elixir": final_dark,
        }
        return best_frame, "HOME_VILLAGE", final_own, final_builders, {
            "waited_sec": round(time.monotonic() - t0, 2),
            "polls": polls,
            "stable": bool((stable or (g_cons and e_cons)) and resources_verified),
            "consensus": bool(g_cons and e_cons),
            "gold_consensus": g_cons,
            "elixir_consensus": e_cons,
            "zero_rechecked": zero_rechecked,
            "resources_verified": resources_verified,
        }

    def _handle_star_bonus_modal(self, frame: np.ndarray) -> Tuple[Optional[np.ndarray], str]:
        """'Yıldız Bonusu alındı!' modalındaki yeşil 'Al / Claim' butonuna tıklar ve sonraki ekranı bekler."""
        info = self.reader.last_star_bonus_info or {}
        if not info.get("found"):
            info = self.reader.detect_star_bonus_modal(self.reader.to_rgb_array(frame))
        cx, cy = info.get("claim_center") or BUTTON_COORDS["star_bonus_claim"]
        self._emit_stats(bot_status="Yıldız Bonusu Alınıyor")
        self.log(self._t("bot_log_star_bonus_detected", x=cx, y=cy))
        self.adb.tap(
            int(cx),
            int(cy),
            jitter_px=12,
            delay_after=False,
            label="star_bonus_claim",
            save_debug=False,
            base_frame=frame,
        )
        tap_ts = time.monotonic()
        if not self.adb.simulation_mode:
            if self._sleep_interruptible(0.55):
                return frame, "STAR_BONUS"
        return self._wait_for_states(
            ("STAR_BONUS_CHEST", "HOME_VILLAGE", "DISCONNECTED"),
            max_wait_sec=2.6,
            interval_sec=0.18,
            min_timestamp=max(tap_ts, time.monotonic()),
        )

    def _handle_star_bonus_chest(
        self,
        frame: np.ndarray,
        max_taps: int = STAR_BONUS_CHEST_MAX_TAPS,
    ) -> Tuple[Optional[np.ndarray], str, int]:
        """
        4 vuruşluk sandık/oklava ödül ekranında ekranın ortasına (~0.8 sn aralıklarla)
        sandık açılıp son ödül kartı da kapanarak tekrar HOME_VILLAGE (veya oynanabilir
        bir ekran) dönene kadar kontrollü tıklama yapar.
        """
        cap = max(1, int(max_taps))
        self._emit_stats(bot_status="Sandık Açılıyor")
        self.log(self._t("bot_log_star_chest_opening", max_taps=cap))
        cx, cy = BUTTON_COORDS["star_bonus_chest_tap"]
        done_states = (
            "HOME_VILLAGE",
            "SCOUT",
            "ATTACK_MENU",
            "ARMY_MODAL",
            "BUILDER_MENU",
            "DISCONNECTED",
        )
        cur_frame: Optional[np.ndarray] = frame
        last_state = "STAR_BONUS_CHEST"
        taps = 0

        while taps < cap:
            if self._should_abort() or self._wait_if_paused():
                break
            taps += 1
            self.adb.tap(
                int(cx),
                int(cy),
                jitter_px=24,
                delay_after=False,
                label=f"star_chest_tap_{taps}",
                save_debug=False,
                base_frame=cur_frame,
            )
            if not self.adb.simulation_mode:
                wait_s = random.uniform(
                    STAR_BONUS_CHEST_TAP_INTERVAL_MIN_SEC,
                    STAR_BONUS_CHEST_TAP_INTERVAL_MAX_SEC,
                )
                if self._sleep_interruptible(wait_s):
                    break
            fresh = self.adb.capture_screen(min_timestamp=time.monotonic())
            if fresh is None:
                break
            cur_frame = fresh
            last_state = self.reader.detect_screen_state(cur_frame)
            if last_state in done_states:
                self.log(self._t("bot_log_star_chest_done", state=last_state, taps=taps))
                return cur_frame, last_state, taps
            if last_state == "STAR_BONUS":
                return cur_frame, "STAR_BONUS", taps

        self.log(self._t("bot_log_star_chest_limit", max_taps=cap, state=last_state))
        return cur_frame, last_state, taps

    def _wait_after_disconnect_action(
        self,
        max_wait_sec: float = DISCONNECT_RETRY_WAIT_SEC,
        interval_sec: float = 0.28,
        require_close_first: bool = True,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        'TEKRAR DENE' tıklaması veya uygulama yeniden başlatması sonrasında oyunun
        normale dönüp dönmediğini kısa aralıklı erken-çıkışlı polling ile izler.
        - Oynanabilir bir ekran durumu algılandığında hemen döner.
        - `require_close_first=True` iken pencere kapanıp tekrar 'DISCONNECTED' gelirse
          kalan süreyi beklemeden hemen döner.
        - `require_close_first=False` iken (restart sonrası) 'DISCONNECTED' tekrar görülürse
          hemen döner; yükleme ekranı ('UNKNOWN') sırasında süre dolana kadar bekler.
        """
        recovered_states = (
            "HOME_VILLAGE",
            "SCOUT",
            "BATTLE_ACTIVE",
            "BATTLE_END",
            "ATTACK_MENU",
            "ARMY_MODAL",
            "SEARCHING",
            "BUILDER_MENU",
            "BUILDER_MENU_WALL_SELECTED",
            "WALL_CONFIRM_MODAL",
        )
        deadline = time.monotonic() + max(0.2, max_wait_sec)
        saw_closed = False
        last_frame: Optional[np.ndarray] = None
        last_state = "UNKNOWN"

        while True:
            if self._should_abort() or self._wait_if_paused():
                return last_frame, last_state
            frame = self.adb.capture_screen()
            if frame is None:
                return None, "UNKNOWN"
            last_frame = frame
            last_state = self.reader.detect_screen_state(frame)

            if last_state in recovered_states:
                return frame, last_state
            if last_state != "DISCONNECTED":
                saw_closed = True
            elif not require_close_first or saw_closed:
                return frame, "DISCONNECTED"

            if self.adb.simulation_mode:
                return frame, last_state

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return last_frame, last_state
            if self._sleep_interruptible(min(interval_sec, remaining)):
                return last_frame, last_state

    def _run_usb_watchdog_recovery(
        self,
        reason: str = "usb_disconnected",
        *,
        poll_sec: float = WATCHDOG_RECONNECT_POLL_SEC,
        settle_sec: float = WATCHDOG_POST_RECONNECT_SETTLE_SEC,
    ) -> Optional[np.ndarray]:
        """
        USB kablo kopması, ADB cihaz düşmesi veya scrcpy donması (6–8 sn taze kare yok)
        durumunda botu dondurmadan otomatik kurtarma döngüsünü yürütür:
        1) Eski scrcpy sürecini temizler ve cihaz `adb devices` üzerinde `device` durumuna
           dönene kadar kesilebilir (Durdur'a anında yanıt veren) şekilde bekler.
        2) Cihaz geri geldiğinde `adb shell cmd statusbar collapse` ile USB/şarj bildirimini
           kapatır, Clash of Clans'ı ön plana getirir, temiz scrcpy akışı başlatır ve taze
           kare ile oyun ekranını doğrulayıp kaldığı yerden devam eder.
        """
        if self.adb.simulation_mode:
            return self.adb.capture_screen()

        self.log(self._t("bot_log_watchdog_lost", reason=reason))
        self._emit_stats(
            bot_status="USB/scrcpy Kurtarma — Cihaz Bekleniyor",
            screen_state="BAGLANTI_KOPTU",
            adb_connected=False,
            adb_status_text="Bağlantı Koptu (Watchdog)",
        )

        # Eski/donmuş scrcpy sürecini ve port yönlendirmesini temizle
        self.adb.stop_scrcpy()

        wait_ticks = 0
        serial = ""
        while not self._should_abort():
            ok_conn, serial, st_text = self.adb.check_connection()
            if ok_conn:
                break
            wait_ticks += 1
            if wait_ticks in (1, 5) or wait_ticks % 10 == 0:
                self._emit_stats(
                    bot_status="USB/scrcpy Kurtarma — Cihaz Bekleniyor",
                    adb_connected=False,
                    adb_status_text=st_text or "Cihaz Bekleniyor",
                )
            if self._sleep_interruptible(max(0.05, float(poll_sec))):
                return None

        if self._should_abort():
            return None

        self.log(self._t("bot_log_watchdog_reconnected", serial=serial or "device"))
        self.refresh_adb_status()

        # 1) USB/şarj bildirim çubuğunu kapat
        self.adb.collapse_statusbar()

        # 2) Clash of Clans ön planda mı kontrol et, değilse öne getir
        was_fg, fg_detail = self.adb.ensure_game_foreground(COC_PACKAGE_NAME)
        if not was_fg:
            self.log(self._t("bot_log_watchdog_fg", detail=fg_detail))

        # 3) scrcpy açıksa eski kalıntıları temizleyip taze akış başlat
        if self.cfg.get_use_scrcpy():
            ok_sc, sc_msg = self.adb.restart_scrcpy_clean()
            if ok_sc:
                self.log(self._t("bot_log_watchdog_scrcpy_ok", msg=sc_msg))
            else:
                self.log(self._t("bot_log_watchdog_scrcpy_warn", msg=sc_msg))

        # 4) Bildirim/odak oturması için kısa kesilebilir bekleme + ikinci statusbar temizliği
        wait_settle = float(settle_sec) if not was_fg else min(0.45, float(settle_sec))
        if wait_settle > 0.0 and self._sleep_interruptible(wait_settle):
            return None
        self.adb.collapse_statusbar()

        # 5) Taze kare ile oyun ekranını doğrula
        fresh_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
        if fresh_frame is None and not self._should_abort():
            if self._sleep_interruptible(min(0.6, max(0.05, float(poll_sec)))):
                return None
            fresh_frame = self.adb.capture_screen(min_timestamp=time.monotonic())

        if fresh_frame is not None:
            detected_state = self.reader.detect_screen_state(fresh_frame)
            self.log(self._t("bot_log_watchdog_verified", state=detected_state))
            self._emit_stats(bot_status="Çalışıyor", screen_state=detected_state, adb_connected=True)
        return fresh_frame

    def _run_loop(self) -> None:
        """Ana durum makinesi (State Machine) döngüsünü güvenli scrcpy temizliğiyle çalıştırır."""
        try:
            self._run_loop_impl()
        finally:
            self.adb.stop_scrcpy()
            with self._lock:
                if self._uptime_segment_started_at is not None:
                    self._uptime_accumulated_sec += max(
                        0.0, time.monotonic() - self._uptime_segment_started_at
                    )
                    self._uptime_segment_started_at = None
                self._running = False
                self._paused = False
            self._emit_stats(bot_status="Durduruldu")

    def _run_loop_impl(self) -> None:
        """Ana durum makinesi (State Machine) iç döngüsü."""
        capture_fail_streak = 0
        unknown_streak = 0
        unknown_started_at: Optional[float] = None
        last_relaunch_ts: float = 0.0
        stall_warned: bool = False
        relaunch_attempts: int = 0
        disconnect_retry_taps: int = 0
        disconnect_restart_cycles: int = 0
        searching_ticks: int = 0
        battle_wait_ticks: int = 0
        last_rem_loot: Optional[Tuple[int, int, int]] = None
        scout_needs_settle: bool = True
        home_needs_settle: bool = True
        scout_zero_retries: int = 0
        battle_attack_counted: bool = False
        false_battle_scout_since: Optional[float] = None
        false_battle_ref_loot: Optional[Tuple[int, int, int]] = None
        false_battle_scout_hits: int = 0
        false_battle_last_log_ts: float = 0.0

        # Tur ve aşama zamanlama izleyicileri
        round_started_at: float = time.monotonic()
        scout_started_at: Optional[float] = None
        round_skips: int = 0
        battle_started_at: Optional[float] = None
        return_home_started_at: Optional[float] = None

        # Geçiş polling'lerinden dönen güncel kareyi yeniden kullanarak ekstra screencap'i önle
        pending_frame: Optional[np.ndarray] = None

        # Headless scrcpy etkinse iş parçacığı başlangıcında (GUI'yi bloklamadan) başlat
        if not self.adb.simulation_mode:
            if self.cfg.get_use_scrcpy():
                self.adb.start_scrcpy(force=True)
            else:
                self.adb.stop_scrcpy()
                self.log(self._t("bot_log_scrcpy_disabled"))
            self._emit_stats()

        while self._running and not self._stop_event.is_set():
            if self._wait_if_paused():
                break

            if pending_frame is not None:
                frame = pending_frame
                pending_frame = None
            else:
                if not self.adb.simulation_mode:
                    healthy, health_reason = self.adb.check_connection_health(
                        WATCHDOG_STALE_FRAME_TIMEOUT_SEC
                    )
                    if not healthy:
                        frame = self._run_usb_watchdog_recovery(health_reason)
                        if self._should_abort():
                            break
                    else:
                        frame = self.adb.capture_screen()
                else:
                    frame = self.adb.capture_screen()

            if frame is None:
                if not self.adb.simulation_mode:
                    recovered = self._run_usb_watchdog_recovery("ekran_alinamadi")
                    if self._should_abort():
                        break
                    if recovered is not None:
                        frame = recovered
                        capture_fail_streak = 0
                    else:
                        capture_fail_streak += 1
                        if self._sleep_interruptible(1.0):
                            break
                        continue
                else:
                    capture_fail_streak += 1
                    self._emit_stats(
                        bot_status=f"ADB Yanıt Bekleniyor (Deneme #{capture_fail_streak})",
                        screen_state="EKRAN_YOK",
                        adb_connected=False,
                        adb_status_text=f"Ekran Alınamadı (#{capture_fail_streak})",
                    )
                    self.log(self._t("bot_log_adb_capture_warn", streak=capture_fail_streak))
                    if self._sleep_interruptible(1.0):
                        break
                    continue

            if capture_fail_streak > 0:
                capture_fail_streak = 0
                self.refresh_adb_status()

            raw_state = self.reader.detect_screen_state(frame)
            state = raw_state

            # 0) Bağlantı koptu penceresi herhangi bir aşamada (aktif savaş / eve dönüş dahil)
            #    çıkabilir; kilit bayraklarını temizleyip genel UNKNOWN sayacını tüketmeden işle.
            if state == "DISCONNECTED":
                if self._in_active_battle or self._returning_home:
                    self.log(self._t("bot_log_disc_lock_cleared"))
                self._in_active_battle = False
                self._returning_home = False
                self._battle_4x_clicked = False
                self._siege_deployed_in_battle = False
                self._battle_had_star = False
                self._battle_deploy_finished_at = None
                self.marginal_tracker.reset()
                battle_attack_counted = False
                battle_wait_ticks = 0
                last_rem_loot = None
                return_home_started_at = None
                false_battle_scout_since = None
                false_battle_ref_loot = None
                false_battle_scout_hits = 0

            # 1) Aktif savaş kilidi + Sahte BATTLE_ACTIVE Kilidi Kurtarması:
            #    Savaş başladıktan sonra (_in_active_battle=True) tekil geçiş karelerinde SCOUT'a
            #    düşülmesini engeller; ANCAK `BATTLE_FALSE_LOCK_TIMEOUT_SEC` (7sn) boyunca ekran
            #    kesintisiz SCOUT görünüyorsa VE kalan ganimet hiç azalmıyorsa savaşın başlamadığı
            #    doğrulanır, sahte kilit kırılır ve SCOUT akışına güvenli geri dönülür.
            if self._in_active_battle:
                if state in ("BATTLE_END", "HOME_VILLAGE"):
                    # Savaş sonu (BATTLE_END) ekranı görülmeden doğrudan ana köye dönüldüyse tahmini kazanımı kaydet
                    if (
                        state == "HOME_VILLAGE"
                        and not self._battle_loot_recorded
                        and self._battle_initial_enemy_loot is not None
                        and last_rem_loot is not None
                    ):
                        init_g, init_e, init_d = self._battle_initial_enemy_loot
                        rem_g, rem_e, rem_d = last_rem_loot
                        est_g = max(0, init_g - rem_g)
                        est_e = max(0, init_e - rem_e)
                        est_d = max(0, init_d - rem_d)
                        if est_g > 0 or est_e > 0 or est_d > 0:
                            self._record_collected_loot(est_g, est_e, est_d, source="tahmini")
                            self._battle_loot_recorded = True
                        self._battle_initial_enemy_loot = None
                    self._in_active_battle = False
                    self._battle_4x_clicked = False
                    self._siege_deployed_in_battle = False
                    battle_attack_counted = False
                    battle_wait_ticks = 0
                    last_rem_loot = None
                    false_battle_scout_since = None
                    false_battle_ref_loot = None
                    false_battle_scout_hits = 0
                elif state == "SCOUT":
                    now_lock = time.monotonic()
                    chk_loot = self.reader.read_enemy_loot(frame)
                    chk_tuple = (chk_loot["gold"], chk_loot["elixir"], chk_loot["dark_elixir"])
                    has_valid_chk = (chk_tuple[0] > 0 or chk_tuple[1] > 0)

                    if false_battle_scout_since is None:
                        false_battle_scout_since = now_lock
                        false_battle_ref_loot = (
                            self._battle_initial_enemy_loot
                            if self._battle_initial_enemy_loot is not None
                            else chk_tuple
                        )
                        false_battle_scout_hits = 1
                    else:
                        ref_g, ref_e, ref_d = false_battle_ref_loot or chk_tuple
                        loot_decreased = (
                            has_valid_chk
                            and (ref_g > 0 or ref_e > 0)
                            and (
                                chk_tuple[0] < ref_g
                                or chk_tuple[1] < ref_e
                                or (ref_d > 0 and chk_tuple[2] < ref_d)
                            )
                        )
                        if loot_decreased:
                            # Ganimet gerçekten azaldı -> gerçek savaş sürüyor, sahte kilit sayacını sıfırla
                            false_battle_scout_since = now_lock
                            false_battle_ref_loot = chk_tuple
                            false_battle_scout_hits = 0
                        else:
                            false_battle_scout_hits += 1

                    stuck_sec = (
                        now_lock - false_battle_scout_since
                        if false_battle_scout_since is not None
                        else 0.0
                    )
                    if (
                        not self.adb.simulation_mode
                        and stuck_sec >= BATTLE_FALSE_LOCK_TIMEOUT_SEC
                        and false_battle_scout_hits >= 4
                    ):
                        self.log(
                            self._t(
                                "bot_log_battle_lock_recover",
                                stuck=stuck_sec,
                                hits=false_battle_scout_hits,
                                loot=f"G:{chk_tuple[0]:,} E:{chk_tuple[1]:,} DE:{chk_tuple[2]:,}",
                            )
                        )
                        if battle_attack_counted:
                            with self._lock:
                                cur_atk = int(self.stats.get("total_attacks", 0))
                            self._emit_stats(total_attacks=max(0, cur_atk - 1))
                        self._in_active_battle = False
                        self._battle_4x_clicked = False
                        self._siege_deployed_in_battle = False
                        self._battle_had_star = False
                        self._battle_deploy_finished_at = None
                        self.marginal_tracker.reset()
                        self._battle_initial_enemy_loot = None
                        self._battle_loot_recorded = False
                        battle_attack_counted = False
                        battle_started_at = None
                        battle_wait_ticks = 0
                        last_rem_loot = None
                        false_battle_scout_since = None
                        false_battle_ref_loot = None
                        false_battle_scout_hits = 0
                        scout_needs_settle = False
                        state = "SCOUT"
                    else:
                        if (now_lock - false_battle_last_log_ts) >= 2.0 or false_battle_scout_hits == 1:
                            self.log(
                                self._t(
                                    "bot_log_battle_lock_block",
                                    stuck=stuck_sec,
                                    timeout=BATTLE_FALSE_LOCK_TIMEOUT_SEC,
                                    hits=false_battle_scout_hits,
                                )
                            )
                            false_battle_last_log_ts = now_lock
                        state = "BATTLE_ACTIVE"
                else:
                    false_battle_scout_since = None
                    false_battle_ref_loot = None
                    false_battle_scout_hits = 0
            else:
                false_battle_scout_since = None
                false_battle_ref_loot = None
                false_battle_scout_hits = 0

            # 2) Eve dönüş geçiş kilidi: Savaş bitip 'Eve Dön' basıldıktan sonra (_returning_home=True)
            #    ana köy (HOME_VILLAGE) veya inşaatçı menüsü doğrulanana kadar yükleme/ara karelerde
            #    yeni köy arıyor gibi davranılmaz.
            if self._returning_home:
                if state in (
                    "HOME_VILLAGE",
                    "BUILDER_MENU",
                    "BUILDER_MENU_WALL_SELECTED",
                    "WALL_CONFIRM_MODAL",
                ):
                    self._returning_home = False
                    ret_note = ""
                    if return_home_started_at is not None:
                        ret_note = f" ({time.monotonic() - return_home_started_at:.1f}sn)"
                        return_home_started_at = None
                    self.log(self._t("bot_log_return_home_ok", note=ret_note))
                elif state == "BATTLE_END":
                    pass
                else:
                    unknown_streak += 1
                    self._emit_stats(
                        bot_status=f"Ana Köye Dönülüyor (#{unknown_streak})",
                        screen_state="RETURNING_HOME",
                    )
                    if unknown_streak in (1, 4, 8) or unknown_streak % 10 == 0:
                        self.log(self._t("bot_log_return_home_wait", streak=unknown_streak, state=state))
                    if unknown_streak % 6 == 0:
                        self.adb.tap_button(
                            "safe_grass_tap",
                            min_delay=0.10,
                            max_delay=0.18,
                            save_debug=False,
                            base_frame=frame,
                        )
                    if self._sleep_interruptible(0.22):
                        break
                    continue

            if state != "UNKNOWN":
                unknown_streak = 0
                unknown_started_at = None
                stall_warned = False
                relaunch_attempts = 0
            if state != "SEARCHING":
                searching_ticks = 0
            if state not in ("DISCONNECTED", "UNKNOWN") and (
                disconnect_retry_taps > 0 or disconnect_restart_cycles > 0
            ):
                self.log(
                    self._t(
                        "bot_log_conn_restored",
                        state=state,
                        retries=disconnect_retry_taps,
                        restarts=disconnect_restart_cycles,
                    )
                )
                disconnect_retry_taps = 0
                disconnect_restart_cycles = 0
            self._emit_stats(screen_state=state)

            # ----------------------------------------------------------------
            # DURUM 0: DISCONNECTED ("Bağlantı koptu" / "TEKRAR DENE" Kurtarma)
            # ----------------------------------------------------------------
            if state == "DISCONNECTED":
                if disconnect_retry_taps < DISCONNECT_MAX_RETRY_TAPS:
                    disc_info = dict(self.reader.last_disconnect_info)
                    if not disc_info.get("found"):
                        disc_info = self.reader.find_disconnect_dialog(frame)
                    tx, ty = disc_info.get("center", BUTTON_COORDS["disconnect_retry"])
                    btn_bbox = disc_info.get("bbox")
                    disc_score = disc_info.get("score")

                    disconnect_retry_taps += 1
                    self._emit_stats(
                        bot_status=(
                            f"Bağlantı Koptu — TEKRAR DENE "
                            f"({disconnect_retry_taps}/{DISCONNECT_MAX_RETRY_TAPS})"
                        )
                    )
                    cycle_note = (
                        f" [Tur #{disconnect_restart_cycles + 1}]"
                        if disconnect_restart_cycles > 0
                        else ""
                    )
                    self.log(
                        self._t(
                            "bot_log_disc_retry_tap",
                            cycle=cycle_note,
                            retry=disconnect_retry_taps,
                            max_retry=DISCONNECT_MAX_RETRY_TAPS,
                            x=tx,
                            y=ty,
                            wait=0.0,
                        )
                    )
                    self.adb.tap(
                        tx,
                        ty,
                        jitter_px=4,
                        min_delay=0.18,
                        max_delay=0.28,
                        label=f"disconnect_retry_{disconnect_retry_taps}",
                        save_debug=(disconnect_retry_taps == 1),
                        base_frame=frame,
                        bbox=btn_bbox,
                        match_score=disc_score,
                    )
                    after_frame, after_state = self._wait_after_disconnect_action(
                        max_wait_sec=DISCONNECT_RETRY_WAIT_SEC,
                        interval_sec=0.28,
                        require_close_first=True,
                    )
                    if after_frame is not None:
                        pending_frame = after_frame
                    if after_state == "DISCONNECTED":
                        self.log(
                            self._t(
                                "bot_log_disc_retry_still",
                                retry=disconnect_retry_taps,
                                max_retry=DISCONNECT_MAX_RETRY_TAPS,
                            )
                        )
                    elif after_state == "UNKNOWN":
                        self.log(
                            self._t(
                                "bot_log_disc_retry_closed",
                                retry=disconnect_retry_taps,
                                max_retry=DISCONNECT_MAX_RETRY_TAPS,
                            )
                        )
                else:
                    disconnect_restart_cycles += 1
                    disconnect_retry_taps = 0
                    backoff_idx = min(
                        disconnect_restart_cycles - 1,
                        len(DISCONNECT_BACKOFF_SCHEDULE_SEC) - 1,
                    )
                    backoff_sec = float(DISCONNECT_BACKOFF_SCHEDULE_SEC[backoff_idx])
                    self._emit_stats(
                        bot_status=(
                            f"Bağlantı Koptu — Yeniden Başlatma #{disconnect_restart_cycles} "
                            f"({int(backoff_sec)}sn)"
                        )
                    )
                    self.log(
                        self._t(
                            "bot_log_disc_backoff",
                            max_retry=DISCONNECT_MAX_RETRY_TAPS,
                            cycle=disconnect_restart_cycles,
                            backoff=backoff_sec,
                            pkg=COC_PACKAGE_NAME,
                        )
                    )
                    if self._sleep_interruptible(backoff_sec):
                        break
                    ok_restart, restart_detail = self.adb.restart_game(COC_PACKAGE_NAME)
                    self.log(
                        self._t(
                            "bot_log_disc_restart_res",
                            cycle=disconnect_restart_cycles,
                            status="OK" if ok_restart else "WARN",
                            detail=restart_detail,
                        )
                    )
                    relaunch_frame, relaunch_state = self._wait_after_disconnect_action(
                        max_wait_sec=DISCONNECT_RELAUNCH_WAIT_SEC,
                        interval_sec=0.35,
                        require_close_first=False,
                    )
                    if relaunch_frame is not None:
                        pending_frame = relaunch_frame
                    if relaunch_state == "DISCONNECTED":
                        self.log(self._t("bot_log_disc_restart_fail", cycle=disconnect_restart_cycles))

            # ----------------------------------------------------------------
            # DURUM 1: SCOUT (Rakip Köy Ganimet Tarama Ekranı)
            # ----------------------------------------------------------------
            elif state == "SCOUT":
                if scout_started_at is None:
                    scout_started_at = time.monotonic()
                    round_skips = 0
                self._emit_stats(bot_status="Ganimet Taranıyor")

                # Bulut geçişi & OCR oturma doğrulaması (ardışık 2 taze karede tutarlı okuma)
                frame, settled_state, loot, loot_dbg, ocr_summary, ocr_stable = self._read_stable_scout_loot(
                    initial_frame=frame,
                    from_transition=scout_needs_settle,
                )
                scout_needs_settle = False
                if settled_state != "SCOUT":
                    pending_frame = frame
                    if settled_state in ("SEARCHING", "UNKNOWN"):
                        scout_needs_settle = True
                    continue

                own = self.reader.read_home_resources(frame, builder_menu_open=False)
                eg, ee, ed = loot["gold"], loot["elixir"], loot["dark_elixir"]
                passed, reason = self.cfg.check_loot_threshold(eg, ee, ed)

                # Bariz 0 veya eksik bulutlu okumada hemen 'İleri'ye basmadan önce kısa ek bekleme ile yeniden dene
                if (
                    not passed
                    and not self.adb.simulation_mode
                    and (eg == 0 or ee == 0 or not ocr_stable)
                    and scout_zero_retries < 2
                ):
                    scout_zero_retries += 1
                    self.log(
                        self._t(
                            "bot_log_ocr_wait",
                            retry=scout_zero_retries,
                            gold=eg,
                            elixir=ee,
                            stable=ocr_stable,
                            summary=ocr_summary,
                        )
                    )
                    if not self._sleep_interruptible(0.30):
                        continue
                    break
                scout_zero_retries = 0

                self._emit_stats(
                    enemy_gold=eg,
                    enemy_elixir=ee,
                    enemy_dark_elixir=ed,
                    own_gold=own["gold"],
                    own_elixir=own["elixir"],
                    own_dark_elixir=own["dark_elixir"],
                )

                if passed:
                    with self._lock:
                        atk_num = int(self.stats.get("total_attacks", 0)) + 1
                    self._emit_stats(total_attacks=atk_num)
                    scout_elapsed = time.monotonic() - scout_started_at
                    avg_skip_note = (
                        self._t("bot_log_avg_skip_note", avg=scout_elapsed / round_skips)
                        if round_skips > 0
                        else ""
                    )
                    self.log(
                        self._t(
                            "bot_log_target_found",
                            num=atk_num,
                            reason=reason,
                            summary=ocr_summary,
                            elapsed=scout_elapsed,
                            skips=round_skips,
                            avg_note=avg_skip_note,
                        )
                    )
                    scout_started_at = None
                    round_skips = 0
                    battle_started_at = time.monotonic()
                    battle_wait_ticks = 0
                    last_rem_loot = None
                    battle_attack_counted = True
                    self._battle_loot_recorded = False
                    self._battle_initial_enemy_loot = (eg, ee, ed)
                    attacked_ok, post_atk_frame = self._execute_attack_sequence(scout_frame=frame)
                    if not attacked_ok:
                        # Zoom kurtarma veya bağlantı kopması nedeniyle saldırı iptal edildiyse sayacı geri al
                        self._emit_stats(total_attacks=max(0, atk_num - 1))
                        battle_started_at = None
                        battle_attack_counted = False
                        self._battle_initial_enemy_loot = None
                    if post_atk_frame is not None and (not attacked_ok or self.reader.detect_screen_state(post_atk_frame) == "DISCONNECTED"):
                        pending_frame = post_atk_frame
                else:
                    round_skips += 1
                    with self._lock:
                        skip_num = int(self.stats.get("skipped_villages", 0)) + 1
                    self._emit_stats(skipped_villages=skip_num)
                    self.log(
                        self._t("bot_log_skipped", num=skip_num, reason=reason, summary=ocr_summary)
                    )
                    self.adb.tap_button(
                        "next_village",
                        min_delay=0.14,
                        max_delay=0.22,
                        save_debug=False,
                        base_frame=frame,
                    )
                    tap_done_ts = time.monotonic()
                    scout_needs_settle = True
                    next_frame, _ = self._wait_after_next_village(
                        prev_loot=(eg, ee, ed),
                        max_wait_sec=3.8,
                        interval_sec=0.16,
                        min_timestamp=tap_done_ts,
                    )
                    if next_frame is not None:
                        pending_frame = next_frame

            # ----------------------------------------------------------------
            # DURUM 2: BATTLE_ACTIVE (Savaş Devam Ediyor)
            # ----------------------------------------------------------------
            elif state == "BATTLE_ACTIVE":
                # Saldırı başlatmadan (bulut geçişinde) tekil karede yanlış BATTLE_ACTIVE kilidine girmeyi önle
                if not self._in_active_battle and not self.adb.simulation_mode:
                    if not self._sleep_interruptible(0.22):
                        conf_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                        if conf_frame is not None:
                            conf_state = self.reader.detect_screen_state(conf_frame)
                            if conf_state != "BATTLE_ACTIVE":
                                self.log(self._t("bot_log_lock_guard", state=conf_state))
                                pending_frame = conf_frame
                                if conf_state in ("SEARCHING", "UNKNOWN"):
                                    scout_needs_settle = True
                                continue
                            frame = conf_frame

                self._in_active_battle = True
                if battle_started_at is None:
                    battle_started_at = time.monotonic()
                battle_wait_ticks += 1

                rem_loot = self.reader.read_enemy_loot(frame)
                rem_dbg = dict(self.reader.last_enemy_loot_debug)
                own = self.reader.read_home_resources(frame, builder_menu_open=False)

                # Son 1 dakika 4x hız butonu kontrolü (aynı savaşta en fazla 1 kez tıklanır)
                if not self._battle_4x_clicked:
                    spd = self.reader.find_battle_speed_button(frame)
                    if spd["visible"]:
                        if spd["mode"] == "4x":
                            self._battle_4x_clicked = True
                            self.log(self._t("bot_log_speed_already", score=spd["score"]))
                        else:
                            sx, sy = spd["center"]
                            self.log(
                                self._t("bot_log_speed_tap", mode=spd["mode"], x=sx, y=sy, score=spd["score"])
                            )
                            self.adb.tap(
                                sx,
                                sy,
                                jitter_px=4,
                                min_delay=0.18,
                                max_delay=0.28,
                                label="battle_last_minute_4x",
                                save_debug=False,
                                capture_after=False,
                                base_frame=frame,
                                bbox=spd["bbox"],
                                match_score=spd["score"],
                            )
                            self._battle_4x_clicked = True

                self._emit_stats(
                    bot_status="Savaş Devam Ediyor (4x)" if self._battle_4x_clicked else "Savaş Devam Ediyor",
                    enemy_gold=rem_loot["gold"],
                    enemy_elixir=rem_loot["elixir"],
                    enemy_dark_elixir=rem_loot["dark_elixir"],
                    own_gold=own["gold"],
                    own_elixir=own["elixir"],
                    own_dark_elixir=own["dark_elixir"],
                )

                now_b = time.monotonic()
                cur_rem = (rem_loot["gold"], rem_loot["elixir"], rem_loot["dark_elixir"])
                elapsed_b = now_b - battle_started_at
                post_deploy_sec = (
                    now_b - self._battle_deploy_finished_at
                    if self._battle_deploy_finished_at is not None
                    else elapsed_b
                )

                # Akıllı Marjinal Erken Çıkış + Sabit Üst Süre (Hard Timeout) Değerlendirmesi
                smart_enabled = self.cfg.get_smart_early_exit()
                early_exit_sec = self.cfg.get_early_exit_sec()
                star_mode = self.cfg.get_early_exit_star_mode()
                waiting_for_star = False

                # Savaş sırasında tek bir kaynak 0'a inebilir (diğeri pozitifken); yalnız gerçek
                # düşük OCR güveni / bulut örtüsünü belirsiz say (tek karelik 0 sıçramasını tracker süzer)
                g_unc = rem_loot["gold"] > 0 and bool(rem_dbg.get("gold", {}).get("uncertain", False))
                e_unc = rem_loot["elixir"] > 0 and bool(rem_dbg.get("elixir", {}).get("uncertain", False))
                battle_ocr_uncertain = (
                    g_unc
                    or e_unc
                    or float(rem_dbg.get("loot_cloud_ratio", 0.0)) > 0.24
                )

                session_rate_ps, completed_rounds = self.get_session_loot_per_second()
                star_info: Optional[Dict[str, Any]] = None
                has_star = False
                if (smart_enabled or (early_exit_sec > 0 and elapsed_b >= early_exit_sec)) and star_mode == "wait_one_star":
                    star_info = self.reader.has_battle_star(frame)
                    has_star = bool(star_info["has_star"])
                    if has_star:
                        self._battle_had_star = True

                decision = self.marginal_tracker.evaluate(
                    now=now_b,
                    gold=rem_loot["gold"],
                    elixir=rem_loot["elixir"],
                    battle_elapsed_sec=elapsed_b,
                    post_deploy_elapsed_sec=post_deploy_sec,
                    session_avg_ge_per_sec=session_rate_ps,
                    completed_battles=completed_rounds,
                    has_star=has_star,
                    star_mode=star_mode,
                    hard_timeout_sec=early_exit_sec,
                    smart_enabled=smart_enabled,
                    uncertain=battle_ocr_uncertain,
                )

                if battle_wait_ticks == 1 or cur_rem != last_rem_loot or battle_wait_ticks % 4 == 0:
                    rate_note = ""
                    if smart_enabled and decision.instant_rate is not None:
                        rate_note = self._t(
                            "bot_log_battle_rate_note",
                            inst=f"{decision.instant_rate:,.0f}",
                            bench=f"{decision.threshold_rate:,.0f}",
                        )
                    self.log(
                        self._t(
                            "bot_log_battle_active",
                            elapsed=elapsed_b,
                            gold=rem_loot["gold"],
                            elixir=rem_loot["elixir"],
                            dark=rem_loot["dark_elixir"],
                            rate_note=rate_note,
                        )
                    )
                    last_rem_loot = cur_rem

                if decision.should_exit:
                    ee_frame, _ = self._perform_early_exit(
                        frame=frame,
                        elapsed_sec=elapsed_b,
                        configured_sec=early_exit_sec,
                        star_mode=star_mode,
                        star_info=star_info,
                        decision=decision,
                    )
                    if ee_frame is not None:
                        pending_frame = ee_frame
                    continue

                if decision.waiting_for_star:
                    waiting_for_star = True
                    self._emit_stats(
                        bot_status=f"Erken Çıkış — 1 Yıldız Bekleniyor ({int(elapsed_b)}sn)"
                    )
                    if battle_wait_ticks == 1 or battle_wait_ticks % 5 == 0:
                        st_b = (star_info or {}).get("bitir_score", 0.0)
                        st_t = (star_info or {}).get("teslim_score", 0.0)
                        st_px = (star_info or {}).get("star_px", 0)
                        if decision.reason == "hard_timeout_waiting_star":
                            wait_hdr = f"Sabit süre doldu ({elapsed_b:.1f}sn >= {early_exit_sec}sn)"
                        elif decision.reason == "low_loot_waiting_star":
                            wait_hdr = f"Kalan ganimet düşük ({decision.remaining_ge:,} A+İ)"
                        else:
                            inst_s = f"{decision.instant_rate:,.0f}" if decision.instant_rate is not None else "?"
                            wait_hdr = (
                                f"Marjinal hız eşik altında ({inst_s} < {decision.threshold_rate:,.0f} A+İ/sn)"
                            )
                        self.log(
                            self._t("bot_log_ee_wait_star", hdr=wait_hdr, b=st_b, t=st_t, px=st_px)
                        )

                if self.adb.simulation_mode:
                    if self._sleep_interruptible(0.35):
                        break
                    self.adb.advance_simulation_step(target_index=8)
                else:
                    poll_sec = 0.60 if waiting_for_star else (0.75 if self._battle_4x_clicked else 1.00)
                    if self._sleep_interruptible(poll_sec):
                        break

            # ----------------------------------------------------------------
            # DURUM 3: BATTLE_END (Zafer / Savaş Sonu Ekranı)
            # ----------------------------------------------------------------
            elif state == "BATTLE_END":
                had_star_before_end = self._battle_had_star
                self._in_active_battle = False
                self._returning_home = True
                self._battle_4x_clicked = False
                self._siege_deployed_in_battle = False
                self._battle_had_star = False
                self._battle_deploy_finished_at = None
                self.marginal_tracker.reset()
                battle_attack_counted = False
                battle_wait_ticks = 0
                last_rem_loot = None
                false_battle_scout_since = None
                false_battle_ref_loot = None
                false_battle_scout_hits = 0

                now_end = time.monotonic()
                battle_dur_sec = 0.0
                battle_dur_note = ""
                if battle_started_at is not None:
                    battle_dur_sec = max(0.0, now_end - battle_started_at)
                    battle_dur_note = f" | Savaş süresi: {battle_dur_sec:.1f}sn"
                    battle_started_at = None
                round_dur = max(0.0, now_end - round_started_at)
                round_started_at = now_end
                with self._lock:
                    self._completed_rounds_count += 1
                    self._completed_rounds_total_sec += round_dur

                # Savaş sonu ekranı oturma beklemesi (1.35 sn) + bonus & 2-kare stabilite doğrulaması
                frame, summary, settle_meta = self._read_settled_victory_summary(
                    initial_frame=frame,
                    had_battle_star=had_star_before_end,
                )
                won = summary["loot"]
                bonus = summary["bonus"]
                tot_battle = summary["total"]
                if not self.adb.simulation_mode:
                    self.log(
                        self._t(
                            "bot_log_victory_verify",
                            waited=settle_meta["waited_sec"],
                            polls=settle_meta["polls"],
                            star="1+★" if settle_meta["has_star"] else "0★",
                            gold=won["gold"],
                            elixir=won["elixir"],
                            dark=won["dark_elixir"],
                            bg=bonus["gold"],
                            be=bonus["elixir"],
                            bd=bonus["dark_elixir"],
                        )
                    )
                self._emit_stats(
                    bot_status="Savaş Bitti (Eve Dönülüyor)",
                    enemy_gold=tot_battle["gold"],
                    enemy_elixir=tot_battle["elixir"],
                    enemy_dark_elixir=tot_battle["dark_elixir"],
                )
                if bonus.get("present") and (
                    bonus["gold"] > 0 or bonus["elixir"] > 0 or bonus["dark_elixir"] > 0
                ):
                    bonus_log = self._t(
                        "bot_log_victory_bonus",
                        bg=bonus["gold"],
                        be=bonus["elixir"],
                        bd=bonus["dark_elixir"],
                    )
                else:
                    bonus_log = self._t("bot_log_victory_no_bonus")
                self.log(
                    self._t(
                        "bot_log_victory",
                        gold=won["gold"],
                        elixir=won["elixir"],
                        dark=won["dark_elixir"],
                        bonus_log=bonus_log,
                        dur_note=f" | {round_dur:.1f}{self._t('unit_sec')}",
                    )
                )
                if not self._battle_loot_recorded and (
                    tot_battle["gold"] > 0
                    or tot_battle["elixir"] > 0
                    or tot_battle["dark_elixir"] > 0
                ):
                    self._record_collected_loot(
                        won["gold"],
                        won["elixir"],
                        won["dark_elixir"],
                        bonus_gold=bonus["gold"],
                        bonus_elixir=bonus["elixir"],
                        bonus_dark_elixir=bonus["dark_elixir"],
                        source="zafer",
                    )
                    self._record_battle_history(
                        gold=won["gold"],
                        elixir=won["elixir"],
                        dark_elixir=won["dark_elixir"],
                        bonus_gold=bonus["gold"],
                        bonus_elixir=bonus["elixir"],
                        bonus_dark_elixir=bonus["dark_elixir"],
                        duration_sec=battle_dur_sec if battle_dur_sec > 0 else round_dur,
                    )
                    self._battle_loot_recorded = True
                    self._battle_initial_enemy_loot = None
                return_home_started_at = time.monotonic()
                home_needs_settle = True
                self.log(self._t("bot_log_victory_return"))
                self.adb.tap_button(
                    "return_home",
                    min_delay=0.10,
                    max_delay=0.16,
                    save_debug=False,
                    base_frame=frame,
                )
                ret_tap_ts = time.monotonic()
                ret_frame, ret_state = self._wait_for_states(
                    (
                        "HOME_VILLAGE",
                        "STAR_BONUS",
                        "STAR_BONUS_CHEST",
                        "BUILDER_MENU",
                        "BUILDER_MENU_WALL_SELECTED",
                        "WALL_CONFIRM_MODAL",
                    ),
                    max_wait_sec=3.5,
                    interval_sec=0.16,
                    min_timestamp=ret_tap_ts,
                )
                if ret_frame is not None:
                    pending_frame = ret_frame
                    if ret_state in (
                        "HOME_VILLAGE",
                        "STAR_BONUS",
                        "STAR_BONUS_CHEST",
                        "BUILDER_MENU",
                        "BUILDER_MENU_WALL_SELECTED",
                        "WALL_CONFIRM_MODAL",
                    ):
                        self._returning_home = False
                        ret_elapsed = time.monotonic() - return_home_started_at
                        return_home_started_at = None
                        self.log(self._t("bot_log_return_home_ready", elapsed=ret_elapsed))
                if self.check_loot_target_reached():
                    break

            # ----------------------------------------------------------------
            # DURUM 3.5: STAR_BONUS & STAR_BONUS_CHEST (Yıldız Bonusu & Sandık)
            # ----------------------------------------------------------------
            elif state == "STAR_BONUS":
                next_frame, next_state = self._handle_star_bonus_modal(frame)
                home_needs_settle = True
                if next_frame is not None:
                    pending_frame = next_frame
                if next_state == "STAR_BONUS_CHEST" and next_frame is not None:
                    chest_frame, _, _ = self._handle_star_bonus_chest(next_frame)
                    if chest_frame is not None:
                        pending_frame = chest_frame

            elif state == "STAR_BONUS_CHEST":
                chest_frame, _, _ = self._handle_star_bonus_chest(frame)
                home_needs_settle = True
                if chest_frame is not None:
                    pending_frame = chest_frame

            # ----------------------------------------------------------------
            # DURUM 4: HOME_VILLAGE (Ana Köy Ekranı)
            # ----------------------------------------------------------------
            elif state == "HOME_VILLAGE":
                frame, home_state, own, (avail_b, total_b), home_meta = self._read_settled_home_state(
                    initial_frame=frame,
                    from_transition=home_needs_settle,
                )
                home_needs_settle = False
                if home_state != "HOME_VILLAGE":
                    pending_frame = frame
                    continue

                self._emit_stats(
                    bot_status="Ana Köyde",
                    own_gold=own["gold"],
                    own_elixir=own["elixir"],
                    own_dark_elixir=own["dark_elixir"],
                    builders=f"{avail_b}/{total_b}" if total_b > 0 else "-/-",
                )
                settle_note = (
                    f" | Oturma: {home_meta['waited_sec']:.2f}sn ({home_meta['polls']} taze kare, "
                    f"stabil={'EVET' if home_meta['stable'] else 'HAYIR'})"
                    if not self.adb.simulation_mode
                    else ""
                )
                self.log(
                    self._t(
                        "bot_log_home_resources",
                        gold=own["gold"],
                        elixir=own["elixir"],
                        dark=own["dark_elixir"],
                        avail=avail_b,
                        total=total_b,
                        note=settle_note,
                    )
                )

                post_wall_frame = frame
                # Otomatik Duvar Basma Kararı (şeffaf tek satır karar logu + 2-kare mutabakatlı tetikleme)
                auto_wall_enabled = bool(self.cfg.get("auto_wall_upgrade", True))
                wall_thresh_m = float(self.cfg.get_wall_threshold_millions())
                wall_thresh = self.cfg.get_wall_upgrade_threshold()
                wall_pref = str(self.cfg.get("wall_resource_pref", "both"))
                g_txt = self._fmt_resource_m(own["gold"])
                e_txt = self._fmt_resource_m(own["elixir"])
                b_txt = f"{avail_b}" if total_b > 0 else "?"
                decision_prefix = self._t(
                    "bot_log_wall_decision_prefix",
                    gold=own["gold"],
                    elixir=own["elixir"],
                    thresh_m=f"{wall_thresh_m:.1f}",
                    thresh=wall_thresh,
                    avail=b_txt,
                    total=total_b,
                )

                if not auto_wall_enabled:
                    self.log(self._t("bot_log_wall_skip_off", prefix=decision_prefix))
                elif not bool(home_meta.get("resources_verified", True)) and not self.adb.simulation_mode:
                    self.log(
                        self._t(
                            "bot_log_wall_skip_thresh",
                            prefix=decision_prefix,
                            pref=wall_pref,
                        )
                    )
                elif total_b > 0 and avail_b <= 0:
                    self.log(self._t("bot_log_wall_skip_builder", prefix=decision_prefix))
                elif (
                    self.wall_upgrader.choose_upgrade_resource(
                        own["gold"], own["elixir"], min_required=wall_thresh
                    )
                    is None
                ):
                    self.log(self._t("bot_log_wall_skip_thresh", prefix=decision_prefix, pref=wall_pref))
                else:
                    self.log(self._t("bot_log_wall_triggered", prefix=decision_prefix, pref=wall_pref))
                    self._emit_stats(bot_status="Duvar Kontrolü")
                    upgraded = self.wall_upgrader.check_and_upgrade_walls(
                        initial_frame=frame,
                        stop_check=self._should_abort,
                        already_settled=bool(home_meta.get("stable", False)),
                        initial_resources=own,
                    )
                    if self.wall_upgrader.last_frame is not None:
                        post_wall_frame = self.wall_upgrader.last_frame
                    if upgraded > 0:
                        summary = self.wall_upgrader.last_batch_summary or {}
                        post_own = (
                            self.reader.read_home_resources(post_wall_frame, builder_menu_open=False)
                            if post_wall_frame is not None
                            else {"gold": 0, "elixir": 0, "dark_elixir": own["dark_elixir"]}
                        )
                        rem_g = post_own["gold"] if post_own["gold"] > 0 else int(summary.get("remaining_gold", own["gold"]))
                        rem_e = post_own["elixir"] if post_own["elixir"] > 0 else int(summary.get("remaining_elixir", own["elixir"]))
                        rem_d = post_own["dark_elixir"] if post_own["dark_elixir"] > 0 else own["dark_elixir"]
                        self._emit_stats(
                            own_gold=rem_g,
                            own_elixir=rem_e,
                            own_dark_elixir=rem_d,
                        )
                    # Duvar döngüsü sonrası açık menü kaldıysa 'Savaş'a basmadan önce temizce kapat
                    if post_wall_frame is not None and not self.adb.simulation_mode:
                        post_st = self.reader.detect_screen_state(post_wall_frame)
                        if post_st in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED", "WALL_CONFIRM_MODAL"):
                            self.log(self._t("bot_log_wall_menu_close", state=post_st))
                            close_btn = (
                                "wall_confirm_close"
                                if post_st == "WALL_CONFIRM_MODAL"
                                else "builder_menu_close"
                            )
                            self.adb.tap_button(
                                close_btn,
                                min_delay=0.38,
                                max_delay=0.50,
                                save_debug=False,
                                base_frame=post_wall_frame,
                            )
                            clean_frame, clean_st = self._wait_for_states(
                                ("HOME_VILLAGE",),
                                max_wait_sec=2.0,
                                interval_sec=0.18,
                                min_timestamp=time.monotonic(),
                            )
                            if clean_st != "HOME_VILLAGE":
                                self.adb.tap_button(
                                    "safe_grass_tap",
                                    min_delay=0.35,
                                    max_delay=0.48,
                                    save_debug=False,
                                    base_frame=clean_frame,
                                )
                                clean_frame, _ = self._wait_for_states(
                                    ("HOME_VILLAGE",),
                                    max_wait_sec=1.8,
                                    interval_sec=0.18,
                                    min_timestamp=time.monotonic(),
                                )
                            if clean_frame is not None:
                                post_wall_frame = clean_frame

                if self._should_abort() or self._wait_if_paused():
                    break

                if self.check_loot_target_reached():
                    break

                # Yeni Saldırı Başlat ("Savaş" butonuna tıkla)
                home_needs_settle = True
                self._emit_stats(bot_status="Savaşa Hazırlanıyor")
                self.log(self._t("bot_log_home_attack_tap"))
                self.adb.tap_button(
                    "home_attack",
                    min_delay=0.06,
                    max_delay=0.11,
                    save_debug=False,
                    capture_after=False,
                    base_frame=post_wall_frame,
                )
                atk_tap_ts = time.monotonic()
                atk_menu_frame, _ = self._wait_for_states(
                    ("ATTACK_MENU", "ARMY_MODAL", "SCOUT"),
                    max_wait_sec=2.0,
                    interval_sec=0.14,
                    min_timestamp=atk_tap_ts,
                )
                if atk_menu_frame is not None:
                    pending_frame = atk_menu_frame

            # ----------------------------------------------------------------
            # DURUM 5: BUILDER_MENU / WALL_SELECTED / WALL_CONFIRM_MODAL
            # ----------------------------------------------------------------
            elif state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED", "WALL_CONFIRM_MODAL"):
                if bool(self.cfg.get("auto_wall_upgrade", True)):
                    self._emit_stats(bot_status="Duvar Basılıyor")
                    self.wall_upgrader.check_and_upgrade_walls(
                        initial_frame=frame,
                        stop_check=self._should_abort,
                    )
                    if self.wall_upgrader.last_frame is not None:
                        pending_frame = self.wall_upgrader.last_frame
                else:
                    self.log(self._t("bot_log_home_wall_close"))
                    btn_close = "wall_confirm_close" if state == "WALL_CONFIRM_MODAL" else "builder_menu_close"
                    self.adb.tap_button(
                        btn_close,
                        min_delay=0.08,
                        max_delay=0.14,
                        save_debug=False,
                        base_frame=frame,
                    )
                    closed_frame, _ = self._wait_for_states(
                        ("HOME_VILLAGE", "BUILDER_MENU"),
                        max_wait_sec=1.8,
                        interval_sec=0.11,
                    )
                    if closed_frame is not None:
                        pending_frame = closed_frame

            # ----------------------------------------------------------------
            # DURUM 6: ATTACK_MENU ("Eşleşme Bul" Ekranı)
            # ----------------------------------------------------------------
            elif state == "ATTACK_MENU":
                self._emit_stats(bot_status="Eşleşme Aranıyor")
                self.log(self._t("bot_log_match_tap"))
                self.adb.tap_button(
                    "find_match",
                    min_delay=0.06,
                    max_delay=0.11,
                    save_debug=False,
                    base_frame=frame,
                )
                army_frame, _ = self._wait_for_states(
                    ("ARMY_MODAL", "SEARCHING", "SCOUT"),
                    max_wait_sec=2.0,
                    interval_sec=0.11,
                )
                if army_frame is not None:
                    pending_frame = army_frame

            # ----------------------------------------------------------------
            # DURUM 7: ARMY_MODAL ("Ordum -> Saldır!" Onay Penceresi)
            # ----------------------------------------------------------------
            elif state == "ARMY_MODAL":
                self._emit_stats(bot_status="Ordu Onaylanıyor")
                self.log(self._t("bot_log_army_confirm"))
                self.adb.tap_button(
                    "confirm_attack",
                    min_delay=0.06,
                    max_delay=0.12,
                    save_debug=False,
                    base_frame=frame,
                )
                scout_started_at = time.monotonic()
                round_skips = 0
                scout_needs_settle = True
                # Bulut geçişini bekleyip SCOUT açılır açılmaz erken çık (sabit 3 sn bekleme yok)
                search_frame, _ = self._wait_for_states(
                    ("SCOUT", "BATTLE_ACTIVE"),
                    max_wait_sec=2.2,
                    interval_sec=0.14,
                )
                if search_frame is not None:
                    pending_frame = search_frame

            # ----------------------------------------------------------------
            # DURUM 8: SEARCHING ("Rakip aranıyor..." Bulut Ekranı)
            # ----------------------------------------------------------------
            elif state == "SEARCHING":
                searching_ticks += 1
                scout_needs_settle = True
                self._emit_stats(bot_status="Rakip Aranıyor (Bulut)")
                if searching_ticks == 1 or searching_ticks % 8 == 0:
                    self.log(self._t("bot_log_clouds"))
                if self.adb.simulation_mode:
                    if self._sleep_interruptible(0.15):
                        break
                    self.adb.advance_simulation_step(target_index=17)
                else:
                    if self._sleep_interruptible(0.18):
                        break

            # ----------------------------------------------------------------
            # DURUM 9: UNKNOWN (Geçiş / Yükleme / Başka Uygulama / Sistem Diyaloğu)
            # ----------------------------------------------------------------
            else:
                now_mono = time.monotonic()
                if unknown_streak == 0 or unknown_started_at is None:
                    unknown_started_at = now_mono
                unknown_streak += 1
                unknown_elapsed = now_mono - unknown_started_at

                score_summary = self.reader.get_state_debug_summary(top_n=4)
                is_stalled = unknown_elapsed >= UNKNOWN_STALL_WARN_SEC

                if is_stalled:
                    self._emit_stats(
                        bot_status=f"Takılma Uyarısı ({int(unknown_elapsed)}sn | UNKNOWN #{unknown_streak})"
                    )
                else:
                    self._emit_stats(bot_status=f"Geçiş Bekleniyor (#{unknown_streak})")

                # İlk kare, erken dönem ve uzun takılmada spam'i önleyecek seyrek kayıt/log
                should_log_detail = (
                    unknown_streak in (1, 4, 6, UNKNOWN_RELAUNCH_THRESHOLD)
                    or (not is_stalled and unknown_streak % 15 == 0)
                    or (is_stalled and unknown_streak % 30 == 0)
                )
                if should_log_detail:
                    saved_name = "atlandi"
                    if unknown_streak in (1, 6, UNKNOWN_RELAUNCH_THRESHOLD) or unknown_streak % 60 == 0:
                        saved_unk = self.adb.save_debug_frame(
                            frame,
                            tag=f"unknown_state_{unknown_streak}",
                            banner_text=f"UNKNOWN #{unknown_streak} ({int(unknown_elapsed)}s) | {score_summary}",
                        )
                        saved_name = saved_unk.name if saved_unk is not None else "kayit_kapali"
                    self.log(
                        self._t(
                            "bot_log_unknown_state",
                            streak=unknown_streak,
                            elapsed=int(unknown_elapsed),
                            frame=saved_name,
                            scores=score_summary,
                        )
                    )

                # 1) Erken aşama (6. tur): olası oyun içi ufak seçim/diyalog için boş alana dokun veya oyunu öne al
                if unknown_streak == 6 and not self.adb.simulation_mode:
                    fg_pkg = self.adb.get_foreground_package()
                    if fg_pkg == COC_PACKAGE_NAME:
                        self.log(self._t("bot_log_recover_tap"))
                        self.adb.tap_button(
                            "safe_grass_tap",
                            min_delay=0.22,
                            max_delay=0.35,
                            save_debug=False,
                            base_frame=frame,
                        )
                    else:
                        self.log(
                            self._t("bot_log_recover_fg", pkg=fg_pkg or "unknown", coc=COC_PACKAGE_NAME)
                        )
                        self.adb.ensure_game_foreground(COC_PACKAGE_NAME)
                        last_relaunch_ts = now_mono
                        relaunch_attempts += 1

                # 2) Eşik aşımı (>= UNKNOWN_RELAUNCH_THRESHOLD): Oyunun ön planda olup olmadığını ADB ile kontrol et
                elif (
                    unknown_streak >= UNKNOWN_RELAUNCH_THRESHOLD
                    and not self.adb.simulation_mode
                    and (now_mono - last_relaunch_ts) >= UNKNOWN_RELAUNCH_COOLDOWN_SEC
                ):
                    relaunch_attempts += 1
                    was_fg, fg_detail = self.adb.ensure_game_foreground(COC_PACKAGE_NAME)
                    last_relaunch_ts = now_mono
                    if was_fg:
                        self.log(
                            self._t(
                                "bot_log_recover_still",
                                attempt=relaunch_attempts,
                                detail=fg_detail,
                                elapsed=int(unknown_elapsed),
                            )
                        )
                        if relaunch_attempts <= 3:
                            self.adb.tap_button(
                                "safe_grass_tap",
                                min_delay=0.22,
                                max_delay=0.35,
                                save_debug=False,
                                base_frame=frame,
                            )
                    else:
                        self.log(
                            self._t("bot_log_recover_relaunch", attempt=relaunch_attempts, detail=fg_detail)
                        )
                        relaunch_frame, _ = self._wait_for_states(
                            (
                                "HOME_VILLAGE",
                                "SCOUT",
                                "ATTACK_MENU",
                                "ARMY_MODAL",
                                "BATTLE_ACTIVE",
                                "BATTLE_END",
                                "SEARCHING",
                            ),
                            max_wait_sec=2.2,
                            interval_sec=0.22,
                        )
                        if relaunch_frame is not None:
                            pending_frame = relaunch_frame
                        continue

                # 3) Uzun süreli (2.5 dk+) ilerleme kaydedilememe uyarısı ve bekleme aralığını genişletme
                if is_stalled and not stall_warned:
                    stall_warned = True
                    fg_now = self.adb.get_foreground_package() if not self.adb.simulation_mode else COC_PACKAGE_NAME
                    self.log(
                        self._t(
                            "bot_log_critical_stall",
                            elapsed=int(unknown_elapsed),
                            streak=unknown_streak,
                            pkg=fg_now or "unknown",
                            scores=score_summary,
                        )
                    )

                if is_stalled:
                    wait_sec = 3.0
                elif unknown_streak <= 3:
                    wait_sec = 0.20
                else:
                    wait_sec = 0.50
                if self._sleep_interruptible(wait_sec):
                    break
