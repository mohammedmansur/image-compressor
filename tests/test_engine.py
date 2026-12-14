import io
import random
from pathlib import Path

import pytest
from PIL import Image

from imgcompress.engine import Settings, compress_image, output_path, resolve_format


def noisy(size=(1200, 900), mode="RGB"):
    rnd = random.Random(1)
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(0, size[1], 3):
        for x in range(0, size[0], 3):
            c = (rnd.randint(0, 255), (x * 255) // size[0], (y * 255) // size[1])
            for dy in range(3):
                for dx in range(3):
                    if x + dx < size[0] and y + dy < size[1]:
                        px[x + dx, y + dy] = c
    return img.convert(mode)


def save(img, path, **kw):
    img.save(path, **kw)
    return path


@pytest.mark.parametrize("fmt", ["jpg", "webp"])
def test_fits_under_max(tmp_path, fmt):
    src = save(noisy(), tmp_path / "a.png")
    r = compress_image(src, Settings(fmt=fmt, max_bytes=150_000))
    assert r.error is None
    assert r.out.exists() and r.out.suffix == "." + fmt
    assert r.out_bytes <= 150_000 and r.met_target


def test_png_fits_under_max(tmp_path):
    src = save(noisy(), tmp_path / "a.png")
    r = compress_image(src, Settings(fmt="png", max_bytes=400_000))
    assert r.out_bytes <= 400_000 and r.met_target


def test_unreachable_target(tmp_path):
    src = save(noisy(), tmp_path / "a.png")
    r = compress_image(src, Settings(fmt="jpg", max_bytes=200))
    assert r.met_target is False
    assert r.out.exists()


def test_remove_bg_jpg_becomes_png(tmp_path):
    src = save(noisy((200, 200)), tmp_path / "a.jpg")
    fake = lambda im: im.convert("RGBA")
    r = compress_image(src, Settings(fmt="jpg", remove_bg=True), bg_remover=fake)
    assert r.out.suffix == ".png" and r.format_changed
    assert Image.open(r.out).mode in ("RGBA", "P", "LA")


def test_resolve_keep(tmp_path):
    assert resolve_format(Path("x.JPEG"), Settings()) == ("jpg", False)
    assert resolve_format(Path("x.bmp"), Settings()) == ("png", True)


@pytest.mark.parametrize("mode", ["CMYK", "P", "LA", "I;16", "L"])
def test_odd_modes(tmp_path, mode):
    img = noisy((300, 200)).convert(mode if mode != "I;16" else "I")
    ext = "tif" if mode in ("CMYK", "I;16") else "png"
    src = save(img, tmp_path / f"a.{ext}")
    for fmt in ("jpg", "png", "webp"):
        r = compress_image(src, Settings(fmt=fmt))
        assert r.error is None, r.error


def test_alpha_to_jpg_white(tmp_path):
    src = save(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), tmp_path / "t.png")
    r = compress_image(src, Settings(fmt="jpg"))
    assert Image.open(r.out).getpixel((25, 25))[0] > 240


def test_exif_orientation(tmp_path):
    img = noisy((400, 200))
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90
    src = save(img, tmp_path / "r.jpg", exif=exif)
    r = compress_image(src, Settings(fmt="jpg"))
    assert r.size == (200, 400)


def test_output_path_no_collision(tmp_path):
    src = tmp_path / "a.png"
    src.write_bytes(b"")
    p1 = output_path(src, "jpg", None)
    p1.write_bytes(b"x")
    p2 = output_path(src, "jpg", None)
    assert p1.name == "a_compressed.jpg" and p2.name == "a_compressed_2.jpg"


def test_never_bigger_than_original(tmp_path):
    src = tmp_path / "small.jpg"
    noisy((800, 600)).save(src, quality=30)
    orig = src.stat().st_size
    r = compress_image(src, Settings(fmt="webp", max_bytes=orig * 5))
    assert r.out_bytes <= orig


def test_corrupt_file(tmp_path):
    src = tmp_path / "bad.jpg"
    src.write_bytes(b"not an image")
    r = compress_image(src, Settings())
    assert r.error and r.out is None
