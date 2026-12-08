# -*- coding: utf-8 -*-
"""
Lootingen — 16 ms Kare-Toplamalı (Frame-Coalesced) Kaydırma Motoru (ui/scroll.py)

CustomTkinter CTkScrollableFrame, ttk.Treeview ve CTkTextbox için olay başına
anında yview_scroll yerine gelen deltaları 16 ms (~60 FPS) kare aralığında
biriktirip `yview_moveto` ile tek seferde uygulayan akıcı kaydırma yönlendiricisi.
"""

import sys
import tkinter as tk
from tkinter import ttk
from typing import Any, Dict, Optional

import customtkinter as ctk

FRAME_INTERVAL_MS = 16


def compute_scroll_units(
    delta: int,
    platform: str = sys.platform,
    direction: Optional[int] = None,
) -> int:
    """Platforma uygun kontrollü ve yumuşak kaydırma birim sayısını döndürür."""
    if direction is not None:
        return int(direction) * 2
    if delta == 0:
        return 0
    if platform == "darwin":
        mag = 1 if abs(int(delta)) <= 2 else min(2, max(1, abs(int(delta)) // 3))
        return -mag if delta > 0 else mag
    raw = -int(round(delta / 120.0))
    if raw == 0:
        raw = -1 if delta > 0 else 1
    return max(-3, min(3, raw))


def unpack_touchpad_delta_y(raw_delta: int) -> int:
    """Tk 9.0+ macOS <TouchpadScroll> paketli 32-bit (dx<<16 | dy) delta değerinden işaretli dy eksenini çözer."""
    low = int(raw_delta) & 0xFFFF
    return low if low < 0x8000 else low - 0x10000


class ScrollRouter:
    """16 ms kare aralığında deltaları biriktirip yview_moveto ile uygulayan merkezi yönlendirici."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._pending_px: Dict[int, float] = {}
        self._targets: Dict[int, Any] = {}
        self._flush_after_id: Optional[str] = None

    def install(self) -> None:
        """Tüm kaydırılabilir bileşenler için tek merkezi tekerlek ve macOS TouchpadScroll yönlendiricisi kurar."""
        app = self.app
        self.cancel()
        for seq in ("<MouseWheel>", "<TouchpadScroll>", "<Button-4>", "<Button-5>"):
            try:
                app.unbind_all(seq)
            except Exception:
                pass

        app._scrollable_canvas_map = {}

        scroll_frames = [
            getattr(app, attr, None)
            for attr in (
                "analytics_scroll",
                "pattern_summary_scroll",
                "strategy_scroll",
                "system_scroll",
            )
        ]
        for sf in scroll_frames:
            if sf is None or not hasattr(sf, "_parent_canvas"):
                continue
            try:
                sf._mouse_wheel_all = lambda _e=None: None
            except Exception:
                pass
            canvas = sf._parent_canvas
            for part in (
                sf,
                canvas,
                getattr(sf, "_parent_frame", None),
                getattr(sf, "_scrollbar", None),
            ):
                if part is not None:
                    app._scrollable_canvas_map[part] = canvas

        tree = getattr(app, "battles_tree", None)
        if tree is not None:
            for part in (tree, getattr(app, "battles_tree_scrollbar", None)):
                if part is not None:
                    app._scrollable_canvas_map[part] = tree
            self.bind_direct_intercept(tree)

        for tb_attr in ("summary_textbox", "log_textbox"):
            tb = getattr(app, tb_attr, None)
            if tb is not None and hasattr(tb, "_textbox"):
                inner_text = tb._textbox
                for part in (
                    tb,
                    inner_text,
                    getattr(tb, "_y_scrollbar", None),
                    getattr(tb, "_x_scrollbar", None),
                ):
                    if part is not None:
                        app._scrollable_canvas_map[part] = inner_text
                self.bind_direct_intercept(inner_text)

        app.bind_all("<MouseWheel>", self.on_global_mousewheel)
        app.bind_all("<Button-4>", lambda e: self.on_global_mousewheel(e, direction=-1))
        app.bind_all("<Button-5>", lambda e: self.on_global_mousewheel(e, direction=1))
        try:
            app.bind_all("<TouchpadScroll>", self.on_global_touchpad_scroll)
        except tk.TclError:
            pass

    def bind_direct_intercept(self, widget: Any) -> None:
        """Widget düzeyinde (sınıf bağlamasından önce) kaydırma olaylarını merkezi yönlendiriciye alır."""
        try:
            widget.bind("<MouseWheel>", self.on_global_mousewheel)
            widget.bind("<Button-4>", lambda e: self.on_global_mousewheel(e, direction=-1))
            widget.bind("<Button-5>", lambda e: self.on_global_mousewheel(e, direction=1))
        except Exception:
            pass
        try:
            widget.bind("<TouchpadScroll>", self.on_global_touchpad_scroll)
        except tk.TclError:
            pass

    def cancel(self) -> None:
        """Bekleyen 16 ms zamanlayıcısını ve biriken kaydırma deltalarını temizler."""
        if self._flush_after_id is not None:
            try:
                self.app.after_cancel(self._flush_after_id)
            except Exception:
                pass
            self._flush_after_id = None
        self._pending_px.clear()
        self._targets.clear()

    def _schedule_flush(self) -> None:
        if self._flush_after_id is not None:
            return
        try:
            self._flush_after_id = self.app.after(FRAME_INTERVAL_MS, self.flush_pending)
        except Exception:
            self._flush_after_id = None

    @staticmethod
    def _canvas_content_height(canvas: Any, span: float) -> float:
        try:
            sr_raw = str(canvas.cget("scrollregion") or "").split()
            if len(sr_raw) == 4:
                h = float(sr_raw[3]) - float(sr_raw[1])
                if h > 1.0:
                    return h
        except Exception:
            pass
        try:
            bbox = canvas.bbox("all")
            if bbox:
                h = float(bbox[3] - bbox[1])
                if h > 1.0:
                    return h
        except Exception:
            pass
        try:
            vh = float(canvas.winfo_height())
            if vh > 1.0:
                return max(vh, vh / max(0.05, span))
        except Exception:
            pass
        return 800.0

    def flush_pending(self) -> None:
        """Biriken tüm kaydırma deltalarını 16 ms karede tek seferde hedeflere uygular."""
        self._flush_after_id = None
        for key in list(self._pending_px.keys()):
            scrollable = self._targets.get(key)
            pending = self._pending_px.get(key, 0.0)
            if scrollable is None or abs(pending) < 0.5:
                self._pending_px.pop(key, None)
                self._targets.pop(key, None)
                continue
            try:
                if hasattr(scrollable, "winfo_exists") and not scrollable.winfo_exists():
                    self._pending_px.pop(key, None)
                    self._targets.pop(key, None)
                    continue
            except Exception:
                self._pending_px.pop(key, None)
                self._targets.pop(key, None)
                continue

            try:
                if isinstance(scrollable, tk.Canvas) or (
                    not isinstance(scrollable, (ttk.Treeview, tk.Text))
                    and hasattr(scrollable, "yview_moveto")
                ):
                    lo, hi = scrollable.yview()
                    span = float(hi) - float(lo)
                    if span >= 0.999:
                        self._pending_px.pop(key, None)
                        continue
                    step_px = pending * 0.65 if abs(pending) > 6.0 else pending
                    content_h = self._canvas_content_height(scrollable, span)
                    delta_frac = step_px / max(1.0, content_h)
                    max_lo = max(0.0, 1.0 - span)
                    new_lo = max(0.0, min(max_lo, float(lo) + delta_frac))
                    scrollable.yview_moveto(new_lo)
                    if (new_lo <= 0.0 and step_px < 0.0) or (new_lo >= max_lo and step_px > 0.0):
                        self._pending_px.pop(key, None)
                    else:
                        rem = pending - step_px
                        if abs(rem) < 0.5:
                            self._pending_px.pop(key, None)
                        else:
                            self._pending_px[key] = rem
                else:
                    step_px = pending * 0.7 if abs(pending) > 24.0 else pending
                    lines = int(step_px / 18.0)
                    if lines == 0 and abs(pending) >= 18.0:
                        lines = 1 if pending > 0 else -1
                    if lines != 0:
                        scrollable.yview_scroll(lines, "units")
                        rem = pending - (lines * 18.0)
                    else:
                        rem = pending
                    if abs(rem) < 0.5:
                        self._pending_px.pop(key, None)
                    else:
                        self._pending_px[key] = rem
            except Exception:
                self._pending_px.pop(key, None)
                self._targets.pop(key, None)

        if any(abs(v) >= 0.5 for v in self._pending_px.values()):
            self._schedule_flush()

    def resolve_pointer_widget(self, event: Any) -> Optional[Any]:
        """Gerçek Tk olaylarında imleç altındaki en üst widget'ı çözer."""
        app = self.app
        target_widget = None
        if isinstance(event, tk.Event):
            try:
                px, py = app.winfo_pointerxy()
                if px >= 0 and py >= 0:
                    target_widget = app.winfo_containing(px, py)
            except Exception:
                target_widget = None

        if target_widget is None:
            xr = getattr(event, "x_root", None)
            yr = getattr(event, "y_root", None)
            if xr is not None and yr is not None and xr >= 0 and yr >= 0:
                try:
                    target_widget = app.winfo_containing(xr, yr)
                except Exception:
                    target_widget = None

        if target_widget is None:
            target_widget = getattr(event, "widget", None)
        return target_widget

    def find_scrollable_target(self, start_widget: Any, units: int = 0) -> Optional[Any]:
        """İmleç altındaki widget'tan yukarı çıkarak uygun kaydırılabilir hedefi bulur."""
        app = self.app
        w = start_widget
        seen_candidates = set()
        scrollable_map: Dict[Any, Any] = getattr(app, "_scrollable_canvas_map", {})

        while w is not None:
            try:
                if not w.winfo_ismapped():
                    w = getattr(w, "master", None)
                    continue
            except Exception:
                break

            candidate = scrollable_map.get(w)
            if candidate is None:
                if isinstance(w, ttk.Treeview):
                    candidate = w
                elif isinstance(w, ctk.CTkScrollableFrame) and hasattr(w, "_parent_canvas"):
                    candidate = w._parent_canvas
                elif isinstance(w, ctk.CTkTextbox) and hasattr(w, "_textbox"):
                    candidate = w._textbox
                elif isinstance(w, tk.Text):
                    candidate = w

            if candidate is not None and candidate not in seen_candidates:
                seen_candidates.add(candidate)
                try:
                    if isinstance(candidate, tk.Canvas):
                        lo, hi = candidate.yview()
                        if lo <= 0.0 and hi >= 1.0:
                            bbox = candidate.bbox("all")
                            if bbox and (bbox[3] - bbox[1]) > max(1, candidate.winfo_height()):
                                candidate.configure(scrollregion=bbox)
                                lo, hi = candidate.yview()
                    else:
                        lo, hi = candidate.yview()

                    overflows = (hi - lo) < 0.998
                    if overflows:
                        if units == 0:
                            return candidate
                        if units < 0 and lo > 0.001:
                            return candidate
                        if units > 0 and hi < 0.999:
                            return candidate
                        self._pending_px.pop(id(candidate), None)
                except Exception:
                    return candidate

            w = getattr(w, "master", None)
        return None

    def _enqueue_delta(self, scrollable: Any, delta_px: float) -> None:
        key = id(scrollable)
        self._targets[key] = scrollable
        prev = self._pending_px.get(key, 0.0)
        # Yön tersine döndüyse eski ataleti sıfırla ki trackpad yön değişimi anında yanıt versin
        if (prev > 0.0 and delta_px < 0.0) or (prev < 0.0 and delta_px > 0.0):
            prev = 0.0
        self._pending_px[key] = max(-1800.0, min(1800.0, prev + delta_px))
        self._schedule_flush()

    def on_global_mousewheel(
        self,
        event: Any,
        direction: Optional[int] = None,
        platform: Optional[str] = None,
    ) -> Optional[str]:
        """Merkezi <MouseWheel> / <Button-4> / <Button-5> olaylarını 16 ms tamponuna ekler."""
        plat = sys.platform if platform is None else platform
        raw_delta = int(getattr(event, "delta", 0) or 0)
        base_units = compute_scroll_units(raw_delta, platform=plat, direction=direction)
        if base_units == 0:
            return None

        target_widget = self.resolve_pointer_widget(event)
        scrollable = self.find_scrollable_target(target_widget, units=base_units)
        if scrollable is None:
            if isinstance(target_widget, (ttk.Treeview, tk.Text)):
                return "break"
            return None

        if plat == "darwin" and direction is None and raw_delta != 0:
            delta_px = -float(raw_delta) * 4.5
        else:
            delta_px = float(base_units) * 26.0

        self._enqueue_delta(scrollable, delta_px)
        return "break"

    def on_global_touchpad_scroll(self, event: Any) -> Optional[str]:
        """macOS Tk 9.0+ iki parmaklı touchpad <TouchpadScroll> deltalarını 16 ms karede biriktirir."""
        dy = unpack_touchpad_delta_y(int(getattr(event, "delta", 0) or 0))
        if dy == 0:
            return None

        direction_hint = -1 if dy > 0 else 1
        target_widget = self.resolve_pointer_widget(event)
        scrollable = self.find_scrollable_target(target_widget, units=direction_hint)
        if scrollable is None:
            if isinstance(target_widget, (ttk.Treeview, tk.Text)):
                return "break"
            return None

        self._enqueue_delta(scrollable, -float(dy) * 1.15)
        return "break"
