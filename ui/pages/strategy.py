# -*- coding: utf-8 -*-
"""
Strategy page controller and builder (ui/pages/strategy.py).

Encapsulates the Strategy page UI (User Profiles bar, Loot & Army,
Attack & Anti-Ban, and Auto Wall cards) along with immediate auto-save
input validators, profile CRUD handlers, and toggle/menu callbacks.
"""

from tkinter import messagebox, simpledialog
from typing import Any

import customtkinter as ctk

from config import ARMY_PROFILES, WALL_SAFETY_MAX_BATCH
from ui import theme
from ui.profiles import format_loot_millions, parse_millions_to_loot

__all__ = ["StrategyPage"]


class StrategyPage:
    """Builds and manages the Strategy configuration page."""

    def __init__(self, app: Any, page: ctk.CTkFrame) -> None:
        self.app = app
        self.page = page

    # ------------------------------------------------------------------
    # Page construction
    # ------------------------------------------------------------------

    def build(self) -> None:
        """Build the Strategy page cards onto ``self.page``."""
        app = self.app
        page = self.page
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        app._build_page_header(page, "page_strategy_title", "page_strategy_sub")

        scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1, uniform="cfg")
        scroll.grid_columnconfigure(1, weight=1, uniform="cfg")
        app.strategy_scroll = scroll

        self._build_profiles_card(scroll)
        self._build_loot_army_card(scroll)
        self._build_attack_antiban_card(scroll)
        self._build_wall_card(scroll)

        app._bind_i18n(
            ctk.CTkLabel(
                scroll,
                text=app._t("cfg_footer_hint"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                anchor="w",
            ),
            "cfg_footer_hint",
        ).grid(row=3, column=0, columnspan=2, padx=4, pady=(0, 6), sticky="w")

    def _build_profiles_card(self, scroll: ctk.CTkScrollableFrame) -> None:
        app = self.app
        bar = theme.card(scroll)
        bar.grid(row=0, column=0, columnspan=2, pady=(0, 10), sticky="ew")
        bar.grid_columnconfigure(1, weight=1)

        app._bind_i18n(
            theme.section_label(bar, app._t("cfg_card_profiles")),
            "cfg_card_profiles",
        ).grid(row=0, column=0, padx=(14, 10), pady=9, sticky="w")

        profiles = app.profiles.list_profiles() if hasattr(app, "profiles") else []
        names = [p.name for p in profiles] or [app._t("profile_none")]
        app.profile_selector = ctk.CTkOptionMenu(
            bar,
            values=names,
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            dropdown_hover_color=theme.SURFACE_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            height=30,
            command=self.on_profile_selected,
        )
        app.profile_selector.grid(row=0, column=1, padx=(0, 8), pady=9, sticky="ew")

        app.lbl_active_profile = ctk.CTkLabel(
            bar,
            text="",
            font=theme.font(11, mono=True),
            text_color=theme.TEXT_MUTED,
        )
        app.lbl_active_profile.grid(row=0, column=2, padx=(0, 8), pady=9, sticky="w")

        app.btn_profile_new = app._bind_i18n(
            theme.primary_button(
                bar,
                app._t("btn_profile_new"),
                self.on_new_profile_clicked,
                height=30,
                width=82,
            ),
            "btn_profile_new",
        )
        app.btn_profile_new.grid(row=0, column=3, padx=(0, 6), pady=9, sticky="e")

        app.btn_profile_update = app._bind_i18n(
            theme.ghost_button(
                bar,
                app._t("btn_profile_update"),
                self.on_update_profile_clicked,
                height=30,
                width=90,
            ),
            "btn_profile_update",
        )
        app.btn_profile_update.grid(row=0, column=4, padx=(0, 6), pady=9, sticky="e")

        app.btn_profile_delete = app._bind_i18n(
            theme.ghost_button(
                bar,
                app._t("btn_profile_delete"),
                self.on_delete_profile_clicked,
                height=30,
                width=72,
            ),
            "btn_profile_delete",
        )
        app.btn_profile_delete.grid(row=0, column=5, padx=(0, 14), pady=9, sticky="e")

    def _build_loot_army_card(self, scroll: ctk.CTkScrollableFrame) -> None:
        app = self.app
        c_loot = app._make_settings_card(scroll, 1, 0, "cfg_card_loot_army", padx=(0, 7))
        app.entry_min_total_loot = app._add_labeled_entry(
            c_loot, "cfg_min_loot_lbl", theme.TEXT_SECONDARY, row=1, suffix_text="M"
        )
        app.entry_min_total_loot.bind("<Return>", self.on_min_loot_committed)
        app.entry_min_total_loot.bind("<FocusOut>", self.on_min_loot_committed)

        app._bind_i18n(
            ctk.CTkLabel(
                c_loot,
                text=app._t("cfg_min_loot_desc"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                wraplength=420,
                anchor="w",
                justify="left",
            ),
            "cfg_min_loot_desc",
        ).grid(row=2, column=0, padx=16, pady=(0, 6), sticky="w")

        army_box = ctk.CTkFrame(
            c_loot, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        army_box.grid(row=3, column=0, padx=16, pady=(0, 6), sticky="ew")
        army_box.grid_columnconfigure(0, weight=1)
        app._bind_i18n(
            ctk.CTkLabel(
                army_box,
                text=app._t("cfg_army_lbl"),
                font=theme.font(11, "bold"),
                text_color=theme.TEXT_SECONDARY,
            ),
            "cfg_army_lbl",
        ).grid(row=0, column=0, padx=12, pady=(6, 3), sticky="w")
        app.army_selector_settings = ctk.CTkOptionMenu(
            army_box,
            values=list(app._army_label_to_key.keys()),
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            dropdown_hover_color=theme.SURFACE_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            height=32,
            command=self.on_army_type_changed,
        )
        app.army_selector_settings.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

        app._add_switch_box(
            c_loot,
            row=4,
            title_key="cfg_event_troop_switch",
            desc_key="cfg_event_troop_desc",
            variable=app.use_event_troop_var,
            color=theme.ACCENT,
            command=self.on_use_event_troop_toggled,
            pady_bottom=12,
        )

    def _build_attack_antiban_card(self, scroll: ctk.CTkScrollableFrame) -> None:
        app = self.app
        c_atk = app._make_settings_card(scroll, 1, 1, "cfg_card_attack_antiban", padx=(7, 0))
        app._add_switch_box(
            c_atk,
            row=1,
            title_key="cfg_pattern_switch",
            desc_key="cfg_pattern_desc",
            variable=app.randomize_pattern_var,
            color=theme.ACCENT,
            command=self.on_randomize_pattern_toggled,
            pady_bottom=6,
        )
        app._add_switch_box(
            c_atk,
            row=2,
            title_key="cfg_smart_ee_switch",
            desc_key="cfg_smart_ee_desc",
            variable=app.smart_early_exit_var,
            color=theme.ACCENT,
            command=self.on_smart_early_exit_toggled,
            pady_bottom=6,
        )
        app.entry_early_exit_sec = app._add_labeled_entry(
            c_atk, "cfg_ee_sec", theme.TEXT_SECONDARY, row=3
        )
        app.entry_early_exit_sec.bind("<Return>", self.on_early_exit_sec_committed)
        app.entry_early_exit_sec.bind("<FocusOut>", self.on_early_exit_sec_committed)

        ee_box = ctk.CTkFrame(
            c_atk, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        ee_box.grid(row=4, column=0, padx=16, pady=(2, 12), sticky="ew")
        ee_box.grid_columnconfigure(0, weight=1)
        app._bind_i18n(
            ctk.CTkLabel(
                ee_box,
                text=app._t("cfg_ee_mode"),
                font=theme.font(11, "bold"),
                text_color=theme.TEXT_SECONDARY,
            ),
            "cfg_ee_mode",
        ).grid(row=0, column=0, padx=12, pady=(6, 3), sticky="w")
        app.early_exit_mode_menu = ctk.CTkOptionMenu(
            ee_box,
            values=list(app._early_exit_label_to_key.keys()),
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            dropdown_hover_color=theme.SURFACE_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            height=32,
            command=self.on_early_exit_mode_changed,
        )
        app.early_exit_mode_menu.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

    def _build_wall_card(self, scroll: ctk.CTkScrollableFrame) -> None:
        app = self.app
        c_wall = app._make_settings_card(
            scroll, 2, 0, "cfg_card_wall", padx=(0, 0), columnspan=2
        )
        c_wall.grid_columnconfigure((0, 1), weight=1, uniform="wall")
        wall_sw_box = ctk.CTkFrame(
            c_wall, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        wall_sw_box.grid(row=1, column=0, columnspan=2, padx=16, pady=(0, 6), sticky="ew")
        app._bind_i18n(
            ctk.CTkSwitch(
                wall_sw_box,
                text=app._t("cfg_wall_switch"),
                variable=app.wall_switch_var,
                command=self.on_wall_switch_toggled,
                fg_color=theme.SWITCH_OFF,
                progress_color=theme.SWITCH_ACTIVE,
                button_color=theme.SWITCH_BUTTON,
                button_hover_color=theme.SWITCH_BUTTON_HOVER,
                text_color=theme.TEXT_PRIMARY,
                font=theme.font(12, "bold"),
            ),
            "cfg_wall_switch",
        ).pack(anchor="w", padx=12, pady=8)

        app.entry_wall_thresh = app._add_labeled_entry(
            c_wall,
            "cfg_wall_thresh",
            theme.TEXT_SECONDARY,
            row=2,
            col=0,
            padx=(16, 6),
            suffix_text="M",
        )
        app.entry_wall_thresh.bind("<Return>", self.on_wall_thresh_committed)
        app.entry_wall_thresh.bind("<FocusOut>", self.on_wall_thresh_committed)

        app.entry_max_walls_batch = app._add_labeled_entry(
            c_wall, "cfg_wall_batch", theme.TEXT_SECONDARY, row=2, col=1, padx=(6, 16)
        )
        app.entry_max_walls_batch.bind("<Return>", self.on_wall_batch_committed)
        app.entry_max_walls_batch.bind("<FocusOut>", self.on_wall_batch_committed)

        wp_box = ctk.CTkFrame(
            c_wall, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD
        )
        wp_box.grid(row=3, column=0, columnspan=2, padx=16, pady=(2, 12), sticky="ew")
        wp_box.grid_columnconfigure(0, weight=1)
        app._bind_i18n(
            ctk.CTkLabel(
                wp_box,
                text=app._t("cfg_wall_pref"),
                font=theme.font(11, "bold"),
                text_color=theme.TEXT_SECONDARY,
            ),
            "cfg_wall_pref",
        ).grid(row=0, column=0, padx=12, pady=(6, 3), sticky="w")
        app.wall_pref_menu = ctk.CTkOptionMenu(
            wp_box,
            values=list(app._wall_pref_label_to_key.keys()),
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            dropdown_hover_color=theme.SURFACE_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            height=32,
            command=self.on_wall_pref_changed,
        )
        app.wall_pref_menu.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

    # ------------------------------------------------------------------
    # Profile synchronization & CRUD
    # ------------------------------------------------------------------

    def refresh_profile_ui(self) -> None:
        """Sync profile selector, dirty indicator, and Update/Delete button states."""
        app = self.app
        if not hasattr(app, "profiles"):
            return

        profiles = app.profiles.list_profiles()
        active_id = app.profiles.get_active_profile_id()
        app._active_profile_id = active_id

        has_profiles = len(profiles) > 0
        dirty = bool(active_id and app.profiles.is_dirty(active_id, app.cfg))

        if hasattr(app, "profile_selector"):
            if has_profiles:
                names = [p.name for p in profiles]
                active_prof = next((p for p in profiles if p.id == active_id), profiles[0])
                app.profile_selector.configure(values=names, state="normal")
                app.profile_selector.set(active_prof.name)
            else:
                empty_label = app._t("profile_none")
                app.profile_selector.configure(values=[empty_label], state="disabled")
                app.profile_selector.set(empty_label)

        if hasattr(app, "lbl_active_profile"):
            if dirty:
                app.lbl_active_profile.configure(
                    text=app._t("profile_dirty_badge"),
                    text_color=theme.WARNING,
                )
            else:
                app.lbl_active_profile.configure(text="", text_color=theme.TEXT_MUTED)

        if hasattr(app, "btn_profile_update"):
            app.btn_profile_update.configure(
                state="normal" if dirty else "disabled",
                text_color=theme.TEXT_PRIMARY if dirty else theme.TEXT_MUTED,
            )

        if hasattr(app, "btn_profile_delete"):
            app.btn_profile_delete.configure(
                state="normal" if has_profiles else "disabled",
                text_color=theme.TEXT_PRIMARY if has_profiles else theme.TEXT_MUTED,
            )

    def on_profile_selected(self, selected_name: str) -> None:
        """Apply the user profile chosen from the profile dropdown."""
        app = self.app
        if not hasattr(app, "profiles"):
            return
        for prof in app.profiles.list_profiles():
            if prof.name == selected_name:
                self.apply_strategy_profile(prof.id)
                return

    def apply_strategy_profile(self, profile_id: str) -> None:
        """Apply a user profile immediately, persist it, and sync UI."""
        app = self.app
        prof = app.profiles.apply_profile(profile_id, app.cfg, persist=True)
        app._load_settings_into_inputs()
        app.bot.log(
            app._t(
                "log_profile_applied",
                name=prof.name,
                min_m=format_loot_millions(int(prof.settings["min_total_loot"])),
                sec=int(prof.settings["early_exit_sec"]),
                ev=app._t("state_on" if prof.settings["use_event_troop"] else "state_off"),
            )
        )
        app.toasts.show(app._t("toast_profile_applied", name=prof.name), kind="success")

    def create_profile_by_name(self, name: str) -> bool:
        """Create a new user profile from current settings and activate it."""
        app = self.app
        cleaned = str(name or "").strip()
        if not cleaned:
            app.toasts.show(app._t("toast_profile_name_empty"), kind="warning")
            return False
        prof = app.profiles.create_profile(cleaned, app.cfg, set_active=True, persist=True)
        self.refresh_profile_ui()
        app.toasts.show(app._t("toast_profile_created", name=prof.name), kind="success")
        return True

    def on_new_profile_clicked(self) -> None:
        """Prompt for a profile name and create a new profile."""
        app = self.app
        raw = simpledialog.askstring(
            app._t("dlg_new_profile_title"),
            app._t("dlg_new_profile_prompt"),
            parent=app,
        )
        if raw is not None:
            self.create_profile_by_name(raw)

    def update_active_profile(self) -> bool:
        """Overwrite the active profile with current strategy settings."""
        app = self.app
        active_id = app.profiles.get_active_profile_id()
        if not active_id:
            return False
        prof = app.profiles.update_profile(active_id, app.cfg, persist=True)
        self.refresh_profile_ui()
        app.toasts.show(app._t("toast_profile_updated", name=prof.name), kind="success")
        return True

    def on_update_profile_clicked(self) -> None:
        """Handle clicking the Update button on the profile bar."""
        self.update_active_profile()

    def delete_active_profile(self, *, confirm: bool = False) -> bool:
        """Delete the active profile, optionally prompting for confirmation."""
        app = self.app
        active_id = app.profiles.get_active_profile_id()
        prof = app.profiles.get_profile(active_id) if active_id else None
        if prof is None:
            return False
        if confirm:
            confirmed = messagebox.askyesno(
                app._t("dlg_delete_profile_title"),
                app._t("dlg_delete_profile_prompt", name=prof.name),
                icon="warning",
                parent=app,
            )
            if not confirmed:
                return False
        if not app.profiles.delete_profile(active_id, persist=True):
            return False
        self.refresh_profile_ui()
        app.toasts.show(app._t("toast_profile_deleted", name=prof.name), kind="info")
        return True

    def on_delete_profile_clicked(self) -> None:
        """Handle clicking the Delete button on the profile bar."""
        self.delete_active_profile(confirm=True)

    # ------------------------------------------------------------------
    # Numeric input committers
    # ------------------------------------------------------------------

    def on_min_loot_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        """Validate and persist Strategy -> Min Loot (M)."""
        app = self.app
        if not hasattr(app, "entry_min_total_loot"):
            return
        prev_val = app.cfg.get_min_total_loot()
        new_val = parse_millions_to_loot(app.entry_min_total_loot.get())
        if new_val is None:
            app._set_entry_text(app.entry_min_total_loot, format_loot_millions(prev_val))
            if show_toast:
                app.toasts.show(app._t("toast_invalid_number"), kind="warning")
            return
        formatted = format_loot_millions(new_val)
        app._set_entry_text(app.entry_min_total_loot, formatted)
        if new_val == prev_val:
            return
        app.cfg.set("min_total_loot", new_val, persist=True)
        self.refresh_profile_ui()
        if show_toast:
            app.toasts.show(app._t("toast_quick_min_loot", val=formatted), kind="success")

    def on_early_exit_sec_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        """Validate and persist Early Exit max seconds (0..180)."""
        app = self.app
        if not hasattr(app, "entry_early_exit_sec"):
            return
        prev_val = app.cfg.get_early_exit_sec()
        raw = app.entry_early_exit_sec.get().strip()
        try:
            parsed = int(raw)
            if parsed < 0 or parsed > 180:
                raise ValueError("range")
        except ValueError:
            app._set_entry_text(app.entry_early_exit_sec, str(prev_val))
            if show_toast:
                app.toasts.show(app._t("toast_invalid_number"), kind="warning")
            return
        app._set_entry_text(app.entry_early_exit_sec, str(parsed))
        if parsed == prev_val:
            return
        app.cfg.set("early_exit_sec", parsed, persist=True)
        self.refresh_profile_ui()
        if show_toast:
            val_txt = f"{parsed}{app._t('unit_sec')}" if parsed > 0 else app._t("state_off")
            app.toasts.show(
                app._t(
                    "toast_auto_saved",
                    label=app._t("cfg_ee_sec").split("(")[0].strip(),
                    val=val_txt,
                ),
                kind="success",
            )

    def on_wall_thresh_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        """Validate and persist Wall Threshold (M)."""
        app = self.app
        if not hasattr(app, "entry_wall_thresh"):
            return
        prev_m = app.cfg.get_wall_threshold_millions()
        raw = app.entry_wall_thresh.get().strip().upper().rstrip("M").strip().replace(",", ".")
        try:
            parsed = float(raw)
            if parsed < 0.1 or parsed > 500.0:
                raise ValueError("range")
        except ValueError:
            app._set_entry_text(app.entry_wall_thresh, str(prev_m))
            if show_toast:
                app.toasts.show(app._t("toast_invalid_number"), kind="warning")
            return
        norm_m = int(round(parsed)) if abs(parsed - round(parsed)) < 1e-4 else round(parsed, 2)
        app._set_entry_text(app.entry_wall_thresh, str(norm_m))
        if norm_m == prev_m:
            return
        app.cfg.set("wall_upgrade_threshold_millions", norm_m, persist=True)
        self.refresh_profile_ui()
        if show_toast:
            app.toasts.show(
                app._t(
                    "toast_auto_saved",
                    label=app._t("cfg_wall_thresh").split("(")[0].strip(),
                    val=f"{norm_m}M",
                ),
                kind="success",
            )

    def on_wall_batch_committed(self, _event: Any = None, show_toast: bool = True) -> None:
        """Validate and persist Wall Batch Limit (0..WALL_SAFETY_MAX_BATCH)."""
        app = self.app
        if not hasattr(app, "entry_max_walls_batch"):
            return
        prev_val = app.cfg.get_max_walls_per_batch()
        raw = app.entry_max_walls_batch.get().strip()
        try:
            parsed = int(raw)
            if parsed < 0 or parsed > WALL_SAFETY_MAX_BATCH:
                raise ValueError("range")
        except ValueError:
            app._set_entry_text(app.entry_max_walls_batch, str(prev_val))
            if show_toast:
                app.toasts.show(app._t("toast_invalid_number"), kind="warning")
            return
        app._set_entry_text(app.entry_max_walls_batch, str(parsed))
        if parsed == prev_val:
            return
        app.cfg.set("max_walls_per_batch", parsed, persist=True)
        self.refresh_profile_ui()
        if show_toast:
            app.toasts.show(
                app._t(
                    "toast_auto_saved",
                    label=app._t("cfg_wall_batch").split("(")[0].strip(),
                    val=str(parsed),
                ),
                kind="success",
            )

    def commit_pending_strategy_inputs(self) -> None:
        """Silently commit any focused numeric inputs when starting the bot."""
        self.on_min_loot_committed(show_toast=False)
        self.on_early_exit_sec_committed(show_toast=False)
        self.on_wall_thresh_committed(show_toast=False)
        self.on_wall_batch_committed(show_toast=False)

    # ------------------------------------------------------------------
    # Option menus & switches
    # ------------------------------------------------------------------

    def on_army_type_changed(self, selected_label: str) -> None:
        app = self.app
        army_key = app._army_label_to_key.get(selected_label, "dragon")
        army_count = int(ARMY_PROFILES[army_key]["default_troop_count"])
        app.cfg.save({"army_type": army_key, "troop_count": army_count})
        app.army_selector_settings.set(selected_label)
        self.refresh_profile_ui()
        app.bot.log(app._t("log_army_changed", army=selected_label, count=army_count))
        app.toasts.show(
            app._t("toast_auto_saved", label=app._t("cfg_army_lbl").rstrip(":"), val=selected_label),
            kind="info",
        )

    def on_early_exit_mode_changed(self, selected_label: str) -> None:
        app = self.app
        mode_key = app._early_exit_label_to_key.get(selected_label, "wait_one_star")
        app.cfg.set("early_exit_star_mode", mode_key, persist=True)
        self.refresh_profile_ui()
        app.toasts.show(
            app._t("toast_auto_saved", label=app._t("cfg_ee_mode").rstrip(":"), val=selected_label),
            kind="info",
        )

    def on_wall_pref_changed(self, selected_label: str) -> None:
        app = self.app
        pref_key = app._wall_pref_label_to_key.get(selected_label, "both")
        app.cfg.set("wall_resource_pref", pref_key, persist=True)
        self.refresh_profile_ui()
        app.toasts.show(
            app._t("toast_auto_saved", label=app._t("cfg_wall_pref").rstrip(":"), val=selected_label),
            kind="info",
        )

    def on_use_event_troop_toggled(self) -> None:
        app = self.app
        val = bool(app.use_event_troop_var.get())
        app.cfg.save({"use_event_troop": val})
        self.refresh_profile_ui()
        state_lbl = app._t("state_on" if val else "state_off")
        app.bot.log(app._t("log_event_troop_toggled", state=state_lbl))
        app.toasts.show(
            app._t("toast_toggle_state", label=app._t("cfg_event_troop_switch"), state=state_lbl),
            kind="info",
        )

    def on_wall_switch_toggled(self) -> None:
        app = self.app
        enabled = bool(app.wall_switch_var.get())
        app.cfg.set("auto_wall_upgrade", enabled, persist=True)
        self.refresh_profile_ui()
        state_lbl = app._t("state_on" if enabled else "state_off")
        app.bot.log(app._t("log_wall_toggled", state=state_lbl))
        app.toasts.show(
            app._t("toast_toggle_state", label=app._t("cfg_card_wall"), state=state_lbl),
            kind="info",
        )

    def on_randomize_pattern_toggled(self) -> None:
        app = self.app
        enabled = bool(app.randomize_pattern_var.get())
        app.cfg.set("randomize_attack_pattern", enabled, persist=True)
        self.refresh_profile_ui()
        state_lbl = app._t("state_on" if enabled else "state_off")
        app.bot.log(app._t("log_pattern_toggled", state=state_lbl))
        app.toasts.show(
            app._t("toast_toggle_state", label=app._t("cfg_card_attack_antiban"), state=state_lbl),
            kind="info",
        )

    def on_smart_early_exit_toggled(self) -> None:
        app = self.app
        enabled = bool(app.smart_early_exit_var.get())
        app.cfg.set("smart_early_exit", enabled, persist=True)
        self.refresh_profile_ui()
        state_lbl = app._t("state_on" if enabled else "state_off")
        app.bot.log(app._t("log_smart_ee_toggled", state=state_lbl))
        app.toasts.show(
            app._t("toast_toggle_state", label=app._t("cfg_smart_ee_switch"), state=state_lbl),
            kind="info",
        )
