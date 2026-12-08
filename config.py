#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Clash of Clans Otomasyon Konfigürasyon Modülü (config.py)
Ekran çözünürlüğü (2400x1080), kırpma bölgeleri (x, y, w, h),
tıklama koordinatları, dış sınır asker bırakma noktaları, ganimet/duvar eşikleri
ve kalıcı JSON ayar yönetimi.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from runtime_paths import get_bundle_dir, get_data_dir

# Uygulamanın tekil sürüm kaynağı: pencere başlığı, sidebar rozeti, komut paleti ve loglar bunu kullanır.
APP_VERSION: str = "2.4"
APP_VERSION_LABEL: str = f"v{APP_VERSION}"

BASE_DIR = get_bundle_dir()
DATA_DIR = get_data_dir()
SETTINGS_FILE = DATA_DIR / "settings.json"
SESSIONS_FILE = DATA_DIR / "sessions.json"
CALIBRATION_DIR = BASE_DIR / "screenshots" / "calibration"
WALL_UPGRADE_SCREENSHOTS_DIR = BASE_DIR / "screenshots" / "wall_upgrade"
DEBUG_CROPS_DIR = DATA_DIR / "debug_crops"
DEBUG_LIVE_DIR = DATA_DIR / "debug_live"

# Şablon Eşleştirme (cv2.matchTemplate) Minimum Güven Eikleri
WALL_ROW_TEMPLATE_THRESHOLD: float = 0.78
WALL_YUKSELT_TEMPLATE_THRESHOLD: float = 0.72
WALL_ONAYLA_TEMPLATE_THRESHOLD: float = 0.75
SPEED_4X_TEMPLATE_THRESHOLD: float = 0.78

# Referans Ekran Çözünürlüğü (Yatay / Landscape)
SCREEN_WIDTH = 2400
SCREEN_HEIGHT = 1080

# Headless scrcpy Video Akışı ve USB Watchdog Parametreleri (10–15 FPS, düşük bitrate, doğal çözünürlük)
SCRCPY_MAX_FPS: int = 15
SCRCPY_BIT_RATE: int = 2_000_000
SCRCPY_RECONNECT_COOLDOWN_SEC: float = 20.0
WATCHDOG_STALE_FRAME_TIMEOUT_SEC: float = 7.0    # scrcpy 6–8 sn taze kare vermezse sağlık kontrolü/kurtarma (sn)
WATCHDOG_RECONNECT_POLL_SEC: float = 1.5         # USB kopmasında adb devices yoklama aralığı (sn)
WATCHDOG_POST_RECONNECT_SETTLE_SEC: float = 1.2  # Cihaz dönüşü sonrası odak/bildirim temizleme beklemesi (sn)

# ============================================================================
# KIRPMA KUTULARI (CROP BOXES) -> (x, y, w, h)
# ./screenshots/calibration/ altındaki 2400x1080 ekran görüntülerinden
# piksel hassasiyetiyle kalibre edilmiştir.
# ============================================================================
CROP_BOXES: Dict[str, Tuple[int, int, int, int]] = {
    # Rakip Köy "Mevcut Ganimet" Alanları (Sol Üst — 7-8 haneli milyonluk ve 2x/3x köyler için)
    "enemy_loot_header": (180, 102, 198, 24),
    "enemy_gold": (180, 134, 224, 38),
    "enemy_elixir": (180, 195, 224, 38),
    "enemy_dark_elixir": (180, 258, 166, 36),

    # Ana Köy ve Savaş Ekranı Kendi Kaynaklarımız (Sağ Üst - Normal Görünüm)
    "own_gold": (1980, 42, 248, 28),
    "own_elixir": (1980, 116, 248, 28),
    "own_dark_elixir": (1980, 190, 248, 28),

    # İnşaatçı Menüsü Açıkken Kaydırılmış Kendi Kaynaklarımız (Orta-Sağ Üst)
    "own_gold_bmenu": (1330, 42, 248, 28),
    "own_elixir_bmenu": (1330, 116, 248, 28),
    "own_dark_elixir_bmenu": (1330, 190, 248, 28),

    # İnşaatçı Sayacı ("1/6", "1/5")
    "builder_count_home": (2105, 815, 80, 32),
    "builder_count_bmenu": (1715, 1008, 75, 28),

    # Zafer / Savaş Sonu Ekranı Kazanılan Ganimet ("Kazancın:")
    "victory_gold": (1010, 477, 232, 37),
    "victory_elixir": (1010, 549, 232, 37),
    "victory_dark_elixir": (1010, 620, 232, 37),

    # Zafer / Savaş Sonu Ekranı Sağdaki Lig / Savaş Bonusu ("... Bonus:")
    "victory_bonus_card": (1565, 450, 245, 240),       # Bonus kartı koyu iç alanı (varlık doğrulaması)
    "victory_bonus_gold": (1580, 530, 168, 30),        # "+315950" Altın bonusu
    "victory_bonus_elixir": (1580, 585, 168, 30),      # "+315950" İksir bonusu
    "victory_bonus_dark_elixir": (1580, 639, 168, 30), # "+2336" Kara İksir bonusu

    # Ekran Durumu (State) Algılama ve Buton Doğrulama Bölgeleri
    "btn_next": (1988, 735, 315, 132),           # "İleri 1700" butonu (Sağ Alt)
    "btn_next_icon": (2005, 750, 95, 95),        # "İleri" butonu sol büyüteç ikonu (fiyattan bağımsız)
    "btn_end_battle": (108, 804, 228, 76),       # "Savaşı Bitir" / "Teslim Ol" (Sol Alt)
    "btn_speed": (2179, 587, 118, 122),          # Savaş son 1 dk 1x/4x hız butonu referans kutusu
    "btn_speed_search_area": (2060, 500, 290, 240),  # Sağ orta 4x hız butonu arama alanı
    "btn_return_home": (1075, 875, 250, 108),    # "Eve Dön" butonu (Zafer ekranı Orta Alt)
    "btn_home_attack": (112, 860, 202, 198),     # Ana Köy "Savaş" butonu (Sol Alt - Tam Kutu)
    "btn_home_attack_label": (125, 995, 175, 55),# Ana Köy "Savaş" yazı şeridi (Yıldız bonusu sandığından bağımsız)
    "btn_home_build": (2088, 862, 200, 196),     # Ana Köy "İnşa Et" butonu (Sağ Alt)
    "btn_builder_icon": (2100, 770, 90, 82),     # Ana Köy İnşaatçı İkonu (1/6 Goblin)
    "bmenu_header": (1850, 10, 290, 60),         # "Binalar ve Kahramanlar" Başlığı
    "bmenu_close_x": (2244, 14, 58, 56),         # İnşaatçı Menüsü Kapatma (X)
    "bmenu_list_area": (1685, 85, 630, 855),     # İnşaatçı Menüsü Kaydırılabilir Liste (en alt satırı da kapsar)
    "bmenu_search_strip": (1770, 85, 125, 855),  # "Duvar" metni arama şeridi
    "wall_btn_info": (222, 770, 170, 170),       # Duvar "Bilgi"
    "wall_btn_row": (432, 770, 170, 170),        # Duvar "Sıra Seç"
    "wall_btn_more": (642, 770, 170, 170),       # Duvar "Daha Fazlasını Yükselt"
    "wall_btn_upgrade_gold": (853, 770, 170, 170),   # Duvar Altın ile "Yükselt" (wall_upgrade/ tek sıra)
    "wall_btn_upgrade_elixir": (1062, 770, 170, 170), # Duvar İksir ile "Yükselt" (wall_upgrade/ tek sıra)
    "wall_btn_upgrade_ring": (1272, 770, 170, 170),   # Duvar Yüzük ile "Yükselt" (wall_upgrade/ tek sıra)
    "wall_upgrade_search_bar": (250, 740, 1450, 325), # Alt "Yükselt" butonları şablon arama alanı (hem tek hem çift sıra)
    "wall_confirm_search_area": (1200, 780, 750, 280), # Onay penceresi "Onayla" şablon arama alanı
    "wall_modal_confirm": (1432, 875, 306, 130), # Duvar Yükseltme "Onayla" butonu
    "wall_modal_close_x": (1895, 42, 73, 72),    # Duvar Modalı Kapatma (X)
    "attack_menu_find": (160, 735, 440, 134),    # Çok Oyunculu "Eşleşme Bul" butonu
    "army_modal_attack": (1768, 918, 374, 88),   # Ordum "Saldır!" butonu
    "searching_clouds": (990, 420, 420, 210),    # "Rakip aranıyor..." büyüteç/bulut alanı
    "disconnect_dialog_search": (420, 220, 1620, 620),  # "Bağlantı koptu" sistem/oyun diyalog arama alanı
    "disconnect_retry_btn": (590, 620, 310, 80),        # "TEKRAR DENE" buton yedek kutusu
    "battle_stars_strip": (2050, 715, 290, 65),         # Savaş içi sağ alt "Toplam Hasar" üstü yıldız şeridi
    "surrender_confirm_search": (1220, 610, 380, 180),  # "Teslim Ol / Savaşı Bitir" onay penceresi yeşil "Tamam" arama alanı (x=1220..1600, y=610..790)
    "surrender_cancel_search": (790, 610, 400, 180),    # Onay penceresi sol turuncu "İptal / Cancel" doğrulama alanı
    "surrender_modal_body": (800, 380, 800, 215),       # Onay penceresi beyaz/açık-gri gövde doğrulama alanı
    "surrender_modal_gutter": (1175, 625, 50, 145),     # "İptal" ve "Tamam" arasındaki beyaz modal çerçeve şeridi
}

# ============================================================================
# ASKER / KAHRAMAN / BÜYÜ BAR SLOTLARI -> (x, y, w, h)
# ============================================================================
TROOP_SLOTS: Dict[str, Tuple[int, int, int, int]] = {
    "slot_1_main_troop": (538, 929, 105, 132),   # Ejderha x16
    "slot_2_siege": (679, 929, 105, 132),        # Kuşatma Makinesi
    "slot_3_hero_1": (803, 929, 105, 132),       # Minyon Prens
    "slot_4_hero_2": (919, 929, 105, 132),       # Ejderha Kahraman
    "slot_5_hero_3": (1035, 929, 105, 132),      # Barbar Kral
    "slot_6_hero_4": (1151, 929, 105, 132),      # Okçu Kraliçe
    "slot_7_spell_1": (1285, 929, 105, 132),     # Öfke Büyüsü x5
    "slot_8_spell_2": (1401, 929, 105, 132),     # Dondurma Büyüsü x1
}

# Geçici Etkinlik Askeri Modu (Buz Yetisi x30 + Ejderha x16) — +1 Slot Kaydırma Sabitleri
# Gerçek 2400x1080 etkinlik ekran görüntülerinden kalibre edilen komşu slot adımı: 116 px
EVENT_TROOP_SLOT_STEP_PX: int = 116
EVENT_TROOP_COUNT: int = 30
EVENT_TROOP_DEPLOY_TARGET_MIN_SEC: float = 2.5
EVENT_TROOP_DEPLOY_TARGET_MAX_SEC: float = 3.5
EVENT_TROOP_SLOT_1_BOX: Tuple[int, int, int, int] = TROOP_SLOTS["slot_1_main_troop"]
EVENT_TROOP_SLOT_2_BOX: Tuple[int, int, int, int] = (
    TROOP_SLOTS["slot_1_main_troop"][0] + EVENT_TROOP_SLOT_STEP_PX,
    TROOP_SLOTS["slot_1_main_troop"][1],
    TROOP_SLOTS["slot_1_main_troop"][2],
    TROOP_SLOTS["slot_1_main_troop"][3],
)

# ============================================================================
# TIKLAMA KOORDİNATLARI (BUTTON COORDINATES) -> (x, y) merkez noktaları
# ============================================================================
BUTTON_COORDS: Dict[str, Tuple[int, int]] = {
    "next_village": (2145, 801),         # "İleri 1700"
    "end_battle": (222, 842),            # "Savaşı Bitir" / "Teslim Ol"
    "speed_4x": (2238, 648),             # Savaş son 1 dk 4x hız butonu yedek merkezi
    "return_home": (1200, 929),          # Zafer ekranı "Eve Dön"
    "home_attack": (213, 959),           # Ana köy "Savaş"
    "home_build": (2188, 960),           # Ana köy "İnşa Et"
    "builder_menu_open": (2145, 811),    # Ana köy "1/6" İnşaatçı İkonu
    "builder_menu_close": (2273, 42),    # İnşaatçı menüsü sağ üst "X"
    "wall_upgrade_gold": (938, 855),     # Duvar Altın ile "Yükselt" yedek merkez (screenshots/wall_upgrade/)
    "wall_upgrade_elixir": (1147, 855),  # Duvar İksir ile "Yükselt" yedek merkez (screenshots/wall_upgrade/)
    "wall_upgrade_ring": (1357, 855),    # Duvar Yüzük ile "Yükselt" yedek merkez (screenshots/wall_upgrade/)
    "wall_confirm_okay": (1585, 940),    # Duvar onay penceresi "Onayla" yedek merkez (screenshots/wall_upgrade/)
    "wall_confirm_close": (1931, 78),    # Duvar onay penceresi "X"
    "find_match": (380, 802),            # "Eşleşme Bul"
    "confirm_attack": (1955, 962),       # Ordum penceresi "Saldır!"
    "safe_grass_tap": (450, 180),        # Seçimi kaldırmak için güvenli boş alan
    "disconnect_retry": (740, 659),      # "Bağlantı koptu" -> "TEKRAR DENE" yedek merkez
    "surrender_confirm_ok": (1410, 698), # "Savaşı bitir / Teslim ol" onay penceresi yeşil "Tamam" yedek merkez
    "star_bonus_claim": (1200, 852),     # "Yıldız Bonusu alındı!" modalı yeşil "Al / Claim" butonu merkezi
    "star_bonus_chest_tap": (1200, 540), # 4 vuruşluk sandık/oklava ödül ekranı merkez tıklama noktası
}

# Yıldız Bonusu & Sandık Açma Kurtarma Parametreleri
STAR_BONUS_CHEST_TAP_INTERVAL_MIN_SEC: float = 0.75
STAR_BONUS_CHEST_TAP_INTERVAL_MAX_SEC: float = 0.88
STAR_BONUS_CHEST_MAX_TAPS: int = 12

# İnşaatçı Menüsü Kontrollü (Zero-Fling) Kaydırma Koordinatları (x1, y1, x2, y2, duration_ms)
# Liste paneli x=1670..2399; güvenli iç kaydırma ekseni kenarlardan uzak [1860..2140] orta gövdeye sabitlenir.
BUILDER_MENU_SAFE_X_MIN: int = 1860
BUILDER_MENU_SAFE_X_MAX: int = 2140
BUILDER_MENU_SAFE_X_CENTER: int = 2000
BUILDER_MENU_SWIPE_UP: Tuple[int, int, int, int, int] = (2000, 820, 2000, 240, 560)
BUILDER_MENU_MAX_SCROLLS: int = 28
WALL_MENU_REOPEN_MAX_ATTEMPTS: int = 3
WALL_MAX_CONSECUTIVE_FAILURES: int = 3
WALL_SAFETY_MAX_BATCH: int = 50

ZOOM_OUT_MAX_ATTEMPTS: int = 2               # Tek saldırı içinde görsel doğrulamalı zoom deneme sayısı
# Pinch-Zoom sonrası kamerayı köyün ÜST tarafına (kuzey cephesine) odaklayan kaydırma (x1, y1, x2, y2, ms)
# Not: Dokunmatik ekranda parmağı yukarıdan aşağı çekmek kamerayı köyün üstüne kaydırır.
POST_ZOOM_PAN_TO_TOP_SWIPE: Tuple[int, int, int, int, int] = (1200, 250, 1200, 760, 280)

# Doğal ve İnsansı Birlik/Kahraman/Büyü Bırakım Ritmi (scrcpy düşük gecikmesine göre kalibre edilmiş)
FAST_DEPLOY_INTER_TAP_MS: int = 12           # Alt seviye seri enjeksiyon taban gecikmesi (ms)
FAST_DEPLOY_HOLD_MIN_MS: int = 32            # Dokunma basılı tutma min. süresi (Android/CoC kesin algı, ms)
FAST_DEPLOY_HOLD_MAX_MS: int = 42            # Dokunma basılı tutma maks. süresi (ms)
FAST_DEPLOY_HOLD_MS: int = 37                # Dokunma basılı tutma varsayılan süresi (ms)
FAST_DEPLOY_SLOT_PAUSE_MS: int = 85          # Genel slot seçimi sonrası oyunun seçimi algılama süresi (ms)
SIEGE_SLOT_PAUSE_MIN_MS: int = 160           # Slot 2 (Kuşatma Makinesi) seçimi -> bırakım min. bekleme (ms)
SIEGE_SLOT_PAUSE_MAX_MS: int = 210           # Slot 2 (Kuşatma Makinesi) seçimi -> bırakım maks. bekleme (ms)
SIEGE_SLOT_PAUSE_MS: int = 185               # Slot 2 (Kuşatma Makinesi) seçimi varsayılan bekleme (ms)
TROOP_DEPLOY_TARGET_MIN_SEC: float = 2.8     # Toplam asker dağıtımı sıkı ve tempolu sürü hedef alt sınırı (sn)
TROOP_DEPLOY_TARGET_MAX_SEC: float = 3.9     # Toplam asker dağıtımı sıkı ve tempolu sürü hedef üst sınırı (sn)
TROOP_DEPLOY_GAP_JITTER_RATIO: float = 0.22  # Her dokunuş aralığına eklenen doğal rastgele sapma (±%22)
TROOP_DEPLOY_WAVE_SIZE: int = 8              # Tek dalgadaki birim sayısı
HERO_SLOT_PAUSE_MIN_MS: int = 120            # Kahraman slot seçimi -> hedefe bırakım min. bekleme (ms)
HERO_SLOT_PAUSE_MAX_MS: int = 170            # Kahraman slot seçimi -> hedefe bırakım maks. bekleme (ms)
HERO_DEPLOY_INTER_TAP_MIN_MS: int = 145      # Kahramanlar arası sıkı insansı min. aralık (ms)
HERO_DEPLOY_INTER_TAP_MAX_MS: int = 235      # Kahramanlar arası sıkı insansı maks. aralık (ms)
SPELL_SLOT_PAUSE_MIN_MS: int = 155           # Büyü slot seçimi -> hedefe bırakım min. bekleme (ms)
SPELL_SLOT_PAUSE_MAX_MS: int = 235           # Büyü slot seçimi -> hedefe bırakım maks. bekleme (ms)
SPELL_DEPLOY_INTER_TAP_MIN_MS: int = 210     # Büyüler arası sıkı insansı min. aralık (ms)
SPELL_DEPLOY_INTER_TAP_MAX_MS: int = 330     # Büyüler arası sıkı insansı maks. aralık (ms)
HERO_ABILITY_DELAY_MIN_SEC: float = 1.4      # Kahramanlar indikten sonra yetenek tetikleme min. gecikmesi (sn)
HERO_ABILITY_DELAY_MAX_SEC: float = 2.4      # Kahramanlar indikten sonra yetenek tetikleme maks. gecikmesi (sn)
HERO_ABILITY_INTER_TAP_MIN_MS: int = 155     # Kahraman yetenekleri arası sırayla min. bekleme (ms)
HERO_ABILITY_INTER_TAP_MAX_MS: int = 260     # Kahraman yetenekleri arası sırayla maks. bekleme (ms)

# Anti-Ban Çoklu Saldırı Pattern Koordinat Mikro-Sapması, Performans Ağırlıkları ve Güvenli Oyun Alanı Sınırları
# (Kırmızı yasak bölge, sol ganimet şeridi x<=404, üst HUD y<=130 ve alt slot çubuğu y>=929 koruması)
ATTACK_SAFE_PLAYFIELD_BOUNDS: Tuple[int, int, int, int] = (420, 140, 2020, 740)
ATTACK_MICRO_JITTER_MIN_PX: int = 6          # Birlik / kahraman / büyü güvenli mikro-sapma alt sınırı (±px)
ATTACK_MICRO_JITTER_MAX_PX: int = 12         # Birlik / kahraman / büyü güvenli mikro-sapma üst sınırı (±px)
SIEGE_MICRO_JITTER_MIN_PX: int = 4           # Kuşatma makinesi yeşil dış çember dar mikro-sapma alt sınırı (±px)
SIEGE_MICRO_JITTER_MAX_PX: int = 6           # Kuşatma makinesi yeşil dış çember dar mikro-sapma üst sınırı (±px)
FUNNEL_FIRST_PAUSE_MIN_SEC: float = 0.55     # funnel_first sıkı köşe temizliği min. bekleme (sn)
FUNNEL_FIRST_PAUSE_MAX_SEC: float = 0.75     # funnel_first sıkı köşe temizliği maks. bekleme (sn)
SPLIT_WAVE_PAUSE_MIN_SEC: float = 0.45       # split_wave dalgalar arası min. bekleme (sn)
SPLIT_WAVE_PAUSE_MAX_SEC: float = 0.70       # split_wave dalgalar arası maks. bekleme (sn)
TRIPLE_CLUSTERS_PAUSE_MIN_SEC: float = 0.25  # triple_clusters gruplar arası min. bekleme (sn)
TRIPLE_CLUSTERS_PAUSE_MAX_SEC: float = 0.40  # triple_clusters gruplar arası maks. bekleme (sn)
ZIGZAG_SWEEP_PAUSE_MIN_SEC: float = 0.35     # zigzag_sweep yarılar arası min. bekleme (sn)
ZIGZAG_SWEEP_PAUSE_MAX_SEC: float = 0.55     # zigzag_sweep yarılar arası maks. bekleme (sn)
ASYM_HEAVY_WING_RATIO: float = 0.58          # left_heavy / right_heavy dengeli ağırlık oranı (58/42)
SWEEP_CENTER_BIAS_STRENGTH: float = 0.36     # sweep_ltr / sweep_rtl merkez (%20–%80) yoğunlaştırma katsayısı
SWEEP_EDGE_INSET_RATIO: float = 0.04         # sweep_ltr / sweep_rtl uç köşe içi güvenlik çekmesi
TROOP_PATTERN_WEIGHTS: Dict[str, float] = {
    # Yüksek verimli pattern'lar (1.35–1.50)
    "center_out": 1.50,
    "right_heavy": 1.45,
    "triple_clusters": 1.40,
    "split_wave": 1.35,
    # Orta verimli pattern'lar (1.00)
    "left_heavy": 1.00,
    "pincer_in": 1.00,
    "zigzag_sweep": 1.00,
    # Daha düşük ortalama getiren pattern'lar (0.75–0.85; anti-ban çeşitliliği için aktif kalır)
    "sweep_ltr": 0.80,
    "funnel_first": 0.80,
    "sweep_rtl": 0.75,
}

# Erken / Marjinal Çıkış ('Savaşı Bitir' -> 'Tamam') Güvenilirlik Parametreleri
EARLY_EXIT_MODAL_WAIT_MIN_SEC: float = 0.55        # 'Savaşı Bitir' sonrası onay penceresi min. oturma beklemesi (sn)
EARLY_EXIT_MODAL_WAIT_MAX_SEC: float = 0.70        # 'Savaşı Bitir' sonrası onay penceresi maks. oturma beklemesi (sn)
EARLY_EXIT_MODAL_POLL_TIMEOUT_SEC: float = 1.80    # Onay modalının taze karelerle açılmasını bekleme maks. süresi (sn)
EARLY_EXIT_MODAL_POLL_INTERVAL_SEC: float = 0.18   # Onay modalı taze kare polling aralığı (sn)
EARLY_EXIT_OK_HOLD_MIN_MS: int = 35                # 'Tamam' butonu min. basılı tutma süresi (ms)
EARLY_EXIT_OK_HOLD_MAX_MS: int = 45                # 'Tamam' butonu maks. basılı tutma süresi (ms)
EARLY_EXIT_VERIFY_DELAY_SEC: float = 0.80          # 'Tamam' sonrası savaşın bittiğini doğrulama beklemesi (sn)
EARLY_EXIT_MAX_RETRIES: int = 2                    # Hâlâ BATTLE_ACTIVE ise maks. yeniden deneme sayısı

# SCOUT Bulut Geçişi, BATTLE_END Bonus Oturma & Sahte BATTLE_ACTIVE Kilidi Kurtarma Parametreleri
SCOUT_OCR_SETTLE_DELAY_SEC: float = 0.22       # Bulut geçişinden SCOUT'a ilk girişte oturma beklemesi (sn)
SCOUT_OCR_CONFIRM_INTERVAL_SEC: float = 0.20   # Ardışık 2 taze kare arası OCR doğrulama aralığı (150–250ms)
SCOUT_OCR_MAX_SETTLE_ATTEMPTS: int = 4         # Tutarsız/0/bulutlu okumada maks. taze kare doğrulama denemesi
BATTLE_END_SETTLE_DELAY_SEC: float = 1.35      # BATTLE_END ekranı ilk açıldığında animasyon/bonus oturma beklemesi (sn)
BATTLE_END_BONUS_POLL_INTERVAL_SEC: float = 0.35  # Bonus doğrulama taze kareleri arası bekleme (sn)
BATTLE_END_BONUS_MAX_WAIT_SEC: float = 2.8     # 1+ yıldızda bonus 0 görünüyorsa maks. ek doğrulama beklemesi (sn)
BATTLE_FALSE_LOCK_TIMEOUT_SEC: float = 7.0     # Kilitli BATTLE_ACTIVE'de sürekli SCOUT + değişmeyen ganimet kurtarma eşiği (sn)

# Ana Köy (HOME_VILLAGE) Oturma & Oto Duvar scrcpy Güvenilirlik Parametreleri
HOME_SETTLE_DELAY_SEC: float = 0.65            # Eve dönüş sonrası HUD / kaynak / inşaatçı oturma beklemesi (sn)
HOME_SETTLE_POLL_INTERVAL_SEC: float = 0.25    # Kaynak/inşaatçı 0 veya okunamazken taze kare deneme aralığı (sn)
HOME_SETTLE_MAX_WAIT_SEC: float = 2.4          # Ana köy kaynak + inşaatçı oturması için maks. bekleme (sn)
HOME_ZERO_RECHECK_INTERVAL_MIN_SEC: float = 0.36  # Şüpheli 0 okumasında yeniden doğrulama min. aralığı (sn)
HOME_ZERO_RECHECK_INTERVAL_MAX_SEC: float = 0.48  # Şüpheli 0 okumasında yeniden doğrulama maks. aralığı (sn)
HOME_ZERO_RECHECK_MAX_ATTEMPTS: int = 3           # Şüpheli 0 / ani düşüşte maks. taze kare doğrulama sayısı
HOME_CONSENSUS_MAX_DIFF: int = 500_000         # 2-kare mutabakatı için kabul edilen maks. kaynak farkı
HOME_RESOURCE_MAX_GOLD_ELIXIR: int = 30_000_000  # Fiziksel depo üst sınırı (Altın/İksir > 30M geçersiz OCR sayılır)
HOME_RESOURCE_MAX_DARK_ELIXIR: int = 500_000   # Fiziksel depo üst sınırı (Kara İksir > 500K geçersiz OCR sayılır)
HOME_RESOURCE_MIN_CONFIDENCE: float = 0.62     # Ana köy kaynak OCR minimum rakam güven skoru
WALL_TAP_HOLD_MIN_MS: int = 32                 # Duvar/inşaatçı UI dokunma min. basılı tutma süresi (ms)
WALL_TAP_HOLD_MAX_MS: int = 42                 # Duvar/inşaatçı UI dokunma maks. basılı tutma süresi (ms)
WALL_UI_ANIM_WAIT_MIN_SEC: float = 0.40        # Menü/duvar/yükselt/onay tıklaması sonrası min. animasyon beklemesi (sn)
WALL_UI_ANIM_WAIT_MAX_SEC: float = 0.58        # Menü/duvar/yükselt/onay tıklaması sonrası maks. animasyon beklemesi (sn)
WALL_POST_CONFIRM_SETTLE_MIN_SEC: float = 0.55 # Duvar onayı sonrası seviye atlama efekti min. oturma beklemesi (sn)
WALL_POST_CONFIRM_SETTLE_MAX_SEC: float = 0.70 # Duvar onayı sonrası seviye atlama efekti maks. oturma beklemesi (sn)
WALL_STEP_MAX_CLEAN_RETRIES: int = 2           # 2.+ duvarda geçici UI kaymasında temizden maks. yeniden deneme sayısı
WALL_SCROLL_DURATION_MIN_MS: int = 480         # İnşaatçı listesi yavaş kontrollü kaydırma min. süresi (ms)
WALL_SCROLL_DURATION_MAX_MS: int = 640         # İnşaatçı listesi yavaş kontrollü kaydırma maks. süresi (ms)
WALL_SCROLL_END_HOLD_MIN_MS: int = 160         # Zero-fling: parmağı kaldırmadan önce bitişte min. bekleme (ms)
WALL_SCROLL_END_HOLD_MAX_MS: int = 220         # Zero-fling: parmağı kaldırmadan önce bitişte maks. bekleme (ms)
WALL_SCROLL_SETTLE_MIN_SEC: float = 0.60       # İnşaatçı listesi kaydırma sonrası min. durulma beklemesi (sn)
WALL_SCROLL_SETTLE_MAX_SEC: float = 0.75       # İnşaatçı listesi kaydırma sonrası maks. durulma beklemesi (sn)
WALL_LIST_STABLE_DIFF_MAX: float = 1.5         # Satır tıklamadan önce listenin durduğunu doğrulayan maks. piksel farkı
WALL_STATE_WAIT_TIMEOUT_SEC: float = 2.2       # Duvar UI durum geçişi için gerçek saat zaman aşımı (sn)
WALL_VERIFY_POLL_TIMEOUT_SEC: float = 2.4      # Duvar seçim doğrulama (kamera kayması + alt bar oturması) maks. süresi (sn)
WALL_VERIFY_POLL_INTERVAL_MIN_SEC: float = 0.25  # Duvar seçim doğrulama taze kare min. aralığı (sn)
WALL_VERIFY_POLL_INTERVAL_MAX_SEC: float = 0.30  # Duvar seçim doğrulama taze kare maks. aralığı (sn)
WALL_VERIFY_MAX_POLL_ATTEMPTS: int = 8         # Duvar seçim doğrulama maks. ek taze kare deneme sayısı

# Akıllı Marjinal Verim (Matematiksel Erken Çıkış) Parametreleri
SMART_EXIT_SAMPLE_INTERVAL_SEC: float = 1.6      # BATTLE_ACTIVE ganimet örnekleme aralığı (sn)
SMART_EXIT_WINDOW_SEC: float = 9.0               # Kayan pencere uzunluğu (sn)
SMART_EXIT_MIN_WINDOW_SPAN_SEC: float = 4.0      # Hız hesaplaması için penceredeki min. zaman açıklığı (sn)
SMART_EXIT_RATE_MULTIPLIER: float = 0.85         # Oturum net A+İ/sn ortalamasına uygulanan eşik çarpanı
SMART_EXIT_COLD_START_MIN_ROUNDS: int = 2        # İlk 1–2 turda (yeterli savaş yoksa) taban hız kullan
SMART_EXIT_COLD_START_RATE_PER_SEC: float = 18_000.0  # Cold-start taban hız eşiği (~65M/saat)
SMART_EXIT_MIN_SESSION_RATE_FLOOR: float = 8_000.0    # Oturum ort. çok düşükse güvenlik alt tabanı (A+İ/sn)
SMART_EXIT_MIN_BATTLE_SEC: float = 24.0          # Asker/büyü bırakımı sonrası min. bekleme süresi (sn)
SMART_EXIT_CONSECUTIVE_LOW_SAMPLES: int = 3      # Yanlış tetiklemeyi önleyen ardışık düşük hız örneği (~5–6sn)
SMART_EXIT_LOW_LOOT_THRESHOLD: int = 60_000      # Kalan A+İ bu eşiğin altındaysa (+yıldız tamamsa) anında çık

# ============================================================================
# KÖYÜN ÜST TARAFI DIŞ SINIR ASKER BIRAKMA NOKTALARI (2400x1080)
# Pinch-Zoom + Üst Tarafa Kaydırma (POST_ZOOM_PAN_TO_TOP_SWIPE) sonrası
# x = 1220 simetri eksenine göre 3:4 izometrik eğimle (|dy/dx| = 0.75)
# köyün üst (kuzeybatı + kuzeydoğu) çimen hattına tam simetrik kalibre edilmiştir.
# ============================================================================

# 1. Kuzeybatı Üst Hat (Sol-Üst Açık Yeşil Çimen — Köşeden Üst Merkeze 8 nokta)
TROOP_DEPLOY_NW_OUTER: List[Tuple[int, int]] = [
    (460, 660),
    (554, 589),
    (649, 519),
    (743, 448),
    (837, 377),
    (931, 306),
    (1026, 236),
    (1120, 165),
]

# 2. Kuzeydoğu Üst Hat (Sağ-Üst Açık Yeşil Çimen — Köşeden Üst Merkeze 8 simetrik ayna nokta)
TROOP_DEPLOY_NE_OUTER: List[Tuple[int, int]] = [
    (1980, 660),
    (1886, 589),
    (1791, 519),
    (1697, 448),
    (1603, 377),
    (1509, 306),
    (1414, 236),
    (1320, 165),
]

# Ana 16 Asker Bırakma Hattı (Tek Köşeden Başlayıp Sırayla Diğer Uca Lineer Süpürme: Sol Köşe -> Üst Tepe -> Sağ Köşe)
TROOP_DEPLOY_POINTS: List[Tuple[int, int]] = TROOP_DEPLOY_NW_OUTER + list(reversed(TROOP_DEPLOY_NE_OUTER))

# Kuşatma Makinesi (yalnızca 1 kez bırakılır) ve Kahramanlar: Doğrulanmış üst dış yeşil çimen sınırı
SIEGE_DEPLOY_POINT: Tuple[int, int] = (1120, 165)

HERO_DEPLOY_POINTS: List[Tuple[int, int]] = [
    (1110, 185),   # Kahraman 1 (Üst NW omuz -> merkeze)
    (1330, 185),   # Kahraman 2 (Üst NE omuz -> merkeze)
    (1010, 255),   # Kahraman 3 (Üst NW destek -> merkeze)
    (1430, 255),   # Kahraman 4 (Üst NE destek -> merkeze)
]

# Oyun Paket Adı, UNKNOWN ve Bağlantı Kopması (DISCONNECTED) Kurtarma Limitleri
COC_PACKAGE_NAME: str = "com.supercell.clashofclans"
UNKNOWN_RELAUNCH_THRESHOLD: int = 12       # 12 ardışık UNKNOWN turunda oyunu ön plana getir
UNKNOWN_RELAUNCH_COOLDOWN_SEC: float = 35.0  # Ön plana getirme denemeleri arası bekleme (sn)
UNKNOWN_STALL_WARN_SEC: float = 150.0      # 2.5 dakika ilerleme yoksa kilitli/boşa dönme uyarısı

# Bağlantı Koptu ("Bağlantı koptu" / "TEKRAR DENE") Kademeli Kurtarma Parametreleri
DISCONNECT_MAX_RETRY_TAPS: int = 3         # force-stop öncesi "TEKRAR DENE" tıklama denemesi
DISCONNECT_RETRY_WAIT_SEC: float = 4.5     # "TEKRAR DENE" sonrası erken-çıkışlı polling tavanı (sn)
DISCONNECT_BACKOFF_SCHEDULE_SEC: Tuple[float, ...] = (3.0, 8.0, 15.0)  # Ardışık restart backoff (sn)
DISCONNECT_RELAUNCH_WAIT_SEC: float = 12.0 # force-stop + launch sonrası oyunun açılış polling tavanı (sn)

# Köyün ÜST tarafına odaklanmış simetrik köşeden merkeze huni (funnel) hatları (x = 1220 ayna simetrisi)
# Her iki hat da DIŞ KÖŞEDEN -> KÖYÜN ÜST MERKEZ OMUZUNA doğru tanımlıdır.
TROOP_NW_LINE: Tuple[Tuple[int, int], Tuple[int, int]] = ((460, 660), (1120, 165))
TROOP_NE_LINE: Tuple[Tuple[int, int], Tuple[int, int]] = ((1980, 660), (1320, 165))

# Köy Merkezi Referansı ve Çakışmasız (Non-Overlapping AoE) Büyü Hizalama Parametreleri
# (Uzaklaştırılmış 2400x1080 görünümde 1 Öfke büyüsü çapı ~10 kare ≈ 240-250px,
#  1 Dondurma büyüsü çapı ~7 kare ≈ 170-185px'tir. Komşu büyüler AoE alanları
#  çakışmayacak şekilde minimum mesafe garantisiyle ejderha hattı boyunca hizalanır.)
VILLAGE_CORE_CENTER: Tuple[int, int] = (1220, 620)
# Büyülerin çakışmadan ejderha hattı boyunca yayılacağı güvenlik kutusu (x_min, y_min, x_max, y_max)
SPELL_CORE_BOUNDS: Tuple[int, int, int, int] = (680, 240, 1760, 700)
SPELL_RAGE_MIN_SPACING_PX: int = 250    # İki Öfke büyüsü arası çakışmasız min. merkez mesafesi (px)
SPELL_FREEZE_MIN_SPACING_PX: int = 225  # Dondurma ile diğer büyüler arası çakışmasız min. mesafe (px)

# Çakışmasız ve soldan sağa hizalı yedek büyü kemeri (5 Öfke + 1 Dondurma; tüm çiftler >= 256px ayrık)
SPELL_DEPLOY_POINTS: List[Tuple[int, int]] = [
    (769, 613),
    (990, 483),
    (1220, 342),
    (1450, 483),
    (1671, 613),
    (1220, 605),
]

# ============================================================================
# ORDU PROFİLLERİ (ARMY PROFILES)
# ============================================================================
ARMY_PROFILES: Dict[str, Dict[str, Any]] = {
    "dragon": {
        "label": "Varsayılan / Ejder",
        "troop_name": "Ejderha",
        "default_troop_count": 16,
        # Sol köşeden başlayıp üst tepe üzerinden sağ köşeye kesintisiz lineer 16 nokta
        "deploy_points": TROOP_DEPLOY_NW_OUTER + list(reversed(TROOP_DEPLOY_NE_OUTER)),
        "backup_points": TROOP_DEPLOY_NW_OUTER[:4] + list(reversed(TROOP_DEPLOY_NE_OUTER[:4])),
        "chunk_size": 8,
        "interval_sec": 0.0,
        "flank_edge_pad": 0.0,    # 16 Ejderha sol köşeden sağ köşeye eşit aralıklı ardışık süpürme
        "rage_progress": 0.37,    # Ejderhaların aktif ilerlediği orta-iç kemer (AoE çakışmasız >=250px)
        "freeze_progress": 0.96,  # Öfke kemerinin önündeki iç çekirdek savunmalarına çakışmasız Dondurma
        "spell_lateral_spread": 20,
    },
    "electro_dragon": {
        "label": "Full Elektro Ejder",
        "troop_name": "Elektro Ejderha",
        "default_troop_count": 11,
        # Sol köşeden üst tepe üzerinden sağ köşeye kesintisiz 11 noktalı süpürme (6 NW + 5 NE)
        "deploy_points": [
            (473, 650),
            (600, 555),
            (727, 460),
            (853, 365),
            (980, 270),
            (1107, 175),
            (1360, 195),
            (1505, 304),
            (1650, 412),
            (1795, 521),
            (1940, 630),
        ],
        "backup_points": [
            (460, 660),
            (743, 448),
            (1026, 236),
            (1414, 236),
            (1697, 448),
            (1980, 660),
        ],
        "chunk_size": 8,
        "interval_sec": 0.0,
        "flank_edge_pad": 0.02,   # Elektro Ejderler için kenarlarda ufak boşlukla tek köşeden ardışık yayılım
        "rage_progress": 0.38,    # Elektro Ejderlerin orta-iç ilerleyiş hattında çakışmasız Öfke kemeri
        "freeze_progress": 0.96,  # İç çekirdek hava savunması / Cehennem / Kartal hattına çakışmasız Dondurma
        "spell_lateral_spread": 22,
    },
}

# ============================================================================
# VARSAYILAN KULLANICI AYARLARI (JSON ÜZERİNDEN KALICI GÜNCELLENEBİLİR)
# ============================================================================
DEFAULT_SETTINGS: Dict[str, Any] = {
    "army_type": "dragon",                   # "dragon" | "electro_dragon"
    "use_event_troop": False,                # Geçici Etkinlik Askeri Modu (Buz Yetisi x30 + +1 slot kaydırma)
    "auto_wall_upgrade": True,               # Ana köyde otomatik duvar basma (bool)
    "min_total_loot": 1_400_000,             # Minimum Toplam Ganimet Eşiği (Altın + İksir)
    "wall_upgrade_threshold_millions": 20,   # Duvar basmaya başlama eşiği (Milyon, örn. 20 = 20M)
    "wall_upgrade_threshold": 20_000_000,    # Milyon ayarıyla senkron tam sayı eşik
    "max_walls_per_batch": 0,                # 0 = Altın+İksir bitene kadar tam boşaltma (tavan: WALL_SAFETY_MAX_BATCH)
    "wall_resource_pref": "both",            # "both" | "gold" | "elixir"
    "early_exit_sec": 0,                     # Savaşta sabit üst sınır erken çıkış süresi (sn; 0 = kapalı)
    "early_exit_star_mode": "wait_one_star", # "wait_one_star" (En az 1 yıldız) | "immediate" (Yıldız beklemeden)
    "smart_early_exit": True,                # Akıllı marjinal verim (A+İ/sn) erken çıkış motoru
    "randomize_attack_pattern": True,        # Anti-Ban çoklu saldırı pattern'ları (960+ kombinasyon)
    "auto_save_session": True,               # Durdur / Sıfırla sırasında aktif oturumu sessions.json'a otomatik kaydet
    "loot_target_millions": 0,               # Ganimet hedefi (Milyon A+İ; 0 = hedef kapalı, örn. 2000 = 2.00B)
    "stop_on_loot_target": False,            # Hedefe ulaşıldığında botu güvenli noktada otomatik durdur
    "language": "tr",                        # Arayüz dili: "tr" (Türkçe) | "en" (English)
    "troop_count": 16,                       # Ana asker adedi (16 Normal Ejderha / 11 Elektro Ejder)
    "battle_duration_sec": 45,               # Savaş maksimum bekleme süresi (sn)
    "click_jitter_px": 5,                    # İnsanlaştırma: tıklama koordinat sapması (±px)
    "min_action_delay": 0.25,                # İnsanlaştırma: minimum işlem gecikmesi (sn)
    "max_action_delay": 0.65,                # İnsanlaştırma: maksimum işlem gecikmesi (sn)
    "save_debug_live": True,                 # Canlı tıklama/uzaklaştırma kanıtlarını debug_live/ içine kaydet
    "use_scrcpy": True,                      # Headless scrcpy video akışı ve düşük gecikmeli kontrol soketi
    "adb_serial": "",                        # Boş ise ilk bağlı cihazı otomatik seçer
}


class ConfigManager:
    """Kalıcı ayarları (settings.json) yükleyen, güncelleyen ve saklayan sınıf."""

    def __init__(self, settings_path: Path = SETTINGS_FILE) -> None:
        self.settings_path = Path(settings_path)
        self.data: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    @staticmethod
    def _normalize_millions(value: Any, default_m: float = 20.0) -> int | float:
        try:
            raw_str = str(value).strip().upper().replace(" ", "")
            if raw_str.endswith("M"):
                raw_str = raw_str[:-1]
            # Binlik ayırıcı / ondalık ayırıcı (örn. "20.000.000" veya "20,5")
            if raw_str.count(".") > 1:
                raw_str = raw_str.replace(".", "")
            raw_str = raw_str.replace(",", ".")
            m = float(raw_str)
            # Kullanıcı doğrudan tam sayı kaynak girdiyse (örn. 20000000) milyona çevir
            if m >= 100_000:
                m = m / 1_000_000.0
            if m <= 0:
                m = default_m
        except (ValueError, TypeError):
            m = default_m
        m = max(1.0, min(500.0, round(m, 2)))
        return int(m) if float(m).is_integer() else m

    @staticmethod
    def _normalize_loot_target_millions(value: Any) -> int | float:
        """Ganimet hedefini milyon (A+İ) cinsine normalize eder (0 = kapalı; '2B' -> 2000)."""
        if value is None:
            return 0
        raw_str = str(value).strip().upper().replace(" ", "")
        if not raw_str:
            return 0
        multiplier = 1.0
        if raw_str.endswith("B"):
            raw_str = raw_str[:-1]
            multiplier = 1000.0
        elif raw_str.endswith("M"):
            raw_str = raw_str[:-1]
        if raw_str.count(".") > 1:
            raw_str = raw_str.replace(".", "")
        raw_str = raw_str.replace(",", ".")
        try:
            m = float(raw_str) * multiplier
        except (ValueError, TypeError):
            return 0
        if m <= 0.0:
            return 0
        m = min(1_000_000.0, round(m, 2))
        return int(m) if float(m).is_integer() else m

    def load(self) -> Dict[str, Any]:
        """settings.json dosyasından ayarları okur; yoksa varsayılanları oluşturur."""
        if self.settings_path.exists():
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    for k, v in DEFAULT_SETTINGS.items():
                        if k in loaded:
                            self.data[k] = loaded[k]
                        else:
                            self.data[k] = v

                    # Eski settings.json uyumluluğu: min_total_loot yoksa eski min_gold/min_elixir'den uyarla
                    if "min_total_loot" not in loaded and (
                        "min_gold" in loaded or "min_elixir" in loaded
                    ):
                        try:
                            old_g = max(0, int(loaded.get("min_gold", 0)))
                            old_e = max(0, int(loaded.get("min_elixir", 0)))
                            migrated = old_g + old_e
                            self.data["min_total_loot"] = (
                                migrated if migrated > 0 else DEFAULT_SETTINGS["min_total_loot"]
                            )
                        except (ValueError, TypeError):
                            self.data["min_total_loot"] = DEFAULT_SETTINGS["min_total_loot"]

                    # Eski/yeni duvar eşiği anahtarlarını senkronize et
                    if "wall_upgrade_threshold_millions" in loaded:
                        m = self._normalize_millions(loaded["wall_upgrade_threshold_millions"], 20.0)
                        self.data["wall_upgrade_threshold_millions"] = m
                        self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))
                    elif "wall_upgrade_threshold" in loaded:
                        try:
                            raw_t = max(1_000_000, int(float(loaded["wall_upgrade_threshold"])))
                        except (ValueError, TypeError):
                            raw_t = 20_000_000
                        m = self._normalize_millions(raw_t / 1_000_000.0, 20.0)
                        self.data["wall_upgrade_threshold_millions"] = m
                        self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))
            except Exception:
                self.data = dict(DEFAULT_SETTINGS)
        else:
            self.save()
        return self.data

    def save(self, updates: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Ayarları günceller ve settings.json dosyasına kaydeder."""
        updates_has_millions = False
        updates_has_raw_thresh = False
        if updates:
            updates_has_millions = "wall_upgrade_threshold_millions" in updates
            updates_has_raw_thresh = "wall_upgrade_threshold" in updates
            for k, v in updates.items():
                if k in DEFAULT_SETTINGS:
                    self.data[k] = v
        for legacy_key in ("mode", "min_gold", "min_elixir", "min_dark_elixir", "loot_condition"):
            self.data.pop(legacy_key, None)
        army_key = str(self.data.get("army_type", "dragon"))
        self.data["army_type"] = army_key if army_key in ARMY_PROFILES else "dragon"
        pref = str(self.data.get("wall_resource_pref", "both"))
        self.data["wall_resource_pref"] = pref if pref in ("both", "gold", "elixir") else "both"
        star_mode = str(self.data.get("early_exit_star_mode", "wait_one_star"))
        self.data["early_exit_star_mode"] = (
            star_mode if star_mode in ("wait_one_star", "immediate") else "wait_one_star"
        )
        lang = str(self.data.get("language", "tr")).strip().lower()
        self.data["language"] = lang if lang in ("tr", "en") else "tr"
        self.data["auto_wall_upgrade"] = bool(self.data.get("auto_wall_upgrade", True))
        self.data["use_event_troop"] = bool(self.data.get("use_event_troop", False))
        self.data["smart_early_exit"] = bool(self.data.get("smart_early_exit", True))
        self.data["randomize_attack_pattern"] = bool(self.data.get("randomize_attack_pattern", True))
        self.data["auto_save_session"] = bool(self.data.get("auto_save_session", True))
        self.data["loot_target_millions"] = self._normalize_loot_target_millions(
            self.data.get("loot_target_millions", 0)
        )
        self.data["stop_on_loot_target"] = bool(self.data.get("stop_on_loot_target", False))
        self.data["save_debug_live"] = bool(self.data.get("save_debug_live", True))
        self.data["use_scrcpy"] = bool(self.data.get("use_scrcpy", True))

        # Duvar basma eşiği (Milyon <-> tam sayı) senkronizasyonu
        if updates_has_millions or not updates_has_raw_thresh:
            m = self._normalize_millions(self.data.get("wall_upgrade_threshold_millions", 20), 20.0)
            self.data["wall_upgrade_threshold_millions"] = m
            self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))
        else:
            try:
                raw_t = max(1_000_000, int(self.data.get("wall_upgrade_threshold", 20_000_000)))
            except (ValueError, TypeError):
                raw_t = 20_000_000
            m = self._normalize_millions(raw_t / 1_000_000.0, 20.0)
            self.data["wall_upgrade_threshold_millions"] = m
            self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))

        try:
            max_batch = int(self.data.get("max_walls_per_batch", DEFAULT_SETTINGS["max_walls_per_batch"]))
        except (ValueError, TypeError):
            max_batch = int(DEFAULT_SETTINGS["max_walls_per_batch"])
        # 0 = bütçe bitene kadar maksimum duvar (güvenlik tavanı WALL_SAFETY_MAX_BATCH)
        self.data["max_walls_per_batch"] = max(0, min(WALL_SAFETY_MAX_BATCH, max_batch))

        for int_key in (
            "min_total_loot",
            "early_exit_sec",
            "troop_count",
            "battle_duration_sec",
            "click_jitter_px",
        ):
            try:
                self.data[int_key] = max(0, int(self.data.get(int_key, DEFAULT_SETTINGS[int_key])))
            except (ValueError, TypeError):
                self.data[int_key] = DEFAULT_SETTINGS[int_key]
        self.data["early_exit_sec"] = min(180, int(self.data.get("early_exit_sec", 0)))

        for float_key in ("min_action_delay", "max_action_delay"):
            try:
                self.data[float_key] = max(
                    0.05, float(self.data.get(float_key, DEFAULT_SETTINGS[float_key]))
                )
            except (ValueError, TypeError):
                self.data[float_key] = DEFAULT_SETTINGS[float_key]

        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=4, ensure_ascii=False)
        return self.data

    def get_wall_threshold_millions(self) -> int | float:
        """Panelden ayarlanan duvar basma başlangıç eşiğini milyon cinsinden döndürür."""
        return self._normalize_millions(self.data.get("wall_upgrade_threshold_millions", 20), 20.0)

    def get_wall_upgrade_threshold(self) -> int:
        """Duvar basma başlangıç eşiğini tam kaynak birimi (örn. 20_000_000) olarak döndürür."""
        return int(round(float(self.get_wall_threshold_millions()) * 1_000_000))

    def get_max_walls_per_batch(self) -> int:
        """Panelde ayarlı toplu duvar üst sınırını döndürür (0 = bütçe bitene kadar maksimum)."""
        try:
            return max(0, min(WALL_SAFETY_MAX_BATCH, int(self.data.get("max_walls_per_batch", 10))))
        except (ValueError, TypeError):
            return 10

    def get_effective_wall_batch_limit(self) -> int:
        """Çalışma anında uygulanacak etkin duvar üst sınırını döndürür (0 girildiyse güvenlik tavanı)."""
        configured = self.get_max_walls_per_batch()
        return WALL_SAFETY_MAX_BATCH if configured <= 0 else configured

    def get_min_total_loot(self) -> int:
        """Minimum Toplam Ganimet (Altın + İksir) eşiğini döndürür."""
        try:
            return max(0, int(self.data.get("min_total_loot", DEFAULT_SETTINGS["min_total_loot"])))
        except (ValueError, TypeError):
            return int(DEFAULT_SETTINGS["min_total_loot"])

    def get_early_exit_sec(self) -> int:
        """Panelden ayarlı savaş erken çıkış süresini saniye cinsinden döndürür (0 = kapalı)."""
        try:
            return max(0, min(180, int(self.data.get("early_exit_sec", 0))))
        except (ValueError, TypeError):
            return 0

    def get_early_exit_star_mode(self) -> str:
        """Erken çıkış yıldız koşulunu döndürür ('wait_one_star' | 'immediate')."""
        mode = str(self.data.get("early_exit_star_mode", "wait_one_star"))
        return mode if mode in ("wait_one_star", "immediate") else "wait_one_star"

    def get_smart_early_exit(self) -> bool:
        """Akıllı marjinal verim (A+İ/sn) erken çıkışının etkin olup olmadığını döndürür."""
        return bool(self.data.get("smart_early_exit", True))

    def get_randomize_attack_pattern(self) -> bool:
        """Anti-Ban rastgele saldırı pattern'larının etkin olup olmadığını döndürür."""
        return bool(self.data.get("randomize_attack_pattern", True))

    def get_language(self) -> str:
        """Arayüz dilini döndürür ('tr' | 'en')."""
        lang = str(self.data.get("language", "tr")).strip().lower()
        return lang if lang in ("tr", "en") else "tr"

    def get_use_scrcpy(self) -> bool:
        """Headless scrcpy motorunun etkin olup olmadığını döndürür."""
        return bool(self.data.get("use_scrcpy", True))

    def get_loot_target_millions(self) -> int | float:
        """Milyon A+İ cinsinden ganimet hedefini döndürür (0 = kapalı)."""
        return self._normalize_loot_target_millions(self.data.get("loot_target_millions", 0))

    def get_loot_target(self) -> int:
        """Tam sayı A+İ cinsinden ganimet hedefini döndürür (0 = kapalı)."""
        m = float(self.get_loot_target_millions())
        return int(round(m * 1_000_000)) if m > 0 else 0

    def get_stop_on_loot_target(self) -> bool:
        """Hedefe ulaşıldığında botu otomatik durdurma ayarını döndürür."""
        return bool(self.data.get("stop_on_loot_target", False))

    def get_use_event_troop(self) -> bool:
        """Geçici Etkinlik Askeri Modunun (Buz Yetisi x30) etkin olup olmadığını döndürür."""
        return bool(self.data.get("use_event_troop", False))

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any, persist: bool = True) -> None:
        if persist:
            self.save({key: value})
            return
        if key == "loot_target_millions":
            self.data[key] = self._normalize_loot_target_millions(value)
            return
        if key in ("stop_on_loot_target", "use_event_troop"):
            self.data[key] = bool(value)
            return
        self.data[key] = value
        if key == "wall_upgrade_threshold_millions":
            m = self._normalize_millions(value, 20.0)
            self.data["wall_upgrade_threshold_millions"] = m
            self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))
        elif key == "wall_upgrade_threshold":
            try:
                raw_t = max(1_000_000, int(float(value)))
            except (ValueError, TypeError):
                raw_t = 20_000_000
            m = self._normalize_millions(raw_t / 1_000_000.0, 20.0)
            self.data["wall_upgrade_threshold_millions"] = m
            self.data["wall_upgrade_threshold"] = int(round(float(m) * 1_000_000))

    def check_loot_threshold(self, gold: int, elixir: int, dark_elixir: int = 0) -> Tuple[bool, str]:
        """
        Rakip köyün toplam `Altın + İksir` ganimetinin tekil `min_total_loot` eşiğini
        sağlayıp sağlamadığını kontrol eder ve `(uygun_mu, açıklama)` döndürür.
        """
        min_total = self.get_min_total_loot()
        total_ge = max(0, int(gold)) + max(0, int(elixir))
        passed = total_ge >= min_total
        from i18n import tr

        lang = self.get_language()
        key = "cfg_loot_passed" if passed else "cfg_loot_failed"
        reason = tr(
            lang,
            key,
            total_ge=total_ge,
            min_total=min_total,
            gold=gold,
            elixir=elixir,
            dark=dark_elixir,
        )
        return passed, reason


class SessionManager:
    """Kayıtlı oturum geçmişini yerel `sessions.json` dosyasında yöneten sınıf."""

    def __init__(self, sessions_path: Path = SESSIONS_FILE) -> None:
        self.sessions_path = Path(sessions_path)
        self._sessions: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> List[Dict[str, Any]]:
        if self.sessions_path.exists():
            try:
                with open(self.sessions_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, list):
                    self._sessions = [item for item in raw if isinstance(item, dict)]
                else:
                    self._sessions = []
            except Exception:
                self._sessions = []
        else:
            self._sessions = []
        return list(self._sessions)

    def _persist(self) -> None:
        self.sessions_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.sessions_path, "w", encoding="utf-8") as f:
            json.dump(self._sessions, f, indent=2, ensure_ascii=False)

    def list_sessions(self) -> List[Dict[str, Any]]:
        return [dict(item) for item in self._sessions]

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        for item in self._sessions:
            if str(item.get("id", "")) == str(session_id):
                return dict(item)
        return None

    def add_session(self, record: Dict[str, Any]) -> Dict[str, Any]:
        entry = dict(record)
        now = datetime.now()
        if not entry.get("id"):
            entry["id"] = now.strftime("%Y%m%d_%H%M%S_%f")
        if not entry.get("saved_at"):
            entry["saved_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        name = str(entry.get("name", "")).strip()
        if not name:
            army_lbl = str(entry.get("army_label", "Oturum")).strip()
            name = f"{army_lbl} ({now.strftime('%d.%m %H:%M')})"
        entry["name"] = name
        self._sessions.insert(0, entry)
        self._persist()
        return dict(entry)

    def rename_session(self, session_id: str, new_name: str) -> bool:
        cleaned = str(new_name).strip()
        if not cleaned:
            return False
        for item in self._sessions:
            if str(item.get("id", "")) == str(session_id):
                item["name"] = cleaned
                self._persist()
                return True
        return False

    def delete_session(self, session_id: str) -> bool:
        before = len(self._sessions)
        self._sessions = [
            item for item in self._sessions if str(item.get("id", "")) != str(session_id)
        ]
        if len(self._sessions) != before:
            self._persist()
            return True
        return False


# Tekil (Singleton) Config ve Oturum Yöneticileri
config = ConfigManager()
session_manager = SessionManager()
