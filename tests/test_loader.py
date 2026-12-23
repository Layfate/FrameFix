import hashlib

import numpy as np
import pytest
from PIL import Image, ImageCms

from framefix.domain import ImageError, Limits
from framefix.imaging.loader import load_image


def test_exif_orientation_applied_once_and_source_immutable(tmp_path):
    path = tmp_path / "視界.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (30, 20), "red").save(path, exif=exif)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    doc = load_image(path)
    assert doc.rgba.shape == (30, 20, 4)
    assert not doc.rgba.flags.writeable
    assert doc.source_hash == before
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert doc.width == 20 and doc.height == 30


def test_alpha_and_srgb_profile_are_retained(tmp_path):
    path = tmp_path / "alpha.png"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGBA", (3, 4), (20, 40, 60, 80)).save(path, icc_profile=profile)
    doc = load_image(path)
    np.testing.assert_array_equal(doc.rgba[0, 0], [20, 40, 60, 80])
    assert doc.icc_profile


def test_grayscale_is_rgba(tmp_path):
    path = tmp_path / "gray.bmp"
    Image.new("L", (10, 8), 81).save(path)
    assert load_image(path).rgba[0, 0].tolist() == [81, 81, 81, 255]


def test_multiframe_uses_first_with_warning(tmp_path):
    path = tmp_path / "pages.tiff"
    Image.new("RGB", (4, 4), "red").save(
        path, save_all=True, append_images=[Image.new("RGB", (4, 4), "blue")]
    )
    doc = load_image(path)
    assert doc.rgba[0, 0].tolist() == [255, 0, 0, 255]
    assert any("first" in warning.lower() for warning in doc.warnings)


def test_high_bit_depth_is_scaled_with_warning(tmp_path):
    path = tmp_path / "16bit.tiff"
    Image.fromarray(np.array([[0, 32768, 65535]], dtype=np.uint16)).save(path)
    doc = load_image(path)
    assert doc.rgba[0, :, 0].tolist() == [0, 128, 255]
    assert any("8-bit" in warning for warning in doc.warnings)


def test_corrupt_and_oversized_images_fail_cleanly(tmp_path):
    path = tmp_path / "bad.png"
    path.write_bytes(b"not an image")
    with pytest.raises(ImageError):
        load_image(path)
    Image.new("RGB", (20, 20)).save(path)
    with pytest.raises(ImageError, match="pixel"):
        load_image(path, limits=Limits(max_source_pixels=100))


def test_invalid_profile_fails_clearly(tmp_path):
    path = tmp_path / "badprofile.png"
    Image.new("RGB", (4, 4)).save(path, icc_profile=b"garbage")
    with pytest.raises(ImageError, match="profile"):
        load_image(path)


@pytest.mark.parametrize(("mode", "color"), [("L", 100), ("LA", (100, 200)), ("1", 1)])
def test_grayscale_with_an_rgb_profile_opens(tmp_path, mode, color):
    path = tmp_path / "gray.png"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new(mode, (6, 6), color).save(path, icc_profile=profile)
    doc = load_image(path)
    level = 255 if mode == "1" else 100
    np.testing.assert_allclose(doc.rgba[0, 0, :3], level, atol=1)
    assert doc.rgba[0, 0, 3] == (200 if mode == "LA" else 255)


def test_profile_for_another_color_type_is_ignored_with_a_warning(tmp_path):
    path = tmp_path / "mismatch.png"
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    Image.new("RGB", (6, 6), (10, 120, 200)).save(path, icc_profile=lab)
    doc = load_image(path)
    assert doc.rgba[0, 0].tolist() == [10, 120, 200, 255]
    assert any("profile" in warning for warning in doc.warnings)
