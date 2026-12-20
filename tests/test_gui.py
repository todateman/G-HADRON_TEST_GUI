import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from ghadron_gui import camdef
from ghadron_gui.app import MainWindow
from tests.qtwait import pump, until
from tests.sim import Sim


@pytest.fixture
def win():
    app = QApplication.instance() or QApplication([])
    sim = Sim()
    w = MainWindow("127.0.0.1", sim.port, video=False)
    w.show()
    w.connect_all()
    assert until(lambda: w.arm.isEnabled() and w.param_total and len(w.values) >= w.param_total)
    yield w, sim
    w.close()
    sim.close()


def test_motion_locked_until_armed(win):
    w, sim = win
    b = w.jog["Right ▶"]
    assert not b.isEnabled()
    w.start_jog((0, 0, 1))
    pump(300)
    assert sim.rate == [0, 0, 0]
    w.arm.setChecked(True)
    b.pressed.emit()
    assert until(lambda: sim.rate[2] > 10)
    b.released.emit()
    assert until(lambda: sim.rate == [0, 0, 0])
    b.pressed.emit()
    assert until(lambda: sim.rate[2] > 10)
    w.arm.setChecked(False)
    assert until(lambda: sim.rate == [0, 0, 0])


def test_connect_sends_no_motion_or_writes(win):
    w, sim = win
    pump(500)
    assert sim.set_att == []
    assert sim.params["GB_SPD_P"][0] == 50
    assert {c[1] for c in sim.cmds} <= {511, 521, 522, 525, 527, 2504}


def test_jog_without_motor_is_reported(win):
    w, sim = win
    sim.motor = False
    w.arm.setChecked(True)
    w.speed.setValue(30)
    assert until(lambda: w.link.joints is not None)
    w.jog["Right ▶"].pressed.emit()
    pump(400)
    w.jog["Right ▶"].released.emit()
    assert "No response" in w.checks["ack"].text()


def test_gyro_calibration_needs_confirmation(win, monkeypatch):
    w, _ = win
    sent = []
    monkeypatch.setattr(w.link, "set_param", lambda *a: sent.append(a))
    p = camdef.ParamDef("GB_CALIB_GYRO", "x", "uint32")
    B = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a: B.No)
    w.write_param(p, 1)
    assert sent == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: B.Yes)
    w.write_param(p, 1)
    assert sent == [("GB_CALIB_GYRO", 1, 5)]


def test_idle_disconnect_sends_nothing_to_gimbal(win):
    w, sim = win
    w.disconnect_all()
    pump(200)
    assert sim.set_att == []


def test_param_and_record(win):
    w, sim = win
    e = w.editors["C_SOURCE"][0]
    assert e.isEnabled() and e.currentData() == 0
    e.setCurrentIndex(2)
    e.activated.emit(2)
    assert until(lambda: sim.params["C_SOURCE"][0] == 2)
    w.btn_rec.click()
    assert until(lambda: w.recording and w.btn_rec.text() == "Stop recording")
    w.btn_rec.click()
    assert until(lambda: not w.recording)
