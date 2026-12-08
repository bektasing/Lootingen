#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Görsel Kalibrasyon ve Kırpma Doğrulama Betiği (calibrate.py)
./screenshots/calibration/ altındaki tüm ekran görüntülerini (18 adet) tarar,
her ekran durumuna uygun kırpma kutularını (x, y, w, h), tıklama hedeflerini
ve okunan OCR değerlerini görselleştirerek ./debug_crops/ klasörüne kaydeder.
"""

import os
import sys

# Sanal ortam (.venv) otomatik geçiş desteği
if not getattr(sys, "frozen", False):
    _VENV_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "bin", "python")
    if os.path.exists(_VENV_PY) and os.path.realpath(sys.executable) != os.path.realpath(_VENV_PY):
        os.execv(_VENV_PY, [_VENV_PY] + sys.argv)

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from config import (
    BUTTON_COORDS,
    CALIBRATION_DIR,
    CROP_BOXES,
    DEBUG_CROPS_DIR,
    TROOP_DEPLOY_POINTS,
    TROOP_SLOTS,
)
from reader import GameReader, run_calibration_benchmark

# Duruma göre çizilecek aktif kırpma kutuları ve tıklama noktaları
STATE_RELEVANT_BOXES: Dict[str, List[str]] = {
    "SCOUT": [
        "enemy_loot_header",
        "enemy_gold",
        "enemy_elixir",
        "enemy_dark_elixir",
        "own_gold",
        "own_elixir",
        "own_dark_elixir",
        "btn_next",
        "btn_end_battle",
    ],
    "BATTLE_ACTIVE": [
        "enemy_gold",
        "enemy_elixir",
        "enemy_dark_elixir",
        "own_gold",
        "own_elixir",
        "own_dark_elixir",
        "btn_end_battle",
    ],
    "BATTLE_END": [
        "victory_gold",
        "victory_elixir",
        "victory_dark_elixir",
        "btn_return_home",
    ],
    "HOME_VILLAGE": [
        "own_gold",
        "own_elixir",
        "own_dark_elixir",
        "builder_count_home",
        "btn_builder_icon",
        "btn_home_attack",
        "btn_home_build",
    ],
    "BUILDER_MENU": [
        "own_gold_bmenu",
        "own_elixir_bmenu",
        "own_dark_elixir_bmenu",
        "builder_count_bmenu",
        "bmenu_header",
        "bmenu_close_x",
        "bmenu_list_area",
        "bmenu_search_strip",
    ],
    "BUILDER_MENU_WALL_SELECTED": [
        "own_gold_bmenu",
        "own_elixir_bmenu",
        "own_dark_elixir_bmenu",
        "builder_count_bmenu",
        "bmenu_header",
        "bmenu_close_x",
        "bmenu_search_strip",
        "wall_btn_info",
        "wall_btn_row",
        "wall_btn_more",
        "wall_btn_upgrade_gold",
        "wall_btn_upgrade_elixir",
        "wall_btn_upgrade_ring",
    ],
    "WALL_CONFIRM_MODAL": [
        "wall_modal_confirm",
        "wall_modal_close_x",
    ],
    "ATTACK_MENU": [
        "attack_menu_find",
        "builder_count_home",
    ],
    "ARMY_MODAL": [
        "army_modal_attack",
    ],
    "SEARCHING": [
        "searching_clouds",
    ],
}

STATE_RELEVANT_BUTTONS: Dict[str, List[str]] = {
    "SCOUT": ["next_village", "end_battle"],
    "BATTLE_ACTIVE": ["end_battle"],
    "BATTLE_END": ["return_home"],
    "HOME_VILLAGE": ["home_attack", "builder_menu_open", "home_build"],
    "BUILDER_MENU": ["builder_menu_close"],
    "BUILDER_MENU_WALL_SELECTED": [
        "wall_upgrade_gold",
        "wall_upgrade_elixir",
        "wall_upgrade_ring",
        "builder_menu_close",
    ],
    "WALL_CONFIRM_MODAL": ["wall_confirm_okay", "wall_confirm_close"],
    "ATTACK_MENU": ["find_match"],
    "ARMY_MODAL": ["confirm_attack"],
    "SEARCHING": [],
}


def draw_label_box(
    canvas_bgr: np.ndarray,
    box: Tuple[int, int, int, int],
    label: str,
    color_bgr: Tuple[int, int, int] = (0, 255, 128),
    thickness: int = 2,
) -> None:
    """Görüntü üzerine kutu ve okunaklı etiket arka planı çizer."""
    x, y, w, h = box
    cv2.rectangle(canvas_bgr, (x, y), (x + w, y + h), color_bgr, thickness)
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.52
    t_thick = 1
    (tw, th), _ = cv2.getTextSize(label, font, scale, t_thick)
    ly = max(th + 6, y - 4)
    cv2.rectangle(canvas_bgr, (x, ly - th - 6), (x + tw + 8, ly + 2), (18, 22, 28), -1)
    cv2.rectangle(canvas_bgr, (x, ly - th - 6), (x + tw + 8, ly + 2), color_bgr, 1)
    cv2.putText(canvas_bgr, label, (x + 4, ly - 3), font, scale, (255, 255, 255), t_thick, cv2.LINE_AA)


def draw_target_point(
    canvas_bgr: np.ndarray,
    pt: Tuple[int, int],
    label: str,
    color_bgr: Tuple[int, int, int] = (0, 140, 255),
) -> None:
    """Tıklama koordinatını nişangah (crosshair) olarak çizer."""
    px, py = pt
    cv2.circle(canvas_bgr, (px, py), 14, color_bgr, 2, cv2.LINE_AA)
    cv2.circle(canvas_bgr, (px, py), 3, (0, 0, 255), -1, cv2.LINE_AA)
    cv2.line(canvas_bgr, (px - 20, py), (px + 20, py), color_bgr, 1, cv2.LINE_AA)
    cv2.line(canvas_bgr, (px, py - 20), (px, py + 20), color_bgr, 1, cv2.LINE_AA)
    cv2.putText(
        canvas_bgr,
        label,
        (px + 16, py + 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        color_bgr,
        2,
        cv2.LINE_AA,
    )


def save_crop_comparison(
    roi_rgb: np.ndarray,
    mask: np.ndarray,
    title: str,
    out_path: Path,
) -> np.ndarray:
    """
    Kırpılan orijinal RGB bölgeyi ve ön işlenmiş siyah-beyaz rakam maskesini
    alt alta/yan yana birleştirip başlığıyla kaydeder.
    """
    h, w = roi_rgb.shape[:2]
    roi_bgr = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2BGR)
    mask_bgr = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)

    # Rakam kutularını mask_bgr üzerinde yeşil çerçeveyle göster
    boxes = GameReader.segment_digit_boxes(mask, right_aligned=("own" in title or "victory" in title))
    for bx, by, bw, bh in boxes:
        cv2.rectangle(mask_bgr, (bx, by), (bx + bw, by + bh), (0, 255, 0), 1)

    target_w = max(320, w * 2)
    scale = target_w / float(w)
    target_h = max(36, int(h * scale))

    top_resized = cv2.resize(roi_bgr, (target_w, target_h), interpolation=cv2.INTER_NEAREST)
    bot_resized = cv2.resize(mask_bgr, (target_w, target_h), interpolation=cv2.INTER_NEAREST)

    header = np.full((30, target_w, 3), (24, 28, 36), dtype=np.uint8)
    cv2.putText(
        header,
        title,
        (8, 21),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (0, 230, 180),
        1,
        cv2.LINE_AA,
    )

    combined = np.vstack([header, top_resized, bot_resized])
    cv2.imwrite(str(out_path), combined)
    return combined


def generate_calibration_outputs() -> Dict[str, Any]:
    """
    ./screenshots/calibration/ içindeki tüm görselleri işler ve ./debug_crops/
    altına doğrulama görsellerini üretir.
    """
    empty_report: Dict[str, Any] = {
        "state_accuracy": "0/0 (0.0%)",
        "enemy_loot_accuracy": "0/0 (0.0%)",
        "own_resources_accuracy": "0/0 (0.0%)",
        "details": [],
    }
    if not CALIBRATION_DIR.is_dir():
        print(f"[!] Kalibrasyon klasörü bulunamadı: {CALIBRATION_DIR}")
        return empty_report

    image_files = sorted(
        f
        for f in os.listdir(CALIBRATION_DIR)
        if f.lower().endswith((".jpg", ".jpeg", ".png"))
    )
    if not image_files:
        print(f"[!] Kalibrasyon klasöründe ekran görüntüsü bulunamadı: {CALIBRATION_DIR}")
        return empty_report

    reader = GameReader()
    DEBUG_CROPS_DIR.mkdir(parents=True, exist_ok=True)
    annotated_dir = DEBUG_CROPS_DIR / "annotated"
    crops_dir = DEBUG_CROPS_DIR / "crops"
    annotated_dir.mkdir(parents=True, exist_ok=True)
    crops_dir.mkdir(parents=True, exist_ok=True)

    all_ocr_strips: List[np.ndarray] = []
    annotated_thumbs: List[np.ndarray] = []

    print(f"[*] Kalibrasyon klasöründe {len(image_files)} adet ekran görüntüsü bulundu.")
    print(f"[*] Doğrulama çıktıları '{DEBUG_CROPS_DIR}' dizinine üretiliyor...\n")

    for idx, fname in enumerate(image_files, start=1):
        fpath = CALIBRATION_DIR / fname
        im_rgb = reader.to_rgb_array(fpath)
        canvas_bgr = cv2.cvtColor(im_rgb, cv2.COLOR_RGB2BGR)

        state = reader.detect_screen_state(im_rgb)
        per_img_crop_dir = crops_dir / f"{idx:02d}_{state}"
        per_img_crop_dir.mkdir(parents=True, exist_ok=True)

        # 1. Duruma özel OCR okumaları
        enemy_loot = {}
        own_res = {}
        victory_loot = {}
        builders = (0, 0)
        wall_rows: List[Tuple[int, int, float]] = []

        if state in ("SCOUT", "BATTLE_ACTIVE"):
            enemy_loot = reader.read_enemy_loot(im_rgb)
            own_res = reader.read_home_resources(im_rgb, builder_menu_open=False)
            for k in ("enemy_gold", "enemy_elixir", "enemy_dark_elixir"):
                roi = reader.crop_region(im_rgb, k)
                mask = reader.preprocess_text_mask(roi)
                val = enemy_loot[k.replace("enemy_", "")]
                strip = save_crop_comparison(
                    roi,
                    mask,
                    f"#{idx:02d} {k}: {val:,}",
                    per_img_crop_dir / f"{k}_{val}.png",
                )
                all_ocr_strips.append(strip)
        if state in ("HOME_VILLAGE", "BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
            bm_open = state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")
            own_res = reader.read_home_resources(im_rgb, builder_menu_open=bm_open)
            builders = reader.read_builder_status(im_rgb, builder_menu_open=bm_open)
            b_box = "builder_count_bmenu" if bm_open else "builder_count_home"
            b_roi = reader.crop_region(im_rgb, b_box)
            b_mask = reader.preprocess_text_mask(b_roi)
            strip = save_crop_comparison(
                b_roi,
                b_mask,
                f"#{idx:02d} builders: {builders[0]}/{builders[1]}",
                per_img_crop_dir / f"builders_{builders[0]}_{builders[1]}.png",
            )
            all_ocr_strips.append(strip)

            for k_base in ("gold", "elixir", "dark_elixir"):
                box_key = f"own_{k_base}_bmenu" if bm_open else f"own_{k_base}"
                roi = reader.crop_region(im_rgb, box_key)
                mask = reader.preprocess_text_mask(roi)
                val = own_res[k_base]
                strip = save_crop_comparison(
                    roi,
                    mask,
                    f"#{idx:02d} {box_key}: {val:,}",
                    per_img_crop_dir / f"{box_key}_{val}.png",
                )
                if idx in (1, 10, 11, 18):
                    all_ocr_strips.append(strip)

        if state == "BATTLE_END":
            victory_loot = reader.read_victory_loot(im_rgb)
            for k in ("victory_gold", "victory_elixir", "victory_dark_elixir"):
                roi = reader.crop_region(im_rgb, k)
                mask = reader.preprocess_text_mask(roi)
                val = victory_loot[k.replace("victory_", "")]
                strip = save_crop_comparison(
                    roi,
                    mask,
                    f"#{idx:02d} {k}: {val:,}",
                    per_img_crop_dir / f"{k}_{val}.png",
                )
                all_ocr_strips.append(strip)

        if state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
            wall_rows = reader.find_wall_rows_in_builder_menu(im_rgb)

        # 2. İlgili tüm kırpma kutularını kaydet ve tam ekran görsel üzerine çiz
        relevant_boxes = STATE_RELEVANT_BOXES.get(state, list(CROP_BOXES.keys()))
        for box_name in relevant_boxes:
            box = CROP_BOXES[box_name]
            roi = reader.crop_region(im_rgb, box)
            cv2.imwrite(
                str(per_img_crop_dir / f"box_{box_name}.png"),
                cv2.cvtColor(roi, cv2.COLOR_RGB2BGR),
            )

            label = box_name
            color = (0, 230, 118)
            if box_name == "enemy_gold":
                label = f"Enemy Gold: {enemy_loot.get('gold', 0):,}"
                color = (0, 215, 255)
            elif box_name == "enemy_elixir":
                label = f"Enemy Elixir: {enemy_loot.get('elixir', 0):,}"
                color = (255, 80, 255)
            elif box_name == "enemy_dark_elixir":
                label = f"Enemy DE: {enemy_loot.get('dark_elixir', 0):,}"
                color = (200, 180, 180)
            elif box_name in ("own_gold", "own_gold_bmenu"):
                label = f"Own Gold: {own_res.get('gold', 0):,}"
                color = (0, 215, 255)
            elif box_name in ("own_elixir", "own_elixir_bmenu"):
                label = f"Own Elixir: {own_res.get('elixir', 0):,}"
                color = (255, 80, 255)
            elif box_name in ("own_dark_elixir", "own_dark_elixir_bmenu"):
                label = f"Own DE: {own_res.get('dark_elixir', 0):,}"
                color = (200, 180, 180)
            elif box_name in ("builder_count_home", "builder_count_bmenu"):
                label = f"Builders: {builders[0]}/{builders[1]}"
                color = (0, 255, 180)
            elif box_name.startswith("victory_"):
                rk = box_name.replace("victory_", "")
                label = f"Won {rk}: {victory_loot.get(rk, 0):,}"
                color = (0, 255, 200)

            draw_label_box(canvas_bgr, box, label, color_bgr=color, thickness=2)

        # 3. Asker barı slotlarını ve asker bırakma noktalarını SCOUT / BATTLE_ACTIVE ekranında çiz
        if state in ("SCOUT", "BATTLE_ACTIVE"):
            for slot_name, sbox in TROOP_SLOTS.items():
                short_name = slot_name.replace("slot_", "S")
                draw_label_box(canvas_bgr, sbox, short_name, color_bgr=(255, 190, 0), thickness=2)
            for pt_idx, pt in enumerate(TROOP_DEPLOY_POINTS[:8], start=1):
                cv2.circle(canvas_bgr, pt, 8, (0, 165, 255), -1)
                cv2.putText(
                    canvas_bgr,
                    f"D{pt_idx}",
                    (pt[0] + 10, pt[1] + 4),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.42,
                    (0, 200, 255),
                    1,
                    cv2.LINE_AA,
                )

        # 4. İnşaatçı menüsünde tespit edilen "Duvar x ..." satırlarını işaretle
        for wx, wy, wscore in wall_rows:
            draw_target_point(
                canvas_bgr,
                (wx, wy),
                f"DUVAR SATIRI (skor={wscore:.2f})",
                color_bgr=(0, 255, 255),
            )

        # 5. Duruma uygun tıklama hedeflerini (crosshair) çiz
        for btn_name in STATE_RELEVANT_BUTTONS.get(state, []):
            pt = BUTTON_COORDS[btn_name]
            draw_target_point(canvas_bgr, pt, f"TAP:{btn_name}", color_bgr=(60, 140, 255))

        # 6. Üst bilgi bandı ekle
        banner = f"#{idx:02d} | {fname} | STATE: {state}"
        cv2.rectangle(canvas_bgr, (0, 0), (1260, 36), (15, 18, 24), -1)
        cv2.putText(
            canvas_bgr,
            banner,
            (12, 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.66,
            (0, 240, 160),
            2,
            cv2.LINE_AA,
        )

        out_annotated = annotated_dir / f"{idx:02d}_{state}_{fname}"
        cv2.imwrite(str(out_annotated), canvas_bgr)
        # Ayrıca debug_crops kök dizinine hızlı bakış için kaydet
        cv2.imwrite(str(DEBUG_CROPS_DIR / f"{idx:02d}_{state}.jpg"), canvas_bgr)

        thumb = cv2.resize(canvas_bgr, (600, 270), interpolation=cv2.INTER_AREA)
        annotated_thumbs.append(thumb)

    # 7. Tüm OCR kırpma şeritlerini tek bir doğrulama posterinde (ocr_crops_sheet.jpg) birleştir
    if all_ocr_strips:
        max_w = max(s.shape[1] for s in all_ocr_strips)
        padded_strips = []
        for s in all_ocr_strips:
            sh, sw = s.shape[:2]
            if sw < max_w:
                pad = np.full((sh, max_w - sw, 3), (18, 20, 26), dtype=np.uint8)
                s = np.hstack([s, pad])
            padded_strips.append(s)

        # 3 sütunlu tablo halinde diz
        cols = 3
        while len(padded_strips) % cols != 0:
            blank = np.full_like(padded_strips[0], (18, 20, 26))
            padded_strips.append(blank)

        rows_list = []
        for r in range(0, len(padded_strips), cols):
            row_h = max(x.shape[0] for x in padded_strips[r : r + cols])
            row_cells = []
            for cell in padded_strips[r : r + cols]:
                ch, cw = cell.shape[:2]
                if ch < row_h:
                    pad = np.full((row_h - ch, cw, 3), (18, 20, 26), dtype=np.uint8)
                    cell = np.vstack([cell, pad])
                row_cells.append(cell)
            rows_list.append(np.hstack(row_cells))
        ocr_sheet = np.vstack(rows_list)
        cv2.imwrite(str(DEBUG_CROPS_DIR / "ocr_crops_sheet.jpg"), ocr_sheet)

    # 8. Tüm 18 ekran görüntüsünün işaretlenmiş özet ızgarasını (calibration_overview_grid.jpg) kaydet
    if annotated_thumbs:
        grid_cols = 3
        while len(annotated_thumbs) % grid_cols != 0:
            annotated_thumbs.append(np.zeros_like(annotated_thumbs[0]))
        grid_rows = [
            np.hstack(annotated_thumbs[i : i + grid_cols])
            for i in range(0, len(annotated_thumbs), grid_cols)
        ]
        grid_img = np.vstack(grid_rows)
        cv2.imwrite(str(DEBUG_CROPS_DIR / "calibration_overview_grid.jpg"), grid_img)

    # 9. Benchmark raporunu çalıştır ve JSON olarak kaydet
    report = run_calibration_benchmark(verbose=True)
    report_path = DEBUG_CROPS_DIR / "calibration_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4, ensure_ascii=False)

    print(f"\n[+] Tüm doğrulama görselleri ve kırpmalar '{DEBUG_CROPS_DIR}' içine kaydedildi:")
    print(f"    - Tam ekran işaretli görseller : {annotated_dir} (ve debug_crops/01..18_*.jpg)")
    print(f"    - Alt bölge kırpmaları         : {crops_dir}")
    print(f"    - Toplu OCR doğrulama posteri  : {DEBUG_CROPS_DIR / 'ocr_crops_sheet.jpg'}")
    print(f"    - 18 Ekran genel özet tablosu  : {DEBUG_CROPS_DIR / 'calibration_overview_grid.jpg'}")
    print(f"    - JSON Kalibrasyon Raporu      : {report_path}")
    return report


def main() -> int:
    """Kalibrasyon çıktı üretimini CLI üzerinden çalıştırır."""
    generate_calibration_outputs()
    return 0


if __name__ == "__main__":
    main()
