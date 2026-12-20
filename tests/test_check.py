from ghadron_gui import check
from tests.sim import Sim


def test_ok_against_sim(capsys):
    sim = Sim()
    try:
        assert check.run("127.0.0.1", sim.port, wait=4) == 0
        assert sim.set_att == []  # 確認だけでジンバルへ指令しない
    finally:
        sim.close()


def test_no_response():
    assert check.run("127.0.0.1", 9, wait=0.5) == 3


def test_wrong_subnet(monkeypatch, capsys):
    monkeypatch.setattr(check, "local_ip_for", lambda ip: "10.0.0.5")
    assert check.run("192.168.144.240") == 2
    assert "192.168.144.100" in capsys.readouterr().out
