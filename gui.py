#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen — Modern Masaüstü Kontrol Kabuğu (gui.py)
CustomTkinter tabanlı; sol kenar çubuğu (Genel Bakış, Analiz, Strateji, Sistem),
kalıcı bağlantı/kontrol alanı, toast bildirimleri, widget yok etmeden (in-place)
TR/EN dil değişimi ve `ui/pages/` sayfa kontrolcülerini yöneten ince orkestratör.
"""

import os
import sys

# Sanal ortam (.venv) otomatik geçiş desteği
if not getattr(sys, "frozen", False):
    _VENV_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv", "bin", "python")
    if os.path.exists(_VENV_PY) and os.path.realpath(sys.executable) != os.path.realpath(_VENV_PY):
        os.execv(_VENV_PY, [_VENV_PY] + sys.argv)

import queue
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk

from bot import LootingenBot
from calibrate import generate_calibration_outputs
from config import (
    APP_VERSION_LABEL,
    ARMY_PROFILES,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SETTINGS_FILE,
    ConfigManager,
    SessionManager,
    config,
    session_manager,
)
from i18n import (
    ADB_RAW_DISCONNECTED,
    BOT_STATUS_READY,
    LABEL_TO_LANGUAGE,
    LANGUAGE_LABELS,
    SCREEN_STATE_WAITING,
    STATUS_TOKENS_DANGER,
    STATUS_TOKENS_WARNING,
    tr,
    translate_adb_status,
    translate_army_label,
    translate_bot_status,
    translate_screen_state,
)
from stats_store import BattleHistoryStore, battle_history_store
from ui import theme
from ui.dashboard_widgets import SummaryEvent, resolve_pipeline_stage
from ui.pages import AnalyticsPage, DashboardPage, StrategyPage, SystemPage
from ui.pages._common import (
    add_labeled_entry,
    add_switch_box,
    build_page_header,
    make_settings_card,
)
from ui.pages.analytics import fmt_compact as _fmt_compact
from ui.pages.dashboard import classify_log_tag as _classify_log_tag
from ui.profiles import PROFILES_FILE, ProfileManager, format_loot_millions
from ui.scroll import ScrollRouter, compute_scroll_units
from ui.sidebar import Sidebar
from ui.toast import ToastManager

# ============================================================================
# TASARIM TOKEN'LARI (ui/theme.py tek kaynak; geriye dönük kısa adlar)
# ============================================================================
theme.apply_appearance()

BG_MAIN = theme.BG
BG_CARD_INNER = theme.SURFACE_ELEVATED
BG_SURFACE_ALT = theme.SURFACE_SUNKEN
BORDER_COLOR = theme.BORDER

ACCENT_PRIMARY = theme.ACCENT
ACCENT_CYAN = theme.ACCENT
ACCENT_GREEN = theme.SUCCESS
ACCENT_AMBER = theme.WARNING
ACCENT_RED = theme.DANGER
ACCENT_PURPLE = theme.INFO

TEXT_PRIMARY = theme.TEXT_PRIMARY
TEXT_MUTED = theme.TEXT_MUTED

PAGE_KEYS: Tuple[str, ...] = ("dashboard", "analytics", "strategy", "system")
PAGE_ALIASES: Dict[str, str] = {
    "control": "dashboard",
    "monitor": "dashboard",
    "logs": "dashboard",
    "history": "analytics",
    "settings": "strategy",
}


class LootingenApp(ctk.CTk):
    """Lootingen — Sidebar kabuklu, titremesiz anlık TR/EN dil destekli ana pencere."""

    def __init__(
        self,
        cfg: ConfigManager = config,
        sessions: SessionManager = session_manager,
        battle_store: BattleHistoryStore = battle_history_store,
        lang_override: Optional[str] = None,
        profiles: Optional[ProfileManager] = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.sessions = sessions
        self.battle_store = battle_store
        self.lang: str = lang_override if lang_override in ("tr", "en") else self.cfg.get_language()
        if lang_override in ("tr", "en"):
            self.cfg.set("language", lang_override, persist=False)

        if profiles is not None:
            self.profiles = profiles
        else:
            cfg_path = getattr(self.cfg, "settings_path", SETTINGS_FILE)
            prof_path = (
                PROFILES_FILE
                if Path(cfg_path) == SETTINGS_FILE
                else Path(cfg_path).parent / "profiles.json"
            )
            self.profiles = ProfileManager(profiles_path=prof_path, cfg=self.cfg, lang=self.lang)

        self.title(self._t("window_title", version=APP_VERSION_LABEL))
        self.geometry("1260x860")
        self.minsize(1080, 720)
        self.configure(fg_color=BG_MAIN)

        # Thread-safe UI kuyruğu ve paylaşılan durum değişkenleri
        self._ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self._active_page: str = "dashboard"
        self._analytics_session_only: bool = False
        self._last_analytics_sig: Optional[Tuple[Any, ...]] = None
        self._last_chart_size: Tuple[int, int] = (0, 0)
        self._last_history_version: int = -1
        self._last_saved_session_sig: Optional[Tuple[int, ...]] = None
        self._last_stats_snapshot: Dict[str, Any] = {}
        self._log_history: List[str] = []
        self._summary_events: List[SummaryEvent] = []
        self._max_log_history: int = 2500
        self._max_summary_events: int = 400
        self._log_filter_text: str = ""
        self._activity_mode: str = "summary"
        self._last_pattern_name: str = "-"
        self._an_filter_text: str = ""
        self._an_exit_filter_key: str = "all"
        self._cached_recent_battles: List[Dict[str, Any]] = []
        self._calibrating: bool = False
        self._last_calibration_report: Optional[Dict[str, Any]] = None
        self._last_calibration_error: str = ""
        self._last_calibration_time: str = ""
        self._device_resolution: Optional[Tuple[int, int]] = None
        self._active_profile_id: str = self.profiles.get_active_profile_id()
        self._i18n_bindings: List[Tuple[Any, str, str]] = []

        self._refresh_i18n_mappings()

        # Paylaşılan Tk değişkenleri
        self.sim_mode_var = ctk.BooleanVar(value=False)
        self.wall_switch_var = ctk.BooleanVar(value=bool(self.cfg.get("auto_wall_upgrade", True)))
        self.auto_save_session_var = ctk.BooleanVar(value=bool(self.cfg.get("auto_save_session", True)))
        self.smart_early_exit_var = ctk.BooleanVar(value=self.cfg.get_smart_early_exit())
        self.randomize_pattern_var = ctk.BooleanVar(value=self.cfg.get_randomize_attack_pattern())
        self.use_scrcpy_var = ctk.BooleanVar(value=self.cfg.get_use_scrcpy())
        self.use_event_troop_var = ctk.BooleanVar(value=self.cfg.get_use_event_troop())
        self.stop_on_loot_target_var = ctk.BooleanVar(value=self.cfg.get_stop_on_loot_target())
        self.log_autoscroll_var = ctk.BooleanVar(value=True)
        self.vision_hud_var = ctk.BooleanVar(value=False)

        self.bot = LootingenBot(
            cfg=self.cfg,
            on_log=self._enqueue_log,
            on_stats_update=self._enqueue_stats,
            battle_store=self.battle_store,
        )
        self.toasts = ToastManager(self)
        self.scroll_router = ScrollRouter(self)

        self._build_layout()
        self._install_mousewheel_bindings()
        self._append_log_line(self._t("init_log_v2_msg", version=APP_VERSION_LABEL))
        self._load_settings_into_inputs()
        self.refresh_analytics_view()
        self.switch_page("dashboard")

        self.after(120, self._check_adb_async)
        self.after(60, self._poll_ui_queue)
        self.after(500, self._tick_uptime)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ========================================================================
    # DİL (i18n) YARDIMCILARI VE TİTREMESİZ YERİNDE (IN-PLACE) DİL DEĞİŞİMİ
    # ========================================================================
    def _t(self, key: str, /, **kwargs: Any) -> str:
        return tr(self.lang, key, **kwargs)

    def _bind_i18n(self, widget: Any, key: str, prop: str = "text") -> Any:
        """Widget'ı yerinde dil güncellemesi için kayıt defterine ekler."""
        self._i18n_bindings.append((widget, prop, key))
        return widget

    def _refresh_i18n_mappings(self) -> None:
        self._army_key_to_label = {
            key: translate_army_label(self.lang, key, str(prof["label"]))
            for key, prof in ARMY_PROFILES.items()
        }
        self._army_label_to_key = {v: k for k, v in self._army_key_to_label.items()}

        self._wall_pref_key_to_label = {
            "both": self._t("wall_pref_both"),
            "gold": self._t("wall_pref_gold"),
            "elixir": self._t("wall_pref_elixir"),
        }
        self._wall_pref_label_to_key = {v: k for k, v in self._wall_pref_key_to_label.items()}

        self._early_exit_key_to_label = {
            "wait_one_star": self._t("ee_mode_wait_star"),
            "immediate": self._t("ee_mode_immediate"),
        }
        self._early_exit_label_to_key = {v: k for k, v in self._early_exit_key_to_label.items()}

        self._an_exit_key_to_label = {
            "all": self._t("an_filter_all"),
            "smart_exit": self._t("exit_smart_exit"),
            "low_loot": self._t("exit_low_loot"),
            "timeout": self._t("exit_timeout"),
            "natural": self._t("exit_natural"),
        }
        self._an_exit_label_to_key = {v: k for k, v in self._an_exit_key_to_label.items()}

    def set_language(self, lang_code: str, persist: bool = True) -> None:
        """Panel dilini widget yok etmeden, titremesiz ve anında Türkçe (`tr`) veya İngilizce (`en`) yapar."""
        target = str(lang_code).strip().lower()
        if target not in ("tr", "en") or target == self.lang:
            return
        self.lang = target
        self.cfg.set("language", target, persist=persist)
        self._refresh_i18n_mappings()
        self._apply_language_in_place()
        lang_name = LANGUAGE_LABELS.get(target, target)
        self.bot.log(self._t("log_language_changed", lang=lang_name))
        self.toasts.show(self._t("toast_language_changed", lang=lang_name), kind="info")

    def toggle_language(self) -> None:
        self.set_language("en" if self.lang == "tr" else "tr", persist=True)

    def _on_language_changed(self, selected_label: str) -> None:
        code = LABEL_TO_LANGUAGE.get(selected_label, "tr")
        self.set_language(code, persist=True)

    def _apply_language_in_place(self) -> None:
        """Tüm mevcut widget'ların metinlerini yok etmeden/yeniden kurmadan yerinde günceller."""
        self.title(self._t("window_title", version=APP_VERSION_LABEL))
        if hasattr(self, "sidebar"):
            self.sidebar.update_texts(self._t)

        for widget, prop, key in list(self._i18n_bindings):
            try:
                if not widget.winfo_exists():
                    continue
                if prop == "placeholder_text":
                    widget.configure(placeholder_text=self._t(key))
                else:
                    widget.configure(**{prop: self._t(key)})
            except Exception:
                pass

        army_key = str(self.cfg.get("army_type", "dragon"))
        if army_key not in self._army_key_to_label:
            army_key = "dragon"
        self.army_selector_settings.configure(values=list(self._army_label_to_key.keys()))
        self.army_selector_settings.set(self._army_key_to_label[army_key])

        wall_pref_key = str(self.cfg.get("wall_resource_pref", "both"))
        self.wall_pref_menu.configure(values=list(self._wall_pref_label_to_key.keys()))
        self.wall_pref_menu.set(
            self._wall_pref_key_to_label.get(wall_pref_key, self._t("wall_pref_both"))
        )

        ee_mode_key = self.cfg.get_early_exit_star_mode()
        self.early_exit_mode_menu.configure(values=list(self._early_exit_label_to_key.keys()))
        self.early_exit_mode_menu.set(
            self._early_exit_key_to_label.get(ee_mode_key, self._t("ee_mode_wait_star"))
        )

        self.language_selector.set(LANGUAGE_LABELS.get(self.lang, LANGUAGE_LABELS["tr"]))

        if hasattr(self, "an_exit_filter_menu"):
            self.an_exit_filter_menu.configure(values=list(self._an_exit_label_to_key.keys()))
            self.an_exit_filter_menu.set(
                self._an_exit_key_to_label.get(self._an_exit_filter_key, self._t("an_filter_all"))
            )

        if hasattr(self, "battles_tree"):
            for col_id, key in (
                ("time", "an_col_time"),
                ("pattern", "an_col_pattern"),
                ("loot", "an_col_loot"),
                ("duration", "an_col_dur"),
                ("exit", "an_col_exit"),
            ):
                self.battles_tree.heading(col_id, text=self._t(key))

        if hasattr(self, "state_pipeline"):
            self.state_pipeline.update_texts(self._t)
        if hasattr(self, "vision_hud"):
            self.vision_hud.update_texts(self._t)
        self._refresh_profile_ui()
        self._render_device_resolution()
        self._sync_control_buttons_state()
        self._render_calibration_result()
        self._rebuild_summary_textbox()
        self._update_log_count_badge()

        if self._last_stats_snapshot:
            self._apply_stats_to_widgets(self._last_stats_snapshot)
        else:
            ready_txt = translate_bot_status(self.lang, BOT_STATUS_READY)
            self.lbl_bot_status.configure(text=ready_txt)
            self.sidebar.set_status(ready_txt, ACCENT_GREEN)
            self.lbl_screen_state.configure(
                text=self._t("hero_screen_lbl", screen=translate_screen_state(self.lang, SCREEN_STATE_WAITING))
            )
            self.lbl_last_pattern.configure(text=self._t("hero_pattern_lbl", pattern="-"))
            self.lbl_hero_walls.configure(text=self._t("hero_walls_badge", walls=0))
            self.adb_badge.configure(text=self._t("adb_checking"))
            if hasattr(self, "lbl_sys_adb"):
                self.lbl_sys_adb.configure(text=self._t("adb_checking"))
            self._update_uptime_display()

        self._last_analytics_sig = None
        self.refresh_analytics_view(force=True)

    # ========================================================================
    # MOUSE TEKERLEĞİ VE TOUCHPAD KAYDIRMA YÖNLENDİRİCİSİ (ui/scroll.py)
    # ========================================================================
    @staticmethod
    def _compute_scroll_units(
        delta: int, platform: str = sys.platform, direction: Optional[int] = None
    ) -> int:
        return compute_scroll_units(delta, platform=platform, direction=direction)

    def _install_mousewheel_bindings(self) -> None:
        self.scroll_router.install()

    def _bind_direct_scroll_intercept(self, widget: Any) -> None:
        self.scroll_router.bind_direct_intercept(widget)

    # ========================================================================
    # ANA İSKELET, PAYLAŞILAN BİLEŞENLER VE SAYFA DELEGASYONU
    # ========================================================================
    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = Sidebar(
            self,
            translate=self._t,
            version_label=APP_VERSION_LABEL,
            on_navigate=self.switch_page,
            on_start=self._on_start_clicked,
            on_pause=self._on_pause_clicked,
            on_stop=self._on_stop_clicked,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.adb_badge = self.sidebar.adb_badge
        self.capture_badge = self.sidebar.capture_badge
        self.btn_start = self.sidebar.btn_start
        self.btn_pause = self.sidebar.btn_pause
        self.btn_stop = self.sidebar.btn_stop
        self._nav_buttons = self.sidebar.nav_buttons
        self.sidebar.set_status(translate_bot_status(self.lang, BOT_STATUS_READY), ACCENT_GREEN)

        self.pages_container = ctk.CTkFrame(self, fg_color="transparent")
        self.pages_container.grid(
            row=0, column=1, padx=theme.PAGE_PAD, pady=(18, 16), sticky="nsew"
        )
        self.pages_container.grid_columnconfigure(0, weight=1)
        self.pages_container.grid_rowconfigure(0, weight=1)

        self._pages: Dict[str, ctk.CTkFrame] = {}
        for key in PAGE_KEYS:
            page = ctk.CTkFrame(self.pages_container, fg_color=BG_MAIN, corner_radius=0)
            page.grid(row=0, column=0, sticky="nsew")
            self._pages[key] = page

        self.dashboard_page = DashboardPage(self, self._pages["dashboard"])
        self.analytics_page = AnalyticsPage(self, self._pages["analytics"])
        self.strategy_page = StrategyPage(self, self._pages["strategy"])
        self.system_page = SystemPage(self, self._pages["system"])

        self.dashboard_page.build()
        self.analytics_page.build()
        self.strategy_page.build()
        self.system_page.build()

        self._update_capture_badge(
            {"capture_engine": "scrcpy_idle" if self.cfg.get_use_scrcpy() else "adb"}
        )

    def switch_page(self, page_key: str) -> None:
        """Aktif sayfayı değiştirir ('dashboard' | 'analytics' | 'strategy' | 'system')."""
        canonical = PAGE_ALIASES.get(page_key, page_key)
        if canonical not in self._pages:
            canonical = "dashboard"
        self._active_page = canonical
        self._pages[canonical].tkraise()
        self.sidebar.set_active(canonical)

        if canonical == "analytics":
            self.refresh_analytics_view()

    def _build_page_header(
        self, page: ctk.CTkFrame, title_key: str, subtitle_key: str
    ) -> ctk.CTkFrame:
        return build_page_header(self, page, title_key, subtitle_key)

    def _make_settings_card(
        self,
        parent: ctk.CTkFrame,
        row: int,
        col: int,
        title_key: str,
        padx: Tuple[int, int],
        columnspan: int = 1,
    ) -> ctk.CTkFrame:
        return make_settings_card(
            self, parent, row, col, title_key, padx, columnspan=columnspan
        )

    def _add_labeled_entry(
        self,
        parent: ctk.CTkFrame,
        label_key: str,
        label_color: str,
        row: int,
        col: int = 0,
        padx: Tuple[int, int] = (16, 16),
        suffix_text: str = "",
    ) -> ctk.CTkEntry:
        return add_labeled_entry(
            self, parent, label_key, label_color, row, col=col, padx=padx, suffix_text=suffix_text
        )

    def _add_switch_box(
        self,
        parent: ctk.CTkFrame,
        row: int,
        title_key: str,
        desc_key: str,
        variable: ctk.BooleanVar,
        color: str,
        command: Any = None,
        padx: Tuple[int, int] = (16, 16),
        pady_bottom: int = 8,
    ) -> None:
        add_switch_box(
            self,
            parent,
            row,
            title_key,
            desc_key,
            variable,
            color,
            command=command,
            padx=padx,
            pady_bottom=pady_bottom,
        )

    @staticmethod
    def _set_entry_text(entry: ctk.CTkEntry, text: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, text)

    def _load_settings_into_inputs(self) -> None:
        army_key = str(self.cfg.get("army_type", "dragon"))
        if army_key not in self._army_key_to_label:
            army_key = "dragon"
        self.army_selector_settings.set(self._army_key_to_label[army_key])
        self.language_selector.set(LANGUAGE_LABELS.get(self.lang, LANGUAGE_LABELS["tr"]))

        self.wall_switch_var.set(bool(self.cfg.get("auto_wall_upgrade", True)))
        self.auto_save_session_var.set(bool(self.cfg.get("auto_save_session", True)))
        self.smart_early_exit_var.set(self.cfg.get_smart_early_exit())
        self.randomize_pattern_var.set(self.cfg.get_randomize_attack_pattern())
        self.use_scrcpy_var.set(self.cfg.get_use_scrcpy())
        self.use_event_troop_var.set(self.cfg.get_use_event_troop())
        self.stop_on_loot_target_var.set(self.cfg.get_stop_on_loot_target())

        self._set_entry_text(
            self.entry_min_total_loot, format_loot_millions(self.cfg.get_min_total_loot())
        )
        self._set_entry_text(self.entry_wall_thresh, str(self.cfg.get_wall_threshold_millions()))
        self._set_entry_text(self.entry_max_walls_batch, str(self.cfg.get_max_walls_per_batch()))
        self._set_entry_text(self.entry_early_exit_sec, str(self.cfg.get_early_exit_sec()))

        t_m = self.cfg.get_loot_target_millions()
        if hasattr(self, "entry_loot_target"):
            self._set_entry_text(self.entry_loot_target, str(t_m) if t_m > 0 else "")

        wall_pref_key = str(self.cfg.get("wall_resource_pref", "both"))
        self.wall_pref_menu.set(
            self._wall_pref_key_to_label.get(wall_pref_key, self._t("wall_pref_both"))
        )
        ee_mode_key = self.cfg.get_early_exit_star_mode()
        self.early_exit_mode_menu.set(
            self._early_exit_key_to_label.get(ee_mode_key, self._t("ee_mode_wait_star"))
        )
        self._refresh_profile_ui()

    # ========================================================================
    # SAYFA KONTROLCÜ DELEGASYONLARI (Geriye Dönük Uyumluluk & Sayfalar Arası Senkron)
    # ========================================================================
    def _set_activity_mode(self, mode: str) -> None:
        self.dashboard_page.set_activity_mode(mode)

    def _on_vision_hud_toggled(self) -> None:
        self.dashboard_page.on_vision_hud_toggled()

    def _append_log_line(self, line: str) -> None:
        self.dashboard_page.append_log_line(line)

    def _rebuild_summary_textbox(self) -> None:
        self.dashboard_page.rebuild_summary_textbox()

    def _update_log_count_badge(self, visible_count: Optional[int] = None) -> None:
        self.dashboard_page.update_log_count_badge(visible_count=visible_count)

    def _clear_logs(self) -> None:
        self.dashboard_page.clear_logs()

    def refresh_analytics_view(self, force: bool = False) -> bool:
        return self.analytics_page.refresh(force=force)

    def reset_analytics_history(self) -> None:
        self.analytics_page.reset_analytics_history()

    def _on_loot_target_committed(self, _event: Any = None) -> None:
        self.analytics_page.on_loot_target_committed(_event)

    def _refresh_profile_ui(self) -> None:
        if hasattr(self, "strategy_page"):
            self.strategy_page.refresh_profile_ui()

    def apply_strategy_profile(self, profile_id: str) -> None:
        self.strategy_page.apply_strategy_profile(profile_id)

    def _on_min_loot_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        self.strategy_page.on_min_loot_committed(_event, show_toast=show_toast)

    def _on_early_exit_sec_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        self.strategy_page.on_early_exit_sec_committed(_event, show_toast=show_toast)

    def _on_wall_thresh_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        self.strategy_page.on_wall_thresh_committed(_event, show_toast=show_toast)

    def _on_wall_batch_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        self.strategy_page.on_wall_batch_committed(_event, show_toast=show_toast)

    def _commit_pending_strategy_inputs(self) -> None:
        self.strategy_page.commit_pending_strategy_inputs()

    def _on_early_exit_mode_changed(self, selected_label: str) -> None:
        self.strategy_page.on_early_exit_mode_changed(selected_label)

    def _on_wall_pref_changed(self, selected_label: str) -> None:
        self.strategy_page.on_wall_pref_changed(selected_label)

    def _on_use_event_troop_toggled(self) -> None:
        self.strategy_page.on_use_event_troop_toggled()

    def _on_wall_switch_toggled(self) -> None:
        self.strategy_page.on_wall_switch_toggled()

    def _set_device_checklist_visible(self, connected: bool) -> None:
        if hasattr(self, "system_page"):
            self.system_page.set_device_checklist_visible(connected)

    def _render_device_resolution(self) -> None:
        if hasattr(self, "system_page"):
            self.system_page.render_device_resolution()

    def _apply_calibration_report(
        self, report: Dict[str, Any], timestamp: Optional[str] = None
    ) -> None:
        self.system_page.apply_calibration_report(report, timestamp=timestamp)

    def _render_calibration_result(self) -> None:
        if hasattr(self, "system_page"):
            self.system_page.render_calibration_result()

    def reset_settings_to_defaults(self) -> None:
        self.system_page.reset_settings_to_defaults()

    # ========================================================================
    # BOT KONTROL BUTONLARI VE KALİBRASYON
    # ========================================================================
    def _sync_control_buttons_state(self) -> None:
        if self.bot.is_running:
            self.btn_start.configure(state="disabled")
            self.btn_stop.configure(state="normal", text_color=TEXT_PRIMARY)
            if self.bot.is_paused:
                self.btn_pause.configure(
                    state="normal", text=self._t("btn_resume"), text_color=TEXT_PRIMARY
                )
            else:
                self.btn_pause.configure(
                    state="normal", text=self._t("btn_pause"), text_color=TEXT_PRIMARY
                )
        else:
            self.btn_start.configure(state="normal")
            self.btn_pause.configure(
                state="disabled", text=self._t("btn_pause"), text_color=TEXT_MUTED
            )
            self.btn_stop.configure(state="disabled", text_color=TEXT_MUTED)

        if hasattr(self, "btn_calibrate"):
            if self._calibrating:
                self.btn_calibrate.configure(state="disabled", text=self._t("btn_calibrating"))
            else:
                self.btn_calibrate.configure(state="normal", text=self._t("btn_calibrate"))

    def _save_current_session_if_needed(self) -> None:
        if not bool(self.cfg.get("auto_save_session", True)):
            return
        if not self.bot.has_session_activity():
            return
        sig = self.bot.get_session_signature()
        if self._last_saved_session_sig == sig:
            return
        rec = self.bot.build_session_record()
        self.sessions.add_session(rec)
        self._last_saved_session_sig = sig

    def _on_start_clicked(self) -> None:
        self._commit_pending_strategy_inputs()
        sim = bool(self.sim_mode_var.get())
        self._last_saved_session_sig = None
        self.bot.start(simulation_mode=sim)
        self._sync_control_buttons_state()
        self._update_uptime_display()
        self.toasts.show(self._t("toast_bot_started"), kind="success")

    def _on_pause_clicked(self) -> None:
        if self.bot.is_paused:
            self.bot.resume()
            self.toasts.show(self._t("toast_bot_resumed"), kind="info")
        else:
            self.bot.pause()
            self.toasts.show(self._t("toast_bot_paused"), kind="warning")
        self._sync_control_buttons_state()
        self._update_uptime_display()

    def _on_stop_clicked(self) -> None:
        self.bot.stop()
        self._save_current_session_if_needed()
        self._sync_control_buttons_state()
        self._update_uptime_display()
        if hasattr(self, "state_pipeline"):
            self.state_pipeline.set_stage(-1)
        self.toasts.show(self._t("toast_bot_stopped"), kind="warning")

    def _on_reset_stats_clicked(self) -> None:
        self._save_current_session_if_needed()
        self.bot.reset_session_stats()
        self._last_saved_session_sig = None
        self._update_uptime_display()
        self.refresh_analytics_view()
        self.toasts.show(self._t("toast_stats_reset"), kind="info")

    def _on_calibrate_clicked(self) -> None:
        if self._calibrating:
            return
        self._calibrating = True
        self._last_calibration_error = ""
        self._sync_control_buttons_state()
        self._enqueue_log(self._t("log_calibration_start"))

        def _worker() -> None:
            try:
                report = generate_calibration_outputs()
                self._ui_queue.put(("CALIBRATE_DONE", ("ok", report)))
            except Exception as exc:
                self._ui_queue.put(("CALIBRATE_DONE", ("err", str(exc))))

        threading.Thread(target=_worker, daemon=True).start()

    def _detect_device_resolution_safe(self, connected: bool) -> Optional[Tuple[int, int]]:
        """Bağlı cihazın ekran çözünürlüğünü ekstra screencap almadan (RAM kare veya wm size) okur."""
        if not connected:
            return None
        if self.bot.adb.simulation_mode:
            return (SCREEN_WIDTH, SCREEN_HEIGHT)
        frame = self.bot.adb.get_last_frame()
        if frame is not None and getattr(frame, "ndim", 0) >= 2:
            h, w = int(frame.shape[0]), int(frame.shape[1])
            if w > 0 and h > 0:
                return (w, h)
        try:
            rc, out_txt, _, timed_out = self.bot.adb._run_adb_safe(
                self.bot.adb._adb_cmd(["shell", "wm", "size"]),
                timeout_sec=3.0,
                binary_output=False,
                label="wm_size",
            )
            if not timed_out and rc == 0 and isinstance(out_txt, str):
                matches = re.findall(r"(\d+)\s*x\s*(\d+)", out_txt)
                if matches:
                    w_str, h_str = matches[-1]
                    return (int(w_str), int(h_str))
        except Exception:
            pass
        return None

    def _check_adb_async(self) -> None:
        def _worker() -> None:
            ok, _, _ = self.bot.refresh_adb_status()
            res = self._detect_device_resolution_safe(ok)
            self._ui_queue.put(("DEVICE_RES", res))

        threading.Thread(target=_worker, daemon=True).start()

    # ========================================================================
    # THREAD-SAFE KUYRUK VE CANLI GÜNCELLEME
    # ========================================================================
    def _enqueue_log(self, msg: str) -> None:
        self._ui_queue.put(("LOG", msg))

    def _enqueue_stats(self, stats: Dict[str, Any]) -> None:
        self._ui_queue.put(("STATS", stats))

    def _poll_ui_queue(self) -> None:
        try:
            while True:
                event_type, payload = self._ui_queue.get_nowait()
                if event_type == "LOG":
                    self._append_log_line(str(payload))
                elif event_type == "STATS":
                    self._apply_stats_to_widgets(payload)
                elif event_type == "DEVICE_RES":
                    self._device_resolution = payload
                    self._render_device_resolution()
                elif event_type == "CALIBRATE_DONE":
                    self._calibrating = False
                    if isinstance(payload, tuple) and len(payload) == 2:
                        status_tag, data = payload
                        if status_tag == "ok" and isinstance(data, dict):
                            self._apply_calibration_report(data)
                            self._append_log_line(
                                self._t(
                                    "log_calibration_done",
                                    state=data.get("state_accuracy", "-"),
                                    enemy=data.get("enemy_loot_accuracy", "-"),
                                    own=data.get("own_resources_accuracy", "-"),
                                )
                            )
                            self.toasts.show(self._t("toast_calibration_done"), kind="success")
                        else:
                            self._last_calibration_error = str(data)
                            self._render_calibration_result()
                            self._append_log_line(self._t("log_calibration_error", error=str(data)))
                            self.toasts.show(self._t("toast_calibration_error"), kind="error")
                    self._sync_control_buttons_state()
        except queue.Empty:
            pass
        self.after(60, self._poll_ui_queue)

    def _update_capture_badge(self, metrics: Dict[str, Any]) -> None:
        if not hasattr(self, "capture_badge"):
            return
        engine = str(metrics.get("capture_engine", "adb"))
        avg_ms = float(metrics.get("capture_avg_ms", 0.0))
        ms_str = f"{avg_ms:.1f}" if avg_ms < 10.0 else f"{int(round(avg_ms))}"

        if engine == "scrcpy":
            text = self._t("cap_scrcpy", ms=ms_str) if avg_ms > 0 else self._t("cap_scrcpy_ready")
            color = ACCENT_GREEN if avg_ms < 50.0 else ACCENT_AMBER
        elif engine == "scrcpy_idle":
            text = self._t("cap_scrcpy_ready")
            color = theme.TEXT_SECONDARY
        elif engine == "adb_fallback":
            text = (
                self._t("cap_adb_fallback", ms=ms_str)
                if avg_ms > 0
                else self._t("cap_adb_fallback_wait")
            )
            color = ACCENT_AMBER
        elif engine == "simulation":
            text = self._t("cap_sim", ms=ms_str) if avg_ms > 0 else self._t("cap_sim_ready")
            color = theme.TEXT_SECONDARY
        else:
            text = self._t("cap_adb", ms=ms_str) if avg_ms > 0 else self._t("cap_adb_ready")
            color = TEXT_MUTED

        self.capture_badge.configure(text=text, text_color=color)
        if hasattr(self, "lbl_sys_capture") and self.lbl_sys_capture.winfo_exists():
            self.lbl_sys_capture.configure(text=text, text_color=color)

    def _update_uptime_display(self, metrics: Optional[Dict[str, Any]] = None) -> None:
        m = metrics if metrics is not None else self.bot.get_live_metrics()
        lph = int(m.get("loot_per_hour", 0))
        uptime_txt = str(m.get("uptime_text", "00:00:00"))
        attacks = int(self._last_stats_snapshot.get("total_attacks", self.bot.stats.get("total_attacks", 0)))

        self.lbl_hero_lph.configure(text=_fmt_compact(lph))
        self.lbl_hero_uptime.configure(
            text=self._t("hero_uptime_sub", uptime=uptime_txt, attacks=attacks)
        )
        self._update_capture_badge(m)

    def _tick_uptime(self) -> None:
        self._update_uptime_display()
        self.after(500, self._tick_uptime)

    def _apply_stats_to_widgets(self, s: Dict[str, Any]) -> None:
        self._last_stats_snapshot = dict(s)

        adb_ok = bool(s.get("adb_connected", False))
        adb_raw = str(s.get("adb_status_text", ADB_RAW_DISCONNECTED))
        adb_text = translate_adb_status(self.lang, adb_raw)
        if adb_ok:
            adb_color = theme.TEXT_SECONDARY if s.get("simulation_mode") else ACCENT_GREEN
        else:
            adb_color = ACCENT_RED
        adb_formatted = self._t("adb_prefix", text=adb_text)
        self.adb_badge.configure(text=adb_formatted, text_color=adb_color)
        if hasattr(self, "lbl_sys_adb") and self.lbl_sys_adb.winfo_exists():
            self.lbl_sys_adb.configure(text=adb_text, text_color=adb_color)
        serial_txt = str(s.get("adb_serial", "")).strip() or ("SIM" if s.get("simulation_mode") else "-")
        if hasattr(self, "lbl_sys_serial") and self.lbl_sys_serial.winfo_exists():
            self.lbl_sys_serial.configure(
                text=serial_txt,
                text_color=TEXT_PRIMARY if adb_ok else TEXT_MUTED,
            )
        self._set_device_checklist_visible(adb_ok)
        if not adb_ok:
            if self._device_resolution is not None:
                self._device_resolution = None
                self._render_device_resolution()
        elif s.get("simulation_mode"):
            if self._device_resolution != (SCREEN_WIDTH, SCREEN_HEIGHT):
                self._device_resolution = (SCREEN_WIDTH, SCREEN_HEIGHT)
                self._render_device_resolution()

        self._update_uptime_display(s)

        tg = int(s.get("total_loot_gold", 0))
        te = int(s.get("total_loot_elixir", 0))
        tc = int(s.get("total_loot_combined", tg + te))
        walls = int(s.get("walls_upgraded", 0))

        self.lbl_tot_ge.configure(text=_fmt_compact(tc))
        self.lbl_hero_walls.configure(text=self._t("hero_walls_badge", walls=walls))

        bot_status = str(s.get("bot_status", BOT_STATUS_READY))
        screen_state = str(s.get("screen_state", SCREEN_STATE_WAITING))
        last_pat = str(s.get("last_pattern", "-"))
        self._last_pattern_name = last_pat

        if any(tok in bot_status for tok in STATUS_TOKENS_DANGER):
            status_color = ACCENT_RED
        elif any(tok in bot_status for tok in STATUS_TOKENS_WARNING):
            status_color = ACCENT_AMBER
        else:
            status_color = ACCENT_GREEN

        translated_status = translate_bot_status(self.lang, bot_status)
        self.lbl_bot_status.configure(text=translated_status, text_color=status_color)
        if hasattr(self, "sidebar"):
            self.sidebar.set_status(translated_status, status_color)
        self.lbl_screen_state.configure(
            text=self._t("hero_screen_lbl", screen=translate_screen_state(self.lang, screen_state))
        )
        self.lbl_last_pattern.configure(text=self._t("hero_pattern_lbl", pattern=last_pat))

        if hasattr(self, "state_pipeline"):
            stage_idx = resolve_pipeline_stage(
                screen_state,
                bot_status,
                is_running=bool(self.bot.is_running),
            )
            self.state_pipeline.set_stage(stage_idx)

        hist_ver = int(s.get("battle_history_version", 0))
        if hist_ver != self._last_history_version:
            self._last_history_version = hist_ver
            if self._active_page == "analytics":
                self.refresh_analytics_view()

    def _on_close(self) -> None:
        if hasattr(self, "scroll_router"):
            self.scroll_router.cancel()
        if hasattr(self, "vision_hud"):
            self.vision_hud.stop()
        self.bot.stop()
        self.destroy()


def _parse_cli_lang(argv: List[str]) -> Optional[str]:
    for idx, arg in enumerate(argv):
        if arg == "--lang" and idx + 1 < len(argv):
            val = argv[idx + 1].strip().lower()
            if val in ("tr", "en"):
                return val
        elif arg.startswith("--lang="):
            val = arg.split("=", 1)[1].strip().lower()
            if val in ("tr", "en"):
                return val
    return None


def main() -> None:
    lang_override = _parse_cli_lang(sys.argv[1:])
    app = LootingenApp(lang_override=lang_override)
    if "--test-init" in sys.argv:
        app.after(140, lambda: app.switch_page("analytics"))
        app.after(280, lambda: app.switch_page("strategy"))
        app.after(420, lambda: app.switch_page("system"))
        app.after(560, lambda: app.switch_page("dashboard"))
        app.after(700, app._on_close)
    app.mainloop()


if __name__ == "__main__":
    main()
