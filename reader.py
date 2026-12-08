#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Ganimet, Ana Köy Kaynakları, İnşaatçı Sayısı, Asker Slotu Durumu,
Duvar Yükseltme Butonları ve Ekran Durumu Okuyucu Modül (reader.py).
"""

import os
import sys

# Sanal ortam (.venv) otomatik geçiş desteği
_VENV_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "bin", "python")
if os.path.exists(_VENV_PY) and os.path.realpath(sys.executable) != os.path.realpath(_VENV_PY):
    os.execv(_VENV_PY, [_VENV_PY] + sys.argv)

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import cv2
import numpy as np
from PIL import Image

from config import (
    BUTTON_COORDS,
    CALIBRATION_DIR,
    CROP_BOXES,
    EVENT_TROOP_SLOT_1_BOX,
    EVENT_TROOP_SLOT_2_BOX,
    HOME_RESOURCE_MAX_DARK_ELIXIR,
    HOME_RESOURCE_MAX_GOLD_ELIXIR,
    HOME_RESOURCE_MIN_CONFIDENCE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SPEED_4X_TEMPLATE_THRESHOLD,
    TROOP_SLOTS,
    WALL_ONAYLA_TEMPLATE_THRESHOLD,
    WALL_ROW_TEMPLATE_THRESHOLD,
    WALL_UPGRADE_SCREENSHOTS_DIR,
    WALL_YUKSELT_TEMPLATE_THRESHOLD,
)

# ============================================================================
# KALİBRASYON GÖRSELLERİ GERÇEK DEĞERLERİ (GROUND TRUTH - DOĞRULAMA SETİ)
# ============================================================================
GROUND_TRUTH_ENEMY_LOOT: Dict[str, Tuple[int, int, int]] = {
    "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg": (1_058_134, 1_458_939, 4_394),
    "Screenshot_2026-11-19-05-24-42-628_com.supercell.clashofclans.jpg": (275_254, 120_999, 7_099),
    "Screenshot_2026-11-19-05-24-48-148_com.supercell.clashofclans.jpg": (185_019, 209_667, 5_044),
    "Screenshot_2026-11-19-05-24-53-579_com.supercell.clashofclans.jpg": (362_258, 307_524, 2_748),
    "Screenshot_2026-11-19-05-25-07-532_com.supercell.clashofclans.jpg": (872_893, 415_454, 6_218),
    "Screenshot_2026-11-19-05-25-12-331_com.supercell.clashofclans.jpg": (560_341, 1_462_607, 3_547),
    "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg": (769_703, 948_836, 8_442),
    "Screenshot_2026-11-19-05-25-45-968_com.supercell.clashofclans.jpg": (627_530, 948_836, 7_258),
    "Screenshot_2026-11-19-05-34-06-599_com.supercell.clashofclans.jpg": (375_634, 375_194, 4_450),
}

GROUND_TRUTH_OWN_RESOURCES: Dict[str, Tuple[int, int, int, bool]] = {
    "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg": (26_983_000, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-24-42-628_com.supercell.clashofclans.jpg": (26_981_300, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-24-48-148_com.supercell.clashofclans.jpg": (26_979_600, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-24-53-579_com.supercell.clashofclans.jpg": (26_977_900, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-25-07-532_com.supercell.clashofclans.jpg": (26_971_100, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-25-12-331_com.supercell.clashofclans.jpg": (26_969_400, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg": (27_000_000, 15_095_495, 210_880, False),
    "Screenshot_2026-11-19-05-25-45-968_com.supercell.clashofclans.jpg": (27_000_000, 15_095_495, 212_064, False),
    "Screenshot_2026-11-19-05-26-21-214_com.supercell.clashofclans.jpg": (27_000_000, 16_067_380, 221_920, False),
    "Screenshot_2026-11-19-05-26-26-148_com.supercell.clashofclans.jpg": (27_000_000, 16_067_380, 221_920, True),
    "Screenshot_2026-11-19-05-26-56-541_com.supercell.clashofclans.jpg": (27_000_000, 16_067_380, 221_920, True),
    "Screenshot_2026-11-19-05-27-17-223_com.supercell.clashofclans.jpg": (27_000_000, 16_067_380, 221_920, True),
    "Screenshot_2026-11-19-05-34-06-599_com.supercell.clashofclans.jpg": (19_099_392, 16_067_380, 222_300, False),
}

GROUND_TRUTH_STATES: Dict[str, str] = {
    "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-24-42-628_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-24-48-148_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-24-53-579_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-25-07-532_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-25-12-331_com.supercell.clashofclans.jpg": "SCOUT",
    "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg": "BATTLE_ACTIVE",
    "Screenshot_2026-11-19-05-25-45-968_com.supercell.clashofclans.jpg": "BATTLE_ACTIVE",
    "Screenshot_2026-11-19-05-26-09-494_com.supercell.clashofclans.jpg": "BATTLE_END",
    "Screenshot_2026-11-19-05-26-21-214_com.supercell.clashofclans.jpg": "HOME_VILLAGE",
    "Screenshot_2026-11-19-05-26-26-148_com.supercell.clashofclans.jpg": "BUILDER_MENU",
    "Screenshot_2026-11-19-05-26-56-541_com.supercell.clashofclans.jpg": "BUILDER_MENU",
    "Screenshot_2026-11-19-05-27-17-223_com.supercell.clashofclans.jpg": "BUILDER_MENU_WALL_SELECTED",
    "Screenshot_2026-11-19-05-27-35-301_com.supercell.clashofclans.jpg": "WALL_CONFIRM_MODAL",
    "Screenshot_2026-11-19-05-33-54-854_com.supercell.clashofclans.jpg": "ATTACK_MENU",
    "Screenshot_2026-11-19-05-33-58-628_com.supercell.clashofclans.jpg": "ARMY_MODAL",
    "Screenshot_2026-11-19-05-34-02-930_com.supercell.clashofclans.jpg": "SEARCHING",
    "Screenshot_2026-11-19-05-34-06-599_com.supercell.clashofclans.jpg": "SCOUT",
}


class GameReader:
    """
    Clash of Clans ekran görüntülerinden ganimet, kaynak, inşaatçı durumu,
    asker slotu doluluk durumu, inşaatçı menüsündeki 'Duvar' satırları,
    dinamik 'Yükselt' (Altın/İksir) / 'Onayla' butonları ve ekran durumunu okuyan sınıf.
    """

    def __init__(
        self,
        calibration_dir: Path = CALIBRATION_DIR,
        wall_upgrade_dir: Path = WALL_UPGRADE_SCREENSHOTS_DIR,
    ) -> None:
        self.calibration_dir = Path(calibration_dir)
        self.wall_upgrade_dir = Path(wall_upgrade_dir)
        self.digit_templates: Dict[str, List[Tuple[np.ndarray, float]]] = {
            str(d): [] for d in range(10)
        }
        self.landmarks: Dict[str, Tuple[np.ndarray, Tuple[int, int, int, int]]] = {}
        self.duvar_gray_template: Optional[np.ndarray] = None
        self.yukselt_hammer_template: Optional[np.ndarray] = None
        self.gold_coin_badge_template: Optional[np.ndarray] = None
        self.elixir_drop_badge_template: Optional[np.ndarray] = None
        self.onayla_header_template: Optional[np.ndarray] = None
        self.wall_banner_duvar_mask: Optional[np.ndarray] = None
        self.wall_select_row_icon_template: Optional[np.ndarray] = None
        self.wall_modal_duvar_mask: Optional[np.ndarray] = None
        self.wall_modal_yok_template: Optional[np.ndarray] = None
        self.speed_1x_template: Optional[np.ndarray] = None
        self.speed_4x_template: Optional[np.ndarray] = None
        self.last_wall_row_best_score: float = 0.0
        self.last_yukselt_best_score: float = 0.0
        self.last_onayla_best_score: float = 0.0
        self.last_speed_btn_score: float = 0.0
        self.last_state_scores: Dict[str, float] = {}
        self.last_state_best: Tuple[str, float] = ("NONE", 0.0)
        self.last_enemy_loot_debug: Dict[str, Any] = {}
        self.last_home_resources_debug: Dict[str, Any] = {}
        self.last_disconnect_info: Dict[str, Any] = {}
        self.last_star_bonus_info: Dict[str, Any] = {}
        self.last_star_chest_info: Dict[str, Any] = {}
        self._build_templates_from_calibration()

    @staticmethod
    def to_rgb_array(image: Union[np.ndarray, Image.Image, str, Path]) -> np.ndarray:
        """Girdiyi (1080, 2400, 3) boyutunda yatay RGB numpy dizisine dönüştürür."""
        if isinstance(image, (str, Path)):
            pil_im = Image.open(image).convert("RGB")
            arr = np.array(pil_im)
        elif isinstance(image, Image.Image):
            arr = np.array(image.convert("RGB"))
        elif isinstance(image, np.ndarray):
            arr = image
            if arr.ndim == 3 and arr.shape[2] == 4:
                arr = arr[:, :, :3]
        else:
            raise TypeError(f"Desteklenmeyen görüntü tipi: {type(image)}")

        h, w = arr.shape[:2]
        if h > w:
            arr = cv2.rotate(arr, cv2.ROTATE_90_COUNTERCLOCKWISE)
            h, w = arr.shape[:2]

        if (w, h) != (SCREEN_WIDTH, SCREEN_HEIGHT):
            arr = cv2.resize(arr, (SCREEN_WIDTH, SCREEN_HEIGHT), interpolation=cv2.INTER_AREA)

        return arr

    @staticmethod
    def crop_region(img_rgb: np.ndarray, box_or_name: Union[str, Tuple[int, int, int, int]]) -> np.ndarray:
        """Belirtilen kırpma kutusunu (x, y, w, h) görüntüden kesip döndürür."""
        if isinstance(box_or_name, str):
            x, y, w, h = CROP_BOXES[box_or_name]
        else:
            x, y, w, h = box_or_name
        return img_rgb[y : y + h, x : x + w]

    @staticmethod
    def preprocess_text_mask(
        roi_rgb: np.ndarray,
        r_min: int = 195,
        g_min: int = 185,
        b_min: int = 150,
        dimmed: bool = False,
    ) -> np.ndarray:
        """
        Clash of Clans Supercell-Magic fontu ön işleme fonksiyonu:
        Parlak yazı iç piksellerini ve siyah kontur (drop-shadow) yakınlığını doğrular.
        """
        if dimmed:
            roi_rgb = np.clip(roi_rgb.astype(np.int32) * 2, 0, 255).astype(np.uint8)

        bright = (
            (roi_rgb[:, :, 0] >= r_min)
            & (roi_rgb[:, :, 1] >= g_min)
            & (roi_rgb[:, :, 2] >= b_min)
        ).astype(np.uint8) * 255

        dark = (
            (roi_rgb[:, :, 0] < 65)
            & (roi_rgb[:, :, 1] < 65)
            & (roi_rgb[:, :, 2] < 65)
        ).astype(np.uint8) * 255

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        near_dark = cv2.dilate(dark, kernel)
        return cv2.bitwise_and(bright, near_dark)

    @staticmethod
    def preprocess_text_mask_relaxed(roi_rgb: np.ndarray) -> np.ndarray:
        """
        Bulut dağılma sisi veya düşük kontrast anlarında siyah kontur (0,0,0) griye
        kaydığında (~70..125) rakamları kaybetmemek için yerel kontrast destekli yedek maske.
        """
        gray = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)
        bright = (
            (roi_rgb[:, :, 0] >= 172)
            & (roi_rgb[:, :, 1] >= 162)
            & (roi_rgb[:, :, 2] >= 130)
        ).astype(np.uint8) * 255

        # Yarı saydam beyaz bulut altında siyah gölge ~65..125 aralığına çıkar;
        # hem mutlak koyu hem de yerel minimuma göre yüksek kontrastı kabul et
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        local_min = cv2.erode(gray, kernel)
        has_local_shadow = (gray.astype(np.int16) - local_min.astype(np.int16)) >= 52
        relaxed_dark = (
            (roi_rgb[:, :, 0] < 125)
            & (roi_rgb[:, :, 1] < 125)
            & (roi_rgb[:, :, 2] < 125)
        ).astype(np.uint8) * 255
        near_relaxed_dark = cv2.dilate(relaxed_dark, kernel)
        contrast_ok = (has_local_shadow.astype(np.uint8) * 255)
        return cv2.bitwise_and(bright, cv2.bitwise_and(near_relaxed_dark, contrast_ok))

    @staticmethod
    def preprocess_enemy_loot_mask(
        roi_rgb: np.ndarray,
        dimmed: bool = False,
    ) -> np.ndarray:
        """
        Rakip ganimet ('Mevcut ganimet') için Beyaz VEYA Altın Sarısı (2x/3x Ganimet Yiyeceği)
        HSV birleşimli ön-işleme maskesi:
        - Standart beyaz/açık sarı/pembe rakamları mevcut keskin siyah kontur filtresiyle korur.
        - 2x/3x etkinlik modunda altın sarısı rakamları (H: 16..38, S: 70..210, V >= 182)
          genişletilmiş gölge halosuyla (gray < 120, 13x13 elips) yakalayarak ince '1' ve '8'
          orta çizgilerinin erimesini önler.
        """
        if dimmed:
            roi_rgb = np.clip(roi_rgb.astype(np.int32) * 2, 0, 255).astype(np.uint8)

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        white_m = (
            (roi_rgb[:, :, 0] >= 195)
            & (roi_rgb[:, :, 1] >= 185)
            & (roi_rgb[:, :, 2] >= 150)
        ).astype(np.uint8) * 255
        dark_strict = (
            (roi_rgb[:, :, 0] < 65)
            & (roi_rgb[:, :, 1] < 65)
            & (roi_rgb[:, :, 2] < 65)
        ).astype(np.uint8) * 255
        near_dark = cv2.dilate(dark_strict, kernel)
        white_out = cv2.bitwise_and(white_m, near_dark)

        hsv = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2HSV)
        sat_gold_px = int(
            (
                (hsv[:, :, 0] >= 18)
                & (hsv[:, :, 0] <= 36)
                & (hsv[:, :, 1] >= 85)
                & (hsv[:, :, 2] >= 195)
            ).sum()
        )
        if sat_gold_px >= 60:
            gold_m = (
                (hsv[:, :, 0] >= 16)
                & (hsv[:, :, 0] <= 38)
                & (hsv[:, :, 1] >= 70)
                & (hsv[:, :, 1] <= 210)
                & (hsv[:, :, 2] >= 182)
                & (roi_rgb[:, :, 0] >= 182)
                & (roi_rgb[:, :, 1] >= 172)
            ).astype(np.uint8) * 255
            gray = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)
            k_gold = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
            dark_gold = (gray < 120).astype(np.uint8) * 255
            near_dark_g = cv2.dilate(dark_gold, k_gold)
            gold_out = cv2.bitwise_and(gold_m, near_dark_g)
            return cv2.bitwise_or(white_out, gold_out)
        return white_out

    @staticmethod
    def preprocess_enemy_loot_mask_relaxed(roi_rgb: np.ndarray) -> np.ndarray:
        """Bulut sisi / düşük kontrast anlarında hem beyaz hem altın sarısı rakip ganimet yedek maskesi."""
        gray = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)
        hsv = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2HSV)
        white_m = (
            (roi_rgb[:, :, 0] >= 172)
            & (roi_rgb[:, :, 1] >= 162)
            & (roi_rgb[:, :, 2] >= 130)
        )
        gold_m = (
            (hsv[:, :, 0] >= 15)
            & (hsv[:, :, 0] <= 38)
            & (hsv[:, :, 1] >= 60)
            & (hsv[:, :, 2] >= 170)
        )
        bright = (white_m | gold_m).astype(np.uint8) * 255

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        local_min = cv2.erode(gray, kernel)
        has_local_shadow = (gray.astype(np.int16) - local_min.astype(np.int16)) >= 52
        relaxed_dark = (
            (roi_rgb[:, :, 0] < 125)
            & (roi_rgb[:, :, 1] < 125)
            & (roi_rgb[:, :, 2] < 125)
        ).astype(np.uint8) * 255
        near_relaxed_dark = cv2.dilate(relaxed_dark, kernel)
        contrast_ok = has_local_shadow.astype(np.uint8) * 255
        return cv2.bitwise_and(bright, cv2.bitwise_and(near_relaxed_dark, contrast_ok))

    @staticmethod
    def _trim_trailing_multiplier_badge(
        boxes: List[Tuple[int, int, int, int]],
        max_inter_digit_gap: int = 16,
    ) -> List[Tuple[int, int, int, int]]:
        """
        2x/3x ganimet rozetindeki yemek ikonu veya 'x2'/'x3' rakamının ganimet sayısının
        sonuna eklenmesini önler. Binlik ayırıcı boşluğu en fazla ~14px olduğundan,
        >=2 rakamdan sonra >`max_inter_digit_gap` (16px) yatay boşluk oluştuğunda sağdaki
        rozet parçasını temizce keser.
        """
        if len(boxes) < 2:
            return boxes
        trimmed = [boxes[0]]
        for box in boxes[1:]:
            prev = trimmed[-1]
            gap = box[0] - (prev[0] + prev[2])
            if gap > max_inter_digit_gap and len(trimmed) >= 2:
                break
            trimmed.append(box)
        return trimmed

    @staticmethod
    def preprocess_home_resource_mask(
        roi_rgb: np.ndarray,
        *,
        relaxed_glow: bool = False,
    ) -> np.ndarray:
        """
        Ana köy üst kaynak barı (Altın/İksir/Kara İksir) için özel nötr-beyaz rakam maskesi:
        - Sarı Altın çubuğu ve pembe/mor İksir çubuğu parlamalarını renk doygunluğu
          (`chroma <= 68`) filtresiyle tamamen eler (fazladan rakam/hayalet '1' üretimini önler).
        - H.264 sıkıştırmasında siyah kontur hafif grileşse bile yerel kontrast
          (`gray - local_min >= 65` veya `gray < 105`) ile 7-8 haneli sayılarda
          basamak yutulmasını engeller.
        - `relaxed_glow=True` yalnızca birincil maskeler 0 döndürdüğünde kaynak toplama
          parlaması altındaki rakamları kurtarmak için yedek olarak kullanılır.
        """
        r = roi_rgb[:, :, 0].astype(np.int16)
        g = roi_rgb[:, :, 1].astype(np.int16)
        b = roi_rgb[:, :, 2].astype(np.int16)
        max_ch = np.maximum(np.maximum(r, g), b)
        min_ch = np.minimum(np.minimum(r, g), b)
        chroma = max_ch - min_ch
        gray = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)

        if relaxed_glow:
            neutral_white = (
                (gray >= 175)
                & (min_ch >= 145)
                & (chroma <= 92)
            ).astype(np.uint8) * 255
            dark_thresh = 115
            contrast_thresh = 55
        else:
            neutral_white = (
                (gray >= 186)
                & (min_ch >= 162)
                & (chroma <= 68)
            ).astype(np.uint8) * 255
            dark_thresh = 105
            contrast_thresh = 65

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        dark_outline = (gray < dark_thresh).astype(np.uint8) * 255
        near_dark = cv2.dilate(dark_outline, kernel)
        local_min = cv2.erode(gray, kernel)
        local_contrast = (
            (gray.astype(np.int16) - local_min.astype(np.int16)) >= contrast_thresh
        ).astype(np.uint8) * 255
        shadow_ok = cv2.bitwise_or(near_dark, local_contrast)
        return cv2.bitwise_and(neutral_white, shadow_ok)

    @staticmethod
    def _split_wide_digit_box(
        mask: np.ndarray,
        bx: int,
        by: int,
        bw: int,
        bh: int,
    ) -> List[Tuple[int, int, int, int]]:
        """
        Birbirine değip tek bileşende birleşmiş 2-3 rakamlık geniş kutuları (33..74px)
        dikey piksel projeksiyonundaki en dar vadi (minimum) noktasından böler.
        """
        n_parts = 3 if bw >= 53 else 2
        sub_mask = mask[by : by + bh, bx : bx + bw]
        col_proj = (sub_mask > 0).sum(axis=0)
        cuts: List[int] = [0]
        for p in range(1, n_parts):
            ideal = int(round(bw * p / float(n_parts)))
            lo = max(cuts[-1] + 5, ideal - max(4, bw // (n_parts * 3)))
            hi = min(bw - 5, ideal + max(4, bw // (n_parts * 3)))
            if hi > lo:
                valley_rel = int(np.argmin(col_proj[lo:hi]))
                cuts.append(lo + valley_rel)
            else:
                cuts.append(ideal)
        cuts.append(bw)

        parts: List[Tuple[int, int, int, int]] = []
        for idx in range(len(cuts) - 1):
            c0, c1 = cuts[idx], cuts[idx + 1]
            part_mask = sub_mask[:, c0:c1]
            ys, xs = np.where(part_mask > 0)
            if ys.size >= 20:
                px = bx + c0 + int(xs.min())
                py = by + int(ys.min())
                pw = int(xs.max() - xs.min()) + 1
                ph = int(ys.max() - ys.min()) + 1
                if pw >= 5 and ph >= 14:
                    parts.append((px, py, pw, ph))
        return parts

    @staticmethod
    def segment_digit_boxes(
        mask: np.ndarray,
        right_aligned: bool = False,
        min_h: int = 16,
        max_h: int = 36,
        max_w: int = 32,
        min_w: int = 5,
        max_top_y: int = 12,
    ) -> List[Tuple[int, int, int, int]]:
        """
        İkili maske içindeki rakam bileşenlerini (x, y, w, h) soldan sağa sıralar.
        - İnce '1' rakamları için `min_w=5` destekler.
        - Birbirine değen 2-3 rakamlık birleşik bileşenleri (33..74px) dikey projeksiyonla ayırır.
        - Satır medyan yüksekliği/hizasına uymayan arka plan parazitlerini eler.
        - Binlik ayırıcı boşluk/nokta/virgül aralıklarını (`gap <= 28`) güvenle köprüler.
        """
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        boxes: List[Tuple[int, int, int, int]] = []
        for i in range(1, num_labels):
            bx, by, bw, bh, area = stats[i]
            bx_i, by_i, bw_i, bh_i, area_i = int(bx), int(by), int(bw), int(bh), int(area)
            if not (min_h <= bh_i <= max_h and by_i <= max_top_y):
                continue
            if min_w <= bw_i <= max_w and area_i >= 24:
                boxes.append((bx_i, by_i, bw_i, bh_i))
            elif max_w < bw_i <= 74 and area_i >= 70:
                boxes.extend(GameReader._split_wide_digit_box(mask, bx_i, by_i, bw_i, bh_i))

        if len(boxes) >= 3:
            med_h = float(np.median([b[3] for b in boxes]))
            med_y = float(np.median([b[1] for b in boxes]))
            boxes = [
                b for b in boxes
                if b[3] >= med_h * 0.72 and abs(b[1] - med_y) <= 4.5
            ]
        else:
            med_h = float(np.median([b[3] for b in boxes])) if boxes else 22.0
            med_y = float(np.median([b[1] for b in boxes])) if boxes else 5.0

        boxes.sort(key=lambda b: (b[0], abs(b[1] - med_y)))
        if not boxes:
            return []

        def _box_alignment_cost(b: Tuple[int, int, int, int]) -> float:
            return abs(b[1] - med_y) * 2.0 + abs(b[3] - med_h)

        if right_aligned:
            filtered = [boxes[-1]]
            for b in reversed(boxes[:-1]):
                nxt = filtered[-1]
                gap = nxt[0] - (b[0] + b[2])
                if -3 <= gap <= 28:
                    filtered.append(b)
                elif gap < -3:
                    # Yatay çakışan arka plan bileşeni geldiğinde döngüyü kesme; satır hizasına daha uygun olanı tut
                    if _box_alignment_cost(b) < _box_alignment_cost(nxt):
                        filtered[-1] = b
                else:
                    break
            filtered.reverse()
            return filtered
        else:
            filtered = []
            for b in boxes:
                if not filtered:
                    if b[0] < 44:
                        filtered.append(b)
                else:
                    prev = filtered[-1]
                    gap = b[0] - (prev[0] + prev[2])
                    if -3 <= gap <= 28:
                        filtered.append(b)
                    elif gap < -3:
                        if _box_alignment_cost(b) < _box_alignment_cost(prev):
                            filtered[-1] = b
                    else:
                        break
            return filtered

    def _build_templates_from_calibration(self) -> None:
        """
        ./screenshots/calibration/ klasöründeki referans görsellerden:
        1) 0-9 rakam şablonlarını,
        2) Ekran durumu referans şablonlarını,
        3) İnşaatçı menüsü 'Duvar' gri tonlamalı şablonunu,
        4) Duvar seçildiğinde açılan 'Yükselt' (çekiç + yazı) şablonunu çıkarır.
        """
        if not self.calibration_dir.exists():
            return

        # 1. Rakam şablonları (0-9)
        train_files = [
            "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg",
            "Screenshot_2026-11-19-05-24-42-628_com.supercell.clashofclans.jpg",
            "Screenshot_2026-11-19-05-24-48-148_com.supercell.clashofclans.jpg",
            "Screenshot_2026-11-19-05-25-07-532_com.supercell.clashofclans.jpg",
        ]
        for fname in train_files:
            fpath = self.calibration_dir / fname
            if not fpath.exists() or fname not in GROUND_TRUTH_ENEMY_LOOT:
                continue
            im = self.to_rgb_array(fpath)
            g, e, d = GROUND_TRUTH_ENEMY_LOOT[fname]
            for val, box_name in [
                (g, "enemy_gold"),
                (e, "enemy_elixir"),
                (d, "enemy_dark_elixir"),
            ]:
                roi = self.crop_region(im, box_name)
                mask = self.preprocess_text_mask(roi)
                boxes = self.segment_digit_boxes(mask, right_aligned=False)
                val_str = str(val)
                if len(boxes) == len(val_str):
                    for ch, (bx, by, bw, bh) in zip(val_str, boxes):
                        if len(self.digit_templates[ch]) < 5:
                            crop = mask[by : by + bh, bx : bx + bw]
                            norm = cv2.resize(crop, (16, 22), interpolation=cv2.INTER_AREA)
                            aspect = bw / float(bh)
                            self.digit_templates[ch].append((norm, aspect))

        # 2. Ekran durumu (Landmark) şablonları
        landmark_specs = [
            ("SCOUT_ILERI", "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg", CROP_BOXES["btn_next"]),
            ("SCOUT_ILERI_ICON", "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg", CROP_BOXES["btn_next_icon"]),
            ("SCOUT_SAVASI_BITIR", "Screenshot_2026-11-19-05-24-38-549_com.supercell.clashofclans.jpg", CROP_BOXES["btn_end_battle"]),
            ("BATTLE_TESLIM_OL", "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg", CROP_BOXES["btn_end_battle"]),
            ("BATTLE_END_EVEDON", "Screenshot_2026-11-19-05-26-09-494_com.supercell.clashofclans.jpg", CROP_BOXES["btn_return_home"]),
            ("HOME_SAVAS", "Screenshot_2026-11-19-05-26-21-214_com.supercell.clashofclans.jpg", CROP_BOXES["btn_home_attack"]),
            ("HOME_SAVAS_LABEL", "Screenshot_2026-11-19-05-26-21-214_com.supercell.clashofclans.jpg", CROP_BOXES["btn_home_attack_label"]),
            ("HOME_INSA_ET", "Screenshot_2026-11-19-05-26-21-214_com.supercell.clashofclans.jpg", CROP_BOXES["btn_home_build"]),
            ("BM_HEADER", "Screenshot_2026-11-19-05-26-26-148_com.supercell.clashofclans.jpg", CROP_BOXES["bmenu_header"]),
            ("WALL_YUKSELT", "Screenshot_2026-11-19-05-27-17-223_com.supercell.clashofclans.jpg", CROP_BOXES["wall_btn_upgrade_gold"]),
            ("WALL_ONAYLA", "Screenshot_2026-11-19-05-27-35-301_com.supercell.clashofclans.jpg", CROP_BOXES["wall_modal_confirm"]),
            ("ATTACK_ESLESME", "Screenshot_2026-11-19-05-33-54-854_com.supercell.clashofclans.jpg", CROP_BOXES["attack_menu_find"]),
            ("ARMY_SALDIR", "Screenshot_2026-11-19-05-33-58-628_com.supercell.clashofclans.jpg", CROP_BOXES["army_modal_attack"]),
        ]
        for key, fname, box in landmark_specs:
            fpath = self.calibration_dir / fname
            if fpath.exists():
                im = self.to_rgb_array(fpath)
                self.landmarks[key] = (self.crop_region(im, box), box)

        # 3. ./screenshots/wall_upgrade/ görsellerinden Duvar satırı, Altın/İksir Yükselt ve Onayla şablonları
        wu_sel_path = self.wall_upgrade_dir / "Screenshot_2026-11-19-08-12-38-970_com.supercell.clashofclans.jpg"
        wu_mod_path = self.wall_upgrade_dir / "Screenshot_2026-11-19-08-12-42-301_com.supercell.clashofclans.jpg"

        if wu_sel_path.exists():
            im_wu_sel = self.to_rgb_array(wu_sel_path)
            # "Duvar" satır başlığı şablonu (24x91)
            self.duvar_gray_template = cv2.cvtColor(
                im_wu_sel[303:327, 1783:1874], cv2.COLOR_RGB2GRAY
            )
            # Fiyat metninden bağımsız Çekiç + "Yükselt" iç şablonu (120x120)
            self.yukselt_hammer_template = cv2.cvtColor(
                im_wu_sel[808:928, 878:998], cv2.COLOR_RGB2GRAY
            )
            # Buton sağ üst köşesindeki Altın sikkesi ve İksir damlası ikon şablonları (30x30 RGB)
            self.gold_coin_badge_template = im_wu_sel[774:804, 988:1018].copy()
            self.elixir_drop_badge_template = im_wu_sel[774:804, 1197:1227].copy()
            # Kesin Duvar doğrulaması için arka plandan bağımsız "DUVAR" alt banner maskesi & "Sıra Seç" ok ikonu
            self.wall_banner_duvar_mask = self.preprocess_text_mask(im_wu_sel[693:739, 600:768])
            self.wall_select_row_icon_template = cv2.cvtColor(
                im_wu_sel[798:882, 460:574], cv2.COLOR_RGB2GRAY
            )
        else:
            bm_wall_path = self.calibration_dir / "Screenshot_2026-11-19-05-26-56-541_com.supercell.clashofclans.jpg"
            if bm_wall_path.exists():
                im_bm = self.to_rgb_array(bm_wall_path)
                self.duvar_gray_template = cv2.cvtColor(
                    im_bm[473:497, 1783:1874], cv2.COLOR_RGB2GRAY
                )
            wall_sel_path = self.calibration_dir / "Screenshot_2026-11-19-05-27-17-223_com.supercell.clashofclans.jpg"
            if wall_sel_path.exists():
                im_ws = self.to_rgb_array(wall_sel_path)
                self.yukselt_hammer_template = cv2.cvtColor(
                    im_ws[905:1025, 565:685], cv2.COLOR_RGB2GRAY
                )
                self.gold_coin_badge_template = im_ws[871:901, 675:705].copy()
                self.elixir_drop_badge_template = im_ws[871:901, 885:915].copy()
                self.wall_banner_duvar_mask = self.preprocess_text_mask(im_ws[596:642, 600:768])
                self.wall_select_row_icon_template = cv2.cvtColor(
                    im_ws[702:786, 780:894], cv2.COLOR_RGB2GRAY
                )

        # 4. Onay penceresi ("Duvar ... seviyeye yükseltilsin mi?") "Onayla", "DUVAR" başlığı ve "Yok" süre şablonları
        if wu_mod_path.exists():
            im_wu_mod = self.to_rgb_array(wu_mod_path)
            self.onayla_header_template = cv2.cvtColor(
                im_wu_mod[880:922, 1500:1660], cv2.COLOR_RGB2GRAY
            )
            self.wall_modal_duvar_mask = self.preprocess_text_mask(im_wu_mod[51:93, 765:924])
            self.wall_modal_yok_template = cv2.cvtColor(
                im_wu_mod[936:986, 1815:1915], cv2.COLOR_RGB2GRAY
            )
        else:
            cal_mod_path = self.calibration_dir / "Screenshot_2026-11-19-05-27-35-301_com.supercell.clashofclans.jpg"
            if cal_mod_path.exists():
                im_cm = self.to_rgb_array(cal_mod_path)
                self.onayla_header_template = cv2.cvtColor(
                    im_cm[880:922, 1500:1660], cv2.COLOR_RGB2GRAY
                )
                self.wall_modal_duvar_mask = self.preprocess_text_mask(im_cm[51:93, 765:924])
                self.wall_modal_yok_template = cv2.cvtColor(
                    im_cm[936:986, 1815:1915], cv2.COLOR_RGB2GRAY
                )

        # 5. Savaş son 1 dakika hız butonu şablonları (1x tıklanabilir yeşil buton ve 4x aktif görünüm)
        speed_1x_path = self.calibration_dir / "Screenshot_2026-11-19-05-25-41-289_com.supercell.clashofclans.jpg"
        speed_4x_path = self.calibration_dir / "Screenshot_2026-11-19-05-25-45-968_com.supercell.clashofclans.jpg"
        if speed_1x_path.exists():
            im_s1 = self.to_rgb_array(speed_1x_path)
            self.speed_1x_template = self.crop_region(im_s1, "btn_speed").copy()
        if speed_4x_path.exists():
            im_s4 = self.to_rgb_array(speed_4x_path)
            self.speed_4x_template = self.crop_region(im_s4, "btn_speed").copy()

    def classify_digit_with_score(
        self, digit_mask: np.ndarray, bw: int, bh: int
    ) -> Tuple[str, float]:
        """Tek bir rakam maskesini (0-9) sınıflandırır ve (rakam, güven_skoru) döndürür."""
        aspect = bw / float(max(1, bh))
        if aspect < 0.56:
            fill_ratio = float((digit_mask > 0).sum()) / float(max(1, bw * bh))
            # Gerçek '1' dikey dolgunluk taşır; çok seyrek çizgiler parazit olarak düşük skor alır
            if fill_ratio < 0.30:
                return "1", round(fill_ratio, 3)
            # Kalibrasyondaki '1' şablonlarıyla da doğrulama skoru hesapla
            one_tmpls = self.digit_templates.get("1", [])
            if one_tmpls:
                norm = cv2.resize(digit_mask, (16, 22), interpolation=cv2.INTER_AREA).astype(np.float32)
                best_one = max(
                    float(cv2.matchTemplate(norm, t_img.astype(np.float32), cv2.TM_CCOEFF_NORMED)[0, 0])
                    for t_img, _ in one_tmpls
                )
                return "1", round(max(0.75, best_one), 3)
            return "1", 0.90

        norm = cv2.resize(digit_mask, (16, 22), interpolation=cv2.INTER_AREA).astype(np.float32)
        best_digit = "0"
        best_score = -1.0

        for d, tmpls in self.digit_templates.items():
            if d == "1":
                continue
            for t_img, t_aspect in tmpls:
                score = float(
                    cv2.matchTemplate(norm, t_img.astype(np.float32), cv2.TM_CCOEFF_NORMED)[0, 0]
                )
                score -= abs(aspect - t_aspect) * 0.25
                if score > best_score:
                    best_score = score
                    best_digit = d
        return best_digit, round(best_score, 3)

    def classify_digit(self, digit_mask: np.ndarray, bw: int, bh: int) -> str:
        """Tek bir rakam maskesini (0-9) şablon eşleştirme ve en/boy oranıyla sınıflandırır."""
        digit, _ = self.classify_digit_with_score(digit_mask, bw, bh)
        return digit

    def _decode_boxes_with_scores(
        self, mask: np.ndarray, boxes: List[Tuple[int, int, int, int]]
    ) -> Tuple[int, str, List[float]]:
        """Verilen rakam kutularını çözer ve belirgin arka plan parazitlerini (<0.35) eler."""
        if not boxes:
            return 0, "", []
        decoded: List[Tuple[str, float]] = []
        for bx, by, bw, bh in boxes:
            crop = mask[by : by + bh, bx : bx + bw]
            d, sc = self.classify_digit_with_score(crop, bw, bh)
            if sc >= 0.35:
                decoded.append((d, sc))

        if not decoded:
            return 0, "", []

        digits_str = "".join(d for d, _ in decoded)
        scores = [sc for _, sc in decoded]
        try:
            val = int(digits_str) if digits_str else 0
        except ValueError:
            val = 0
        return val, digits_str, scores

    def read_number_from_roi_detailed(
        self,
        roi_rgb: np.ndarray,
        right_aligned: bool = False,
        dimmed: bool = False,
        allow_relaxed_fallback: bool = True,
        include_gold_yellow: bool = False,
        max_inter_digit_gap: Optional[int] = None,
        max_top_y: int = 12,
    ) -> Dict[str, Any]:
        """
        Kırpılmış RGB görüntü bölgesindeki sayıyı güven skorlarıyla birlikte okur:
        1) Birincil keskin maskeyle (`preprocess_text_mask` veya `include_gold_yellow=True`
           iken beyaz+altın sarısı `preprocess_enemy_loot_mask`) rakamları çözer.
        2) `max_inter_digit_gap` verildiğinde sağdaki `x2`/`x3` rozetini ve yemek ikonunu
           yatay boşluk sınırından temizce kırpar.
        3) Sola yaslı rakip ganimet kutusunda ilk rakam olağandan sağda başlıyorsa
           (`first_x >= 18`) sol bölgeyi esnek kontrast maskesiyle tarayıp silik baştaki '1'i kurtarır.
        4) Birincil okuma 0, kısa (<4 hane) veya düşük güvenli (<0.68) ise bulut sisi /
           düşük kontrast yedek maskesini çalıştırıp daha yüksek kaliteli okumayı seçer.
        """
        if include_gold_yellow:
            strict_mask = self.preprocess_enemy_loot_mask(roi_rgb, dimmed=dimmed)
        else:
            strict_mask = self.preprocess_text_mask(roi_rgb, dimmed=dimmed)
        strict_boxes = self.segment_digit_boxes(
            strict_mask, right_aligned=right_aligned, max_top_y=max_top_y
        )
        if not right_aligned and max_inter_digit_gap is not None:
            strict_boxes = self._trim_trailing_multiplier_badge(
                strict_boxes, max_inter_digit_gap=max_inter_digit_gap
            )
        val, digits_str, scores = self._decode_boxes_with_scores(strict_mask, strict_boxes)
        used_fallback = False
        recovered_leading_one = False
        leading_gap_suspicious = False

        # Sol yaslı (enemy_loot) alanda ilk rakam x >= 18'den başlıyorsa silik bir başlangıç '1'ini kontrol et
        if not right_aligned and strict_boxes and strict_boxes[0][0] >= 18:
            first_x = strict_boxes[0][0]
            leading_gap_suspicious = True
            left_roi = roi_rgb[:, :first_x]
            if left_roi.shape[1] >= 8:
                left_rel = (
                    self.preprocess_enemy_loot_mask_relaxed(left_roi)
                    if include_gold_yellow
                    else self.preprocess_text_mask_relaxed(left_roi)
                )
                left_boxes = self.segment_digit_boxes(
                    left_rel,
                    right_aligned=False,
                    min_h=14,
                    max_h=36,
                    max_w=24,
                    min_w=4,
                    max_top_y=max_top_y,
                )
                if left_boxes:
                    lb = left_boxes[-1]
                    gap_to_first = first_x - (lb[0] + lb[2])
                    if 6 <= gap_to_first <= 22:
                        ld, lsc = self.classify_digit_with_score(
                            left_rel[lb[1] : lb[1] + lb[3], lb[0] : lb[0] + lb[2]], lb[2], lb[3]
                        )
                        if lsc >= 0.55:
                            digits_str = ld + digits_str
                            scores = [lsc] + scores
                            try:
                                val = int(digits_str)
                                recovered_leading_one = True
                            except ValueError:
                                pass

        min_sc = min(scores) if scores else 0.0
        avg_sc = (sum(scores) / float(len(scores))) if scores else 0.0

        # Bulut dağılması / düşük kontrast yedek okuması
        need_fallback = (
            allow_relaxed_fallback
            and not dimmed
            and (val == 0 or len(digits_str) < 4 or min_sc < 0.68 or leading_gap_suspicious)
        )
        if need_fallback:
            rel_mask = (
                self.preprocess_enemy_loot_mask_relaxed(roi_rgb)
                if include_gold_yellow
                else self.preprocess_text_mask_relaxed(roi_rgb)
            )
            rel_boxes = self.segment_digit_boxes(
                rel_mask, right_aligned=right_aligned, max_top_y=max_top_y
            )
            if not right_aligned and max_inter_digit_gap is not None:
                rel_boxes = self._trim_trailing_multiplier_badge(
                    rel_boxes, max_inter_digit_gap=max_inter_digit_gap
                )
            r_val, r_digits, r_scores = self._decode_boxes_with_scores(rel_mask, rel_boxes)
            r_min = min(r_scores) if r_scores else 0.0
            r_avg = (sum(r_scores) / float(len(r_scores))) if r_scores else 0.0
            # Yedek okuma daha fazla geçerli hane bulduysa (ör. düşen baştaki '1' kurtarıldıysa)
            # veya birincil boş/düşük güvenliyken yedek yüksek güvenliyse yedeği tercih et
            prefer_relaxed = False
            if r_val > 0 and r_min >= 0.55:
                if val == 0:
                    prefer_relaxed = True
                elif len(r_digits) > len(digits_str) and r_avg >= 0.65:
                    prefer_relaxed = True
                elif len(r_digits) == len(digits_str) and min_sc < 0.60 and r_min > min_sc + 0.08:
                    prefer_relaxed = True
            if prefer_relaxed:
                val, digits_str, scores = r_val, r_digits, r_scores
                min_sc, avg_sc = r_min, r_avg
                used_fallback = True

        uncertain = (
            val == 0
            or min_sc < 0.65
            or (used_fallback and min_sc < 0.72)
            or (leading_gap_suspicious and not recovered_leading_one)
        )
        return {
            "value": val,
            "digits": digits_str,
            "box_count": len(digits_str),
            "min_score": round(min_sc, 3),
            "avg_score": round(avg_sc, 3),
            "used_fallback": used_fallback,
            "recovered_leading_one": recovered_leading_one,
            "leading_gap_suspicious": leading_gap_suspicious,
            "uncertain": uncertain,
        }

    def read_number_from_roi(
        self,
        roi_rgb: np.ndarray,
        right_aligned: bool = False,
        dimmed: bool = False,
    ) -> int:
        """Kırpılmış RGB görüntü bölgesindeki sayıyı okuyup int olarak döndürür."""
        return int(
            self.read_number_from_roi_detailed(
                roi_rgb,
                right_aligned=right_aligned,
                dimmed=dimmed,
            )["value"]
        )

    def find_wall_upgrade_buttons(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        threshold: float = WALL_YUKSELT_TEMPLATE_THRESHOLD,
    ) -> Dict[str, Tuple[int, int, float, Tuple[int, int, int, int]]]:
        """
        Köyde bir duvar seçildiğinde ekranın alt kısmında açılan 'Yükselt' butonlarını
        (hem tek sıralı y=770..940 hem iki sıralı y=867..1037 düzende ve fiyattan bağımsız olarak)
        cv2.matchTemplate ile bulur.
        Her bulunan butonu sağ üstündeki kaynak ikonuna göre ('gold', 'elixir') şablonla
        sınıflandırır ve tam buton kutusu (bx, by, bw, bh) ile merkezini (cx, cy) döndürür:
        {
            'gold': (center_x, center_y, skor, (bx, by, bw, bh)),
            'elixir': (center_x, center_y, skor, (bx, by, bw, bh)),
        }
        """
        if self.yukselt_hammer_template is None:
            self.last_yukselt_best_score = 0.0
            return {}
        im = self.to_rgb_array(image)
        sx, sy, sw, sh = CROP_BOXES["wall_upgrade_search_bar"]
        search_area = cv2.cvtColor(im[sy : sy + sh, sx : sx + sw], cv2.COLOR_RGB2GRAY)
        res = cv2.matchTemplate(search_area, self.yukselt_hammer_template, cv2.TM_CCOEFF_NORMED)
        self.last_yukselt_best_score = float(res.max()) if res.size > 0 else 0.0

        ys, xs = np.where(res >= threshold)
        candidates: List[Tuple[float, int, int]] = []
        for dy, dx in zip(ys, xs):
            candidates.append((float(res[dy, dx]), sx + int(dx), sy + int(dy)))
        candidates.sort(reverse=True)

        peaks: List[Tuple[float, int, int]] = []
        for s, px, py in candidates:
            if all(abs(px - ox) > 90 or abs(py - oy) > 90 for _, ox, oy in peaks):
                peaks.append((s, px, py))
        peaks.sort(key=lambda item: item[1])  # soldan sağa sırala (Altın solda, İksir sağda)

        found: Dict[str, Tuple[int, int, float, Tuple[int, int, int, int]]] = {}
        for ps, px, py in peaks:
            # Şablon (120x120) butonun iç orta-alt kısmıdır; tam buton kutusu (170x170):
            bx = max(0, px - 25)
            by = max(0, py - 38)
            bw, bh = 170, 170
            bbox = (bx, by, bw, bh)
            cx = bx + bw // 2
            cy = by + bh // 2

            # Sağ üst köşedeki kaynak ikonunu (Altın sikkesi vs İksir damlası) şablon ve renk ile doğrula
            iy1 = max(0, py - 42)
            iy2 = min(SCREEN_HEIGHT, py + 4)
            ix1 = max(0, px + 98)
            ix2 = min(SCREEN_WIDTH, px + 148)
            icon_search = im[iy1:iy2, ix1:ix2]

            kind = "gold" if "gold" not in found else "elixir"
            if (
                self.gold_coin_badge_template is not None
                and self.elixir_drop_badge_template is not None
                and icon_search.shape[0] >= self.gold_coin_badge_template.shape[0]
                and icon_search.shape[1] >= self.gold_coin_badge_template.shape[1]
            ):
                g_sc = float(
                    cv2.matchTemplate(
                        icon_search, self.gold_coin_badge_template, cv2.TM_CCOEFF_NORMED
                    ).max()
                )
                e_sc = float(
                    cv2.matchTemplate(
                        icon_search, self.elixir_drop_badge_template, cv2.TM_CCOEFF_NORMED
                    ).max()
                )
                if g_sc >= e_sc and g_sc >= 0.55:
                    kind = "gold"
                elif e_sc > g_sc and e_sc >= 0.55:
                    kind = "elixir"
            elif icon_search.size > 0:
                g_m = float(icon_search[:, :, 1].mean())
                b_m = float(icon_search[:, :, 2].mean())
                if g_m > b_m + 15:
                    kind = "gold"
                elif b_m >= g_m - 5:
                    kind = "elixir"

            if kind in found and len(peaks) >= 2:
                kind = "elixir" if kind == "gold" else "gold"
            found[kind] = (cx, cy, round(ps, 3), bbox)

        return found

    def analyze_wall_upgrade_button_color(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        btn_bbox: Tuple[int, int, int, int],
    ) -> Dict[str, Any]:
        """
        Alt bardaki 'Yükselt' butonunun üstündeki maliyet yazısının piksel renk analizini yapar:
        - Kırmızı/mercan maliyet metni (`R >= 165` ve `R - max(G,B) >= 45` veya klasik kırmızı) -> yetersiz kaynak (`affordable=False`).
        - Beyaz veya Altın Bilet sarısı maliyet metni -> yeterli kaynak (`affordable=True`).
        """
        im = self.to_rgb_array(image)
        bx, by, bw, bh = btn_bbox
        py1 = max(0, by + 4)
        py2 = min(SCREEN_HEIGHT, by + 38)
        px1 = max(0, bx + 4)
        px2 = min(SCREEN_WIDTH, bx + max(82, bw - 36))
        if py2 <= py1 or px2 <= px1:
            return {"affordable": False, "color": "unknown", "red_px": 0, "white_px": 0}

        roi = im[py1:py2, px1:px2]
        r = roi[:, :, 0].astype(np.int16)
        g = roi[:, :, 1].astype(np.int16)
        b = roi[:, :, 2].astype(np.int16)
        max_gb = np.maximum(g, b)
        chroma = np.maximum(r, max_gb) - np.minimum(r, np.minimum(g, b))

        # Kırmızı / mercan yetersiz kaynak metni (CoC fontu + H.264 kenar yumuşatması dahil)
        red_mask = (
            ((r >= 165) & ((r - max_gb) >= 45))
            | ((r > 185) & (g < 145) & (b < 145))
        )
        # Beyaz (normal) veya sarı (Altın Bilet indirimi) karşılanabilir maliyet metni
        white_mask = (r >= 200) & (g >= 195) & (b >= 185) & (chroma <= 55)
        yellow_mask = (r >= 210) & (g >= 185) & (b <= 115) & ((g - b) >= 75)

        red_px = int(red_mask.sum())
        white_px = int((white_mask | yellow_mask).sum())

        is_red = red_px >= 28 and (red_px >= 50 or red_px >= int(white_px * 0.12))
        if is_red:
            return {"affordable": False, "color": "red", "red_px": red_px, "white_px": white_px}
        if white_px >= 30:
            return {"affordable": True, "color": "white", "red_px": red_px, "white_px": white_px}
        # Ne kırmızı ne beyaz okunabildiyse (geçiş/animasyon karesi) güvenli olarak belirsiz döndür
        return {"affordable": False, "color": "unknown", "red_px": red_px, "white_px": white_px}

    def is_wall_upgrade_button_affordable(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        btn_bbox: Tuple[int, int, int, int],
    ) -> bool:
        """
        Alt bardaki 'Yükselt' butonunun üst kısmındaki fiyat yazısının kırmızı (yetersiz kaynak)
        olup olmadığını kontrol eder. Beyaz/normal ise True, kırmızıysa False döner.
        """
        return bool(self.analyze_wall_upgrade_button_color(image, btn_bbox)["affordable"])

    def read_wall_confirm_cost(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        confirm_bbox: Tuple[int, int, int, int],
    ) -> int:
        """
        Duvar onay penceresindeki yeşil 'Onayla' butonu üzerinden duvar maliyetini okur
        (hem normal beyaz hem Altın Bilet sarı fiyat metnini destekler).
        """
        im = self.to_rgb_array(image)
        mbx, mby, mbw, mbh = confirm_bbox
        py1 = max(0, mby + 48)
        py2 = min(SCREEN_HEIGHT, mby + 106)
        px1 = max(0, mbx + 12)
        px2 = min(SCREEN_WIDTH, mbx + min(mbw - 60, 232))
        if py2 <= py1 or px2 <= px1:
            return 0

        roi = im[py1:py2, px1:px2]
        is_white = (roi[:, :, 0] >= 215) & (roi[:, :, 1] >= 215) & (roi[:, :, 2] >= 215)
        is_yellow = (roi[:, :, 0] >= 220) & (roi[:, :, 1] >= 195) & (roi[:, :, 2] <= 95)
        bright = (is_white | is_yellow).astype(np.uint8) * 255
        dark = (
            (roi[:, :, 0] < 65) & (roi[:, :, 1] < 65) & (roi[:, :, 2] < 65)
        ).astype(np.uint8) * 255
        near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        mask = cv2.bitwise_and(bright, near_dark)

        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        cands: List[Tuple[int, int, int, int]] = []
        for i in range(1, len(stats)):
            bx, by, bw, bh, area = stats[i]
            if 15 <= bh <= 36 and 6 <= bw <= 34 and area >= 40:
                cands.append((int(bx), int(by), int(bw), int(bh)))
        if not cands:
            return 0

        top_y = min(c[1] for c in cands)
        line = sorted([c for c in cands if abs(c[1] - top_y) <= 8], key=lambda b: b[0])
        if not line:
            return 0
        filtered = [line[-1]]
        for b in reversed(line[:-1]):
            gap = filtered[-1][0] - (b[0] + b[2])
            if -3 <= gap <= 28:
                filtered.append(b)
            else:
                break
        filtered.reverse()
        digits = [
            self.classify_digit(mask[y : y + h, x : x + w], w, h)
            for (x, y, w, h) in filtered
        ]
        try:
            raw_val = int("".join(digits))
        except ValueError:
            return 0
        # Onay modalında 100.000+ duvar maliyetleri temiz 50.000/100.000 katlarıdır; ufak OCR parazitini düzelt
        if raw_val >= 100_000 and (raw_val % 10_000) != 0:
            raw_val = int(round(raw_val / 100_000.0) * 100_000)
        return raw_val

    def detect_wall_confirm_resource(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        confirm_bbox: Tuple[int, int, int, int],
    ) -> Tuple[str, str]:
        """
        Onay penceresindeki 'Onayla' butonunun sağındaki kaynak simgesine (Altın sikkesi vs
        İksir damlası) bakarak harcanacak kaynağı döndürür: ('Altın', 'gold') | ('İksir', 'elixir').
        """
        im = self.to_rgb_array(image)
        bx, by, bw, bh = confirm_bbox
        iy1 = max(0, by + 45)
        iy2 = min(SCREEN_HEIGHT, by + min(bh - 10, 110))
        ix1 = max(0, bx + max(0, bw - 75))
        ix2 = min(SCREEN_WIDTH, bx + max(10, bw - 10))
        if iy2 <= iy1 or ix2 <= ix1:
            return ("Altın", "gold")
        icon = im[iy1:iy2, ix1:ix2]
        g_mean = float(icon[:, :, 1].mean())
        b_mean = float(icon[:, :, 2].mean())
        if (g_mean - b_mean) > 45.0:
            return ("Altın", "gold")
        return ("İksir", "elixir")

    def read_wall_row_cost_info(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        row_bbox: Tuple[int, int, int, int],
    ) -> Dict[str, Any]:
        """
        İnşaatçı menüsündeki tek bir 'Duvar' satır kartından (row_bbox):
        - Duvar yükseltme maliyetini (`cost`, örn. 5_000_000),
        - Fiyat metninin beyaz (karşılanabilir) mı kırmızı (yetersiz kaynak) mı olduğunu (`affordable`)
        okur.
        """
        im = self.to_rgb_array(image)
        bx, by, bw, bh = row_bbox
        py1 = max(0, by + 48)
        py2 = min(SCREEN_HEIGHT, by + 84)
        px1 = max(0, bx + 350)
        px2 = min(SCREEN_WIDTH, bx + 568)
        if py2 <= py1 or px2 <= px1:
            return {"cost": 0, "affordable": False, "white_px": 0, "red_px": 0}

        roi = im[py1:py2, px1:px2]
        white_px = int(
            ((roi[:, :, 0] > 205) & (roi[:, :, 1] > 200) & (roi[:, :, 2] > 180)).sum()
        )
        yellow_px = int(
            ((roi[:, :, 0] > 210) & (roi[:, :, 1] > 185) & (roi[:, :, 2] < 110)).sum()
        )
        bright_ok_px = white_px + yellow_px
        red_px = int(
            ((roi[:, :, 0] > 190) & (roi[:, :, 1] < 145) & (roi[:, :, 2] < 145)).sum()
        )
        affordable = bright_ok_px >= 200 and bright_ok_px > red_px * 2

        cost = 0
        if affordable:
            cost = self.read_number_from_roi(roi, right_aligned=True)
            if cost <= 0 and yellow_px >= 180:
                # Altın Bilet sarı fiyat metni için genişletilmiş maske ile tekrar oku
                is_y = (roi[:, :, 0] >= 210) & (roi[:, :, 1] >= 185) & (roi[:, :, 2] <= 115)
                dark = (
                    (roi[:, :, 0] < 70) & (roi[:, :, 1] < 70) & (roi[:, :, 2] < 70)
                ).astype(np.uint8) * 255
                near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
                mask_y = cv2.bitwise_and(is_y.astype(np.uint8) * 255, near_dark)
                boxes_y = self.segment_digit_boxes(mask_y, right_aligned=True)
                if boxes_y:
                    try:
                        cost = int(
                            "".join(
                                self.classify_digit(mask_y[y : y + h, x : x + w], w, h)
                                for (x, y, w, h) in boxes_y
                            )
                        )
                    except ValueError:
                        cost = 0
        elif red_px >= 200:
            # Kırmızı fiyat metninden de yaklaşık maliyeti okumayı dene (log/bütçe analizi için)
            bright_r = (
                (roi[:, :, 0] >= 180)
                & ((roi[:, :, 0].astype(np.int16) - roi[:, :, 1].astype(np.int16)) >= 45)
            ).astype(np.uint8) * 255
            dark = (
                (roi[:, :, 0] < 70) & (roi[:, :, 1] < 70) & (roi[:, :, 2] < 70)
            ).astype(np.uint8) * 255
            near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
            mask_r = cv2.bitwise_and(bright_r, near_dark)
            boxes_r = self.segment_digit_boxes(mask_r, right_aligned=True)
            if boxes_r:
                digits_r = [
                    self.classify_digit(mask_r[y : y + h, x : x + w], w, h)
                    for (x, y, w, h) in boxes_r
                ]
                try:
                    raw_r = int("".join(digits_r))
                    if raw_r >= 100_000:
                        cost = int(round(raw_r / 100_000.0) * 100_000)
                    else:
                        cost = raw_r
                except ValueError:
                    cost = 0

        return {
            "cost": cost,
            "affordable": affordable,
            "white_px": white_px,
            "red_px": red_px,
        }

    def find_wall_confirm_button(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        threshold: float = WALL_ONAYLA_TEMPLATE_THRESHOLD,
    ) -> Dict[str, Any]:
        """
        Duvar yükseltme onay penceresindeki ('Duvar ... seviyeye yükseltilsin mi?')
        yeşil 'Onayla' butonunu cv2.matchTemplate ile bulur.
        Butonun tam kutusunu (bx, by, bw, bh), merkez koordinatını (cx, cy) ve eşleşme skorunu döndürür.
        """
        fallback_center = BUTTON_COORDS["wall_confirm_okay"]
        fallback_bbox = CROP_BOXES["wall_modal_confirm"]
        if self.onayla_header_template is None:
            self.last_onayla_best_score = 0.0
            return {
                "found": False,
                "center": fallback_center,
                "bbox": fallback_bbox,
                "score": 0.0,
            }

        im = self.to_rgb_array(image)
        sx, sy, sw, sh = CROP_BOXES["wall_confirm_search_area"]
        search_area = cv2.cvtColor(im[sy : sy + sh, sx : sx + sw], cv2.COLOR_RGB2GRAY)
        res = cv2.matchTemplate(search_area, self.onayla_header_template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        score = float(max_val)
        self.last_onayla_best_score = score

        px = sx + int(max_loc[0])
        py = sy + int(max_loc[1])
        # 'Onayla' yazı şablonu (160x42) yeşil butonun üst-orta kısmındadır; tam yeşil buton (306x130):
        bx = max(0, px - 68)
        by = max(0, py - 5)
        bw, bh = 306, 130
        bbox = (bx, by, bw, bh)
        cx = bx + bw // 2
        cy = by + bh // 2

        found = score >= threshold
        return {
            "found": found,
            "center": (cx, cy) if found else fallback_center,
            "bbox": bbox if found else fallback_bbox,
            "score": round(score, 3),
        }

    def verify_selected_object_is_wall(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        Köyde seçilen nesnenin (alt aksiyon çubuğu açıldığında) kesinlikle 'Duvar' / 'Wall'
        olduğunu doğrular — yanlışlıkla başka bir binaya 'Yükselt' basılmasını engeller.
        1) Alt çubuk üstündeki başlıkta arka plandan bağımsız ikili metin maskesiyle 'DUVAR'
           eşleşmesini kontrol eder (>= 0.72).
        2) İngilizce / farklı dil desteği için yalnızca Duvar'a özgü yeşil çift-oklu
           'Sıra Seç / Select Row' ikonu (>= 0.78) + eşzamanlı Altın/İksir yükseltme
           imzasını doğrular.
        """
        im = self.to_rgb_array(image)
        banner_score = 0.0
        if self.wall_banner_duvar_mask is not None:
            banner_roi = im[560:765, 480:1180]
            banner_mask = self.preprocess_text_mask(banner_roi)
            if (
                banner_mask.shape[0] >= self.wall_banner_duvar_mask.shape[0]
                and banner_mask.shape[1] >= self.wall_banner_duvar_mask.shape[1]
            ):
                res_b = cv2.matchTemplate(
                    banner_mask, self.wall_banner_duvar_mask, cv2.TM_CCOEFF_NORMED
                )
                banner_score = float(res_b.max()) if res_b.size > 0 else 0.0

        select_row_score = 0.0
        if self.wall_select_row_icon_template is not None:
            bar_gray = cv2.cvtColor(im[680:980, 350:1100], cv2.COLOR_RGB2GRAY)
            if (
                bar_gray.shape[0] >= self.wall_select_row_icon_template.shape[0]
                and bar_gray.shape[1] >= self.wall_select_row_icon_template.shape[1]
            ):
                res_sr = cv2.matchTemplate(
                    bar_gray, self.wall_select_row_icon_template, cv2.TM_CCOEFF_NORMED
                )
                select_row_score = float(res_sr.max()) if res_sr.size > 0 else 0.0

        upg_btns = self.find_wall_upgrade_buttons(im)
        dual_resource = ("gold" in upg_btns) and ("elixir" in upg_btns)

        if banner_score >= 0.72:
            return {
                "is_wall": True,
                "reason": "duvar_banner_verified",
                "banner_duvar_score": round(banner_score, 3),
                "select_row_score": round(select_row_score, 3),
                "dual_resource": dual_resource,
            }

        if select_row_score >= 0.78 and dual_resource:
            return {
                "is_wall": True,
                "reason": "select_row_and_dual_resource_verified",
                "banner_duvar_score": round(banner_score, 3),
                "select_row_score": round(select_row_score, 3),
                "dual_resource": dual_resource,
            }

        return {
            "is_wall": False,
            "reason": "selected_object_not_wall",
            "banner_duvar_score": round(banner_score, 3),
            "select_row_score": round(select_row_score, 3),
            "dual_resource": dual_resource,
        }

    def verify_wall_confirm_modal(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        confirm_bbox: Tuple[int, int, int, int],
        selected_wall_verified: bool = False,
    ) -> Dict[str, Any]:
        """
        Onay penceresinde ('Onayla' butonuna basmadan hemen önce) son güvenlik kalkanı:
        1) Üst modal başlığında 'DUVAR' başlığını doğrular (TR).
        2) 'Onayla' butonunun hemen sağındaki 'Yükseltme süresi:' / 'Upgrade time:' kutusunu
           inceler:
           - Duvar yükseltmesi anlıktır ('Yok' / 'None', sıfır rakam, sıfır zamanlayıcı).
           - Kutuda herhangi bir inşaat süresi / rakam (örn. '10g 9sa', '4sa 40dk', '14s',
             '2d 4h', '30m') algılanırsa veya 'DUVAR'/'Yok' doğrulanamazsa KESİNLİKLE
             `is_wall=False` döndürür.
        """
        im = self.to_rgb_array(image)
        modal_duvar_score = 0.0
        if self.wall_modal_duvar_mask is not None:
            title_roi = im[40:105, 650:1750]
            title_mask = self.preprocess_text_mask(title_roi)
            if (
                title_mask.shape[0] >= self.wall_modal_duvar_mask.shape[0]
                and title_mask.shape[1] >= self.wall_modal_duvar_mask.shape[1]
            ):
                res_m = cv2.matchTemplate(
                    title_mask, self.wall_modal_duvar_mask, cv2.TM_CCOEFF_NORMED
                )
                modal_duvar_score = float(res_m.max()) if res_m.size > 0 else 0.0

        bx, by, bw, bh = confirm_bbox
        tx1 = min(SCREEN_WIDTH - 2, max(0, bx + bw + 10))
        tx2 = min(SCREEN_WIDTH, bx + bw + 245)
        ty1 = max(0, by)
        ty2 = min(SCREEN_HEIGHT, by + bh)

        yok_score = 0.0
        has_build_timer = False
        en_none_ok = False
        timer_digits = 0

        if ty2 - ty1 >= 90 and tx2 - tx1 >= 120:
            tbox = im[ty1:ty2, tx1:tx2]
            val_zone = tbox[50 : min(tbox.shape[0], 122), :]

            if (
                self.wall_modal_yok_template is not None
                and val_zone.shape[0] >= self.wall_modal_yok_template.shape[0]
                and val_zone.shape[1] >= self.wall_modal_yok_template.shape[1]
            ):
                vz_gray = cv2.cvtColor(val_zone, cv2.COLOR_RGB2GRAY)
                res_y = cv2.matchTemplate(
                    vz_gray, self.wall_modal_yok_template, cv2.TM_CCOEFF_NORMED
                )
                yok_score = float(res_y.max()) if res_y.size > 0 else 0.0

            # Beyaz süre metni bileşen analizi: inşaat süresi her zaman rakam ('0-9') içerir;
            # Duvar ise yalnızca 'Yok' (3 harf) veya 'None' (4 harf) gösterir.
            val_sub = tbox[55 : min(tbox.shape[0], 115), :]
            w_mask = (
                (val_sub[:, :, 0] > 195)
                & (val_sub[:, :, 1] > 195)
                & (val_sub[:, :, 2] > 185)
            ).astype(np.uint8) * 255
            nl, _, st, _ = cv2.connectedComponentsWithStats(w_mask)
            comps: List[Tuple[int, int, int, int]] = []
            for i in range(1, nl):
                cx, cy, cw, ch, area = st[i]
                if ch >= 12 and cw >= 4 and area >= 35:
                    comps.append((int(cx), int(cy), int(cw), int(ch)))
            comps.sort(key=lambda c: c[0])

            # 'Yok' şablonu yüksek güvenle eşleşmediyse rakam / zamanlayıcı testi uygula
            if yok_score < 0.75:
                for cx, cy, cw, ch in comps:
                    crop = w_mask[cy : cy + ch, cx : cx + cw]
                    _, d_sc = self.classify_digit_with_score(crop, cw, ch)
                    if d_sc >= 0.72:
                        timer_digits += 1

                span_px = (
                    (comps[-1][0] + comps[-1][2] - comps[0][0]) if comps else 0
                )
                if timer_digits >= 1 or len(comps) >= 5 or span_px > 125:
                    has_build_timer = True
                elif len(comps) == 4 and 65 <= span_px <= 118 and timer_digits == 0:
                    # İngilizce 'None' (4 harf, sıfır rakam)
                    en_none_ok = True
        else:
            # Süre kutusu okunamıyorsa güvenli tarafta kal ve reddet
            return {
                "is_wall": False,
                "reason": "duration_box_missing",
                "modal_duvar_score": round(modal_duvar_score, 3),
                "yok_score": 0.0,
                "has_build_timer": True,
            }

        if has_build_timer:
            return {
                "is_wall": False,
                "reason": "build_timer_detected",
                "modal_duvar_score": round(modal_duvar_score, 3),
                "yok_score": round(yok_score, 3),
                "has_build_timer": True,
            }

        if modal_duvar_score >= 0.72 and yok_score >= 0.75:
            return {
                "is_wall": True,
                "reason": "modal_duvar_and_yok_verified",
                "modal_duvar_score": round(modal_duvar_score, 3),
                "yok_score": round(yok_score, 3),
                "has_build_timer": False,
            }

        if selected_wall_verified and en_none_ok:
            return {
                "is_wall": True,
                "reason": "modal_wall_none_verified_en",
                "modal_duvar_score": round(modal_duvar_score, 3),
                "yok_score": round(yok_score, 3),
                "has_build_timer": False,
            }

        return {
            "is_wall": False,
            "reason": "modal_not_verified_as_wall",
            "modal_duvar_score": round(modal_duvar_score, 3),
            "yok_score": round(yok_score, 3),
            "has_build_timer": False,
        }

    def find_disconnect_dialog(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        Android / Clash of Clans 'Bağlantı koptu' / 'TEKRAR DENE' koyu gri sistem diyaloğunu
        tespit eder ve 'TEKRAR DENE' butonunun tıklama merkezini dinamik olarak hesaplar.
        Normal oyun karelerinde hızlı ön-eleme (<0.3ms) ile ek yük oluşturmaz.
        """
        im = self.to_rgb_array(image)
        fallback_center = BUTTON_COORDS["disconnect_retry"]
        fallback_bbox = CROP_BOXES["disconnect_retry_btn"]

        # Hızlı ön-eleme: ekranın merkezindeki büyük koyu gri kartın nötr gri piksel oranı
        quick_roi = im[310:750, 550:1930]
        qr = quick_roi[:, :, 0].astype(np.int16)
        qg = quick_roi[:, :, 1].astype(np.int16)
        qb = quick_roi[:, :, 2].astype(np.int16)
        quick_gray_mask = (
            (qr >= 45)
            & (qr <= 90)
            & (qg >= 45)
            & (qg <= 90)
            & (qb >= 45)
            & (qb <= 90)
            & (np.abs(qr - qg) <= 10)
            & (np.abs(qg - qb) <= 10)
        )
        quick_gray_ratio = float(quick_gray_mask.mean())

        if quick_gray_ratio < 0.45:
            info = {
                "found": False,
                "center": fallback_center,
                "bbox": fallback_bbox,
                "dialog_bbox": None,
                "gray_ratio": round(quick_gray_ratio, 3),
                "white_px": 0,
                "teal_px": 0,
                "score": round(quick_gray_ratio, 3),
                "fallback_button": False,
            }
            self.last_disconnect_info = info
            return info

        # Ayrıntılı kart tespiti: arama alanı içindeki en büyük nötr koyu gri bileşeni bul
        sx, sy, sw, sh = CROP_BOXES["disconnect_dialog_search"]
        search_roi = im[sy : sy + sh, sx : sx + sw]
        sr = search_roi[:, :, 0].astype(np.int16)
        sg = search_roi[:, :, 1].astype(np.int16)
        sb = search_roi[:, :, 2].astype(np.int16)
        gray_mask = (
            (sr >= 45)
            & (sr <= 90)
            & (sg >= 45)
            & (sg <= 90)
            & (sb >= 45)
            & (sb <= 90)
            & (np.abs(sr - sg) <= 10)
            & (np.abs(sg - sb) <= 10)
        ).astype(np.uint8)
        # Karartılmış köy arka planındaki ince koyu taş/gölge uzantılarının kart kutusuna
        # birleşmesini önlemek için morfolojik açma (opening) uygula
        open_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
        card_mask = cv2.morphologyEx(gray_mask, cv2.MORPH_OPEN, open_kernel)

        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(card_mask, connectivity=8)
        best_area = 0
        best_stat = None
        for lbl in range(1, num_labels):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area > best_area:
                best_area = area
                best_stat = stats[lbl]

        if best_stat is None:
            info = {
                "found": False,
                "center": fallback_center,
                "bbox": fallback_bbox,
                "dialog_bbox": None,
                "gray_ratio": round(quick_gray_ratio, 3),
                "white_px": 0,
                "teal_px": 0,
                "score": round(quick_gray_ratio, 3),
                "fallback_button": False,
            }
            self.last_disconnect_info = info
            return info

        lx = int(best_stat[cv2.CC_STAT_LEFT])
        ly = int(best_stat[cv2.CC_STAT_TOP])
        bw = int(best_stat[cv2.CC_STAT_WIDTH])
        bh = int(best_stat[cv2.CC_STAT_HEIGHT])
        bx = sx + lx
        by = sy + ly

        if bw < 700 or bh < 220 or best_area < 150_000:
            info = {
                "found": False,
                "center": fallback_center,
                "bbox": fallback_bbox,
                "dialog_bbox": (bx, by, bw, bh),
                "gray_ratio": round(quick_gray_ratio, 3),
                "white_px": 0,
                "teal_px": 0,
                "score": round(quick_gray_ratio, 3),
                "fallback_button": False,
            }
            self.last_disconnect_info = info
            return info

        card_gray_ratio = float(gray_mask[ly : ly + bh, lx : lx + bw].mean())

        # Üst bölümdeki beyaz başlık/açıklama yazısı ("Bağlantı koptu / Sunucu bağlantın koptu...")
        uy1 = by + 20
        uy2 = by + max(40, int(bh * 0.62))
        ux1 = bx + 25
        ux2 = bx + max(60, bw - 25)
        upper_roi = im[uy1:uy2, ux1:ux2]
        white_mask = (
            (upper_roi[:, :, 0] >= 185)
            & (upper_roi[:, :, 1] >= 185)
            & (upper_roi[:, :, 2] >= 185)
        )
        white_px = int(white_mask.sum())

        # Alt bölümdeki turkuaz/camgöbeği 'TEKRAR DENE' butonu
        ly1 = by + int(bh * 0.58)
        ly2 = by + max(int(bh * 0.65), bh - 15)
        lx1 = bx + 25
        lx2 = bx + max(60, bw - 25)
        lower_roi = im[ly1:ly2, lx1:lx2]
        lr = lower_roi[:, :, 0].astype(np.int16)
        lg = lower_roi[:, :, 1].astype(np.int16)
        lb = lower_roi[:, :, 2].astype(np.int16)
        teal_mask = (
            ((lg - lr) >= 16)
            & ((lb - lr) >= 14)
            & (lg >= 115)
            & (lb >= 115)
            & (lr <= 185)
        )
        teal_px = int(teal_mask.sum())

        # Arka planın karartılmış (dimmed) olduğunu doğrula (farklı Android tema rengi yedeği için)
        outside_top = float(im[0:180, 300:2100].mean())
        outside_bot = float(im[860:1040, 300:2100].mean())
        outside_mean = 0.5 * (outside_top + outside_bot)

        found = False
        btn_center = fallback_center
        btn_bbox = fallback_bbox
        fallback_button = False

        if card_gray_ratio >= 0.72 and white_px >= 1500 and teal_px >= 350:
            ys, xs = np.where(teal_mask)
            tx1 = lx1 + int(xs.min())
            ty1 = ly1 + int(ys.min())
            tx2 = lx1 + int(xs.max())
            ty2 = ly1 + int(ys.max())
            pad_x, pad_y = 22, 16
            bbx = max(0, tx1 - pad_x)
            bby = max(0, ty1 - pad_y)
            bbw = min(SCREEN_WIDTH - bbx, (tx2 - tx1 + 1) + 2 * pad_x)
            bbh = min(SCREEN_HEIGHT - bby, (ty2 - ty1 + 1) + 2 * pad_y)
            btn_bbox = (bbx, bby, bbw, bbh)
            btn_center = ((tx1 + tx2) // 2, (ty1 + ty2) // 2)
            found = True
        elif card_gray_ratio >= 0.80 and white_px >= 2500 and outside_mean < 85.0:
            # Farklı Android aksan rengine sahip cihazlar için oransal buton konumu yedeği
            cx = bx + int(round(bw * 0.145))
            cy = by + int(round(bh * 0.78))
            btn_center = (cx, cy)
            btn_bbox = (max(0, cx - 140), max(0, cy - 35), 280, 70)
            found = True
            fallback_button = True

        score = min(1.0, card_gray_ratio) if found else card_gray_ratio * 0.5
        info = {
            "found": found,
            "center": btn_center,
            "bbox": btn_bbox,
            "dialog_bbox": (bx, by, bw, bh),
            "gray_ratio": round(card_gray_ratio, 3),
            "white_px": white_px,
            "teal_px": teal_px,
            "outside_mean": round(outside_mean, 1),
            "score": round(score, 3),
            "fallback_button": fallback_button,
        }
        self.last_disconnect_info = info
        return info

    def detect_star_bonus_modal(self, im_rgb: np.ndarray) -> Dict[str, Any]:
        """
        'Yıldız Bonusu alındı!' modalını tespit eder:
        - Üst yarıda 5 büyük beyaz yıldız (big_stars >= 4, x=740..1660, y=265..435)
        - Ortada ahşap panel gövdesi (wood_ratio >= 0.55, x=620..1780, y=450..780)
        - Alt ortada yeşil 'Al / Claim' butonu (green_btn >= 0.30, x=1055..1345, y=795..905)
        - Üst altın çerçeve çizgisi (gold_border >= 0.14, x=600..1800, y=112..135)
        """
        hsv = cv2.cvtColor(im_rgb, cv2.COLOR_RGB2HSV)

        stars_hsv = hsv[265:435, 740:1660]
        sw_mask = ((stars_hsv[:, :, 1] <= 35) & (stars_hsv[:, :, 2] >= 225)).astype(np.uint8) * 255
        n_c, _, stats, _ = cv2.connectedComponentsWithStats(sw_mask)
        big_stars = sum(
            1
            for i in range(1, n_c)
            if 80 <= int(stats[i, 2]) <= 220
            and 80 <= int(stats[i, 3]) <= 200
            and int(stats[i, 4]) >= 4000
        )

        wood_hsv = hsv[450:780, 620:1780]
        wood_ratio = float(
            (
                (wood_hsv[:, :, 0] >= 8)
                & (wood_hsv[:, :, 0] <= 26)
                & (wood_hsv[:, :, 1] >= 75)
                & (wood_hsv[:, :, 2] >= 70)
                & (wood_hsv[:, :, 2] <= 220)
            ).mean()
        )

        btn_hsv = hsv[795:905, 1055:1345]
        green_mask = (
            (btn_hsv[:, :, 0] >= 35)
            & (btn_hsv[:, :, 0] <= 75)
            & (btn_hsv[:, :, 1] >= 110)
            & (btn_hsv[:, :, 2] >= 120)
        )
        green_btn = float(green_mask.mean())

        border_hsv = hsv[112:135, 600:1800]
        gold_border = float(
            (
                (border_hsv[:, :, 0] >= 14)
                & (border_hsv[:, :, 0] <= 34)
                & (border_hsv[:, :, 1] >= 90)
                & (border_hsv[:, :, 2] >= 140)
            ).mean()
        )

        found = (
            big_stars >= 4
            and wood_ratio >= 0.55
            and green_btn >= 0.30
            and gold_border >= 0.14
        )
        center = BUTTON_COORDS["star_bonus_claim"]
        if found:
            ys, xs = np.where(green_mask)
            if xs.size >= 100:
                center = (int(round(xs.mean())) + 1055, int(round(ys.mean())) + 795)

        info = {
            "found": found,
            "big_stars": int(big_stars),
            "wood_ratio": round(wood_ratio, 3),
            "green_btn": round(green_btn, 3),
            "gold_border": round(gold_border, 3),
            "claim_center": center,
        }
        self.last_star_bonus_info = info
        return info

    def detect_star_bonus_chest(
        self,
        im_rgb: np.ndarray,
        landmark_scores: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """
        Yıldız Bonusu / etkinlik 4 vuruşluk sandık & oklava açma ekranını tespit eder:
        - Standart oyun HUD landmark'larının hiçbiri baskın değildir (max < 0.58)
        - Alt yarıda sıcak ahşap masa (table_brown >= 0.52) ve üst köşelerde koyu bulanık
          fırın arka planı (ul_v <= 85, ur_v <= 85)
        - Ortada kırmızı sandık + sağda sarı oklava VEYA sandık nadirliği renk değiştirdiğinde
          mor pankek/kase dekorları + alt orta 4 adımlı koyu ilerleme çubuğu
        """
        std_keys = (
            "SCOUT_ILERI",
            "SCOUT_ILERI_ICON",
            "SCOUT_SAVASI_BITIR",
            "BATTLE_TESLIM_OL",
            "BATTLE_END_EVEDON",
            "HOME_SAVAS",
            "HOME_SAVAS_LABEL",
            "HOME_INSA_ET",
            "BM_HEADER",
            "WALL_ONAYLA",
            "ATTACK_ESLESME",
            "ARMY_SALDIR",
        )
        max_std = (
            max((float(landmark_scores.get(k, -1.0)) for k in std_keys), default=-1.0)
            if landmark_scores
            else -1.0
        )
        if max_std >= 0.58:
            info = {"found": False, "reason": "std_landmark_present", "max_std": round(max_std, 3)}
            self.last_star_chest_info = info
            return info

        hsv = cv2.cvtColor(im_rgb, cv2.COLOR_RGB2HSV)
        ul_v = float(hsv[0:220, 0:600, 2].mean())
        ur_v = float(hsv[0:220, 1800:2400, 2].mean())

        table_hsv = hsv[580:1040, 200:2200]
        table_brown = float(
            (
                (table_hsv[:, :, 0] >= 10)
                & (table_hsv[:, :, 0] <= 26)
                & (table_hsv[:, :, 1] >= 80)
                & (table_hsv[:, :, 2] >= 50)
                & (table_hsv[:, :, 2] <= 220)
            ).mean()
        )

        chest_hsv = hsv[310:720, 930:1420]
        chest_red = float(
            (
                ((chest_hsv[:, :, 0] <= 12) | (chest_hsv[:, :, 0] >= 170))
                & (chest_hsv[:, :, 1] >= 110)
                & (chest_hsv[:, :, 2] >= 80)
            ).mean()
        )

        pin_hsv = hsv[240:900, 1420:1860]
        pin_yellow = float(
            (
                (pin_hsv[:, :, 0] >= 16)
                & (pin_hsv[:, :, 0] <= 30)
                & (pin_hsv[:, :, 1] >= 85)
                & (pin_hsv[:, :, 2] >= 115)
            ).mean()
        )

        pancake_hsv = hsv[580:760, 240:570]
        bowl_hsv = hsv[420:520, 1920:2230]
        purple_l = float(
            (
                (pancake_hsv[:, :, 0] >= 125)
                & (pancake_hsv[:, :, 0] <= 165)
                & (pancake_hsv[:, :, 1] >= 65)
                & (pancake_hsv[:, :, 2] >= 80)
            ).mean()
        )
        purple_r = float(
            (
                (bowl_hsv[:, :, 0] >= 125)
                & (bowl_hsv[:, :, 0] <= 165)
                & (bowl_hsv[:, :, 1] >= 55)
                & (bowl_hsv[:, :, 2] >= 80)
            ).mean()
        )

        bar_hsv = hsv[885:995, 985:1395]
        bar_dark = float((bar_hsv[:, :, 2] <= 120).mean())

        scene_ok = table_brown >= 0.52 and ul_v <= 85.0 and ur_v <= 85.0
        red_chest_ok = chest_red >= 0.18 and pin_yellow >= 0.16
        bakery_props_ok = purple_l >= 0.10 and purple_r >= 0.10 and bar_dark >= 0.45
        found = bool(scene_ok and (red_chest_ok or bakery_props_ok))

        info = {
            "found": found,
            "table_brown": round(table_brown, 3),
            "ul_v": round(ul_v, 1),
            "ur_v": round(ur_v, 1),
            "chest_red": round(chest_red, 3),
            "pin_yellow": round(pin_yellow, 3),
            "purple_l": round(purple_l, 3),
            "purple_r": round(purple_r, 3),
            "bar_dark": round(bar_dark, 3),
        }
        self.last_star_chest_info = info
        return info

    def detect_screen_state(self, image: Union[np.ndarray, Image.Image, str, Path]) -> str:
        """
        Görüntüdeki mevcut oyun ekranı durumunu tespit eder:
        - DISCONNECTED ("Bağlantı koptu" / "TEKRAR DENE" penceresi — en yüksek öncelik)
        - SCOUT
        - BATTLE_ACTIVE
        - BATTLE_END
        - WALL_CONFIRM_MODAL
        - BUILDER_MENU_WALL_SELECTED
        - BUILDER_MENU
        - ARMY_MODAL
        - ATTACK_MENU
        - HOME_VILLAGE
        - SEARCHING
        - UNKNOWN
        Tüm landmark skorlarını `self.last_state_scores` içine kaydeder.
        """
        im = self.to_rgb_array(image)

        # 0. Bağlantı Koptu Diyaloğu ("Bağlantı koptu" / "TEKRAR DENE"):
        # Herhangi bir karartılmış oyun ekranının (Ana Köy, Keşif, Savaş vb.) üzerine
        # çıkabildiği için tüm diğer durumlardan ÖNCE kontrol edilir.
        disc = self.find_disconnect_dialog(im)
        if disc["found"]:
            self.last_state_scores = {
                "DISCONNECT_GRAY": float(disc["gray_ratio"]),
                "DISCONNECT_SCORE": float(disc["score"]),
            }
            self.last_state_best = ("DISCONNECTED", float(disc["score"]))
            return "DISCONNECTED"

        scores: Dict[str, float] = {"DISCONNECT_GRAY": float(disc["gray_ratio"])}

        for key, (t_img, box) in self.landmarks.items():
            roi = self.crop_region(im, box)
            sc = float(cv2.matchTemplate(roi, t_img, cv2.TM_CCOEFF_NORMED)[0, 0])
            scores[key] = round(sc, 3)

        self.last_state_scores = scores
        if scores:
            best_k = max(scores, key=lambda k: scores[k])
            self.last_state_best = (best_k, scores[best_k])
        else:
            self.last_state_best = ("NONE", 0.0)

        def match_landmark(key: str, threshold: float = 0.72) -> bool:
            return scores.get(key, -1.0) >= threshold

        # 1. SCOUT vs BATTLE_ACTIVE ayrımı:
        # ÖNEMLİ OYUN MEKANİĞİ:
        # - Keşif (SCOUT) sırasında: Sol altta kırmızı "Savaşı Bitir" VE sağ altta turuncu "İleri" (büyüteç) butonu vardır.
        # - Savaş başladıktan sonra (BATTLE_ACTIVE): Sağ alttaki "İleri" butonu KAYBOLUR (yerine "Toplam Hasar %..." gelir).
        #   Ancak sol alttaki kırmızı buton:
        #   * 0 yıldızdayken (<%50 hasar): "Teslim Ol" yazar (BATTLE_TESLIM_OL >= 0.80)
        #   * 1+ yıldız alındığında (>=%50 hasar veya Belediye Binası yıkıldığında): Tekrar "Savaşı Bitir" yazar (SCOUT_SAVASI_BITIR >= 0.80)!
        # Bu yüzden sağ altta "İleri" butonu (SCOUT_ILERI veya SCOUT_ILERI_ICON) YOKSA ve sol altta kırmızı buton
        # ("Teslim Ol" VEYA "Savaşı Bitir") varsa ekran kesinlikle BATTLE_ACTIVE'dir!
        s_teslim = scores.get("BATTLE_TESLIM_OL", -1.0)
        s_bitir = scores.get("SCOUT_SAVASI_BITIR", -1.0)
        s_ileri = scores.get("SCOUT_ILERI", -1.0)
        s_ileri_icon = scores.get("SCOUT_ILERI_ICON", -1.0)

        has_next_btn = s_ileri >= 0.65 or s_ileri_icon >= 0.60
        has_red_end_btn = s_teslim >= 0.78 or s_bitir >= 0.78

        # Bulutlar yeni dağılırken (sisli geçiş karesi) SCOUT_SAVASI_BITIR ~0.93 çıkarken
        # sağ alttaki İleri butonu henüz yarı saydam olabilir; ekran genel parlaklığı/sisi yüksekse
        # bunu BATTLE_ACTIVE sanmamak için kontrol et:
        faded_cloud_ratio = float(
            ((im[:, :, 0] > 185) & (im[:, :, 1] > 185) & (im[:, :, 2] > 185)).mean()
        )
        scores["FADED_CLOUD"] = round(faded_cloud_ratio, 3)

        if has_next_btn and has_red_end_btn:
            return "SCOUT"
        if has_red_end_btn and not has_next_btn:
            if faded_cloud_ratio > 0.22:
                return "SEARCHING"
            return "BATTLE_ACTIVE"
        if s_ileri >= 0.75:
            return "SCOUT"
        if match_landmark("BATTLE_END_EVEDON", 0.72):
            return "BATTLE_END"

        # 2. Duvar Yükseltme Onay Penceresi
        confirm_info = self.find_wall_confirm_button(im)
        scores["DYN_WALL_ONAYLA"] = round(float(confirm_info["score"]), 3)
        if confirm_info["found"] or match_landmark("WALL_ONAYLA", 0.70):
            return "WALL_CONFIRM_MODAL"

        # 3. İnşaatçı Menüsü ve Seçili Duvar ('Yükselt' butonları)
        upgrade_btns = self.find_wall_upgrade_buttons(im)
        scores["DYN_WALL_YUKSELT"] = round(float(self.last_yukselt_best_score), 3)
        if match_landmark("BM_HEADER", 0.70):
            if upgrade_btns:
                return "BUILDER_MENU_WALL_SELECTED"
            return "BUILDER_MENU"
        if upgrade_btns:
            return "BUILDER_MENU_WALL_SELECTED"

        # 4. Saldırı Hazırlık Pencereleri ("Ordum -> Saldır!" ve "Eşleşme Bul")
        if match_landmark("ARMY_SALDIR", 0.70):
            return "ARMY_MODAL"
        if match_landmark("ATTACK_ESLESME", 0.70):
            return "ATTACK_MENU"

        # 4.5. Yıldız Bonusu Modalı ("Yıldız Bonusu alındı!" — karartılmış ana köyün üstünde açılır)
        star_modal = self.detect_star_bonus_modal(im)
        scores["STAR_BONUS_STARS"] = float(star_modal["big_stars"])
        scores["STAR_BONUS_GREEN"] = float(star_modal["green_btn"])
        if star_modal["found"]:
            self.last_state_best = ("STAR_BONUS", float(star_modal["wood_ratio"]))
            return "STAR_BONUS"

        # 5. Ana Köy (HOME_VILLAGE):
        # Not: "Savaş" butonunun üst kısmında Yıldız Bonusu varken kalkan/sandık, yokken kılıç
        # ikonu yer aldığı için tam buton skoru ~0.60'a düşebilir. Bu nedenle alt "Savaş"
        # yazı şeridi (HOME_SAVAS_LABEL) + sağ alt "İnşa Et" (HOME_INSA_ET) birlikte doğrulanır.
        # Ayrıca ekran ortasında sistem/USB diyaloğu varsa (>0.45 bembeyaz alan) yanlışlıkla
        # HOME_VILLAGE döndürmemek için kontrol edilir.
        center_dialog_white = float(
            (
                (im[200:880, 720:1680, 0] > 235)
                & (im[200:880, 720:1680, 1] > 235)
                & (im[200:880, 720:1680, 2] > 235)
            ).mean()
        )
        scores["CENTER_WHITE"] = round(center_dialog_white, 3)
        if center_dialog_white < 0.45:
            if match_landmark("HOME_SAVAS", 0.74) or (
                match_landmark("HOME_SAVAS_LABEL", 0.75) and match_landmark("HOME_INSA_ET", 0.75)
            ):
                return "HOME_VILLAGE"
            if match_landmark("HOME_SAVAS", 0.56) and match_landmark("HOME_INSA_ET", 0.80):
                return "HOME_VILLAGE"

        # 5.5. Yıldız Bonusu / Ödül Sandığı & Oklava Açma Ekranı (4 vuruşluk etkileşim ekranı)
        star_chest = self.detect_star_bonus_chest(im, landmark_scores=scores)
        scores["STAR_CHEST_RED"] = float(star_chest.get("chest_red", 0.0))
        scores["STAR_CHEST_TABLE"] = float(star_chest.get("table_brown", 0.0))
        if star_chest["found"]:
            self.last_state_best = ("STAR_BONUS_CHEST", float(star_chest["table_brown"]))
            return "STAR_BONUS_CHEST"

        # 6. Bulut / Rakip Arama Ekranı
        white_ratio = float(
            ((im[:, :, 0] > 215) & (im[:, :, 1] > 215) & (im[:, :, 2] > 215)).mean()
        )
        scores["WHITE_RATIO"] = round(white_ratio, 3)
        if white_ratio > 0.55:
            return "SEARCHING"

        return "UNKNOWN"

    def get_state_debug_summary(self, top_n: int = 4) -> str:
        """Son `detect_screen_state()` çağrısındaki en yüksek şablon skorlarını özet metin olarak döndürür."""
        if not self.last_state_scores:
            return "skor_yok"
        ordered = sorted(self.last_state_scores.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
        return ", ".join(f"{k}={v:.3f}" for k, v in ordered)

    def find_battle_speed_button(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        threshold: float = SPEED_4X_TEMPLATE_THRESHOLD,
    ) -> Dict[str, Any]:
        """
        Aktif savaş (BATTLE_ACTIVE) sırasında sağ tarafta beliren son 1 dakika hız
        butonunu ('1x' / '4x') `btn_speed_search_area` içinde şablon eşleştirme ile tespit eder.
        Dönüş:
        {
            "visible": bool,       # Ekranda hız butonu görünüyor mu
            "mode": "1x" | "4x" | "none",
            "center": (cx, cy),    # Bulunan butonun gerçek merkezi
            "bbox": (bx, by, bw, bh),
            "score_1x": float,
            "score_4x": float,
            "score": float,
        }
        """
        fallback_center = BUTTON_COORDS["speed_4x"]
        fallback_bbox = CROP_BOXES["btn_speed"]
        if self.speed_1x_template is None and self.speed_4x_template is None:
            self.last_speed_btn_score = 0.0
            return {
                "visible": False,
                "mode": "none",
                "center": fallback_center,
                "bbox": fallback_bbox,
                "score_1x": 0.0,
                "score_4x": 0.0,
                "score": 0.0,
            }

        im = self.to_rgb_array(image)
        sx, sy, sw, sh = CROP_BOXES["btn_speed_search_area"]
        search_roi = im[sy : sy + sh, sx : sx + sw]

        s1, loc1 = 0.0, (0, 0)
        s4, loc4 = 0.0, (0, 0)
        tw, th = fallback_bbox[2], fallback_bbox[3]

        if self.speed_1x_template is not None:
            th, tw = self.speed_1x_template.shape[:2]
            res1 = cv2.matchTemplate(search_roi, self.speed_1x_template, cv2.TM_CCOEFF_NORMED)
            _, mv1, _, ml1 = cv2.minMaxLoc(res1)
            s1, loc1 = float(mv1), (int(ml1[0]), int(ml1[1]))

        if self.speed_4x_template is not None:
            th, tw = self.speed_4x_template.shape[:2]
            res4 = cv2.matchTemplate(search_roi, self.speed_4x_template, cv2.TM_CCOEFF_NORMED)
            _, mv4, _, ml4 = cv2.minMaxLoc(res4)
            s4, loc4 = float(mv4), (int(ml4[0]), int(ml4[1]))

        best_score = max(s1, s4)
        self.last_speed_btn_score = best_score

        if best_score < threshold:
            return {
                "visible": False,
                "mode": "none",
                "center": fallback_center,
                "bbox": fallback_bbox,
                "score_1x": round(s1, 3),
                "score_4x": round(s4, 3),
                "score": round(best_score, 3),
            }

        if s4 >= s1:
            mode = "4x"
            bx, by = sx + loc4[0], sy + loc4[1]
        else:
            mode = "1x"
            bx, by = sx + loc1[0], sy + loc1[1]

        bbox = (bx, by, tw, th)
        center = (bx + tw // 2, by + th // 2)
        return {
            "visible": True,
            "mode": mode,
            "center": center,
            "bbox": bbox,
            "score_1x": round(s1, 3),
            "score_4x": round(s4, 3),
            "score": round(best_score, 3),
        }

    def has_battle_star(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        Aktif savaş (`BATTLE_ACTIVE`) sırasında en az 1 yıldız alınıp alınmadığını çift
        doğrulama ile tespit eder:
        1) Sol alt kırmızı buton: 0 yıldızda 'Teslim Ol' (`BATTLE_TESLIM_OL`), 1+ yıldızda
           'Savaşı Bitir' (`SCOUT_SAVASI_BITIR`) olur.
        2) Sağ alt 'Toplam Hasar' üstündeki yıldız şeridinde (`battle_stars_strip`)
           0 yıldızda 0 parlak gümüş/beyaz piksel varken 1+ yıldızda parlak yıldız belirir.
        """
        im = self.to_rgb_array(image)
        s_bitir = -1.0
        s_teslim = -1.0
        if "SCOUT_SAVASI_BITIR" in self.landmarks:
            t_img, box = self.landmarks["SCOUT_SAVASI_BITIR"]
            roi = self.crop_region(im, box)
            s_bitir = float(cv2.matchTemplate(roi, t_img, cv2.TM_CCOEFF_NORMED)[0, 0])
        if "BATTLE_TESLIM_OL" in self.landmarks:
            t_img, box = self.landmarks["BATTLE_TESLIM_OL"]
            roi = self.crop_region(im, box)
            s_teslim = float(cv2.matchTemplate(roi, t_img, cv2.TM_CCOEFF_NORMED)[0, 0])

        star_roi = self.crop_region(im, "battle_stars_strip")
        sr = star_roi[:, :, 0].astype(np.int16)
        sg = star_roi[:, :, 1].astype(np.int16)
        sb = star_roi[:, :, 2].astype(np.int16)
        star_px = int(
            ((sr >= 205) & (sg >= 205) & (sb >= 205) & (np.abs(sr - sb) <= 22)).sum()
        )

        btn_switched = s_bitir >= 0.80 and s_bitir > (s_teslim + 0.06)
        star_lit = star_px >= 650 and s_teslim < 0.88
        has_star = bool(btn_switched or star_lit)

        if btn_switched and star_lit:
            method = "button+star_icon"
        elif btn_switched:
            method = "end_battle_button"
        elif star_lit:
            method = "star_icon"
        else:
            method = "none"

        return {
            "has_star": has_star,
            "method": method,
            "bitir_score": round(s_bitir, 3),
            "teslim_score": round(s_teslim, 3),
            "star_px": star_px,
        }

    def find_surrender_confirm_button(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        'Teslim Ol' / 'Savaşı Bitir' sonrası açılan onay penceresindeki yeşil 'Tamam'
        butonunu (`surrender_confirm_search`, x=1220..1600, y=610..790) sıkı modal
        bağlam doğrulamasıyla (sol turuncu 'İptal' butonu + beyaz/açık-gri modal gövdesi
        + butonlar arası modal şeridi) birlikte bulur.
        Modal kapalıyken haritadaki yeşil çimen/köy pikselleri ASLA `found=True` dönmez.
        """
        fallback_center = BUTTON_COORDS["surrender_confirm_ok"]
        sx, sy, sw, sh = CROP_BOXES["surrender_confirm_search"]
        cx_s, cy_s, cw_s, ch_s = CROP_BOXES["surrender_cancel_search"]
        mx, my, mw, mh = CROP_BOXES["surrender_modal_body"]
        gx, gy, gw, gh = CROP_BOXES["surrender_modal_gutter"]
        fallback_bbox = (fallback_center[0] - 110, fallback_center[1] - 42, 220, 84)
        reason = "no_green_button"
        white_body_ratio = 0.0
        white_gutter_ratio = 0.0
        cancel_area = 0
        try:
            im = self.to_rgb_array(image)
            # 1) Sağdaki yeşil 'Tamam / Okay' butonu (yalnızca gerçek modal konumu: x≈1220..1600, y≈610..790)
            roi = im[sy : sy + sh, sx : sx + sw]
            rr = roi[:, :, 0].astype(np.int16)
            rg = roi[:, :, 1].astype(np.int16)
            rb = roi[:, :, 2].astype(np.int16)
            green_mask = (
                (rg >= 135) & ((rg - rr) >= 25) & ((rg - rb) >= 45)
            ).astype(np.uint8)
            num_labels, _, stats, _ = cv2.connectedComponentsWithStats(green_mask, connectivity=8)
            best_i = -1
            best_area = 0
            best_box = (0, 0, 0, 0)
            for i in range(1, num_labels):
                bw = int(stats[i, cv2.CC_STAT_WIDTH])
                bh = int(stats[i, cv2.CC_STAT_HEIGHT])
                area = int(stats[i, cv2.CC_STAT_AREA])
                if bw < 180 or bh < 70 or area < 12000:
                    continue
                aspect = bw / float(max(1, bh))
                if not (1.4 <= aspect <= 4.0):
                    continue
                cand_x = sx + int(stats[i, cv2.CC_STAT_LEFT])
                cand_y = sy + int(stats[i, cv2.CC_STAT_TOP])
                cand_cx = cand_x + bw // 2
                cand_cy = cand_y + bh // 2
                if not (1260 <= cand_cx <= 1560 and 635 <= cand_cy <= 765):
                    continue
                if area > best_area:
                    best_area = area
                    best_i = i
                    best_box = (cand_x, cand_y, bw, bh)

            if best_i > 0:
                bx, by, bw, bh = best_box
                ok_cx = bx + bw // 2
                ok_cy = by + bh // 2

                # 2) Modalın beyaz/açık-gri gövdesi (butonların hemen üstü)
                body_roi = im[my : my + mh, mx : mx + mw]
                br = body_roi[:, :, 0].astype(np.int16)
                bg = body_roi[:, :, 1].astype(np.int16)
                bb = body_roi[:, :, 2].astype(np.int16)
                white_body_ratio = float(
                    (
                        (br >= 175)
                        & (bg >= 175)
                        & (bb >= 175)
                        & (np.abs(br - bg) <= 22)
                        & (np.abs(bg - bb) <= 22)
                    ).mean()
                )

                # 3) 'İptal' ve 'Tamam' butonları arasındaki beyaz/açık-gri modal şeridi
                gutter_roi = im[gy : gy + gh, gx : gx + gw]
                gr_r = gutter_roi[:, :, 0].astype(np.int16)
                gr_g = gutter_roi[:, :, 1].astype(np.int16)
                gr_b = gutter_roi[:, :, 2].astype(np.int16)
                white_gutter_ratio = float(
                    (
                        (gr_r >= 175)
                        & (gr_g >= 175)
                        & (gr_b >= 175)
                        & (np.abs(gr_r - gr_g) <= 22)
                        & (np.abs(gr_g - gr_b) <= 22)
                    ).mean()
                )

                # 4) Solundaki turuncu 'İptal / Cancel' butonu (yeşil butonla yatay hizalı)
                croi = im[cy_s : cy_s + ch_s, cx_s : cx_s + cw_s]
                cr = croi[:, :, 0].astype(np.int16)
                cg = croi[:, :, 1].astype(np.int16)
                cb = croi[:, :, 2].astype(np.int16)
                orange_mask = (
                    (cr >= 175)
                    & (cg >= 55)
                    & (cg <= 210)
                    & (cb <= 115)
                    & ((cr - cb) >= 95)
                    & ((cr - cg) >= 30)
                ).astype(np.uint8)
                cn_labels, _, cstats, _ = cv2.connectedComponentsWithStats(orange_mask, connectivity=8)
                cancel_found = False
                for ci in range(1, cn_labels):
                    cbw = int(cstats[ci, cv2.CC_STAT_WIDTH])
                    cbh = int(cstats[ci, cv2.CC_STAT_HEIGHT])
                    carea = int(cstats[ci, cv2.CC_STAT_AREA])
                    if cbw < 160 or cbh < 60 or carea < 8000:
                        continue
                    c_cy = cy_s + int(cstats[ci, cv2.CC_STAT_TOP]) + cbh // 2
                    if abs(c_cy - ok_cy) <= 45 and carea > cancel_area:
                        cancel_area = carea
                        cancel_found = True

                panel_ok = white_body_ratio >= 0.55 and white_gutter_ratio >= 0.55
                if cancel_found and panel_ok:
                    return {
                        "found": True,
                        "center": (ok_cx, ok_cy),
                        "bbox": (bx, by, bw, bh),
                        "area": best_area,
                        "cancel_found": True,
                        "cancel_area": cancel_area,
                        "white_body_ratio": round(white_body_ratio, 3),
                        "white_gutter_ratio": round(white_gutter_ratio, 3),
                        "reason": "modal_verified",
                    }
                if not panel_ok:
                    reason = "no_modal_panel"
                else:
                    reason = "no_cancel_button"
        except Exception:
            reason = "error"
        return {
            "found": False,
            "center": fallback_center,
            "bbox": fallback_bbox,
            "area": 0,
            "cancel_found": False,
            "cancel_area": cancel_area,
            "white_body_ratio": round(white_body_ratio, 3),
            "white_gutter_ratio": round(white_gutter_ratio, 3),
            "reason": reason,
        }

    def get_slot_status(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        slot_name: str,
        *,
        slot_box: Optional[Tuple[int, int, int, int]] = None,
    ) -> Dict[str, Any]:
        """
        Asker/Kahraman/Büyü barındaki bir slotun hala kullanılabilir (renkli/dolu) olup olmadığını
        HSV doygunluk (saturation) ve parlaklık (value) analiziyle kontrol eder.
        - Dolu / Birim kalan slot: saturation ~ 110..160 (> 30)
        - Boşalmış (x0) gri slot : saturation ~ 0.5..10 (< 25)
        """
        im = self.to_rgb_array(image)
        if slot_box is not None:
            x, y, w, h = slot_box
        else:
            if slot_name not in TROOP_SLOTS:
                return {"active": False, "saturation": 0.0, "brightness": 0.0}
            x, y, w, h = TROOP_SLOTS[slot_name]
        roi = im[y : y + h, x : x + w]
        hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)
        sat = float(hsv[:, :, 1].mean())
        val = float(hsv[:, :, 2].mean())
        active = sat >= 28.0 and val >= 85.0
        return {
            "active": active,
            "saturation": round(sat, 1),
            "brightness": round(val, 1),
        }

    def detect_event_troop_slots(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        Etkinlik Askeri Modu (`use_event_troop=True`) açıkken alt birlik çubuğundaki
        Slot 1 `(538, 929, 105, 132)` ve Slot 2 `(654, 929, 105, 132)` kartlarını analiz eder:
        - Buz Yetisi (x30): açık buz mavisi + parlak beyaz yoğunluğu yüksek, mor oranı ~0.
        - Ejderha (x16) / Elektro Ejderha: mor/koyu mavi yoğunluğu yüksek, buz-beyaz oranı düşük.
        - Varsa üst sağ adet etiketi (`x30` vs `x16`) ek doğrulama bonusu sağlar.
        - Belirsiz kalırsa güvenli varsayılan olarak Slot 2 = Buz Yetisi, Slot 1 = Ejderha döner.
        """
        im = self.to_rgb_array(image)
        slot_boxes = {
            1: EVENT_TROOP_SLOT_1_BOX,
            2: EVENT_TROOP_SLOT_2_BOX,
        }
        metrics: Dict[int, Dict[str, Any]] = {}
        for idx, (x, y, w, h) in slot_boxes.items():
            # Kart görsel gövdesi (üst x30/x16 etiketi ve alt seviye rozeti hariç)
            art = im[y + 28 : y + h - 12, x + 6 : x + w - 6]
            hsv = cv2.cvtColor(art, cv2.COLOR_RGB2HSV)
            hh, ss, vv = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

            ice_white = float(((vv >= 180) & (ss <= 85)).mean())
            ice_cyan = float(((hh >= 80) & (hh <= 112) & (ss >= 30) & (vv >= 150)).mean())
            purple_ratio = float(((hh >= 115) & (hh <= 165) & (ss >= 65)).mean())
            ice_score = (ice_white + ice_cyan) - purple_ratio

            # İsteğe bağlı adet etiketi (`x30` vs `x16`) destek bonusu
            cnt_roi = im[max(0, y - 4) : y + 32, x + 32 : min(SCREEN_WIDTH, x + w + 4)]
            badge_cnt = self.read_number_from_roi(cnt_roi, right_aligned=True)
            if badge_cnt >= 24:
                ice_score += 0.25
            elif 10 <= badge_cnt <= 20:
                ice_score -= 0.25

            metrics[idx] = {
                "box": (x, y, w, h),
                "ice_white": round(ice_white, 3),
                "ice_cyan": round(ice_cyan, 3),
                "purple": round(purple_ratio, 3),
                "badge_count": int(badge_cnt),
                "ice_score": round(ice_score, 3),
            }

        s1 = metrics[1]["ice_score"]
        s2 = metrics[2]["ice_score"]
        diff = abs(s1 - s2)
        if diff >= 0.15:
            yeti_slot = 1 if s1 > s2 else 2
            dragon_slot = 2 if yeti_slot == 1 else 1
            confident = True
        else:
            # Belirsiz durumda güvenli varsayılan: Slot 2 = Buz Yetisi, Slot 1 = Ejderha
            yeti_slot = 2
            dragon_slot = 1
            confident = False

        return {
            "yeti_slot": yeti_slot,
            "dragon_slot": dragon_slot,
            "yeti_box": slot_boxes[yeti_slot],
            "dragon_box": slot_boxes[dragon_slot],
            "confident": confident,
            "score_diff": round(diff, 3),
            "slot_1": metrics[1],
            "slot_2": metrics[2],
        }

    def get_siege_slot_status(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
    ) -> Dict[str, Any]:
        """
        Slot 2'deki (Kuşatma Makinesi) birimin henüz konuşlandırılmamış olup olmadığını tespit eder.
        Clash of Clans'ta Kuşatma Makinesi sahaya bırakılmadan önce slotun alt yarısında parlak yeşil
        değiştirme okları (`⬇⬆`, ~750 yeşil piksel) görünür; konuşlandırıldığı anda bu oklar kaybolur.
        Böylece sahada aktif olan Kuşatma Makinesini erken patlatma riski olmadan sadece gerçekten
        bırakılmamış Kuşatma Makinesi için yedek bırakım tetiklenir.
        """
        im = self.to_rgb_array(image)
        base = self.get_slot_status(im, "slot_2_siege")
        if "slot_2_siege" not in TROOP_SLOTS:
            return {**base, "undeployed": False, "swap_green_px": 0}
        x, y, w, h = TROOP_SLOTS["slot_2_siege"]
        bot_roi = im[y + h // 2 : y + h, x : x + w]
        hsv = cv2.cvtColor(bot_roi, cv2.COLOR_RGB2HSV)
        green_mask = (
            (hsv[:, :, 0] >= 35)
            & (hsv[:, :, 0] <= 85)
            & (hsv[:, :, 1] >= 120)
            & (hsv[:, :, 2] >= 120)
        )
        green_px = int(green_mask.sum())
        undeployed = bool(base["active"]) and green_px >= 180
        return {
            **base,
            "undeployed": undeployed,
            "swap_green_px": green_px,
        }

    def check_screen_touchable(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        allowed_states: Tuple[str, ...] = ("SCOUT", "BATTLE_ACTIVE"),
    ) -> Dict[str, Any]:
        """
        Birlik bırakma öncesinde veya kritik kontrol noktalarında ekranın dokunulabilir
        durumda olduğunu (bağlantı kopması, pop-up/sistem penceresi veya karartılmış/kilitli
        ekran olmadığını) anlık kare analiziyle doğrular.
        """
        im = self.to_rgb_array(image)
        state = self.detect_screen_state(im)
        center_white = float(
            (
                (im[200:880, 720:1680, 0] > 235)
                & (im[200:880, 720:1680, 1] > 235)
                & (im[200:880, 720:1680, 2] > 235)
            ).mean()
        )
        brightness = float(im.mean())

        if state == "DISCONNECTED":
            return {
                "touchable": False,
                "state": state,
                "reason": "disconnect_dialog",
                "center_white": round(center_white, 3),
                "brightness": round(brightness, 1),
            }
        if center_white >= 0.40:
            return {
                "touchable": False,
                "state": state,
                "reason": "modal_overlay",
                "center_white": round(center_white, 3),
                "brightness": round(brightness, 1),
            }
        if brightness < 28.0:
            return {
                "touchable": False,
                "state": state,
                "reason": "dark_or_locked",
                "center_white": round(center_white, 3),
                "brightness": round(brightness, 1),
            }
        if state not in allowed_states:
            return {
                "touchable": False,
                "state": state,
                "reason": f"unexpected_state:{state}",
                "center_white": round(center_white, 3),
                "brightness": round(brightness, 1),
            }
        return {
            "touchable": True,
            "state": state,
            "reason": "ok",
            "center_white": round(center_white, 3),
            "brightness": round(brightness, 1),
        }

    def read_enemy_loot(self, image: Union[np.ndarray, Image.Image, str, Path]) -> Dict[str, int]:
        """
        Rakip köy ekranındaki Altın, İksir ve Kara İksir miktarlarını okur ve
        tanı/doğrulama bilgisini `self.last_enemy_loot_debug` içine kaydeder.
        """
        im = self.to_rgb_array(image)
        g_info = self.read_number_from_roi_detailed(
            self.crop_region(im, "enemy_gold"),
            right_aligned=False,
            include_gold_yellow=True,
            max_inter_digit_gap=16,
            max_top_y=15,
        )
        e_info = self.read_number_from_roi_detailed(
            self.crop_region(im, "enemy_elixir"),
            right_aligned=False,
            include_gold_yellow=True,
            max_inter_digit_gap=16,
            max_top_y=15,
        )
        d_info = self.read_number_from_roi_detailed(
            self.crop_region(im, "enemy_dark_elixir"),
            right_aligned=False,
            include_gold_yellow=True,
            max_inter_digit_gap=16,
            max_top_y=15,
        )
        gold = int(g_info["value"])
        elixir = int(e_info["value"])
        dark = int(d_info["value"])

        # Sol üst rakip ganimet şeridi üzerindeki artık bulut/sis oranı (temiz SCOUT: ~0.08-0.11, bulutlu: >0.24)
        loot_hud = im[90:300, 140:440]
        loot_cloud_ratio = float(
            ((loot_hud[:, :, 0] > 195) & (loot_hud[:, :, 1] > 195) & (loot_hud[:, :, 2] > 195)).mean()
        )

        # Çapraz tutarlılık: bir kaynak yüksekken diğeri olağandışı kısa (<10.000) veya 0 okunduysa
        # kırpılma/bulut şüphesi olarak işaretle (tek karede milyonluk köy atlanmasını önler)
        zero_field = (gold == 0 or elixir == 0)
        truncated_suspect = (
            (0 < gold < 10_000 and elixir >= 50_000)
            or (0 < elixir < 10_000 and gold >= 50_000)
        )
        uncertain = (
            zero_field
            or loot_cloud_ratio > 0.24
            or bool(g_info["uncertain"])
            or bool(e_info["uncertain"])
            or truncated_suspect
        )
        self.last_enemy_loot_debug = {
            "gold": g_info,
            "elixir": e_info,
            "dark_elixir": d_info,
            "loot_cloud_ratio": round(loot_cloud_ratio, 3),
            "zero_field": zero_field,
            "truncated_suspect": truncated_suspect,
            "uncertain": uncertain,
        }
        return {
            "gold": gold,
            "elixir": elixir,
            "dark_elixir": dark,
        }

    def get_enemy_loot_debug_summary(self) -> str:
        """Son rakip ganimet okumasının hane/güven/yedek-maske özetini tek satırda döndürür."""
        dbg = self.last_enemy_loot_debug
        if not dbg:
            return "ocr=yok"
        parts: List[str] = []
        for label, key in (("G", "gold"), ("E", "elixir"), ("DE", "dark_elixir")):
            info = dbg.get(key)
            if not info:
                continue
            flags = ""
            if info.get("recovered_leading_one"):
                flags += "+1"
            if info.get("used_fallback"):
                flags += "~sis"
            parts.append(f"{label}:{info['box_count']}h/{info['min_score']:.2f}{flags}")
        if dbg.get("truncated_suspect"):
            parts.append("kırpma_şüphesi")
        return " ".join(parts)

    def read_home_number_detailed(
        self,
        roi_rgb: np.ndarray,
        *,
        max_value: int = HOME_RESOURCE_MAX_GOLD_ELIXIR,
        min_confidence: float = HOME_RESOURCE_MIN_CONFIDENCE,
    ) -> Dict[str, Any]:
        """
        Ana köy sağ üst kaynak barından (`own_gold`, `own_elixir`, `own_dark_elixir`) yüksek
        güvenilirlikli sayı okur:
        - Nötr-beyaz kaynak maskesi (`preprocess_home_resource_mask`) ile Altın/İksir barı
          parlamalarından kaynaklanan hayalet rakamları engeller.
        - Standart keskin maske (`preprocess_text_mask`) ile çapraz doğrulama yapar; renkli bar
          parazitini rakama çeviren esnek bulut maskesini (`preprocess_text_mask_relaxed`) kullanmaz.
        - Fiziksel depo üst sınırını (`max_value`, örn. 30,000,000) aşan veya düşük güven skorlu
          okumaları geçersiz (`valid=False`) işaretler.
        """
        home_mask = self.preprocess_home_resource_mask(roi_rgb)
        home_boxes = self.segment_digit_boxes(home_mask, right_aligned=True)
        h_val, h_digits, h_scores = self._decode_boxes_with_scores(home_mask, home_boxes)
        h_min = min(h_scores) if h_scores else 0.0
        h_avg = (sum(h_scores) / float(len(h_scores))) if h_scores else 0.0

        strict_mask = self.preprocess_text_mask(roi_rgb)
        strict_boxes = self.segment_digit_boxes(strict_mask, right_aligned=True)
        s_val, s_digits, s_scores = self._decode_boxes_with_scores(strict_mask, strict_boxes)
        s_min = min(s_scores) if s_scores else 0.0
        s_avg = (sum(s_scores) / float(len(s_scores))) if s_scores else 0.0

        # Geçerli aday seçimi: fiziksel üst sınır içindeki daha temiz/güvenilir maskeyi tercih et
        h_in_cap = 0 < h_val <= max_value
        s_in_cap = 0 < s_val <= max_value

        if h_in_cap and s_in_cap:
            if h_val == s_val:
                val, digits, min_sc, avg_sc = h_val, h_digits, max(h_min, s_min), max(h_avg, s_avg)
            elif h_min >= s_min + 0.03:
                val, digits, min_sc, avg_sc = h_val, h_digits, h_min, h_avg
            elif s_min >= h_min + 0.03:
                val, digits, min_sc, avg_sc = s_val, s_digits, s_min, s_avg
            else:
                # Eşit güvende nötr-beyaz kaynak maskesi (bar parlamasından arındırılmış) önceliklidir
                val, digits, min_sc, avg_sc = h_val, h_digits, h_min, h_avg
        elif h_in_cap:
            val, digits, min_sc, avg_sc = h_val, h_digits, h_min, h_avg
        elif s_in_cap:
            val, digits, min_sc, avg_sc = s_val, s_digits, s_min, s_avg
        else:
            # Her iki birincil maske de 0 döndürdüyse (ör. eve dönüş / kaynak toplama parlaması),
            # yalnızca sıkı üst sınır + güven skoru koşuluyla yumuşatılmış parlama maskesini dene
            if h_val == 0 and s_val == 0:
                glow_mask = self.preprocess_home_resource_mask(roi_rgb, relaxed_glow=True)
                glow_boxes = self.segment_digit_boxes(glow_mask, right_aligned=True)
                g_val, g_digits, g_scores = self._decode_boxes_with_scores(glow_mask, glow_boxes)
                g_min = min(g_scores) if g_scores else 0.0
                g_avg = (sum(g_scores) / float(len(g_scores))) if g_scores else 0.0
                if 0 < g_val <= max_value and g_min >= float(min_confidence):
                    return {
                        "value": int(g_val),
                        "raw_value": int(g_val),
                        "digits": g_digits,
                        "box_count": len(g_digits),
                        "min_score": round(g_min, 3),
                        "avg_score": round(g_avg, 3),
                        "above_cap": False,
                        "low_confidence": False,
                        "valid": True,
                    }
            # Her iki maske de 0 veya depo üst sınırı üzerinde
            raw_val = h_val if h_val > 0 else s_val
            val = 0 if raw_val > max_value else raw_val
            digits = h_digits if h_val > 0 else s_digits
            min_sc = h_min if h_val > 0 else s_min
            avg_sc = h_avg if h_val > 0 else s_avg
            above_cap = raw_val > max_value
            return {
                "value": val,
                "raw_value": raw_val,
                "digits": digits,
                "box_count": len(digits),
                "min_score": round(min_sc, 3),
                "avg_score": round(avg_sc, 3),
                "above_cap": above_cap,
                "low_confidence": (not above_cap) and (min_sc < min_confidence),
                "valid": False,
            }

        low_conf = min_sc < float(min_confidence)
        return {
            "value": int(val),
            "raw_value": int(val),
            "digits": digits,
            "box_count": len(digits),
            "min_score": round(min_sc, 3),
            "avg_score": round(avg_sc, 3),
            "above_cap": False,
            "low_confidence": low_conf,
            "valid": (val > 0) and (not low_conf),
        }

    def read_home_resources_detailed(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        builder_menu_open: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Ana köy kaynaklarını güven skorları ve fiziksel depo üst sınırı doğrulamasıyla okur."""
        im = self.to_rgb_array(image)
        if builder_menu_open is None:
            state = self.detect_screen_state(im)
            builder_menu_open = state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")

        if builder_menu_open:
            g_box, e_box, d_box = "own_gold_bmenu", "own_elixir_bmenu", "own_dark_elixir_bmenu"
        else:
            g_box, e_box, d_box = "own_gold", "own_elixir", "own_dark_elixir"

        g_info = self.read_home_number_detailed(
            self.crop_region(im, g_box), max_value=HOME_RESOURCE_MAX_GOLD_ELIXIR
        )
        e_info = self.read_home_number_detailed(
            self.crop_region(im, e_box), max_value=HOME_RESOURCE_MAX_GOLD_ELIXIR
        )
        d_info = self.read_home_number_detailed(
            self.crop_region(im, d_box), max_value=HOME_RESOURCE_MAX_DARK_ELIXIR
        )
        result = {
            "gold": int(g_info["value"]),
            "elixir": int(e_info["value"]),
            "dark_elixir": int(d_info["value"]),
            "gold_info": g_info,
            "elixir_info": e_info,
            "dark_info": d_info,
            "gold_valid": bool(g_info["valid"]),
            "elixir_valid": bool(e_info["valid"]),
            "dark_valid": bool(d_info["valid"]),
            "valid": bool(g_info["valid"]) and bool(e_info["valid"]),
        }
        self.last_home_resources_debug = result
        return result

    def read_home_resources(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        builder_menu_open: Optional[bool] = None,
    ) -> Dict[str, int]:
        """Ana köydeki kendi Altın, İksir ve Kara İksir miktarlarımızı okur (depo üst sınırı korumalı)."""
        det = self.read_home_resources_detailed(image, builder_menu_open=builder_menu_open)
        return {
            "gold": det["gold"],
            "elixir": det["elixir"],
            "dark_elixir": det["dark_elixir"],
        }

    def read_victory_loot(self, image: Union[np.ndarray, Image.Image, str, Path]) -> Dict[str, int]:
        """Zafer / Savaş sonu ekranındaki kazanılan ganimet ('Kazancın:') değerlerini okur."""
        im = self.to_rgb_array(image)
        gold = self.read_number_from_roi(self.crop_region(im, "victory_gold"), right_aligned=True)
        elixir = self.read_number_from_roi(self.crop_region(im, "victory_elixir"), right_aligned=True)
        dark = self.read_number_from_roi(self.crop_region(im, "victory_dark_elixir"), right_aligned=True)
        return {
            "gold": gold,
            "elixir": elixir,
            "dark_elixir": dark,
        }

    @staticmethod
    def preprocess_bonus_text_mask(roi_rgb: np.ndarray) -> np.ndarray:
        """
        Savaş sonu sağ bonus kutusundaki koyu zemin üzerindeki küçük, boşluksuz/bitişik
        ('+315950', '+2336') beyaz rakamları temiz biçimde ayıran ön-işleme maskesi.
        """
        gray = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)
        bg_med = float(np.percentile(gray, 35))
        thr = max(148, min(185, int(round(bg_med + 102))))
        mx = roi_rgb.max(axis=2).astype(np.int16)
        mn = roi_rgb.min(axis=2).astype(np.int16)
        mask = ((gray >= thr) & ((mx - mn) <= 65)).astype(np.uint8) * 255
        # Yalnızca dikey 2x1 kapatma: JPEG/ölçekleme kırıklarını birleştirir, yan yana rakamları birleştirmez
        v_kernel = np.ones((2, 1), dtype=np.uint8)
        return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, v_kernel)

    def find_victory_bonus_boxes(
        self,
        im: np.ndarray,
    ) -> Optional[Dict[str, Tuple[int, int, int, int]]]:
        """
        Savaş sonu sağ bonus kartındaki Altın sikkesi ve İksir damlası ikonlarını dinamik
        olarak bulup 3 bonus satırının (`+Altın`, `+İksir`, `+Kara İksir`) tam kırpma
        kutularını hesaplar. Farklı ekran en-boy oranlarında ±50px kaymaya dayanıklıdır.
        """
        sx, sy, sw, sh = 1640, 475, 240, 190
        zone = im[sy : sy + sh, sx : sx + sw]
        zr = zone[:, :, 0].astype(np.int16)
        zg = zone[:, :, 1].astype(np.int16)
        zb = zone[:, :, 2].astype(np.int16)

        g_mask = ((zr > 165) & (zg > 125) & ((zr - zb) > 70)).astype(np.uint8)
        e_mask = ((zr > 140) & (zb > 140) & ((zr - zg) > 55)).astype(np.uint8)

        def _largest_icon(m: np.ndarray) -> Optional[Tuple[int, int, int]]:
            nl, _, st, _ = cv2.connectedComponentsWithStats(m)
            best_i, best_a = -1, 0
            for i in range(1, nl):
                a = int(st[i, cv2.CC_STAT_AREA])
                if a > best_a:
                    best_a, best_i = a, i
            if best_i < 0 or best_a < 180:
                return None
            ix = sx + int(st[best_i, cv2.CC_STAT_LEFT])
            iy = sy + int(st[best_i, cv2.CC_STAT_TOP])
            ih = int(st[best_i, cv2.CC_STAT_HEIGHT])
            return ix, iy + ih // 2, best_a

        gc = _largest_icon(g_mask)
        ec = _largest_icon(e_mask)
        if gc is None or ec is None:
            return None

        dy = ec[1] - gc[1]
        if not (42 <= dy <= 70) or abs(gc[0] - ec[0]) > 24:
            return None

        # İkonların hemen solundaki bonus kartı iç alanının koyu kahverengi/kömür renginde olduğunu doğrula
        cx1 = max(0, min(gc[0], ec[0]) - 190)
        cx2 = min(SCREEN_WIDTH, max(gc[0], ec[0]) + 28)
        cy1 = max(0, gc[1] - 48)
        cy2 = min(SCREEN_HEIGHT, ec[1] + dy + 28)
        card_roi = im[cy1:cy2, cx1:cx2]
        if card_roi.size == 0:
            return None
        cr = card_roi[:, :, 0].astype(np.int16)
        cg = card_roi[:, :, 1].astype(np.int16)
        cb = card_roi[:, :, 2].astype(np.int16)
        dark_ratio = float(
            ((cr < 90) & (cg < 90) & (cb < 90) & (np.abs(cr - cb) <= 20)).mean()
        )
        if dark_ratio < 0.45:
            return None

        x_right = min(gc[0], ec[0]) - 4
        w_box = 174
        x_left = max(0, x_right - w_box)
        h_box = 32
        return {
            "gold": (x_left, max(0, gc[1] - h_box // 2), w_box, h_box),
            "elixir": (x_left, max(0, ec[1] - h_box // 2), w_box, h_box),
            "dark_elixir": (x_left, max(0, min(SCREEN_HEIGHT - h_box, ec[1] + dy - h_box // 2)), w_box, h_box),
        }

    def _read_bonus_number_detailed(self, roi_rgb: np.ndarray) -> Dict[str, Any]:
        """
        Bonus satırındaki '+' işaretli, boşluksuz/bitişik basamaklı sayıyı okur.
        Önce koyu bonus kartına özel maskeyle (`preprocess_bonus_text_mask`) dener,
        baştaki '+' işaretini temizler; düşük güvende genel okuyucuyu yedek olarak kıyaslar.
        """
        mask = self.preprocess_bonus_text_mask(roi_rgb)
        boxes = self.segment_digit_boxes(
            mask,
            right_aligned=True,
            min_h=14,
            max_h=28,
            max_w=26,
            min_w=4,
            max_top_y=12,
        )
        # Soldaki '+' işareti bazen küçük bileşen olarak kalırsa baştan temizle
        if len(boxes) >= 2:
            med_h = float(np.median([b[3] for b in boxes[1:]]))
            if boxes[0][3] <= med_h * 0.74:
                boxes = boxes[1:]

        val, digits_str, scores = self._decode_boxes_with_scores(mask, boxes)
        avg_sc = float(np.mean(scores)) if scores else 0.0
        min_sc = float(min(scores)) if scores else 0.0
        best = {
            "value": val,
            "digits": digits_str,
            "box_count": len(scores),
            "avg_score": round(avg_sc, 3),
            "min_score": round(min_sc, 3),
            "uncertain": (len(scores) == 0 or min_sc < 0.60 or avg_sc < 0.68),
        }

        # Yedek karşılaştırma: özel maske boş veya zayıf kaldıysa genel okuyucuyu da dene
        if best["value"] == 0 or best["avg_score"] < 0.68:
            fb = self.read_number_from_roi_detailed(roi_rgb, right_aligned=True)
            if fb["value"] > 0 and (
                best["value"] == 0
                or float(fb.get("avg_score", 0.0)) > best["avg_score"] + 0.04
            ):
                return fb
        return best

    def has_victory_stars(self, image: Union[np.ndarray, Image.Image, str, Path]) -> Dict[str, Any]:
        """
        Savaş sonu (`BATTLE_END`) ekranındaki üst-orta büyük yıldız şeridinde en az 1 altın/sarı
        yıldız kazanılıp kazanılmadığını tespit eder.
        - 1+ yıldızlı zaferde parlak altın piksel sayısı yüksektir (3 yıldız ≈ 13,000+ px, 1 yıldız ≈ 3,500+ px).
        - 0 yıldızlı yenilgide yıldız yuvaları gri/koyudur (< 250 px).
        """
        try:
            im = self.to_rgb_array(image)
            roi = im[150:360, 850:1550]
            r = roi[:, :, 0].astype(np.int16)
            g = roi[:, :, 1].astype(np.int16)
            b = roi[:, :, 2].astype(np.int16)
            gold_star_px = int(((r > 210) & (g > 165) & (b < 95) & ((r - b) > 130)).sum())
            return {
                "has_star": gold_star_px >= 900,
                "gold_star_px": gold_star_px,
            }
        except Exception:
            return {"has_star": False, "gold_star_px": 0}

    def has_victory_bonus_card(self, image: Union[np.ndarray, Image.Image, str, Path]) -> bool:
        """
        Savaş sonu ekranında sağdaki lig/savaş bonusu kartının ('... Bonus:') görünür
        olup olmadığını dinamik ikon + koyu kart iç alanı doğrulamasıyla tespit eder.
        Bonus kartı yoksa (örn. 0 yıldız yenilgi) False döner.
        """
        try:
            im = self.to_rgb_array(image)
            if self.find_victory_bonus_boxes(im) is not None:
                return True

            interior = self.crop_region(im, "victory_bonus_card")
            ir = interior[:, :, 0].astype(np.int16)
            ig = interior[:, :, 1].astype(np.int16)
            ib = interior[:, :, 2].astype(np.int16)
            dark_ratio = float(
                ((ir < 88) & (ig < 88) & (ib < 88) & (np.abs(ir - ib) <= 18)).mean()
            )
            if dark_ratio < 0.48:
                return False

            g_ico = im[524:568, 1742:1792]
            gr = g_ico[:, :, 0].astype(np.int16)
            gg = g_ico[:, :, 1].astype(np.int16)
            gb = g_ico[:, :, 2].astype(np.int16)
            gold_px = int(((gr > 165) & (gg > 125) & ((gr - gb) > 70)).sum())

            e_ico = im[580:624, 1742:1792]
            er = e_ico[:, :, 0].astype(np.int16)
            eg = e_ico[:, :, 1].astype(np.int16)
            eb = e_ico[:, :, 2].astype(np.int16)
            elixir_px = int(((er > 140) & (eb > 140) & ((er - eg) > 55)).sum())

            return gold_px >= 250 or elixir_px >= 200
        except Exception:
            return False

    def read_victory_bonus(self, image: Union[np.ndarray, Image.Image, str, Path]) -> Dict[str, Any]:
        """
        Savaş sonu ekranındaki sağdaki lig/savaş bonusu ('... Bonus:' altındaki
        +Altın, +İksir, +Kara İksir) değerlerini dinamik kırpma ve bonus-özel maskeyle okur.
        Bonus kartı görünmüyorsa veya okunamıyorsa çökmeden 0 döndürür.
        """
        empty = {"gold": 0, "elixir": 0, "dark_elixir": 0, "present": False}
        try:
            im = self.to_rgb_array(image)
            dyn_boxes = self.find_victory_bonus_boxes(im)
            if dyn_boxes is not None:
                g_box = dyn_boxes["gold"]
                e_box = dyn_boxes["elixir"]
                d_box = dyn_boxes["dark_elixir"]
            else:
                if not self.has_victory_bonus_card(im):
                    return empty
                g_box = CROP_BOXES["victory_bonus_gold"]
                e_box = CROP_BOXES["victory_bonus_elixir"]
                d_box = CROP_BOXES["victory_bonus_dark_elixir"]

            g_info = self._read_bonus_number_detailed(self.crop_region(im, g_box))
            e_info = self._read_bonus_number_detailed(self.crop_region(im, e_box))
            d_info = self._read_bonus_number_detailed(self.crop_region(im, d_box))

            gold = int(g_info.get("value", 0))
            elixir = int(e_info.get("value", 0))
            dark = int(d_info.get("value", 0))

            # Mantık sınırı: geçersiz/gürültülü aşırı değerleri sıfırla
            if gold < 0 or gold > 2_000_000:
                gold = 0
            if elixir < 0 or elixir > 2_000_000:
                elixir = 0
            if dark < 0 or dark > 50_000:
                dark = 0

            # Clash of Clans lig bonusunda Altın ve İksir bonusu eşittir: biri okunamadı/belirsiz
            # iken diğeri yüksek güvenle okunduysa tek karelik bulanıklığı telafi et
            g_clean = gold > 0 and float(g_info.get("avg_score", 0.0)) >= 0.70 and not bool(g_info.get("uncertain", False))
            e_clean = elixir > 0 and float(e_info.get("avg_score", 0.0)) >= 0.70 and not bool(e_info.get("uncertain", False))
            if g_clean and (elixir == 0 or (bool(e_info.get("uncertain", False)) and elixir != gold)):
                elixir = gold
            elif e_clean and (gold == 0 or (bool(g_info.get("uncertain", False)) and gold != elixir)):
                gold = elixir

            return {
                "gold": gold,
                "elixir": elixir,
                "dark_elixir": dark,
                "present": True,
            }
        except Exception:
            return empty

    def read_victory_summary(self, image: Union[np.ndarray, Image.Image, str, Path]) -> Dict[str, Any]:
        """
        Savaş sonu ekranından ana saldırı ganimetini ('Kazancın:'), lig/savaş bonusunu
        ('... Bonus:') ve ikisinin toplamını tek yapıda döndürür.
        """
        im = self.to_rgb_array(image)
        loot = self.read_victory_loot(im)
        bonus = self.read_victory_bonus(im)
        return {
            "loot": loot,
            "bonus": bonus,
            "total": {
                "gold": int(loot["gold"]) + int(bonus["gold"]),
                "elixir": int(loot["elixir"]) + int(bonus["elixir"]),
                "dark_elixir": int(loot["dark_elixir"]) + int(bonus["dark_elixir"]),
            },
        }

    def read_builder_status(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        builder_menu_open: Optional[bool] = None,
        dimmed: bool = False,
    ) -> Tuple[int, int]:
        """Boş ve toplam inşaatçı sayısını (boş_inşaatçı, toplam_inşaatçı) olarak okur."""
        im = self.to_rgb_array(image)
        if builder_menu_open is None:
            state = self.detect_screen_state(im)
            builder_menu_open = state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")

        box_name = "builder_count_bmenu" if builder_menu_open else "builder_count_home"
        roi = self.crop_region(im, box_name)
        mask = self.preprocess_text_mask(roi, dimmed=dimmed)
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        comps: List[Tuple[int, int, int, int]] = []
        for i in range(1, num_labels):
            bx, by, bw, bh, area = stats[i]
            if bh >= 16 and area >= 40:
                comps.append((int(bx), int(by), int(bw), int(bh)))
        comps.sort(key=lambda c: c[0])
        if len(comps) >= 3:
            b_avail = comps[0]
            b_total = comps[-1]
            c_avail = mask[b_avail[1] : b_avail[1] + b_avail[3], b_avail[0] : b_avail[0] + b_avail[2]]
            c_total = mask[b_total[1] : b_total[1] + b_total[3], b_total[0] : b_total[0] + b_total[2]]
            try:
                avail = int(self.classify_digit(c_avail, b_avail[2], b_avail[3]))
                total = int(self.classify_digit(c_total, b_total[2], b_total[3]))
                return avail, total
            except ValueError:
                return 0, 0
        return 0, 0

    def find_wall_rows_in_builder_menu(
        self,
        image: Union[np.ndarray, Image.Image, str, Path],
        threshold: float = WALL_ROW_TEMPLATE_THRESHOLD,
        include_bbox: bool = False,
    ) -> List[Any]:
        """
        İnşaatçı menüsü ('Binalar ve Kahramanlar') açıkken listedeki 'Duvar x ...'
        satırlarını gri tonlamalı cv2.matchTemplate ve yerel tepe (local peak) analiziyle
        bulur.
        - include_bbox=False (varsayılan): [(center_x, center_y, skor), ...]
        - include_bbox=True: [{'center': (cx, cy), 'bbox': (bx, by, bw, bh), 'score': skor}, ...]
        """
        if self.duvar_gray_template is None:
            self.last_wall_row_best_score = 0.0
            return []
        im = self.to_rgb_array(image)
        sx, sy, sw, sh = CROP_BOXES["bmenu_search_strip"]
        strip_gray = cv2.cvtColor(im[sy : sy + sh, sx : sx + sw], cv2.COLOR_RGB2GRAY)
        res = cv2.matchTemplate(strip_gray, self.duvar_gray_template, cv2.TM_CCOEFF_NORMED)
        self.last_wall_row_best_score = float(res.max()) if res.size > 0 else 0.0

        row_max = res.max(axis=1)
        peaks: List[List[float]] = []
        for dy in range(len(row_max)):
            s = float(row_max[dy])
            if s >= threshold:
                dx = int(res[dy].argmax())
                abs_x = sx + dx
                abs_y = sy + dy
                # Sadece satır başlığı sol hizasında (1755..1820) olanları kabul et ("Laboratuvar" sonundaki "...tuvar" elenir)
                if not (1755 <= abs_x <= 1820):
                    continue
                if not peaks or abs(abs_y - peaks[-1][1]) > 45:
                    peaks.append([float(abs_x), float(abs_y), s])
                elif s > peaks[-1][2]:
                    peaks[-1] = [float(abs_x), float(abs_y), s]

        matches: List[Any] = []
        for ax, ay, sc in peaks:
            px, py = int(ax), int(ay)
            # 'Duvar' metninin sol üstü (px, py) iken satır kartı kutusu (616x96):
            bx = max(0, px - 88)
            by = max(0, py - 15)
            bw, bh = 616, 96
            bbox = (bx, by, bw, bh)
            cx = bx + bw // 2
            cy = by + bh // 2
            # İnşaat süresi olan bina satırlarını ele (Duvar satırının sağ üstünde süre/kronometre yoktur)
            ty1 = max(0, by + 12)
            ty2 = min(SCREEN_HEIGHT, by + 40)
            tx1 = max(0, bx + 405)
            tx2 = min(SCREEN_WIDTH, bx + 590)
            if ty2 > ty1 and tx2 > tx1:
                t_roi = im[ty1:ty2, tx1:tx2]
                timer_w_px = int(
                    ((t_roi[:, :, 0] > 195) & (t_roi[:, :, 1] > 195) & (t_roi[:, :, 2] > 185)).sum()
                )
                if timer_w_px >= 120:
                    continue
            if include_bbox:
                cost_info = self.read_wall_row_cost_info(im, bbox)
                matches.append(
                    {
                        "center": (cx, cy),
                        "bbox": bbox,
                        "score": round(sc, 3),
                        "cost": int(cost_info["cost"]),
                        "affordable": bool(cost_info["affordable"]),
                    }
                )
            else:
                matches.append((cx, cy, round(sc, 3)))
        return matches

    def compare_builder_menu_list(
        self,
        frame_a: Union[np.ndarray, Image.Image],
        frame_b: Union[np.ndarray, Image.Image],
    ) -> float:
        """
        İnşaatçı menüsü listesindeki iki ardışık ekran görüntüsü arasındaki
        ortalama piksel farkını (0..255) döndürür.
        Listenin sonuna gelindiğinde fark < 2.5 olur.
        """
        im_a = self.to_rgb_array(frame_a)
        im_b = self.to_rgb_array(frame_b)
        roi_a = self.crop_region(im_a, "bmenu_list_area").astype(np.int16)
        roi_b = self.crop_region(im_b, "bmenu_list_area").astype(np.int16)
        return float(np.abs(roi_a - roi_b).mean())


def run_calibration_benchmark(verbose: bool = True) -> Dict[str, Any]:
    """
    ./screenshots/calibration/ altındaki tüm görseller üzerinde doğruluk testlerini çalıştırır.
    """
    reader = GameReader()
    state_correct = 0
    state_total = 0
    enemy_correct = 0
    enemy_total = 0
    own_correct = 0
    own_total = 0
    details: List[Dict[str, Any]] = []

    if verbose:
        print("=" * 88)
        print(" LOOTINGEN - KALİBRASYON VE GÖRÜNTÜ OKUMA DOĞRULUK RAPORU")
        print("=" * 88)

    for fname in sorted(os.listdir(CALIBRATION_DIR)):
        if not fname.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        fpath = CALIBRATION_DIR / fname
        im = reader.to_rgb_array(fpath)
        detected_state = reader.detect_screen_state(im)
        expected_state = GROUND_TRUTH_STATES.get(fname, "UNKNOWN")
        state_ok = detected_state == expected_state
        state_total += 1
        if state_ok:
            state_correct += 1

        row_info: Dict[str, Any] = {
            "file": fname,
            "state": detected_state,
            "expected_state": expected_state,
            "state_ok": state_ok,
        }

        if fname in GROUND_TRUTH_ENEMY_LOOT:
            eg, ee, ed = GROUND_TRUTH_ENEMY_LOOT[fname]
            loot = reader.read_enemy_loot(im)
            g_ok = loot["gold"] == eg
            e_ok = loot["elixir"] == ee
            d_ok = loot["dark_elixir"] == ed
            enemy_total += 3
            enemy_correct += int(g_ok) + int(e_ok) + int(d_ok)
            row_info["enemy_loot"] = loot
            row_info["enemy_ok"] = g_ok and e_ok and d_ok

        if fname in GROUND_TRUTH_OWN_RESOURCES:
            og, oe, od, bm_open = GROUND_TRUTH_OWN_RESOURCES[fname]
            own = reader.read_home_resources(im, builder_menu_open=bm_open)
            og_ok = own["gold"] == og
            oe_ok = own["elixir"] == oe
            od_ok = own["dark_elixir"] == od
            own_total += 3
            own_correct += int(og_ok) + int(oe_ok) + int(od_ok)
            row_info["own_resources"] = own
            row_info["own_ok"] = og_ok and oe_ok and od_ok

        if detected_state == "BATTLE_END":
            row_info["victory_loot"] = reader.read_victory_loot(im)
        elif detected_state in ("HOME_VILLAGE", "BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
            avail, tot = reader.read_builder_status(im)
            row_info["builders"] = f"{avail}/{tot}"
            if detected_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
                row_info["wall_rows"] = reader.find_wall_rows_in_builder_menu(im)
            if detected_state == "BUILDER_MENU_WALL_SELECTED":
                row_info["upgrade_buttons"] = reader.find_wall_upgrade_buttons(im)

        details.append(row_info)

        if verbose:
            line = f"[{ 'OK' if state_ok else 'ERR' }] {fname[-36:]} | Durum: {detected_state:<26}"
            if "enemy_loot" in row_info:
                el = row_info["enemy_loot"]
                line += f" | Rakip G:{el['gold']:>9,} E:{el['elixir']:>9,} DE:{el['dark_elixir']:>6,}"
            elif "victory_loot" in row_info:
                vl = row_info["victory_loot"]
                line += f" | Zafer G:{vl['gold']:>9,} E:{vl['elixir']:>9,} DE:{vl['dark_elixir']:>6,}"
            elif "builders" in row_info:
                line += f" | İnşaatçı: {row_info['builders']}"
                if row_info.get("wall_rows"):
                    line += f" | Duvar Satırı: {len(row_info['wall_rows'])} adet"
                if row_info.get("upgrade_buttons"):
                    ub = row_info["upgrade_buttons"]
                    line += f" | Yükselt: {list(ub.keys())}"
            print(line)

    summary = {
        "state_accuracy": f"{state_correct}/{state_total} ({100.0 * state_correct / max(1, state_total):.1f}%)",
        "enemy_loot_accuracy": f"{enemy_correct}/{enemy_total} ({100.0 * enemy_correct / max(1, enemy_total):.1f}%)",
        "own_resources_accuracy": f"{own_correct}/{own_total} ({100.0 * own_correct / max(1, own_total):.1f}%)",
        "details": details,
    }

    if verbose:
        print("-" * 88)
        print(f" Ekran Durumu Doğruluğu   : {summary['state_accuracy']}")
        print(f" Rakip Ganimet Doğruluğu  : {summary['enemy_loot_accuracy']}")
        print(f" Kendi Kaynak Doğruluğu   : {summary['own_resources_accuracy']}")
        print("=" * 88)

    return summary


if __name__ == "__main__":
    run_calibration_benchmark(verbose=True)
