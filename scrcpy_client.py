#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen v2 - Headless scrcpy Video Akışı ve Düşük Gecikmeli Kontrol İstemcisi (scrcpy_client.py)
- Cihaz ekranını pencere açmadan (headless) arka planda H.264 video akışı (10–15 FPS, düşük bitrate,
  donanım hızlandırmalı MediaCodec) olarak doğrudan Python belleğine (RGB NumPy dizisi) aktarır.
- Son yakalanan kareyi iş parçacığı güvenli (thread-safe) şekilde bellekte tutarak `capture_screen()`
  çağrılarına disk/PNG darboğazı olmadan anlık (<50 ms, tipik <2 ms) yanıt verir.
- `scrcpy` kontrol soketi (TCP) üzerinden milisaniyelik gecikmeyle `tap`, `swipe`, `tap_series`
  ve `press_back` (KEYCODE_BACK) komutları gönderir.
- `scrcpy` durdurulduğunda veya Python kapandığında yerel süreç grubu, TCP soketleri ve ADB port
  yönlendirmesini temizleyerek zombi süreç kalmamasını garanti eder.
"""

from __future__ import annotations

import atexit
import collections
import hashlib
import os
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request
import weakref
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Deque, List, Optional, Sequence, Set, Tuple

import cv2
import numpy as np

try:
    import av  # type: ignore
except ImportError:  # pragma: no cover - PyAV kurulu değilse güvenli fallback tetiklenir
    av = None

from config import BASE_DIR, SCREEN_HEIGHT, SCREEN_WIDTH
from runtime_paths import find_bundled_binary, get_bundled_bin_dirs

# Resmi Genymobile/scrcpy v3.1 sunucu paketi (yalnızca sistemde scrcpy-server yoksa isteğe bağlı önbellek)
DEFAULT_SCRCPY_SERVER_VERSION = "3.1"
DEFAULT_SCRCPY_SERVER_URL = (
    f"https://github.com/Genymobile/scrcpy/releases/download/"
    f"v{DEFAULT_SCRCPY_SERVER_VERSION}/scrcpy-server-v{DEFAULT_SCRCPY_SERVER_VERSION}"
)
DEFAULT_SCRCPY_SERVER_SHA256 = (
    "958f0944a62f23b1f33a16e9eb14844c1a04b882ca175a738c16d23cb22b86c0"
)
REMOTE_SCRCPY_SERVER_JAR = "/data/local/tmp/lootingen_scrcpy_server.jar"

# scrcpy v2.x / v3.x Kontrol Mesajı Sabitleri
SC_CONTROL_MSG_TYPE_INJECT_KEYCODE = 0
SC_CONTROL_MSG_TYPE_INJECT_TOUCH_EVENT = 2

AMOTION_EVENT_ACTION_DOWN = 0
AMOTION_EVENT_ACTION_UP = 1
AMOTION_EVENT_ACTION_MOVE = 2

AKEY_EVENT_ACTION_DOWN = 0
AKEY_EVENT_ACTION_UP = 1
AKEYCODE_BACK = 4

# scrcpy POINTER_ID_GENERIC_FINGER = -2 (0xFFFFFFFFFFFFFFFE)
POINTER_ID_GENERIC_FINGER = -2
PACKET_FLAG_CONFIG = 1 << 63
PACKET_FLAG_KEYFRAME = 1 << 62
MAX_VALID_PACKET_SIZE = 32 * 1024 * 1024  # 32 MB güvenlik üst sınırı

# Aktif istemcilerin zombi süreç bırakmadan kapanması için zayıf referans kümesi
_ACTIVE_CLIENTS: "weakref.WeakSet[ScrcpyClient]" = weakref.WeakSet()
_ACTIVE_CLIENTS_LOCK = threading.Lock()


def _cleanup_all_clients() -> None:
    """Python çıkışında (atexit) açık kalmış tüm scrcpy istemcilerini temizce sonlandırır."""
    with _ACTIVE_CLIENTS_LOCK:
        clients = list(_ACTIVE_CLIENTS)
    for client in clients:
        try:
            client.stop()
        except Exception:
            pass


atexit.register(_cleanup_all_clients)


@dataclass
class ScrcpyConfig:
    """Headless scrcpy akış ve bağlantı yapılandırması."""

    max_fps: int = 15
    bit_rate: int = 2_000_000
    max_size: int = 0  # 0 = cihazın doğal çözünürlüğünü (2400x1080) birebir koru
    video_codec: str = "h264"
    control: bool = True
    connect_timeout_sec: float = 6.0
    first_frame_timeout_sec: float = 4.0
    allow_auto_download: bool = True
    server_path: str = ""


def _pick_free_local_port() -> int:
    """Localhost üzerinde boş bir geçici TCP portu seçer."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _recv_exact(sock: socket.socket, n_bytes: int) -> bytes:
    """TCP soketinden tam `n_bytes` bayt okur; bağlantı koparsa `ConnectionError` fırlatır."""
    buf = bytearray()
    while len(buf) < n_bytes:
        chunk = sock.recv(n_bytes - len(buf))
        if not chunk:
            raise ConnectionError("scrcpy socket EOF")
        buf.extend(chunk)
    return bytes(buf)


def _detect_server_version(server_path: Path) -> str:
    """
    Verilen `scrcpy-server` dosyasının tam sürüm dizesini (örn. '3.1', '2.7') tespit eder.
    1) Dosya adındaki `-vX.Y(.Z)` kalıbı
    2) Aynı kurulumdaki `scrcpy --version` çıktısı
    3) JAR içindeki `classes.dex` sabiti
    """
    m = re.search(r"v?(\d+\.\d+(?:\.\d+)?)", server_path.name)
    if m:
        return m.group(1)

    # Paketlenmiş veya sistemde eşlik eden `scrcpy` ikilisi varsa ondan kesin sürümü oku
    candidate_bins: List[str] = []
    scrcpy_names = ("scrcpy.exe", "scrcpy") if os.name == "nt" else ("scrcpy",)
    bundled_scrcpy = find_bundled_binary(scrcpy_names, executable_only=True)
    if bundled_scrcpy is not None:
        candidate_bins.append(str(bundled_scrcpy))
    for name in scrcpy_names:
        sib_same = server_path.parent / name
        if sib_same.is_file() and str(sib_same) not in candidate_bins:
            candidate_bins.append(str(sib_same))
    if server_path.parent.name == "scrcpy" and server_path.parent.parent.name == "share":
        for name in scrcpy_names:
            sib = server_path.parent.parent.parent / "bin" / name
            if sib.is_file() and str(sib) not in candidate_bins:
                candidate_bins.append(str(sib))
    which_bin = shutil.which("scrcpy")
    if which_bin and which_bin not in candidate_bins:
        candidate_bins.append(which_bin)

    for scrcpy_bin in candidate_bins:
        try:
            proc = subprocess.run(
                [scrcpy_bin, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=2.5,
                check=False,
            )
            out = (proc.stdout or b"").decode("utf-8", errors="replace")
            mv = re.search(r"scrcpy\s+(\d+\.\d+(?:\.\d+)?)", out)
            if mv:
                return mv.group(1)
        except Exception:
            pass

    # JAR/DEX içinden BuildConfig sürüm dizesini arama (yedek)
    try:
        with zipfile.ZipFile(server_path, "r") as zf:
            if "classes.dex" in zf.namelist():
                dex_bytes = zf.read("classes.dex")
                idx = dex_bytes.find(b"The server version (")
                if idx != -1:
                    # DEX string havuzunda yakın sürüm desenleri
                    for cand in re.findall(rb"\x00([23]\.\d{1,2}(?:\.\d{1,2})?)\x00", dex_bytes):
                        return cand.decode("ascii")
    except Exception:
        pass

    return DEFAULT_SCRCPY_SERVER_VERSION


def locate_scrcpy_server(
    explicit_path: str = "",
    allow_auto_download: bool = True,
    log_callback: Optional[Callable[[str], None]] = None,
) -> Optional[Tuple[Path, str]]:
    """
    Sistemde veya proje/önbellek dizininde `scrcpy-server` JAR dosyasını arar.
    Bulunamazsa ve `allow_auto_download=True` ise resmi Genymobile/scrcpy v3.1 sunucu
    dosyasını SHA-256 doğrulamasıyla `~/.cache/lootingen/` altına indirir.
    Dönüş: `(Path, version_str)` veya `None`.
    """
    candidates: List[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    env_path = os.environ.get("SCRCPY_SERVER_PATH", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())

    # Paketlenmiş `bin/` dizinleri ilk sırada taranır
    for bin_dir in get_bundled_bin_dirs():
        candidates.extend(
            [
                bin_dir / "scrcpy-server",
                bin_dir / "scrcpy-server.jar",
            ]
        )

    # Proje içi veya kullanıcı önbelleği
    cache_dir = Path.home() / ".cache" / "lootingen"
    cache_server = cache_dir / f"scrcpy-server-v{DEFAULT_SCRCPY_SERVER_VERSION}"
    candidates.extend(
        [
            BASE_DIR / "scrcpy-server",
            BASE_DIR / "bin" / "scrcpy-server",
            BASE_DIR / "bin" / "scrcpy-server.jar",
            cache_server,
        ]
    )

    # PATH üzerindeki `scrcpy` kurulumu (Homebrew / Linux / prebuilt zip)
    which_scrcpy = shutil.which("scrcpy")
    if which_scrcpy:
        bin_path = Path(which_scrcpy).resolve()
        candidates.extend(
            [
                bin_path.parent / "scrcpy-server",
                bin_path.parent.parent / "share" / "scrcpy" / "scrcpy-server",
            ]
        )

    # Yaygın macOS / Linux sistem konumları
    candidates.extend(
        [
            Path("/opt/homebrew/share/scrcpy/scrcpy-server"),
            Path("/usr/local/share/scrcpy/scrcpy-server"),
            Path("/usr/share/scrcpy/scrcpy-server"),
            Path("/usr/local/bin/scrcpy-server"),
        ]
    )

    for cand in candidates:
        try:
            if cand.is_file() and cand.stat().st_size > 16_384:
                return cand, _detect_server_version(cand)
        except OSError:
            continue

    if not allow_auto_download:
        return None

    # Resmi Genymobile/scrcpy v3.1 sunucu dosyasını SHA-256 doğrulamalı olarak önbelleğe indir
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        if log_callback:
            log_callback(
                f"[scrcpy] Sistemde scrcpy-server bulunamadı; resmi scrcpy-server v{DEFAULT_SCRCPY_SERVER_VERSION} "
                f"önbelleğe indiriliyor..."
            )
        req = urllib.request.Request(
            DEFAULT_SCRCPY_SERVER_URL,
            headers={"User-Agent": "Lootingen-v2/scrcpy-client"},
        )
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            payload = resp.read()
        digest = hashlib.sha256(payload).hexdigest()
        if digest != DEFAULT_SCRCPY_SERVER_SHA256:
            if log_callback:
                log_callback(
                    f"[scrcpy Uyarı] İndirilen scrcpy-server SHA-256 doğrulaması başarısız ({digest[:16]}...)."
                )
            return None
        tmp_fd, tmp_name = tempfile.mkstemp(prefix="scrcpy_srv_", dir=str(cache_dir))
        try:
            with os.fdopen(tmp_fd, "wb") as f:
                f.write(payload)
            os.replace(tmp_name, cache_server)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        if log_callback:
            log_callback(
                f"[scrcpy] Resmi scrcpy-server v{DEFAULT_SCRCPY_SERVER_VERSION} doğrulandı ({cache_server})."
            )
        return cache_server, DEFAULT_SCRCPY_SERVER_VERSION
    except Exception as exc:
        if log_callback:
            log_callback(f"[scrcpy Uyarı] scrcpy-server otomatik indirilemedi: {exc}")
        return None


class ScrcpyClient:
    """
    Headless `scrcpy` video akışı ve düşük gecikmeli kontrol soketi istemcisi.
    Arka planda tek bir daemon thread ile H.264 paketlerini PyAV üzerinden RGB NumPy
    dizisine çözer ve son kareyi lock-protected olarak RAM'de hazır tutar.
    """

    def __init__(
        self,
        adb_bin: str,
        device_serial: str,
        scrcpy_cfg: Optional[ScrcpyConfig] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        on_disconnect: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.adb_bin = adb_bin
        self.device_serial = device_serial
        self.scrcpy_cfg = scrcpy_cfg or ScrcpyConfig()
        self.log_callback = log_callback
        self.on_disconnect = on_disconnect

        self._lifecycle_lock = threading.Lock()
        self._ctrl_lock = threading.Lock()
        self._frame_cond = threading.Condition()

        self._running: bool = False
        self._stop_event = threading.Event()
        self._scid: str = ""
        self._local_port: int = 0
        self._server_proc: Optional[subprocess.Popen[bytes]] = None
        self._video_sock: Optional[socket.socket] = None
        self._control_sock: Optional[socket.socket] = None
        self._video_thread: Optional[threading.Thread] = None
        self._ctrl_drain_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None

        self._device_name: str = ""
        self._server_version: str = ""
        self._raw_frame_size: Tuple[int, int] = (SCREEN_WIDTH, SCREEN_HEIGHT)
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_frame_ts: float = 0.0
        self._frame_seq: int = 0
        self._frame_timestamps: Deque[float] = collections.deque(maxlen=40)
        self._decode_ms_window: Deque[float] = collections.deque(maxlen=30)
        self._last_error: str = ""
        self._server_stderr_lines: List[str] = []

    def _log(self, msg: str) -> None:
        if self.log_callback:
            try:
                self.log_callback(msg)
            except Exception:
                pass

    def _adb_base_cmd(self) -> List[str]:
        cmd = [self.adb_bin]
        if self.device_serial:
            cmd.extend(["-s", self.device_serial])
        return cmd

    def _run_adb(self, args: List[str], timeout_sec: float = 6.0) -> Tuple[int, str, str]:
        cmd = self._adb_base_cmd() + args
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_sec,
                check=False,
            )
            out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
            err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
            return int(proc.returncode), out, err
        except Exception as exc:
            return -1, "", str(exc)

    @property
    def is_running(self) -> bool:
        return self._running and not self._stop_event.is_set()

    @property
    def has_control(self) -> bool:
        return self.is_running and self._control_sock is not None

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def stream_fps(self) -> float:
        with self._frame_cond:
            ts = list(self._frame_timestamps)
        if len(ts) < 2:
            return 0.0
        span = ts[-1] - ts[0]
        if span <= 0.05:
            return 0.0
        return round((len(ts) - 1) / span, 1)

    @property
    def avg_decode_ms(self) -> float:
        with self._frame_cond:
            vals = list(self._decode_ms_window)
        if not vals:
            return 0.0
        return round(sum(vals) / len(vals), 2)

    @property
    def raw_frame_size(self) -> Tuple[int, int]:
        with self._frame_cond:
            return self._raw_frame_size

    @property
    def latest_frame_timestamp(self) -> float:
        """Son çözülen H.264 karenin monotonic zaman damgasını döndürür (henüz kare yoksa 0.0)."""
        with self._frame_cond:
            return float(self._latest_frame_ts)

    def seconds_since_last_frame(self) -> float:
        """Son taze karenin alınmasından bu yana geçen süreyi (sn) döndürür."""
        ts = self.latest_frame_timestamp
        if ts <= 0.0:
            return float("inf")
        return max(0.0, time.monotonic() - ts)

    def is_stream_stale(self, max_stale_sec: float = 7.0) -> bool:
        """
        Akış durduysa, sunucu süreci kapandıysa veya `max_stale_sec` (varsayılan 7.0 sn)
        boyunca hiç taze kare gelmediyse True döndürür.
        """
        if not self.is_running:
            return True
        if self._server_proc is not None and self._server_proc.poll() is not None:
            return True
        return self.seconds_since_last_frame() >= max(1.0, float(max_stale_sec))

    @staticmethod
    def _normalize_landscape_rgb(rgb: np.ndarray) -> np.ndarray:
        """Çözülen RGB kareyi OCR/kalibrasyonla birebir uyumlu `(1080, 2400, 3)` yatay formata getirir."""
        h, w = rgb.shape[:2]
        if h > w:
            rgb = cv2.rotate(rgb, cv2.ROTATE_90_COUNTERCLOCKWISE)
            h, w = rgb.shape[:2]
        if (w, h) != (SCREEN_WIDTH, SCREEN_HEIGHT):
            rgb = cv2.resize(rgb, (SCREEN_WIDTH, SCREEN_HEIGHT), interpolation=cv2.INTER_AREA)
        return np.ascontiguousarray(rgb)

    def start(self) -> Tuple[bool, str]:
        """
        Headless `scrcpy-server` sürecini başlatır, video/kontrol soketlerini bağlar ve
        ilk RGB kare belleğe gelene kadar bekler.
        """
        with self._lifecycle_lock:
            if self.is_running and self._latest_frame is not None:
                return True, f"scrcpy v{self._server_version} zaten aktif"

            if av is None:
                self._last_error = "PyAV (av) kütüphanesi kurulu değil"
                return False, self._last_error

            located = locate_scrcpy_server(
                explicit_path=self.scrcpy_cfg.server_path,
                allow_auto_download=self.scrcpy_cfg.allow_auto_download,
                log_callback=self._log,
            )
            if located is None:
                self._last_error = "scrcpy-server dosyası bulunamadı"
                return False, self._last_error

            server_path, server_version = located
            self._server_version = server_version

            # Cihaza sunucu JAR dosyasını yükle ve Android 11+ ART kuralına göre salt-okunur (444) yap
            rc_push, out_push, err_push = self._run_adb(
                ["push", str(server_path), REMOTE_SCRCPY_SERVER_JAR],
                timeout_sec=8.0,
            )
            if rc_push != 0:
                self._last_error = f"scrcpy-server cihaza yüklenemedi: {err_push or out_push}"
                return False, self._last_error

            self._run_adb(["shell", "chmod", "444", REMOTE_SCRCPY_SERVER_JAR], timeout_sec=4.0)

            # Sürüm uyuşmazlığı durumunda sunucunun bildirdiği gerçek sürümle 1 kez otomatik yeniden dene
            for attempt in range(2):
                ok, reason = self._start_session_locked(self._server_version)
                if ok:
                    with _ACTIVE_CLIENTS_LOCK:
                        _ACTIVE_CLIENTS.add(self)
                    return True, reason

                # Hata çıktısında sunucunun gerçek sürümü bildirildiyse yakalayıp tekrar dene
                joined_err = "\n".join(self._server_stderr_lines) + "\n" + reason
                mv = re.search(r"server version \(([^)]+)\) does not match", joined_err)
                if attempt == 0 and mv and mv.group(1).strip() != self._server_version:
                    detected = mv.group(1).strip()
                    from config import config as app_config
                    from i18n import tr

                    self._log(
                        tr(
                            app_config.get_language(),
                            "scrcpy_log_version_detected",
                            detected=detected,
                        )
                    )
                    self._server_version = detected
                    continue
                self._last_error = reason
                return False, reason

            return False, self._last_error

    def _start_session_locked(self, version: str) -> Tuple[bool, str]:
        """Tek bir scrcpy sunucu oturumunu başlatıp soket el sıkışmasını tamamlar."""
        self._cleanup_resources_locked()
        self._stop_event.clear()
        self._server_stderr_lines.clear()

        with self._frame_cond:
            self._latest_frame = None
            self._latest_frame_ts = 0.0
            self._frame_seq = 0
            self._frame_timestamps.clear()
            self._decode_ms_window.clear()

        # Rastgele 31-bit scid (eski oturum soketleriyle çakışmayı önler)
        scid_int = secrets.randbits(31)
        self._scid = f"{scid_int:08x}"
        self._local_port = _pick_free_local_port()

        rc_fwd, out_fwd, err_fwd = self._run_adb(
            ["forward", f"tcp:{self._local_port}", f"localabstract:scrcpy_{self._scid}"],
            timeout_sec=5.0,
        )
        if rc_fwd != 0:
            self._cleanup_resources_locked()
            return False, f"ADB port yönlendirme başarısız: {err_fwd or out_fwd}"

        max_fps = max(5, min(60, int(self.scrcpy_cfg.max_fps)))
        bit_rate = max(250_000, int(self.scrcpy_cfg.bit_rate))
        max_size = max(0, int(self.scrcpy_cfg.max_size))
        control_flag = "true" if self.scrcpy_cfg.control else "false"

        server_shell_cmd = (
            f"CLASSPATH={REMOTE_SCRCPY_SERVER_JAR} "
            f"app_process / com.genymobile.scrcpy.Server {version} "
            f"scid={self._scid} "
            f"log_level=warn "
            f"tunnel_forward=true "
            f"video=true "
            f"audio=false "
            f"control={control_flag} "
            f"video_codec={self.scrcpy_cfg.video_codec} "
            f"max_fps={max_fps} "
            f"video_bit_rate={bit_rate} "
            f"max_size={max_size} "
            f"send_device_meta=true "
            f"send_codec_meta=true "
            f"send_frame_meta=true "
            f"raw_stream=false "
            f"stay_awake=false "
            f"power_off_on_close=false "
            f"cleanup=true"
        )

        try:
            self._server_proc = subprocess.Popen(
                self._adb_base_cmd() + ["shell", server_shell_cmd],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except Exception as exc:
            self._cleanup_resources_locked()
            return False, f"scrcpy sunucu süreci başlatılamadı: {exc}"

        self._stderr_thread = threading.Thread(
            target=self._read_server_output_loop,
            args=(self._server_proc,),
            name=f"scrcpy-log-{self._scid[:6]}",
            daemon=True,
        )
        self._stderr_thread.start()

        # Video + kontrol soketlerini bağla (sunucu soketi dinlemeye başlayana kadar kısa yeniden deneme)
        video_sock, control_sock, conn_err = self._connect_sockets_with_retry(
            timeout_sec=self.scrcpy_cfg.connect_timeout_sec,
            need_control=self.scrcpy_cfg.control,
        )
        if video_sock is None:
            self._cleanup_resources_locked()
            return False, conn_err or "scrcpy video soketi bağlanamadı"

        self._video_sock = video_sock
        self._control_sock = control_sock

        # Video akışı üst bilgilerini oku (64B cihaz adı + 12B codec/boyut)
        try:
            self._video_sock.settimeout(self.scrcpy_cfg.connect_timeout_sec)
            raw_dev_name = _recv_exact(self._video_sock, 64)
            self._device_name = raw_dev_name.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()

            codec_meta = _recv_exact(self._video_sock, 12)
            codec_id_raw, vid_w, vid_h = struct.unpack(">4sII", codec_meta)
            codec_str = codec_id_raw.decode("ascii", errors="replace").strip("\x00")
            if vid_w > 0 and vid_h > 0:
                with self._frame_cond:
                    self._raw_frame_size = (int(vid_w), int(vid_h))
            if codec_str and codec_str.lower() != "h264":
                self._cleanup_resources_locked()
                return False, f"Beklenmeyen scrcpy video codec: {codec_str}"
            self._video_sock.settimeout(5.0)
        except Exception as exc:
            self._cleanup_resources_locked()
            return False, f"scrcpy akış el sıkışması başarısız: {exc}"

        self._running = True

        # Kontrol soketinden cihaz->istemci mesajlarını tüketen hafif thread (TCP buffer dolmasın)
        if self._control_sock is not None:
            self._ctrl_drain_thread = threading.Thread(
                target=self._control_drain_loop,
                args=(self._control_sock,),
                name=f"scrcpy-ctrl-{self._scid[:6]}",
                daemon=True,
            )
            self._ctrl_drain_thread.start()

        # Arka plan H.264 -> RGB NumPy çözücü thread'i başlat
        self._video_thread = threading.Thread(
            target=self._video_decode_loop,
            args=(self._video_sock,),
            name=f"scrcpy-vid-{self._scid[:6]}",
            daemon=True,
        )
        self._video_thread.start()

        # İlk RGB kare RAM'e düşene kadar bekle (akışın gerçekten çalıştığını doğrula)
        first_frame = self.get_latest_frame(timeout_sec=self.scrcpy_cfg.first_frame_timeout_sec)
        if first_frame is None:
            detail = self._last_error or (
                self._server_stderr_lines[-1] if self._server_stderr_lines else "ilk kare zaman aşımı"
            )
            self._cleanup_resources_locked()
            return False, f"scrcpy ilk kare alınamadı ({detail})"

        rw, rh = self.raw_frame_size
        ctrl_txt = "video+kontrol" if self._control_sock is not None else "sadece-video"
        return (
            True,
            f"scrcpy v{version} aktif ({self._device_name or self.device_serial}, "
            f"{rw}x{rh} @ {max_fps}fps, {ctrl_txt})",
        )

    def _connect_sockets_with_retry(
        self,
        timeout_sec: float,
        need_control: bool,
    ) -> Tuple[Optional[socket.socket], Optional[socket.socket], str]:
        """
        `tunnel_forward=true` kipinde `scrcpy-server` yerel abstract soketini açana kadar
        kısa aralıklarla bağlanır ve video soketindeki 1 baytlık `dummy` baytı doğrular.
        """
        deadline = time.monotonic() + max(1.5, float(timeout_sec))
        last_err = ""

        while time.monotonic() < deadline and not self._stop_event.is_set():
            if self._server_proc is not None and self._server_proc.poll() is not None:
                rc = self._server_proc.returncode
                err_tail = " | ".join(self._server_stderr_lines[-3:]).strip()
                return None, None, f"scrcpy sunucusu erken kapandı (rc={rc}): {err_tail}"

            vsock: Optional[socket.socket] = None
            csock: Optional[socket.socket] = None
            try:
                vsock = socket.create_connection(("127.0.0.1", self._local_port), timeout=1.0)
                vsock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                vsock.settimeout(0.8)
                # tunnel_forward=true iken ilk sokette sunucu hazır olunca 1 bayt 0x00 gönderir
                dummy = vsock.recv(1)
                if not dummy:
                    vsock.close()
                    time.sleep(0.08)
                    continue

                if need_control:
                    csock = socket.create_connection(("127.0.0.1", self._local_port), timeout=1.5)
                    csock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

                return vsock, csock, ""
            except (OSError, socket.timeout) as exc:
                last_err = str(exc)
                for s in (csock, vsock):
                    if s is not None:
                        try:
                            s.close()
                        except Exception:
                            pass
                time.sleep(0.08)

        return None, None, f"scrcpy soket bağlantı zaman aşımı: {last_err}"

    def _read_server_output_loop(self, proc: subprocess.Popen[bytes]) -> None:
        """Sunucu stdout/stderr çıktısını arka planda okuyarak pipe tıkanmasını önler."""
        stream = proc.stdout
        if stream is None:
            return
        try:
            for raw_line in iter(stream.readline, b""):
                line = raw_line.decode("utf-8", errors="replace").strip()
                if line:
                    self._server_stderr_lines.append(line)
                    if len(self._server_stderr_lines) > 30:
                        self._server_stderr_lines = self._server_stderr_lines[-30:]
                    if "ERROR:" in line:
                        self._last_error = line
        except Exception:
            pass

    def _control_drain_loop(self, ctrl_sock: socket.socket) -> None:
        """Cihazdan kontrol soketine gelen pano/ACK mesajlarını tüketerek soketi sağlıklı tutar."""
        try:
            ctrl_sock.settimeout(2.0)
            while not self._stop_event.is_set() and self._running:
                try:
                    data = ctrl_sock.recv(4096)
                    if not data:
                        break
                except socket.timeout:
                    continue
        except Exception:
            pass

    def _video_decode_loop(self, video_sock: socket.socket) -> None:
        """
        H.264 akış paketlerini (12B başlık + NAL verisi) sürekli okuyup PyAV ile RAM'de
        RGB NumPy dizisine çözer ve en son kareyi thread-safe tamponda günceller.
        """
        disconnect_reason = ""
        try:
            codec = av.CodecContext.create("h264", "r")
            codec.thread_type = "AUTO"
            pending_config = b""

            while not self._stop_event.is_set() and self._running:
                try:
                    hdr = _recv_exact(video_sock, 12)
                except socket.timeout:
                    # Statik ekranda Android encoder yeni paket göndermeyebilir; süreç canlıysa bekle
                    if self._server_proc is not None and self._server_proc.poll() is not None:
                        disconnect_reason = f"scrcpy sunucusu kapandı (rc={self._server_proc.returncode})"
                        break
                    continue

                pts_flags, pkt_size = struct.unpack(">QI", hdr)
                if pkt_size == 0 or pkt_size > MAX_VALID_PACKET_SIZE:
                    disconnect_reason = f"Geçersiz scrcpy paket boyutu ({pkt_size})"
                    break

                payload = _recv_exact(video_sock, pkt_size)
                if pts_flags & PACKET_FLAG_CONFIG:
                    pending_config = payload
                    continue

                if pending_config:
                    payload = pending_config + payload
                    pending_config = b""

                t0 = time.perf_counter()
                try:
                    pkt = av.Packet(payload)
                    frames = codec.decode(pkt)
                except Exception:
                    # Hatalı tekil paket akışı çökertmesin; bir sonraki keyframe ile toparlanır
                    continue

                if not frames:
                    continue

                frame = frames[-1]
                rgb = frame.to_ndarray(format="rgb24")
                raw_w, raw_h = int(frame.width), int(frame.height)
                norm_rgb = self._normalize_landscape_rgb(rgb)
                decode_ms = (time.perf_counter() - t0) * 1000.0
                now_mono = time.monotonic()

                with self._frame_cond:
                    self._raw_frame_size = (raw_w, raw_h)
                    self._latest_frame = norm_rgb
                    self._latest_frame_ts = now_mono
                    self._frame_seq += 1
                    self._frame_timestamps.append(now_mono)
                    self._decode_ms_window.append(decode_ms)
                    self._frame_cond.notify_all()
        except Exception as exc:
            if not self._stop_event.is_set():
                disconnect_reason = str(exc)
        finally:
            was_unexpected = self._running and not self._stop_event.is_set()
            self._running = False
            with self._frame_cond:
                self._frame_cond.notify_all()
            if was_unexpected:
                self._last_error = disconnect_reason or "scrcpy video akışı koptu"
                if self.on_disconnect:
                    try:
                        self.on_disconnect(self._last_error)
                    except Exception:
                        pass

    def get_latest_frame(
        self,
        timeout_sec: float = 0.25,
        min_timestamp: Optional[float] = None,
        copy: bool = True,
    ) -> Optional[np.ndarray]:
        """
        Bellekte tutulan son ekran karesini (1080, 2400, 3 RGB) thread-safe olarak döndürür.
        - `min_timestamp` verilmezse ve bellekte kare hazırsa beklemeksizin (<2 ms) döndürür.
        - `min_timestamp` verilirse (örn. zoom veya dokunma sonrası taze kare isteği), en fazla
          `timeout_sec` kadar daha yeni bir kare bekler; ekran statikse mevcut son kareyi döndürür.
        """
        deadline = time.monotonic() + max(0.0, float(timeout_sec))
        with self._frame_cond:
            while True:
                has_frame = self._latest_frame is not None
                if has_frame:
                    if min_timestamp is None or self._latest_frame_ts >= min_timestamp:
                        return self._latest_frame.copy() if copy else self._latest_frame
                if not self._running or self._stop_event.is_set():
                    if has_frame and min_timestamp is not None:
                        return self._latest_frame.copy() if copy else self._latest_frame
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    if has_frame:
                        return self._latest_frame.copy() if copy else self._latest_frame
                    return None
                self._frame_cond.wait(timeout=min(remaining, 0.05))

    # ========================================================================
    # DÜŞÜK GECİKMELİ KONTROL SOKETİ (TOUCH / SWIPE / KEYCODE)
    # ========================================================================
    def _map_logical_to_stream_coords(self, x: int, y: int) -> Tuple[int, int, int, int]:
        """
        Lootingen'in `(2400x1080)` yatay koordinatlarını aktif `scrcpy` video akışının
        `(raw_w, raw_h)` boyutuna eşler.
        Doğal yatay oyun ekranında (`2400x1080`) birebir 1:1 dönüşüm yapılır.
        """
        raw_w, raw_h = self.raw_frame_size
        if raw_w <= 0 or raw_h <= 0:
            raw_w, raw_h = SCREEN_WIDTH, SCREEN_HEIGHT

        cx = max(0, min(SCREEN_WIDTH - 1, int(x)))
        cy = max(0, min(SCREEN_HEIGHT - 1, int(y)))

        if raw_w >= raw_h:
            if raw_w == SCREEN_WIDTH and raw_h == SCREEN_HEIGHT:
                return cx, cy, raw_w, raw_h
            sx = int(round(cx * (raw_w / float(SCREEN_WIDTH))))
            sy = int(round(cy * (raw_h / float(SCREEN_HEIGHT))))
            return max(0, min(raw_w - 1, sx)), max(0, min(raw_h - 1, sy)), raw_w, raw_h

        # Dikey (portrait) akış -> ROTATE_90_COUNTERCLOCKWISE tersi:
        # rotated(x, y) = (orig_y, orig_w - 1 - orig_x) => orig_x = orig_w - 1 - y, orig_y = x
        scaled_lx = cx * (raw_h / float(SCREEN_WIDTH))
        scaled_ly = cy * (raw_w / float(SCREEN_HEIGHT))
        ox = int(round((raw_w - 1) - scaled_ly))
        oy = int(round(scaled_lx))
        return max(0, min(raw_w - 1, ox)), max(0, min(raw_h - 1, oy)), raw_w, raw_h

    def _send_control_bytes(self, payload: bytes) -> bool:
        with self._ctrl_lock:
            sock = self._control_sock
            if sock is None or not self.is_running:
                return False
            try:
                sock.sendall(payload)
                return True
            except OSError as exc:
                self._last_error = f"scrcpy kontrol soketi yazma hatası: {exc}"
                return False

    def _inject_touch(
        self,
        action: int,
        x: int,
        y: int,
        pointer_id: int = POINTER_ID_GENERIC_FINGER,
    ) -> bool:
        sx, sy, sw, sh = self._map_logical_to_stream_coords(x, y)
        pressure = 0xFFFF if action in (AMOTION_EVENT_ACTION_DOWN, AMOTION_EVENT_ACTION_MOVE) else 0
        pkt = struct.pack(
            ">BBqiiHHHII",
            SC_CONTROL_MSG_TYPE_INJECT_TOUCH_EVENT,
            action,
            pointer_id,
            sx,
            sy,
            sw,
            sh,
            pressure,
            0,
            0,
        )
        return self._send_control_bytes(pkt)

    def tap(self, x: int, y: int, hold_ms: int = 36) -> bool:
        """Kontrol soketi üzerinden milisaniyelik tekil dokunma (DOWN -> hold -> UP) gönderir."""
        if not self.has_control:
            return False
        if not self._inject_touch(AMOTION_EVENT_ACTION_DOWN, x, y):
            return False
        if hold_ms > 0:
            time.sleep(max(0.008, min(0.25, hold_ms / 1000.0)))
        return self._inject_touch(AMOTION_EVENT_ACTION_UP, x, y)

    def tap_series(
        self,
        points: Sequence[Tuple[int, int]],
        hold_ms: int = 36,
        delay_ms: int = 12,
        slot_pause_indices: Optional[Set[int]] = None,
        slot_pause_ms: int = 85,
        per_gap_delays_ms: Optional[Sequence[int]] = None,
    ) -> bool:
        """Kontrol soketi üzerinden ardışık dokunma dizisini JVM/shell başlatmadan gönderir."""
        if not self.has_control or not points:
            return False
        pause_set = slot_pause_indices or set()
        h_sec = max(0.008, int(hold_ms) / 1000.0)
        d_sec = max(0.0, int(delay_ms) / 1000.0)
        s_sec = max(0.0, int(slot_pause_ms) / 1000.0)

        for idx, (px, py) in enumerate(points):
            if not self._inject_touch(AMOTION_EVENT_ACTION_DOWN, px, py):
                return False
            time.sleep(h_sec)
            if not self._inject_touch(AMOTION_EVENT_ACTION_UP, px, py):
                return False
            if idx + 1 < len(points):
                if idx in pause_set and s_sec > 0:
                    time.sleep(s_sec)
                elif per_gap_delays_ms is not None and idx < len(per_gap_delays_ms):
                    gap_sec = max(0.0, int(per_gap_delays_ms[idx]) / 1000.0)
                    if gap_sec > 0:
                        time.sleep(gap_sec)
                elif d_sec > 0:
                    time.sleep(d_sec)
        return True

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 350,
        end_hold_ms: int = 0,
    ) -> bool:
        """
        Kontrol soketi üzerinden pürüzsüz enterpolasyonlu kaydırma (swipe) gönderir.
        `end_hold_ms > 0` verildiğinde (örn. 140–180 ms), parmağı kaldırmadan önce bitiş
        noktasında sabit tutarak Android VelocityTracker ivmesini sıfırlar (zero-fling).
        """
        if not self.has_control:
            return False
        dur_ms = max(80, int(duration_ms))
        steps = max(12, min(48, dur_ms // 16))
        step_sec = (dur_ms / 1000.0) / steps

        if not self._inject_touch(AMOTION_EVENT_ACTION_DOWN, x1, y1):
            return False
        for i in range(1, steps + 1):
            t = i / float(steps)
            ix = int(round(x1 + (x2 - x1) * t))
            iy = int(round(y1 + (y2 - y1) * t))
            time.sleep(step_sec)
            if not self._inject_touch(AMOTION_EVENT_ACTION_MOVE, ix, iy):
                return False

        hold_ms = max(0, int(end_hold_ms))
        if hold_ms > 0:
            # Bitiş noktasında parmağı sabit tutup ara MOVE örnekleri göndererek fling ivmesini sıfırla
            hold_sec = min(0.50, hold_ms / 1000.0)
            half_sec = hold_sec / 2.0
            time.sleep(half_sec)
            if not self._inject_touch(AMOTION_EVENT_ACTION_MOVE, x2, y2):
                return False
            time.sleep(hold_sec - half_sec)
            if not self._inject_touch(AMOTION_EVENT_ACTION_MOVE, x2, y2):
                return False

        return self._inject_touch(AMOTION_EVENT_ACTION_UP, x2, y2)

    def press_back(self) -> bool:
        """Kontrol soketi üzerinden Android Geri (`KEYCODE_BACK=4`) tuşunu gönderir."""
        if not self.has_control:
            return False
        down_pkt = struct.pack(
            ">BBIII",
            SC_CONTROL_MSG_TYPE_INJECT_KEYCODE,
            AKEY_EVENT_ACTION_DOWN,
            AKEYCODE_BACK,
            0,
            0,
        )
        up_pkt = struct.pack(
            ">BBIII",
            SC_CONTROL_MSG_TYPE_INJECT_KEYCODE,
            AKEY_EVENT_ACTION_UP,
            AKEYCODE_BACK,
            0,
            0,
        )
        if not self._send_control_bytes(down_pkt):
            return False
        time.sleep(0.015)
        return self._send_control_bytes(up_pkt)

    # ========================================================================
    # TEMİZ KAPATMA (ZOMBİ SÜREÇ GARANTİSİ)
    # ========================================================================
    def stop(self) -> None:
        """Tüm soket, thread, ADB port yönlendirme ve sunucu süreçlerini temizce sonlandırır."""
        with self._lifecycle_lock:
            self._cleanup_resources_locked()
        with _ACTIVE_CLIENTS_LOCK:
            _ACTIVE_CLIENTS.discard(self)

    def _cleanup_resources_locked(self) -> None:
        self._stop_event.set()
        self._running = False

        # 1. Soketleri kapat (bekleyen recv/sendall çağrılarını anında uyandırır)
        for sock_attr in ("_video_sock", "_control_sock"):
            sock = getattr(self, sock_attr, None)
            setattr(self, sock_attr, None)
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    sock.close()
                except Exception:
                    pass

        with self._frame_cond:
            self._frame_cond.notify_all()

        # 2. Yerel `adb shell ... scrcpy.Server` süreç grubunu temizce sonlandır
        proc = self._server_proc
        self._server_proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    except Exception:
                        proc.terminate()
                    try:
                        proc.wait(timeout=1.2)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                        except Exception:
                            proc.kill()
                        try:
                            proc.wait(timeout=0.8)
                        except Exception:
                            pass
            except Exception:
                pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass

        # 3. ADB port yönlendirmesini kaldır
        port = self._local_port
        self._local_port = 0
        if port > 0:
            self._run_adb(["forward", "--remove", f"tcp:{port}"], timeout_sec=3.0)

        # 4. Arka plan thread'lerini kısa timeout ile bekle
        cur_thread = threading.current_thread()
        for t_attr in ("_video_thread", "_ctrl_drain_thread", "_stderr_thread"):
            thr = getattr(self, t_attr, None)
            setattr(self, t_attr, None)
            if thr is not None and thr is not cur_thread and thr.is_alive():
                try:
                    thr.join(timeout=1.0)
                except Exception:
                    pass
