#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 - Savaş Geçmişi ve Analitik Veri Deposu (stats_store.py)
Her tamamlanan savaşın özetini bellekte ve `logs/battle_history.jsonl` dosyasında
hafif JSON Lines formatında saklar; saatlik verim trendi ve pattern bazlı
verimlilik analizlerini üretir.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import DATA_DIR

LOGS_DIR = DATA_DIR / "logs"
BATTLE_HISTORY_FILE = LOGS_DIR / "battle_history.jsonl"
WALL_HISTORY_FILE = LOGS_DIR / "wall_history.jsonl"

VALID_EXIT_REASONS: Tuple[str, ...] = ("smart_exit", "low_loot", "timeout", "natural")


def normalize_wall_resource(raw_res: Optional[str]) -> str:
    """Duvar yükseltme kaynağını kanonik 'gold' veya 'elixir' anahtarına çevirir."""
    txt = str(raw_res or "").strip().lower()
    if any(tok in txt for tok in ("elixir", "iksir", "İksir".lower())):
        return "elixir"
    return "gold"


def normalize_exit_reason(raw_reason: Optional[str]) -> str:
    """Farklı erken çıkış nedenlerini 4 kanonik etiketle normalize eder."""
    txt = str(raw_reason or "").strip().lower()
    if txt in VALID_EXIT_REASONS:
        return txt
    if txt in ("marginal_yield", "marginal", "smart"):
        return "smart_exit"
    if txt in ("low_remaining_loot", "low_loot"):
        return "low_loot"
    if txt in ("hard_timeout", "fixed_timeout", "timeout", "early_exit"):
        return "timeout"
    return "natural"


class BattleHistoryStore:
    """Oturum içi ve kalıcı (`logs/battle_history.jsonl`) savaş geçmişi yöneticisi."""

    def __init__(
        self,
        history_path: Path = BATTLE_HISTORY_FILE,
        wall_history_path: Optional[Path] = None,
        max_memory_records: int = 500,
    ) -> None:
        self.history_path = Path(history_path)
        self.wall_history_path = (
            Path(wall_history_path)
            if wall_history_path is not None
            else (
                WALL_HISTORY_FILE
                if self.history_path == BATTLE_HISTORY_FILE
                else self.history_path.parent / "wall_history.jsonl"
            )
        )
        self.max_memory_records = max(50, int(max_memory_records))
        self._lock = threading.Lock()
        self._all_records: List[Dict[str, Any]] = []
        self._session_records: List[Dict[str, Any]] = []
        self._all_walls: List[Dict[str, Any]] = []
        self._session_walls: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> List[Dict[str, Any]]:
        """Mevcut `battle_history.jsonl` ve `wall_history.jsonl` dosyalarını güvenli şekilde okur."""
        loaded: List[Dict[str, Any]] = []
        if self.history_path.exists():
            try:
                with open(self.history_path, "r", encoding="utf-8") as f:
                    for raw_line in f:
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            item = json.loads(line)
                            if isinstance(item, dict):
                                loaded.append(self._sanitize_record(item))
                        except json.JSONDecodeError:
                            continue
            except OSError:
                loaded = []
        if len(loaded) > self.max_memory_records:
            loaded = loaded[-self.max_memory_records :]

        loaded_walls: List[Dict[str, Any]] = []
        if self.wall_history_path.exists():
            try:
                with open(self.wall_history_path, "r", encoding="utf-8") as f:
                    for raw_line in f:
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            item = json.loads(line)
                            if isinstance(item, dict):
                                loaded_walls.append(self._sanitize_wall_record(item))
                        except json.JSONDecodeError:
                            continue
            except OSError:
                loaded_walls = []

        with self._lock:
            self._all_records = loaded
            self._all_walls = loaded_walls
        return list(loaded)

    @staticmethod
    def _sanitize_wall_record(raw: Dict[str, Any]) -> Dict[str, Any]:
        ts = str(raw.get("timestamp") or datetime.now().isoformat(timespec="seconds"))
        resource = normalize_wall_resource(raw.get("resource"))
        cost = max(0, int(raw.get("cost", 0) or 0))
        return {
            "timestamp": ts,
            "resource": resource,
            "cost": cost,
        }

    @staticmethod
    def _sanitize_record(raw: Dict[str, Any]) -> Dict[str, Any]:
        ts = str(raw.get("timestamp") or datetime.now().isoformat(timespec="seconds"))
        pattern = str(raw.get("pattern") or "sweep_ltr").strip() or "sweep_ltr"
        gold = max(0, int(raw.get("gold", 0) or 0))
        elixir = max(0, int(raw.get("elixir", 0) or 0))
        dark_elixir = max(0, int(raw.get("dark_elixir", 0) or 0))
        bonus_gold = max(0, int(raw.get("bonus_gold", 0) or 0))
        bonus_elixir = max(0, int(raw.get("bonus_elixir", 0) or 0))
        bonus_dark = max(0, int(raw.get("bonus_dark_elixir", 0) or 0))
        duration_sec = round(max(0.0, float(raw.get("duration_sec", 0.0) or 0.0)), 1)
        exit_reason = normalize_exit_reason(raw.get("exit_reason"))
        session_lph = max(0, int(raw.get("session_lph", 0) or 0))
        return {
            "timestamp": ts,
            "pattern": pattern,
            "gold": gold,
            "elixir": elixir,
            "dark_elixir": dark_elixir,
            "bonus_gold": bonus_gold,
            "bonus_elixir": bonus_elixir,
            "bonus_dark_elixir": bonus_dark,
            "duration_sec": duration_sec,
            "exit_reason": exit_reason,
            "session_lph": session_lph,
        }

    def record_battle(
        self,
        *,
        pattern: str,
        gold: int,
        elixir: int,
        dark_elixir: int = 0,
        bonus_gold: int = 0,
        bonus_elixir: int = 0,
        bonus_dark_elixir: int = 0,
        duration_sec: float = 0.0,
        exit_reason: str = "natural",
        session_lph: int = 0,
        timestamp: Optional[str] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Tamamlanan bir savaşın özetini belleğe ve JSONL dosyasına ekler."""
        rec = self._sanitize_record(
            {
                "timestamp": timestamp or datetime.now().isoformat(timespec="seconds"),
                "pattern": pattern,
                "gold": gold,
                "elixir": elixir,
                "dark_elixir": dark_elixir,
                "bonus_gold": bonus_gold,
                "bonus_elixir": bonus_elixir,
                "bonus_dark_elixir": bonus_dark_elixir,
                "duration_sec": duration_sec,
                "exit_reason": exit_reason,
                "session_lph": session_lph,
            }
        )
        with self._lock:
            self._session_records.append(rec)
            self._all_records.append(rec)
            if len(self._all_records) > self.max_memory_records:
                self._all_records = self._all_records[-self.max_memory_records :]

        if persist:
            try:
                self.history_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.history_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return dict(rec)

    def record_wall_upgrade(
        self,
        resource: str,
        *,
        cost: int = 0,
        timestamp: Optional[str] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Başarılı bir duvar yükseltmesini belleğe ve `logs/wall_history.jsonl` dosyasına ekler."""
        rec = self._sanitize_wall_record(
            {
                "timestamp": timestamp or datetime.now().isoformat(timespec="seconds"),
                "resource": resource,
                "cost": cost,
            }
        )
        with self._lock:
            self._session_walls.append(rec)
            self._all_walls.append(rec)

        if persist:
            try:
                self.wall_history_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.wall_history_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return dict(rec)

    def get_wall_stats(self, *, session_only: bool = False) -> Dict[str, int]:
        """Yükseltilen toplam duvar sayısını ve Altın/İksir kırılımını döndürür."""
        with self._lock:
            src = list(self._session_walls if session_only else self._all_walls)
        gold_cnt = sum(1 for r in src if r.get("resource") == "gold")
        elixir_cnt = sum(1 for r in src if r.get("resource") == "elixir")
        return {
            "total": len(src),
            "gold": gold_cnt,
            "elixir": elixir_cnt,
        }

    def clear_session(self) -> None:
        """Yalnızca aktif oturum belleğini temizler; kalıcı geçmiş dosyalarına dokunmaz."""
        with self._lock:
            self._session_records.clear()
            self._session_walls.clear()

    def clear_all(self, *, persist: bool = True) -> None:
        """Hem bellek içi (oturum + tüm geçmiş) hem de diskteki savaş/duvar geçmiş dosyalarını sıfırlar."""
        with self._lock:
            self._session_records.clear()
            self._all_records.clear()
            self._session_walls.clear()
            self._all_walls.clear()
            if persist:
                for path in (self.history_path, self.wall_history_path):
                    try:
                        if path.exists():
                            with open(path, "w", encoding="utf-8"):
                                pass
                    except OSError:
                        pass

    def _select_records(self, session_only: bool) -> List[Dict[str, Any]]:
        with self._lock:
            src = self._session_records if session_only else self._all_records
            return [dict(r) for r in src]

    def count(self, session_only: bool = False) -> int:
        with self._lock:
            return len(self._session_records if session_only else self._all_records)

    def get_data_signature(self, *, session_only: bool = False) -> Tuple[int, int, str]:
        """Analiz sekmesi dirty-check için hafif O(1) veri imzası `(battle_count, wall_count, last_battle_ts)`."""
        with self._lock:
            recs = self._session_records if session_only else self._all_records
            walls = self._session_walls if session_only else self._all_walls
            last_ts = str(recs[-1].get("timestamp", "")) if recs else ""
            return (len(recs), len(walls), last_ts)

    def get_recent_battles(
        self,
        limit: int = 60,
        *,
        session_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Son savaşları yeniden eskiye doğru döndürür."""
        recs = self._select_records(session_only)
        if limit > 0:
            recs = recs[-limit:]
        recs.reverse()
        return recs

    @staticmethod
    def battle_total_ge(rec: Dict[str, Any]) -> int:
        """Tek bir savaşın toplam Altın+İksir (Ganimet + Bonus) kazancını döndürür."""
        return (
            int(rec.get("gold", 0))
            + int(rec.get("elixir", 0))
            + int(rec.get("bonus_gold", 0))
            + int(rec.get("bonus_elixir", 0))
        )

    @staticmethod
    def format_time_hhmm(timestamp: str) -> str:
        """ISO zaman damgasından `HH:MM` etiketini çıkarır."""
        txt = str(timestamp or "")
        if "T" in txt:
            part = txt.split("T", 1)[1]
            return part[:5]
        if " " in txt:
            part = txt.split(" ", 1)[1]
            return part[:5]
        return txt[:5] if len(txt) >= 5 else "--:--"

    def get_hourly_trend_points(
        self,
        limit: int = 36,
        *,
        session_only: bool = False,
    ) -> List[Tuple[str, int]]:
        """
        Saatlik verim çizgi grafiği için kronolojik `[(HH:MM, ganimet/saat), ...]` noktalarını döndürür.
        `session_lph` kaydı yoksa savaş kazancı ve tahmini tur süresinden anlık saatlik hız türetir.
        """
        recs = self._select_records(session_only)
        if limit > 0 and len(recs) > limit:
            recs = recs[-limit:]

        points: List[Tuple[str, int]] = []
        cum_ge = 0
        cum_sec = 0.0
        for rec in recs:
            lbl = self.format_time_hhmm(str(rec.get("timestamp", "")))
            lph = int(rec.get("session_lph", 0))
            total_ge = self.battle_total_ge(rec)
            est_round_sec = max(25.0, float(rec.get("duration_sec", 0.0)) + 20.0)
            cum_ge += total_ge
            cum_sec += est_round_sec
            if lph <= 0:
                lph = int(round((cum_ge / max(1.0, cum_sec)) * 3600.0))
            points.append((lbl, max(0, lph)))
        return points

    def get_pattern_efficiency(
        self,
        *,
        session_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Pattern bazlı ortalama toplam ganimet ve savaş sayısını
        en verimliden aza doğru sıralı liste olarak döndürür.
        """
        recs = self._select_records(session_only)
        buckets: Dict[str, List[int]] = {}
        for rec in recs:
            pat = str(rec.get("pattern") or "sweep_ltr")
            buckets.setdefault(pat, []).append(self.battle_total_ge(rec))

        rows: List[Dict[str, Any]] = []
        for pat, totals in buckets.items():
            cnt = len(totals)
            sum_ge = sum(totals)
            avg_ge = int(round(sum_ge / cnt)) if cnt > 0 else 0
            rows.append(
                {
                    "pattern": pat,
                    "battles": cnt,
                    "avg_total_ge": avg_ge,
                    "total_ge": sum_ge,
                }
            )
        rows.sort(key=lambda item: (-item["avg_total_ge"], -item["battles"], item["pattern"]))
        return rows

    def get_summary_stats(self, *, session_only: bool = False) -> Dict[str, Any]:
        """
        Analiz sekmesi üst özet şeridi için toplam ganimet (Altın/İksir/Kİ),
        lig bonusu katkısı (% pay dahil), savaş ortalamaları ve çıkış dağılımını hesaplar.
        """
        recs = self._select_records(session_only)
        battles = len(recs)
        raid_gold = sum(int(r.get("gold", 0)) for r in recs)
        raid_elixir = sum(int(r.get("elixir", 0)) for r in recs)
        raid_dark = sum(int(r.get("dark_elixir", 0)) for r in recs)
        bonus_gold = sum(int(r.get("bonus_gold", 0)) for r in recs)
        bonus_elixir = sum(int(r.get("bonus_elixir", 0)) for r in recs)
        bonus_dark = sum(int(r.get("bonus_dark_elixir", 0)) for r in recs)

        total_gold = raid_gold + bonus_gold
        total_elixir = raid_elixir + bonus_elixir
        total_dark = raid_dark + bonus_dark
        total_ge = total_gold + total_elixir
        bonus_ge = bonus_gold + bonus_elixir
        bonus_pct = round((bonus_ge / float(total_ge)) * 100.0, 1) if total_ge > 0 else 0.0

        avg_ge = int(round(total_ge / float(battles))) if battles > 0 else 0
        avg_dur = (
            round(sum(float(r.get("duration_sec", 0.0)) for r in recs) / float(battles), 1)
            if battles > 0
            else 0.0
        )

        exit_counts: Dict[str, int] = {k: 0 for k in VALID_EXIT_REASONS}
        for r in recs:
            key = normalize_exit_reason(r.get("exit_reason"))
            exit_counts[key] = exit_counts.get(key, 0) + 1

        best_battle_ge = max((self.battle_total_ge(r) for r in recs), default=0)
        early_exit_count = (
            exit_counts.get("smart_exit", 0)
            + exit_counts.get("low_loot", 0)
            + exit_counts.get("timeout", 0)
        )
        early_exit_pct = round((early_exit_count / float(battles)) * 100.0, 1) if battles > 0 else 0.0
        natural_pct = round((exit_counts.get("natural", 0) / float(battles)) * 100.0, 1) if battles > 0 else 0.0
        est_total_sec = sum(max(25.0, float(r.get("duration_sec", 0.0)) + 20.0) for r in recs)

        return {
            "battles": battles,
            "total_gold": total_gold,
            "total_elixir": total_elixir,
            "total_dark_elixir": total_dark,
            "total_ge": total_ge,
            "bonus_ge": bonus_ge,
            "bonus_pct": bonus_pct,
            "avg_ge_per_battle": avg_ge,
            "avg_duration_sec": avg_dur,
            "exit_counts": exit_counts,
            "best_battle_ge": best_battle_ge,
            "early_exit_count": early_exit_count,
            "early_exit_pct": early_exit_pct,
            "natural_pct": natural_pct,
            "est_total_sec": est_total_sec,
        }


def compute_loot_target_progress(
    collected_ge: int,
    target_millions: float,
    hourly_rate_ge: float,
    *,
    lang: str = "tr",
) -> Dict[str, Any]:
    """
    Ganimet hedefi ilerlemesini, kalan miktarı ve tahmini süreyi (ETA) hesaplar.
    - `target_millions <= 0` ise hedef kapalı (`enabled=False`).
    - `collected >= target` ise `completed=True`, `remaining=0`, `eta_str='Tamamlandı'/'Completed'`.
    - `hourly_rate_ge <= 0` ise `eta_str='Hesaplanıyor...'/'Calculating...'`.
    """
    collected = max(0, int(collected_ge))
    t_m = float(target_millions or 0.0)
    if t_m <= 0.0:
        return {
            "enabled": False,
            "target": 0,
            "target_millions": 0.0,
            "collected": collected,
            "remaining": 0,
            "percent": 0.0,
            "progress": 0.0,
            "completed": False,
            "eta_sec": None,
            "eta_str": "",
        }

    target = max(1, int(round(t_m * 1_000_000.0)))
    remaining = max(0, target - collected)
    percent = round((collected / float(target)) * 100.0, 1)
    progress = max(0.0, min(1.0, collected / float(target)))
    completed = collected >= target
    is_en = str(lang).strip().lower() == "en"

    if completed:
        eta_sec: Optional[int] = 0
        eta_str = "Completed" if is_en else "Tamamlandı"
    elif float(hourly_rate_ge or 0.0) <= 0.0:
        eta_sec = None
        eta_str = "Calculating..." if is_en else "Hesaplanıyor..."
    else:
        eta_sec = max(1, int(round((remaining / float(hourly_rate_ge)) * 3600.0)))
        hours = eta_sec // 3600
        mins = (eta_sec % 3600) // 60
        if hours == 0 and mins == 0:
            mins = 1
        if is_en:
            eta_str = f"~{hours}h {mins}m" if hours > 0 else f"~{mins}m"
        else:
            eta_str = f"~{hours}s {mins}dk" if hours > 0 else f"~{mins}dk"

    return {
        "enabled": True,
        "target": target,
        "target_millions": t_m,
        "collected": collected,
        "remaining": remaining,
        "percent": percent,
        "progress": progress,
        "completed": completed,
        "eta_sec": eta_sec,
        "eta_str": eta_str,
    }


battle_history_store = BattleHistoryStore()
