# -*- coding: utf-8 -*-
"""
Lootingen - Sol Kenar Çubuğu & Kalıcı Kontrol Kabuğu (ui/sidebar.py)

Minimalist karbon-grafit kenar çubuğu: üstte marka + sürüm etiketi, ortada 4 sayfalık
navigasyon (yumuşak aktif vurgu), altta bağlantı durumu, bot durumu ve Başlat / Duraklat / Durdur.
"""

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import customtkinter as ctk

from ui import theme

NAV_ITEMS: Tuple[Tuple[str, str], ...] = (
    ("dashboard", "nav_dashboard"),
    ("analytics", "nav_analytics"),
    ("strategy", "nav_strategy"),
    ("system", "nav_system"),
)


class Sidebar(ctk.CTkFrame):
    """Sol kenar çubuğu: navigasyon + kalıcı bağlantı/kontrol alanı."""

    def __init__(
        self,
        master: Any,
        *,
        translate: Callable[..., str],
        version_label: str,
        on_navigate: Callable[[str], None],
        on_start: Callable[[], None],
        on_pause: Callable[[], None],
        on_stop: Callable[[], None],
        nav_items: Sequence[Tuple[str, str]] = NAV_ITEMS,
    ) -> None:
        super().__init__(
            master,
            width=theme.SIDEBAR_WIDTH,
            fg_color=theme.SURFACE,
            corner_radius=0,
            border_width=0,
        )
        self._t = translate
        self._on_navigate = on_navigate
        self._nav_items: Tuple[Tuple[str, str], ...] = tuple(nav_items)
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1) Marka + Sade Sürüm Etiketi
        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.grid(row=0, column=0, padx=18, pady=(22, 18), sticky="ew")
        ctk.CTkLabel(
            brand,
            text="LOOTINGEN",
            font=theme.font(16, "bold"),
            text_color=theme.TEXT_PRIMARY,
        ).pack(side="left")
        self.lbl_version = ctk.CTkLabel(
            brand,
            text=version_label,
            font=theme.font(10, "bold", mono=True),
            text_color=theme.TEXT_MUTED,
            fg_color=theme.SURFACE_ELEVATED,
            corner_radius=theme.RADIUS_SM,
            padx=6,
            pady=1,
        )
        self.lbl_version.pack(side="left", padx=(8, 0))

        # 2) Sadeleştirilmiş Navigasyon (mavi çizgi yok; aktif sekme #1F1F23 + #F4F4F5)
        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.grid(row=1, column=0, padx=12, sticky="new")
        nav.grid_columnconfigure(0, weight=1)
        self.lbl_nav_title = theme.section_label(nav, self._t("sidebar_nav_title"))
        self.lbl_nav_title.grid(row=0, column=0, padx=8, pady=(0, 6), sticky="w")

        self._nav_buttons: Dict[str, ctk.CTkButton] = {}
        for idx, (key, tr_key) in enumerate(self._nav_items, start=1):
            btn = ctk.CTkButton(
                nav,
                text=self._t(tr_key),
                anchor="w",
                height=34,
                corner_radius=theme.RADIUS_MD,
                fg_color="transparent",
                hover_color=theme.SURFACE_ELEVATED,
                text_color=theme.TEXT_SECONDARY,
                font=theme.font(13, "bold"),
                command=lambda k=key: self._on_navigate(k),
            )
            btn.grid(row=idx, column=0, pady=2, sticky="ew")
            self._nav_buttons[key] = btn

        # 3) Kalıcı Kontrol Alanı (Bağlantı + Durum + Butonlar)
        dock = ctk.CTkFrame(
            self,
            fg_color=theme.SURFACE_SUNKEN,
            corner_radius=theme.RADIUS_LG,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        dock.grid(row=3, column=0, padx=12, pady=(10, 14), sticky="ew")
        dock.grid_columnconfigure(0, weight=1)

        self.lbl_conn_title = theme.section_label(dock, self._t("sidebar_connection"))
        self.lbl_conn_title.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="w")

        self.adb_badge = ctk.CTkLabel(
            dock,
            text=self._t("adb_checking"),
            font=theme.font(11, "bold"),
            text_color=theme.WARNING,
            anchor="w",
        )
        self.adb_badge.grid(row=1, column=0, padx=12, sticky="ew")
        self.capture_badge = ctk.CTkLabel(
            dock,
            text="",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.capture_badge.grid(row=2, column=0, padx=12, sticky="ew")

        ctk.CTkFrame(dock, height=1, fg_color=theme.BORDER_SUBTLE).grid(
            row=3, column=0, padx=12, pady=8, sticky="ew"
        )
        self.lbl_status_title = theme.section_label(dock, self._t("sidebar_status"))
        self.lbl_status_title.grid(row=4, column=0, padx=12, pady=(0, 2), sticky="w")

        self.lbl_status = ctk.CTkLabel(
            dock,
            text="",
            font=theme.font(12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=theme.SIDEBAR_WIDTH - 52,
        )
        self.lbl_status.grid(row=5, column=0, padx=12, pady=(0, 10), sticky="ew")

        self.btn_start = theme.primary_button(dock, self._t("btn_start"), on_start, height=34)
        self.btn_start.grid(row=6, column=0, padx=12, pady=(0, 6), sticky="ew")

        pair = ctk.CTkFrame(dock, fg_color="transparent")
        pair.grid(row=7, column=0, padx=12, pady=(0, 12), sticky="ew")
        pair.grid_columnconfigure((0, 1), weight=1, uniform="ctl")
        self.btn_pause = theme.ghost_button(
            pair,
            self._t("btn_pause"),
            on_pause,
            state="disabled",
            text_color=theme.TEXT_SECONDARY,
        )
        self.btn_pause.grid(row=0, column=0, padx=(0, 3), sticky="ew")
        self.btn_stop = theme.ghost_button(
            pair,
            self._t("btn_stop"),
            on_stop,
            state="disabled",
            text_color=theme.TEXT_SECONDARY,
        )
        self.btn_stop.grid(row=0, column=1, padx=(3, 0), sticky="ew")

        # İnce sağ ayırıcı çizgi
        ctk.CTkFrame(self, width=1, fg_color=theme.BORDER, corner_radius=0).place(
            relx=1.0, rely=0.0, relheight=1.0, anchor="ne"
        )

    @property
    def nav_buttons(self) -> Dict[str, ctk.CTkButton]:
        return self._nav_buttons

    def set_active(self, page_key: str) -> None:
        for key, btn in self._nav_buttons.items():
            active = key == page_key
            btn.configure(
                fg_color=theme.ACCENT_SOFT if active else "transparent",
                text_color=theme.TEXT_PRIMARY if active else theme.TEXT_SECONDARY,
            )

    def set_status(self, text: str, color: Optional[str] = None) -> None:
        self.lbl_status.configure(text=f"●  {text}", text_color=color or theme.TEXT_PRIMARY)

    def update_texts(self, translate: Optional[Callable[..., str]] = None) -> None:
        """Sidebar içindeki tüm statik metinleri widget yok etmeden yerinde günceller."""
        if translate is not None:
            self._t = translate
        self.lbl_nav_title.configure(text=self._t("sidebar_nav_title"))
        self.lbl_conn_title.configure(text=self._t("sidebar_connection"))
        self.lbl_status_title.configure(text=self._t("sidebar_status"))
        for key, tr_key in self._nav_items:
            if key in self._nav_buttons:
                self._nav_buttons[key].configure(text=self._t(tr_key))
        self.btn_start.configure(text=self._t("btn_start"))
        self.btn_stop.configure(text=self._t("btn_stop"))
