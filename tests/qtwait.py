"""QTest.qWait は待機中に GIL を保持し、受信スレッドや模擬機を止めてしまうため使わない。"""
import time

from PySide6.QtWidgets import QApplication


def pump(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def until(cond, ms=5000):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        if cond():
            return True
        pump(10)
    return cond()
