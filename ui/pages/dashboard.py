#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dashboard (Overview) page controller extracted from gui.py."""

from typing import Any, Optional

import customtkinter as ctk

from i18n import (
    BOT_STATUS_READY,
    LOG_TAG_TOKENS,
    SCREEN_STATE_WAITING,
    translate_bot_status,
    translate_screen_state,
)
from ui import theme
from ui.dashboard_widgets import (
    StatePipelineBar,
    SummaryEvent,
    VisionHUDCard,
    extract_summary_event,
)


def fmt_compact(value: int) -> str:
    """Format large numbers compactly (e.g. 2,000,000,000 -> 2.00B, 1,450,000 -> 1.45M)."""
    val = int(value)
    if abs(val) >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 10_000:
        return f"{val / 1_000:.1f}K"
    return f"{val:,}"


def classify_log_tag(line: str) -> str:
    """Classify a log line into a visual tag ('pattern' | 'wall' | 'success' | 'warning' | 'info')."""
    low = line.lower()
    for tag in ("warning", "wall", "pattern", "success"):
        if any(tok in low for tok in LOG_TAG_TOKENS[tag]):
            return tag
    return "info"


class DashboardPage:
    """Controller for the Dashboard page (KPI cards, state pipeline, activity stream & Vision HUD)."""

    def __init__(self, app: Any, page: ctk.CTkFrame) -> None:
        self.app = app
        self.page = page

    def build(self) -> None:
        """Build the Dashboard page layout and bind all widgets onto self.page and self.app."""
        app = self.app
        page = self.page

        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)

        hdr = app._build_page_header(page, "page_dashboard_title", "page_dashboard_sub")
        app.lbl_dashboard_title = hdr._title_label  # type: ignore[attr-defined]
        app.lbl_dashboard_sub = hdr._subtitle_label  # type: ignore[attr-defined]

        hdr_tools = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_tools.grid(row=0, column=1, rowspan=2, sticky="ne", pady=(2, 0))

        app.sw_vision_hud = app._bind_i18n(
            ctk.CTkSwitch(
                hdr_tools,
                text=app._t("vision_switch"),
                variable=app.vision_hud_var,
                command=self.on_vision_hud_toggled,
                fg_color=theme.SWITCH_OFF,
                progress_color=theme.SWITCH_ACTIVE,
                button_color=theme.SWITCH_BUTTON,
                button_hover_color=theme.SWITCH_BUTTON_HOVER,
                font=theme.font(12, "bold"),
                text_color=theme.TEXT_SECONDARY,
                width=116,
            ),
            "vision_switch",
        )
        app.sw_vision_hud.pack(side="left", padx=(0, 12))

        app._bind_i18n(
            theme.ghost_button(
                hdr_tools,
                app._t("btn_reset_stats"),
                app._on_reset_stats_clicked,
                width=122,
            ),
            "btn_reset_stats",
        ).pack(side="left")

        # 1) Top 3 KPI summary cards
        hero_row = ctk.CTkFrame(page, fg_color="transparent")
        hero_row.grid(row=1, column=0, pady=(0, 10), sticky="ew")
        for col in range(3):
            hero_row.grid_columnconfigure(col, weight=1, uniform="hero")

        # Card 1: Hourly Loot Rate
        card_hourly = theme.card(hero_row)
        card_hourly.grid(row=0, column=0, padx=(0, 6), sticky="nsew")
        card_hourly.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            theme.section_label(card_hourly, app._t("hero_hourly_title")),
            "hero_hourly_title",
        ).grid(row=0, column=0, padx=18, pady=(12, 4), sticky="w")

        val_row = ctk.CTkFrame(card_hourly, fg_color="transparent")
        val_row.grid(row=1, column=0, padx=18, pady=(0, 4), sticky="w")

        app.lbl_hero_lph = ctk.CTkLabel(
            val_row,
            text="0",
            font=theme.font(28, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_hero_lph.pack(side="left")

        app._bind_i18n(
            ctk.CTkLabel(
                val_row,
                text=app._t("hero_hourly_unit"),
                font=theme.font(12, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "hero_hourly_unit",
        ).pack(side="left", padx=(8, 0), pady=(8, 0))

        app.lbl_hero_uptime = ctk.CTkLabel(
            card_hourly,
            text=app._t("hero_uptime_sub", uptime="00:00:00", attacks=0),
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
        )
        app.lbl_hero_uptime.grid(row=2, column=0, padx=18, pady=(0, 12), sticky="w")

        # Card 2: Session Totals (Total Loot & Walls)
        card_totals = theme.card(hero_row)
        card_totals.grid(row=0, column=1, padx=6, sticky="nsew")
        card_totals.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            theme.section_label(card_totals, app._t("hero_totals_title")),
            "hero_totals_title",
        ).grid(row=0, column=0, padx=18, pady=(12, 4), sticky="w")

        tot_val_row = ctk.CTkFrame(card_totals, fg_color="transparent")
        tot_val_row.grid(row=1, column=0, padx=18, pady=(0, 4), sticky="w")

        app.lbl_tot_ge = ctk.CTkLabel(
            tot_val_row,
            text="0",
            font=theme.font(28, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_tot_ge.pack(side="left")

        app._bind_i18n(
            ctk.CTkLabel(
                tot_val_row,
                text=app._t("hero_totals_unit"),
                font=theme.font(12, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "hero_totals_unit",
        ).pack(side="left", padx=(8, 0), pady=(8, 0))

        app.lbl_hero_walls = ctk.CTkLabel(
            card_totals,
            text=app._t("hero_walls_badge", walls=0),
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        app.lbl_hero_walls.grid(row=2, column=0, padx=18, pady=(0, 12), sticky="w")

        # Card 3: Active Status (Bot Status + Screen + Last Attack Pattern)
        card_status = theme.card(hero_row)
        card_status.grid(row=0, column=2, padx=(6, 0), sticky="nsew")
        card_status.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            theme.section_label(card_status, app._t("hero_status_title")),
            "hero_status_title",
        ).grid(row=0, column=0, padx=18, pady=(12, 4), sticky="w")

        app.lbl_bot_status = ctk.CTkLabel(
            card_status,
            text=translate_bot_status(app.lang, BOT_STATUS_READY),
            font=theme.font(17, "bold"),
            text_color=theme.SUCCESS,
            anchor="w",
        )
        app.lbl_bot_status.grid(row=1, column=0, padx=18, pady=(0, 4), sticky="ew")

        meta_row = ctk.CTkFrame(card_status, fg_color="transparent")
        meta_row.grid(row=2, column=0, padx=18, pady=(0, 12), sticky="ew")
        meta_row.grid_columnconfigure(0, weight=1)

        app.lbl_screen_state = ctk.CTkLabel(
            meta_row,
            text=app._t("hero_screen_lbl", screen=translate_screen_state(app.lang, SCREEN_STATE_WAITING)),
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        app.lbl_screen_state.grid(row=0, column=0, sticky="w")

        app.lbl_last_pattern = ctk.CTkLabel(
            meta_row,
            text=app._t("hero_pattern_lbl", pattern="-"),
            font=theme.font(11, mono=True),
            text_color=theme.TEXT_SECONDARY,
        )
        app.lbl_last_pattern.grid(row=0, column=1, sticky="e")

        # 2) 5-step live State Pipeline Bar (minimal borderless status line)
        app.state_pipeline = StatePipelineBar(page, translate=app._t)
        app.state_pipeline.grid(row=2, column=0, pady=(0, 10), sticky="ew")

        # 3) Bottom area: Dual-layer Activity Stream (Summary | Dev Console) + optional Vision HUD
        app.dashboard_bottom_split = ctk.CTkFrame(page, fg_color="transparent")
        app.dashboard_bottom_split.grid(row=3, column=0, sticky="nsew")
        app.dashboard_bottom_split.grid_columnconfigure(0, weight=3)
        app.dashboard_bottom_split.grid_columnconfigure(1, weight=0)
        app.dashboard_bottom_split.grid_rowconfigure(0, weight=1)

        log_card = theme.card(app.dashboard_bottom_split)
        log_card.grid(row=0, column=0, sticky="nsew")
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(1, weight=1)

        log_hdr = ctk.CTkFrame(log_card, fg_color="transparent")
        log_hdr.grid(row=0, column=0, padx=16, pady=(10, 8), sticky="ew")
        log_hdr.grid_columnconfigure(1, weight=1)

        # Summary | Developer Console toggle pill
        mode_pill = ctk.CTkFrame(
            log_hdr,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=8,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        mode_pill.grid(row=0, column=0, sticky="w")

        app.btn_mode_summary = app._bind_i18n(
            ctk.CTkButton(
                mode_pill,
                text=app._t("stream_tab_summary"),
                width=84,
                height=26,
                corner_radius=6,
                font=theme.font(11, "bold"),
                command=lambda: self.set_activity_mode("summary"),
            ),
            "stream_tab_summary",
        )
        app.btn_mode_summary.grid(row=0, column=0, padx=2, pady=2)

        app.btn_mode_console = app._bind_i18n(
            ctk.CTkButton(
                mode_pill,
                text=app._t("stream_tab_console"),
                width=136,
                height=26,
                corner_radius=6,
                font=theme.font(11, "bold"),
                command=lambda: self.set_activity_mode("console"),
            ),
            "stream_tab_console",
        )
        app.btn_mode_console.grid(row=0, column=1, padx=2, pady=2)

        app.lbl_log_count = ctk.CTkLabel(
            log_hdr,
            text=app._t("summary_count", total=0),
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        app.lbl_log_count.grid(row=0, column=1, padx=12, sticky="w")

        log_tools = ctk.CTkFrame(log_hdr, fg_color="transparent")
        log_tools.grid(row=0, column=2, sticky="e")

        app.console_tools_frame = ctk.CTkFrame(log_tools, fg_color="transparent")
        app.console_tools_frame.pack(side="left")

        app.entry_log_filter = app._bind_i18n(
            ctk.CTkEntry(
                app.console_tools_frame,
                width=220,
                height=28,
                corner_radius=8,
                fg_color=theme.SURFACE_SUNKEN,
                border_color=theme.BORDER,
                text_color=theme.TEXT_PRIMARY,
                placeholder_text=app._t("ph_log_filter_short"),
                font=theme.font(11),
            ),
            "ph_log_filter_short",
            prop="placeholder_text",
        )
        app.entry_log_filter.pack(side="left", padx=(0, 8))
        app.entry_log_filter.bind("<KeyRelease>", self.on_log_filter_changed)

        app.sw_autoscroll = app._bind_i18n(
            ctk.CTkSwitch(
                app.console_tools_frame,
                text=app._t("switch_autoscroll"),
                variable=app.log_autoscroll_var,
                fg_color=theme.SWITCH_OFF,
                progress_color=theme.SWITCH_ACTIVE,
                button_color=theme.SWITCH_BUTTON,
                button_hover_color=theme.SWITCH_BUTTON_HOVER,
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
                width=94,
            ),
            "switch_autoscroll",
        )
        app.sw_autoscroll.pack(side="left", padx=(0, 8))

        app.btn_clear_logs = app._bind_i18n(
            theme.ghost_button(
                log_tools,
                app._t("btn_clear"),
                self.clear_logs,
                width=70,
                height=28,
                font=theme.font(11),
            ),
            "btn_clear",
        )
        app.btn_clear_logs.pack(side="left")

        # Stacked container for Summary and Console views
        stream_stack = ctk.CTkFrame(log_card, fg_color="transparent")
        stream_stack.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        stream_stack.grid_columnconfigure(0, weight=1)
        stream_stack.grid_rowconfigure(0, weight=1)

        # View A: Summary Timeline (Default)
        app.summary_textbox = ctk.CTkTextbox(
            stream_stack,
            fg_color=theme.SURFACE_SUNKEN,
            text_color=theme.LOG_INFO,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            corner_radius=10,
            font=theme.font(12, mono=True),
            wrap="word",
            state="disabled",
        )
        app.summary_textbox.grid(row=0, column=0, sticky="nsew")

        # View B: Developer Console (Raw 2500-line colorized stream)
        app.log_textbox = ctk.CTkTextbox(
            stream_stack,
            fg_color=theme.SURFACE_SUNKEN,
            text_color=theme.LOG_INFO,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            corner_radius=10,
            font=theme.font(12, mono=True),
            wrap="word",
            state="disabled",
        )
        app.log_textbox.grid(row=0, column=0, sticky="nsew")

        # Configure color-coded tags on both textboxes
        for tb_widget in (app.summary_textbox, app.log_textbox):
            inner_txt = tb_widget._textbox
            inner_txt.tag_configure("info", foreground=theme.LOG_INFO)
            inner_txt.tag_configure("pattern", foreground=theme.LOG_PATTERN)
            inner_txt.tag_configure("wall", foreground=theme.LOG_WALL)
            inner_txt.tag_configure("success", foreground=theme.LOG_SUCCESS)
            inner_txt.tag_configure("warning", foreground=theme.LOG_WARNING)
            inner_txt.tag_configure("muted", foreground=theme.TEXT_MUTED)

        # Optional Live Vision (Vision HUD) — hidden and disabled by default
        app.vision_hud = VisionHUDCard(
            app.dashboard_bottom_split,
            translate=app._t,
            get_lang=lambda: app.lang,
            snapshot_provider=app.bot.get_vision_snapshot,
            fmt_compact=fmt_compact,
        )
        app.vision_hud.grid(row=0, column=1, padx=(10, 0), sticky="nsew")
        app.vision_hud.grid_remove()

        self.sync_activity_mode_ui()
        self.rebuild_summary_textbox()

    def set_activity_mode(self, mode: str) -> None:
        """Switch the Dashboard activity stream between 'summary' and 'console'."""
        target = "console" if mode == "console" else "summary"
        self.app._activity_mode = target
        self.sync_activity_mode_ui()

    def sync_activity_mode_ui(self) -> None:
        """Update activity mode toggle buttons, visible textbox, and filter toolbar."""
        app = self.app
        if not hasattr(app, "btn_mode_summary"):
            return
        is_summary = app._activity_mode == "summary"
        for btn, active in (
            (app.btn_mode_summary, is_summary),
            (app.btn_mode_console, not is_summary),
        ):
            if active:
                btn.configure(
                    fg_color=theme.ACCENT_SOFT,
                    hover_color=theme.SURFACE_HOVER,
                    text_color=theme.TEXT_PRIMARY,
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    hover_color=theme.SURFACE_ELEVATED,
                    text_color=theme.TEXT_MUTED,
                )
        if is_summary:
            app.summary_textbox.tkraise()
            app.console_tools_frame.pack_forget()
        else:
            app.log_textbox.tkraise()
            app.console_tools_frame.pack(side="left")
        self.update_log_count_badge()

    def on_vision_hud_toggled(self) -> None:
        """Show or hide the optional live Vision HUD side panel."""
        app = self.app
        enabled = bool(app.vision_hud_var.get())
        if enabled:
            app.dashboard_bottom_split.grid_columnconfigure(1, weight=2)
            app.vision_hud.grid(row=0, column=1, padx=(10, 0), sticky="nsew")
            app.vision_hud.set_enabled(True)
        else:
            app.vision_hud.set_enabled(False)
            app.vision_hud.grid_remove()
            app.dashboard_bottom_split.grid_columnconfigure(1, weight=0)

    def append_log_line(self, line: str) -> None:
        """Append a raw log line to history, console textbox (if matched), and summary timeline."""
        app = self.app
        app._log_history.append(line)
        if len(app._log_history) > app._max_log_history:
            app._log_history = app._log_history[-app._max_log_history :]

        flt = app._log_filter_text
        if not flt or flt in line.lower():
            tag = classify_log_tag(line)
            app.log_textbox.configure(state="normal")
            app.log_textbox._textbox.insert("end", line + "\n", (tag,))
            if bool(app.log_autoscroll_var.get()):
                app.log_textbox.see("end")
            app.log_textbox.configure(state="disabled")

        # Summary Timeline: capture only meaningful high-level events
        ev = extract_summary_event(line, last_pattern=app._last_pattern_name)
        if ev is not None:
            self.append_summary_event(ev)

        self.update_log_count_badge()

    def format_summary_event_line(self, ev: SummaryEvent) -> str:
        """Format a SummaryEvent into a timestamped badge line."""
        ts_prefix = f"[{ev.timestamp}] " if ev.timestamp else ""
        badge = self.app._t(ev.badge_key)
        return f"{ts_prefix}[{badge}] {ev.text}"

    def append_summary_event(self, ev: SummaryEvent) -> None:
        """Append a SummaryEvent to the summary buffer and textbox."""
        app = self.app
        was_empty = len(app._summary_events) == 0
        app._summary_events.append(ev)
        if len(app._summary_events) > app._max_summary_events:
            app._summary_events = app._summary_events[-app._max_summary_events :]
            self.rebuild_summary_textbox()
            return
        if not hasattr(app, "summary_textbox"):
            return
        app.summary_textbox.configure(state="normal")
        if was_empty:
            app.summary_textbox.delete("1.0", "end")
        app.summary_textbox._textbox.insert("end", self.format_summary_event_line(ev) + "\n", (ev.tag,))
        if bool(app.log_autoscroll_var.get()):
            app.summary_textbox.see("end")
        app.summary_textbox.configure(state="disabled")

    def rebuild_summary_textbox(self) -> None:
        """Rebuild the Summary Timeline textbox from app._summary_events."""
        app = self.app
        if not hasattr(app, "summary_textbox"):
            return
        app.summary_textbox.configure(state="normal")
        app.summary_textbox.delete("1.0", "end")
        inner = app.summary_textbox._textbox
        if not app._summary_events:
            inner.insert("end", app._t("summary_empty") + "\n", ("muted",))
        else:
            for ev in app._summary_events:
                inner.insert("end", self.format_summary_event_line(ev) + "\n", (ev.tag,))
            if bool(app.log_autoscroll_var.get()):
                app.summary_textbox.see("end")
        app.summary_textbox.configure(state="disabled")

    def on_log_filter_changed(self, _event: Any = None) -> None:
        """Handle log filter text changes and rebuild the console textbox."""
        app = self.app
        new_flt = app.entry_log_filter.get().strip().lower()
        if new_flt == app._log_filter_text:
            return
        app._log_filter_text = new_flt
        self.rebuild_log_textbox()

    def rebuild_log_textbox(self) -> None:
        """Rebuild the Developer Console textbox according to the active text filter."""
        app = self.app
        flt = app._log_filter_text
        matched = (
            [ln for ln in app._log_history if flt in ln.lower()]
            if flt
            else list(app._log_history)
        )
        app.log_textbox.configure(state="normal")
        app.log_textbox.delete("1.0", "end")
        inner = app.log_textbox._textbox
        for ln in matched:
            inner.insert("end", ln + "\n", (classify_log_tag(ln),))
        if matched and bool(app.log_autoscroll_var.get()):
            app.log_textbox.see("end")
        app.log_textbox.configure(state="disabled")
        self.update_log_count_badge(visible_count=len(matched))

    def update_log_count_badge(self, visible_count: Optional[int] = None) -> None:
        """Refresh the stream item count badge for either Summary or Console mode."""
        app = self.app
        if not hasattr(app, "lbl_log_count"):
            return
        if app._activity_mode == "summary":
            app.lbl_log_count.configure(text=app._t("summary_count", total=len(app._summary_events)))
            return
        total = len(app._log_history)
        if app._log_filter_text:
            vis = (
                visible_count
                if visible_count is not None
                else sum(1 for ln in app._log_history if app._log_filter_text in ln.lower())
            )
            app.lbl_log_count.configure(text=app._t("logs_count_filtered", vis=vis, total=total))
        else:
            app.lbl_log_count.configure(text=app._t("logs_count", total=total))

    def clear_logs(self) -> None:
        """Clear both raw log history and summary events, then refresh textboxes and count badge."""
        app = self.app
        app._log_history.clear()
        app._summary_events.clear()
        app.log_textbox.configure(state="normal")
        app.log_textbox.delete("1.0", "end")
        app.log_textbox.configure(state="disabled")
        self.rebuild_summary_textbox()
        self.update_log_count_badge(visible_count=0)
