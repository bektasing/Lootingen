# -*- coding: utf-8 -*-
"""
Lootingen - System & Health Center Page (ui/pages/system.py)

Builds and manages the System page: Device & Connection Health (with conditional
connection checklist), Calibration & OCR Health (3 metric badges + timestamp),
and System Preferences & Reset Defaults.
"""

from datetime import datetime
from tkinter import messagebox
from typing import Any, Dict, Optional

import customtkinter as ctk

from config import DEFAULT_SETTINGS, SCREEN_HEIGHT, SCREEN_WIDTH
from i18n import LANGUAGE_LABELS
from ui import theme


class SystemPage:
    """Controller for the System & Health Center page."""

    def __init__(self, app: Any, page: ctk.CTkFrame) -> None:
        self.app = app
        self.page = page

    def build(self) -> None:
        """Build the System page layout and bind widget references onto app."""
        app = self.app
        page = self.page

        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        app._build_page_header(page, "page_system_title", "page_system_sub")

        scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1, uniform="sys")
        scroll.grid_columnconfigure(1, weight=1, uniform="sys")
        app.system_scroll = scroll

        # Card 1 (Top-Left): Device & Connection Health + Conditional Checklist
        c_dev = app._make_settings_card(scroll, 0, 0, "cfg_card_device", padx=(0, 7))
        status_box = ctk.CTkFrame(
            c_dev, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        status_box.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        status_box.grid_columnconfigure(1, weight=1)

        for r, key in enumerate(("sys_adb_lbl", "sys_serial_lbl", "sys_capture_lbl", "sys_res_lbl")):
            app._bind_i18n(
                ctk.CTkLabel(
                    status_box,
                    text=app._t(key),
                    font=theme.font(11, "bold"),
                    text_color=theme.TEXT_MUTED,
                ),
                key,
            ).grid(
                row=r,
                column=0,
                padx=(12, 8),
                pady=(8 if r == 0 else 2, 8 if r == 3 else 2),
                sticky="w",
            )

        app.lbl_sys_adb = ctk.CTkLabel(
            status_box,
            text=app._t("adb_checking"),
            font=theme.font(12, "bold"),
            text_color=theme.WARNING,
            anchor="w",
        )
        app.lbl_sys_adb.grid(row=0, column=1, padx=(0, 8), pady=(8, 2), sticky="ew")

        app.lbl_sys_serial = ctk.CTkLabel(
            status_box,
            text="-",
            font=theme.font(11, "bold", mono=True),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        app.lbl_sys_serial.grid(row=1, column=1, padx=(0, 8), pady=2, sticky="ew")

        app.lbl_sys_capture = ctk.CTkLabel(
            status_box,
            text="",
            font=theme.font(11, "bold"),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        app.lbl_sys_capture.grid(row=2, column=1, padx=(0, 8), pady=2, sticky="ew")

        app.lbl_sys_res = ctk.CTkLabel(
            status_box,
            text=app._t("sys_res_unknown"),
            font=theme.font(11, "bold", mono=True),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        app.lbl_sys_res.grid(row=3, column=1, padx=(0, 8), pady=(2, 8), sticky="ew")

        app.btn_refresh_adb = app._bind_i18n(
            theme.ghost_button(
                c_dev, app._t("btn_refresh_connection"), app._check_adb_async, height=32
            ),
            "btn_refresh_connection",
        )
        app.btn_refresh_adb.grid(row=2, column=0, padx=16, pady=(0, 8), sticky="ew")

        # Compact 3-item Connection Checklist (visible when disconnected, hidden when connected)
        app.sys_checklist_box = ctk.CTkFrame(
            c_dev,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=theme.RADIUS_MD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        app.sys_checklist_box.grid(row=3, column=0, padx=16, pady=(0, 12), sticky="ew")
        app.sys_checklist_box.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            theme.section_label(
                app.sys_checklist_box, app._t("sys_checklist_title"), text_color=theme.WARNING
            ),
            "sys_checklist_title",
        ).grid(row=0, column=0, padx=12, pady=(8, 3), sticky="w")
        for idx, chk_key in enumerate(("sys_checklist_1", "sys_checklist_2", "sys_checklist_3"), start=1):
            app._bind_i18n(
                ctk.CTkLabel(
                    app.sys_checklist_box,
                    text=app._t(chk_key),
                    font=theme.font(11),
                    text_color=theme.TEXT_SECONDARY,
                    wraplength=390,
                    anchor="w",
                    justify="left",
                ),
                chk_key,
            ).grid(row=idx, column=0, padx=12, pady=(0, 8 if idx == 3 else 2), sticky="ew")

        # Card 2 (Top-Right): Calibration & OCR Health
        c_cal = app._make_settings_card(scroll, 0, 1, "cfg_card_calibration", padx=(7, 0))
        cal_box = ctk.CTkFrame(
            c_cal, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        cal_box.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        cal_box.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            ctk.CTkLabel(
                cal_box,
                text=app._t("cfg_calibration_desc"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                wraplength=400,
                anchor="w",
                justify="left",
            ),
            "cfg_calibration_desc",
        ).grid(row=0, column=0, padx=12, pady=(8, 8), sticky="ew")

        app.btn_calibrate = app._bind_i18n(
            theme.primary_button(
                cal_box,
                app._t("btn_calibrate"),
                app._on_calibrate_clicked,
                height=34,
            ),
            "btn_calibrate",
        )
        app.btn_calibrate.grid(row=1, column=0, padx=12, pady=(0, 10), sticky="ew")

        # Structured OCR Result Badges (State, Enemy Loot, Own Resources + Timestamp)
        app.cal_badges_container = ctk.CTkFrame(
            c_cal, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        app.cal_badges_container.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="ew")
        app.cal_badges_container.grid_columnconfigure((0, 1, 2), weight=1, uniform="calb")

        app.lbl_cal_empty = ctk.CTkLabel(
            app.cal_badges_container,
            text=app._t("cal_result_none"),
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=390,
        )
        app.lbl_cal_empty.grid(row=0, column=0, columnspan=3, padx=12, pady=12, sticky="ew")

        app._cal_badge_frames = {}
        app._cal_badge_values = {}
        for col_i, (metric_key, title_key) in enumerate(
            (
                ("state_accuracy", "cal_badge_state"),
                ("enemy_loot_accuracy", "cal_badge_enemy"),
                ("own_resources_accuracy", "cal_badge_own"),
            )
        ):
            bf = ctk.CTkFrame(
                app.cal_badges_container,
                fg_color=theme.SURFACE_SUNKEN,
                corner_radius=theme.RADIUS_SM,
                border_width=1,
                border_color=theme.BORDER,
            )
            bf.grid(
                row=0,
                column=col_i,
                padx=(10 if col_i == 0 else 4, 10 if col_i == 2 else 4),
                pady=(8, 4),
                sticky="ew",
            )
            app._bind_i18n(
                ctk.CTkLabel(
                    bf,
                    text=app._t(title_key),
                    font=theme.font(10, "bold"),
                    text_color=theme.TEXT_MUTED,
                ),
                title_key,
            ).pack(anchor="w", padx=8, pady=(6, 1))
            val_lbl = ctk.CTkLabel(
                bf,
                text="-",
                font=theme.font(11, "bold", mono=True),
                text_color=theme.TEXT_PRIMARY,
            )
            val_lbl.pack(anchor="w", padx=8, pady=(0, 6))
            app._cal_badge_frames[metric_key] = bf
            app._cal_badge_values[metric_key] = val_lbl

        app.lbl_cal_time = ctk.CTkLabel(
            app.cal_badges_container,
            text="",
            font=theme.font(10, mono=True),
            text_color=theme.TEXT_MUTED,
            anchor="e",
        )
        app.lbl_cal_time.grid(row=1, column=0, columnspan=3, padx=12, pady=(0, 6), sticky="e")

        # Backward compatibility: summary text reference
        app.lbl_calibration_result = app.lbl_cal_empty
        self.render_calibration_result()

        # Card 3 (Bottom, Full Width): System Preferences & Settings Management
        c_prefs = app._make_settings_card(
            scroll, 1, 0, "cfg_card_sys_prefs", padx=(0, 0), columnspan=2
        )
        c_prefs.grid_columnconfigure((0, 1), weight=1, uniform="sysp")

        # Left column: Language + Auto-Save Session
        left_col = ctk.CTkFrame(c_prefs, fg_color="transparent")
        left_col.grid(row=1, column=0, sticky="nsew")
        left_col.grid_columnconfigure(0, weight=1)

        lang_box = ctk.CTkFrame(
            left_col, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        lang_box.grid(row=0, column=0, padx=(16, 6), pady=(0, 8), sticky="ew")
        lang_box.grid_columnconfigure(0, weight=1)
        app._bind_i18n(
            ctk.CTkLabel(
                lang_box,
                text=app._t("cfg_lang_card"),
                font=theme.font(11, "bold"),
                text_color=theme.TEXT_SECONDARY,
            ),
            "cfg_lang_card",
        ).grid(row=0, column=0, padx=12, pady=(8, 2), sticky="w")
        app._bind_i18n(
            ctk.CTkLabel(
                lang_box,
                text=app._t("cfg_lang_desc"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                wraplength=390,
                anchor="w",
                justify="left",
            ),
            "cfg_lang_desc",
        ).grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")
        app.language_selector = ctk.CTkOptionMenu(
            lang_box,
            values=list(LANGUAGE_LABELS.values()),
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            dropdown_hover_color=theme.SURFACE_HOVER,
            dropdown_text_color=theme.TEXT_PRIMARY,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            height=32,
            corner_radius=theme.RADIUS_MD,
            command=app._on_language_changed,
        )
        app.language_selector.grid(row=2, column=0, padx=12, pady=(0, 9), sticky="ew")

        app._add_switch_box(
            left_col,
            row=1,
            title_key="cfg_autosave_switch",
            desc_key="cfg_autosave_desc",
            variable=app.auto_save_session_var,
            color=theme.SWITCH_ACTIVE,
            command=self.on_auto_save_toggled,
            padx=(16, 6),
            pady_bottom=8,
        )

        # Right column: Headless scrcpy + Simulation Mode
        right_col = ctk.CTkFrame(c_prefs, fg_color="transparent")
        right_col.grid(row=1, column=1, sticky="nsew")
        right_col.grid_columnconfigure(0, weight=1)

        app._add_switch_box(
            right_col,
            row=0,
            title_key="cfg_scrcpy_switch",
            desc_key="cfg_scrcpy_desc",
            variable=app.use_scrcpy_var,
            color=theme.SWITCH_ACTIVE,
            command=self.on_use_scrcpy_toggled,
            padx=(6, 16),
            pady_bottom=8,
        )
        app._add_switch_box(
            right_col,
            row=1,
            title_key="sim_switch",
            desc_key="sim_desc",
            variable=app.sim_mode_var,
            color=theme.SWITCH_ACTIVE,
            command=self.on_sim_mode_toggled,
            padx=(6, 16),
            pady_bottom=8,
        )

        # Bottom bar: Reset to Defaults (with confirmation)
        reset_bar = ctk.CTkFrame(
            c_prefs, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        reset_bar.grid(row=2, column=0, columnspan=2, padx=16, pady=(2, 12), sticky="ew")
        reset_bar.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            ctk.CTkLabel(
                reset_bar,
                text=app._t("cfg_footer_hint"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                anchor="w",
            ),
            "cfg_footer_hint",
        ).grid(row=0, column=0, padx=12, pady=9, sticky="w")

        app.btn_reset_defaults = app._bind_i18n(
            ctk.CTkButton(
                reset_bar,
                text=app._t("btn_reset_defaults"),
                width=156,
                height=32,
                corner_radius=theme.RADIUS_MD,
                fg_color=theme.DANGER_SOFT,
                hover_color=theme.DANGER_HOVER,
                border_width=1,
                border_color=theme.DANGER_BORDER,
                text_color=theme.DANGER_TEXT,
                font=theme.font(12, "bold"),
                command=self.on_reset_defaults_clicked,
            ),
            "btn_reset_defaults",
        )
        app.btn_reset_defaults.grid(row=0, column=1, padx=12, pady=8, sticky="e")

    def set_device_checklist_visible(self, connected: bool) -> None:
        """Show or hide the connection checklist card based on ADB status."""
        if not hasattr(self.app, "sys_checklist_box"):
            return
        if connected:
            self.app.sys_checklist_box.grid_remove()
        else:
            self.app.sys_checklist_box.grid(row=3, column=0, padx=16, pady=(0, 12), sticky="ew")

    def render_device_resolution(self) -> None:
        """Render detected device resolution vs reference resolution."""
        if not hasattr(self.app, "lbl_sys_res") or not self.app.lbl_sys_res.winfo_exists():
            return
        res = self.app._device_resolution
        if not res:
            self.app.lbl_sys_res.configure(
                text=self.app._t("sys_res_unknown"),
                text_color=theme.TEXT_MUTED,
            )
            return
        w, h = max(res), min(res)
        res_txt = f"{w}\u00d7{h}"
        if (w, h) == (SCREEN_WIDTH, SCREEN_HEIGHT):
            self.app.lbl_sys_res.configure(
                text=self.app._t("sys_res_match", res=res_txt),
                text_color=theme.SUCCESS,
            )
        else:
            self.app.lbl_sys_res.configure(
                text=self.app._t("sys_res_scaled", res=res_txt),
                text_color=theme.WARNING,
            )

    def apply_calibration_report(
        self, report: Dict[str, Any], timestamp: Optional[str] = None
    ) -> None:
        """Apply calibration benchmark metrics onto the OCR health badges."""
        self.app._last_calibration_report = dict(report)
        self.app._last_calibration_error = ""
        self.app._last_calibration_time = timestamp or datetime.now().strftime("%H:%M:%S")
        self.render_calibration_result()

    def render_calibration_result(self) -> None:
        """Render OCR calibration badges, error banner, or empty placeholder."""
        if not hasattr(self.app, "cal_badges_container"):
            return
        rep = self.app._last_calibration_report
        if self.app._last_calibration_error:
            for bf in self.app._cal_badge_frames.values():
                bf.grid_remove()
            self.app.lbl_cal_time.grid_remove()
            self.app.lbl_cal_empty.configure(
                text=self.app._t("cal_result_error", error=self.app._last_calibration_error),
                text_color=theme.DANGER,
            )
            self.app.lbl_cal_empty.grid(row=0, column=0, columnspan=3, padx=12, pady=12, sticky="ew")
        elif rep:
            self.app.lbl_cal_empty.grid_remove()
            for col_i, metric_key in enumerate(
                ("state_accuracy", "enemy_loot_accuracy", "own_resources_accuracy")
            ):
                val_str = str(rep.get(metric_key, "-"))
                ok = "100.0%" in val_str
                bf = self.app._cal_badge_frames[metric_key]
                bf.configure(border_color=theme.BORDER)
                bf.grid(
                    row=0,
                    column=col_i,
                    padx=(10 if col_i == 0 else 4, 10 if col_i == 2 else 4),
                    pady=(8, 4),
                    sticky="ew",
                )
                self.app._cal_badge_values[metric_key].configure(
                    text=val_str, text_color=theme.SUCCESS if ok else theme.WARNING
                )
            time_txt = self.app._last_calibration_time or datetime.now().strftime("%H:%M:%S")
            self.app.lbl_cal_time.configure(text=self.app._t("cal_last_run", time=time_txt))
            self.app.lbl_cal_time.grid(row=1, column=0, columnspan=3, padx=12, pady=(0, 6), sticky="e")
        else:
            for bf in self.app._cal_badge_frames.values():
                bf.grid_remove()
            self.app.lbl_cal_time.grid_remove()
            self.app.lbl_cal_empty.configure(
                text=self.app._t("cal_result_none"),
                text_color=theme.TEXT_MUTED,
            )
            self.app.lbl_cal_empty.grid(row=0, column=0, columnspan=3, padx=12, pady=12, sticky="ew")

    def on_use_scrcpy_toggled(self) -> None:
        """Persist scrcpy toggle state and refresh capture badge."""
        enabled = bool(self.app.use_scrcpy_var.get())
        self.app.cfg.set("use_scrcpy", enabled, persist=True)
        if not enabled:
            self.app.bot.adb.stop_scrcpy()
        self.app._update_capture_badge(self.app.bot.adb.get_capture_metrics())
        state_lbl = self.app._t("state_on" if enabled else "state_off")
        self.app.bot.log(self.app._t("log_scrcpy_toggled", state=state_lbl))
        self.app.toasts.show(
            self.app._t("toast_toggle_state", label=self.app._t("cfg_scrcpy_switch"), state=state_lbl),
            kind="info",
        )

    def on_sim_mode_toggled(self) -> None:
        """Toggle simulation mode on ADB controller and re-check ADB state."""
        sim = bool(self.app.sim_mode_var.get())
        self.app.bot.adb.simulation_mode = sim
        self.app._check_adb_async()
        state_lbl = self.app._t("state_on" if sim else "state_off")
        self.app.bot.log(self.app._t("log_sim_toggled", state=state_lbl))
        self.app.toasts.show(
            self.app._t("toast_toggle_state", label=self.app._t("sim_switch"), state=state_lbl),
            kind="info",
        )

    def on_auto_save_toggled(self) -> None:
        """Persist auto-save session toggle state."""
        enabled = bool(self.app.auto_save_session_var.get())
        self.app.cfg.set("auto_save_session", enabled, persist=True)
        state_lbl = self.app._t("state_on" if enabled else "state_off")
        self.app.bot.log(self.app._t("log_autosave_toggled", state=state_lbl))
        self.app.toasts.show(
            self.app._t(
                "toast_toggle_state",
                label=self.app._t("cfg_autosave_switch"),
                state=state_lbl,
            ),
            kind="info",
        )

    def on_reset_defaults_clicked(self) -> None:
        """Prompt user confirmation before resetting all settings to defaults."""
        confirmed = messagebox.askyesno(
            self.app._t("dlg_reset_defaults_title"),
            self.app._t("dlg_reset_defaults_prompt"),
            icon="warning",
            parent=self.app,
        )
        if confirmed:
            self.reset_settings_to_defaults()

    def reset_settings_to_defaults(self) -> None:
        """Restore all strategy and system settings to defaults while preserving language."""
        defaults = dict(DEFAULT_SETTINGS)
        defaults["language"] = self.app.lang
        self.app.cfg.save(defaults)
        self.app.sim_mode_var.set(False)
        self.app.bot.adb.simulation_mode = False
        self.app._load_settings_into_inputs()
        self.app.refresh_analytics_view(force=True)
        self.app._append_log_line(self.app._t("log_defaults_restored"))
        self.app.toasts.show(self.app._t("toast_defaults_restored"), kind="info")
