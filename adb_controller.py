#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 - Hibrit Headless scrcpy / ADB Ekran Yakalama, Kamera Uzaklaştırma
ve Düşük Gecikmeli Dokunma Katmanı (adb_controller.py)
- `use_scrcpy=True` iken cihaz ekranını pencere açmadan (headless) `scrcpy` H.264 akışı
  üzerinden doğrudan RAM'e (RGB NumPy dizisi) alır ve `capture_screen()` çağrılarına
  anlık (<50 ms, tipik <2 ms) son kareyi döndürür.
- Dokunma/kaydırma/geri komutlarını mümkün olduğunda `scrcpy` kontrol soketi üzerinden
  milisaniyelik gecikmeyle iletir; `scrcpy` başlatılamazsa veya bağlantı koparsa
  otomatik olarak standart ADB `screencap` / `input` moduna güvenli geri düşer (fallback).
- `zoom_out()` ile saldırı öncesinde iki parmakla içe çekme (multi-touch pinch-zoom)
  hareketini Android InputManager üzerinden çalıştırır.
"""

import base64
import collections
import io
import os
import random
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Set, Tuple

import cv2
import numpy as np
from PIL import Image

from config import (
    BUTTON_COORDS,
    CALIBRATION_DIR,
    COC_PACKAGE_NAME,
    DEBUG_LIVE_DIR,
    FAST_DEPLOY_HOLD_MS,
    FAST_DEPLOY_INTER_TAP_MS,
    FAST_DEPLOY_SLOT_PAUSE_MS,
    POST_ZOOM_PAN_TO_TOP_SWIPE,
    SCRCPY_BIT_RATE,
    SCRCPY_MAX_FPS,
    SCRCPY_RECONNECT_COOLDOWN_SEC,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    WATCHDOG_STALE_FRAME_TIMEOUT_SEC,
    ZOOM_OUT_MAX_ATTEMPTS,
    ConfigManager,
    config,
)
from runtime_paths import find_bundled_binary
from scrcpy_client import ScrcpyClient, ScrcpyConfig

# Android app_process üzerinden kesintisiz 2 parmaklı Pinch-In (--pinch), yüksek hızlı
# tek-JVM seri dokunma (--taps) ve eşzamanlı çoklu dokunma (--mt-taps) MotionEvent
# enjekte eden derlenmiş 4.3 KB DEX yardımcı paketi (PinchZoom v3 -> classes.dex)
_PINCH_DEX_B64 = (
    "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"
)


class ADBController:
    """Android Debug Bridge (ADB) ekran yakalama, uzaklaştırma ve insanlaştırılmış dokunma yöneticisi."""

    COMMON_ADB_PATHS = [
        "adb",
        os.path.expanduser("~/Library/Android/sdk/platform-tools/adb"),
        "/opt/homebrew/bin/adb",
        "/usr/local/bin/adb",
    ]
    REMOTE_PINCH_JAR = "/data/local/tmp/lootingen_pinch.jar"
    # HUD/butonlardan uzak güvenli pinch-in alanı (x_min, y_min, x_max, y_max)
    PINCH_SAFE_BOUNDS: Tuple[int, int, int, int] = (520, 180, 1880, 820)
    # 1. deneme: dıştan merkeze (1200, 500) simetrik ana çapraz pinch-in
    PINCH_IN_PRIMARY_VECTORS: Tuple[int, int, int, int, int, int, int, int] = (
        600, 230, 1095, 455,
        1800, 770, 1305, 545,
    )
    # 2. deneme (tekrar): ters güvenli çapraz pinch-in
    PINCH_IN_RETRY_VECTORS: Tuple[int, int, int, int, int, int, int, int] = (
        580, 760, 1090, 540,
        1820, 240, 1310, 460,
    )

    def __init__(
        self,
        cfg: ConfigManager = config,
        log_callback: Optional[Callable[[str], None]] = None,
        simulation_mode: bool = False,
    ) -> None:
        self.cfg = cfg
        self.log_callback = log_callback
        self.adb_bin: str = self._locate_adb_binary()
        self.device_serial: str = str(self.cfg.get("adb_serial", "")).strip()
        self.connected: bool = False
        self._pinch_jar_pushed: bool = False
        self._prefer_exec_out: bool = True
        self._debug_seq: int = 0
        self._last_frame: Optional[np.ndarray] = None
        self.last_zoom_info: Dict[str, Any] = {}

        # Simülasyon modu (Cihaz bağlı değilken ./screenshots/calibration/ üzerinden test)
        self.simulation_mode: bool = simulation_mode
        self._sim_images: List[Path] = self._load_simulation_images()
        self._sim_index: int = 0

        # Headless scrcpy video + kontrol motoru ve gecikme metrikleri
        self._scrcpy_lock = threading.RLock()
        self._scrcpy: Optional[ScrcpyClient] = None
        self._scrcpy_was_running: bool = False
        self._scrcpy_fallback_reason: str = ""
        self._scrcpy_next_retry_at: float = 0.0
        self._capture_engine: str = (
            "simulation"
            if simulation_mode
            else ("scrcpy" if self.cfg.get_use_scrcpy() else "adb")
        )
        self._capture_latencies_ms: Deque[float] = collections.deque(maxlen=30)
        self._last_capture_ms: float = 0.0

    def get_last_frame(self) -> Optional[np.ndarray]:
        """Son yakalanan ekran görüntüsünü (varsa) ekstra ADB çağrısı yapmadan döndürür."""
        with self._scrcpy_lock:
            client = self._scrcpy
        if client is not None and client.is_running:
            cached = client.get_latest_frame(timeout_sec=0.0, copy=True)
            if cached is not None:
                self._last_frame = cached
                return cached
        return self._last_frame

    # ========================================================================
    # HEADLESS SCRCPY YAŞAM DÖNGÜSÜ, FALLBACK VE GECİKME METRİKLERİ
    # ========================================================================
    def _record_capture_latency(self, engine: str, elapsed_ms: float) -> None:
        with self._scrcpy_lock:
            if engine != self._capture_engine:
                self._capture_engine = engine
                self._capture_latencies_ms.clear()
            self._last_capture_ms = round(max(0.0, float(elapsed_ms)), 2)
            self._capture_latencies_ms.append(self._last_capture_ms)

    def _on_scrcpy_disconnected(self, reason: str) -> None:
        """Arka plan scrcpy akışı koptuğunda güvenli ADB fallback durumuna geçirir."""
        with self._scrcpy_lock:
            dead = self._scrcpy
            self._scrcpy = None
            self._scrcpy_fallback_reason = reason or "bağlantı koptu"
            self._scrcpy_next_retry_at = time.monotonic() + SCRCPY_RECONNECT_COOLDOWN_SEC
            if not self.simulation_mode and self.cfg.get_use_scrcpy():
                if self._capture_engine != "adb_fallback":
                    self._capture_engine = "adb_fallback"
                    self._capture_latencies_ms.clear()
        if dead is not None:
            threading.Thread(target=dead.stop, name="scrcpy-cleanup", daemon=True).start()
        self._log(
            f"[scrcpy -> ADB Fallback] Bağlantı kesildi ({reason}); "
            f"standart ADB screencap/input moduna otomatik geçildi."
        )

    def start_scrcpy(self, force: bool = False) -> Tuple[bool, str]:
        """
        Headless `scrcpy` video/kontrol istemcisini başlatır.
        Başlatılamazsa veya cihaz desteklemezse hata fırlatmadan ADB Fallback durumuna geçer.
        """
        if self.simulation_mode:
            self.stop_scrcpy()
            with self._scrcpy_lock:
                self._capture_engine = "simulation"
            return False, "Simülasyon modunda scrcpy devre dışı"

        if not self.cfg.get_use_scrcpy():
            self.stop_scrcpy()
            with self._scrcpy_lock:
                self._capture_engine = "adb"
                self._scrcpy_fallback_reason = ""
            return False, "Ayarlarda scrcpy kapalı (use_scrcpy=false)"

        with self._scrcpy_lock:
            if self._scrcpy is not None and self._scrcpy.is_running:
                self._capture_engine = "scrcpy"
                return True, "scrcpy zaten aktif"
            if not force and time.monotonic() < self._scrcpy_next_retry_at:
                return False, self._scrcpy_fallback_reason or "scrcpy yeniden deneme beklemede"

        if not self.device_serial:
            ok_conn, _, st_txt = self.check_connection()
            if not ok_conn or not self.device_serial:
                with self._scrcpy_lock:
                    self._scrcpy_fallback_reason = st_txt
                    self._scrcpy_next_retry_at = time.monotonic() + SCRCPY_RECONNECT_COOLDOWN_SEC
                    self._capture_engine = "adb_fallback"
                return False, st_txt

        scfg = ScrcpyConfig(
            max_fps=SCRCPY_MAX_FPS,
            bit_rate=SCRCPY_BIT_RATE,
            max_size=0,
            control=True,
        )
        client = ScrcpyClient(
            adb_bin=self.adb_bin,
            device_serial=self.device_serial,
            scrcpy_cfg=scfg,
            log_callback=self._log,
            on_disconnect=self._on_scrcpy_disconnected,
        )
        ok, msg = client.start()
        if ok:
            with self._scrcpy_lock:
                old = self._scrcpy
                self._scrcpy = client
                self._scrcpy_was_running = True
                self._scrcpy_fallback_reason = ""
                self._scrcpy_next_retry_at = 0.0
                if self._capture_engine != "scrcpy":
                    self._capture_engine = "scrcpy"
                    self._capture_latencies_ms.clear()
            if old is not None:
                old.stop()
            self._log(f"[scrcpy] Headless yakalama etkin: {msg}")
            return True, msg

        client.stop()
        with self._scrcpy_lock:
            self._scrcpy = None
            self._scrcpy_fallback_reason = msg
            self._scrcpy_next_retry_at = time.monotonic() + SCRCPY_RECONNECT_COOLDOWN_SEC
            if self._capture_engine != "adb_fallback":
                self._capture_engine = "adb_fallback"
                self._capture_latencies_ms.clear()
        self._log(
            f"[scrcpy -> ADB Fallback] Headless scrcpy başlatılamadı ({msg}); "
            f"standart ADB screencap/input moduna geri düşüldü."
        )
        return False, msg

    def stop_scrcpy(self) -> None:
        """Arka plandaki scrcpy sunucu/istemci süreçlerini ve port yönlendirmesini temizce sonlandırır."""
        with self._scrcpy_lock:
            client = self._scrcpy
            self._scrcpy = None
            self._scrcpy_was_running = False
            self._scrcpy_next_retry_at = 0.0
            if self.simulation_mode:
                self._capture_engine = "simulation"
            elif not self.cfg.get_use_scrcpy():
                self._capture_engine = "adb"
                self._scrcpy_fallback_reason = ""
        if client is not None:
            client.stop()
            self._log("[scrcpy] Headless akış ve arka plan sunucu süreçleri temizce sonlandırıldı.")

    def close(self) -> None:
        """Kontrolcünün tüm arka plan kaynaklarını (scrcpy dahil) temizce kapatır."""
        self.stop_scrcpy()

    def is_device_online(self) -> bool:
        """ADB üzerinde aktif (`device` durumunda) hedef cihazın hâlâ bağlı olup olmadığını kontrol eder."""
        if self.simulation_mode:
            return True
        devices = self.list_devices()
        if not devices:
            self.connected = False
            return False
        if self.device_serial and self.device_serial in devices:
            self.connected = True
            return True
        self.device_serial = devices[0]
        self.connected = True
        return True

    def collapse_statusbar(self) -> bool:
        """
        USB kablosu takıldığında veya şarj/dosya aktarımı uyarısı çıktığında Android
        bildirim panelini / üst başlık bildirimini `cmd statusbar collapse` ile temizler.
        """
        if self.simulation_mode:
            return True
        rc, _, _, timed_out = self._run_adb_safe(
            ["shell", "cmd", "statusbar", "collapse"],
            timeout_sec=3.5,
            binary_output=False,
            label="collapse_statusbar",
        )
        if not timed_out and rc == 0:
            return True
        # Eski Android ROM'lar için güvenli yedek komut
        rc2, _, _, timed_out2 = self._run_adb_safe(
            ["shell", "service", "call", "statusbar", "2"],
            timeout_sec=3.5,
            binary_output=False,
            label="collapse_statusbar_fallback",
        )
        return (not timed_out2) and rc2 == 0

    def restart_scrcpy_clean(self) -> Tuple[bool, str]:
        """Eski scrcpy süreç/soketlerini tamamen temizleyip taze bir scrcpy akışı başlatır."""
        self.stop_scrcpy()
        if self.simulation_mode or not self.cfg.get_use_scrcpy():
            return False, "scrcpy devre dışı"
        with self._scrcpy_lock:
            self._scrcpy_next_retry_at = 0.0
            self._scrcpy_fallback_reason = ""
        return self.start_scrcpy(force=True)

    def check_connection_health(
        self,
        max_stale_sec: float = WATCHDOG_STALE_FRAME_TIMEOUT_SEC,
    ) -> Tuple[bool, str]:
        """
        Aktif USB/scrcpy bağlantı sağlığını denetler:
        - `scrcpy` etkinse ve akış durduysa veya `max_stale_sec` (6–8 sn) boyunca taze kare
          veremediyse cihazın çevrimiçi olup olmadığını doğrulayıp kopma/donma sebebini döndürür.
        - `scrcpy` kapalıysa ADB bağlantısı düşmüşse kopma bildirir.
        """
        if self.simulation_mode:
            return True, "simulation"

        if self.cfg.get_use_scrcpy():
            with self._scrcpy_lock:
                client = self._scrcpy
                was_running = self._scrcpy_was_running
            if client is not None:
                if not client.is_running:
                    if not self.is_device_online():
                        return False, "usb_disconnected"
                    return False, "scrcpy_stopped"
                if client.is_stream_stale(max_stale_sec):
                    if not self.is_device_online():
                        return False, "usb_disconnected"
                    return False, f"scrcpy_stale_{client.seconds_since_last_frame():.1f}s"
                return True, "scrcpy_ok"
            if was_running:
                if not self.is_device_online():
                    return False, "usb_disconnected"
                return False, "scrcpy_disconnected"
            if not self.connected and not self.is_device_online():
                return False, "usb_disconnected"
            return True, "adb_fallback_ok"

        if not self.connected:
            if not self.is_device_online():
                return False, "usb_disconnected"
        return True, "adb_ok"

    def _get_active_scrcpy(self, allow_start: bool = False) -> Optional[ScrcpyClient]:
        """Aktif ve sağlıklı `ScrcpyClient` örneğini döndürür; gerekirse kontrollü başlatır."""
        if self.simulation_mode or not self.cfg.get_use_scrcpy():
            with self._scrcpy_lock:
                has_stale = self._scrcpy is not None
            if has_stale:
                self.stop_scrcpy()
            return None

        with self._scrcpy_lock:
            client = self._scrcpy
            if client is not None and client.is_running:
                return client
            can_retry = allow_start and (time.monotonic() >= self._scrcpy_next_retry_at)

        if can_retry:
            ok, _ = self.start_scrcpy(force=False)
            if ok:
                with self._scrcpy_lock:
                    return self._scrcpy
        return None

    def get_capture_metrics(self) -> Dict[str, Any]:
        """Aktif yakalama motoru (`scrcpy` | `adb_fallback` | `adb` | `simulation`) ve ortalama ms bilgisini döndürür."""
        with self._scrcpy_lock:
            client = self._scrcpy
            active = client is not None and client.is_running
            ctrl_active = active and client.has_control if client is not None else False
            scrcpy_fps = client.stream_fps if (active and client is not None) else 0.0
            use_scrcpy = self.cfg.get_use_scrcpy()

            if self.simulation_mode:
                engine = "simulation"
            elif active:
                engine = "scrcpy"
            elif use_scrcpy and self._scrcpy_fallback_reason:
                engine = "adb_fallback"
            elif use_scrcpy:
                engine = "scrcpy_idle"
            else:
                engine = "adb"

            samples = list(self._capture_latencies_ms)
            avg_ms = round(sum(samples) / len(samples), 1) if samples else 0.0
            last_ms = round(self._last_capture_ms, 1)
            fallback_reason = self._scrcpy_fallback_reason

        label_map = {
            "scrcpy": "scrcpy",
            "scrcpy_idle": "scrcpy (Hazır)",
            "adb_fallback": "ADB Fallback",
            "adb": "ADB",
            "simulation": "Simülasyon",
        }
        return {
            "capture_engine": engine,
            "capture_engine_label": label_map.get(engine, engine),
            "capture_avg_ms": avg_ms,
            "capture_last_ms": last_ms,
            "scrcpy_active": active,
            "scrcpy_control_active": ctrl_active,
            "scrcpy_fps": scrcpy_fps,
            "fallback_reason": fallback_reason,
        }

    def _log(self, msg: str) -> None:
        if self.log_callback:
            self.log_callback(msg)

    def _locate_adb_binary(self) -> str:
        """Paketlenmiş veya sistemdeki ADB çalıştırılabilir dosyasını bulur."""
        bundled = find_bundled_binary(
            ("adb.exe", "adb") if os.name == "nt" else ("adb",),
            executable_only=True,
        )
        if bundled is not None:
            return str(bundled)

        candidates = list(self.COMMON_ADB_PATHS)
        if os.name == "nt":
            local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
            if local_app_data:
                candidates.append(
                    str(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
                )

        for candidate in candidates:
            found = shutil.which(candidate)
            if found:
                return found
            if os.path.isfile(candidate) and (os.name == "nt" or os.access(candidate, os.X_OK)):
                return candidate
        return "adb"

    def _load_simulation_images(self) -> List[Path]:
        if not CALIBRATION_DIR.exists():
            return []
        return sorted(
            CALIBRATION_DIR / f
            for f in os.listdir(CALIBRATION_DIR)
            if f.lower().endswith((".jpg", ".jpeg", ".png"))
        )

    def list_devices(self) -> List[str]:
        """`adb devices` çıktısını ayrıştırarak bağlı ve yetkili cihaz seri numaralarını döndürür."""
        rc, out_txt, _, timed_out = self._run_adb_safe(
            [self.adb_bin, "devices"],
            timeout_sec=5.0,
            binary_output=False,
            label="adb_devices",
        )
        if timed_out or rc != 0 or not isinstance(out_txt, str):
            return []
        devices: List[str] = []
        for line in out_txt.strip().splitlines()[1:]:
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
        return devices

    def check_connection(self) -> Tuple[bool, str, str]:
        """
        ADB cihaz bağlantı durumunu kontrol eder.
        Dönüş: (bağlı_mı, seri_no, durum_metni)
        """
        if self.simulation_mode:
            self.stop_scrcpy()
            self.connected = True
            serial = "SIMULASYON-2400x1080"
            return True, serial, f"Simülasyon Modu ({len(self._sim_images)} kare)"

        devices = self.list_devices()
        if not devices:
            self.stop_scrcpy()
            self.connected = False
            self.device_serial = ""
            if not shutil.which(self.adb_bin) and not os.path.isfile(self.adb_bin):
                return False, "", "Bağlı Değil (ADB bulunamadı)"
            return False, "", "Bağlı Değil"

        preferred = str(self.cfg.get("adb_serial", "")).strip()
        new_serial = preferred if (preferred and preferred in devices) else devices[0]
        if self.device_serial and self.device_serial != new_serial:
            self.stop_scrcpy()
        self.device_serial = new_serial

        self.connected = True
        return True, self.device_serial, f"Bağlı ({self.device_serial})"

    def _adb_cmd(self, args: List[str]) -> List[str]:
        cmd = [self.adb_bin]
        if self.device_serial and not self.simulation_mode:
            cmd.extend(["-s", self.device_serial])
        cmd.extend(args)
        return cmd

    def _run_adb_safe(
        self,
        args: List[str],
        timeout_sec: float = 6.0,
        binary_output: bool = False,
        label: str = "adb",
    ) -> Tuple[int, bytes | str, str, bool]:
        """
        ADB komutlarını bağımsız süreç grubu (`start_new_session=True`) içinde ve net bir
        zaman aşımı (`timeout_sec`) ile çalıştırır.
        Komut askıda kalırsa (TimeoutExpired) süreç grubunu `SIGKILL` ile sonlandırır,
        zaman aşımını loglar ve botu kilitlemeden `(returncode, stdout, stderr, timed_out)` döndürür.
        """
        cmd = self._adb_cmd(args) if args and args[0] != self.adb_bin else args
        proc: Optional[subprocess.Popen[Any]] = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            out_bytes, err_bytes = proc.communicate(timeout=timeout_sec)
            rc = int(proc.returncode or 0)
            err_str = (err_bytes or b"").decode("utf-8", errors="replace").strip()
            if binary_output:
                return rc, (out_bytes or b""), err_str, False
            out_str = (out_bytes or b"").decode("utf-8", errors="replace")
            return rc, out_str, err_str, False
        except subprocess.TimeoutExpired:
            if proc is not None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    proc.communicate(timeout=1.0)
                except Exception:
                    pass
            self._log(
                f"[ADB Zaman Aşımı] '{label}' komutu {timeout_sec:.1f} sn içinde yanıt vermedi ve sonlandırıldı ({' '.join(args)})."
            )
            return -1, (b"" if binary_output else ""), "TimeoutExpired", True
        except Exception as exc:
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
            self._log(f"[ADB Hata] '{label}' komutu çalıştırılamadı: {exc}")
            return -1, (b"" if binary_output else ""), str(exc), False

    def _kill_remote_stuck_screencap(self) -> None:
        """Cihaz tarafında asılı kalmış `screencap` süreçlerini güvenli şekilde temizler."""
        if self.simulation_mode:
            return
        self._run_adb_safe(
            ["shell", "pkill -9 screencap 2>/dev/null || killall -9 screencap 2>/dev/null || true"],
            timeout_sec=2.5,
            label="cleanup_remote_screencap",
        )

    def get_foreground_package(self) -> str:
        """
        Cihazda şu an ön planda (focus / resumed) olan Android uygulamasının paket adını
        döndürür. Okunamazsa boş string döner.
        """
        if self.simulation_mode:
            return COC_PACKAGE_NAME

        cmd = (
            "dumpsys window 2>/dev/null | grep -E 'mCurrentFocus|mFocusedApp' | head -n 4; "
            "dumpsys activity activities 2>/dev/null | grep -E 'mResumedActivity|topResumedActivity' | head -n 4"
        )
        rc, out_txt, _, timed_out = self._run_adb_safe(
            ["shell", cmd],
            timeout_sec=4.5,
            binary_output=False,
            label="check_foreground_app",
        )
        if timed_out or rc != 0 or not isinstance(out_txt, str):
            return ""

        text = out_txt.strip()
        if COC_PACKAGE_NAME in text:
            return COC_PACKAGE_NAME

        # Satırlardan `paket.adi/Activity` kalıbını ayıkla
        for token in text.replace("{", " ").replace("}", " ").split():
            if "/" in token and "." in token.split("/", 1)[0]:
                pkg = token.split("/", 1)[0].strip()
                if pkg and not pkg.startswith("u0"):
                    return pkg
        return ""

    def ensure_game_foreground(self, package_name: str = COC_PACKAGE_NAME) -> Tuple[bool, str]:
        """
        Clash of Clans (`com.supercell.clashofclans`) ön planda değilse Android Launcher
        üzerinden yeniden ön plana getirir.
        Dönüş: (oyun_zaten_on_plandaydi_mi, aciklama)
        """
        if self.simulation_mode:
            return True, "Simülasyon modu (oyun ön planda varsayıldı)"

        current_pkg = self.get_foreground_package()
        if current_pkg == package_name:
            return True, f"Oyun zaten ön planda ({package_name})"

        self._log(
            f"[ADB Kurtarma] Ön planda farklı ekran/uygulama algılandı ('{current_pkg or 'bilinmiyor'}') -> "
            f"'{package_name}' ön plana getiriliyor..."
        )
        rc, out_txt, err_txt, timed_out = self._run_adb_safe(
            [
                "shell",
                f"monkey -p {package_name} -c android.intent.category.LAUNCHER 1",
            ],
            timeout_sec=6.0,
            binary_output=False,
            label="bring_game_foreground_monkey",
        )
        if not timed_out and rc == 0 and "Events injected: 1" in str(out_txt):
            self._log(f"[ADB Kurtarma] '{package_name}' monkey ile ön plana çağrıldı.")
            return False, f"monkey ile ön plana getirildi (önceki: {current_pkg or 'bilinmiyor'})"

        # Yedek yöntem: `am start` (Clash of Clans ana aktivitesi)
        rc2, out_txt2, err_txt2, timed_out2 = self._run_adb_safe(
            [
                "shell",
                f"am start -n {package_name}/com.supercell.titan.GameApp",
            ],
            timeout_sec=6.0,
            binary_output=False,
            label="bring_game_foreground_am_start",
        )
        if not timed_out2 and rc2 == 0:
            self._log(f"[ADB Kurtarma] '{package_name}' am start ile ön plana çağrıldı.")
            return False, f"am start ile ön plana getirildi (önceki: {current_pkg or 'bilinmiyor'})"

        detail = f"monkey(rc={rc}, err='{err_txt}') | am_start(rc={rc2}, err='{err_txt2 or str(out_txt2).strip()}')"
        self._log(f"[ADB Uyarı] '{package_name}' ön plana getirilemedi: {detail}")
        return False, detail

    def restart_game(self, package_name: str = COC_PACKAGE_NAME) -> Tuple[bool, str]:
        """
        Clash of Clans uygulamasını `am force-stop` ile tamamen kapatıp yeniden başlatır.
        Bağlantı kopması ('TEKRAR DENE' başarısız olduğunda) kademeli kurtarma için kullanılır.
        Dönüş: (basarili_mi, aciklama)
        """
        if self.simulation_mode:
            self._log(f"[ADB Kurtarma] Simülasyon modu: '{package_name}' yeniden başlatıldı varsayıldı.")
            return True, "Simülasyon modu (oyun yeniden başlatıldı)"

        self._log(f"[ADB Kurtarma] '{package_name}' kapatılıyor (am force-stop)...")
        rc_stop, _, err_stop, to_stop = self._run_adb_safe(
            ["shell", "am", "force-stop", package_name],
            timeout_sec=5.0,
            binary_output=False,
            label="force_stop_game",
        )
        if to_stop or rc_stop != 0:
            self._log(
                f"[ADB Uyarı] force-stop uyarısı (rc={rc_stop}, timeout={to_stop}, err='{err_stop}'); "
                "yine de yeniden başlatma deneniyor..."
            )

        time.sleep(0.6)

        rc, out_txt, err_txt, timed_out = self._run_adb_safe(
            [
                "shell",
                f"monkey -p {package_name} -c android.intent.category.LAUNCHER 1",
            ],
            timeout_sec=6.0,
            binary_output=False,
            label="restart_game_monkey",
        )
        if not timed_out and rc == 0 and "Events injected: 1" in str(out_txt):
            self._log(f"[ADB Kurtarma] '{package_name}' force-stop sonrası monkey ile yeniden başlatıldı.")
            return True, "force-stop + monkey launch başarılı"

        rc2, out_txt2, err_txt2, timed_out2 = self._run_adb_safe(
            [
                "shell",
                f"am start -n {package_name}/com.supercell.titan.GameApp",
            ],
            timeout_sec=6.0,
            binary_output=False,
            label="restart_game_am_start",
        )
        if not timed_out2 and rc2 == 0:
            self._log(f"[ADB Kurtarma] '{package_name}' force-stop sonrası am start ile yeniden başlatıldı.")
            return True, "force-stop + am start launch başarılı"

        detail = (
            f"force_stop(rc={rc_stop}, err='{err_stop}') | "
            f"monkey(rc={rc}, err='{err_txt}') | "
            f"am_start(rc={rc2}, err='{err_txt2 or str(out_txt2).strip()}')"
        )
        self._log(f"[ADB Uyarı] '{package_name}' yeniden başlatılamadı: {detail}")
        return False, detail

    def human_sleep(
        self,
        min_sec: Optional[float] = None,
        max_sec: Optional[float] = None,
    ) -> float:
        """İki işlem arasında rastgele (`random.uniform`) süre kadar bekler."""
        lo = float(min_sec if min_sec is not None else self.cfg.get("min_action_delay", 0.25))
        hi = float(max_sec if max_sec is not None else self.cfg.get("max_action_delay", 0.65))
        if hi < lo:
            hi = lo + 0.1
        delay = random.uniform(lo, hi)
        time.sleep(delay)
        return delay

    def apply_jitter(
        self,
        x: int,
        y: int,
        jitter_px: Optional[int] = None,
    ) -> Tuple[int, int]:
        """Tıklama koordinatlarına rastgele piksel sapması (±jitter_px) ekler."""
        j = int(jitter_px if jitter_px is not None else self.cfg.get("click_jitter_px", 5))
        if j <= 0:
            return x, y
        dx = int(round(random.uniform(-j, j)))
        dy = int(round(random.uniform(-j, j)))
        nx = max(5, min(SCREEN_WIDTH - 5, x + dx))
        ny = max(5, min(SCREEN_HEIGHT - 5, y + dy))
        return nx, ny

    @staticmethod
    def _normalize_frame_landscape(arr: np.ndarray) -> np.ndarray:
        """Görüntüyü (1080, 2400, 3) yatay RGB formatına normalize eder."""
        if arr.ndim == 3 and arr.shape[2] == 4:
            arr = arr[:, :, :3]
        h, w = arr.shape[:2]
        if h > w:
            arr = cv2.rotate(arr, cv2.ROTATE_90_COUNTERCLOCKWISE)
            h, w = arr.shape[:2]
        if (w, h) != (SCREEN_WIDTH, SCREEN_HEIGHT):
            arr = cv2.resize(arr, (SCREEN_WIDTH, SCREEN_HEIGHT), interpolation=cv2.INTER_AREA)
        return arr

    @staticmethod
    def _decode_png_rgb_array(raw_bytes: bytes) -> Optional[np.ndarray]:
        """Ham PNG baytlarını OpenCV (`cv2.imdecode`) ile hızlıca RGB numpy dizisine çevirir."""
        if not raw_bytes or len(raw_bytes) < 64:
            return None
        png_sig = b"\x89PNG\r\n\x1a\n"
        crlf_sig = b"\x89PNG\r\r\n\x1a\n"
        header = raw_bytes[:64]
        if crlf_sig in header or header.startswith(b"\x89PNG\r\r\n"):
            raw_bytes = raw_bytes.replace(b"\r\n", b"\n")
            header = raw_bytes[:64]
        sig_idx = header.find(png_sig)
        if sig_idx < 0:
            sig_idx = raw_bytes.find(png_sig)
        if sig_idx > 0:
            raw_bytes = raw_bytes[sig_idx:]
        try:
            buf = np.frombuffer(raw_bytes, dtype=np.uint8)
            bgr = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            if bgr is not None and bgr.size > 0:
                return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        except Exception:
            pass
        try:
            return np.array(Image.open(io.BytesIO(raw_bytes)).convert("RGB"))
        except Exception:
            return None

    def capture_screen(
        self,
        timeout_sec: float = 5.5,
        min_timestamp: Optional[float] = None,
    ) -> Optional[np.ndarray]:
        """
        Ekran görüntüsünü aktif yakalama motoru üzerinden RAM'e RGB `(1080, 2400, 3)` olarak alır:
        1) `use_scrcpy=True` ise headless `scrcpy` video tamponundan anlık (<50 ms, tipik <2 ms)
           son kareyi döndürür.
        2) `scrcpy` kapalıysa, başlatılamazsa veya bağlantı koparsa çökmeden otomatik olarak
           standart ADB `screencap -p` (exec-out <-> shell) yoluna geri düşer.
        """
        t0 = time.perf_counter()

        if self.simulation_mode:
            if not self._sim_images:
                return None
            idx = max(0, min(len(self._sim_images) - 1, self._sim_index))
            pil_im = Image.open(self._sim_images[idx]).convert("RGB")
            arr = self._normalize_frame_landscape(np.array(pil_im))
            self._last_frame = arr
            self._record_capture_latency("simulation", (time.perf_counter() - t0) * 1000.0)
            return arr

        # 1) Headless scrcpy hızlı yolu
        scrcpy_client = self._get_active_scrcpy(allow_start=True)
        if scrcpy_client is not None:
            t_scrcpy = time.perf_counter()
            wait_cap = 0.16 if min_timestamp is not None else 0.25
            frame = scrcpy_client.get_latest_frame(
                timeout_sec=wait_cap,
                min_timestamp=min_timestamp,
                copy=True,
            )
            if frame is not None:
                self._last_frame = frame
                self._record_capture_latency("scrcpy", (time.perf_counter() - t_scrcpy) * 1000.0)
                return frame
            if not scrcpy_client.is_running:
                self._on_scrcpy_disconnected(scrcpy_client.last_error or "kare alınamadı")

        # 2) Standart ADB screencap (veya otomatik ADB Fallback) yolu
        fallback_engine = "adb_fallback" if self.cfg.get_use_scrcpy() else "adb"
        t_adb = time.perf_counter()
        methods = (
            [("exec-out", ["exec-out", "screencap", "-p"]), ("shell", ["shell", "screencap", "-p"])]
            if self._prefer_exec_out
            else [("shell", ["shell", "screencap", "-p"]), ("exec-out", ["exec-out", "screencap", "-p"])]
        )

        errors: List[str] = []
        for idx_m, (m_name, m_args) in enumerate(methods):
            rc, raw_out, err_txt, timed_out = self._run_adb_safe(
                m_args,
                timeout_sec=timeout_sec,
                binary_output=True,
                label=f"{m_name} screencap -p",
            )
            if not timed_out and rc == 0 and isinstance(raw_out, bytes) and raw_out:
                rgb_arr = self._decode_png_rgb_array(raw_out)
                if rgb_arr is not None:
                    arr = self._normalize_frame_landscape(rgb_arr)
                    self._last_frame = arr
                    if idx_m == 1:
                        # Alternatif yöntem çalıştıysa sonraki kareler için onu birincil yap
                        self._prefer_exec_out = (m_name == "exec-out")
                    self._record_capture_latency(
                        fallback_engine, (time.perf_counter() - t_adb) * 1000.0
                    )
                    return arr

            errors.append(f"{m_name} rc={rc} err='{err_txt}'")
            if timed_out:
                self._kill_remote_stuck_screencap()
            if idx_m == 0:
                next_name = methods[1][0]
                self._log(
                    f"[ADB Uyarı] '{m_name} screencap -p' yanıt vermedi -> "
                    f"'{next_name} screencap -p' alternatifi deneniyor..."
                )

        self._log(
            f"[ADB Hata] Ekran görüntüsü alınamadı ({' | '.join(errors)}). Tur güvenli şekilde atlanıyor."
        )
        return None

    # ========================================================================
    # CANLI DEBUG GÖRSEL KAYIT KATMANI (debug_live/)
    # ========================================================================
    def _next_debug_path(self, tag: str) -> Path:
        self._debug_seq += 1
        ts = datetime.now().strftime("%H%M%S")
        safe_tag = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in tag)
        DEBUG_LIVE_DIR.mkdir(parents=True, exist_ok=True)
        return DEBUG_LIVE_DIR / f"{self._debug_seq:04d}_{ts}_{safe_tag}.jpg"

    def save_debug_tap_image(
        self,
        frame_rgb: Optional[np.ndarray],
        x: int,
        y: int,
        label: str = "tap",
        stage: str = "BEFORE",
        extra_points: Optional[List[Tuple[int, int, str]]] = None,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        match_score: Optional[float] = None,
    ) -> Optional[Path]:
        """
        Verilen ekran karesi üzerine tıklanan (x, y) noktasını kırmızı/yeşil nişangahla
        ve varsa cv2.matchTemplate ile bulunan eşleşme kutusunu (bbox) + skorunu
        çizer ve `debug_live/` klasörüne kaydeder.
        """
        if not bool(self.cfg.get("save_debug_live", True)):
            return None
        base_frame = frame_rgb if frame_rgb is not None else self._last_frame
        if base_frame is None:
            base_frame = self.capture_screen()
        if base_frame is None:
            return None

        canvas_bgr = cv2.cvtColor(self._normalize_frame_landscape(base_frame), cv2.COLOR_RGB2BGR)
        main_color = (0, 255, 0) if stage == "BEFORE" else (0, 180, 255)

        # Şablon eşleştirme (template matching) bounding box çizimi
        if bbox is not None:
            bx, by, bw, bh = bbox
            box_color = (255, 255, 0) if stage == "BEFORE" else (0, 220, 255)
            cv2.rectangle(canvas_bgr, (bx, by), (bx + bw, by + bh), box_color, 3, cv2.LINE_AA)
            # Köşe vurguları
            c_len = max(12, min(28, min(bw, bh) // 4))
            for cx0, cy0, dx_s, dy_s in [
                (bx, by, 1, 1),
                (bx + bw, by, -1, 1),
                (bx, by + bh, 1, -1),
                (bx + bw, by + bh, -1, -1),
            ]:
                cv2.line(canvas_bgr, (cx0, cy0), (cx0 + dx_s * c_len, cy0), (0, 255, 0), 4, cv2.LINE_AA)
                cv2.line(canvas_bgr, (cx0, cy0), (cx0, cy0 + dy_s * c_len), (0, 255, 0), 4, cv2.LINE_AA)

        # Ana hedef nişangahı (kırmızı merkez + yeşil dış halka)
        cv2.circle(canvas_bgr, (x, y), 22, main_color, 2, cv2.LINE_AA)
        cv2.circle(canvas_bgr, (x, y), 10, (0, 0, 255), 2, cv2.LINE_AA)
        cv2.circle(canvas_bgr, (x, y), 4, (0, 0, 255), -1, cv2.LINE_AA)
        cv2.line(canvas_bgr, (x - 32, y), (x + 32, y), main_color, 2, cv2.LINE_AA)
        cv2.line(canvas_bgr, (x, y - 32), (x, y + 32), main_color, 2, cv2.LINE_AA)

        score_str = f" | score={match_score:.3f}" if match_score is not None else ""
        bbox_str = f" | box=({bbox[0]},{bbox[1]},{bbox[2]}x{bbox[3]})" if bbox is not None else ""
        caption = f"{stage} | {label} @ ({x}, {y}){score_str}{bbox_str}"
        (tw, th), _ = cv2.getTextSize(caption, cv2.FONT_HERSHEY_SIMPLEX, 0.58, 2)
        if bbox is not None:
            tx = max(10, min(SCREEN_WIDTH - tw - 20, bbox[0]))
            ty = max(th + 14, bbox[1] - 12 if bbox[1] > th + 24 else bbox[1] + bbox[3] + th + 16)
        else:
            tx = max(10, min(SCREEN_WIDTH - tw - 20, x + 18))
            ty = max(th + 14, min(SCREEN_HEIGHT - 14, y - 12))
        cv2.rectangle(canvas_bgr, (tx - 6, ty - th - 8), (tx + tw + 6, ty + 6), (15, 18, 24), -1)
        cv2.rectangle(canvas_bgr, (tx - 6, ty - th - 8), (tx + tw + 6, ty + 6), main_color, 1)
        cv2.putText(
            canvas_bgr,
            caption,
            (tx, ty),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

        # Ek noktalar (örn. toplu asker bırakma noktaları) varsa çiz
        if extra_points:
            for ex, ey, elbl in extra_points:
                cv2.circle(canvas_bgr, (ex, ey), 14, (0, 255, 128), 2, cv2.LINE_AA)
                cv2.circle(canvas_bgr, (ex, ey), 4, (0, 0, 255), -1, cv2.LINE_AA)
                cv2.line(canvas_bgr, (ex - 20, ey), (ex + 20, ey), (0, 255, 128), 1, cv2.LINE_AA)
                cv2.line(canvas_bgr, (ex, ey - 20), (ex, ey + 20), (0, 255, 128), 1, cv2.LINE_AA)
                cv2.putText(
                    canvas_bgr,
                    f"{elbl}({ex},{ey})",
                    (ex + 12, ey + 5),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.46,
                    (0, 255, 255),
                    1,
                    cv2.LINE_AA,
                )

        out_path = self._next_debug_path(f"{label}_{stage}")
        cv2.imwrite(str(out_path), canvas_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        return out_path

    def save_debug_frame(
        self,
        frame_rgb: np.ndarray,
        tag: str,
        banner_text: str = "",
        vectors: Optional[List[Tuple[int, int, int, int]]] = None,
    ) -> Optional[Path]:
        """Genel durum veya pinch-zoom öncesi/sonrası ekran görüntüsünü debug_live/ içine kaydeder."""
        if not bool(self.cfg.get("save_debug_live", True)):
            return None
        canvas_bgr = cv2.cvtColor(self._normalize_frame_landscape(frame_rgb), cv2.COLOR_RGB2BGR)
        if vectors:
            for x1, y1, x2, y2 in vectors:
                cv2.arrowedLine(
                    canvas_bgr, (x1, y1), (x2, y2), (0, 255, 255), 3, cv2.LINE_AA, tipLength=0.08
                )
                cv2.circle(canvas_bgr, (x1, y1), 12, (0, 0, 255), -1, cv2.LINE_AA)
                cv2.circle(canvas_bgr, (x2, y2), 12, (0, 255, 0), -1, cv2.LINE_AA)
        if banner_text:
            cv2.rectangle(canvas_bgr, (0, 0), (1380, 40), (15, 18, 24), -1)
            cv2.putText(
                canvas_bgr,
                banner_text,
                (14, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.68,
                (0, 255, 180),
                2,
                cv2.LINE_AA,
            )
        out_path = self._next_debug_path(tag)
        cv2.imwrite(str(out_path), canvas_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        return out_path

    # ========================================================================
    # SALDIRI ÖNCESİ KAMERA UZAKLAŞTIRMA (MULTI-TOUCH PINCH-ZOOM OUT)
    # ========================================================================
    def _ensure_pinch_helper_on_device(self) -> bool:
        """
        Derlenmiş 2.7 KB PinchZoom DEX paketini (`_PINCH_DEX_B64`) CRC-32 kontrolünden geçirip
        cihazda `/data/local/tmp/lootingen_pinch.jar` içine yükler, Android 11+ ART güvenlik
        kuralına uygun olarak salt-okunur (`chmod 444`) yapar ve `--check` ile doğrular.
        """
        if self.simulation_mode:
            return True
        if self._pinch_jar_pushed:
            return True
        try:
            # 1. Cihazda zaten çalışan ve salt-okunur bir v3 lootingen_pinch.jar var mı kontrol et
            chk_cmd = f"chmod 444 {self.REMOTE_PINCH_JAR} 2>/dev/null; CLASSPATH={self.REMOTE_PINCH_JAR} app_process / PinchZoom --check"
            chk_rc, chk_out, _, chk_to = self._run_adb_safe(
                ["shell", chk_cmd],
                timeout_sec=5.0,
                label="pinch_check_existing",
            )
            if not chk_to and chk_rc == 0 and isinstance(chk_out, str) and "CHECK_OK:true:true:v3" in chk_out:
                self._pinch_jar_pushed = True
                return True

            # 2. Gömmeli Base64 JAR paketinin ZIP CRC-32 bütünlüğünü doğrula
            raw_jar = base64.b64decode(_PINCH_DEX_B64)
            with zipfile.ZipFile(io.BytesIO(raw_jar)) as zf:
                bad_entry = zf.testzip()
                if bad_entry is not None:
                    self._log(f"[ADB Hata] Gömmeli PinchZoom JAR CRC-32 hatası: {bad_entry}")
                    return False

            # 3. Cihazdaki eski/bozuk dosyayı sil ve yeni JAR'ı yükle
            self._run_adb_safe(
                ["shell", f"rm -f {self.REMOTE_PINCH_JAR}"],
                timeout_sec=4.0,
                label="pinch_rm_old",
            )
            with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                tf.write(raw_jar)
                tmp_path = tf.name
            push_rc, push_out, push_err, push_to = self._run_adb_safe(
                ["push", tmp_path, self.REMOTE_PINCH_JAR],
                timeout_sec=6.0,
                label="pinch_push_jar",
            )
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            if push_to or push_rc != 0:
                self._log(f"[ADB Uyarı] PinchZoom yüklenemedi: {(push_err or str(push_out)).strip()}")
                return False

            # 4. Android 11+ ART DexFile güvenlik kuralı: CLASSPATH JAR dosyası yazılabilir (0666) olmamalı (0444)
            v_rc, v_out, v_err, v_to = self._run_adb_safe(
                [
                    "shell",
                    f"chmod 444 {self.REMOTE_PINCH_JAR} && CLASSPATH={self.REMOTE_PINCH_JAR} app_process / PinchZoom --check",
                ],
                timeout_sec=5.0,
                label="pinch_verify_jar",
            )
            if not v_to and v_rc == 0 and isinstance(v_out, str) and "CHECK_OK:true:true:v3" in v_out:
                self._pinch_jar_pushed = True
                return True

            out_detail = f"rc={v_rc} stdout={str(v_out).strip()} stderr={v_err.strip()}"
            self._log(f"[ADB Uyarı] PinchZoom doğrulama başarısız: {out_detail}")
            return False
        except Exception as exc:
            self._log(f"[ADB Uyarı] PinchZoom hazırlama hatası: {exc}")
            return False

    @staticmethod
    def _compute_zoom_edge_ratio(frame_rgb: np.ndarray) -> float:
        """
        Köy merkezi kenar yoğunluğunun (`center`) harita dış sınır kenar yoğunluğuna (`outer`)
        oranını hesaplar.
        - Yakınlaştırılmış (zoomed-in) SCOUT karesi: ~0.75 - 1.07 (binalar kenarları da doldurur)
        - Uzaklaştırılmış (zoomed-out) kare        : ~1.25 - 1.65 (dış çimen/orman/su kenarları açılır)
        """
        arr = ADBController._normalize_frame_landscape(frame_rgb)
        small = cv2.resize(arr, (1200, 540), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray, 65, 150) > 0
        center = float(edges[130:360, 360:840].mean())
        outer_l = float(edges[165:340, 15:110].mean())
        outer_r = float(edges[165:340, 1090:1185].mean())
        outer_t = float(edges[10:60, 400:800].mean())
        outer = (outer_l + outer_r + outer_t) / 3.0
        return round(center / max(0.005, outer), 3)

    @classmethod
    def verify_zoom_level(
        cls,
        before_frame: Optional[np.ndarray],
        after_frame: Optional[np.ndarray],
    ) -> Dict[str, Any]:
        """
        Pinch-Zoom sonrası ekranın gerçekten uzaklaşıp uzaklaşmadığını görsel olarak doğrular:
        1) `after_ratio >= 1.22`: Harita dış kenarları açıkça görünür durumda (tam uzaklaşmış).
        2) `map_delta >= 7.0` ve (`after_ratio >= 1.12` veya `after_ratio - before_ratio >= 0.10`):
           Zoom hareketi harita ölçeğini belirgin biçimde küçülttü.
        """
        if after_frame is None:
            return {
                "verified": False,
                "map_delta": 0.0,
                "before_ratio": 0.0,
                "after_ratio": 0.0,
                "reason": "after_frame_none",
            }
        after_norm = cls._normalize_frame_landscape(after_frame)
        after_ratio = cls._compute_zoom_edge_ratio(after_norm)

        before_ratio = 0.0
        map_delta = 0.0
        if before_frame is not None:
            before_norm = cls._normalize_frame_landscape(before_frame)
            before_ratio = cls._compute_zoom_edge_ratio(before_norm)
            roi_b = cv2.resize(
                cv2.cvtColor(before_norm[140:760, 420:1980], cv2.COLOR_RGB2GRAY),
                (160, 80),
                interpolation=cv2.INTER_AREA,
            ).astype(np.float32)
            roi_a = cv2.resize(
                cv2.cvtColor(after_norm[140:760, 420:1980], cv2.COLOR_RGB2GRAY),
                (160, 80),
                interpolation=cv2.INTER_AREA,
            ).astype(np.float32)
            map_delta = round(float(np.abs(roi_a - roi_b).mean()), 2)

        ratio_gain = round(after_ratio - before_ratio, 3) if before_frame is not None else 0.0
        if after_ratio >= 1.22:
            verified = True
            reason = "zoomed_out_border_verified"
        elif before_frame is not None and map_delta >= 6.5 and (after_ratio >= 1.10 or ratio_gain >= 0.08):
            verified = True
            reason = "zoom_delta_and_scale_verified"
        elif before_frame is not None and map_delta >= 12.0:
            verified = True
            reason = "zoom_motion_verified"
        elif before_frame is None and after_ratio >= 1.18:
            verified = True
            reason = "border_ratio_verified"
        else:
            verified = False
            reason = f"zoom_unverified(delta={map_delta},ratio={before_ratio}->{after_ratio})"

        return {
            "verified": verified,
            "map_delta": map_delta,
            "before_ratio": before_ratio,
            "after_ratio": after_ratio,
            "ratio_gain": ratio_gain,
            "reason": reason,
        }

    @classmethod
    def _clamp_pinch_point(cls, x: int, y: int) -> Tuple[int, int]:
        """Pinch-in parmak koordinatlarını HUD ve butonlardan uzak güvenli yarıçap içinde tutar."""
        xmin, ymin, xmax, ymax = cls.PINCH_SAFE_BOUNDS
        return max(xmin, min(xmax, int(x))), max(ymin, min(ymax, int(y)))

    def zoom_out(
        self,
        passes: int = 2,
        reason: str = "pre_attack_zoom_out",
        save_debug: bool = True,
        before_frame: Optional[np.ndarray] = None,
        capture_after: Optional[bool] = None,
        verify_visual: bool = True,
        max_attempts: int = ZOOM_OUT_MAX_ATTEMPTS,
        high_precision: bool = False,
    ) -> Optional[np.ndarray]:
        """
        İki parmakla dıştan merkeze/içe doğru eşzamanlı ve kesintisiz (`pinch-in`) uzaklaştırma:
        - Tüm dokunma koordinatları HUD/butonlardan uzak güvenli yarıçap (`PINCH_SAFE_BOUNDS`)
          içinde tutulur; `ACTION_DOWN -> ACTION_POINTER_DOWN -> MOVE -> POINTER_UP -> UP`
          adımları tek-JVM v3 helper ile kesintisiz/senkron yürütülür.
        - İlk denemede uzaklaşma görsel olarak doğrulanmazsa ters güvenli çaprazda daha uzun
          ve sık adımlı bir kez daha (`attempt=2`) pinch-in dener; yine kesinleşmezse takılı
          kalmadan net logla güvenli şekilde devam eder.
        """
        n_passes = max(1, int(passes))
        n_attempts = max(1, min(2, int(max_attempts)))
        debug_enabled = save_debug and bool(self.cfg.get("save_debug_live", True))
        should_capture_after = (verify_visual or debug_enabled) if capture_after is None else bool(capture_after)

        if before_frame is None:
            before_frame = self._last_frame if self._last_frame is not None else self.capture_screen()

        if debug_enabled and before_frame is not None:
            vx1s, vy1s, vx1e, vy1e, vx2s, vy2s, vx2e, vy2e = (
                self.PINCH_IN_RETRY_VECTORS if high_precision else self.PINCH_IN_PRIMARY_VECTORS
            )
            saved_before = self.save_debug_frame(
                before_frame,
                tag=f"{reason}_BEFORE",
                banner_text=f"PINCH-IN BEFORE | ({vx1s},{vy1s})->({vx1e},{vy1e}) & ({vx2s},{vy2s})->({vx2e},{vy2e})",
                vectors=[(vx1s, vy1s, vx1e, vy1e), (vx2s, vy2s, vx2e, vy2e)],
            )
            if saved_before:
                self._log(f"[Kamera] Uzaklaştırma ÖNCESİ ekran kaydedildi: {saved_before.name}")

        if self.simulation_mode:
            self._log(
                f"[Kamera] Simülasyon: İki parmaklı pinch-in uzaklaştırma (x{n_passes}) uygulandı."
            )
            self.human_sleep(0.03, 0.06)
            self.last_zoom_info = {
                "verified": True,
                "attempts": 1,
                "map_delta": 15.0,
                "before_ratio": 0.90,
                "after_ratio": 1.45,
                "reason": "simulation",
                "helper_ok": True,
            }
            return before_frame if before_frame is not None else self._last_frame

        ref_before = before_frame
        after_frame: Optional[np.ndarray] = None
        last_check: Dict[str, Any] = {
            "verified": False,
            "map_delta": 0.0,
            "before_ratio": 0.0,
            "after_ratio": 0.0,
            "reason": "not_run",
        }
        helper_ok = False
        attempt_done = 0

        for attempt in range(1, n_attempts + 1):
            attempt_done = attempt
            use_retry_diag = high_precision or (attempt > 1)
            x1s, y1s, x1e, y1e, x2s, y2s, x2e, y2e = (
                self.PINCH_IN_RETRY_VECTORS if use_retry_diag else self.PINCH_IN_PRIMARY_VECTORS
            )
            steps = 28 if use_retry_diag else 24
            dur_ms = 390 if use_retry_diag else 340
            attempt_passes = max(2, n_passes)

            helper_ok = self._ensure_pinch_helper_on_device()
            ok_hits = 0
            if helper_ok:
                jx1s, jy1s = self._clamp_pinch_point(*self.apply_jitter(x1s, y1s, jitter_px=8))
                jx1e, jy1e = self._clamp_pinch_point(*self.apply_jitter(x1e, y1e, jitter_px=6))
                jx2s, jy2s = self._clamp_pinch_point(*self.apply_jitter(x2s, y2s, jitter_px=8))
                jx2e, jy2e = self._clamp_pinch_point(*self.apply_jitter(x2e, y2e, jitter_px=6))
                pinch_cmd = (
                    f"CLASSPATH={self.REMOTE_PINCH_JAR} app_process / PinchZoom "
                    f"--pinch {attempt_passes} {jx1s} {jy1s} {jx1e} {jy1e} "
                    f"{jx2s} {jy2s} {jx2e} {jy2e} {steps} {dur_ms}"
                )
                p_rc, p_out, p_err, p_to = self._run_adb_safe(
                    ["shell", pinch_cmd],
                    timeout_sec=max(5.5, 2.2 + attempt_passes * (dur_ms / 1000.0 + 1.2)),
                    label=f"pinch_in_a{attempt}_x{attempt_passes}",
                )
                out_txt = str(p_out).strip()
                err_txt = p_err.strip()
                ok_hits = out_txt.count("PINCH_OK")
                if not p_to and ok_hits > 0:
                    self._log(
                        f"[Kamera] İki parmaklı pinch-in (Deneme #{attempt}/{n_attempts}, "
                        f"{ok_hits}/{attempt_passes} geçiş, {steps} adım/{dur_ms}ms) "
                        f"[({jx1s},{jy1s})->({jx1e},{jy1e}) & ({jx2s},{jy2s})->({jx2e},{jy2e})] tamamlandı."
                    )
                else:
                    self._log(
                        f"[Kamera Uyarı] Pinch-in deneme #{attempt}/{n_attempts} başarısız "
                        f"(rc={p_rc}, timeout={p_to}, stdout='{out_txt}', stderr='{err_txt}')"
                    )
                    self._pinch_jar_pushed = False
            else:
                self._log(
                    f"[Kamera Uyarı] Deneme #{attempt}/{n_attempts}: PinchZoom v3 yardımcısı hazırlanamadı."
                )

            if should_capture_after:
                after_frame = self.capture_screen(min_timestamp=time.monotonic())
            if verify_visual and after_frame is not None:
                last_check = self.verify_zoom_level(ref_before, after_frame)
                if last_check["verified"]:
                    self._log(
                        f"[Kamera Doğrulama] Pinch-in uzaklaştırma onaylandı "
                        f"(Deneme #{attempt}/{n_attempts} | sebep={last_check['reason']}, "
                        f"delta={last_check['map_delta']}, oran={last_check['before_ratio']}->{last_check['after_ratio']})."
                    )
                    break
                if attempt < n_attempts:
                    self._log(
                        f"[Kamera Tekrar] Uzaklaşma doğrulanmadı ({last_check['reason']}) -> "
                        f"ters güvenli çaprazda 1 kez daha pinch-in deneniyor ({attempt + 1}/{n_attempts})..."
                    )
                    ref_before = after_frame
                else:
                    self._log(
                        f"[Kamera Uyarı] Pinch-in {n_attempts} deneme sonrası görsel olarak "
                        f"kesinleşmedi ({last_check['reason']}); takılmadan güvenli devam ediliyor."
                    )
            else:
                last_check = {
                    "verified": ok_hits > 0,
                    "map_delta": 0.0,
                    "before_ratio": 0.0,
                    "after_ratio": 0.0,
                    "reason": "visual_check_skipped" if ok_hits > 0 else "pinch_no_hits",
                }
                if ok_hits > 0:
                    break

        self.last_zoom_info = {
            **last_check,
            "attempts": attempt_done,
            "helper_ok": helper_ok,
        }

        if debug_enabled and after_frame is not None:
            saved_after = self.save_debug_frame(
                after_frame,
                tag=f"{reason}_AFTER",
                banner_text=(
                    f"PINCH-IN AFTER | Verified={self.last_zoom_info['verified']} "
                    f"delta={self.last_zoom_info.get('map_delta', 0.0)} "
                    f"ratio={self.last_zoom_info.get('after_ratio', 0.0)}"
                ),
            )
            if saved_after:
                self._log(f"[Kamera] Uzaklaştırma SONRASI ekran kaydedildi: {saved_after.name}")

        return after_frame if after_frame is not None else (before_frame if before_frame is not None else self._last_frame)

    def pan_camera_to_top(self, save_debug: bool = False) -> None:
        """
        Pinch-Zoom uzaklaştırma sonrasında kamerayı köyün ÜST tarafına (kuzey cephesine)
        kaydırır; böylece üst NW + NE çimen sınırları engelsiz biçimde görünür hale gelir.
        Dokunmatik ekranda parmağı yukarıdan aşağı çekmek kamerayı köyün üstüne kaydırır.
        """
        x1, y1, x2, y2, dur_ms = POST_ZOOM_PAN_TO_TOP_SWIPE
        self.swipe(
            x1,
            y1,
            x2,
            y2,
            duration_ms=dur_ms,
            jitter_px=10,
            min_delay=0.06,
            max_delay=0.11,
            label="pan_camera_to_top",
            save_debug=save_debug,
        )
        self._log(
            f"[Kamera] Pinch-Zoom sonrası görünüm köyün üst tarafına kaydırıldı "
            f"(({x1},{y1})->({x2},{y2}), {dur_ms}ms)."
        )

    # ========================================================================
    # DÜŞÜK GECİKMELİ GİRDİ ARAYÜZÜ (SCRCPY KONTROL SOKETİ + ADB FALLBACK)
    # ========================================================================
    def _send_tap_backend(
        self,
        x: int,
        y: int,
        label: str,
        hold_ms: int = FAST_DEPLOY_HOLD_MS,
    ) -> None:
        """Aktifse `scrcpy` kontrol soketiyle, değilse `adb shell input tap` ile dokunma gönderir."""
        scrcpy_client = self._get_active_scrcpy(allow_start=False)
        if scrcpy_client is not None and scrcpy_client.has_control:
            if scrcpy_client.tap(x, y, hold_ms=max(12, int(hold_ms))):
                return
            self._on_scrcpy_disconnected(scrcpy_client.last_error or f"tap({label}) gönderilemedi")

        t_rc, t_out, t_err, t_to = self._run_adb_safe(
            ["shell", "input", "tap", str(x), str(y)],
            timeout_sec=5.0,
            label=f"tap:{label}",
        )
        if not t_to and (t_rc != 0 or "Exception" in t_err):
            err_txt = (t_err or str(t_out)).strip().splitlines()[0] if (t_err or t_out) else f"code={t_rc}"
            self._log(f"[ADB Tıklama Hatası] {label} @ ({x}, {y}) başarısız: {err_txt}")

    def _send_swipe_backend(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int,
        label: str,
        end_hold_ms: int = 0,
    ) -> None:
        """Aktifse `scrcpy` kontrol soketiyle, değilse `adb shell input swipe` ile kaydırma gönderir."""
        scrcpy_client = self._get_active_scrcpy(allow_start=False)
        if scrcpy_client is not None and scrcpy_client.has_control:
            if scrcpy_client.swipe(
                x1, y1, x2, y2, duration_ms=duration_ms, end_hold_ms=max(0, int(end_hold_ms))
            ):
                return
            self._on_scrcpy_disconnected(scrcpy_client.last_error or f"swipe({label}) gönderilemedi")

        adb_dur = max(120, int(duration_ms) + max(0, int(end_hold_ms)))
        s_rc, s_out, s_err, s_to = self._run_adb_safe(
            ["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(adb_dur)],
            timeout_sec=5.5,
            label=f"swipe:{label}",
        )
        if not s_to and (s_rc != 0 or "Exception" in s_err):
            err_txt = (s_err or str(s_out)).strip().splitlines()[0] if (s_err or s_out) else f"code={s_rc}"
            self._log(f"[ADB Kaydırma Hatası] ({x1},{y1})->({x2},{y2}): {err_txt}")

    def press_back(self, label: str = "key_back") -> bool:
        """Pop-up veya kilitli arayüz kurtarması için Android Geri (KEYCODE_BACK=4) tuşuna basar."""
        if self.simulation_mode:
            self._log(f"[ADB Kurtarma] Simülasyon: Geri tuşu ({label}) gönderildi.")
            return True
        scrcpy_client = self._get_active_scrcpy(allow_start=False)
        if scrcpy_client is not None and scrcpy_client.has_control:
            if scrcpy_client.press_back():
                return True
            self._on_scrcpy_disconnected(scrcpy_client.last_error or f"press_back({label}) başarısız")
        rc, _, err_txt, timed_out = self._run_adb_safe(
            ["shell", "input", "keyevent", "4"],
            timeout_sec=4.0,
            label=label,
        )
        ok = (not timed_out) and rc == 0
        if not ok:
            self._log(f"[ADB Uyarı] Geri tuşu gönderilemedi ({label}): rc={rc} err='{err_txt}'")
        return ok

    # ========================================================================
    # DOKUNMA (TAP) VE KAYDIRMA (SWIPE) İŞLEMLERİ
    # ========================================================================
    def tap(
        self,
        x: int,
        y: int,
        jitter_px: Optional[int] = None,
        delay_after: bool = True,
        min_delay: Optional[float] = None,
        max_delay: Optional[float] = None,
        label: str = "tap",
        save_debug: bool = True,
        capture_after: bool = False,
        base_frame: Optional[np.ndarray] = None,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        match_score: Optional[float] = None,
        hold_ms: int = FAST_DEPLOY_HOLD_MS,
    ) -> Tuple[int, int]:
        """
        Belirtilen (x, y) koordinatına insanlaştırılmış piksel sapması ve gecikme ile
        dokunma gönderir (`scrcpy` kontrol soketi birincil, `adb shell input tap` otomatik fallback).
        - `save_debug=True` ise tıklanan `(jx, jy)` noktasını ve varsa `bbox`/`match_score`
          bilgisini nişangahla `debug_live/` içine kaydeder.
        - `capture_after=True` ise tıklama sonrasında yeni ekran görüntüsü alıp `AFTER` olarak da kaydeder.
        """
        jx, jy = self.apply_jitter(x, y, jitter_px=jitter_px)

        if save_debug:
            self.save_debug_tap_image(
                frame_rgb=base_frame,
                x=jx,
                y=jy,
                label=label,
                stage="BEFORE",
                bbox=bbox,
                match_score=match_score,
            )

        if self.simulation_mode:
            self._advance_simulation_on_tap(jx, jy, label)
            if delay_after:
                self.human_sleep(min_delay, max_delay)
            if save_debug and capture_after:
                af = self.capture_screen()
                self.save_debug_tap_image(
                    af, jx, jy, label=label, stage="AFTER", bbox=bbox, match_score=match_score
                )
            return jx, jy

        self._send_tap_backend(jx, jy, label=label, hold_ms=hold_ms)
        tap_done_ts = time.monotonic()

        if delay_after:
            self.human_sleep(min_delay, max_delay)

        if save_debug and capture_after:
            af = self.capture_screen(min_timestamp=tap_done_ts)
            self.save_debug_tap_image(
                af, jx, jy, label=label, stage="AFTER", bbox=bbox, match_score=match_score
            )

        return jx, jy

    def tap_series_async(
        self,
        points: Sequence[Tuple[int, int]],
        jitter_px: Optional[int] = None,
        delay_ms: int = FAST_DEPLOY_INTER_TAP_MS,
        hold_ms: int = FAST_DEPLOY_HOLD_MS,
        label_prefix: str = "fast",
        slot_pause_indices: Optional[Sequence[int]] = None,
        slot_pause_ms: int = FAST_DEPLOY_SLOT_PAUSE_MS,
        per_gap_delays_ms: Optional[Sequence[int]] = None,
    ) -> List[Tuple[int, int, str]]:
        """
        Yüksek hızlı seri dokunma motoru:
        1) Aktifse `scrcpy` kontrol soketi üzerinden sıfır JVM/shell gecikmesiyle gönderir.
        2) Değilse tek-JVM MotionEvent enjeksiyonu (`PinchZoom --taps`) ile gönderir.
        3) Helper da kullanılamazsa güvenli parçalı `input tap` yedeğine düşer.
        """
        if not points:
            return []

        jittered: List[Tuple[int, int]] = [
            self.apply_jitter(px, py, jitter_px=jitter_px) for px, py in points
        ]
        markers: List[Tuple[int, int, str]] = [
            (jx, jy, f"{label_prefix}{idx}") for idx, (jx, jy) in enumerate(jittered, start=1)
        ]

        if self.simulation_mode:
            for jx, jy in jittered:
                self._advance_simulation_on_tap(jx, jy, label_prefix)
            return markers

        d_ms = max(0, int(delay_ms))
        h_ms = max(8, int(hold_ms))
        s_ms = max(0, int(slot_pause_ms))
        pause_set: Set[int] = set(slot_pause_indices or ())
        custom_gaps = list(per_gap_delays_ms) if per_gap_delays_ms is not None else None

        # 1) Birincil hızlı yol: scrcpy kontrol soketi
        scrcpy_client = self._get_active_scrcpy(allow_start=False)
        if scrcpy_client is not None and scrcpy_client.has_control:
            if scrcpy_client.tap_series(
                jittered,
                hold_ms=h_ms,
                delay_ms=d_ms,
                slot_pause_indices=pause_set,
                slot_pause_ms=s_ms,
                per_gap_delays_ms=custom_gaps,
            ):
                return markers
            self._on_scrcpy_disconnected(
                scrcpy_client.last_error or f"tap_series({label_prefix}) gönderilemedi"
            )

        # 2) İkincil yol: tek-JVM PinchZoom --taps
        if self._ensure_pinch_helper_on_device():
            tokens: List[str] = []
            total_sleep_ms = 0
            base_delay_arg = 0 if custom_gaps is not None else d_ms
            for idx, (jx, jy) in enumerate(jittered):
                tokens.append(f"{jx},{jy}")
                if idx + 1 < len(jittered):
                    if idx in pause_set and s_ms > 0:
                        tokens.append(f"S:{s_ms}")
                        total_sleep_ms += s_ms
                    elif custom_gaps is not None and idx < len(custom_gaps):
                        g_ms = max(0, int(custom_gaps[idx]))
                        if g_ms > 0:
                            tokens.append(f"S:{g_ms}")
                            total_sleep_ms += g_ms
                    else:
                        total_sleep_ms += base_delay_arg
            cmd = (
                f"CLASSPATH={self.REMOTE_PINCH_JAR} app_process / PinchZoom "
                f"--taps {base_delay_arg} {h_ms} " + " ".join(tokens)
            )
            est_sec = 4.0 + (total_sleep_ms + len(jittered) * h_ms) / 1000.0
            rc, out_txt, err_txt, timed_out = self._run_adb_safe(
                ["shell", cmd],
                timeout_sec=max(5.5, est_sec * 1.8),
                label=f"tap_async:{label_prefix}({len(jittered)})",
            )
            if not timed_out and rc == 0 and isinstance(out_txt, str) and "TAPS_OK:" in out_txt:
                return markers
            self._log(
                f"[ADB Hızlı Seri Uyarı] {label_prefix} (--taps) yedek moda düşüyor "
                f"(rc={rc}, to={timed_out}, out='{str(out_txt).strip()}', err='{err_txt}')"
            )
            self._pinch_jar_pushed = False

        # 3) Güvenli yedek: parçalı `input tap`
        avg_gap = (
            (sum(custom_gaps) / max(1, len(custom_gaps))) / 1000.0
            if custom_gaps
            else d_ms / 1000.0
        )
        return self._tap_series_fallback_shell(
            jittered, markers, interval_sec=avg_gap, label_prefix=label_prefix, chunk_size=8
        )

    def _tap_series_fallback_shell(
        self,
        jittered: List[Tuple[int, int]],
        markers: List[Tuple[int, int, str]],
        interval_sec: float,
        label_prefix: str,
        chunk_size: int = 4,
    ) -> List[Tuple[int, int, str]]:
        """DEX yardımcı paketi kullanılamadığında çalışan parçalı `input tap` yedeği."""
        step = max(1, min(4, int(chunk_size)))
        for start in range(0, len(jittered), step):
            batch = jittered[start : start + step]
            cmd_parts = [f"input tap {jx} {jy}" for jx, jy in batch]
            shell_script = "; ".join(cmd_parts)
            timeout_val = max(4.5, 1.8 + len(batch) * 0.9)
            rc, out_txt, err_txt, timed_out = self._run_adb_safe(
                ["shell", shell_script],
                timeout_sec=timeout_val,
                label=f"tap_series:{label_prefix}[{start+1}..{start+len(batch)}]",
            )
            if not timed_out and (rc != 0 or "Exception" in err_txt):
                self._log(
                    f"[ADB Seri Tıklama Uyarı] {label_prefix} ({len(batch)} nokta) rc={rc} err='{err_txt or str(out_txt).strip()}'"
                )
            if interval_sec > 0 and (start + step) < len(jittered):
                time.sleep(interval_sec)
        return markers

    def tap_series(
        self,
        points: List[Tuple[int, int]],
        jitter_px: Optional[int] = None,
        interval_sec: float = 0.0,
        label_prefix: str = "burst_tap",
        chunk_size: int = 4,
    ) -> List[Tuple[int, int, str]]:
        """
        Birden fazla `(x, y)` noktasını yüksek hızda seri olarak gönderir.
        Hızlı modda (`interval_sec <= 0.12`) tek-JVM `tap_series_async` (PinchZoom --taps)
        motorunu kullanır; helper mevcut değilse parçalı `input tap` yedeğine düşer.
        """
        if not points:
            return []

        if self.simulation_mode:
            jittered = [self.apply_jitter(px, py, jitter_px=jitter_px) for px, py in points]
            markers = [(jx, jy, f"{label_prefix}{idx}") for idx, (jx, jy) in enumerate(jittered, start=1)]
            for jx, jy in jittered:
                self._advance_simulation_on_tap(jx, jy, label_prefix)
            if interval_sec > 0:
                time.sleep(min(0.10, interval_sec * len(jittered)))
            return markers

        if interval_sec <= 0.12:
            d_ms = max(FAST_DEPLOY_INTER_TAP_MS, int(round(interval_sec * 1000))) if interval_sec > 0 else FAST_DEPLOY_INTER_TAP_MS
            return self.tap_series_async(
                points,
                jitter_px=jitter_px,
                delay_ms=d_ms,
                hold_ms=FAST_DEPLOY_HOLD_MS,
                label_prefix=label_prefix,
            )

        jittered = [self.apply_jitter(px, py, jitter_px=jitter_px) for px, py in points]
        markers = [(jx, jy, f"{label_prefix}{idx}") for idx, (jx, jy) in enumerate(jittered, start=1)]
        return self._tap_series_fallback_shell(
            jittered, markers, interval_sec=interval_sec, label_prefix=label_prefix, chunk_size=chunk_size
        )

    def tap_button(
        self,
        button_name: str,
        jitter_px: Optional[int] = None,
        delay_after: bool = True,
        min_delay: Optional[float] = None,
        max_delay: Optional[float] = None,
        save_debug: bool = True,
        capture_after: bool = False,
        base_frame: Optional[np.ndarray] = None,
        hold_ms: int = FAST_DEPLOY_HOLD_MS,
    ) -> Tuple[int, int]:
        """`config.BUTTON_COORDS` içindeki isimli butona insanlaştırılmış tıklama yapar."""
        if button_name not in BUTTON_COORDS:
            raise KeyError(f"Bilinmeyen buton adı: {button_name}")
        bx, by = BUTTON_COORDS[button_name]
        jx, jy = self.tap(
            bx,
            by,
            jitter_px=jitter_px,
            delay_after=delay_after,
            min_delay=min_delay,
            max_delay=max_delay,
            label=button_name,
            save_debug=save_debug,
            capture_after=capture_after,
            base_frame=base_frame,
            hold_ms=hold_ms,
        )
        self._log(f"[Dokunma] '{button_name}' -> gönderilen koordinat: ({jx}, {jy})")
        return jx, jy

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 400,
        jitter_px: int = 8,
        delay_after: bool = True,
        min_delay: Optional[float] = None,
        max_delay: Optional[float] = None,
        label: str = "swipe",
        save_debug: bool = True,
        end_hold_ms: int = 0,
    ) -> None:
        """
        Başlangıç/bitiş koordinatlarına ve süreye ufak insanlaştırılmış sapmalar
        ekleyerek `scrcpy` / `adb shell input swipe` çalıştırır.
        `end_hold_ms > 0` verildiğinde parmak kalkmadan önce bitişte bekleyerek
        ivmesiz (zero-fling) liste kaydırması sağlar.
        """
        jx1, jy1 = self.apply_jitter(x1, y1, jitter_px=jitter_px)
        jx2, jy2 = self.apply_jitter(x2, y2, jitter_px=jitter_px)
        j_dur = max(140, int(duration_ms + random.uniform(-35, 45)))

        if save_debug and self._last_frame is not None:
            self.save_debug_frame(
                self._last_frame,
                tag=f"{label}_BEFORE",
                banner_text=f"SWIPE {label}: ({jx1},{jy1}) -> ({jx2},{jy2}) [{j_dur}ms, hold={end_hold_ms}ms]",
                vectors=[(jx1, jy1, jx2, jy2)],
            )

        if self.simulation_mode:
            if self._sim_index == 10 and y2 < y1:
                self._sim_index = 11
            if delay_after:
                self.human_sleep(
                    min_delay if min_delay is not None else 0.15,
                    max_delay if max_delay is not None else 0.25,
                )
            return

        self._send_swipe_backend(
            jx1,
            jy1,
            jx2,
            jy2,
            duration_ms=j_dur,
            label=label,
            end_hold_ms=max(0, int(end_hold_ms)),
        )

        if delay_after:
            self.human_sleep(
                min_delay if min_delay is not None else 0.26,
                max_delay if max_delay is not None else 0.42,
            )

    def _advance_simulation_on_tap(self, x: int, y: int, label: str = "") -> None:
        """Simülasyon modunda tıklanan butona göre kalibrasyon görselleri arasında geçiş sağlar."""
        if not self._sim_images:
            return
        cur = self._sim_index

        if label == "next_village":
            scout_indices = [0, 1, 2, 3, 4, 5, 17]
            if cur in scout_indices:
                pos = scout_indices.index(cur)
                self._sim_index = scout_indices[(pos + 1) % len(scout_indices)]
            else:
                self._sim_index = 0
        elif label == "return_home":
            self._sim_index = 9
        elif label == "builder_menu_open":
            self._sim_index = 10
        elif label == "builder_menu_close":
            self._sim_index = 9
        elif label in ("wall_upgrade_gold", "wall_upgrade_elixir", "wall_upgrade_ring") or label.startswith("wall_yukselt_"):
            self._sim_index = 13
        elif label == "wall_confirm_okay":
            self._sim_index = 9
        elif label == "home_attack":
            self._sim_index = 14
        elif label == "find_match":
            self._sim_index = 15
        elif label == "confirm_attack":
            self._sim_index = 16
        else:
            if cur == 11 and 1700 <= x <= 2280 and 300 <= y <= 680:
                self._sim_index = 12
            elif cur in (0, 1, 2, 3, 4, 5, 17) and y < 860:
                self._sim_index = 6

    def advance_simulation_step(self, target_index: Optional[int] = None) -> None:
        """Simülasyon karesini manuel veya zamanlayıcı sonrası ilerletir."""
        if not self._sim_images:
            return
        if target_index is not None:
            self._sim_index = max(0, min(len(self._sim_images) - 1, target_index))
        else:
            self._sim_index = (self._sim_index + 1) % len(self._sim_images)
