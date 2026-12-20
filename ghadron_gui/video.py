"""RTSP 映像の受信スレッド (PyAV)"""
from __future__ import annotations

import time

import av
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage


class VideoThread(QThread):
    frame = Signal(QImage)
    status = Signal(str, str)  # state(connecting/playing/stalled/error), message

    def __init__(self, url: str, transport: str = "tcp", parent=None):
        super().__init__(parent)
        self.url, self.transport = url, transport
        self._run = True
        self.fps = 0.0

    def stop(self):
        self._run = False

    def run(self):
        while self._run:
            self.fps = 0.0
            self.status.emit("connecting", "Connecting to video…")
            try:
                self._play()
                self._fail("error", "Video stream ended")
            except av.error.ExitError:  # 読み込みタイムアウト (interrupt callback)
                self._fail("stalled", "RTSP connected, but no video data is arriving")
            except (av.error.FFmpegError, OSError) as e:
                if isinstance(e, TimeoutError):
                    self._fail("stalled", "Timed out waiting for video data")
                else:
                    self._fail("error", f"Video error: {e.strerror or e}")
            for _ in range(20):
                if not self._run:
                    return
                time.sleep(0.1)

    def _fail(self, state, msg):
        self.fps = 0.0
        if self._run:
            self.status.emit(state, msg + " (reconnecting automatically)")

    def _play(self):
        # fflags=nobuffer は解析中に読んだパケット (最初のキーフレームを含む) を捨てるので使わない
        opts = {"rtsp_transport": self.transport, "flags": "low_delay",
                "analyzeduration": "1000000", "probesize": "500000"}
        with av.open(self.url, options=opts, timeout=(6.0, 5.0)) as c:
            if not c.streams.video:
                raise OSError("No video stream found")
            s = c.streams.video[0]
            s.codec_context.thread_type = "SLICE"
            n, t0, playing = 0, time.monotonic(), False
            for f in c.decode(s):
                if not self._run:
                    return
                now = time.monotonic()
                if not playing:
                    playing = True
                    self.status.emit("playing", f"{f.width}x{f.height} {s.codec_context.name}")
                a = f.to_ndarray(format="rgb24")
                self.frame.emit(QImage(a.data, f.width, f.height, a.strides[0],
                                       QImage.Format.Format_RGB888).copy())
                n += 1
                if now - t0 >= 1:
                    self.fps, n, t0 = n / (now - t0), 0, now
