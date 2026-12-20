import math
import time

import pytest

from ghadron_gui import link as L
from ghadron_gui.camdef import parse
from tests.sim import Sim


def wait(cond, t=4):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def rig():
    sim, ev = Sim(), []
    lk = L.GHadronLink(lambda k, d: ev.append((k, d)))
    lk.start("127.0.0.1", sim.port)
    assert wait(lambda: lk.flags_known and lk.alive(26) and lk.alive(101))
    yield sim, lk, ev
    lk.stop()
    sim.close()


def test_params_roundtrip(rig):
    sim, lk, ev = rig
    got = lambda: {d[0]: d[1] for k, d in ev if k == "param"}
    assert wait(lambda: len(got()) == len(sim.params))
    assert got()["GB_SPD_P"] == 50 and got()["C_G_AE_COMP"] == -3
    lk.set_param("C_T_PALETTE", 4)
    lk.set_param("C_G_AE_COMP", -7, 6)
    assert wait(lambda: sim.params["C_T_PALETTE"][0] == 4 and sim.params["C_G_AE_COMP"][0] == -7)
    assert wait(lambda: sum(k == "param_ack" and d[1] == 0 for k, d in ev) == 2)


def test_rate_then_stop(rig):
    sim, lk, _ = rig
    lk.move_rate(10, 0, 500)  # yaw は上限で制限される
    assert wait(lambda: sim.att[0] > 2)
    assert sim.rate[2] == pytest.approx(L.MAX_RATE, abs=0.1)
    assert len(sim.set_att) >= 2  # 継続送信
    lk.stop_motion()
    assert wait(lambda: sim.rate == [0, 0, 0])
    n = len(sim.set_att)
    time.sleep(0.4)
    assert len(sim.set_att) <= n + 2 and sim.rate == [0, 0, 0]


def test_disconnect_stops_motion(rig):
    sim, lk, _ = rig
    lk.move_rate(0, 0, 20)
    assert wait(lambda: sim.rate[2] > 10)
    lk.stop()
    assert wait(lambda: sim.rate == [0, 0, 0])


def test_angle(rig):
    sim, lk, _ = rig
    lk.move_angle(-30, 10, 45)
    assert wait(lambda: sim.att == pytest.approx([-30, 10, 45], abs=0.1))
    lk.move_angle(0, 0, 400)
    assert wait(lambda: sim.att == pytest.approx([0, 0, L.LIMIT_YAW], abs=0.1))


def test_modes(rig):
    sim, lk, _ = rig
    for m, f in [("lock", 16), ("mapping", 1 << 14), ("off", 1), ("follow", 0)]:
        lk.set_mode(m)
        assert wait(lambda: sim.flags == f), m
    lk.set_mode("home")
    assert wait(lambda: any(a.flags == 2 for a in sim.set_att))
    assert wait(lambda: sim.flags == 0)


def test_motor_on_retries_until_accepted(rig):
    sim, lk, ev = rig
    sim.motor, sim.drop_home = False, 3
    lk.motor_on()
    assert wait(lambda: ("motor_on", True) in ev)
    assert sim.motor and wait(lambda: sim.flags == 0)


def test_stop_cancels_motor_on(rig):
    sim, lk, ev = rig
    sim.motor, sim.drop_home = False, 99
    lk.motor_on()
    time.sleep(0.15)
    lk.stop_motion()
    time.sleep(1.2)
    assert not any(k == "motor_on" for k, _ in ev) and not sim.motor


def test_camera_commands(rig):
    sim, lk, ev = rig
    lk.record(True)
    assert wait(lambda: any(k == "capture" and d[1] == 1 for k, d in ev))
    lk.restart_app(1)
    assert wait(lambda: (26, 31013, 4, 4, 1) in sim.cmds)


def test_quat_is_unit():
    assert math.hypot(*L.euler_to_quat(20, -70, 130)) == pytest.approx(1)


def test_camdef():
    d = parse(b'<m><parameter name="A" type="int32" min="-5" max="5"><description>AA</description></parameter>'
              b'<parameter name="C_T_X"><options><option name="a" value="3"/></options></parameter></m>')
    assert d["A"].min == -5 and d["A"].ptype == 6 and d["C_T_X"].options == [("a", 3)]
