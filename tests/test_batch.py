import threading

from imgcompress.batch import estimate, run_batch
from imgcompress.engine import Settings, compress_image
from tests.test_engine import noisy


def test_estimate_close_to_real(tmp_path):
    src = tmp_path / "big.png"
    noisy((2400, 1800)).save(src)
    s = Settings(fmt="jpg", quality=80)
    est, secs = estimate(src, s)
    real = compress_image(src, s).out_bytes
    assert real / 2 <= est <= real * 2
    assert secs > 0


def test_estimate_respects_max(tmp_path):
    src = tmp_path / "big.png"
    noisy((2400, 1800)).save(src)
    est, _ = estimate(src, Settings(fmt="webp", max_bytes=100_000))
    assert est <= 100_000


def test_batch_continues_on_error(tmp_path):
    good = tmp_path / "g.png"
    noisy((200, 200)).save(good)
    bad = tmp_path / "b.jpg"
    bad.write_bytes(b"junk")
    events = []
    res = run_batch([bad, good], Settings(fmt="jpg"), events.append)
    assert res[0].error and res[1].error is None
    assert [e["type"] for e in events] == ["start", "error", "start", "done", "finished"]


def test_cancel_stops(tmp_path):
    paths = []
    for i in range(3):
        p = tmp_path / f"{i}.png"
        noisy((100, 100)).save(p)
        paths.append(p)
    cancel = threading.Event()

    def on_event(e):
        if e["type"] == "done":
            cancel.set()

    res = run_batch(paths, Settings(fmt="jpg"), on_event, cancel)
    assert len(res) == 1
