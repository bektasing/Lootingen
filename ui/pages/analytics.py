# -*- coding: utf-8 -*-
"""
Analytics page module for Lootingen.
Provides compact numeric/axis formatters and the AnalyticsPage controller
covering summary KPIs, loot target progress, hourly yield trend chart,
pattern efficiency breakdown, and searchable recent battles table.
"""

import math
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk

from stats_store import compute_loot_target_progress
from ui import theme


def fmt_compact(value: int) -> str:
    """Format large numbers compactly (e.g. 2_000_000_000 -> 2.00B, 1_450_000 -> 1.45M)."""
    val = int(value)
    if abs(val) >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 10_000:
        return f"{val / 1_000:.1f}K"
    return f"{val:,}"


def fmt_target_m(value: int) -> str:
    """Format loot target/remaining amounts in readable M/B notation (e.g. 990_000_000 -> 990.0M)."""
    val = max(0, int(value))
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{val:,}"


def compute_nice_axis_top(max_val: int, steps: int = 4) -> int:
    """
    Compute a clean rounded Y-axis upper bound divided evenly into `steps` intervals
    (e.g. 121.3M -> 160M => 0, 40M, 80M, 120M, 160M).
    """
    n_steps = max(1, int(steps))
    raw_top = max(1_000_000.0, float(max_val) * 1.12)
    raw_step = raw_top / float(n_steps)
    exp = 10.0 ** math.floor(math.log10(max(1.0, raw_step)))
    frac = raw_step / exp
    if frac <= 1.0:
        nice_frac = 1.0
    elif frac <= 2.0:
        nice_frac = 2.0
    elif frac <= 2.5:
        nice_frac = 2.5
    elif frac <= 4.0:
        nice_frac = 4.0
    elif frac <= 5.0:
        nice_frac = 5.0
    else:
        nice_frac = 10.0
    nice_step = int(round(nice_frac * exp))
    return max(n_steps, nice_step * n_steps)


def fmt_axis_tick(value: int) -> str:
    """Format chart Y-axis labels cleanly without clipping or fractional noise."""
    v = max(0, int(value))
    if v == 0:
        return "0"
    if v >= 1_000_000:
        m = v / 1_000_000.0
        return f"{int(round(m))}M" if abs(m - round(m)) < 0.05 else f"{m:.1f}M"
    if v >= 1_000:
        k = v / 1_000.0
        return f"{int(round(k))}K" if abs(k - round(k)) < 0.05 else f"{k:.1f}K"
    return f"{v:,}"


def fmt_runtime(seconds: float, lang: str = "tr") -> str:
    """Format runtime seconds into a compact readable string (e.g. '01s 26dk' / '01h 26m')."""
    sec = max(0, int(round(float(seconds or 0.0))))
    if sec <= 0:
        return "—"
    hours = sec // 3600
    mins = (sec % 3600) // 60
    rem_sec = sec % 60
    if str(lang).strip().lower() == "en":
        if hours > 0:
            return f"{hours:02d}h {mins:02d}m"
        if mins > 0:
            return f"{mins:02d}m {rem_sec:02d}s"
        return f"{rem_sec}s"
    if hours > 0:
        return f"{hours:02d}s {mins:02d}dk"
    if mins > 0:
        return f"{mins:02d}dk {rem_sec:02d}sn"
    return f"{rem_sec}sn"


class AnalyticsPage:
    """Controller for the Analytics page widgets, chart rendering, and battle history table."""

    def __init__(self, app: Any, page: ctk.CTkFrame) -> None:
        """Bind the analytics page controller to the host application and target frame."""
        self.app = app
        self.page = page
        self._last_hourly_rate: int = 0

    def build(self) -> None:
        """Build the Analytics page layout and assign widget references onto `self.app`."""
        app = self.app
        page = self.page

        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        app._build_page_header(page, "page_analytics_title", "page_analytics_sub")

        an_scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        an_scroll.grid(row=1, column=0, sticky="nsew")
        an_scroll.grid_columnconfigure(0, weight=1)
        app.analytics_scroll = an_scroll

        # 0) Top control bar: scope toggle + battle count | refresh + reset
        hdr = ctk.CTkFrame(an_scroll, fg_color="transparent")
        hdr.grid(row=0, column=0, pady=(2, 10), sticky="ew")
        hdr.grid_columnconfigure(1, weight=1)

        scope_pill = ctk.CTkFrame(
            hdr,
            fg_color=theme.SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER,
        )
        scope_pill.grid(row=0, column=0, sticky="w")

        app.btn_scope_all = app._bind_i18n(
            ctk.CTkButton(
                scope_pill,
                text=app._t("an_scope_all"),
                width=112,
                height=30,
                corner_radius=8,
                font=theme.font(12, "bold"),
                command=lambda: self.set_analytics_scope(session_only=False),
            ),
            "an_scope_all",
        )
        app.btn_scope_all.grid(row=0, column=0, padx=3, pady=3)

        app.btn_scope_session = app._bind_i18n(
            ctk.CTkButton(
                scope_pill,
                text=app._t("an_scope_session"),
                width=112,
                height=30,
                corner_radius=8,
                font=theme.font(12, "bold"),
                command=lambda: self.set_analytics_scope(session_only=True),
            ),
            "an_scope_session",
        )
        app.btn_scope_session.grid(row=0, column=1, padx=3, pady=3)

        app.lbl_an_count = ctk.CTkLabel(
            hdr,
            text=app._t("an_battles_badge", count=0),
            font=theme.font(12, "bold"),
            text_color=theme.TEXT_MUTED,
        )
        app.lbl_an_count.grid(row=0, column=1, padx=(12, 8), sticky="w")

        hdr_actions = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_actions.grid(row=0, column=2, sticky="e")

        app.btn_refresh = app._bind_i18n(
            theme.ghost_button(
                hdr_actions,
                app._t("btn_refresh"),
                command=lambda: self.refresh(force=True),
                width=94,
            ),
            "btn_refresh",
        )
        app.btn_refresh.pack(side="left", padx=(0, 8))

        app.btn_reset_analytics = app._bind_i18n(
            ctk.CTkButton(
                hdr_actions,
                text=app._t("btn_reset_analytics"),
                width=132,
                height=32,
                corner_radius=8,
                fg_color=theme.DANGER_SOFT,
                hover_color=theme.DANGER_HOVER,
                border_width=1,
                border_color=theme.DANGER_BORDER,
                text_color=theme.DANGER_TEXT,
                font=theme.font(12, "bold"),
                command=self.on_reset_analytics_clicked,
            ),
            "btn_reset_analytics",
        )
        app.btn_reset_analytics.pack(side="left")

        # 1) Row 1: 4 Clean Summary KPI Cards (Total Loot | Runtime | Battles & Search | Bonus & Walls)
        sum_row = ctk.CTkFrame(an_scroll, fg_color="transparent")
        sum_row.grid(row=1, column=0, pady=(0, 12), sticky="ew")
        for c in range(4):
            sum_row.grid_columnconfigure(c, weight=1, uniform="an_sum")

        # Card 1: Total Loot + Hourly Rate + Best Single Raid
        s_loot = theme.card(sum_row)
        s_loot.grid(row=0, column=0, padx=(0, 6), sticky="nsew")
        app._bind_i18n(
            ctk.CTkLabel(
                s_loot,
                text=app._t("an_kpi_loot_title"),
                font=theme.font(10, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "an_kpi_loot_title",
        ).pack(anchor="w", padx=14, pady=(12, 2))
        app.lbl_an_total_loot = ctk.CTkLabel(
            s_loot,
            text="0",
            font=theme.font(21, "bold", mono=True),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_an_total_loot.pack(anchor="w", padx=14, pady=(0, 2))
        app.lbl_an_loot_rate = ctk.CTkLabel(
            s_loot,
            text=app._t("an_rate_fmt", rate="0"),
            font=theme.font(11, "bold", mono=True),
            text_color=theme.TEXT_SECONDARY,
        )
        app.lbl_an_loot_rate.pack(anchor="w", padx=14, pady=(0, 1))
        app.lbl_an_best_loot = ctk.CTkLabel(
            s_loot,
            text=app._t("an_best_loot_fmt", val="0"),
            font=theme.font(10),
            text_color=theme.TEXT_MUTED,
        )
        app.lbl_an_best_loot.pack(anchor="w", padx=14, pady=(0, 11))

        # Card 2: Total Runtime + Avg Battle Duration
        s_runtime = theme.card(sum_row)
        s_runtime.grid(row=0, column=1, padx=6, sticky="nsew")
        app._bind_i18n(
            ctk.CTkLabel(
                s_runtime,
                text=app._t("an_kpi_runtime_title"),
                font=theme.font(10, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "an_kpi_runtime_title",
        ).pack(anchor="w", padx=14, pady=(12, 2))
        app.lbl_an_runtime_val = ctk.CTkLabel(
            s_runtime,
            text="—",
            font=theme.font(21, "bold", mono=True),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_an_runtime_val.pack(anchor="w", padx=14, pady=(0, 2))
        app.lbl_an_avg_dur = ctk.CTkLabel(
            s_runtime,
            text=app._t("an_avg_dur_none"),
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        )
        app.lbl_an_avg_dur.pack(anchor="w", padx=14, pady=(0, 12))

        # Card 3: Battles & Search (Total battles, skipped, avg search time, natural/early exit %)
        s_battles = theme.card(sum_row)
        s_battles.grid(row=0, column=2, padx=6, sticky="nsew")
        app._bind_i18n(
            ctk.CTkLabel(
                s_battles,
                text=app._t("an_kpi_battles_title"),
                font=theme.font(10, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "an_kpi_battles_title",
        ).pack(anchor="w", padx=14, pady=(12, 2))
        app.lbl_an_battles_val = ctk.CTkLabel(
            s_battles,
            text=app._t("an_sum_battles_val", count=0),
            font=theme.font(20, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_an_battles_val.pack(anchor="w", padx=14, pady=(0, 2))
        app.lbl_an_search_sub = ctk.CTkLabel(
            s_battles,
            text=app._t("an_search_line_fmt", skipped="—", search="—"),
            font=theme.font(10),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        app.lbl_an_search_sub.pack(anchor="w", padx=14, pady=(0, 1))
        app.lbl_an_exit_sub = ctk.CTkLabel(
            s_battles,
            text=app._t("an_exit_rate_line", nat_pct="0", early_pct="0"),
            font=theme.font(10),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        app.lbl_an_exit_sub.pack(anchor="w", padx=14, pady=(0, 11))

        # Card 4: League Bonus & Walls
        s_bonus_wall = theme.card(sum_row)
        s_bonus_wall.grid(row=0, column=3, padx=(6, 0), sticky="nsew")
        app._bind_i18n(
            ctk.CTkLabel(
                s_bonus_wall,
                text=app._t("an_kpi_bonus_wall_title"),
                font=theme.font(10, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "an_kpi_bonus_wall_title",
        ).pack(anchor="w", padx=14, pady=(12, 2))
        app.lbl_an_bonus_val = ctk.CTkLabel(
            s_bonus_wall,
            text=app._t("an_sum_bonus_val", val="0", pct="0"),
            font=theme.font(20, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_an_bonus_val.pack(anchor="w", padx=14, pady=(0, 2))
        app.lbl_an_wall_val = ctk.CTkLabel(
            s_bonus_wall,
            text=app._t("an_sum_wall_val", count=0),
            font=theme.font(11, "bold"),
            text_color=theme.TEXT_SECONDARY,
        )
        app.lbl_an_wall_val.pack(anchor="w", padx=14, pady=(0, 12))

        # 2) Row 2: Loot target / ETA card
        app.target_progress_card = theme.card(an_scroll)
        app.target_progress_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")
        app.target_progress_card.grid_columnconfigure(0, weight=1)

        tp_hdr = ctk.CTkFrame(app.target_progress_card, fg_color="transparent")
        tp_hdr.grid(row=0, column=0, padx=16, pady=(11, 6), sticky="ew")
        tp_hdr.grid_columnconfigure(1, weight=1)

        tp_left = ctk.CTkFrame(tp_hdr, fg_color="transparent")
        tp_left.grid(row=0, column=0, sticky="w")

        app._bind_i18n(
            theme.section_label(tp_left, app._t("an_target_card_title")),
            "an_target_card_title",
        ).pack(side="left")

        app.lbl_target_badge = ctk.CTkLabel(
            tp_left,
            text=app._t("an_target_off_badge"),
            font=theme.font(11, "bold"),
            text_color=theme.TEXT_MUTED,
            fg_color=theme.SURFACE_ELEVATED,
            corner_radius=6,
            padx=8,
            pady=2,
        )
        app.lbl_target_badge.pack(side="left", padx=(10, 0))

        tp_controls = ctk.CTkFrame(tp_hdr, fg_color="transparent")
        tp_controls.grid(row=0, column=2, sticky="e")

        app._bind_i18n(
            ctk.CTkLabel(
                tp_controls,
                text=app._t("an_target_lbl"),
                font=theme.font(11, "bold"),
                text_color=theme.TEXT_MUTED,
            ),
            "an_target_lbl",
        ).pack(side="left", padx=(0, 6))

        app.entry_loot_target = app._bind_i18n(
            ctk.CTkEntry(
                tp_controls,
                width=78,
                height=28,
                corner_radius=7,
                fg_color=theme.SURFACE_SUNKEN,
                border_color=theme.BORDER,
                text_color=theme.TEXT_PRIMARY,
                placeholder_text=app._t("an_target_ph"),
                font=theme.font(12, "bold", mono=True),
            ),
            "an_target_ph",
            prop="placeholder_text",
        )
        init_target_m = app.cfg.get_loot_target_millions()
        if init_target_m > 0:
            app.entry_loot_target.insert(0, str(init_target_m))
        app.entry_loot_target.pack(side="left", padx=(0, 12))
        app.entry_loot_target.bind("<Return>", self.on_loot_target_committed)
        app.entry_loot_target.bind("<FocusOut>", self.on_loot_target_committed)

        app.chk_stop_on_target = app._bind_i18n(
            ctk.CTkCheckBox(
                tp_controls,
                text=app._t("an_target_stop_chk"),
                variable=app.stop_on_loot_target_var,
                command=self.on_stop_on_loot_target_toggled,
                font=theme.font(11),
                text_color=theme.TEXT_SECONDARY,
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
                checkmark_color=theme.TEXT_ON_ACCENT,
                border_color=theme.BORDER,
                checkbox_width=16,
                checkbox_height=16,
                corner_radius=4,
            ),
            "an_target_stop_chk",
        )
        app.chk_stop_on_target.pack(side="left")

        app.target_progress_bar = ctk.CTkProgressBar(
            app.target_progress_card,
            height=9,
            corner_radius=5,
            fg_color=theme.SURFACE_SUNKEN,
            progress_color=theme.SWITCH_ACTIVE,
        )
        app.target_progress_bar.grid(row=1, column=0, padx=16, pady=(2, 6), sticky="ew")
        app.target_progress_bar.set(0.0)

        app.lbl_target_summary = ctk.CTkLabel(
            app.target_progress_card,
            text="",
            font=theme.font(12),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        app.lbl_target_summary.grid(row=2, column=0, padx=16, pady=(0, 11), sticky="ew")

        # 3) Row 3: Hourly yield trend chart (left) + Pattern efficiency (right)
        top_split = ctk.CTkFrame(an_scroll, fg_color="transparent")
        top_split.grid(row=3, column=0, pady=(0, 12), sticky="ew")
        top_split.grid_columnconfigure(0, weight=3)
        top_split.grid_columnconfigure(1, weight=2)

        chart_card = theme.card(top_split)
        chart_card.grid(row=0, column=0, padx=(0, 6), sticky="nsew")
        chart_card.grid_columnconfigure(0, weight=1)

        chart_hdr = ctk.CTkFrame(chart_card, fg_color="transparent")
        chart_hdr.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        chart_hdr.grid_columnconfigure(0, weight=1)

        app._bind_i18n(
            theme.section_label(chart_hdr, app._t("an_chart_title")),
            "an_chart_title",
        ).grid(row=0, column=0, sticky="w")

        app.lbl_chart_latest = ctk.CTkLabel(
            chart_hdr,
            text="",
            font=theme.font(12, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        app.lbl_chart_latest.grid(row=0, column=1, sticky="e")

        app.trend_canvas = tk.Canvas(
            chart_card,
            height=224,
            bg=theme.SURFACE_SUNKEN,
            highlightthickness=1,
            highlightbackground=theme.BORDER_SUBTLE,
            bd=0,
        )
        app.trend_canvas.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="ew")
        app.trend_canvas.bind("<Configure>", self.on_trend_canvas_configure)

        pat_card = theme.card(top_split)
        pat_card.grid(row=0, column=1, padx=(6, 0), sticky="nsew")
        pat_card.grid_columnconfigure(0, weight=1)
        pat_card.grid_rowconfigure(1, weight=1)

        app._bind_i18n(
            theme.section_label(pat_card, app._t("an_pattern_title")),
            "an_pattern_title",
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        app.pattern_summary_scroll = ctk.CTkScrollableFrame(
            pat_card,
            height=206,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        app.pattern_summary_scroll.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        app.pattern_summary_scroll.grid_columnconfigure(0, weight=1)

        # 4) Row 4: Recent battles table with search & exit reason filters
        hist_card = theme.card(an_scroll)
        hist_card.grid(row=4, column=0, pady=(0, 10), sticky="nsew")
        hist_card.grid_columnconfigure(0, weight=1)
        hist_card.grid_rowconfigure(1, weight=1)

        hist_hdr = ctk.CTkFrame(hist_card, fg_color="transparent")
        hist_hdr.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        hist_hdr.grid_columnconfigure(1, weight=1)

        app._bind_i18n(
            theme.section_label(hist_hdr, app._t("an_history_title")),
            "an_history_title",
        ).grid(row=0, column=0, sticky="w")

        app.lbl_an_filtered_count = ctk.CTkLabel(
            hist_hdr,
            text="",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        app.lbl_an_filtered_count.grid(row=0, column=1, padx=10, sticky="w")

        hist_filters = ctk.CTkFrame(hist_hdr, fg_color="transparent")
        hist_filters.grid(row=0, column=2, sticky="e")

        app.entry_an_filter = app._bind_i18n(
            ctk.CTkEntry(
                hist_filters,
                width=190,
                height=28,
                corner_radius=8,
                fg_color=theme.SURFACE_SUNKEN,
                border_color=theme.BORDER,
                text_color=theme.TEXT_PRIMARY,
                placeholder_text=app._t("an_filter_ph"),
                font=theme.font(11),
            ),
            "an_filter_ph",
            prop="placeholder_text",
        )
        app.entry_an_filter.pack(side="left", padx=(0, 8))
        app.entry_an_filter.bind("<KeyRelease>", self.on_an_filter_changed)

        app.an_exit_filter_menu = ctk.CTkOptionMenu(
            hist_filters,
            values=list(app._an_exit_label_to_key.keys()),
            width=136,
            height=28,
            corner_radius=8,
            fg_color=theme.SURFACE_SUNKEN,
            button_color=theme.BTN_SECONDARY,
            button_hover_color=theme.SURFACE_HOVER,
            dropdown_fg_color=theme.SURFACE_ELEVATED,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(11, "bold"),
            command=self.on_an_exit_filter_changed,
        )
        app.an_exit_filter_menu.set(app._an_exit_key_to_label["all"])
        app.an_exit_filter_menu.pack(side="left")

        self.configure_battles_treeview_style()

        tree_box = ctk.CTkFrame(
            hist_card,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        tree_box.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        tree_box.grid_columnconfigure(0, weight=1)
        tree_box.grid_rowconfigure(0, weight=1)

        cols = ("time", "pattern", "loot", "duration", "exit")
        app.battles_tree = ttk.Treeview(
            tree_box,
            columns=cols,
            show="headings",
            height=10,
            selectmode="browse",
            style="Lootingen.Treeview",
        )
        col_defs = [
            ("time", app._t("an_col_time"), 86, "w", False),
            ("pattern", app._t("an_col_pattern"), 185, "w", True),
            ("loot", app._t("an_col_loot"), 260, "w", True),
            ("duration", app._t("an_col_dur"), 90, "e", False),
            ("exit", app._t("an_col_exit"), 148, "e", False),
        ]
        for col_id, heading_text, width_px, anchor, stretch in col_defs:
            app.battles_tree.heading(col_id, text=heading_text, anchor=anchor)
            app.battles_tree.column(
                col_id,
                width=width_px,
                minwidth=max(64, width_px - 24),
                anchor=anchor,
                stretch=stretch,
            )

        app.battles_tree.tag_configure("even", background=theme.SURFACE, foreground=theme.TEXT_PRIMARY)
        app.battles_tree.tag_configure("odd", background=theme.SURFACE_SUNKEN, foreground=theme.TEXT_PRIMARY)
        app.battles_tree.tag_configure("exit_smart_even", background=theme.SURFACE, foreground=theme.TEXT_SECONDARY)
        app.battles_tree.tag_configure("exit_smart_odd", background=theme.SURFACE_SUNKEN, foreground=theme.TEXT_SECONDARY)
        app.battles_tree.tag_configure("exit_low_even", background=theme.SURFACE, foreground=theme.SUCCESS)
        app.battles_tree.tag_configure("exit_low_odd", background=theme.SURFACE_SUNKEN, foreground=theme.SUCCESS)
        app.battles_tree.tag_configure("exit_timeout_even", background=theme.SURFACE, foreground=theme.WARNING)
        app.battles_tree.tag_configure("exit_timeout_odd", background=theme.SURFACE_SUNKEN, foreground=theme.WARNING)

        app.battles_tree_scrollbar = ctk.CTkScrollbar(
            tree_box,
            orientation="vertical",
            command=app.battles_tree.yview,
            fg_color=theme.SURFACE_SUNKEN,
        )
        app.battles_tree.configure(yscrollcommand=app.battles_tree_scrollbar.set)
        app.battles_tree.grid(row=0, column=0, padx=(6, 0), pady=6, sticky="nsew")
        app.battles_tree_scrollbar.grid(row=0, column=1, padx=(2, 6), pady=6, sticky="ns")
        if hasattr(app, "_bind_direct_scroll_intercept"):
            app._bind_direct_scroll_intercept(app.battles_tree)

        app.lbl_battles_empty = ctk.CTkLabel(
            tree_box,
            text=app._t("an_history_empty"),
            font=theme.font(12),
            text_color=theme.TEXT_MUTED,
            fg_color=theme.SURFACE_SUNKEN,
        )

        self.sync_analytics_scope_buttons()

    def configure_battles_treeview_style(self) -> None:
        """Configure the ttk.Treeview style to match the dark desktop theme."""
        style = ttk.Style(self.app)
        try:
            if "clam" in style.theme_names():
                style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Lootingen.Treeview",
            background=theme.SURFACE_SUNKEN,
            fieldbackground=theme.SURFACE_SUNKEN,
            foreground=theme.TEXT_PRIMARY,
            rowheight=30,
            borderwidth=0,
            relief="flat",
            font=("Menlo", 11),
        )
        style.map(
            "Lootingen.Treeview",
            background=[("selected", theme.ACCENT_SOFT)],
            foreground=[("selected", theme.TEXT_PRIMARY)],
        )
        style.configure(
            "Lootingen.Treeview.Heading",
            background=theme.SURFACE_ELEVATED,
            foreground=theme.TEXT_MUTED,
            relief="flat",
            borderwidth=0,
            padding=(10, 7),
            font=("Helvetica", 11, "bold"),
        )
        style.map(
            "Lootingen.Treeview.Heading",
            background=[("active", theme.SURFACE_ELEVATED)],
            foreground=[("active", theme.TEXT_SECONDARY)],
        )
        style.layout(
            "Lootingen.Treeview",
            [("Lootingen.Treeview.treearea", {"sticky": "nswe"})],
        )

    def on_trend_canvas_configure(self, event: Any) -> None:
        """Redraw the hourly trend chart only when the canvas dimensions actually change."""
        size = (int(getattr(event, "width", 0)), int(getattr(event, "height", 0)))
        if size[0] <= 1 or size[1] <= 1 or size == self.app._last_chart_size:
            return
        self.app._last_chart_size = size
        self.draw_hourly_trend_chart()

    def set_analytics_scope(self, session_only: bool) -> None:
        """Switch between all-time and current-session analytics scopes."""
        self.app._analytics_session_only = bool(session_only)
        self.sync_analytics_scope_buttons()
        self.refresh()

    def sync_analytics_scope_buttons(self) -> None:
        """Update visual active states for the analytics scope toggle buttons."""
        app = self.app
        if not hasattr(app, "btn_scope_all"):
            return
        for btn, active in (
            (app.btn_scope_all, not app._analytics_session_only),
            (app.btn_scope_session, app._analytics_session_only),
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

    def on_reset_analytics_clicked(self) -> None:
        """Ask confirmation before permanently clearing battle and wall analytics history."""
        app = self.app
        confirmed = messagebox.askyesno(
            app._t("dlg_reset_analytics_title"),
            app._t("dlg_reset_analytics_prompt"),
            icon="warning",
            parent=app,
        )
        if confirmed:
            self.reset_analytics_history()

    def reset_analytics_history(self) -> None:
        """Clear persistent and in-memory battle/wall history without altering bot settings."""
        app = self.app
        app.battle_store.clear_all(persist=True)
        app._last_analytics_sig = None
        self.refresh(force=True)
        app._append_log_line(app._t("log_analytics_reset"))
        app.toasts.show(app._t("toast_analytics_reset"), kind="info")

    def on_loot_target_committed(self, _event: Any = None) -> None:
        """Normalize and persist the loot target input."""
        app = self.app
        if not hasattr(app, "entry_loot_target"):
            return
        raw = app.entry_loot_target.get().strip()
        prev_m = app.cfg.get_loot_target_millions()
        app.cfg.set("loot_target_millions", raw, persist=True)
        new_m = app.cfg.get_loot_target_millions()
        formatted = str(new_m) if new_m > 0 else ""
        if app.entry_loot_target.get() != formatted:
            app._set_entry_text(app.entry_loot_target, formatted)
        if new_m != prev_m:
            self.refresh()
            if new_m > 0:
                app.toasts.show(app._t("toast_quick_target", val=new_m), kind="success")
            else:
                app.toasts.show(app._t("toast_quick_target_off"), kind="info")

    def on_stop_on_loot_target_toggled(self) -> None:
        """Persist the stop-on-loot-target checkbox state and refresh target progress."""
        app = self.app
        val = bool(app.stop_on_loot_target_var.get())
        app.cfg.set("stop_on_loot_target", val, persist=True)
        self.refresh()

    def _compute_scope_runtime_sec(
        self,
        *,
        session_only: bool,
        summary: Dict[str, Any],
    ) -> float:
        """Compute total bot runtime in seconds for the selected analytics scope."""
        app = self.app
        live_uptime = float(app.bot.get_live_metrics().get("uptime_seconds", 0.0) or 0.0)
        if session_only:
            if live_uptime > 0:
                return live_uptime
            return float(summary.get("est_total_sec", 0.0) or 0.0)

        sessions = app.sessions.list_sessions() if hasattr(app, "sessions") else []
        sessions_uptime = sum(float(s.get("uptime_seconds", 0.0) or 0.0) for s in sessions)
        if app.bot.has_session_activity() and not self._is_live_session_already_saved():
            sessions_uptime += live_uptime
        if sessions_uptime > 0:
            return sessions_uptime
        return float(summary.get("est_total_sec", 0.0) or 0.0)

    def get_analytics_hourly_rate(
        self,
        *,
        session_only: bool,
        summary: Optional[Dict[str, Any]] = None,
        runtime_sec: Optional[float] = None,
    ) -> int:
        """
        Return the single unified hourly loot rate used across the top KPI card,
        trend chart header, and loot target ETA calculation.
        """
        app = self.app
        summ = summary if summary is not None else app.battle_store.get_summary_stats(session_only=session_only)
        rt = (
            float(runtime_sec)
            if runtime_sec is not None
            else self._compute_scope_runtime_sec(session_only=session_only, summary=summ)
        )
        total_loot = int(summ.get("total_ge", 0) or 0)
        if total_loot > 0 and rt > 0.0:
            return int(round(total_loot / (rt / 3600.0)))
        if session_only:
            live_lph = int(app._last_stats_snapshot.get("loot_per_hour", 0) or 0)
            if live_lph > 0:
                return live_lph
        return 0

    def update_loot_target_card(self, collected_ge: int, hourly_rate_ge: int) -> None:
        """Update the loot target progress card, badge, bar, and ETA summary."""
        app = self.app
        if not hasattr(app, "target_progress_card"):
            return
        target_m = app.cfg.get_loot_target_millions()
        info = compute_loot_target_progress(
            collected_ge=collected_ge,
            target_millions=float(target_m),
            hourly_rate_ge=float(hourly_rate_ge),
            lang=app.lang,
        )
        if not info["enabled"]:
            app.target_progress_card.configure(border_color=theme.BORDER)
            app.target_progress_bar.grid_remove()
            app.lbl_target_badge.configure(
                text=app._t("an_target_off_badge"),
                text_color=theme.TEXT_MUTED,
                fg_color=theme.SURFACE_ELEVATED,
            )
            app.lbl_target_summary.configure(
                text=app._t("an_target_off_hint"),
                font=theme.font(11),
                text_color=theme.TEXT_MUTED,
            )
            return

        app.target_progress_bar.grid(row=1, column=0, padx=16, pady=(2, 6), sticky="ew")
        app.target_progress_bar.set(info["progress"])

        if info["completed"]:
            app.target_progress_card.configure(border_color=theme.BORDER)
            app.target_progress_bar.configure(progress_color=theme.SUCCESS)
            app.lbl_target_badge.configure(
                text=app._t("an_target_done_badge"),
                text_color=theme.TEXT_PRIMARY,
                fg_color=theme.SURFACE_ELEVATED,
            )
        else:
            app.target_progress_card.configure(border_color=theme.BORDER)
            app.target_progress_bar.configure(progress_color=theme.SWITCH_ACTIVE)
            pct_badge = f"{info['percent']:.1f}%" if app.lang == "en" else f"%{info['percent']:.1f}"
            app.lbl_target_badge.configure(
                text=pct_badge,
                text_color=theme.TEXT_PRIMARY,
                fg_color=theme.SURFACE_ELEVATED,
            )

        app.lbl_target_summary.configure(
            text=app._t(
                "an_target_summary",
                collected=fmt_target_m(info["collected"]),
                target=fmt_target_m(info["target"]),
                pct=f"{info['percent']:.1f}",
                remaining=fmt_target_m(info["remaining"]),
                eta=info["eta_str"],
            ),
            font=theme.font(12, "bold"),
            text_color=theme.TEXT_SECONDARY,
        )

    @staticmethod
    def _fmt_pct(value: float) -> str:
        """Format percentage values cleanly without trailing .0 when whole."""
        return f"{int(round(value))}" if abs(value - round(value)) < 0.05 else f"{value:.1f}"

    def _is_live_session_already_saved(self) -> bool:
        """Return True when the active bot session has already been persisted to `app.sessions`."""
        saved_sig = getattr(self.app, "_last_saved_session_sig", None)
        if saved_sig is None or not hasattr(self.app.bot, "get_session_signature"):
            return False
        return saved_sig == self.app.bot.get_session_signature()

    def _compute_search_efficiency(
        self,
        *,
        session_only: bool,
        summary: Dict[str, Any],
    ) -> Tuple[str, str]:
        """Compute read-only skipped villages count and average search time strings."""
        app = self.app
        recs = app.battle_store.get_recent_battles(limit=0, session_only=session_only)
        battle_sec = sum(float(r.get("duration_sec", 0.0)) for r in recs)
        live_uptime = float(app.bot.get_live_metrics().get("uptime_seconds", 0.0) or 0.0)
        live_skipped = int(app.bot.stats.get("skipped_villages", 0) or 0)

        if session_only:
            if summary["battles"] == 0 and live_skipped == 0:
                return ("—", "—")
            skipped_str = str(live_skipped)
            if live_skipped > 0 and live_uptime > battle_sec:
                avg_search = (live_uptime - battle_sec) / float(live_skipped + max(1, summary["battles"]))
                search_str = app._t("an_search_sec_fmt", sec=f"{avg_search:.1f}")
            else:
                search_str = "—"
            return (skipped_str, search_str)

        sessions = app.sessions.list_sessions() if hasattr(app, "sessions") else []
        has_saved_skip = any("skipped_villages" in s for s in sessions)
        total_skipped = sum(int(s.get("skipped_villages", 0) or 0) for s in sessions if "skipped_villages" in s)
        total_uptime = sum(float(s.get("uptime_seconds", 0.0) or 0.0) for s in sessions)
        if app.bot.has_session_activity() and not self._is_live_session_already_saved():
            total_skipped += live_skipped
            total_uptime += live_uptime
            if live_skipped > 0:
                has_saved_skip = True

        if (not has_saved_skip and total_skipped == 0) or (summary["battles"] == 0 and total_skipped == 0):
            return ("—", "—")

        skipped_str = str(total_skipped)
        if total_skipped > 0 and total_uptime > battle_sec:
            avg_search = (total_uptime - battle_sec) / float(total_skipped + max(1, summary["battles"]))
            search_str = app._t("an_search_sec_fmt", sec=f"{avg_search:.1f}")
        else:
            search_str = "—"
        return (skipped_str, search_str)

    def refresh(self, force: bool = False) -> bool:
        """
        Refresh all analytics cards, target progress, trend chart, pattern panel,
        and recent battles table using a signature dirty-check to skip redundant redraws.
        """
        app = self.app
        if not hasattr(app, "trend_canvas"):
            return False
        sess_only = app._analytics_session_only
        b_cnt, w_cnt, last_ts = app.battle_store.get_data_signature(session_only=sess_only)
        target_m = app.cfg.get_loot_target_millions()
        stop_on_target = app.cfg.get_stop_on_loot_target()
        live_uptime = float(app.bot.get_live_metrics().get("uptime_seconds", 0.0) or 0.0)
        live_skipped = int(app.bot.stats.get("skipped_villages", 0) or 0)
        sess_cnt = len(app.sessions.list_sessions()) if hasattr(app, "sessions") else 0
        sig = (
            sess_only,
            b_cnt,
            w_cnt,
            last_ts,
            app.lang,
            target_m,
            stop_on_target,
            live_skipped,
            int(live_uptime // 10),
            sess_cnt,
        )
        if not force and sig == app._last_analytics_sig:
            return False
        app._last_analytics_sig = sig

        summary = app.battle_store.get_summary_stats(session_only=sess_only)
        runtime_sec = self._compute_scope_runtime_sec(session_only=sess_only, summary=summary)
        hourly_rate = self.get_analytics_hourly_rate(
            session_only=sess_only,
            summary=summary,
            runtime_sec=runtime_sec,
        )
        self._last_hourly_rate = hourly_rate

        app.lbl_an_count.configure(text=app._t("an_battles_badge", count=summary["battles"]))

        # Card 1: Total Loot + Unified Hourly Rate + Best Raid
        app.lbl_an_total_loot.configure(text=fmt_compact(summary["total_ge"]))
        app.lbl_an_loot_rate.configure(text=app._t("an_rate_fmt", rate=fmt_compact(hourly_rate)))
        app.lbl_an_best_loot.configure(
            text=app._t("an_best_loot_fmt", val=fmt_compact(summary["best_battle_ge"]))
        )

        # Card 2: Total Runtime + Avg Battle Duration
        app.lbl_an_runtime_val.configure(text=fmt_runtime(runtime_sec, lang=app.lang))
        if summary["battles"] > 0:
            dur_v = summary["avg_duration_sec"]
            dur_str = f"{int(round(dur_v))}" if dur_v >= 10 else f"{dur_v:.1f}"
            app.lbl_an_avg_dur.configure(text=app._t("an_avg_dur_fmt", dur=dur_str))
        else:
            app.lbl_an_avg_dur.configure(text=app._t("an_avg_dur_none"))

        # Card 3: Battles & Search Efficiency + Natural/Early Exit Rate
        app.lbl_an_battles_val.configure(text=app._t("an_sum_battles_val", count=summary["battles"]))
        skipped_str, search_str = self._compute_search_efficiency(
            session_only=sess_only,
            summary=summary,
        )
        app.lbl_an_search_sub.configure(
            text=app._t("an_search_line_fmt", skipped=skipped_str, search=search_str)
        )
        app.lbl_an_exit_sub.configure(
            text=app._t(
                "an_exit_rate_line",
                nat_pct=self._fmt_pct(summary["natural_pct"]),
                early_pct=self._fmt_pct(summary["early_exit_pct"]),
            )
        )

        # Card 4: League Bonus & Walls (compact, no Gold/Elixir split)
        pct_str = self._fmt_pct(summary["bonus_pct"])
        app.lbl_an_bonus_val.configure(
            text=app._t("an_sum_bonus_val", val=fmt_compact(summary["bonus_ge"]), pct=pct_str)
        )
        wall_stats = app.battle_store.get_wall_stats(session_only=sess_only)
        app.lbl_an_wall_val.configure(
            text=app._t("an_sum_wall_val", count=wall_stats["total"])
        )

        self.update_loot_target_card(
            collected_ge=summary["total_ge"],
            hourly_rate_ge=hourly_rate,
        )

        self.draw_hourly_trend_chart(hourly_rate=hourly_rate)
        self.render_pattern_efficiency()
        self.render_recent_battles_table()
        return True

    def draw_hourly_trend_chart(self, hourly_rate: Optional[int] = None) -> None:
        """Render the hourly loot trend line chart onto `app.trend_canvas`."""
        app = self.app
        canvas = app.trend_canvas
        canvas.delete("all")
        w = max(canvas.winfo_width(), 440)
        h = max(canvas.winfo_height(), 205)

        points = app.battle_store.get_hourly_trend_points(
            limit=40, session_only=app._analytics_session_only
        )
        if not points:
            app.lbl_chart_latest.configure(text="")
            canvas.create_text(
                w / 2,
                h / 2,
                text=app._t("an_chart_empty"),
                fill=theme.TEXT_MUTED,
                font=("Helvetica", 12),
                justify="center",
            )
            return

        display_rate = self._last_hourly_rate if hourly_rate is None else int(hourly_rate)
        app.lbl_chart_latest.configure(
            text=app._t("an_rate_fmt", rate=fmt_compact(display_rate))
        )

        pad_l, pad_r, pad_t, pad_b = 78, 22, 20, 30
        plot_w = max(80, w - pad_l - pad_r)
        plot_h = max(60, h - pad_t - pad_b)

        vals = [v for _, v in points]
        max_v = max(vals) if vals else 1
        steps = 4
        y_top = compute_nice_axis_top(max_v, steps=steps)

        for s_i in range(steps + 1):
            frac = s_i / float(steps)
            gy = pad_t + plot_h * (1.0 - frac)
            gval = int(round(y_top * frac))
            canvas.create_line(pad_l, gy, pad_l + plot_w, gy, fill=theme.CHART_GRID, width=1)
            canvas.create_text(
                pad_l - 10,
                gy,
                text=fmt_axis_tick(gval),
                fill=theme.TEXT_MUTED,
                font=("Helvetica", 10),
                anchor="e",
            )

        n = len(points)
        coords: List[Tuple[float, float]] = []
        for idx, (_, val) in enumerate(points):
            x = pad_l + (plot_w / 2.0 if n == 1 else (plot_w * idx / float(n - 1)))
            y = pad_t + plot_h * (1.0 - min(1.0, val / float(y_top)))
            coords.append((x, y))

        if len(coords) >= 2:
            poly: List[float] = [coords[0][0], pad_t + plot_h]
            for cx, cy in coords:
                poly.extend([cx, cy])
            poly.extend([coords[-1][0], pad_t + plot_h])
            canvas.create_polygon(poly, fill=theme.CHART_FILL, outline="")

            flat_line: List[float] = []
            for cx, cy in coords:
                flat_line.extend([cx, cy])
            canvas.create_line(
                flat_line,
                fill=theme.CHART_LINE,
                width=2.5,
                smooth=True,
                splinesteps=14,
            )

        if n <= 25:
            for idx, (cx, cy) in enumerate(coords):
                is_last = idx == n - 1
                r = 4.5 if is_last else 3.0
                fill_c = theme.SUCCESS if is_last else theme.ACCENT
                canvas.create_oval(
                    cx - r, cy - r, cx + r, cy + r, fill=fill_c, outline=theme.SURFACE_SUNKEN, width=1.5
                )
        else:
            lx, ly = coords[-1]
            r = 4.5
            canvas.create_oval(
                lx - r, ly - r, lx + r, ly + r, fill=theme.SUCCESS, outline=theme.SURFACE_SUNKEN, width=1.5
            )

        min_label_gap_px = 56.0
        max_x_labels = max(2, min(6, int(plot_w // min_label_gap_px) + 1))
        label_stride = max(1, (n + max_x_labels - 1) // max_x_labels)
        last_x = coords[-1][0]
        last_drawn_x = -1e9
        label_y = pad_t + plot_h + 15

        for idx in range(0, n - 1, label_stride):
            cx = coords[idx][0]
            if (cx - last_drawn_x) >= min_label_gap_px and (last_x - cx) >= min_label_gap_px:
                canvas.create_text(
                    cx,
                    label_y,
                    text=points[idx][0],
                    fill=theme.TEXT_MUTED,
                    font=("Helvetica", 9),
                )
                last_drawn_x = cx

        canvas.create_text(
            last_x,
            label_y,
            text=points[-1][0],
            fill=theme.TEXT_MUTED,
            font=("Helvetica", 9),
        )

    def render_pattern_efficiency(self) -> None:
        """Rebuild the pattern efficiency breakdown cards inside `app.pattern_summary_scroll`."""
        app = self.app
        for child in list(app.pattern_summary_scroll.winfo_children()):
            child.destroy()

        rows = app.battle_store.get_pattern_efficiency(session_only=app._analytics_session_only)
        if not rows:
            ctk.CTkLabel(
                app.pattern_summary_scroll,
                text=app._t("an_pattern_empty"),
                font=ctk.CTkFont(size=12),
                text_color=theme.TEXT_MUTED,
                wraplength=300,
                justify="center",
            ).pack(pady=48, padx=16)
            return

        max_avg = max(1, max(r["avg_total_ge"] for r in rows))
        for idx, row in enumerate(rows):
            is_top = idx == 0
            item = ctk.CTkFrame(
                app.pattern_summary_scroll,
                fg_color=theme.SURFACE_ELEVATED if is_top else theme.SURFACE,
                corner_radius=9,
                border_width=1,
                border_color=theme.BORDER if is_top else theme.BORDER_SUBTLE,
            )
            item.pack(fill="x", padx=4, pady=3)
            item.grid_columnconfigure(0, weight=1)

            top_line = ctk.CTkFrame(item, fg_color="transparent")
            top_line.grid(row=0, column=0, padx=10, pady=(7, 3), sticky="ew")
            top_line.grid_columnconfigure(1, weight=1)

            ctk.CTkLabel(
                top_line,
                text=row["pattern"],
                font=ctk.CTkFont(family="Menlo", size=12, weight="bold"),
                text_color=theme.TEXT_PRIMARY,
            ).grid(row=0, column=0, sticky="w")

            if is_top:
                ctk.CTkLabel(
                    top_line,
                    text=app._t("an_pattern_top"),
                    font=ctk.CTkFont(size=9, weight="bold"),
                    text_color=theme.TEXT_PRIMARY,
                    fg_color=theme.SURFACE_ELEVATED,
                    corner_radius=5,
                    padx=6,
                    pady=1,
                ).grid(row=0, column=1, padx=(8, 0), sticky="w")

            ctk.CTkLabel(
                top_line,
                text=f"{fmt_compact(row['avg_total_ge'])}  \u2022  {app._t('an_pattern_battles', count=row['battles'])}",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=theme.TEXT_SECONDARY,
            ).grid(row=0, column=2, sticky="e")

            bar = ctk.CTkProgressBar(
                item,
                height=7,
                corner_radius=4,
                fg_color=theme.SURFACE_SUNKEN,
                progress_color=theme.SWITCH_ACTIVE if is_top else theme.TEXT_MUTED,
            )
            bar.grid(row=1, column=0, padx=10, pady=(0, 8), sticky="ew")
            bar.set(max(0.04, min(1.0, row["avg_total_ge"] / float(max_avg))))

    def on_an_filter_changed(self, _event: Any = None) -> None:
        """Filter recent battles in-memory when the search input text changes."""
        app = self.app
        new_flt = app.entry_an_filter.get().strip().lower()
        if new_flt == app._an_filter_text:
            return
        app._an_filter_text = new_flt
        self.render_recent_battles_table(use_cache=True)

    def on_an_exit_filter_changed(self, selected_label: str) -> None:
        """Filter recent battles in-memory when the exit-reason dropdown changes."""
        app = self.app
        new_key = app._an_exit_label_to_key.get(selected_label, "all")
        if new_key == app._an_exit_filter_key:
            return
        app._an_exit_filter_key = new_key
        self.render_recent_battles_table(use_cache=True)

    def render_recent_battles_table(self, use_cache: bool = False) -> None:
        """Populate `app.battles_tree` applying text search and exit-reason filters."""
        app = self.app
        tree = app.battles_tree
        existing = tree.get_children()
        if existing:
            tree.delete(*existing)

        if not use_cache:
            app._cached_recent_battles = app.battle_store.get_recent_battles(
                limit=200, session_only=app._analytics_session_only
            )
        all_records = app._cached_recent_battles
        if not all_records:
            if hasattr(app, "lbl_an_filtered_count"):
                app.lbl_an_filtered_count.configure(text="")
            app.lbl_battles_empty.configure(text=app._t("an_history_empty"))
            app.lbl_battles_empty.place(relx=0.5, rely=0.56, anchor="center")
            return

        dur_unit = app._t("unit_sec")
        exit_label_cache = {
            "smart_exit": app._t("exit_smart_exit"),
            "low_loot": app._t("exit_low_loot"),
            "timeout": app._t("exit_timeout"),
            "natural": app._t("exit_natural"),
        }
        exit_tag_prefix = {
            "smart_exit": "exit_smart_",
            "low_loot": "exit_low_",
            "timeout": "exit_timeout_",
        }

        flt_text = app._an_filter_text
        flt_exit = app._an_exit_filter_key
        filtered: List[Dict[str, Any]] = []
        for rec in all_records:
            exit_key = str(rec.get("exit_reason", "natural"))
            if flt_exit != "all" and exit_key != flt_exit:
                continue
            if flt_text:
                pat_low = str(rec.get("pattern", "")).lower()
                exit_low = (exit_label_cache.get(exit_key) or exit_key).lower()
                if flt_text not in pat_low and flt_text not in exit_low and flt_text not in exit_key.lower():
                    continue
            filtered.append(rec)

        if hasattr(app, "lbl_an_filtered_count"):
            if flt_text or flt_exit != "all":
                app.lbl_an_filtered_count.configure(text=f"{len(filtered)} / {len(all_records)}")
            else:
                app.lbl_an_filtered_count.configure(text="")

        if not filtered:
            app.lbl_battles_empty.configure(text=app._t("an_history_filter_empty"))
            app.lbl_battles_empty.place(relx=0.5, rely=0.56, anchor="center")
            return

        app.lbl_battles_empty.place_forget()

        fmt_hhmm = app.battle_store.format_time_hhmm
        for idx, rec in enumerate(filtered):
            parity = "even" if idx % 2 == 0 else "odd"
            time_str = fmt_hhmm(str(rec.get("timestamp", "")))
            pat_str = str(rec.get("pattern", "-"))
            raid_ge = int(rec.get("gold", 0)) + int(rec.get("elixir", 0))
            bonus_ge = int(rec.get("bonus_gold", 0)) + int(rec.get("bonus_elixir", 0))
            loot_str = (
                f"{fmt_compact(raid_ge)}  (+{fmt_compact(bonus_ge)})"
                if bonus_ge > 0
                else fmt_compact(raid_ge)
            )
            dur_val = float(rec.get("duration_sec", 0.0))
            dur_str = f"{int(round(dur_val))}{dur_unit}"
            exit_key = str(rec.get("exit_reason", "natural"))
            exit_lbl = exit_label_cache.get(exit_key) or app._t(f"exit_{exit_key}")
            tag_pref = exit_tag_prefix.get(exit_key)
            row_tag = f"{tag_pref}{parity}" if tag_pref else parity

            tree.insert(
                "",
                "end",
                values=(time_str, pat_str, loot_str, dur_str, exit_lbl),
                tags=(row_tag,),
            )
