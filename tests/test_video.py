import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import av
import numpy as np
from PySide6.QtWidgets import QApplication

from ghadron_gui.video import VideoThread
from tests.qtwait import until


def test_decode_h264(tmp_path):
    path = str(tmp_path / "t.mp4")
    with av.open(path, "w") as c:
        s = c.add_stream("libx264", rate=30)
        s.codec_context.width, s.codec_context.height, s.codec_context.pix_fmt = 320, 180, "yuv420p"
        a = np.zeros((180, 320, 3), np.uint8)
        a[:, :, 0] = 220  # 赤
        for _ in range(30):
            c.mux(s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")))
        c.mux(s.encode())
    app = QApplication.instance() or QApplication([])
    frames, states = [], []
    v = VideoThread(path)
    v.frame.connect(frames.append)
    v.status.connect(lambda st, m: states.append(st))
    v.start()
    until(lambda: len(frames) >= 25)
    v.stop()
    assert v.wait(5000)
    assert len(frames) >= 25 and states[:2] == ["connecting", "playing"]
    px = frames[0].pixelColor(160, 90)
    assert (frames[0].width(), frames[0].height()) == (320, 180)
    assert px.red() > 180 and px.green() < 40 and px.blue() < 40
