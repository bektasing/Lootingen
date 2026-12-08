#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lootingen - Dinamik Eşikli & Toplu ("Bütçe Bitene Kadar") Duvar Yükseltme Modülü (wall_upgrader.py)
`auto_wall_upgrade` anahtarı açık olduğunda:
1) Ana köydeki Altın / İksir miktarını panelden ayarlanan milyon cinsindeki başlangıç eşiği
   (`wall_upgrade_threshold_millions`, varsayılan 20M) ile karşılaştırır ve tek kare OCR
   hatalarına karşı ardışık 2 kare doğrulaması uygular.
2) Eşik doğrulandığında ve boş inşaatçı varsa İnşaatçı Menüsünü 1 kez açar ve listede
   karşılanabilir (beyaz fiyatlı) 'Duvar x ...' satırını maliyetiyle birlikte okur.
3) Okunan duvar maliyetini hesaba katarak mevcut Altın/İksir bütçesi elverdiğince ve
   `max_walls_per_batch` (varsayılan 10) üst sınırına kadar toplu duvar basar.
4) Ardışık başarısız tıklama, okunamayan maliyet, boş inşaatçı kalmaması veya kaynak
   yetersizliği durumunda döngüyü güvenli şekilde kapatıp saldırı akışına geri döner.
"""

import random
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from adb_controller import ADBController
from i18n import tr
from config import (
    BUILDER_MENU_MAX_SCROLLS,
    BUILDER_MENU_SAFE_X_CENTER,
    BUILDER_MENU_SAFE_X_MAX,
    BUILDER_MENU_SAFE_X_MIN,
    BUILDER_MENU_SWIPE_UP,
    BUTTON_COORDS,
    CROP_BOXES,
    WALL_LIST_STABLE_DIFF_MAX,
    WALL_MAX_CONSECUTIVE_FAILURES,
    WALL_MENU_REOPEN_MAX_ATTEMPTS,
    WALL_ONAYLA_TEMPLATE_THRESHOLD,
    WALL_POST_CONFIRM_SETTLE_MAX_SEC,
    WALL_POST_CONFIRM_SETTLE_MIN_SEC,
    WALL_SCROLL_DURATION_MAX_MS,
    WALL_SCROLL_DURATION_MIN_MS,
    WALL_SCROLL_END_HOLD_MAX_MS,
    WALL_SCROLL_END_HOLD_MIN_MS,
    WALL_SCROLL_SETTLE_MAX_SEC,
    WALL_SCROLL_SETTLE_MIN_SEC,
    WALL_STATE_WAIT_TIMEOUT_SEC,
    WALL_STEP_MAX_CLEAN_RETRIES,
    WALL_TAP_HOLD_MAX_MS,
    WALL_TAP_HOLD_MIN_MS,
    WALL_UI_ANIM_WAIT_MAX_SEC,
    WALL_UI_ANIM_WAIT_MIN_SEC,
    WALL_VERIFY_MAX_POLL_ATTEMPTS,
    WALL_VERIFY_POLL_INTERVAL_MAX_SEC,
    WALL_VERIFY_POLL_INTERVAL_MIN_SEC,
    WALL_VERIFY_POLL_TIMEOUT_SEC,
    WALL_YUKSELT_TEMPLATE_THRESHOLD,
    ConfigManager,
    config,
)
from reader import GameReader


class WallUpgrader:
    """Ana köyde dinamik eşik doğrulaması ve bütçe bitene kadar toplu duvar basma yöneticisi."""

    def __init__(
        self,
        adb: ADBController,
        reader: GameReader,
        cfg: ConfigManager = config,
        log_callback: Optional[Callable[[str], None]] = None,
        on_wall_upgraded: Optional[Callable[[str, int, int], None]] = None,
    ) -> None:
        self.adb = adb
        self.reader = reader
        self.cfg = cfg
        self.log_callback = log_callback
        self.on_wall_upgraded = on_wall_upgraded
        self.last_frame: Optional[np.ndarray] = None
        self.last_batch_summary: Dict[str, Any] = {}

    def _lang(self) -> str:
        return self.cfg.get_language()

    def _t(self, key: str, /, **kwargs: Any) -> str:
        return tr(self._lang(), key, **kwargs)

    def _res_display(self, label_or_key: str) -> str:
        low = str(label_or_key).strip().lower()
        if low in ("gold", "altın", "altin"):
            return self._t("res_gold")
        if low in ("elixir", "iksir", "İksir"):
            return self._t("res_elixir")
        return str(label_or_key)

    def _log(self, message: str) -> None:
        if self.log_callback:
            self.log_callback(message)

    @staticmethod
    def _fmt_m(value: int) -> str:
        """Kaynak miktarını sade milyon/bin biçiminde formatlar (örn. 14_000_000 -> '14.0M')."""
        v = max(0, int(value))
        if v >= 1_000_000:
            return f"{v / 1_000_000:.1f}M"
        if v >= 1_000:
            return f"{v / 1_000:.0f}K"
        return str(v)

    def choose_upgrade_resource(
        self,
        gold: int,
        elixir: int,
        min_required: Optional[int] = None,
    ) -> Optional[Tuple[str, str, str]]:
        """
        Mevcut Altın ve İksir miktarını belirtilen eşik (`min_required`, yoksa paneldeki
        `wall_upgrade_threshold`) ile karşılaştırır.
        Eşik geçildiyse (etiket, kaynak_anahtarı, varsayılan_buton_adı) döndürür;
        geçilmediyse None döner.
        """
        required = (
            int(min_required)
            if min_required is not None
            else self.cfg.get_wall_upgrade_threshold()
        )
        pref = str(self.cfg.get("wall_resource_pref", "both"))

        gold_ok = gold >= required and pref in ("both", "gold")
        elixir_ok = elixir >= required and pref in ("both", "elixir")

        if gold_ok and elixir_ok:
            if gold >= elixir:
                return ("Altın", "gold", "wall_upgrade_gold")
            return ("İksir", "elixir", "wall_upgrade_elixir")
        if gold_ok:
            return ("Altın", "gold", "wall_upgrade_gold")
        if elixir_ok:
            return ("İksir", "elixir", "wall_upgrade_elixir")
        return None

    @staticmethod
    def _tap_hold_ms() -> int:
        """`scrcpy` kontrol soketi için güvenilir duvar UI basılı tutma süresi (32–42 ms)."""
        return random.randint(WALL_TAP_HOLD_MIN_MS, WALL_TAP_HOLD_MAX_MS)

    @staticmethod
    def _compute_safe_builder_scroll_coords() -> Tuple[int, int, int, int, int, int]:
        """
        İnşaatçı öneri açılır listesinin kenarlarından uzak güvenli iç ekseni boyunca
        kontrollü, yavaş ve momentumsuz (drag-hold) dikey kaydırma koordinatlarını üretir.
        Dönüş: (x1, y1, x2, y2, duration_ms, end_hold_ms)
        """
        _, sy1, _, sy2, _ = BUILDER_MENU_SWIPE_UP
        # X eksenini liste gövdesinin güvenli orta şeridine [1860..2140] kilitle (sx1 == sx2)
        base_x = BUILDER_MENU_SAFE_X_CENTER + random.randint(-8, 8)
        safe_x = max(BUILDER_MENU_SAFE_X_MIN, min(BUILDER_MENU_SAFE_X_MAX, base_x))
        # Y1/Y2 değerlerini liste gövdesi içinde (y=85..940) emniyet payıyla tut
        safe_y1 = max(220, min(860, int(sy1) + random.randint(-6, 6)))
        safe_y2 = max(180, min(safe_y1 - 360, int(sy2) + random.randint(-6, 6)))
        scroll_dur = random.randint(WALL_SCROLL_DURATION_MIN_MS, WALL_SCROLL_DURATION_MAX_MS)
        scroll_end_hold = random.randint(WALL_SCROLL_END_HOLD_MIN_MS, WALL_SCROLL_END_HOLD_MAX_MS)
        return safe_x, safe_y1, safe_x, safe_y2, scroll_dur, scroll_end_hold

    def _reopen_builder_menu_after_exit(
        self,
        frame: Optional[np.ndarray],
        cur_state: str,
        attempt: int,
        max_attempts: int,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[Optional[np.ndarray], str, bool]:
        """
        Kaydırma sırasında inşaatçı açılır menüsü istemsiz kapandıysa (HOME_VILLAGE veya
        yanlış bina seçimi) güvenli temizleme yapıp inşaatçı ikonuna tekrar basarak menüyü
        yeniden açar.
        """
        self._log(
            self._t(
                "wall_log_menu_closed_reopen",
                state=cur_state,
                attempt=attempt,
                max_attempts=max_attempts,
            )
        )
        cur = frame
        if cur_state != "HOME_VILLAGE":
            self.adb.tap_button(
                "safe_grass_tap",
                delay_after=False,
                save_debug=False,
                base_frame=cur,
                hold_ms=self._tap_hold_ms(),
            )
            grass_ts = time.monotonic()
            if self._sleep_anim(0.28, 0.38, stop_check=stop_check):
                return cur, cur_state, False
            cur, cur_state = self._wait_for_state(
                ("HOME_VILLAGE", "BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"),
                timeout_sec=1.5,
                interval_sec=0.16,
                min_timestamp=max(grass_ts, time.monotonic()),
                stop_check=stop_check,
            )
            if cur is not None:
                self.last_frame = cur
            if cur_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
                self._log(
                    self._t(
                        "wall_log_menu_reopened",
                        attempt=attempt,
                        max_attempts=max_attempts,
                    )
                )
                return cur, cur_state, True

        self.adb.tap_button(
            "builder_menu_open",
            delay_after=False,
            save_debug=False,
            capture_after=False,
            base_frame=cur,
            hold_ms=self._tap_hold_ms(),
        )
        tap_ts = time.monotonic()
        if self._sleep_anim(
            WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
        ):
            return cur, cur_state, False
        reopened_frame, reopened_state = self._wait_for_state(
            ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"),
            timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
            interval_sec=0.16,
            min_timestamp=max(tap_ts, time.monotonic()),
            stop_check=stop_check,
        )
        if reopened_frame is not None:
            self.last_frame = reopened_frame
        if reopened_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
            self._log(
                self._t(
                    "wall_log_menu_reopened",
                    attempt=attempt,
                    max_attempts=max_attempts,
                )
            )
            return reopened_frame, reopened_state, True
        self._log(
            self._t(
                "wall_log_menu_reopen_failed",
                state=reopened_state,
                attempt=attempt,
                max_attempts=max_attempts,
            )
        )
        return reopened_frame, reopened_state, False

    def _verify_selected_wall_with_polling(
        self,
        initial_frame: np.ndarray,
        initial_upgrade_btns: Dict[str, Tuple[int, int, float, Tuple[int, int, int, int]]],
        *,
        upgraded_count: int = 0,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[
        np.ndarray,
        Dict[str, Any],
        Dict[str, Tuple[int, int, float, Tuple[int, int, int, int]]],
        str,
        int,
        float,
    ]:
        """
        Seçili nesnenin kesinlikle Duvar olduğunu doğrular.
        İlk karede kamera kayması veya alt bar açılış animasyonu henüz tamamlanmadıysa tek
        karede güvenlik iptali yapmak yerine taze kareler üzerinden sınırlı bir polling
        döngüsüyle (`WALL_VERIFY_POLL_TIMEOUT_SEC` ~2.4sn, aralık 0.25–0.30sn) tekrar kontrol eder.
        Güvenlik eşiklerini gevşetmez; tüm denemeler sonunda doğrulanamazsa `status='failed'` döner.
        """
        frame = initial_frame
        upgrade_btns = initial_upgrade_btns
        sel_wall_chk = self.reader.verify_selected_object_is_wall(frame)
        attempts = 1
        t_start = time.monotonic()

        if sel_wall_chk.get("is_wall"):
            return frame, sel_wall_chk, upgrade_btns, "verified", attempts, 0.0

        if self.adb.simulation_mode:
            return frame, sel_wall_chk, upgrade_btns, "failed", attempts, 0.0

        deadline = t_start + float(WALL_VERIFY_POLL_TIMEOUT_SEC)
        max_polls = max(1, int(WALL_VERIFY_MAX_POLL_ATTEMPTS))
        for _ in range(max_polls):
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            step_min = min(float(WALL_VERIFY_POLL_INTERVAL_MIN_SEC), remaining)
            step_max = min(float(WALL_VERIFY_POLL_INTERVAL_MAX_SEC), remaining)
            if self._sleep_anim(step_min, max(step_min, step_max), stop_check=stop_check):
                return (
                    frame,
                    sel_wall_chk,
                    upgrade_btns,
                    "aborted",
                    attempts,
                    max(0.0, time.monotonic() - t_start),
                )

            re_f = self.adb.capture_screen(min_timestamp=time.monotonic())
            if re_f is None:
                continue

            frame = re_f
            self.last_frame = frame
            attempts += 1

            re_st = self.reader.detect_screen_state(frame)
            if upgraded_count > 0 and re_st in ("BUILDER_MENU", "HOME_VILLAGE"):
                return (
                    frame,
                    sel_wall_chk,
                    upgrade_btns,
                    "deselected_after_upgrade",
                    attempts,
                    max(0.0, time.monotonic() - t_start),
                )

            sel_wall_chk = self.reader.verify_selected_object_is_wall(frame)
            upgrade_btns = self.reader.find_wall_upgrade_buttons(frame)
            if sel_wall_chk.get("is_wall"):
                return (
                    frame,
                    sel_wall_chk,
                    upgrade_btns,
                    "verified",
                    attempts,
                    max(0.0, time.monotonic() - t_start),
                )

        return (
            frame,
            sel_wall_chk,
            upgrade_btns,
            "failed",
            attempts,
            max(0.0, time.monotonic() - t_start),
        )

    def _sleep_anim(
        self,
        min_sec: float = WALL_UI_ANIM_WAIT_MIN_SEC,
        max_sec: float = WALL_UI_ANIM_WAIT_MAX_SEC,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Ekran/menü animasyonunun oturması için kesilebilir kısa bekleme; iptal edildiyse True döner."""
        if self.adb.simulation_mode:
            return bool(stop_check and stop_check())
        target = random.uniform(max(0.05, min_sec), max(min_sec, max_sec))
        deadline = time.monotonic() + target
        while time.monotonic() < deadline:
            if stop_check and stop_check():
                return True
            time.sleep(min(0.08, max(0.02, deadline - time.monotonic())))
        return bool(stop_check and stop_check())

    def _ensure_builder_list_settled(
        self,
        frame: np.ndarray,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Optional[np.ndarray]:
        """
        Kaydırma sonrası inşaatçı listesinin tamamen durulduğunu (`diff <= WALL_LIST_STABLE_DIFF_MAX`)
        ardışık taze karelerle doğrular; liste hâlâ kayıyorken yanlış satıra tıklanmasını engeller.
        """
        if self.adb.simulation_mode:
            return frame
        cur = frame
        for _ in range(2):
            if self._sleep_anim(0.16, 0.22, stop_check=stop_check):
                return cur
            nxt = self.adb.capture_screen(min_timestamp=time.monotonic())
            if nxt is None:
                return cur
            diff = self.reader.compare_builder_menu_list(cur, nxt)
            cur = nxt
            self.last_frame = cur
            if diff <= WALL_LIST_STABLE_DIFF_MAX:
                return cur
        return cur

    def _settle_post_wall_confirm(
        self,
        after_frame: np.ndarray,
        after_state: str,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        Duvar yükseltme onayından sonra seviye atlama efektinin, seçim değişiminin ve
        inşaatçı listesindeki satır kaymasının tamamen oturması için `0.55–0.70 sn` bekler
        ve `min_timestamp` ile taze bir kare döndürür.
        """
        if self.adb.simulation_mode:
            return after_frame, after_state
        if self._sleep_anim(
            WALL_POST_CONFIRM_SETTLE_MIN_SEC,
            WALL_POST_CONFIRM_SETTLE_MAX_SEC,
            stop_check=stop_check,
        ):
            return after_frame, after_state
        fresh = self.adb.capture_screen(min_timestamp=time.monotonic())
        if fresh is None:
            return after_frame, after_state
        self.last_frame = fresh
        return fresh, self.reader.detect_screen_state(fresh)

    def _recover_wall_step_from_clean_home(
        self,
        frame: Optional[np.ndarray],
        step_no: int,
        retry_num: int,
        max_retries: int,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[Optional[np.ndarray], bool]:
        """
        2. duvar ve sonrasında oluşan geçici UI/seçim/liste kaymalarında döngüyü hemen
        sonlandırmak yerine seçimi `safe_grass_tap` ile temizler, açık pencere/menüyü kapatıp
        temiz ana köy durumuna döner (bir sonraki turda inşaatçı menüsü sıfırdan açılır).
        """
        self._log(
            self._t("wall_log_retry_shift", step=step_no, retry=retry_num, max_retries=max_retries)
        )
        cur = frame
        if cur is not None:
            cur_state = self.reader.detect_screen_state(cur)
            if cur_state == "WALL_CONFIRM_MODAL":
                self.adb.tap_button(
                    "wall_confirm_close",
                    delay_after=False,
                    save_debug=False,
                    base_frame=cur,
                    hold_ms=self._tap_hold_ms(),
                )
                if self._sleep_anim(0.32, 0.44, stop_check=stop_check):
                    return cur, False
                cur = self.adb.capture_screen(min_timestamp=time.monotonic()) or cur

        # 1) Seçili duvarı / açık katmanı güvenli çimen tıklamasıyla temizle
        self.adb.tap_button(
            "safe_grass_tap",
            delay_after=False,
            save_debug=False,
            base_frame=cur,
            hold_ms=self._tap_hold_ms(),
        )
        grass_ts = time.monotonic()
        if self._sleep_anim(0.36, 0.48, stop_check=stop_check):
            return cur, False
        clean_frame, clean_state = self._wait_for_state(
            ("HOME_VILLAGE",),
            timeout_sec=1.6,
            interval_sec=0.16,
            min_timestamp=max(grass_ts, time.monotonic()),
            stop_check=stop_check,
        )

        # 2) İnşaatçı menüsü hâlâ açıksa X ile kapatıp tekrar güvenli çimenle temizle
        if (
            clean_frame is not None
            and clean_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")
            and not (stop_check and stop_check())
        ):
            self.adb.tap_button(
                "builder_menu_close",
                delay_after=False,
                save_debug=False,
                base_frame=clean_frame,
                hold_ms=self._tap_hold_ms(),
            )
            close_ts = time.monotonic()
            if self._sleep_anim(0.34, 0.45, stop_check=stop_check):
                return clean_frame, False
            clean_frame, clean_state = self._wait_for_state(
                ("HOME_VILLAGE",),
                timeout_sec=1.6,
                interval_sec=0.16,
                min_timestamp=max(close_ts, time.monotonic()),
                stop_check=stop_check,
            )

        if clean_frame is not None:
            self.last_frame = clean_frame
        return clean_frame, True

    def _wait_for_state(
        self,
        target_states: Tuple[str, ...],
        max_checks: Optional[int] = None,
        interval_sec: float = 0.16,
        timeout_sec: float = WALL_STATE_WAIT_TIMEOUT_SEC,
        min_timestamp: Optional[float] = None,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[Optional[np.ndarray], str]:
        """
        Belirtilen ekran durumlarından biri oluşana kadar `min_timestamp` ile taze `scrcpy`
        kareleri çekerek gerçek-zamanlı (wall-clock) erken-çıkışlı bekleme yapar.
        """
        frame = None
        state = "UNKNOWN"
        deadline = time.monotonic() + max(0.25, float(timeout_sec))
        checks = 0
        req_ts = min_timestamp
        while True:
            if stop_check and stop_check():
                break
            checks += 1
            frame = self.adb.capture_screen(min_timestamp=req_ts)
            if frame is None:
                break
            state = self.reader.detect_screen_state(frame)
            if state in target_states:
                return frame, state
            if self.adb.simulation_mode:
                break
            if max_checks is not None and checks >= max_checks:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            time.sleep(min(interval_sec, remaining))
            req_ts = time.monotonic()
        return frame, state

    def _confirm_trigger_resources(
        self,
        first_gold: int,
        first_elixir: int,
        threshold: int,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, int, int, Optional[np.ndarray]]:
        """
        Yanlış tek-kare OCR okumasına karşı taze bir doğrulama karesi (`min_timestamp`)
        alıp kaynakların gerçekten başlangıç eşiğini geçtiğini teyit eder.
        """
        if self.adb.simulation_mode:
            return True, first_gold, first_elixir, None

        if self._sleep_anim(0.28, 0.36, stop_check=stop_check):
            return False, first_gold, first_elixir, None

        confirm_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
        if confirm_frame is None:
            return False, first_gold, first_elixir, None

        st = self.reader.detect_screen_state(confirm_frame)
        if st != "HOME_VILLAGE":
            return False, first_gold, first_elixir, confirm_frame

        res2 = self.reader.read_home_resources(confirm_frame, builder_menu_open=False)
        g2, e2 = res2["gold"], res2["elixir"]

        # Eşik doğrulamasını ardışık 2 taze karede tutarlı (min) değerle yap; diğer kaynağı sıfıra kilitleme
        trig_g = min(first_gold, g2) if (first_gold > 0 and g2 > 0) else 0
        trig_e = min(first_elixir, e2) if (first_elixir > 0 and e2 > 0) else 0
        ok = self.choose_upgrade_resource(trig_g, trig_e, min_required=threshold) is not None
        safe_g = trig_g if trig_g > 0 else max(first_gold, g2)
        safe_e = trig_e if trig_e > 0 else max(first_elixir, e2)
        if not ok:
            self._log(
                self._t(
                    "wall_log_ocr_fail",
                    thresh=threshold,
                    g1=first_gold,
                    e1=first_elixir,
                    g2=g2,
                    e2=e2,
                )
            )
        return ok, safe_g, safe_e, confirm_frame

    def _pick_best_wall_row(
        self,
        wall_rows: List[Dict[str, Any]],
        gold: int,
        elixir: int,
    ) -> Tuple[Optional[Dict[str, Any]], int, str]:
        """
        Görünen 'Duvar' satırları arasından bütçeye uygun en düşük maliyetli satırı seçer.
        ÖNEMLİ: İnşaatçı listesi tek bir kaynak ikonu (örn. Altın) gösterdiği için Altın bitip
        İksir hâlâ yeterliyken satır fiyatı kırmızı görünebilir. Bu yüzden kırmızı fiyatlı
        satırlar da okunan maliyetini İksir veya Altın karşılıyorsa seçilebilir kabul edilir.
        """
        if not wall_rows:
            return None, 0, "no_rows"

        all_costs = [int(r.get("cost", 0)) for r in wall_rows if int(r.get("cost", 0)) > 0]
        min_any_cost = min(all_costs) if all_costs else 0

        # 1) Maliyeti okunabilen ve mevcut Altın veya İksir bütçesiyle karşılanabilen satırlar
        eligible_with_cost: List[Dict[str, Any]] = []
        unreadable_affordable: List[Dict[str, Any]] = []
        unreadable_red: List[Dict[str, Any]] = []
        for row in wall_rows:
            c = int(row.get("cost", 0))
            is_aff = bool(row.get("affordable", False))
            if c > 0:
                if self.choose_upgrade_resource(gold, elixir, min_required=c) is not None:
                    eligible_with_cost.append(row)
            elif is_aff:
                unreadable_affordable.append(row)
            else:
                unreadable_red.append(row)

        if eligible_with_cost:
            # En düşük maliyetli, tercihen beyaz/sarı fiyatlı duvar satırını seç
            eligible_with_cost.sort(
                key=lambda r: (
                    int(r["cost"]),
                    0 if r.get("affordable", False) else 1,
                    -float(r.get("score", 0.0)),
                )
            )
            chosen = eligible_with_cost[0]
            return chosen, int(chosen["cost"]), "ok"

        if unreadable_affordable:
            return unreadable_affordable[-1], 0, "cost_unreadable"

        # Çift kaynak (Altın+İksir) modunda kırmızı satırın maliyeti okunamadıysa ama diğer
        # kaynakta yeterli bakiye varsa (örn. İksir >= 1M) satırı seçip alt butonlardan doğrula
        pref = str(self.cfg.get("wall_resource_pref", "both"))
        if unreadable_red and pref == "both" and max(gold, elixir) >= 1_000_000:
            return unreadable_red[-1], 0, "ok"

        if min_any_cost > 0:
            return None, min_any_cost, "budget_below_row_cost"
        return None, 0, "all_unaffordable"

    def calculate_max_affordable_walls(
        self,
        gold: int,
        elixir: int,
        wall_cost: int,
    ) -> Tuple[int, int, int]:
        """
        Mevcut Altın/İksir bütçesi, duvar maliyeti ve kaynak tercihine (`wall_resource_pref`)
        göre maliyet düşülerek basılabilecek maksimum duvar sayılarını hesaplar.
        Dönüş: (altin_ile_duvar, iksir_ile_duvar, toplam_basilabilir_duvar)
        """
        if wall_cost <= 0:
            return 0, 0, 0
        pref = str(self.cfg.get("wall_resource_pref", "both"))
        g_walls = (max(0, int(gold)) // wall_cost) if pref in ("both", "gold") else 0
        e_walls = (max(0, int(elixir)) // wall_cost) if pref in ("both", "elixir") else 0
        return g_walls, e_walls, g_walls + e_walls

    @staticmethod
    def _reconcile_budget(
        tracked: int,
        ocr_val: int,
        budget_initialized: bool,
        spent_for_resource: int = 0,
    ) -> int:
        """
        Maliyet düşülerek izlenen kalan bütçeyi canlı OCR okumasıyla güvenli şekilde uzlaştırır:
        - Henüz başlatılmadıysa veya ilgili kaynak hiç harcanmamışken başlangıçta 0 kaldıysa
          (ilk kare OCR kırpılması) ilk geçerli pozitif OCR değerini alır.
        - Başlatıldıktan sonra makul sapmalarda (±500.000) OCR'a eşitler; böylece yükseltme
          sonrası sayaç animasyonu gecikmesi bütçeyi bozmaz.
        """
        if not budget_initialized:
            return max(0, int(ocr_val))
        if tracked == 0 and spent_for_resource == 0 and ocr_val > 0:
            return int(ocr_val)
        if ocr_val > 0 and abs(int(ocr_val) - int(tracked)) <= 500_000:
            return int(ocr_val)
        return max(0, int(tracked))

    def check_and_upgrade_walls(
        self,
        initial_frame: Optional[np.ndarray] = None,
        stop_check: Optional[Callable[[], bool]] = None,
        max_walls_per_visit: Optional[int] = None,
        already_settled: bool = False,
        initial_resources: Optional[Dict[str, int]] = None,
    ) -> int:
        """
        Ana köydeyken (veya inşaatçı menüsü/duvar seçimi açıkken) dinamik eşiği kontrol eder
        ve eşik aşıldığında duvar maliyetini mevcut bütçeden düşerek bütçe elverdiğince
        (etkin üst sınır dahilinde) maksimum sayıda duvar yükseltir.
        Dönüş: Bu ziyarette basılan toplam duvar sayısı.
        """
        if not bool(self.cfg.get("auto_wall_upgrade", True)):
            self._log(self._t("wall_log_disabled"))
            return 0

        frame = initial_frame if initial_frame is not None else self.adb.capture_screen()
        if frame is None:
            return 0
        self.last_frame = frame

        threshold_m = self.cfg.get_wall_threshold_millions()
        trigger_threshold = self.cfg.get_wall_upgrade_threshold()
        configured_batch = self.cfg.get_max_walls_per_batch()
        max_walls = (
            max(1, int(max_walls_per_visit))
            if max_walls_per_visit is not None
            else self.cfg.get_effective_wall_batch_limit()
        )
        limit_label = (
            self._t("wall_limit_unlimited", max_w=max_walls)
            if max_walls_per_visit is None and configured_batch == 0
            else self._t("wall_limit_per_round", val=max_walls)
        )
        pref = str(self.cfg.get("wall_resource_pref", "both"))

        initial_state = self.reader.detect_screen_state(frame)
        already_in_wall_ui = initial_state in (
            "BUILDER_MENU",
            "BUILDER_MENU_WALL_SELECTED",
            "WALL_CONFIRM_MODAL",
        )

        # --------------------------------------------------------------------
        # 1. BAŞLANGIÇ EŞİĞİ VE ARDIŞIK OCR DOĞRULAMASI (Sadece HOME_VILLAGE'da)
        # --------------------------------------------------------------------
        confirmed_gold = 0
        confirmed_elixir = 0
        if not already_in_wall_ui:
            if initial_resources is not None and (
                int(initial_resources.get("gold", 0)) > 0 or int(initial_resources.get("elixir", 0)) > 0
            ):
                gold = int(initial_resources.get("gold", 0))
                elixir = int(initial_resources.get("elixir", 0))
            else:
                res = self.reader.read_home_resources(frame, builder_menu_open=False)
                gold, elixir = res["gold"], res["elixir"]
            avail_b, total_b = self.reader.read_builder_status(frame, builder_menu_open=False)

            self._log(
                self._t(
                    "wall_log_check",
                    gold=gold,
                    elixir=elixir,
                    thresh_m=threshold_m,
                    thresh=trigger_threshold,
                    pref=pref,
                    avail=avail_b,
                    total=total_b,
                )
            )

            if total_b > 0 and avail_b <= 0:
                self._log(self._t("wall_log_no_builder", avail=avail_b, total=total_b))
                return 0

            if self.choose_upgrade_resource(gold, elixir, min_required=trigger_threshold) is None:
                self._log(self._t("wall_log_below_thresh", thresh_m=threshold_m))
                return 0

            if already_settled:
                safe_g, safe_e = gold, elixir
            else:
                confirmed, safe_g, safe_e, confirmed_frame = self._confirm_trigger_resources(
                    gold, elixir, trigger_threshold, stop_check=stop_check
                )
                if confirmed_frame is not None:
                    frame = confirmed_frame
                    self.last_frame = frame
                if not confirmed:
                    return 0

            confirmed_gold, confirmed_elixir = safe_g, safe_e
            self._log(
                self._t(
                    "wall_log_batch_start",
                    thresh_m=threshold_m,
                    gold=safe_g,
                    elixir=safe_e,
                    limit=limit_label,
                )
            )

        # --------------------------------------------------------------------
        # 2. MALİYET DÜŞÜMLÜ MAKSİMUM DUVAR BASMA DÖNGÜSÜ
        # --------------------------------------------------------------------
        batch_t0 = time.monotonic()
        upgraded_count = 0
        gold_upgraded = 0
        elixir_upgraded = 0
        spent_gold = 0
        spent_elixir = 0
        known_wall_cost = 0
        min_seen_wall_cost = 0
        budget_gold = confirmed_gold
        budget_elixir = confirmed_elixir
        budget_initialized = not already_in_wall_ui and (confirmed_gold > 0 or confirmed_elixir > 0)
        budget_plan_logged = False
        planned_max_walls = 0
        consecutive_failures = 0
        unreadable_cost_streak = 0
        step_clean_retries = 0
        switched_to_cheaper_row = False
        btn_refresh_retried = False
        safety_aborted = False
        stop_reason = "yetersiz kaynak"

        def _budget_can_afford_next_wall() -> bool:
            if not budget_initialized:
                return True
            floor_cost = min_seen_wall_cost if min_seen_wall_cost > 0 else known_wall_cost
            if floor_cost <= 0:
                return max(budget_gold, budget_elixir) >= 1_000_000
            return (
                self.choose_upgrade_resource(budget_gold, budget_elixir, min_required=floor_cost)
                is not None
            )

        def _try_clean_step_retry(cur_frame: Optional[np.ndarray]) -> Tuple[bool, Optional[np.ndarray]]:
            nonlocal step_clean_retries, consecutive_failures, unreadable_cost_streak
            nonlocal switched_to_cheaper_row, btn_refresh_retried
            if (
                self.adb.simulation_mode
                or step_clean_retries >= WALL_STEP_MAX_CLEAN_RETRIES
                or not _budget_can_afford_next_wall()
            ):
                return False, cur_frame
            step_clean_retries += 1
            consecutive_failures = 0
            unreadable_cost_streak = 0
            switched_to_cheaper_row = False
            btn_refresh_retried = False
            rec_frame, ok_rec = self._recover_wall_step_from_clean_home(
                cur_frame,
                step_no=upgraded_count + 1,
                retry_num=step_clean_retries,
                max_retries=WALL_STEP_MAX_CLEAN_RETRIES,
                stop_check=stop_check,
            )
            if not ok_rec:
                return False, rec_frame
            return True, rec_frame

        def _maybe_log_budget_plan(unit_cost: int) -> None:
            nonlocal budget_plan_logged, planned_max_walls
            if budget_plan_logged or unit_cost <= 0 or not budget_initialized:
                return
            g_cnt, e_cnt, aff_total = self.calculate_max_affordable_walls(
                budget_gold, budget_elixir, unit_cost
            )
            planned_max_walls = min(max_walls, aff_total)
            budget_plan_logged = True
            self._log(
                self._t(
                    "wall_log_budget_plan",
                    cost=unit_cost,
                    gold=budget_gold,
                    g_cnt=g_cnt,
                    elixir=budget_elixir,
                    e_cnt=e_cnt,
                    max_w=planned_max_walls,
                )
            )

        while upgraded_count < max_walls:
            if stop_check and stop_check():
                stop_reason = "Kullanıcı tarafından durduruldu"
                break

            if consecutive_failures >= WALL_MAX_CONSECUTIVE_FAILURES:
                stop_reason = f"Ardışık {consecutive_failures} başarısız adım (güvenli durdurma)"
                break

            if frame is None:
                stop_reason = "Ekran görüntüsü alınamadı"
                break

            state = self.reader.detect_screen_state(frame)
            bm_open = state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")

            # A) Onay penceresi zaten açıksa ÖNCE kesin Duvar + anlık süre ('Yok'/'None') doğrulaması yap
            if state == "WALL_CONFIRM_MODAL":
                confirm_info = self.reader.find_wall_confirm_button(frame)
                ok_x, ok_y = confirm_info["center"]
                ok_bbox = confirm_info["bbox"]
                ok_score = float(confirm_info["score"])

                modal_chk = self.reader.verify_wall_confirm_modal(
                    frame, ok_bbox, selected_wall_verified=False
                )
                if not modal_chk["is_wall"]:
                    safety_aborted = True
                    stop_reason = (
                        f"Güvenlik iptali: açık onay penceresi Duvar doğrulanamadı ({modal_chk['reason']})"
                    )
                    self._log(
                        self._t(
                            "wall_log_safety_block",
                            detail=(
                                f"reason={modal_chk['reason']}, wall_score={modal_chk['modal_duvar_score']:.3f}, "
                                f"none_score={modal_chk['yok_score']:.3f}, timer={modal_chk['has_build_timer']}"
                            ),
                        )
                    )
                    break

                modal_cost = self.reader.read_wall_confirm_cost(frame, ok_bbox)
                if modal_cost > 0:
                    known_wall_cost = modal_cost
                    min_seen_wall_cost = (
                        min(min_seen_wall_cost, modal_cost) if min_seen_wall_cost > 0 else modal_cost
                    )
                    _maybe_log_budget_plan(modal_cost)
                m_res_label, m_res_key = self.reader.detect_wall_confirm_resource(frame, ok_bbox)

                self._log(
                    self._t("wall_log_open_confirm", res=self._res_display(m_res_label), cost=known_wall_cost)
                )
                self.adb.tap(
                    ok_x,
                    ok_y,
                    jitter_px=4,
                    delay_after=False,
                    label="wall_confirm_okay",
                    save_debug=(upgraded_count == 0),
                    capture_after=False,
                    base_frame=frame,
                    bbox=ok_bbox,
                    match_score=ok_score,
                    hold_ms=self._tap_hold_ms(),
                )
                tap_ts = time.monotonic()
                if self._sleep_anim(
                    WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                ):
                    stop_reason = "Kullanıcı tarafından durduruldu"
                    break
                after_frame, after_state = self._wait_for_state(
                    ("BUILDER_MENU_WALL_SELECTED", "BUILDER_MENU", "HOME_VILLAGE"),
                    timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                    interval_sec=0.18,
                    min_timestamp=max(tap_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                if after_frame is None:
                    stop_reason = "Onay sonrası ekran alınamadı"
                    break
                if after_state == "WALL_CONFIRM_MODAL" and not self.adb.simulation_mode:
                    consecutive_failures += 1
                    frame = after_frame
                    self.last_frame = frame
                    continue
                after_frame, after_state = self._settle_post_wall_confirm(
                    after_frame, after_state, stop_check=stop_check
                )
                if after_frame is None:
                    stop_reason = "Onay sonrası ekran alınamadı"
                    break
                upgraded_count += 1
                consecutive_failures = 0
                step_clean_retries = 0
                switched_to_cheaper_row = False
                btn_refresh_retried = False
                if m_res_key == "gold":
                    gold_upgraded += 1
                else:
                    elixir_upgraded += 1
                if known_wall_cost > 0:
                    if m_res_key == "gold":
                        spent_gold += known_wall_cost
                        if budget_initialized:
                            budget_gold = max(0, budget_gold - known_wall_cost)
                    else:
                        spent_elixir += known_wall_cost
                        if budget_initialized:
                            budget_elixir = max(0, budget_elixir - known_wall_cost)
                after_bm = after_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")
                after_res = self.reader.read_home_resources(after_frame, builder_menu_open=after_bm)
                if after_res["gold"] > 0 or after_res["elixir"] > 0:
                    budget_gold = self._reconcile_budget(
                        budget_gold, after_res["gold"], budget_initialized, spent_gold
                    )
                    budget_elixir = self._reconcile_budget(
                        budget_elixir, after_res["elixir"], budget_initialized, spent_elixir
                    )
                    budget_initialized = True
                if self.on_wall_upgraded:
                    self.on_wall_upgraded(m_res_label, budget_gold, budget_elixir)
                self._log(
                    self._t(
                        "wall_log_upgraded",
                        num=upgraded_count,
                        res=self._res_display(m_res_label),
                        gold=self._fmt_m(budget_gold),
                        elixir=self._fmt_m(budget_elixir),
                    )
                )
                frame = after_frame
                self.last_frame = frame
                if self.adb.simulation_mode:
                    stop_reason = "Simülasyon adımı tamamlandı"
                    break
                if upgraded_count >= max_walls:
                    stop_reason = f"Tur üst sınırına ulaşıldı ({max_walls} duvar)"
                    break
                if (
                    budget_initialized
                    and min_seen_wall_cost > 0
                    and self.choose_upgrade_resource(
                        budget_gold, budget_elixir, min_required=min_seen_wall_cost
                    )
                    is None
                ):
                    stop_reason = (
                        f"Bütçe tükendi (Kalan Bütçe -> Altın: {budget_gold:,} | İksir: {budget_elixir:,} "
                        f"< Duvar maliyeti: {min_seen_wall_cost:,})"
                    )
                    break
                continue

            # B) Güncel kaynakları oku ve maliyet düşümlü bütçeyle güvenli şekilde uzlaştır
            resources = self.reader.read_home_resources(frame, builder_menu_open=bm_open)
            ocr_gold = resources["gold"]
            ocr_elixir = resources["elixir"]
            if ocr_gold == 0 and ocr_elixir == 0 and state == "UNKNOWN" and not self.adb.simulation_mode:
                consecutive_failures += 1
                self._log(
                    self._t(
                        "wall_log_unknown_wait",
                        fails=consecutive_failures,
                        max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                    )
                )
                if self._sleep_anim(0.35, 0.45, stop_check=stop_check):
                    stop_reason = "Kullanıcı tarafından durduruldu"
                    break
                frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                self.last_frame = frame
                continue

            if ocr_gold > 0 or ocr_elixir > 0:
                budget_gold = self._reconcile_budget(budget_gold, ocr_gold, budget_initialized, spent_gold)
                budget_elixir = self._reconcile_budget(budget_elixir, ocr_elixir, budget_initialized, spent_elixir)
                budget_initialized = True

            gold, elixir = budget_gold, budget_elixir

            avail_builders, total_builders = self.reader.read_builder_status(
                frame, builder_menu_open=bm_open
            )

            if total_builders > 0 and avail_builders <= 0:
                stop_reason = f"Boş inşaatçı kalmadı ({avail_builders}/{total_builders})"
                break

            # C) İnşaatçı menüsü henüz açık değilse aç
            if state == "HOME_VILLAGE":
                budget_floor = min_seen_wall_cost if min_seen_wall_cost > 0 else known_wall_cost
                if budget_floor > 0 and self.choose_upgrade_resource(gold, elixir, min_required=budget_floor) is None:
                    stop_reason = (
                        f"Bütçe tükendi (Kalan Bütçe -> Altın: {gold:,} | İksir: {elixir:,} < Duvar maliyeti: {budget_floor:,})"
                    )
                    break

                self._log(self._t("wall_log_open_menu"))
                self.adb.tap_button(
                    "builder_menu_open",
                    delay_after=False,
                    save_debug=(upgraded_count == 0),
                    capture_after=False,
                    base_frame=frame,
                    hold_ms=self._tap_hold_ms(),
                )
                tap_ts = time.monotonic()
                if self._sleep_anim(
                    WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                ):
                    stop_reason = "Kullanıcı tarafından durduruldu"
                    break
                frame, state = self._wait_for_state(
                    ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"),
                    timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                    interval_sec=0.16,
                    min_timestamp=max(tap_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                self.last_frame = frame
                if frame is None:
                    stop_reason = "İnşaatçı menüsü karesi alınamadı"
                    break
                if state not in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
                    consecutive_failures += 1
                    self._log(
                        self._t(
                            "wall_log_menu_not_open",
                            state=state,
                            fails=consecutive_failures,
                            max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                        )
                    )
                    if not self.adb.simulation_mode:
                        if self._sleep_anim(0.35, 0.45, stop_check=stop_check):
                            stop_reason = "Kullanıcı tarafından durduruldu"
                            break
                        frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                        self.last_frame = frame
                    continue
                # Menü açıldıktan sonra kaydırılmış kaynakları tazele (bütçe defterini animasyondan koru)
                resources = self.reader.read_home_resources(frame, builder_menu_open=True)
                ocr_g2, ocr_e2 = resources["gold"], resources["elixir"]
                if ocr_g2 == 0 and ocr_e2 == 0 and not self.adb.simulation_mode:
                    if not self._sleep_anim(0.30, 0.42, stop_check=stop_check):
                        refreshed = self.adb.capture_screen(min_timestamp=time.monotonic())
                        if refreshed is not None:
                            frame = refreshed
                            self.last_frame = frame
                            resources = self.reader.read_home_resources(frame, builder_menu_open=True)
                            ocr_g2, ocr_e2 = resources["gold"], resources["elixir"]
                if ocr_g2 > 0 or ocr_e2 > 0:
                    budget_gold = self._reconcile_budget(budget_gold, ocr_g2, budget_initialized, spent_gold)
                    budget_elixir = self._reconcile_budget(budget_elixir, ocr_e2, budget_initialized, spent_elixir)
                    budget_initialized = True
                gold, elixir = budget_gold, budget_elixir

                avail_builders, total_builders = self.reader.read_builder_status(
                    frame, builder_menu_open=True
                )
                if total_builders > 0 and avail_builders <= 0:
                    stop_reason = f"Boş inşaatçı kalmadı ({avail_builders}/{total_builders})"
                    break

            # D) İnşaatçı menüsünde karşılanabilir 'Duvar x ...' satırını bul ve maliyeti oku
            current_wall_cost = known_wall_cost
            if state == "BUILDER_MENU":
                wall_rows = self.reader.find_wall_rows_in_builder_menu(frame, include_bbox=True)
                scroll_tries = 0
                unchanged_scrolls = 0
                menu_reopen_attempts = 0
                max_scrolls = int(BUILDER_MENU_MAX_SCROLLS)
                max_reopens = int(WALL_MENU_REOPEN_MAX_ATTEMPTS)

                while not wall_rows and scroll_tries < max_scrolls:
                    if stop_check and stop_check():
                        break
                    scroll_tries += 1
                    if scroll_tries in (1, 5, 10, 15, 20, 25, max_scrolls):
                        self._log(
                            self._t(
                                "wall_log_scrolling",
                                tries=scroll_tries,
                                max_scrolls=max_scrolls,
                                score=self.reader.last_wall_row_best_score,
                            )
                        )
                    prev_frame = frame
                    sx1, sy1, sx2, sy2, scroll_dur, scroll_end_hold = (
                        self._compute_safe_builder_scroll_coords()
                    )
                    self.adb.swipe(
                        sx1,
                        sy1,
                        sx2,
                        sy2,
                        duration_ms=scroll_dur,
                        jitter_px=0,
                        end_hold_ms=scroll_end_hold,
                        delay_after=False,
                        label=f"bmenu_scroll_{scroll_tries}",
                        save_debug=(scroll_tries == 1 and upgraded_count == 0),
                    )
                    if self._sleep_anim(
                        WALL_SCROLL_SETTLE_MIN_SEC, WALL_SCROLL_SETTLE_MAX_SEC, stop_check=stop_check
                    ):
                        break
                    frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                    self.last_frame = frame
                    if frame is None:
                        break

                    # Her kaydırma sonrası inşaatçı öneri menüsünün hâlâ açık olduğunu doğrula
                    post_scroll_state = self.reader.detect_screen_state(frame)
                    if post_scroll_state == "BUILDER_MENU_WALL_SELECTED":
                        state = post_scroll_state
                        break
                    if post_scroll_state != "BUILDER_MENU" and not self.adb.simulation_mode:
                        if menu_reopen_attempts < max_reopens:
                            menu_reopen_attempts += 1
                            reopened_frame, reopened_state, reopened_ok = (
                                self._reopen_builder_menu_after_exit(
                                    frame,
                                    post_scroll_state,
                                    attempt=menu_reopen_attempts,
                                    max_attempts=max_reopens,
                                    stop_check=stop_check,
                                )
                            )
                            if reopened_frame is not None:
                                frame = reopened_frame
                                self.last_frame = frame
                            if reopened_ok:
                                state = reopened_state
                                unchanged_scrolls = 0
                                if reopened_state == "BUILDER_MENU_WALL_SELECTED":
                                    break
                                wall_rows = self.reader.find_wall_rows_in_builder_menu(
                                    frame, include_bbox=True
                                )
                                continue
                        state = post_scroll_state
                        break

                    diff = self.reader.compare_builder_menu_list(prev_frame, frame)
                    wall_rows = self.reader.find_wall_rows_in_builder_menu(frame, include_bbox=True)
                    if wall_rows:
                        # Kaydırma sonrası satır tıklamadan önce listenin tamamen durduğunu taze kareyle doğrula
                        settled_frame = self._ensure_builder_list_settled(frame, stop_check=stop_check)
                        if settled_frame is not None:
                            frame = settled_frame
                            self.last_frame = frame
                            wall_rows = self.reader.find_wall_rows_in_builder_menu(
                                frame, include_bbox=True
                            )
                        if wall_rows:
                            break

                    if diff < 2.5:
                        unchanged_scrolls += 1
                        if unchanged_scrolls >= 3:
                            self._log(self._t("wall_log_list_end"))
                            break
                    else:
                        unchanged_scrolls = 0

                if frame is None:
                    stop_reason = "Liste taramasında ekran alınamadı"
                    break

                if state == "BUILDER_MENU_WALL_SELECTED":
                    continue

                if not wall_rows:
                    if upgraded_count > 0:
                        retried, rec_frame = _try_clean_step_retry(frame)
                        if retried and rec_frame is not None:
                            frame = rec_frame
                            continue
                    stop_reason = (
                        f"{scroll_tries} kaydırma sonunda 'Duvar' satırı bulunamadı "
                        f"(en_iyi_skor={self.reader.last_wall_row_best_score:.3f})"
                    )
                    break

                # Görünen duvar satırlarındaki minimum geçerli maliyeti kaydet ve bütçe planını hesapla
                row_costs_pos = [int(r.get("cost", 0)) for r in wall_rows if int(r.get("cost", 0)) > 0]
                if row_costs_pos:
                    lowest_row_c = min(row_costs_pos)
                    min_seen_wall_cost = (
                        min(min_seen_wall_cost, lowest_row_c) if min_seen_wall_cost > 0 else lowest_row_c
                    )
                    _maybe_log_budget_plan(lowest_row_c)

                chosen_row, row_cost, pick_status = self._pick_best_wall_row(wall_rows, gold, elixir)
                if pick_status == "all_unaffordable":
                    cost_note = f", en düşük maliyet≈{row_cost:,}" if row_cost > 0 else ""
                    stop_reason = (
                        f"Bütçe tükendi (Kalan Bütçe -> Altın: {gold:,} | İksir: {elixir:,}{cost_note} — tüm duvarlar kırmızı)"
                    )
                    break
                if pick_status == "budget_below_row_cost":
                    stop_reason = (
                        f"Bütçe tükendi (Tercih: {pref} | Altın: {gold:,} | İksir: {elixir:,} < Duvar maliyeti: {row_cost:,})"
                    )
                    break
                if pick_status == "cost_unreadable":
                    unreadable_cost_streak += 1
                    consecutive_failures += 1
                    self._log(
                        self._t(
                            "wall_log_cost_unreadable",
                            streak=unreadable_cost_streak,
                            fails=consecutive_failures,
                            max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                        )
                    )
                    if unreadable_cost_streak >= 2:
                        stop_reason = "Duvar maliyeti okunamadı (güvenli durdurma)"
                        break
                    if not self.adb.simulation_mode:
                        if self._sleep_anim(0.32, 0.44, stop_check=stop_check):
                            stop_reason = "Kullanıcı tarafından durduruldu"
                            break
                        frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                        self.last_frame = frame
                    continue

                if chosen_row is None:
                    stop_reason = "Uygun duvar satırı seçilemedi"
                    break

                unreadable_cost_streak = 0
                if row_cost > 0:
                    current_wall_cost = row_cost
                    known_wall_cost = row_cost
                    _maybe_log_budget_plan(row_cost)

                target_x, target_y = chosen_row["center"]
                row_bbox = chosen_row["bbox"]
                score = float(chosen_row["score"])
                self._log(
                    self._t(
                        "wall_log_select_row",
                        num=upgraded_count + 1,
                        max_w=max_walls,
                        x=target_x,
                        y=target_y,
                        cost=current_wall_cost,
                        score=score,
                    )
                )
                self.adb.tap(
                    target_x,
                    target_y,
                    jitter_px=4,
                    delay_after=False,
                    label="bmenu_select_duvar_row",
                    save_debug=(upgraded_count == 0),
                    capture_after=False,
                    base_frame=frame,
                    bbox=row_bbox,
                    match_score=score,
                    hold_ms=self._tap_hold_ms(),
                )
                tap_ts = time.monotonic()
                if self._sleep_anim(
                    WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                ):
                    stop_reason = "Kullanıcı tarafından durduruldu"
                    break

                frame, state = self._wait_for_state(
                    ("BUILDER_MENU_WALL_SELECTED",),
                    timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                    interval_sec=0.16,
                    min_timestamp=max(tap_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                self.last_frame = frame

                # İlk tıklama kaydırma ivmesi yüzünden kaçtıysa 1 kez tekrar tıkla
                if state != "BUILDER_MENU_WALL_SELECTED" and frame is not None and not self.adb.simulation_mode:
                    retry_rows = self.reader.find_wall_rows_in_builder_menu(frame, include_bbox=True)
                    r_row, r_cost, r_status = self._pick_best_wall_row(retry_rows, gold, elixir)
                    if r_row is not None and r_status == "ok":
                        rx, ry = r_row["center"]
                        if r_cost > 0:
                            current_wall_cost = r_cost
                            known_wall_cost = r_cost
                        self._log(self._t("wall_log_reclick_row", x=rx, y=ry))
                        self.adb.tap(
                            rx,
                            ry,
                            jitter_px=3,
                            delay_after=False,
                            label="bmenu_select_duvar_retry",
                            save_debug=False,
                            capture_after=False,
                            base_frame=frame,
                            bbox=r_row["bbox"],
                            match_score=float(r_row["score"]),
                            hold_ms=self._tap_hold_ms(),
                        )
                        retry_ts = time.monotonic()
                        if self._sleep_anim(
                            WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                        ):
                            stop_reason = "Kullanıcı tarafından durduruldu"
                            break
                        frame, state = self._wait_for_state(
                            ("BUILDER_MENU_WALL_SELECTED",),
                            timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                            interval_sec=0.16,
                            min_timestamp=max(retry_ts, time.monotonic()),
                            stop_check=stop_check,
                        )
                        self.last_frame = frame

            # E) Duvar seçildikten sonra KESİN DUVAR DOĞRULAMA KALKANI (yanlış bina yükseltmesini %100 engelle)
            if frame is None:
                stop_reason = "Duvar seçimi sonrası ekran alınamadı"
                break

            upgrade_btns = self.reader.find_wall_upgrade_buttons(frame)
            if state != "BUILDER_MENU_WALL_SELECTED" and not upgrade_btns:
                if upgraded_count > 0:
                    retried, rec_frame = _try_clean_step_retry(frame)
                    if retried and rec_frame is not None:
                        frame = rec_frame
                        continue
                consecutive_failures += 1
                self._log(
                    self._t(
                        "wall_log_no_upgrade_btn",
                        score=self.reader.last_yukselt_best_score,
                        thresh=WALL_YUKSELT_TEMPLATE_THRESHOLD,
                        state=state,
                        fails=consecutive_failures,
                        max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                    )
                )
                if not self.adb.simulation_mode:
                    if self._sleep_anim(0.35, 0.45, stop_check=stop_check):
                        stop_reason = "Kullanıcı tarafından durduruldu"
                        break
                    frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                    self.last_frame = frame
                continue

            (
                frame,
                sel_wall_chk,
                upgrade_btns,
                verify_status,
                verify_attempts,
                verify_waited,
            ) = self._verify_selected_wall_with_polling(
                frame,
                upgrade_btns,
                upgraded_count=upgraded_count,
                stop_check=stop_check,
            )
            if verify_status == "aborted":
                stop_reason = "Kullanıcı tarafından durduruldu"
                break
            if verify_status == "deselected_after_upgrade":
                # Yükseltilen duvar maksimum seviyeye çıkıp seçimi kalktı -> sonraki duvarı seç
                switched_to_cheaper_row = False
                btn_refresh_retried = False
                continue

            if not sel_wall_chk["is_wall"]:
                # 2. duvar ve sonrasında geçici seçim/efekt kayması olduysa Yükselt/Onayla'ya ASLA basmadan
                # seçimi temizleyip inşaatçı menüsünü sıfırdan açarak en fazla 2 kez yeniden dene
                if upgraded_count > 0:
                    retried, rec_frame = _try_clean_step_retry(frame)
                    if retried and rec_frame is not None:
                        frame = rec_frame
                        continue
                safety_aborted = True
                stop_reason = (
                    f"Güvenlik iptali: seçili nesne Duvar doğrulanamadı "
                    f"({sel_wall_chk['reason']}, {verify_attempts} deneme / {verify_waited:.2f}sn)"
                )
                self._log(
                    self._t(
                        "wall_log_safety_block",
                        detail=(
                            f"reason={sel_wall_chk['reason']}, wall_banner={sel_wall_chk['banner_duvar_score']:.3f}, "
                            f"select_row={sel_wall_chk['select_row_score']:.3f}, dual_res={sel_wall_chk['dual_resource']}, "
                            f"attempts={verify_attempts}, waited={verify_waited:.2f}s"
                        ),
                    )
                )
                break

            # NİHAİ DOĞRULUK (GROUND TRUTH): Alt çubuktaki Altın ve İksir 'Yükselt' butonlarının
            # maliyet yazısı rengi (kırmızı = yetersiz -> ASLA tıklama | beyaz/sarı = yeterli -> tıkla).
            # Yalnızca üst bar OCR'ına bağlı kalmaz: bir buton kırmızıysa diğer beyaz butona geçer,
            # izinli butonların tümü kırmızıysa döngüyü temizce ('yetersiz kaynak') bitirir.
            if pref == "gold":
                allowed_keys: Tuple[str, ...] = ("gold",)
            elif pref == "elixir":
                allowed_keys = ("elixir",)
            else:
                allowed_keys = ("gold", "elixir") if gold >= elixir else ("elixir", "gold")

            key_meta = {
                "gold": ("Altın", "wall_upgrade_gold", "wall_btn_upgrade_gold"),
                "elixir": ("İksir", "wall_upgrade_elixir", "wall_btn_upgrade_elixir"),
            }

            selected_btn: Optional[Tuple[int, int, float, Tuple[int, int, int, int]]] = None
            res_key = allowed_keys[0]
            res_label, fallback_btn_name, _ = key_meta[res_key]
            white_keys: List[str] = []
            red_keys: List[str] = []

            for k in allowed_keys:
                if k not in upgrade_btns:
                    continue
                cand = upgrade_btns[k]
                if self.adb.simulation_mode or self.reader.is_wall_upgrade_button_affordable(frame, cand[3]):
                    white_keys.append(k)
                else:
                    red_keys.append(k)

            if white_keys:
                chosen_k = white_keys[0]
                if chosen_k != allowed_keys[0] and allowed_keys[0] in red_keys:
                    skipped_lbl = key_meta[allowed_keys[0]][0]
                    chosen_lbl = key_meta[chosen_k][0]
                    self._log(
                        self._t(
                            "wall_log_red_switch",
                            skipped=self._res_display(skipped_lbl),
                            chosen=self._res_display(chosen_lbl),
                        )
                    )
                res_key = chosen_k
                res_label, fallback_btn_name, _ = key_meta[res_key]
                selected_btn = upgrade_btns[res_key]

            # Geçici animasyon/OCR gecikmesi yüzünden tüm butonlar kırmızı/belirsiz okunduysa
            # hemen pes etmeden 1 taze kare ile tekrar kontrol et
            if selected_btn is None and not btn_refresh_retried and not self.adb.simulation_mode:
                btn_refresh_retried = True
                if self._sleep_anim(0.32, 0.42, stop_check=stop_check):
                    stop_reason = "Kullanıcı tarafından durduruldu"
                    break
                fresh_btn_frame = self.adb.capture_screen(min_timestamp=time.monotonic())
                if fresh_btn_frame is not None:
                    frame = fresh_btn_frame
                    self.last_frame = frame
                    continue

            # Seçili duvar bir üst seviyeye çıkıp pahalandıysa (butonları kırmızı), açık inşaatçı menüsünde
            # daha ucuz karşılanabilir bir 'Duvar' satırı varsa ona geçiş yap
            if selected_btn is None and upgrade_btns and not switched_to_cheaper_row:
                bm_rows = self.reader.find_wall_rows_in_builder_menu(frame, include_bbox=True)
                alt_row, alt_cost, alt_status = self._pick_best_wall_row(bm_rows, gold, elixir)
                if alt_row is not None and alt_status == "ok":
                    switched_to_cheaper_row = True
                    btn_refresh_retried = False
                    ax, ay = alt_row["center"]
                    if alt_cost > 0:
                        known_wall_cost = alt_cost
                        min_seen_wall_cost = (
                            min(min_seen_wall_cost, alt_cost) if min_seen_wall_cost > 0 else alt_cost
                        )
                    self._log(
                        self._t("wall_log_red_alt_row", cost=alt_cost, x=ax, y=ay)
                    )
                    self.adb.tap(
                        ax,
                        ay,
                        jitter_px=4,
                        delay_after=False,
                        label="bmenu_switch_cheaper_duvar",
                        save_debug=False,
                        capture_after=False,
                        base_frame=frame,
                        bbox=alt_row["bbox"],
                        match_score=float(alt_row["score"]),
                        hold_ms=self._tap_hold_ms(),
                    )
                    sw_ts = time.monotonic()
                    if self._sleep_anim(
                        WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                    ):
                        stop_reason = "Kullanıcı tarafından durduruldu"
                        break
                    frame, _ = self._wait_for_state(
                        ("BUILDER_MENU_WALL_SELECTED",),
                        timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                        interval_sec=0.16,
                        min_timestamp=max(sw_ts, time.monotonic()),
                        stop_check=stop_check,
                    )
                    self.last_frame = frame
                    continue

            if selected_btn is None:
                if upgrade_btns:
                    # İzinli tüm 'Yükselt' butonları kırmızı (yetersiz) -> ASLA kırmızı butona basma!
                    self._log(
                        self._t("wall_log_all_red_stop", reds=", ".join(red_keys) or "low")
                    )
                    stop_reason = "yetersiz kaynak"
                    break
                # Yedek koordinat kullanımında da önce fiyat rengini doğrula; kırmızıysa asla tıklama
                fb_chosen = None
                for k in allowed_keys:
                    lbl_k, btn_k, box_k = key_meta[k]
                    cand_box = CROP_BOXES[box_k]
                    if self.adb.simulation_mode or self.reader.is_wall_upgrade_button_affordable(frame, cand_box):
                        fb_chosen = (k, lbl_k, btn_k, cand_box)
                        break
                if fb_chosen is None:
                    stop_reason = "yetersiz kaynak"
                    break
                res_key, res_label, fallback_btn_name, ubbox = fb_chosen
                ux, uy = BUTTON_COORDS[fallback_btn_name]
                uscore = self.reader.last_yukselt_best_score
            else:
                ux, uy, uscore, ubbox = selected_btn
                btn_refresh_retried = False

            self._log(
                self._t(
                    "wall_log_tap_upgrade",
                    num=upgraded_count + 1,
                    max_w=max_walls,
                    res=self._res_display(res_label),
                    x=ux,
                    y=uy,
                    score=uscore,
                )
            )
            self.adb.tap(
                ux,
                uy,
                jitter_px=4,
                delay_after=False,
                label=f"wall_yukselt_{res_key}",
                save_debug=(upgraded_count == 0),
                capture_after=False,
                base_frame=frame,
                bbox=ubbox,
                match_score=uscore,
                hold_ms=self._tap_hold_ms(),
            )
            upg_ts = time.monotonic()
            if self._sleep_anim(
                WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
            ):
                stop_reason = "Kullanıcı tarafından durduruldu"
                break

            # F) Onay penceresini bekle ve 'Onayla' butonuna tıkla
            frame, state = self._wait_for_state(
                ("WALL_CONFIRM_MODAL",),
                timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                interval_sec=0.16,
                min_timestamp=max(upg_ts, time.monotonic()),
                stop_check=stop_check,
            )
            self.last_frame = frame
            if frame is None:
                stop_reason = "Onay penceresi ekranı alınamadı"
                break

            confirm_info = self.reader.find_wall_confirm_button(frame)
            if not (confirm_info["found"] or state == "WALL_CONFIRM_MODAL"):
                if upgraded_count > 0:
                    retried, rec_frame = _try_clean_step_retry(frame)
                    if retried and rec_frame is not None:
                        frame = rec_frame
                        continue
                consecutive_failures += 1
                self._log(
                    self._t(
                        "wall_log_no_confirm",
                        score=confirm_info["score"],
                        thresh=WALL_ONAYLA_TEMPLATE_THRESHOLD,
                        state=state,
                        fails=consecutive_failures,
                        max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                    )
                )
                continue

            ok_x, ok_y = confirm_info["center"]
            ok_bbox = confirm_info["bbox"]
            ok_score = float(confirm_info["score"])

            # SON GÜVENLİK KALKANI: 'Onayla' butonuna basmadan önce modal başlığını ('DUVAR')
            # ve süresiz anlık yükseltmeyi ('Yok' / 'None', sıfır zamanlayıcı) kesin doğrula!
            modal_chk = self.reader.verify_wall_confirm_modal(
                frame, ok_bbox, selected_wall_verified=True
            )
            if not modal_chk["is_wall"]:
                safety_aborted = True
                stop_reason = (
                    f"Güvenlik iptali: onay penceresi Duvar/süresiz doğrulanamadı ({modal_chk['reason']})"
                )
                self._log(
                    self._t(
                        "wall_log_safety_block",
                        detail=(
                            f"reason={modal_chk['reason']}, wall_score={modal_chk['modal_duvar_score']:.3f}, "
                            f"none_score={modal_chk['yok_score']:.3f}, timer={modal_chk['has_build_timer']}"
                        ),
                    )
                )
                break

            # Onay penceresindeki gerçek duvar maliyetini her seferinde tazele (seviye değişmiş olabilir)
            modal_cost = self.reader.read_wall_confirm_cost(frame, ok_bbox)
            if modal_cost > 0:
                current_wall_cost = modal_cost
                known_wall_cost = modal_cost
                min_seen_wall_cost = (
                    min(min_seen_wall_cost, modal_cost) if min_seen_wall_cost > 0 else modal_cost
                )
                _maybe_log_budget_plan(modal_cost)
            elif current_wall_cost <= 0 and not self.adb.simulation_mode:
                stop_reason = "Onay penceresinde duvar maliyeti okunamadı (güvenli durdurma)"
                break

            # Onaylamadan önce bütçe kontrolü: buton rengi ekranda BEYAZ (ground truth) olarak
            # doğrulanmışsa üst bar OCR sapması yüzünden geçerli yükseltmeyi iptal etme.
            btn_color_verified_white = selected_btn is not None
            avail_for_key = budget_gold if res_key == "gold" else budget_elixir
            if (
                not btn_color_verified_white
                and budget_initialized
                and current_wall_cost > 0
                and avail_for_key < current_wall_cost
            ):
                other_avail = budget_elixir if res_key == "gold" else budget_gold
                if pref == "both" and other_avail >= current_wall_cost:
                    self._log(
                        self._t(
                            "wall_log_modal_low_res",
                            res=self._res_display(res_label),
                            avail=self._fmt_m(avail_for_key),
                            cost=self._fmt_m(current_wall_cost),
                        )
                    )
                    self.adb.tap_button(
                        "wall_confirm_close",
                        delay_after=False,
                        save_debug=False,
                        base_frame=frame,
                        hold_ms=self._tap_hold_ms(),
                    )
                    mc_ts = time.monotonic()
                    if self._sleep_anim(
                        WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
                    ):
                        stop_reason = "Kullanıcı tarafından durduruldu"
                        break
                    frame, _ = self._wait_for_state(
                        ("BUILDER_MENU_WALL_SELECTED", "BUILDER_MENU", "HOME_VILLAGE"),
                        timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                        interval_sec=0.16,
                        min_timestamp=max(mc_ts, time.monotonic()),
                        stop_check=stop_check,
                    )
                    self.last_frame = frame
                    continue
                stop_reason = "yetersiz kaynak"
                break

            self.adb.tap(
                ok_x,
                ok_y,
                jitter_px=4,
                delay_after=False,
                label="wall_confirm_okay",
                save_debug=(upgraded_count == 0),
                capture_after=False,
                base_frame=frame,
                bbox=ok_bbox,
                match_score=ok_score,
                hold_ms=self._tap_hold_ms(),
            )
            ok_ts = time.monotonic()
            if self._sleep_anim(
                WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check
            ):
                stop_reason = "Kullanıcı tarafından durduruldu"
                break

            # Onay penceresinin kapanmasını taze karelerle erken-çıkışlı bekle
            after_frame, after_state = self._wait_for_state(
                ("BUILDER_MENU_WALL_SELECTED", "BUILDER_MENU", "HOME_VILLAGE"),
                timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                interval_sec=0.16,
                min_timestamp=max(ok_ts, time.monotonic()),
                stop_check=stop_check,
            )
            if after_frame is None:
                upgraded_count += 1
                if current_wall_cost > 0:
                    if res_key == "gold":
                        budget_gold = max(0, budget_gold - current_wall_cost)
                        spent_gold += current_wall_cost
                    else:
                        budget_elixir = max(0, budget_elixir - current_wall_cost)
                        spent_elixir += current_wall_cost
                if self.on_wall_upgraded:
                    self.on_wall_upgraded(res_label, budget_gold, budget_elixir)
                stop_reason = "Onay sonrası ekran alınamadı"
                break

            if after_state == "WALL_CONFIRM_MODAL" and not self.adb.simulation_mode:
                consecutive_failures += 1
                self._log(
                    self._t(
                        "wall_log_confirm_stuck",
                        fails=consecutive_failures,
                        max_fails=WALL_MAX_CONSECUTIVE_FAILURES,
                    )
                )
                frame = after_frame
                self.last_frame = frame
                continue

            # Duvar yükseltme onaylandı! Seviye atlama efektinin ve satır kaymasının oturması için
            # 0.55–0.70 sn bekleyip min_timestamp ile taze kare al
            after_frame, after_state = self._settle_post_wall_confirm(
                after_frame, after_state, stop_check=stop_check
            )
            if after_frame is None:
                stop_reason = "Onay sonrası ekran alınamadı"
                break

            # Duvar yükseltme başarıyla tamamlandı! Maliyeti mevcut bütçeden kesin olarak düş.
            upgraded_count += 1
            consecutive_failures = 0
            step_clean_retries = 0
            switched_to_cheaper_row = False
            btn_refresh_retried = False
            if res_key == "gold":
                gold_upgraded += 1
            else:
                elixir_upgraded += 1

            after_bm = after_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED")
            new_res = self.reader.read_home_resources(after_frame, builder_menu_open=after_bm)
            new_gold, new_elixir = new_res["gold"], new_res["elixir"]

            if res_key == "gold":
                ocr_delta = max(0, budget_gold - new_gold) if (budget_initialized and new_gold > 0) else 0
                cost_deducted = current_wall_cost if current_wall_cost > 0 else ocr_delta
                if budget_initialized:
                    budget_gold = max(0, budget_gold - cost_deducted)
                spent_gold += cost_deducted
            else:
                ocr_delta = max(0, budget_elixir - new_elixir) if (budget_initialized and new_elixir > 0) else 0
                cost_deducted = current_wall_cost if current_wall_cost > 0 else ocr_delta
                if budget_initialized:
                    budget_elixir = max(0, budget_elixir - cost_deducted)
                spent_elixir += cost_deducted

            # Canlı OCR animasyon tamamlanıp makul aralıkta (±500k) okunduysa bütçeyle uzlaştır
            if new_gold > 0 or new_elixir > 0:
                budget_gold = self._reconcile_budget(budget_gold, new_gold, budget_initialized, spent_gold)
                budget_elixir = self._reconcile_budget(budget_elixir, new_elixir, budget_initialized, spent_elixir)
                budget_initialized = True

            if cost_deducted > 0 and known_wall_cost <= 0:
                known_wall_cost = cost_deducted
            if cost_deducted > 0 and min_seen_wall_cost <= 0:
                min_seen_wall_cost = cost_deducted

            if self.on_wall_upgraded:
                self.on_wall_upgraded(res_label, budget_gold, budget_elixir)

            self._log(
                self._t(
                    "wall_log_upgraded",
                    num=upgraded_count,
                    res=self._res_display(res_label),
                    gold=self._fmt_m(budget_gold),
                    elixir=self._fmt_m(budget_elixir),
                )
            )

            frame = after_frame
            self.last_frame = frame

            if self.adb.simulation_mode:
                stop_reason = "Simülasyon adımı tamamlandı"
                break

            if upgraded_count >= max_walls:
                stop_reason = f"güvenlik tavanı ({max_walls} duvar)"
                break

            # Yalnızca HEM Altın HEM İksir duvar maliyetinin altına düştüyse (ve ekranda hâlâ
            # beyaz maliyetli izinli bir yükseltme butonu yoksa) döngüyü bitir
            if (
                budget_initialized
                and min_seen_wall_cost > 0
                and self.choose_upgrade_resource(
                    budget_gold, budget_elixir, min_required=min_seen_wall_cost
                )
                is None
            ):
                has_white_btn_now = False
                if after_state == "BUILDER_MENU_WALL_SELECTED":
                    next_btns = self.reader.find_wall_upgrade_buttons(after_frame)
                    chk_keys = ("gold",) if pref == "gold" else (("elixir",) if pref == "elixir" else ("gold", "elixir"))
                    for ck in chk_keys:
                        if ck in next_btns and self.reader.is_wall_upgrade_button_affordable(after_frame, next_btns[ck][3]):
                            has_white_btn_now = True
                            break
                if not has_white_btn_now:
                    stop_reason = "yetersiz kaynak"
                    break

        # --------------------------------------------------------------------
        # 3. AÇIK PENCERELERİ KAPAT VE TEMİZCE ANA KÖYE DÖN + TOPLU ÖZET LOGLA
        # --------------------------------------------------------------------
        if frame is not None:
            final_state = self.reader.detect_screen_state(frame)
            if final_state == "WALL_CONFIRM_MODAL":
                self._log(self._t("wall_log_close_confirm"))
                self.adb.tap_button(
                    "wall_confirm_close",
                    delay_after=False,
                    save_debug=False,
                    base_frame=frame,
                    hold_ms=self._tap_hold_ms(),
                )
                close_ts = time.monotonic()
                self._sleep_anim(WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check)
                frame, final_state = self._wait_for_state(
                    ("BUILDER_MENU_WALL_SELECTED", "BUILDER_MENU", "HOME_VILLAGE"),
                    timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                    interval_sec=0.16,
                    min_timestamp=max(close_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                if frame is not None:
                    self.last_frame = frame

            if frame is not None and final_state in ("BUILDER_MENU", "BUILDER_MENU_WALL_SELECTED"):
                self._log(self._t("wall_log_close_menu"))
                self.adb.tap_button(
                    "builder_menu_close",
                    delay_after=False,
                    save_debug=False,
                    base_frame=frame,
                    hold_ms=self._tap_hold_ms(),
                )
                bm_close_ts = time.monotonic()
                self._sleep_anim(WALL_UI_ANIM_WAIT_MIN_SEC, WALL_UI_ANIM_WAIT_MAX_SEC, stop_check=stop_check)
                closed_frame, closed_state = self._wait_for_state(
                    ("HOME_VILLAGE",),
                    timeout_sec=WALL_STATE_WAIT_TIMEOUT_SEC,
                    interval_sec=0.16,
                    min_timestamp=max(bm_close_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                if closed_frame is not None:
                    self.last_frame = closed_frame
                # Menü hâlâ açık kaldıysa güvenli çimen alanına dokunarak ana ekrana dönmeyi garanti et
                if (
                    not self.adb.simulation_mode
                    and closed_state != "HOME_VILLAGE"
                    and not (stop_check and stop_check())
                ):
                    self._log(self._t("wall_log_menu_fallback_close", state=closed_state))
                    self.adb.tap_button(
                        "safe_grass_tap",
                        delay_after=False,
                        save_debug=False,
                        base_frame=closed_frame,
                        hold_ms=self._tap_hold_ms(),
                    )
                    grass_ts = time.monotonic()
                    self._sleep_anim(0.40, 0.52, stop_check=stop_check)
                    clean_frame, _ = self._wait_for_state(
                        ("HOME_VILLAGE",),
                        timeout_sec=1.8,
                        interval_sec=0.16,
                        min_timestamp=max(grass_ts, time.monotonic()),
                        stop_check=stop_check,
                    )
                    if clean_frame is not None:
                        self.last_frame = clean_frame
            elif (
                safety_aborted
                and not self.adb.simulation_mode
                and final_state != "HOME_VILLAGE"
                and not (stop_check and stop_check())
            ):
                # Güvenlik iptalinde yanlış seçilmiş bina/pencere kalıntısını güvenli çimen tıklamasıyla temizle
                self.adb.tap_button(
                    "safe_grass_tap",
                    delay_after=False,
                    save_debug=False,
                    base_frame=frame,
                    hold_ms=self._tap_hold_ms(),
                )
                grass_ts = time.monotonic()
                self._sleep_anim(0.40, 0.52, stop_check=stop_check)
                clean_frame, _ = self._wait_for_state(
                    ("HOME_VILLAGE",),
                    timeout_sec=1.8,
                    interval_sec=0.16,
                    min_timestamp=max(grass_ts, time.monotonic()),
                    stop_check=stop_check,
                )
                if clean_frame is not None:
                    self.last_frame = clean_frame

        elapsed_sec = time.monotonic() - batch_t0
        avg_sec = (elapsed_sec / upgraded_count) if upgraded_count > 0 else 0.0
        total_spent = spent_gold + spent_elixir
        self.last_batch_summary = {
            "upgraded_count": upgraded_count,
            "gold_upgraded": gold_upgraded,
            "elixir_upgraded": elixir_upgraded,
            "max_walls": max_walls,
            "planned_max_walls": planned_max_walls,
            "spent_gold": spent_gold,
            "spent_elixir": spent_elixir,
            "total_spent": total_spent,
            "remaining_gold": budget_gold,
            "remaining_elixir": budget_elixir,
            "stop_reason": stop_reason,
            "elapsed_sec": round(elapsed_sec, 2),
            "avg_sec_per_wall": round(avg_sec, 2),
        }
        self._log(
            self._t(
                "wall_log_cycle_done",
                count=upgraded_count,
                gold_cnt=gold_upgraded,
                elixir_cnt=elixir_upgraded,
                gold=self._fmt_m(budget_gold),
                elixir=self._fmt_m(budget_elixir),
            )
        )
        return upgraded_count
