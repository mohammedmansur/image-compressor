import numpy as np

from imgcompress.background import BackgroundRemover, keep_main_subject, model_for
from imgcompress.engine import Settings, compress_image
from tests.test_engine import noisy


def test_model_for():
    assert model_for("fast") == "u2net"
    assert model_for("better") == "isnet-general-use"
    assert model_for("best") == "birefnet-general"
    assert model_for("best", portrait=True) == "birefnet-portrait"
    assert model_for("nonsense") == "u2net"


def test_keep_main_subject_removes_specks():
    a = np.zeros((200, 200), np.uint8)
    a[50:150, 50:150] = 255   # subject (10000 px)
    a[5:8, 5:8] = 255         # speck (9 px)
    a[180:190, 10:190] = 255  # big second part (1800 px) - kept
    out = keep_main_subject(a)
    assert out[100, 100] == 255
    assert out[6, 6] == 0
    assert out[185, 100] == 255


def test_model_load_out_of_memory_is_friendly(tmp_path, monkeypatch):
    import rembg

    def boom(name, **kwargs):
        raise RuntimeError("[ONNXRuntimeError] : 1 : FAIL : Load model failed:bad allocation")

    monkeypatch.setattr(rembg, "new_session", boom)
    monkeypatch.setattr(BackgroundRemover, "_sessions", {})
    src = tmp_path / "a.png"
    noisy((100, 100)).save(src)
    r = compress_image(src, Settings(remove_bg=True, bg_quality="better"))
    assert r.error.startswith("Not enough free memory")


def test_run_out_of_memory_is_friendly(tmp_path, monkeypatch):
    import rembg

    def boom(*a, **k):
        raise RuntimeError("[ONNXRuntimeError] : 1 : FAIL : bad allocation")

    monkeypatch.setattr(BackgroundRemover, "_sessions", {BackgroundRemover("better").key: object()})
    monkeypatch.setattr(rembg, "remove", boom)
    src = tmp_path / "a.png"
    noisy((100, 100)).save(src)
    r = compress_image(src, Settings(remove_bg=True, bg_quality="better"))
    assert r.error.startswith("Not enough free memory")


def test_remover_picks_model():
    assert BackgroundRemover("best", portrait=True).model == "birefnet-portrait"


def test_settings_quality_reaches_remover(tmp_path, monkeypatch):
    seen = {}

    class Fake:
        def __init__(self, quality="fast", portrait=False, performance="balanced"):
            seen["args"] = (quality, portrait, performance)

        def __call__(self, img):
            return img.convert("RGBA")

    monkeypatch.setattr("imgcompress.background.BackgroundRemover", Fake)
    src = tmp_path / "a.png"
    noisy((100, 100)).save(src)
    r = compress_image(src, Settings(remove_bg=True, bg_quality="best", bg_portrait=True, performance="low"))
    assert r.error is None
    assert seen["args"] == ("best", True, "low")
