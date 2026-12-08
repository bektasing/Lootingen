# -*- coding: utf-8 -*-
"""
Lootingen - Faz 2 Genel Bakış Bileşenleri (ui/dashboard_widgets.py)

1. `resolve_pipeline_stage` & `StatePipelineBar`: 5 adımlı canlı durum hattı
2. `SummaryEvent` & `extract_summary_event`: Özet Zaman Tüneli olay süzgeci
3. `VisionHUDCard`: Varsayılan kapalı, RAM'deki son kareden ~1.5 FPS önizleme kartı
"""

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

from i18n import (
    PIPELINE_STATUS_HINTS,
    SUMMARY_EXCLUDE_TOKENS,
    SUMMARY_INCLUDE_RULES,
    casefold_tr,
    translate_screen_state,
)
from ui import theme

# 5 adımlı canlı durum hattı anahtarları (i18n anahtarlarına eşlenir)
PIPELINE_STEPS: Tuple[Tuple[str, str], ...] = (
    ("searching", "pipe_step_searching"),
    ("loot_scan", "pipe_step_loot_scan"),
    ("attacking", "pipe_step_attacking"),
    ("victory", "pipe_step_victory"),
    ("auto_wall", "pipe_step_auto_wall"),
)

_STATE_TO_STAGE: Dict[str, int] = {
    # Step 0: Searching / Matchmaking
    "SEARCHING": 0,
    "CLOUD": 0,
    "ATTACK_MENU": 0,
    "ARMY_MODAL": 0,
    # Step 1: Loot Scan / Scouting
    "SCOUT": 1,
    "SCOUTING": 1,
    "ATTACK_MATCH": 1,
    # Step 2: Attacking / Active Battle
    "BATTLE": 2,
    "BATTLE_ACTIVE": 2,
    # Step 3: Victory & Bonus / Return Home
    "BATTLE_END": 3,
    "RETURNING_HOME": 3,
    # Step 4: Auto Wall
    "WALL_UPGRADE": 4,
    "BUILDER_MENU": 4,
    "BUILDER_MENU_WALL_SELECTED": 4,
    "WALL_CONFIRM_MODAL": 4,
    # Idle / Calm Neutral
    "HOME": -1,
    "HOME_VILLAGE": -1,
    "WAITING": -1,
    "UNKNOWN": -1,
    "DISCONNECTED": -1,
    "BAGLANTI_KOPTU": -1,
    "EKRAN_YOK": -1,
    "NO_SCREEN": -1,
}

_TS_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]\s*(.*)$")
_COORD_RE = re.compile(r"@\s*\(\s*\d+\s*,\s*\d+\s*\)")
_LEADING_TAG_RE = re.compile(r"^\[[^\]]+\]\s*")
_LEADING_TAG_NONEMPTY_RE = re.compile(r"^\[[^\]]+\]\s+\S")


def resolve_pipeline_stage(
    screen_state: str,
    bot_status: str = "",
    *,
    is_running: bool = True,
) -> int:
    """
    Mevcut ekran/bot durumunu 5 adımlı durum hattı indeksine (0..4) eşler.
    Bot beklemedeyken veya sakin ana köy/durdu durumunda `-1` döndürür.
    """
    if not is_running:
        return -1

    st_norm = str(screen_state or "").strip().upper()
    status_low = casefold_tr(bot_status or "").strip()

    # Önce durdu/hazır/bağlantı koptu durumları sakin nötre indirilir
    if any(casefold_tr(tok) in status_low for tok in PIPELINE_STATUS_HINTS["idle"]):
        return -1

    # Bot durumu metninde açık adım sinyali varsa (özellikle HOME_VILLAGE içinde duvar/hazırlık)
    for stage_idx, bucket in (
        (4, "auto_wall"),
        (3, "victory"),
        (2, "attacking"),
        (1, "loot_scan"),
        (0, "searching"),
    ):
        if any(casefold_tr(tok) in status_low for tok in PIPELINE_STATUS_HINTS[bucket]):
            # Ekran zaten daha ileri/farklı bir aktif aşamadaysa ekran önceliğini koru
            if st_norm in _STATE_TO_STAGE and _STATE_TO_STAGE[st_norm] >= 0:
                return _STATE_TO_STAGE[st_norm]
            return stage_idx

    if st_norm in _STATE_TO_STAGE:
        return _STATE_TO_STAGE[st_norm]
    return -1


@dataclass(frozen=True)
class SummaryEvent:
    """Özet Zaman Tüneli için süzülmüş tek satırlık anlamlı olay."""

    timestamp: str
    tag: str
    badge_key: str
    text: str


def extract_summary_event(raw_line: str, last_pattern: str = "") -> Optional[SummaryEvent]:
    """
    Ham konsol satırını Özet Zaman Tüneli için süzer:
    - Ham dokunma koordinatları (@ (x, y)) ve düşük seviye dağıtım/tarama satırlarını eler.
    - Savaş sonucu, hedef bulundu, duvar yükseltme, watchdog, hedef tamamlandı, kalibrasyon,
      kritik uyarı ve bot yaşam döngüsü olaylarını temiz bir `SummaryEvent` olarak döndürür.
    """
    line = str(raw_line or "").strip()
    if not line:
        return None

    m = _TS_RE.match(line)
    if m:
        ts, body = m.group(1), m.group(2).strip()
    else:
        ts, body = "", line

    low = casefold_tr(body)

    # Ham koordinat veya düşük seviye spam satırlarını ele
    if _COORD_RE.search(body):
        return None
    if any(casefold_tr(tok) in low for tok in SUMMARY_EXCLUDE_TOKENS):
        return None

    for tag, badge_key, needles in SUMMARY_INCLUDE_RULES:
        if any(casefold_tr(n) in low for n in needles):
            clean = body
            if _LEADING_TAG_NONEMPTY_RE.match(clean):
                clean = _LEADING_TAG_RE.sub("", clean, count=1)
            # Savaş sonucu satırında aktif pattern bilgisini de göster
            if badge_key == "ev_badge_battle" and last_pattern and last_pattern != "-":
                if casefold_tr(last_pattern) not in low:
                    clean = f"{clean}  [{last_pattern}]"
            return SummaryEvent(timestamp=ts, tag=tag, badge_key=badge_key, text=clean)

    return None


class StatePipelineBar(ctk.CTkFrame):
    """5 adımlı canlı durum hattı (borderless carbon-graphite, yerinde TR/EN dil güncellemeli)."""

    def __init__(self, master: Any, *, translate: Callable[..., str]) -> None:
        super().__init__(
            master,
            fg_color="transparent",
            corner_radius=0,
            border_width=0,
        )
        self._t = translate
        self._active_stage: int = -1
        self._font_normal = theme.font(11)
        self._font_bold = theme.font(11, "bold")
        self._step_frames: List[ctk.CTkFrame] = []
        self._step_dots: List[ctk.CTkFrame] = []
        self._step_labels: List[ctk.CTkLabel] = []

        # 5 adım + 4 ayırıcı ok = 9 sütun
        for i in range(len(PIPELINE_STEPS)):
            self.grid_columnconfigure(i * 2, weight=1, uniform="pipe")
            if i < len(PIPELINE_STEPS) - 1:
                self.grid_columnconfigure(i * 2 + 1, weight=0)

        for idx, (_key, tr_key) in enumerate(PIPELINE_STEPS):
            pill = ctk.CTkFrame(
                self,
                fg_color="transparent",
                corner_radius=theme.RADIUS_SM,
                border_width=0,
                height=28,
            )
            pill.grid(row=0, column=idx * 2, padx=(0 if idx == 0 else 2, 0 if idx == 4 else 2), pady=(2, 4), sticky="ew")
            pill.grid_columnconfigure(1, weight=1)

            dot = ctk.CTkFrame(pill, width=6, height=6, corner_radius=3, fg_color=theme.BORDER)
            dot.grid(row=0, column=0, padx=(10, 6), pady=9, sticky="w")

            lbl = ctk.CTkLabel(
                pill,
                text=self._t(tr_key),
                font=self._font_normal,
                text_color=theme.TEXT_MUTED,
                anchor="w",
            )
            lbl.grid(row=0, column=1, padx=(0, 8), pady=4, sticky="ew")

            self._step_frames.append(pill)
            self._step_dots.append(dot)
            self._step_labels.append(lbl)

            if idx < len(PIPELINE_STEPS) - 1:
                ctk.CTkLabel(
                    self,
                    text="›",
                    font=theme.font(13),
                    text_color=theme.BORDER,
                    width=8,
                ).grid(row=0, column=idx * 2 + 1, pady=(2, 4))

        hairline = ctk.CTkFrame(self, height=1, fg_color=theme.BORDER_SUBTLE, corner_radius=0)
        hairline.grid(
            row=1,
            column=0,
            columnspan=len(PIPELINE_STEPS) * 2 - 1,
            sticky="ew",
            pady=(2, 0),
        )

        self.set_stage(-1)

    @property
    def active_stage(self) -> int:
        return self._active_stage

    def set_stage(self, stage_index: int) -> None:
        self._active_stage = int(stage_index)
        for idx, (pill, dot, lbl) in enumerate(
            zip(self._step_frames, self._step_dots, self._step_labels)
        ):
            if self._active_stage < 0:
                pill.configure(fg_color="transparent")
                dot.configure(fg_color=theme.BORDER)
                lbl.configure(text_color=theme.TEXT_MUTED, font=self._font_normal)
            elif idx == self._active_stage:
                pill.configure(fg_color=theme.SURFACE_ELEVATED)
                dot.configure(fg_color=theme.ACCENT)
                lbl.configure(text_color=theme.TEXT_PRIMARY, font=self._font_bold)
            elif idx < self._active_stage:
                pill.configure(fg_color="transparent")
                dot.configure(fg_color=theme.SUCCESS)
                lbl.configure(text_color=theme.TEXT_SECONDARY, font=self._font_normal)
            else:
                pill.configure(fg_color="transparent")
                dot.configure(fg_color=theme.BORDER)
                lbl.configure(text_color=theme.TEXT_MUTED, font=self._font_normal)

    def update_texts(self, translate: Optional[Callable[..., str]] = None) -> None:
        if translate is not None:
            self._t = translate
        for lbl, (_key, tr_key) in zip(self._step_labels, PIPELINE_STEPS):
            lbl.configure(text=self._t(tr_key))


class VisionHUDCard(ctk.CTkFrame):
    """
    İsteğe bağlı Canlı Görüş (Vision HUD) kartı.
    Varsayılan kapalıdır; kapalıyken hiçbir zamanlayıcı, PIL dönüşümü veya kare ölçekleme çalışmaz.
    Açıldığında RAM'deki son kareyi ~1.5 FPS (667ms) hızında salt-okunur önizler.
    """

    POLL_INTERVAL_MS = 667
    PREVIEW_SIZE = (340, 153)

    def __init__(
        self,
        master: Any,
        *,
        translate: Callable[..., str],
        get_lang: Callable[[], str],
        snapshot_provider: Callable[[], Dict[str, Any]],
        fmt_compact: Callable[[int], str],
    ) -> None:
        super().__init__(
            master,
            fg_color=theme.SURFACE,
            corner_radius=theme.RADIUS_LG,
            border_width=1,
            border_color=theme.BORDER,
        )
        self._t = translate
        self._get_lang = get_lang
        self._snapshot_provider = snapshot_provider
        self._fmt_compact = fmt_compact

        self._active: bool = False
        self._after_id: Optional[str] = None
        self._ctk_image: Optional[ctk.CTkImage] = None
        self._last_snapshot: Dict[str, Any] = {}
        self.render_count: int = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, padx=14, pady=(12, 8), sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        self.lbl_title = theme.section_label(hdr, self._t("vision_title"))
        self.lbl_title.grid(row=0, column=0, sticky="w")

        self.lbl_fps = ctk.CTkLabel(
            hdr,
            text=self._t("vision_fps_badge"),
            font=theme.font(10, "bold", mono=True),
            text_color=theme.TEXT_MUTED,
            fg_color=theme.SURFACE_ELEVATED,
            corner_radius=theme.RADIUS_SM,
            padx=6,
            pady=1,
        )
        self.lbl_fps.grid(row=0, column=1, sticky="e")

        # Önizleme alanı
        preview_box = ctk.CTkFrame(
            self,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=theme.RADIUS_MD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        preview_box.grid(row=1, column=0, padx=14, pady=(0, 10), sticky="nsew")
        preview_box.grid_columnconfigure(0, weight=1)
        preview_box.grid_rowconfigure(0, weight=1)

        self.lbl_preview = ctk.CTkLabel(
            preview_box,
            text=self._t("vision_waiting"),
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            wraplength=290,
            justify="center",
        )
        self.lbl_preview.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")

        # Alt meta bilgileri: Ekran etiketi + Okunan Ganimet
        meta = ctk.CTkFrame(self, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD)
        meta.grid(row=2, column=0, padx=14, pady=(0, 14), sticky="ew")
        meta.grid_columnconfigure(1, weight=1)

        self.lbl_state_hdr = ctk.CTkLabel(
            meta, text=self._t("vision_screen_lbl"), font=theme.font(11, "bold"), text_color=theme.TEXT_MUTED
        )
        self.lbl_state_hdr.grid(row=0, column=0, padx=(10, 6), pady=(8, 2), sticky="w")

        self.lbl_state_val = ctk.CTkLabel(
            meta, text="-", font=theme.font(11, "bold", mono=True), text_color=theme.TEXT_PRIMARY, anchor="w"
        )
        self.lbl_state_val.grid(row=0, column=1, padx=(0, 10), pady=(8, 2), sticky="ew")

        self.lbl_loot_hdr = ctk.CTkLabel(
            meta, text=self._t("vision_loot_lbl"), font=theme.font(11, "bold"), text_color=theme.TEXT_MUTED
        )
        self.lbl_loot_hdr.grid(row=1, column=0, padx=(10, 6), pady=(2, 8), sticky="w")

        self.lbl_loot_val = ctk.CTkLabel(
            meta, text="-", font=theme.font(11, "bold", mono=True), text_color=theme.DATA_GOLD, anchor="w"
        )
        self.lbl_loot_val.grid(row=1, column=1, padx=(0, 10), pady=(2, 8), sticky="ew")

    @property
    def is_active(self) -> bool:
        return self._active

    def set_enabled(self, enabled: bool) -> None:
        want = bool(enabled)
        if want == self._active:
            return
        self._active = want
        if want:
            self._tick()
        else:
            self.stop()

    def _clear_preview_image(self) -> None:
        """Önce Tk etiketindeki görsel bağını koparıp sonra CTkImage referansını serbest bırakır."""
        try:
            if self.lbl_preview.winfo_exists():
                if hasattr(self.lbl_preview, "_label"):
                    self.lbl_preview._label.configure(image="")
                self.lbl_preview.configure(image=None, text=self._t("vision_waiting"))
        except Exception:
            pass
        self._ctk_image = None

    def stop(self) -> None:
        self._active = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self._clear_preview_image()

    def _tick(self) -> None:
        if not self._active:
            return
        self._after_id = None
        self.render_once()
        if self._active:
            try:
                self._after_id = self.after(self.POLL_INTERVAL_MS, self._tick)
            except Exception:
                self._after_id = None

    def render_once(self) -> bool:
        """Yalnızca aktifken RAM'deki son kareyi tek seferlik ölçekler ve HUD'a çizer."""
        if not self._active:
            return False
        self.render_count += 1
        snap = self._snapshot_provider() or {}
        self._last_snapshot = snap
        self._update_meta_labels(snap)

        frame = snap.get("frame")
        if frame is None:
            self._clear_preview_image()
            return False

        try:
            from PIL import Image

            pil_im = Image.fromarray(frame)
            pil_im = pil_im.resize(self.PREVIEW_SIZE, Image.Resampling.BILINEAR)
            new_img = ctk.CTkImage(light_image=pil_im, dark_image=pil_im, size=self.PREVIEW_SIZE)
            self.lbl_preview.configure(image=new_img, text="")
            self._ctk_image = new_img
            return True
        except Exception:
            self._clear_preview_image()
            return False

    def _update_meta_labels(self, snap: Dict[str, Any]) -> None:
        lang = self._get_lang()
        st = translate_screen_state(lang, str(snap.get("screen_state", "")))
        self.lbl_state_val.configure(text=st or "-")
        eg = int(snap.get("enemy_gold", 0))
        ee = int(snap.get("enemy_elixir", 0))
        ed = int(snap.get("enemy_dark_elixir", 0))
        if eg > 0 or ee > 0 or ed > 0:
            self.lbl_loot_val.configure(
                text=self._t(
                    "vision_loot_fmt",
                    gold=self._fmt_compact(eg),
                    elixir=self._fmt_compact(ee),
                    dark=self._fmt_compact(ed),
                )
            )
        else:
            self.lbl_loot_val.configure(text="-")

    def update_texts(self, translate: Optional[Callable[..., str]] = None) -> None:
        if translate is not None:
            self._t = translate
        self.lbl_title.configure(text=self._t("vision_title"))
        self.lbl_fps.configure(text=self._t("vision_fps_badge"))
        self.lbl_state_hdr.configure(text=self._t("vision_screen_lbl"))
        self.lbl_loot_hdr.configure(text=self._t("vision_loot_lbl"))
        if self._ctk_image is None:
            self.lbl_preview.configure(text=self._t("vision_waiting"))
        if self._last_snapshot:
            self._update_meta_labels(self._last_snapshot)
