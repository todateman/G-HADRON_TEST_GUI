"""G-HADRON との MAVLink (UDP) 通信。仕様は Gremsy PayloadSdk v3 に準拠。"""
from __future__ import annotations

import math
import os
import struct
import threading
import time
from collections import Counter
from typing import Callable

os.environ.setdefault("MAVLINK20", "1")
from pymavlink import mavutil  # noqa: E402

DEFAULT_IP = "192.168.144.240"
DEFAULT_PORT = 14566

SYS_ID = 1
MY_COMP = 193  # MAV_COMP_ID_ONBOARD_COMPUTER3 (SDK と同じ)
COMP_PAYLOAD = 26
COMP_CAMERA = 101
COMP_GIMBAL = 154

FLAG_RETRACT = 1  # モーター OFF
FLAG_NEUTRAL = 2  # ホーム復帰
FLAG_YAW_LOCK = 16
FLAG_MAPPING = 1 << 14
MODE_MASK = FLAG_RETRACT | FLAG_NEUTRAL | FLAG_YAW_LOCK | FLAG_MAPPING

# 可動範囲 (deg)。仕様書の "Controlled rotation range"。
# pitch は GIMBAL_DEVICE_SET_ATTITUDE のクォータニオン表現の制約で ±90 まで。
LIMIT_PITCH, LIMIT_ROLL, LIMIT_YAW = 90.0, 40.0, 160.0
MAX_RATE = 100.0  # deg/s

# ペイロード (comp 26) が DEBUG.ind で送るテレメトリ番号 (SDK の enum 順)
TELEMETRY = [
    "EO_ZOOM", "IR_ZOOM", "LRF_RANGE", "TRK_POS_X", "TRK_POS_Y", "TRK_POS_W", "TRK_POS_H",
    "TRK_STATUS", "LRF_OFFSET_X", "LRF_OFFSET_Y", "TARGET_LON", "TARGET_LAT", "TARGET_ALT",
    "PAY_LON", "PAY_LAT", "PAY_ALT", "APP_VER_X", "APP_VER_Y", "APP_VER_Z", "VIEW_MODE",
    "REC_SRC", "IR_TYPE", "PALETTE_ID", "FFC_MODE", "GB_MODE",
    "IR_TEMP_MAX", "IR_TEMP_MIN", "IR_TEMP_MEAN",
]

CMD_NAMES = {
    511: "SET_MESSAGE_INTERVAL", 512: "REQUEST_MESSAGE", 521: "REQUEST_CAMERA_INFORMATION",
    522: "REQUEST_CAMERA_SETTINGS", 525: "REQUEST_STORAGE_INFORMATION",
    527: "REQUEST_CAMERA_CAPTURE_STATUS", 530: "SET_CAMERA_MODE", 531: "SET_CAMERA_ZOOM",
    2000: "IMAGE_START_CAPTURE", 2500: "VIDEO_START_CAPTURE", 2501: "VIDEO_STOP_CAPTURE",
    2504: "REQUEST_VIDEO_STREAM_INFORMATION", 31013: "USER_4 (Gremsy)",
}
RESULT_NAMES = {0: "ACCEPTED", 1: "TEMPORARILY_REJECTED", 2: "DENIED", 3: "UNSUPPORTED",
                4: "FAILED", 5: "IN_PROGRESS", 6: "CANCELLED"}
PARAM_RESULT = {0: "ACCEPTED", 1: "VALUE_UNSUPPORTED", 2: "FAILED", 3: "IN_PROGRESS"}

_PARAM_FMT = {1: "<B", 2: "<b", 3: "<H", 4: "<h", 5: "<I", 6: "<i", 7: "<Q", 8: "<q", 9: "<f", 10: "<d"}


def decode_param(raw: bytes, ptype: int):
    fmt = _PARAM_FMT.get(ptype, "<I")
    return struct.unpack(fmt, raw[: struct.calcsize(fmt)])[0]


def encode_param(value, ptype: int) -> bytes:
    return struct.pack(_PARAM_FMT.get(ptype, "<I"), value).ljust(128, b"\0")


def euler_to_quat(roll: float, pitch: float, yaw: float) -> list[float]:
    """deg -> [w, x, y, z] (mavlink_euler_to_quaternion と同じ ZYX)"""
    cr, sr = math.cos(math.radians(roll) / 2), math.sin(math.radians(roll) / 2)
    cp, sp = math.cos(math.radians(pitch) / 2), math.sin(math.radians(pitch) / 2)
    cy, sy = math.cos(math.radians(yaw) / 2), math.sin(math.radians(yaw) / 2)
    return [cr * cp * cy + sr * sp * sy, sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy]


def clamp(v: float, lim: float) -> float:
    return max(-lim, min(lim, v))


def mode_flags(current: int, mode: str) -> int:
    """SDK examples/gimbal_set_mode.cpp と同じフラグ操作"""
    f = current & ~MODE_MASK
    return f | {"follow": 0, "lock": FLAG_YAW_LOCK, "mapping": FLAG_MAPPING,
                "off": FLAG_RETRACT, "home": FLAG_NEUTRAL}[mode]


def flags_to_mode(flags: int) -> str:
    if flags & FLAG_RETRACT:
        return "OFF"
    if flags & FLAG_NEUTRAL:
        return "HOME"
    if flags & FLAG_YAW_LOCK:
        return "LOCK"
    if flags & FLAG_MAPPING:
        return "MAPPING"
    return "FOLLOW"


class GHadronLink:
    """受信は専用スレッド。on_event(kind, data) はそのスレッドから呼ばれる。"""

    def __init__(self, on_event: Callable[[str, object], None]):
        self._on_event = on_event
        self._conn = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rate = (0.0, 0.0, 0.0)
        self._rate_active = False
        self.joints: tuple[int, int, int] | None = None
        self._motor_seq = 0
        self._commanded = False  # この接続でジンバルへ指令を送ったか
        self.flags = 0
        self.flags_known = False
        self.last_seen: dict[int, float] = {}
        self.counts: Counter = Counter()

    # ---- 接続 ----
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def alive(self, comp: int, timeout: float = 3.0) -> bool:
        return time.monotonic() - self.last_seen.get(comp, -1e9) < timeout

    def start(self, ip: str, port: int = DEFAULT_PORT):
        self.stop()
        self._stop.clear()
        self.last_seen.clear()
        self.counts.clear()
        self.flags, self.flags_known, self._commanded = 0, False, False
        self.joints = None
        self._conn = mavutil.mavlink_connection(
            f"udpout:{ip}:{port}", source_system=SYS_ID, source_component=MY_COMP,
            dialect="ardupilotmega")
        self._thread = threading.Thread(target=self._run, name="mavlink", daemon=True)
        self._thread.start()

    def stop(self):
        if not self.running:
            return
        if self._commanded:
            self.stop_motion()
        self._stop.set()
        self._thread.join(2)
        self._thread = None
        with self._lock:
            self._conn.close()
            self._conn = None

    def _send(self, fn: Callable) -> bool:
        with self._lock:
            if self._conn is None:
                return False
            try:
                fn(self._conn.mav)
                return True
            except OSError as e:
                self._on_event("error", f"Send error: {e}")
                return False

    # ---- 受信ループ ----
    def _run(self):
        next_hb = next_rate = 0.0
        requested = False
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_hb:
                self._send(lambda m: m.heartbeat_send(18, 8, 0, 0, 4))
                next_hb = now + 1
            if self._rate_active and now >= next_rate:
                self._send_rate(*self._rate)
                next_rate = now + 0.1
            try:
                msg = self._conn.recv_match(blocking=True, timeout=0.05)
            except ConnectionResetError:
                continue  # Windows: 相手の UDP ポートがまだ開いていないときに返る。起動待ちなので無視
            except OSError as e:
                self._on_event("error", f"Receive error: {e}")
                self._stop.wait(0.5)
                continue
            if msg is None or msg.get_type() == "BAD_DATA":
                continue
            comp = msg.get_srcComponent()
            self.last_seen[comp] = time.monotonic()
            self.counts[msg.get_type()] += 1
            try:
                self._handle(comp, msg)
            except Exception as e:  # 1 メッセージの異常で受信を止めない
                self._on_event("error", f"Failed to handle {msg.get_type()}: {e!r}")
            if not requested and self.alive(COMP_CAMERA) and self.alive(COMP_PAYLOAD):
                requested = True
                self.request_all()

    def _handle(self, comp: int, m):
        t = m.get_type()
        ev = self._on_event
        if t == "GIMBAL_DEVICE_ATTITUDE_STATUS":
            self.flags, self.flags_known = m.flags, True
            ev("flags", (m.flags, m.failure_flags))
        elif t == "MOUNT_ORIENTATION":
            ev("attitude", (m.pitch, m.roll, m.yaw, m.yaw_absolute))
        elif t == "MOUNT_STATUS":  # 関節角 (エンコーダー, deg)。gSDK: a=pitch b=roll c=yaw
            self.joints = (m.pointing_a, m.pointing_b, m.pointing_c)
            ev("joints", self.joints)
        elif t == "DEBUG" and comp == COMP_PAYLOAD and m.ind < len(TELEMETRY):
            ev("telemetry", (TELEMETRY[m.ind], m.value))
        elif t == "PARAM_EXT_VALUE":
            buf = bytes(m.get_msgbuf())
            payload = buf[10:10 + buf[1]].ljust(149, b"\0")  # 文字列扱いを避けて生バイトを読む
            ev("param", (m.param_id, decode_param(payload[20:148], m.param_type),
                         m.param_type, m.param_index, m.param_count))
        elif t == "PARAM_EXT_ACK":
            ev("param_ack", (m.param_id, m.param_result, PARAM_RESULT.get(m.param_result, "?")))
        elif t == "PARAM_VALUE" and comp == COMP_GIMBAL:
            ev("gimbal_param", (m.param_id, m.param_value))
        elif t == "COMMAND_ACK":
            ev("ack", (m.command, m.result, f"{CMD_NAMES.get(m.command, m.command)} → "
                                             f"{RESULT_NAMES.get(m.result, m.result)}"))
        elif t == "STORAGE_INFORMATION":
            ev("storage", (m.status, m.total_capacity, m.available_capacity))
        elif t == "CAMERA_CAPTURE_STATUS":
            ev("capture", (m.image_status, m.video_status, m.recording_time_ms, m.image_count))
        elif t == "CAMERA_SETTINGS":
            ev("camera_mode", m.mode_id)
        elif t == "CAMERA_INFORMATION":
            buf = bytes(m.get_msgbuf())
            i = buf.find(b"http")
            if i >= 0:
                ev("camera_def", buf[i:].split(b"\0")[0].decode("ascii", "replace"))
        elif t == "VIDEO_STREAM_INFORMATION":
            ev("stream", (m.name, m.uri, m.resolution_h, m.resolution_v, m.framerate, m.bitrate))
        elif t == "STATUSTEXT":
            ev("text", m.text)

    # ---- 汎用送信 ----
    def command(self, comp: int, cmd: int, *params: float) -> bool:
        p = list(params) + [0] * (7 - len(params))
        return self._send(lambda m: m.command_long_send(SYS_ID, comp, cmd, 1, *p))

    def user4(self, *params: float) -> bool:
        return self.command(COMP_PAYLOAD, 31013, *params)

    def request_all(self):
        self.request_params()
        for cmd in (521, 522, 525, 527, 2504):
            self.command(COMP_CAMERA, cmd)
        for i in range(len(TELEMETRY)):
            self.command(COMP_PAYLOAD, 511, i, 500_000, 0, 0, 0, 0, 1)
        self._send(lambda m: m.param_request_list_send(SYS_ID, COMP_GIMBAL))

    def request_params(self):
        self._send(lambda m: m.param_ext_request_list_send(SYS_ID, COMP_CAMERA))

    def set_param(self, name: str, value, ptype: int = 5) -> bool:
        raw = encode_param(value, ptype)
        return self._send(lambda m: m.param_ext_set_send(
            SYS_ID, COMP_CAMERA, name.encode(), raw, ptype))

    def read_param(self, name: str):
        self._send(lambda m: m.param_ext_request_read_send(SYS_ID, COMP_CAMERA, name.encode(), -1))

    # ---- カメラ ----
    def set_camera_mode(self, video: bool):
        self.command(COMP_CAMERA, 530, 0, 1 if video else 0)

    def capture_image(self):
        self.command(COMP_CAMERA, 2000)

    def record(self, start: bool):
        self.command(COMP_CAMERA, 2500 if start else 2501)

    def ffc_trigger(self):
        self.user4(2, 7)

    def restart_app(self, app_id: int):
        """0:payload 1:streaming 2:tracking 3:web 4:gimbal 5:reboot"""
        self.user4(4, 4, app_id)

    # ---- ジンバル ----
    def _send_attitude(self, flags: int, q, rates):
        self._commanded = True
        self._send(lambda m: m.gimbal_device_set_attitude_send(
            SYS_ID, COMP_GIMBAL, flags, q, *rates))

    def _send_rate(self, pitch, roll, yaw):
        self._send_attitude(self.flags & ~(FLAG_NEUTRAL), [math.nan] * 4,
                            [math.radians(v) for v in (roll, pitch, yaw)])

    def motor_on(self):
        """gSDK set_gimbal_motor(TURN_ON) と同じく、NEUTRAL が状態に反映されるまで繰り返し送る。
        モーターが入り、ホーム位置へ動く。結果は "motor_on" イベント (bool)。"""
        self._rate_active = False
        self._motor_seq += 1
        seq = self._motor_seq

        def work():
            ok = False
            for _ in range(10):
                if seq != self._motor_seq or self._stop.is_set():
                    return
                self._send_attitude(mode_flags(self.flags, "home"), [math.nan] * 4, (0.0, 0.0, 0.0))
                time.sleep(0.1)
                if self.flags & FLAG_NEUTRAL:
                    ok = True
                    break
            if seq == self._motor_seq:
                self._send_attitude(mode_flags(self.flags, "follow"), [math.nan] * 4, (0.0, 0.0, 0.0))
                self._on_event("motor_on", ok)

        threading.Thread(target=work, name="motor_on", daemon=True).start()

    def set_mode(self, mode: str):
        self._motor_seq += 1
        self._rate_active = False
        flags = mode_flags(self.flags, mode)
        self._send_attitude(flags, [math.nan] * 4, (0.0, 0.0, 0.0))
        if mode == "home":  # SDK と同じく NEUTRAL は 0.1 秒後に解除
            t = threading.Timer(0.1, lambda: self._send_attitude(
                flags & ~FLAG_NEUTRAL, [math.nan] * 4, (0.0, 0.0, 0.0)))
            t.daemon = True
            t.start()

    def move_angle(self, pitch: float, roll: float, yaw: float):
        self._rate_active = False
        q = euler_to_quat(clamp(roll, LIMIT_ROLL), clamp(pitch, LIMIT_PITCH), clamp(yaw, LIMIT_YAW))
        self._send_attitude(self.flags & ~FLAG_NEUTRAL, q, [math.nan] * 3)

    def move_rate(self, pitch: float, roll: float, yaw: float):
        """停止指示があるまで 10Hz で送り続ける"""
        self._rate = tuple(clamp(v, MAX_RATE) for v in (pitch, roll, yaw))
        self._rate_active = True

    def stop_motion(self):
        """速度 0 を送る。UDP の欠落に備えて 3 回送信。"""
        self._motor_seq += 1  # 実行中のモーター ON 手順も中断する
        was_active, self._rate_active = self._rate_active, False
        self._rate = (0.0, 0.0, 0.0)
        if was_active or self.flags_known:
            for _ in range(3):
                self._send_rate(0, 0, 0)
