# -*- coding: utf-8 -*-
"""
Lootingen - Zarif Bildirim (Toast) Bileşeni (ui/toast.py)

Sağ alt köşede kısa süre görünüp kaybolan, üst üste yığılabilen hafif bildirimler.
Karbon-grafit tema ile nötr yüzey üzerinde yalnızca ufak 7px durum noktası kullanır.
"""

from typing import Any, List, Optional

import customtkinter as ctk

from ui import theme

_KIND_COLORS = {
    "info": theme.TEXT_SECONDARY,
    "success": theme.SUCCESS,
    "warning": theme.WARNING,
    "error": theme.DANGER,
}


class ToastManager:
    """Kök pencereye `place()` ile yerleşen, otomatik kaybolan toast yığını."""

    MAX_VISIBLE = 3

    def __init__(self, root: Any, duration_ms: int = 2600, margin: int = 18) -> None:
        self.root = root
        self.duration_ms = int(duration_ms)
        self.margin = int(margin)
        self._toasts: List[ctk.CTkFrame] = []
        self.history: List[str] = []

    def show(self, message: str, kind: str = "info", duration_ms: Optional[int] = None) -> Optional[ctk.CTkFrame]:
        self.history.append(str(message))
        self.history = self.history[-50:]
        self._prune()
        while len(self._toasts) >= self.MAX_VISIBLE:
            self._dismiss(self._toasts[0])

        try:
            frame = ctk.CTkFrame(
                self.root,
                fg_color=theme.SURFACE_ELEVATED,
                corner_radius=theme.RADIUS_MD,
                border_width=1,
                border_color=theme.BORDER,
            )
            dot = ctk.CTkFrame(
                frame,
                width=7,
                height=7,
                corner_radius=4,
                fg_color=_KIND_COLORS.get(kind, theme.TEXT_SECONDARY),
            )
            dot.pack(side="left", padx=(14, 8), pady=12)
            ctk.CTkLabel(
                frame,
                text=str(message),
                font=theme.font(12, "bold"),
                text_color=theme.TEXT_PRIMARY,
                wraplength=320,
                justify="left",
            ).pack(side="left", padx=(0, 16), pady=10)
            frame.bind("<Button-1>", lambda _e, f=frame: self._dismiss(f))
        except Exception:
            return None

        self._toasts.append(frame)
        self._relayout()
        try:
            self.root.after(int(duration_ms or self.duration_ms), lambda f=frame: self._dismiss(f))
        except Exception:
            pass
        return frame

    def clear(self) -> None:
        for t in list(self._toasts):
            self._dismiss(t)

    # ------------------------------------------------------------------
    def _prune(self) -> None:
        alive: List[ctk.CTkFrame] = []
        for t in self._toasts:
            try:
                if t.winfo_exists():
                    alive.append(t)
            except Exception:
                pass
        self._toasts = alive

    def _dismiss(self, frame: ctk.CTkFrame) -> None:
        if frame in self._toasts:
            self._toasts.remove(frame)
        try:
            if frame.winfo_exists():
                frame.destroy()
        except Exception:
            pass
        self._relayout()

    def _relayout(self) -> None:
        self._prune()
        offset = self.margin
        for t in reversed(self._toasts):
            try:
                t.place(relx=1.0, rely=1.0, x=-self.margin, y=-offset, anchor="se")
                t.lift()
                t.update_idletasks()
                offset += max(40, t.winfo_reqheight()) + 8
            except Exception:
                pass
