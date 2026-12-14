import threading

from imgcompress import performance as perf
from imgcompress.batch import estimate, run_batch, startup_seconds
from imgcompress.engine import Settings
from tests.test_engine import noisy


def test_profiles():
    low, bal, mx = perf.profile("low"), perf.profile("balanced"), perf.profile("max")
    assert low.threads == 1 and low.priority == "idle" and low.pause > 0 and not low.mem_arena
    assert 1 <= bal.threads <= mx.threads <= 10
    assert perf.profile("nonsense") == bal


def test_low_power_is_slower_in_estimates():
    assert perf.ai_time_factor(perf.profile("low")) > perf.ai_time_factor(perf.profile("balanced")) \
        >= perf.ai_time_factor(perf.profile("max")) == 1.0


def test_estimate_grows_in_low_power(tmp_path):
    src = tmp_path / "a.png"
    noisy((1600, 1200)).save(src)
    _, fast = estimate(src, Settings(fmt="jpg", remove_bg=True, bg_quality="better", performance="max"))
    _, slow = estimate(src, Settings(fmt="jpg", remove_bg=True, bg_quality="better", performance="low"))
    assert slow > fast * 2
    assert startup_seconds(Settings(remove_bg=True, performance="low")) > \
        startup_seconds(Settings(remove_bg=True, performance="max")) > 0
    assert startup_seconds(Settings()) == 0


def test_priority_set_and_restored(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("imgcompress.batch.set_priority", calls.append)
    p = tmp_path / "a.png"
    noisy((50, 50)).save(p)
    run_batch([p, p], Settings(fmt="jpg", performance="low"), lambda e: None, threading.Event())
    assert calls == ["idle", "normal"]


def test_free_memory_reported():
    mb = perf.free_memory_mb()
    assert mb is None or mb > 0
