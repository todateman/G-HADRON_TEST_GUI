"""模擬 G-HADRON (UDP)。実物を動かさずに GUI とリンク層を試験するためのもの。"""
import math
import os
import struct
import threading
import time

os.environ.setdefault("MAVLINK20", "1")
from pymavlink import mavutil
from pymavlink.dialects.v20 import ardupilotmega as M

PARAMS = {"C_SOURCE": (0, 5), "C_V_REC": (0, 5), "C_V_ZOOM": (0, 5), "C_T_ZOOM": (0, 5),
          "C_T_PALETTE": (0, 5), "GB_SPD_P": (50, 5), "C_G_AE_COMP": (-3, 6)}


class Sim:
    def __init__(self, port=0):
        self.conn = mavutil.mavudp(f"127.0.0.1:{port}", input=True, source_system=1,
                                   source_component=154)
        self.port = self.conn.port.getsockname()[1]
        self.params = dict(PARAMS)
        self.att = [0.0, 0.0, 0.0]  # pitch roll yaw
        self.rate = [0.0, 0.0, 0.0]
        self.flags, self.motor, self.drop_home = 0, True, 0
        self.set_att, self.cmds = [], []
        self.recording = 0
        self._run, self.seen = True, False
        self.mav = {c: M.MAVLink(self.conn, srcSystem=1, srcComponent=c) for c in (26, 101, 154)}
        self.t = threading.Thread(target=self.loop, daemon=True)
        self.t.start()

    def close(self):
        self._run = False
        self.t.join(2)
        self.conn.close()

    def send_param(self, name):
        v, t = self.params[name]
        raw = struct.pack("<i" if t == 6 else "<I", v).ljust(128, b"\0")
        self.mav[101].param_ext_value_send(name.encode(), raw, t, len(self.params),
                                           list(self.params).index(name))

    def loop(self):
        last, nxt, hb = time.time(), 0, 0
        while self._run:
            m = self.conn.recv_match(blocking=True, timeout=0.01)
            if m:
                self.seen = True
                self.handle(m)
            now = time.time()
            for i in range(3):
                self.att[i] += self.rate[i] * (now - last) * self.motor
            last = now
            if not self.seen:  # GUI から最初のパケットが来るまで宛先が不明
                continue
            if now > nxt:
                nxt = now + 0.05
                self.mav[154].mount_orientation_send(0, self.att[1], self.att[0], self.att[2], self.att[2])
                self.mav[154].mount_status_send(0, 0, *(int(v) for v in self.att))
                self.mav[154].gimbal_device_attitude_status_send(0, 0, 0, self.flags, [1, 0, 0, 0], 0, 0, 0, 0)
            if now > hb:
                hb = now + 0.3
                for c in self.mav.values():
                    c.heartbeat_send(0, 8, 0, 0, 4)
                self.mav[101].storage_information_send(0, 0, 1, 2, 1000, 100, 900, 0, 0)
                self.mav[101].camera_capture_status_send(0, 0, self.recording, 0, 0, 900)
                self.mav[26].debug_send(0, 25, 22.5)

    def handle(self, m):
        t = m.get_type()
        if t == "PARAM_EXT_REQUEST_LIST":
            for n in self.params:
                self.send_param(n)
        elif t == "PARAM_EXT_REQUEST_READ":
            self.send_param(m.param_id)
        elif t == "PARAM_EXT_SET":
            b = bytes(m.get_msgbuf())
            raw = b[10:10 + b[1]].ljust(147, b"\0")[18:146]  # sys, comp, id[16], value[128], type
            self.params[m.param_id] = (struct.unpack("<i" if m.param_type == 6 else "<I", raw[:4])[0], m.param_type)
            self.mav[101].param_ext_ack_send(m.param_id.encode(), raw, m.param_type, 0)
        elif t == "COMMAND_LONG":
            self.cmds.append((m.target_component, m.command, m.param1, m.param2, m.param3))
            if m.command in (2500, 2501):
                self.recording = int(m.command == 2500)
            self.mav[m.target_component].command_ack_send(m.command, 0)
        elif t == "GIMBAL_DEVICE_SET_ATTITUDE":
            self.set_att.append(m)
            if m.flags & 2 and self.drop_home > 0:  # 最初の数回を取りこぼす状況を再現
                self.drop_home -= 1
                return
            self.flags = m.flags
            if m.flags & 2:
                self.motor = True
            if m.flags & 1:
                self.motor = False
            if not math.isnan(m.angular_velocity_x):
                self.rate = [math.degrees(v) for v in
                             (m.angular_velocity_y, m.angular_velocity_x, m.angular_velocity_z)]
            if not math.isnan(m.q[0]):
                w, x, y, z = m.q
                self.rate = [0, 0, 0]
                self.att = [math.degrees(math.asin(max(-1, min(1, 2 * (w * y - z * x))))),
                            math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))),
                            math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))]


if __name__ == "__main__":
    s = Sim(14566)
    print("Simulated G-HADRON: 127.0.0.1:14566  (Ctrl-C to quit)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        s.close()
