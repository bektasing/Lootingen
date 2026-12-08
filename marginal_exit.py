#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 - Marjinal Verim (Matematiksel Erken Çıkış) Motoru (marginal_exit.py)
- `BATTLE_ACTIVE` sırasında kalan rakip ganimetini (`Altın + İksir`) düzenli aralıklarla (~1.6 sn)
  örnekler, OCR gürültülerini (`0` okumaları, yukarı sıçramalar, tek karelik hane düşüşleri)
  filtreler ve kayan pencerede (9 sn) anlık ganimet toplama hızını (`A+İ/sn`) hesaplar.
- Anlık hızı oturumun net ortalama hızı (`oturum_ort_A+İ/sn × 0.85`) veya ilk 1–2 tur için
  cold-start taban hızıyla (`18,000 A+İ/sn`) karşılaştırarak matematiksel erken çıkış kararı verir.
- Güvenlik kalkanları: dağıtım sonrası min. savaş süresi (`24 sn`), 1+ yıldız kilidi, ardışık
  3 düşük hız doğrulaması (~5–6 sn), `< 60,000 A+İ` hızlı çıkış ve sabit üst süre (hard timeout).
"""

from __future__ import annotations

import collections
from dataclasses import dataclass
from typing import Deque, Optional, Tuple

from config import (
    SMART_EXIT_COLD_START_MIN_ROUNDS,
    SMART_EXIT_COLD_START_RATE_PER_SEC,
    SMART_EXIT_CONSECUTIVE_LOW_SAMPLES,
    SMART_EXIT_LOW_LOOT_THRESHOLD,
    SMART_EXIT_MIN_BATTLE_SEC,
    SMART_EXIT_MIN_SESSION_RATE_FLOOR,
    SMART_EXIT_MIN_WINDOW_SPAN_SEC,
    SMART_EXIT_RATE_MULTIPLIER,
    SMART_EXIT_SAMPLE_INTERVAL_SEC,
    SMART_EXIT_WINDOW_SEC,
)


@dataclass
class MarginalExitDecision:
    """Tek bir `BATTLE_ACTIVE` değerlendirme turunun marjinal çıkış karar sonucu."""

    should_exit: bool = False
    waiting_for_star: bool = False
    reason: str = "continue"  # "continue" | "marginal_yield" | "low_remaining_loot" | "hard_timeout" | "*_waiting_star"
    instant_rate: Optional[float] = None
    session_rate: float = 0.0
    threshold_rate: float = 0.0
    used_cold_start: bool = False
    remaining_ge: Optional[int] = None
    low_rate_streak: int = 0
    window_span_sec: float = 0.0
    sample_count: int = 0
    post_deploy_sec: float = 0.0
    battle_elapsed_sec: float = 0.0
    outlier_filtered: bool = False


class MarginalYieldTracker:
    """
    Kayan pencereli, gürültü/outlier filtreli anlık ganimet toplama hızı (`A+İ/sn`)
    ve matematiksel erken çıkış karar yöneticisi.
    """

    def __init__(
        self,
        sample_interval_sec: float = SMART_EXIT_SAMPLE_INTERVAL_SEC,
        window_sec: float = SMART_EXIT_WINDOW_SEC,
        min_window_span_sec: float = SMART_EXIT_MIN_WINDOW_SPAN_SEC,
        rate_multiplier: float = SMART_EXIT_RATE_MULTIPLIER,
        cold_start_min_rounds: int = SMART_EXIT_COLD_START_MIN_ROUNDS,
        cold_start_rate_per_sec: float = SMART_EXIT_COLD_START_RATE_PER_SEC,
        min_session_rate_floor: float = SMART_EXIT_MIN_SESSION_RATE_FLOOR,
        min_battle_sec: float = SMART_EXIT_MIN_BATTLE_SEC,
        consecutive_low_samples: int = SMART_EXIT_CONSECUTIVE_LOW_SAMPLES,
        low_loot_threshold: int = SMART_EXIT_LOW_LOOT_THRESHOLD,
    ) -> None:
        self.sample_interval_sec = max(0.5, float(sample_interval_sec))
        self.window_sec = max(3.0, float(window_sec))
        self.min_window_span_sec = max(1.5, float(min_window_span_sec))
        self.rate_multiplier = max(0.1, min(2.0, float(rate_multiplier)))
        self.cold_start_min_rounds = max(0, int(cold_start_min_rounds))
        self.cold_start_rate_per_sec = max(1_000.0, float(cold_start_rate_per_sec))
        self.min_session_rate_floor = max(1_000.0, float(min_session_rate_floor))
        self.min_battle_sec = max(0.0, float(min_battle_sec))
        self.consecutive_low_samples = max(1, int(consecutive_low_samples))
        self.low_loot_threshold = max(0, int(low_loot_threshold))

        self._initial_ge: Optional[int] = None
        self._samples: Deque[Tuple[float, int]] = collections.deque()
        self._last_sample_ts: Optional[float] = None
        self._last_clean_ge: Optional[int] = None
        self._pending_drop: Optional[Tuple[float, int]] = None
        self._low_rate_streak: int = 0
        self._rejected_outliers: int = 0

    def reset(self, initial_gold: int = 0, initial_elixir: int = 0) -> None:
        """Yeni bir savaş için tüm kayan pencere ve sayaç durumunu sıfırlar."""
        init_ge = max(0, int(initial_gold)) + max(0, int(initial_elixir))
        self._initial_ge = init_ge if init_ge > 0 else None
        self._samples.clear()
        self._last_sample_ts = None
        self._last_clean_ge = None
        self._pending_drop = None
        self._low_rate_streak = 0
        self._rejected_outliers = 0

    @property
    def last_clean_ge(self) -> Optional[int]:
        return self._last_clean_ge

    @property
    def low_rate_streak(self) -> int:
        return self._low_rate_streak

    @property
    def rejected_outliers(self) -> int:
        return self._rejected_outliers

    def _prune_window(self, now: float) -> None:
        """Kayan pencerenin dışındaki eski örnekleri temizler; hız hesabı için 1 sınır çapası korur."""
        cutoff = now - self.window_sec
        while len(self._samples) > 2 and self._samples[1][0] <= cutoff:
            self._samples.popleft()

    def add_sample(
        self,
        now: float,
        gold: int,
        elixir: int,
        uncertain: bool = False,
        force: bool = False,
    ) -> Tuple[bool, bool]:
        """
        Yeni bir kalan ganimet ölçümünü gürültü filtresinden geçirerek kayan pencereye ekler.
        Dönüş: `(ornek_kabul_edildi_mi, outlier_reddedildi_mi)`
        - Örnekleme aralığı (`sample_interval_sec`) henüz dolmadıysa (`force=False`) `(False, False)` döner.
        - OCR `0` okuması, ganimetin yukarı sıçraması veya tek karelik olağandışı hane düşüşü
          outlier olarak filtrelenir (`(False, True)`).
        """
        if not force and self._last_sample_ts is not None:
            if (now - self._last_sample_ts) < self.sample_interval_sec:
                return False, False

        total_ge = max(0, int(gold)) + max(0, int(elixir))

        # 1) OCR belirsizse (bulut/düşük güven) örneği gürültü say ve pencereyi kirletme
        if uncertain:
            self._rejected_outliers += 1
            return False, True

        # 2) Başlangıç SCOUT ganimetinin belirgin üstüne sıçrayan OCR hatasını reddet
        if self._initial_ge is not None and total_ge > int(self._initial_ge * 1.03):
            self._rejected_outliers += 1
            return False, True

        # 3) İlk temiz örnek kurulurken anlık 0 okumasını tek karede kabul etme
        if self._last_clean_ge is None:
            if total_ge == 0 and (self._initial_ge is None or self._initial_ge >= 80_000):
                if (
                    self._pending_drop is not None
                    and self._pending_drop[1] == 0
                    and (now - self._pending_drop[0]) >= 0.8
                ):
                    # Ardışık 2 ayrı zamanlı 0 doğrulandı -> gerçek 0
                    self._pending_drop = None
                else:
                    if self._pending_drop is None or self._pending_drop[1] != 0:
                        self._pending_drop = (now, 0)
                    self._rejected_outliers += 1
                    return False, True
            self._pending_drop = None
            self._last_clean_ge = total_ge
            self._last_sample_ts = now
            self._samples.append((now, total_ge))
            return True, False

        prev_ge = self._last_clean_ge
        prev_ts = self._last_sample_ts if self._last_sample_ts is not None else now
        dt = max(0.0, now - prev_ts)

        # 4) Monotoniklik kuralı: Savaşta kalan rakip ganimeti artamaz -> yukarı sıçramayı reddet
        if total_ge > prev_ge:
            self._pending_drop = None
            self._rejected_outliers += 1
            return False, True

        # 5) Tek karelik 0 okuması veya fiziksel olarak imkânsız ani düşüş (>120K A+İ/sn veya hane kaybı) koruması
        drop = prev_ge - total_ge
        sudden_zero = (total_ge == 0) and (prev_ge >= 80_000)
        implied_rate = drop / max(1.0, dt)
        suspicious_drop = (drop > 350_000 and implied_rate > 120_000.0) or (
            dt < 4.0 and drop > max(350_000, int(prev_ge * 0.45))
        )

        if sudden_zero or suspicious_drop:
            # En az 0.8sn sonra aynı/daha düşük seviyeyi doğrulayan ikinci ölçüm geldiyse gerçek düşüştür
            if (
                self._pending_drop is not None
                and total_ge <= self._pending_drop[1] + 25_000
                and (now - self._pending_drop[0]) >= 0.8
            ):
                self._pending_drop = None
            else:
                if self._pending_drop is None or total_ge > self._pending_drop[1] + 25_000:
                    self._pending_drop = (now, total_ge)
                self._rejected_outliers += 1
                return False, True
        else:
            self._pending_drop = None

        self._last_clean_ge = total_ge
        self._last_sample_ts = now
        self._samples.append((now, total_ge))
        self._prune_window(now)
        return True, False

    def compute_instant_rate(self, now: Optional[float] = None) -> Tuple[Optional[float], float]:
        """
        Kayan penceredeki temiz örneklerden anlık ganimet toplama hızını (`A+İ/sn`) ve
        pencere zaman açıklığını (`span_sec`) döndürür.
        Yeterli pencere oluşmadıysa `(None, span_sec)` döner.
        """
        if now is not None:
            self._prune_window(now)
        if len(self._samples) < 2:
            return None, 0.0
        t_old, ge_old = self._samples[0]
        t_new, ge_new = self._samples[-1]
        span = max(0.0, t_new - t_old)
        if span < self.min_window_span_sec:
            return None, round(span, 2)
        gained = max(0, ge_old - ge_new)
        return round(gained / span, 1), round(span, 2)

    def compute_threshold_rate(
        self,
        session_avg_ge_per_sec: float,
        completed_battles: int,
    ) -> Tuple[float, bool]:
        """
        Hedef marjinal çıkış hız eşiğini (`A+İ/sn`) ve cold-start kullanılıp kullanılmadığını döndürür.
        - İlk 1–2 savaşta (`completed_battles < cold_start_min_rounds`) veya geçerli oturum ortalaması
          yoksa sabit cold-start taban hızı (`18,000 A+İ/sn`) kullanılır.
        - Yeterli savaş varsa `max(session_avg_ge_per_sec, floor) * rate_multiplier` kullanılır.
        """
        if completed_battles < self.cold_start_min_rounds or session_avg_ge_per_sec <= 0.0:
            return round(self.cold_start_rate_per_sec, 1), True
        effective_session = max(float(session_avg_ge_per_sec), self.min_session_rate_floor)
        return round(effective_session * self.rate_multiplier, 1), False

    def evaluate(
        self,
        now: float,
        gold: int,
        elixir: int,
        battle_elapsed_sec: float,
        post_deploy_elapsed_sec: float,
        session_avg_ge_per_sec: float,
        completed_battles: int,
        has_star: bool,
        star_mode: str = "wait_one_star",
        hard_timeout_sec: int = 80,
        smart_enabled: bool = True,
        uncertain: bool = False,
        force_sample: bool = False,
    ) -> MarginalExitDecision:
        """
        Hem örnekleme/filtreleme hem de tüm koruma kalkanlarını (min. süre, 1+ yıldız,
        ardışık 3 örnek, `< 60K` hızlı çıkış, sabit hard timeout) değerlendirip çıkış kararı döndürür.
        """
        accepted, rejected = self.add_sample(
            now=now,
            gold=gold,
            elixir=elixir,
            uncertain=uncertain,
            force=force_sample,
        )
        instant_rate, span_sec = self.compute_instant_rate(now=now)
        threshold_rate, used_cold_start = self.compute_threshold_rate(
            session_avg_ge_per_sec=session_avg_ge_per_sec,
            completed_battles=completed_battles,
        )
        star_ok = (star_mode == "immediate") or bool(has_star)

        base = MarginalExitDecision(
            should_exit=False,
            waiting_for_star=False,
            reason="continue",
            instant_rate=instant_rate,
            session_rate=round(max(0.0, float(session_avg_ge_per_sec)), 1),
            threshold_rate=threshold_rate,
            used_cold_start=used_cold_start,
            remaining_ge=self._last_clean_ge,
            low_rate_streak=self._low_rate_streak,
            window_span_sec=span_sec,
            sample_count=len(self._samples),
            post_deploy_sec=round(max(0.0, float(post_deploy_elapsed_sec)), 1),
            battle_elapsed_sec=round(max(0.0, float(battle_elapsed_sec)), 1),
            outlier_filtered=rejected,
        )

        # 1) Sabit Üst Süre (Hard Timeout) — akıllı mod açık/kapalı fark etmeksizin her zaman güvenlik tavanıdır
        if hard_timeout_sec > 0 and battle_elapsed_sec >= float(hard_timeout_sec):
            if star_ok:
                base.should_exit = True
                base.reason = "hard_timeout"
            else:
                base.waiting_for_star = True
                base.reason = "hard_timeout_waiting_star"
            return base

        # Akıllı marjinal çıkış kapalıysa sadece sabit üst süre mantığı geçerlidir
        if not smart_enabled:
            return base

        # 2) Çok Düşük Kalan Ganimet (< 60,000 A+İ) Hızlı Çıkışı
        #    Temiz/filtrelenmiş kalan ganimet 60K altına indiyse min. savaş süresini beklemeden çık
        if (
            self._last_clean_ge is not None
            and self._last_clean_ge < self.low_loot_threshold
            and post_deploy_elapsed_sec >= 0.0
        ):
            if star_ok:
                base.should_exit = True
                base.reason = "low_remaining_loot"
            else:
                base.waiting_for_star = True
                base.reason = "low_loot_waiting_star"
            return base

        # 3) Minimum Savaş Süresi Kalkanı (asker/büyü bırakımı bittikten sonra en az 24 sn)
        if post_deploy_elapsed_sec < self.min_battle_sec:
            self._low_rate_streak = 0
            base.low_rate_streak = 0
            return base

        # 4) Marjinal Hız Düşüşü ve Ardışık Doğrulama (en az 3 ardışık örnek / ~5–6 sn)
        if accepted and instant_rate is not None:
            if instant_rate < threshold_rate:
                self._low_rate_streak += 1
            else:
                self._low_rate_streak = 0
            base.low_rate_streak = self._low_rate_streak

        if self._low_rate_streak >= self.consecutive_low_samples:
            if star_ok:
                base.should_exit = True
                base.reason = "marginal_yield"
            else:
                base.waiting_for_star = True
                base.reason = "marginal_waiting_star"
            return base

        return base
