# -*- coding: utf-8 -*-
"""
Lootingen — Paylaşılan Sayfa Bileşeni Fabrikaları (ui/pages/_common.py)

Tüm sayfa kontrolcüleri (`DashboardPage`, `AnalyticsPage`, `StrategyPage`, `SystemPage`)
tarafından ortak kullanılan sayfa başlığı, kart, etiketli giriş ve anahtar kutusu üreticileri.
"""

from typing import Any, Optional, Tuple

import customtkinter as ctk

from ui import theme


def build_page_header(
    app: Any,
    page: ctk.CTkFrame,
    title_key: str,
    subtitle_key: str,
) -> ctk.CTkFrame:
    """Tüm sayfalarda sola yaslı, kırpılmayan başlık + otomatik sarmalı açıklama satırı."""
    hdr = ctk.CTkFrame(page, fg_color="transparent")
    hdr.grid(row=0, column=0, pady=(0, 12), sticky="ew")
    hdr.grid_columnconfigure(0, weight=1)

    title_lbl = app._bind_i18n(
        ctk.CTkLabel(
            hdr,
            text=app._t(title_key),
            font=theme.font(21, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
        ),
        title_key,
    )
    title_lbl.grid(row=0, column=0, sticky="ew")

    sub_lbl = app._bind_i18n(
        ctk.CTkLabel(
            hdr,
            text=app._t(subtitle_key),
            font=theme.font(12),
            text_color=theme.TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=760,
        ),
        subtitle_key,
    )
    sub_lbl.grid(row=1, column=0, pady=(2, 0), padx=(0, 12), sticky="ew")

    def _sync_wrap(event: Any) -> None:
        w = int(getattr(event, "width", 0))
        if w > 180:
            sub_lbl.configure(wraplength=max(260, w - 160))

    hdr.bind("<Configure>", _sync_wrap)
    hdr._title_label = title_lbl  # type: ignore[attr-defined]
    hdr._subtitle_label = sub_lbl  # type: ignore[attr-defined]
    return hdr


def make_settings_card(
    app: Any,
    parent: ctk.CTkFrame,
    row: int,
    col: int,
    title_key: str,
    padx: Tuple[int, int],
    columnspan: int = 1,
) -> ctk.CTkFrame:
    """Standart başlık etiketli ayar/sistem kartı oluşturur."""
    card = theme.card(parent)
    card.grid(row=row, column=col, columnspan=columnspan, padx=padx, pady=(0, 12), sticky="nsew")
    card.grid_columnconfigure(0, weight=1)
    app._bind_i18n(
        theme.section_label(card, app._t(title_key)),
        title_key,
    ).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 8), sticky="w")
    return card


def add_labeled_entry(
    app: Any,
    parent: ctk.CTkFrame,
    label_key: str,
    label_color: str,
    row: int,
    col: int = 0,
    padx: Tuple[int, int] = (16, 16),
    suffix_text: str = "",
) -> ctk.CTkEntry:
    """Etiketli, tek satır monospace giriş kutusu (isteğe bağlı birim etiketiyle) oluşturur."""
    box = ctk.CTkFrame(parent, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD)
    box.grid(row=row, column=col, padx=padx, pady=(0, 8), sticky="ew")
    box.grid_columnconfigure(0, weight=1)
    app._bind_i18n(
        ctk.CTkLabel(
            box,
            text=app._t(label_key),
            font=theme.font(11, "bold"),
            text_color=label_color,
        ),
        label_key,
    ).grid(row=0, column=0, columnspan=2, padx=12, pady=(8, 4), sticky="w")
    entry = ctk.CTkEntry(
        box,
        height=32,
        corner_radius=7,
        fg_color=theme.SURFACE_SUNKEN,
        border_color=theme.BORDER,
        text_color=theme.TEXT_PRIMARY,
        font=theme.font(13, "bold", mono=True),
    )
    entry.grid(row=1, column=0, padx=(12, 6 if suffix_text else 12), pady=(0, 9), sticky="ew")
    if suffix_text:
        ctk.CTkLabel(
            box,
            text=suffix_text,
            font=theme.font(12, "bold", mono=True),
            text_color=theme.TEXT_MUTED,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=theme.RADIUS_SM,
            padx=9,
            pady=4,
        ).grid(row=1, column=1, padx=(0, 12), pady=(0, 9), sticky="e")
    return entry


def add_switch_box(
    app: Any,
    parent: ctk.CTkFrame,
    row: int,
    title_key: str,
    desc_key: str,
    variable: ctk.BooleanVar,
    color: Optional[str] = None,
    command: Any = None,
    padx: Tuple[int, int] = (16, 16),
    pady_bottom: int = 8,
) -> None:
    """Nötr karbon-grafit CTkSwitch kutusu oluşturur ve i18n kayıtlarına bağlar."""
    del color  # Tüm switch'ler tek tip nötr SWITCH_ACTIVE / SWITCH_OFF kullanır
    box = ctk.CTkFrame(parent, fg_color=theme.SURFACE_ELEVATED, corner_radius=theme.RADIUS_MD)
    box.grid(row=row, column=0, padx=padx, pady=(0, pady_bottom), sticky="ew")
    app._bind_i18n(
        ctk.CTkSwitch(
            box,
            text=app._t(title_key),
            variable=variable,
            fg_color=theme.SWITCH_OFF,
            progress_color=theme.SWITCH_ACTIVE,
            button_color=theme.SWITCH_BUTTON,
            button_hover_color=theme.SWITCH_BUTTON_HOVER,
            text_color=theme.TEXT_PRIMARY,
            font=theme.font(12, "bold"),
            command=command,
        ),
        title_key,
    ).pack(anchor="w", padx=12, pady=(9, 2))
    app._bind_i18n(
        ctk.CTkLabel(
            box,
            text=app._t(desc_key),
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            wraplength=390,
            anchor="w",
            justify="left",
        ),
        desc_key,
    ).pack(anchor="w", padx=12, pady=(0, 9))
