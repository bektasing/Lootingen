#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 - Anti-Ban Çoklu Saldırı Pattern Motoru (attack_patterns.py)
Mevcut kalibre edilmiş konuşlandırma sınırlarını bozmadan 960+ farklı saldırı
kombinasyonu üretir:
  - 10 ana birlik dağıtım stili (`sweep_ltr`, `sweep_rtl`, `funnel_first`, `center_out`,
    `split_wave`, `pincer_in`, `left_heavy`, `right_heavy`, `triple_clusters`, `zigzag_sweep`)
  - 24 kahraman sırası permütasyonu (`4!`)
  - 2 büyü bırakım yönü (`LTR` / `RTL`)
  - 2 kuşatma makinesi zamanlaması (`before_heroes` / `mid_heroes`)
  - Güvenli oyun alanı sınırlarına sabitlenmiş (`clamp`) ±6–12 px birlik/kahraman/büyü
    ve ±4–6 px kuşatma makinesi mikro-sapması
"""

from __future__ import annotations

from collections import deque
import random
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Sequence, Tuple

from config import (
    ASYM_HEAVY_WING_RATIO,
    ATTACK_MICRO_JITTER_MAX_PX,
    ATTACK_MICRO_JITTER_MIN_PX,
    ATTACK_SAFE_PLAYFIELD_BOUNDS,
    FUNNEL_FIRST_PAUSE_MAX_SEC,
    FUNNEL_FIRST_PAUSE_MIN_SEC,
    SIEGE_MICRO_JITTER_MAX_PX,
    SIEGE_MICRO_JITTER_MIN_PX,
    SPLIT_WAVE_PAUSE_MAX_SEC,
    SPLIT_WAVE_PAUSE_MIN_SEC,
    SWEEP_CENTER_BIAS_STRENGTH,
    SWEEP_EDGE_INSET_RATIO,
    TRIPLE_CLUSTERS_PAUSE_MAX_SEC,
    TRIPLE_CLUSTERS_PAUSE_MIN_SEC,
    TROOP_DEPLOY_WAVE_SIZE,
    TROOP_PATTERN_WEIGHTS,
    ZIGZAG_SWEEP_PAUSE_MAX_SEC,
    ZIGZAG_SWEEP_PAUSE_MIN_SEC,
)

TROOP_PATTERN_NAMES: Tuple[str, ...] = (
    "sweep_ltr",
    "sweep_rtl",
    "funnel_first",
    "center_out",
    "split_wave",
    "pincer_in",
    "left_heavy",
    "right_heavy",
    "triple_clusters",
    "zigzag_sweep",
)

DEFAULT_HERO_SLOTS: Tuple[str, ...] = (
    "slot_3_hero_1",
    "slot_4_hero_2",
    "slot_5_hero_3",
    "slot_6_hero_4",
)

HERO_SHORT_LABELS: Dict[str, str] = {
    "slot_3_hero_1": "MP",
    "slot_4_hero_2": "W",
    "slot_5_hero_3": "K",
    "slot_6_hero_4": "Q",
}

SIEGE_TIMING_MODES: Tuple[str, ...] = ("before_heroes", "mid_heroes")
SPELL_DIRECTIONS: Tuple[str, ...] = ("LTR", "RTL")


@dataclass
class TroopWave:
    """Tek bir birlik bırakım dalgası ve ardından uygulanacak ek bekleme süresi (sn)."""

    points: List[Tuple[int, int]]
    pause_after_sec: float = 0.0


@dataclass
class AttackPlan:
    """Tek bir savaş için seçilen tüm anti-ban saldırı kombinasyonu."""

    pattern: str = "sweep_ltr"
    hero_slots: List[str] = field(default_factory=lambda: list(DEFAULT_HERO_SLOTS))
    spell_direction: str = "LTR"
    siege_timing: str = "before_heroes"
    siege_insert_index: int = 0
    randomized: bool = False

    def format_log_line(self, lang: str = "tr") -> str:
        """Seçilen saldırı kombinasyonunu aktif dilde tek satırlık özet log olarak biçimlendirir."""
        from i18n import tr

        hero_tags = [HERO_SHORT_LABELS.get(s, s) for s in self.hero_slots]
        mode_tag = "" if self.randomized else tr(lang, "pattern_mode_fixed")
        return tr(
            lang,
            "pattern_log_line",
            mode_tag=mode_tag,
            pattern=self.pattern,
            spell_dir=self.spell_direction,
            siege=self.siege_timing,
            heroes=", ".join(hero_tags),
        )


def clamp_playfield_point(
    x: int,
    y: int,
    bounds: Tuple[int, int, int, int] = ATTACK_SAFE_PLAYFIELD_BOUNDS,
    margin_px: int = 6,
) -> Tuple[int, int]:
    """
    Birlik/kahraman/kuşatma/büyü koordinatını ekranın güvenli oyun alanı içinde tutar
    (üst HUD, sol ganimet şeridi ve alt slot çubuğuna taşmayı engeller).
    `margin_px` payı, alt katmandaki küçük dokunma sapması sonrası dahi sınır içinde kalmayı garantiler.
    """
    x_min, y_min, x_max, y_max = bounds
    pad = max(0, int(margin_px))
    lo_x = x_min + pad
    hi_x = max(lo_x, x_max - pad)
    lo_y = y_min + pad
    hi_y = max(lo_y, y_max - pad)
    return max(lo_x, min(hi_x, int(round(x)))), max(lo_y, min(hi_y, int(round(y))))


def apply_playfield_jitter(
    point: Tuple[int, int],
    *,
    enabled: bool = True,
    min_px: int = ATTACK_MICRO_JITTER_MIN_PX,
    max_px: int = ATTACK_MICRO_JITTER_MAX_PX,
    bounds: Tuple[int, int, int, int] = ATTACK_SAFE_PLAYFIELD_BOUNDS,
    margin_px: int = 6,
    rng: Optional[random.Random] = None,
) -> Tuple[int, int]:
    """
    Verilen oyun alanı noktasına ±[min_px..max_px] aralığında (varsayılan ±6–12 px)
    rastgele mikro-sapma ekler ve güvenli oyun alanı sınırlarına sabitler (`clamp`).
    """
    px, py = int(point[0]), int(point[1])
    if not enabled or max_px <= 0:
        return clamp_playfield_point(px, py, bounds=bounds, margin_px=margin_px)

    r = rng or random
    lo = max(0, int(min_px))
    hi = max(lo, int(max_px))

    mag_x = r.randint(lo, hi)
    mag_y = r.randint(lo, hi)
    dx = mag_x if r.random() < 0.5 else -mag_x
    dy = mag_y if r.random() < 0.5 else -mag_y
    return clamp_playfield_point(px + dx, py + dy, bounds=bounds, margin_px=margin_px)


def apply_siege_jitter(
    point: Tuple[int, int],
    *,
    enabled: bool = True,
    bounds: Tuple[int, int, int, int] = ATTACK_SAFE_PLAYFIELD_BOUNDS,
    margin_px: int = 6,
    rng: Optional[random.Random] = None,
) -> Tuple[int, int]:
    """
    Kuşatma Makinesi (`SIEGE_DEPLOY_POINT`) için kırmızı yasak bölgeye asla taşmayacak
    dar ve güvenli ±4–6 px mikro-sapma uygular.
    """
    return apply_playfield_jitter(
        point,
        enabled=enabled,
        min_px=SIEGE_MICRO_JITTER_MIN_PX,
        max_px=SIEGE_MICRO_JITTER_MAX_PX,
        bounds=bounds,
        margin_px=margin_px,
        rng=rng,
    )


def _resample_polyline(pts: Sequence[Tuple[int, int]], count: int) -> List[Tuple[int, int]]:
    """
    Verilen kalibre edilmiş nokta dizisi boyunca tam `count` adet eşit aralıklı nokta üretir.
    Tüm noktalar mevcut güvenli hattın tam üzerinde kalır (dışarı taşmaz).
    """
    k = max(0, int(count))
    m = len(pts)
    if k == 0 or m == 0:
        return []
    if k == 1:
        return [pts[m // 2]]
    if m == 1:
        return [pts[0]] * k

    out: List[Tuple[int, int]] = []
    max_idx = float(m - 1)
    for i in range(k):
        pos = max_idx * (i / float(k - 1))
        lo = int(pos)
        hi = min(m - 1, lo + 1)
        frac = pos - lo
        x = int(round(pts[lo][0] + (pts[hi][0] - pts[lo][0]) * frac))
        y = int(round(pts[lo][1] + (pts[hi][1] - pts[lo][1]) * frac))
        out.append((x, y))
    return out


def _resample_polyline_center_biased(
    pts: Sequence[Tuple[int, int]],
    count: int,
    *,
    strength: float = SWEEP_CENTER_BIAS_STRENGTH,
    edge_inset: float = SWEEP_EDGE_INSET_RATIO,
) -> List[Tuple[int, int]]:
    """
    Kalibre edilmiş güvenli hat boyunca noktaları merkez bölgesine (%20–%80 aralığına)
    hafif daha yoğunlaştırarak örnekler; kenarlara tek tek dağılıp Hava Savunmalarına
    yem olmayı azaltırken tüm noktaları orijinal hattın tam üzerinde tutar.
    """
    k = max(0, int(count))
    m = len(pts)
    if k == 0 or m == 0:
        return []
    if k == 1:
        return [pts[m // 2]]
    if m == 1:
        return [pts[0]] * k

    beta = max(0.0, min(0.65, float(strength)))
    inset = max(0.0, min(0.15, float(edge_inset)))
    span = 1.0 - 2.0 * inset
    max_idx = float(m - 1)
    out: List[Tuple[int, int]] = []
    for i in range(k):
        u = i / float(k - 1)
        s = 2.0 * u - 1.0  # [-1, +1]
        # Monotonik kübik eğri: merkezde (s≈0) daha yoğun, uçlarda (s≈±1) hafif daha seyrek
        s_biased = (1.0 - beta) * s + beta * (s ** 3)
        t = inset + span * (0.5 + 0.5 * s_biased)
        t = max(0.0, min(1.0, t))
        pos = max_idx * t
        lo = int(pos)
        hi = min(m - 1, lo + 1)
        frac = pos - lo
        x = int(round(pts[lo][0] + (pts[hi][0] - pts[lo][0]) * frac))
        y = int(round(pts[lo][1] + (pts[hi][1] - pts[lo][1]) * frac))
        out.append((x, y))
    return out


def build_event_troop_waves(
    ordered_pts: Sequence[Tuple[int, int]],
    pattern: str = "sweep_ltr",
    *,
    count: int = 30,
    wave_size: int = 15,
    apply_jitter: bool = True,
    rng: Optional[random.Random] = None,
) -> List[TroopWave]:
    """
    Etkinlik askeri (Buz Yetisi x30) için mevcut 10 anti-ban saldırı pattern'ının tamamını
    kalibre edilmiş NW+NE hattı üzerinde tam `count` (30) nokta ile dalgalar halinde üretir:
    - Dalgalı pattern'larda (`funnel_first`, `split_wave`, `triple_clusters`, `zigzag_sweep`)
      ara nefesler 30 Yeti temposunu ~2.5–3.5 sn bandında tutacak şekilde `0.18–0.35 sn` yapılır.
    - Tüm noktalar ±6–12 px mikro-sapma ve `(420, 140, 2020, 740)` sınırına sabitlenir.
    """
    n = max(1, int(count))
    r = rng or random
    base_30 = _resample_polyline(ordered_pts, n)
    waves = build_troop_pattern_waves(
        base_30,
        pattern=pattern,
        wave_size=max(2, int(wave_size)),
        apply_jitter=apply_jitter,
        rng=r,
    )
    # 30 Buz Yetisi için akıcı kısa dalga nefesleri (0.18–0.35 sn)
    tuned: List[TroopWave] = []
    for idx, w in enumerate(waves):
        pause = (
            round(r.uniform(0.18, 0.35), 2)
            if (w.pause_after_sec > 0.0 and idx < len(waves) - 1)
            else 0.0
        )
        tuned.append(TroopWave(points=list(w.points), pause_after_sec=pause))
    return tuned


def build_event_troop_points(
    ordered_pts: Sequence[Tuple[int, int]],
    count: int = 30,
    *,
    pattern: str = "sweep_ltr",
    reverse: bool = False,
    apply_jitter: bool = True,
    rng: Optional[random.Random] = None,
) -> List[Tuple[int, int]]:
    """
    Etkinlik askeri (Buz Yetisi x30) için seçilen 10 pattern'dan birine göre tam `count` (30)
    noktalı ön cephe koordinat listesi döndürür (`±6–12 px` jitter + `(420, 140, 2020, 740)` clamp).
    """
    eff_pattern = "sweep_rtl" if (reverse and pattern == "sweep_ltr") else pattern
    waves = build_event_troop_waves(
        ordered_pts,
        pattern=eff_pattern,
        count=count,
        apply_jitter=apply_jitter,
        rng=rng,
    )
    return [pt for w in waves for pt in w.points]


def build_troop_pattern_waves(
    ordered_pts: Sequence[Tuple[int, int]],
    pattern: str,
    *,
    wave_size: int = TROOP_DEPLOY_WAVE_SIZE,
    apply_jitter: bool = True,
    rng: Optional[random.Random] = None,
) -> List[TroopWave]:
    """
    Kalibre edilmiş sol->sağ birlik noktalarını seçilen 10 ana pattern'dan birine göre
    dalgalara böler ve güvenli mikro-sapma uygular.
    Toplam bırakılacak birlik adedi her zaman `len(ordered_pts)` ile birebir aynıdır.
    """
    base = list(ordered_pts)
    n = len(base)
    if n == 0:
        return []

    r = rng or random
    w_size = max(2, int(wave_size))

    def _jit_list(pts: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
        return [
            apply_playfield_jitter(pt, enabled=apply_jitter, rng=r)
            for pt in pts
        ]

    def _chunk_waves(pts: Sequence[Tuple[int, int]]) -> List[TroopWave]:
        out: List[TroopWave] = []
        for i in range(0, len(pts), w_size):
            out.append(TroopWave(points=_jit_list(pts[i : i + w_size]), pause_after_sec=0.0))
        return out

    if pattern == "sweep_rtl":
        # Sağdan Sola Süpürme: merkez (%20–%80) ağırlıklı sıkı dağıtım
        focused = _resample_polyline_center_biased(base, n)
        return _chunk_waves(list(reversed(focused)))

    if pattern == "funnel_first":
        # Önce sol ve sağ köşelere 2'şer huni ejderhası bırak, 0.55–0.75 sn sıkı bekle,
        # ardından ana sürüyü merkez (%20–%80) yoğunlukla çekirdeğe sür
        flank_k = 2 if n >= 6 else 1
        left_flank = base[:flank_k]
        right_flank = list(reversed(base[n - flank_k :]))
        middle_raw = base[flank_k : n - flank_k]
        middle = (
            _resample_polyline_center_biased(
                middle_raw,
                len(middle_raw),
                strength=0.28,
                edge_inset=0.0,
            )
            if len(middle_raw) >= 4
            else list(middle_raw)
        )

        # Huni köşelerini rastgele sol-önce veya sağ-önce sırayla bırak
        funnel_pts = (left_flank + right_flank) if r.random() < 0.5 else (right_flank + left_flank)
        if r.random() < 0.5:
            middle = list(reversed(middle))

        waves: List[TroopWave] = [
            TroopWave(
                points=_jit_list(funnel_pts),
                pause_after_sec=round(r.uniform(FUNNEL_FIRST_PAUSE_MIN_SEC, FUNNEL_FIRST_PAUSE_MAX_SEC), 2)
                if middle
                else 0.0,
            )
        ]
        if middle:
            waves.extend(_chunk_waves(middle))
        return waves

    if pattern == "center_out":
        # Önce hattın merkezindeki noktalara yoğun bırakım, hemen ardından dış kanatlara doğru yayılım
        mid = (n - 1) / 2.0
        tie_flip = 1.0 if r.random() < 0.5 else -1.0
        center_sorted_indices = sorted(
            range(n),
            key=lambda idx: (abs(idx - mid), tie_flip * (idx - mid)),
        )
        ordered_center = [base[i] for i in center_sorted_indices]
        split_at = max(2, min(n, (n + 1) // 2))
        waves_co: List[TroopWave] = [
            TroopWave(points=_jit_list(ordered_center[:split_at]), pause_after_sec=0.0)
        ]
        if split_at < n:
            waves_co.append(
                TroopWave(points=_jit_list(ordered_center[split_at:]), pause_after_sec=0.0)
            )
        return waves_co

    if pattern == "split_wave":
        # İlk yarıyı hat boyunca bırak, 0.45–0.70 sn sıkı nefes ver, ikinci yarıyı kaydırılmış noktalardan sür
        first_half = base[0::2]
        second_half = base[1::2]
        if r.random() < 0.5:
            first_half = list(reversed(first_half))
            second_half = list(reversed(second_half))
        waves_sw: List[TroopWave] = [
            TroopWave(
                points=_jit_list(first_half),
                pause_after_sec=round(r.uniform(SPLIT_WAVE_PAUSE_MIN_SEC, SPLIT_WAVE_PAUSE_MAX_SEC), 2)
                if second_half
                else 0.0,
            )
        ]
        if second_half:
            waves_sw.append(TroopWave(points=_jit_list(second_half), pause_after_sec=0.0))
        return waves_sw

    if pattern == "pincer_in":
        # Kıskaç / Dıştan İçe: sol uçtan 1, sağ uçtan 1 dönüşümlü merkeze sıkıştırma (ek bekleme yok)
        pincer_pts: List[Tuple[int, int]] = []
        lo, hi = 0, n - 1
        start_left = r.random() < 0.5
        while lo <= hi:
            if lo == hi:
                pincer_pts.append(base[lo])
                break
            if start_left:
                pincer_pts.append(base[lo])
                pincer_pts.append(base[hi])
            else:
                pincer_pts.append(base[hi])
                pincer_pts.append(base[lo])
            lo += 1
            hi -= 1
        return _chunk_waves(pincer_pts)

    if pattern == "left_heavy":
        # Sol Ağırlıklı (58/42): aşırı yığılmayı önleyip her iki kanattaki depo/toplayıcıları kapsa
        if n <= 2:
            return _chunk_waves(base)
        mid_idx = max(1, (n + 1) // 2)
        left_cnt = max(1, min(n - 1, int(round(n * ASYM_HEAVY_WING_RATIO))))
        right_cnt = n - left_cnt
        left_pts = _resample_polyline(base[:mid_idx], left_cnt)
        right_pts = _resample_polyline(base[mid_idx:], right_cnt)
        return _chunk_waves(left_pts + right_pts)

    if pattern == "right_heavy":
        # Sağ Ağırlıklı (58/42): left_heavy'nin aynası — dengeli sağ ağırlık
        if n <= 2:
            return _chunk_waves(list(reversed(base)))
        mid_idx = max(1, (n + 1) // 2)
        right_cnt = max(1, min(n - 1, int(round(n * ASYM_HEAVY_WING_RATIO))))
        left_cnt = n - right_cnt
        right_pts = list(reversed(_resample_polyline(base[mid_idx:], right_cnt)))
        left_pts = list(reversed(_resample_polyline(base[:mid_idx], left_cnt)))
        return _chunk_waves(right_pts + left_pts)

    if pattern == "triple_clusters":
        # Üçlü Kümeler: geniş yaylı sol/sağ kanat + güçlü merkez kümesi, 0.25–0.40 sn sıkı parmak taşıma
        if n < 3:
            return _chunk_waves(base)
        flank = n // 3
        c_left = base[:flank]
        c_mid = base[flank : n - flank]
        c_right = base[n - flank :]
        # Kanatları temizleyip güçlü merkez kümesini çekirdeğe yönlendiren doğal sıralamalar
        order_choice = r.choice((0, 1, 2))
        if order_choice == 0:
            clusters = [c_left, list(reversed(c_right)), c_mid]
        elif order_choice == 1:
            clusters = [list(reversed(c_right)), c_left, list(reversed(c_mid))]
        else:
            clusters = [c_left, c_mid, c_right]
        waves_tc: List[TroopWave] = []
        for idx_c, cl in enumerate(clusters):
            if not cl:
                continue
            pause_sec = (
                round(r.uniform(TRIPLE_CLUSTERS_PAUSE_MIN_SEC, TRIPLE_CLUSTERS_PAUSE_MAX_SEC), 2)
                if idx_c < len(clusters) - 1
                else 0.0
            )
            waves_tc.append(TroopWave(points=_jit_list(cl), pause_after_sec=pause_sec))
        return waves_tc

    if pattern == "zigzag_sweep":
        # Çift Geçiş / Zig-Zag: ilk yarı soldan sağa (LTR), 0.35–0.55 sn sıkı nefes, ikinci yarı sağdan sola (RTL)
        first_ltr = base[0::2]
        second_rtl = list(reversed(base[1::2]))
        waves_zz: List[TroopWave] = [
            TroopWave(
                points=_jit_list(first_ltr),
                pause_after_sec=round(r.uniform(ZIGZAG_SWEEP_PAUSE_MIN_SEC, ZIGZAG_SWEEP_PAUSE_MAX_SEC), 2)
                if second_rtl
                else 0.0,
            )
        ]
        if second_rtl:
            waves_zz.append(TroopWave(points=_jit_list(second_rtl), pause_after_sec=0.0))
        return waves_zz

    # Varsayılan: sweep_ltr (Soldan Sağa Merkez-Yoğunlaştırılmış Süpürme)
    focused_ltr = _resample_polyline_center_biased(base, n)
    return _chunk_waves(focused_ltr)


class AttackPatternPlanner:
    """
    Her savaş başında performans ağırlıklı anti-ban saldırı kombinasyonunu üreten planlayıcı
    (10×24×2×2 = 960+ kombinasyon).
    - 10 pattern'ın tamamı aktif kalır; yüksek verimliler daha yüksek ağırlıkla seçilir.
    - Son 2 savaşta kullanılan ana pattern'ları (`deque(maxlen=2)`) hariç tutarak ardışık
      ve çok yakın tekrarı kesin olarak engeller.
    """

    def __init__(
        self,
        rng: Optional[random.Random] = None,
        memory_size: int = 2,
        pattern_weights: Optional[Dict[str, float]] = None,
    ) -> None:
        self._rng = rng or random.Random()
        self._memory_size = max(1, min(len(TROOP_PATTERN_NAMES) - 1, int(memory_size)))
        self._recent_patterns: Deque[str] = deque(maxlen=self._memory_size)
        self._recent_event_patterns: Deque[str] = deque(maxlen=self._memory_size)
        self._last_pattern: Optional[str] = None
        self._last_event_pattern: Optional[str] = None
        base_weights = dict(TROOP_PATTERN_WEIGHTS)
        if pattern_weights:
            base_weights.update({k: float(v) for k, v in pattern_weights.items()})
        self._pattern_weights: Dict[str, float] = base_weights

    def next_event_pattern(self, *, randomize: bool = True) -> str:
        """
        Etkinlik askeri (Buz Yetisi x30) için Ejderha'dan bağımsız, kendi `deque(maxlen=2)`
        tekrar engeline sahip 10 pattern'lık anti-ban seçimi üretir.
        `randomize=False` iken klasik `'sweep_ltr'` döndürür.
        """
        if not randomize:
            self._last_event_pattern = "sweep_ltr"
            self._recent_event_patterns.append("sweep_ltr")
            return "sweep_ltr"

        candidates = [p for p in TROOP_PATTERN_NAMES if p not in self._recent_event_patterns]
        if not candidates:
            candidates = list(TROOP_PATTERN_NAMES)
        weights = [max(0.05, float(self._pattern_weights.get(p, 1.0))) for p in candidates]
        chosen = self._rng.choices(candidates, weights=weights, k=1)[0]
        self._last_event_pattern = chosen
        self._recent_event_patterns.append(chosen)
        return chosen

    def next_plan(
        self,
        *,
        randomize: bool = True,
        hero_slots: Sequence[str] = DEFAULT_HERO_SLOTS,
    ) -> AttackPlan:
        """Yeni savaş için performans ağırlıklı `AttackPlan` üretir."""
        safe_heroes = [s for s in hero_slots if s != "slot_2_siege" and "siege" not in s.lower()]
        if not randomize:
            self._last_pattern = "sweep_ltr"
            self._recent_patterns.append("sweep_ltr")
            return AttackPlan(
                pattern="sweep_ltr",
                hero_slots=list(safe_heroes),
                spell_direction="LTR",
                siege_timing="before_heroes",
                siege_insert_index=0,
                randomized=False,
            )

        # Son 2 savaşta kullanılan ana pattern'ları hariç tutarak performans ağırlıklı seçim yap
        candidates = [p for p in TROOP_PATTERN_NAMES if p not in self._recent_patterns]
        if not candidates:
            candidates = list(TROOP_PATTERN_NAMES)
        weights = [max(0.05, float(self._pattern_weights.get(p, 1.0))) for p in candidates]
        chosen_pattern = self._rng.choices(candidates, weights=weights, k=1)[0]
        self._last_pattern = chosen_pattern
        self._recent_patterns.append(chosen_pattern)

        shuffled_heroes = list(safe_heroes)
        self._rng.shuffle(shuffled_heroes)

        spell_dir = self._rng.choice(SPELL_DIRECTIONS)
        siege_timing = self._rng.choice(SIEGE_TIMING_MODES)
        if siege_timing == "mid_heroes" and len(shuffled_heroes) >= 2:
            # Kahramanların arasına serpiştir (1. veya 2. kahramandan sonra)
            siege_idx = self._rng.randint(1, max(1, len(shuffled_heroes) - 1))
        else:
            siege_timing = "before_heroes"
            siege_idx = 0

        return AttackPlan(
            pattern=chosen_pattern,
            hero_slots=shuffled_heroes,
            spell_direction=spell_dir,
            siege_timing=siege_timing,
            siege_insert_index=siege_idx,
            randomized=True,
        )
