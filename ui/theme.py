# -*- coding: utf-8 -*-
"""
Lootingen - Pure Carbon / Graphite Design System (ui/theme.py)

Minimalist carbon-graphite dark theme tokens, typography helpers, and shared component factories.
Neutral white/graphite primary controls; semantic green/amber/red reserved strictly for small
status indicators and critical warning text.
"""

from typing import Any, Dict

import customtkinter as ctk

# ----------------------------------------------------------------------------
# SURFACE & BORDER TOKENS (Carbon / Graphite)
# ----------------------------------------------------------------------------
BG = "#0C0C0D"
SURFACE = "#141416"
SURFACE_ELEVATED = "#1B1B1E"
SURFACE_HOVER = "#232327"
SURFACE_SUNKEN = "#101012"
BORDER = "#27272A"
BORDER_SUBTLE = "#1E1E21"

# ----------------------------------------------------------------------------
# ACCENT, BUTTON & SWITCH TOKENS
# ----------------------------------------------------------------------------
ACCENT = "#F4F4F5"
ACCENT_HOVER = "#E4E4E7"
ACCENT_SOFT = "#1F1F23"

BTN_SECONDARY = "#1F1F23"
BTN_SECONDARY_HOVER = "#232327"
BTN_SECONDARY_BORDER = "#2E2E32"

SWITCH_ACTIVE = "#E4E4E7"
SWITCH_OFF = "#27272A"
SWITCH_BUTTON = "#F4F4F5"
SWITCH_BUTTON_HOVER = "#FFFFFF"

# Semantic colors (ONLY for small status dots and critical warning text)
SUCCESS = "#22C55E"
WARNING = "#EAB308"
DANGER = "#EF4444"
DANGER_SOFT = "#1C1416"
DANGER_HOVER = "#28191C"
DANGER_BORDER = "#3F2227"
DANGER_TEXT = "#F87171"
INFO = "#A1A1AA"

# Chart helpers (muted graphite tones)
CHART_GRID = "#1F1F23"
CHART_FILL = "#1C1C20"
CHART_LINE = "#D4D4D8"

# Data series colors (muted, eye-friendly)
DATA_GOLD = "#D4A853"
DATA_ELIXIR = "#C084A8"
DATA_DARK = "#9A8CC4"

# ----------------------------------------------------------------------------
# TEXT TOKENS
# ----------------------------------------------------------------------------
TEXT_PRIMARY = "#F4F4F5"
TEXT_SECONDARY = "#A1A1AA"
TEXT_MUTED = "#71717A"
TEXT_ON_ACCENT = "#09090B"

# Log categories
LOG_INFO = "#A1A1AA"
LOG_PATTERN = "#D4D4D8"
LOG_WALL = "#D4A853"
LOG_SUCCESS = "#4ADE80"
LOG_WARNING = "#F87171"

# ----------------------------------------------------------------------------
# DIMENSIONS & TYPOGRAPHY
# ----------------------------------------------------------------------------
RADIUS_LG = 10
RADIUS_MD = 8
RADIUS_SM = 6
SIDEBAR_WIDTH = 224
PAGE_PAD = 20

MONO_FAMILY = "Menlo"

TOKENS: Dict[str, str] = {
    "bg": BG,
    "surface": SURFACE,
    "surface_elevated": SURFACE_ELEVATED,
    "surface_hover": SURFACE_HOVER,
    "surface_sunken": SURFACE_SUNKEN,
    "border": BORDER,
    "border_subtle": BORDER_SUBTLE,
    "accent": ACCENT,
    "accent_hover": ACCENT_HOVER,
    "accent_soft": ACCENT_SOFT,
    "btn_secondary": BTN_SECONDARY,
    "btn_secondary_border": BTN_SECONDARY_BORDER,
    "switch_active": SWITCH_ACTIVE,
    "switch_off": SWITCH_OFF,
    "success": SUCCESS,
    "warning": WARNING,
    "danger": DANGER,
    "text_primary": TEXT_PRIMARY,
    "text_secondary": TEXT_SECONDARY,
    "text_muted": TEXT_MUTED,
    "text_on_accent": TEXT_ON_ACCENT,
}


def apply_appearance() -> None:
    """Lock CustomTkinter appearance to dark mode."""
    ctk.set_appearance_mode("dark")


def font(size: int = 13, weight: str = "normal", mono: bool = False) -> ctk.CTkFont:
    """Consistent typography: system sans-serif or Menlo monospace."""
    if mono:
        return ctk.CTkFont(family=MONO_FAMILY, size=size, weight=weight)
    return ctk.CTkFont(size=size, weight=weight)


def card(parent: Any, **kwargs: Any) -> ctk.CTkFrame:
    """Standard 1px subtle-bordered surface card."""
    opts: Dict[str, Any] = dict(
        fg_color=SURFACE,
        corner_radius=RADIUS_LG,
        border_width=1,
        border_color=BORDER,
    )
    opts.update(kwargs)
    return ctk.CTkFrame(parent, **opts)


def section_label(parent: Any, text: str, **kwargs: Any) -> ctk.CTkLabel:
    """Quiet small section label for card headers."""
    opts: Dict[str, Any] = dict(text=text, font=font(11, "bold"), text_color=TEXT_MUTED)
    opts.update(kwargs)
    return ctk.CTkLabel(parent, **opts)


def primary_button(parent: Any, text: str, command: Any = None, **kwargs: Any) -> ctk.CTkButton:
    """Off-white primary button with dark text on carbon surface."""
    opts: Dict[str, Any] = dict(
        text=text,
        command=command,
        height=34,
        corner_radius=RADIUS_MD,
        fg_color=ACCENT,
        hover_color=ACCENT_HOVER,
        text_color=TEXT_ON_ACCENT,
        font=font(13, "bold"),
    )
    opts.update(kwargs)
    return ctk.CTkButton(parent, **opts)


def ghost_button(parent: Any, text: str, command: Any = None, **kwargs: Any) -> ctk.CTkButton:
    """Calm dark-gray secondary button with subtle 1px border."""
    opts: Dict[str, Any] = dict(
        text=text,
        command=command,
        height=32,
        corner_radius=RADIUS_MD,
        fg_color=BTN_SECONDARY,
        hover_color=SURFACE_HOVER,
        border_width=1,
        border_color=BTN_SECONDARY_BORDER,
        text_color=TEXT_PRIMARY,
        font=font(12, "bold"),
    )
    opts.update(kwargs)
    return ctk.CTkButton(parent, **opts)
