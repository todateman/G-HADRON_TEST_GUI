"""G-HADRON 動作確認 GUI"""
from __future__ import annotations

import argparse
import signal
import sys
import threading
import time
from urllib.parse import urlparse

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from . import camdef
from .link import (COMP_CAMERA, COMP_GIMBAL, COMP_PAYLOAD, DEFAULT_IP, DEFAULT_PORT, GHadronLink,
                   LIMIT_PITCH, LIMIT_ROLL, LIMIT_YAW, MAX_RATE, flags_to_mode)
from .video import VideoThread

OK, NG, WAIT = "#2e9d5b", "#d64545", "#c58a1a"
MAIN_PARAMS = ["C_SOURCE", "C_V_REC", "C_V_ZOOM", "C_T_ZOOM", "C_T_PALETTE", "OSD_MODE"]
FALLBACK = {  # G-HADRON から XML を取得できない場合の最小定義 (SDK mb1_sdk.h)
    "C_SOURCE": ("Camera View", ["EO/IR", "EO", "IR", "IR/EO"]),
    "C_V_ZOOM": ("EO Zoom", [f"{i}x" for i in range(1, 13)]),
    "C_T_ZOOM": ("IR Zoom", [f"{i}x" for i in range(1, 9)]),
}


class Bridge(QObject):
    event = Signal(str, object)
    defs = Signal(object, str)


class VideoView(QWidget):
    def __init__(self):
        super().__init__()
        self.image: QImage | None = None
        self.message = "Not connected"
        self.setMinimumSize(480, 270)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_frame(self, img):
        self.image, self.message = img, ""
        self.update()

    def set_message(self, msg):
        self.image, self.message = None, msg
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#14171a"))
        if self.image:
            s = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(self.rect().adjusted((self.width() - s.width()) // 2, (self.height() - s.height()) // 2,
                                             -((self.width() - s.width() + 1) // 2),
                                             -((self.height() - s.height() + 1) // 2)), self.image)
        if self.message:
            p.setPen(QColor("#d5dade"))
            p.drawText(self.rect().adjusted(20, 20, -20, -20),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)


class MainWindow(QMainWindow):
    def __init__(self, ip=DEFAULT_IP, port=DEFAULT_PORT, video=True):
        super().__init__()
        self.setWindowTitle("G-HADRON Test GUI")
        self.resize(1320, 840)
        self.port, self.use_video = port, video
        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event)
        self.bridge.defs.connect(self.on_defs)
        self.link = GHadronLink(self.bridge.event.emit)
        self.video: VideoThread | None = None
        self.defs: dict[str, camdef.ParamDef] = {}
        self.values: dict[str, tuple] = {}
        self.param_total = 0
        self.editors: dict[str, list[QWidget]] = {}
        self.tele: dict[str, float] = {}
        self.gparams: dict[str, float] = {}
        self.recording = False
        self._jog = None
        self.stream_info = None
        self.storage = None
        self.video_state = "idle"
        self.stream_uri = ""
        self._last_counts = (time.monotonic(), 0)
        self._build(ip)
        self.defs = {k: camdef.ParamDef(k, l, "uint32", [(o, i) for i, o in enumerate(opts)])
                     for k, (l, opts) in FALLBACK.items()}
        self.rebuild_params()
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()
        QApplication.instance().applicationStateChanged.connect(self._app_state)

    # ---------------------------------------------------------------- 画面構築
    def _build(self, ip):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)

        top = QHBoxLayout()
        self.ip = QLineEdit(ip)
        self.ip.setMaximumWidth(170)
        self.btn_conn = QPushButton("Connect")
        self.btn_conn.clicked.connect(self.toggle_connection)
        btn_web = QPushButton("Open G-HADRON Web UI")
        btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"http://{self.ip.text().strip()}:8000")))
        top.addWidget(QLabel("G-HADRON IP"))
        top.addWidget(self.ip)
        top.addWidget(self.btn_conn)
        top.addWidget(btn_web)
        top.addStretch()
        v.addLayout(top)

        split = QSplitter()
        v.addWidget(split, 1)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.view = VideoView()
        lv.addWidget(self.view, 1)
        self.lbl_att = QLabel("Attitude: —")
        self.lbl_att.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.lbl_joint = QLabel("Joint angles: —")
        self.lbl_joint.setWordWrap(True)
        self.lbl_tele = QLabel("—")
        lv.addWidget(self.lbl_att)
        lv.addWidget(self.lbl_joint)
        lv.addWidget(self.lbl_tele)
        lv.addWidget(self._build_checks())
        split.addWidget(left)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._scroll(self._build_control()), "Control")
        self.params_host = QWidget()
        QVBoxLayout(self.params_host)
        self.tabs.addTab(self._scroll(self.params_host), "Settings")
        self.tabs.addTab(self._build_log(), "Log")
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([720, 580])

    @staticmethod
    def _scroll(w):
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setWidget(w)
        return s

    def _build_checks(self):
        box = QGroupBox("Status")
        g = QGridLayout(box)
        self.checks = {}
        items = [("gimbal", "Gimbal link"), ("camera", "Camera link"), ("payload", "Payload link"),
                 ("attitude", "Attitude data"), ("params", "Parameters"), ("storage", "Storage"),
                 ("video", "Video"), ("source", "Gimbal control"), ("ack", "Last command")]
        for i, (k, name) in enumerate(items):
            n, val = QLabel(name), QLabel("—")
            val.setWordWrap(True)
            r, c = divmod(i, 2)
            g.addWidget(n, r, c * 2)
            g.addWidget(val, r, c * 2 + 1)
            self.checks[k] = val
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        return box

    def _build_control(self):
        w = QWidget()
        v = QVBoxLayout(w)

        # --- ジンバル ---
        gb = QGroupBox("Gimbal")
        gv = QVBoxLayout(gb)
        self.arm = QCheckBox("Enable motion (make sure the area is clear)")
        self.arm.toggled.connect(self._arm_changed)
        gv.addWidget(self.arm)

        self.motion = QWidget()
        mv = QVBoxLayout(self.motion)
        mv.setContentsMargins(0, 0, 0, 0)
        row = QGridLayout()
        self.mode_buttons = {}
        b_on = QPushButton("Motor ON (moves to home)")
        b_on.clicked.connect(self.motor_on)
        mv.addWidget(b_on)
        for key, label in [("follow", "Follow"), ("lock", "Lock"), ("mapping", "Mapping"),
                           ("home", "Home"), ("off", "Motor OFF")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _, k=key: self.set_mode(k))
            i = len(self.mode_buttons)
            row.addWidget(b, i // 3, i % 3)
            self.mode_buttons[key] = b
        mv.addLayout(row)

        pad = QGridLayout()
        self.speed = QSpinBox(minimum=1, maximum=int(MAX_RATE), value=15, suffix=" °/s")
        self.jog = {}
        for label, r, c, vec in [("▲ Up", 0, 1, (1, 0, 0)), ("◀ Left", 1, 0, (0, 0, -1)),
                                 ("Right ▶", 1, 2, (0, 0, 1)), ("▼ Down", 2, 1, (-1, 0, 0))]:
            b = QPushButton(label)
            b.setMinimumHeight(34)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.pressed.connect(lambda vec=vec: self.start_jog(vec))
            b.released.connect(self.end_jog)
            pad.addWidget(b, r, c)
            self.jog[label] = b
        pad.addWidget(self.speed, 1, 1)
        mv.addLayout(pad)
        mv.addWidget(QLabel("The gimbal moves only while an arrow is held down."))

        ang = QHBoxLayout()
        self.angles = []
        for name, lim in [("Pitch", LIMIT_PITCH), ("Roll", LIMIT_ROLL), ("Yaw", LIMIT_YAW)]:
            s = QDoubleSpinBox(minimum=-lim, maximum=lim, decimals=1, singleStep=5, suffix="°")
            ang.addWidget(QLabel(name))
            ang.addWidget(s, 1)
            self.angles.append(s)
        mv.addLayout(ang)
        go = QPushButton("Move to angle")
        go.clicked.connect(lambda: self.link.move_angle(*(s.value() for s in self.angles)))
        mv.addWidget(go)
        gv.addWidget(self.motion)

        self.btn_stop = QPushButton("STOP motion (zero rate)")
        self.btn_stop.setStyleSheet(f"background:{NG}; color:white; font-weight:600; padding:8px;")
        self.btn_stop.clicked.connect(self.link.stop_motion)
        gv.addWidget(self.btn_stop)
        self.motion.setEnabled(False)
        v.addWidget(gb)

        # --- カメラ ---
        cb = QGroupBox("Camera")
        cv = QVBoxLayout(cb)
        self.main_form = QFormLayout()
        self.main_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        cv.addLayout(self.main_form)
        r1 = QHBoxLayout()
        self.btn_photo = QPushButton("Take photo")
        self.btn_photo.clicked.connect(self.take_photo)
        self.btn_rec = QPushButton("Start recording")
        self.btn_rec.clicked.connect(self.toggle_record)
        b_ffc = QPushButton("IR correction (FFC)")
        b_ffc.clicked.connect(self.link.ffc_trigger)
        for b in (self.btn_photo, self.btn_rec, b_ffc):
            r1.addWidget(b)
        cv.addLayout(r1)
        self.lbl_cam = QLabel("—")
        cv.addWidget(self.lbl_cam)
        v.addWidget(cb)

        # --- 保守 ---
        mb = QGroupBox("Recovery")
        mh = QHBoxLayout(mb)
        b1 = QPushButton("Restart video app")
        b1.clicked.connect(lambda: self.confirm_restart(
            1, "This restarts the video streaming app on the G-HADRON. Video will drop out briefly."))
        b2 = QPushButton("Reboot payload")
        b2.clicked.connect(lambda: self.confirm_restart(
            5, "This reboots the whole payload. The connection will drop, and the gimbal may move after the reboot."))
        mh.addWidget(b1)
        mh.addWidget(b2)
        v.addWidget(mb)
        v.addStretch()
        self.controls = [cb, mb, self.arm]
        return w

    def _build_log(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.logbox = QPlainTextEdit(readOnly=True, maximumBlockCount=2000)
        self.logbox.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        v.addWidget(self.logbox)
        return w

    # ---------------------------------------------------------------- 接続
    def toggle_connection(self):
        if self.link.running:
            self.disconnect_all()
        else:
            self.connect_all()

    def connect_all(self):
        ip = self.ip.text().strip()
        self.values.clear()
        self.tele.clear()
        self.gparams.clear()
        self.storage = self.stream_info = None
        self.param_total = 0
        self._last_counts = (time.monotonic(), 0)
        self.checks["ack"].setText("—")
        try:
            self.link.start(ip, self.port)
        except OSError as e:
            QMessageBox.warning(self, "Connection error", str(e))
            return
        self.log(f"Connecting to {ip}:{self.port}")
        self.ip.setEnabled(False)
        self.btn_conn.setText("Disconnect")
        self.start_video(f"rtsp://{ip}:8554/payload")
        self.refresh()

    def disconnect_all(self):
        self.arm.setChecked(False)
        self.link.stop()
        self.stop_video()
        self.ip.setEnabled(True)
        self.btn_conn.setText("Connect")
        self.view.set_message("Not connected")
        self.lbl_att.setText("Attitude: —")
        self.lbl_tele.setText("—")
        self.log("Disconnected")
        self.refresh()

    def start_video(self, url):
        if not self.use_video:
            return
        self.stop_video()
        self.stream_uri = url
        self.video = VideoThread(url, parent=self)
        self.video.frame.connect(self.view.set_frame)
        self.video.status.connect(self.on_video)
        self.video.start()

    def stop_video(self):
        if self.video:
            v, self.video = self.video, None
            v.frame.disconnect()
            v.status.disconnect()
            v.stop()
            v.finished.connect(v.deleteLater)
            v.wait(100)
        self.video_state = "idle"

    def on_video(self, state, msg):
        if state == "connecting" and self.video_state in ("stalled", "error"):
            return  # 再接続の試行中も直前の異常表示を残す
        if state != self.video_state:
            self.log(msg)
        self.video_state = state
        if state in ("stalled", "error"):
            extra = "\nTry \"Restart video app\" under Recovery, or power-cycle the G-HADRON." if state == "stalled" else ""
            self.view.set_message(msg + extra)
        elif state == "connecting" and not self.view.message:
            self.view.set_message(msg)

    # ---------------------------------------------------------------- 受信イベント
    def on_event(self, kind, d):
        if not self.link.running and kind != "error":
            return
        if kind == "attitude":
            p, r, y, ya = d
            self.lbl_att.setText(f"Pitch {p:8.2f}°   Roll {r:8.2f}°   Yaw {y:8.2f}°   Heading {ya:8.2f}°")
        elif kind == "joints":
            p, r, y = d
            over = abs(p) > 120 or abs(r) > LIMIT_ROLL + 5 or abs(y) > LIMIT_YAW
            self.lbl_joint.setText(
                f"Joint angles  Pitch {p}°  Roll {r}°  Yaw {y}°"
                + (f'  <span style="color:{NG}">● Outside the controllable range</span>' if over else ""))
        elif kind == "motor_on":
            self.log("Motor ON: accepted by the G-HADRON" if d
                     else "Motor ON: not reflected in the G-HADRON status (check power, LED and gimbal position)")
            self._ack(d, "Motor ON " + ("accepted" if d else "had no effect"))
        elif kind == "telemetry":
            self.tele[d[0]] = d[1]
        elif kind == "param":
            name, value, ptype, _, total = d
            if total:
                self.param_total = total
            self.values[name] = (value, ptype)
            self.sync_editor(name)
        elif kind == "param_ack":
            name, code, text = d
            self.log(f"Set {name} → {text}")
            self._ack(code in (0, 3), f"{name}: {text}")
            self.link.read_param(name)
        elif kind == "gimbal_param":
            self.gparams[d[0]] = d[1]
        elif kind == "ack":
            cmd, res, text = d
            if cmd != 511:
                self.log(f"Reply: {text}")
                self._ack(res in (0, 5), text)
        elif kind == "storage":
            self.storage = d
        elif kind == "capture":
            rec = d[1] == 1
            if rec != self.recording:
                self.recording = rec
                self.log("Recording started" if rec else "Recording stopped")
            self.btn_rec.setText("Stop recording" if rec else "Start recording")
            t = d[2] // 1000
            self.lbl_cam.setText((f"● Recording {t // 60:02d}:{t % 60:02d}" if rec else "Idle")
                                 + f" / Photos: {d[3]}")
        elif kind == "stream":
            self.stream_info = d
            self.log(f"Stream: {d[0]} {d[1]} {d[2]}x{d[3]} {d[4]:.0f}fps {d[5] / 1e6:.1f}Mbps")
            if d[1].startswith("rtsp://") and d[1] != self.stream_uri:
                self.start_video(d[1])
        elif kind == "camera_def":
            host = urlparse(d).hostname
            if host != self.ip.text().strip():
                self.log(f"Camera definition skipped: its host is not the connected device: {d}")
            else:
                threading.Thread(target=self._fetch_defs, args=(d,), daemon=True).start()
        elif kind in ("text", "error"):
            self.log(str(d))

    def _ack(self, ok, text):
        self._set_check("ack", OK if ok else NG, text)

    def _fetch_defs(self, url):
        try:
            self.bridge.defs.emit(camdef.fetch(url), url)
        except Exception as e:
            self.bridge.event.emit("error", f"Cannot load camera definition ({url}): {e}")

    def on_defs(self, defs, url):
        self.defs = defs
        self.log(f"Camera definition loaded: {len(defs)} parameters ({url})")
        self.rebuild_params()

    # ---------------------------------------------------------------- パラメータ UI
    def rebuild_params(self):
        self.editors = {}
        while self.main_form.rowCount():
            self.main_form.removeRow(0)
        for n in MAIN_PARAMS:
            if n in self.defs:
                self.main_form.addRow(self.defs[n].label, self._editor(self.defs[n]))
        lay = self.params_host.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        groups: dict[str, list] = {}
        for p in self.defs.values():
            groups.setdefault(p.group, []).append(p)
        for name, ps in groups.items():
            box = QGroupBox(name)
            f = QFormLayout(box)
            f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            for p in ps:
                lab = QLabel(p.label)
                lab.setToolTip(p.name)
                f.addRow(lab, self._editor(p))
            lay.addWidget(box)
        lay.addStretch()
        for n in self.values:
            self.sync_editor(n)

    def _editor(self, p: camdef.ParamDef):
        if p.options:
            e = QComboBox()
            for label, val in p.options:
                e.addItem(label, val)
            e.setCurrentIndex(-1)
            e.activated.connect(lambda _, e=e: self.write_param(p, e.currentData()))
        else:
            e = QSpinBox()
            e.setRange(p.min if p.min is not None else 0, p.max if p.max is not None else 2**31 - 1)
            e.setSingleStep(p.step)
            e.setKeyboardTracking(False)
            e.valueChanged.connect(lambda val: self.write_param(p, val))
        e.setEnabled(False)  # 現在値を読み出すまで操作させない
        e.setToolTip(p.name)
        e.installEventFilter(self)
        e.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.editors.setdefault(p.name, []).append(e)
        return e

    def eventFilter(self, o, ev):
        # スクロール中に誤って値が変わらないよう、フォーカスのない入力欄のホイールを無効化
        if ev.type() == QEvent.Type.Wheel and isinstance(o, (QComboBox, QSpinBox)) and not o.hasFocus():
            ev.ignore()
            return True
        return super().eventFilter(o, ev)

    def sync_editor(self, name):
        if name not in self.values:
            return
        val = self.values[name][0]
        for e in self.editors.get(name, []):
            e.blockSignals(True)
            if isinstance(e, QComboBox):
                i = e.findData(val)
                if i < 0:
                    e.addItem(f"Unknown ({val})", val)
                    i = e.count() - 1
                e.setCurrentIndex(i)
            else:
                e.setValue(int(val))
            e.blockSignals(False)
            e.setEnabled(True)

    def write_param(self, p, value):
        if p.name == "GB_CALIB_GYRO" and value == 1 and QMessageBox.question(
                self, "Gyro calibration", "This starts the gimbal gyro calibration.\n"
                "Place the G-HADRON on a level, stable surface and do not touch it until calibration finishes.\n"
                "Continue?") != QMessageBox.StandardButton.Yes:
            self.sync_editor(p.name)
            return
        ptype = self.values.get(p.name, (None, p.ptype))[1]
        self.log(f"Set {p.name} = {value}")
        self.link.set_param(p.name, value, ptype)
        QTimer.singleShot(800, lambda: self.link.read_param(p.name))

    # ---------------------------------------------------------------- 操作
    def _arm_changed(self, on):
        self.motion.setEnabled(on)
        if not on:
            self.link.stop_motion()

    def start_jog(self, vec):
        if self.arm.isChecked():
            s = self.speed.value()
            self._jog = (time.monotonic(), self.link.joints, s)
            self.log("Jog: Pitch {:+d} / Yaw {:+d} °/s".format(s * vec[0], s * vec[2]))
            self.link.move_rate(*(s * x for x in vec))

    def end_jog(self):
        self.link.stop_motion()
        if not self._jog:
            return
        (t0, before, s), self._jog = self._jog, None
        # 5° 以上動くはずの操作で関節角が変わらなければ知らせる
        if before and (time.monotonic() - t0) * s >= 5 and self.link.joints == before:
            self.log("Command sent, but the joint angles did not change. The motors may be off.")
            self._ack(False, "No response to jog (motors may be off)")

    def motor_on(self):
        j = self.link.joints
        pos = f"\nCurrent joint angles: Pitch {j[0]}° / Roll {j[1]}° / Yaw {j[2]}°" if j else ""
        if QMessageBox.question(
                self, "Motor ON", "The motors turn on and the gimbal moves to home. It may make a large rotation.\n"
                "Make sure the unit is secured and that hands and cables are clear of its range of motion." + pos
                + "\nContinue?") == QMessageBox.StandardButton.Yes:
            self.log("Sending motor ON")
            self.link.motor_on()

    def set_mode(self, mode):
        self.log(f"Gimbal mode: {mode}")
        self.link.set_mode(mode)

    def take_photo(self):
        self.log("Take photo")
        self.link.set_camera_mode(False)
        QTimer.singleShot(500, self.link.capture_image)

    def toggle_record(self):
        if self.recording:
            self.link.record(False)
        else:
            self.link.set_camera_mode(True)
            QTimer.singleShot(500, lambda: self.link.record(True))

    def confirm_restart(self, app_id, text):
        if QMessageBox.question(self, "Confirm", text + "\nContinue?") == QMessageBox.StandardButton.Yes:
            self.arm.setChecked(False)
            self.log(f"Restart command sent (app_id={app_id})")
            self.link.restart_app(app_id)

    def _app_state(self, state):
        if state != Qt.ApplicationState.ApplicationActive and self.link._rate_active:
            self.link.stop_motion()

    # ---------------------------------------------------------------- 表示更新
    def _set_check(self, key, color, text):
        self.checks[key].setText(f'<span style="color:{color}">●</span> {text}')

    def refresh(self):
        on = self.link.running
        for w in self.controls:
            w.setEnabled(on and self.link.alive(COMP_CAMERA) if w is not self.arm
                         else on and self.link.alive(COMP_GIMBAL) and self.link.flags_known)
        if on and not self.arm.isEnabled() and self.arm.isChecked():
            self.arm.setChecked(False)
        self.btn_stop.setEnabled(on)
        if not on:
            for k in self.checks:
                self._set_check(k, "#888", "Not connected")
            return
        for k, c in (("gimbal", COMP_GIMBAL), ("camera", COMP_CAMERA), ("payload", COMP_PAYLOAD)):
            if self.link.alive(c):
                extra = ""
                if k == "gimbal" and {"VERSION_X", "VERSION_Y", "VERSION_Z"} <= self.gparams.keys():
                    extra = " / FW " + ".".join(str(int(self.gparams[f"VERSION_{x}"])) for x in "XYZ")
                self._set_check(k, OK, "OK" + extra)
            else:
                self._set_check(k, NG, "No response")
        now, n = time.monotonic(), self.link.counts["MOUNT_ORIENTATION"]
        t0, n0 = self._last_counts
        if now - t0 >= 1:
            hz = (n - n0) / (now - t0)
            self._last_counts = (now, n)
            fl = flags_to_mode(self.link.flags) if self.link.flags_known else "—"
            self._set_check("attitude", OK if hz > 1 else NG, f"{hz:.0f} Hz / mode {fl}")
        have, total = len(self.values), self.param_total
        self._set_check("params", OK if total and have >= total else WAIT, f"{have} / {total or '?'}")
        src = self.values.get("GB_FW_FLAG", (None,))[0]
        self._set_check("source", *{None: (WAIT, "Checking"), 1: (OK, "PC(Onboard computer)")}.get(
            src, (NG, "Not the PC. Set Settings → Control Flags to Onboard computer")))
        if self.storage:
            st, tot, avail = self.storage
            self._set_check("storage", OK if st == 2 else NG,
                            f"{avail / 1024:.1f} of {tot / 1024:.1f} GB free" if st == 2 else f"Not ready (status {st})")
        else:
            self._set_check("storage", WAIT, "Waiting")
        color, text = {"playing": (OK, f"Receiving {self.video.fps:.0f} fps" if self.video else "Receiving"),
                       "stalled": (NG, "Connected, no data"), "error": (NG, "Connection error"),
                       "connecting": (WAIT, "Connecting")}.get(self.video_state, (WAIT, "Stopped"))
        self._set_check("video", color, text)
        t = self.tele
        if "IR_TEMP_MAX" in t:
            self.lbl_tele.setText("IR temperature  max {:.1f}°C  min {:.1f}°C  mean {:.1f}°C".format(
                *(t.get(k, float("nan")) for k in ("IR_TEMP_MAX", "IR_TEMP_MIN", "IR_TEMP_MEAN"))))

    def log(self, text):
        self.logbox.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    def closeEvent(self, e):
        self.timer.stop()
        self.link.stop()
        v = self.video
        self.stop_video()
        if v:
            v.wait(8000)
        e.accept()


def main():
    ap = argparse.ArgumentParser(description="G-HADRON Test GUI")
    ap.add_argument("--ip", default=DEFAULT_IP)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="MAVLink UDP port")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--no-connect", action="store_true", help="do not connect on startup")
    a = ap.parse_args()
    app = QApplication(sys.argv[:1])
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    w = MainWindow(a.ip, a.port, not a.no_video)
    w.show()
    if not a.no_connect:
        w.connect_all()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
