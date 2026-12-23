import math

import numpy as np
import pytest
from PIL import Image

from framefix.domain import EditRecipe, ValidationError
from framefix.imaging.geometry import output_dimensions
from framefix.imaging.loader import load_image

LETTER = 8.5 / 11


def photographed_page(tilt, turn, lens=27.0, width=1600, height=1200, ratio=LETTER):
    """Normalized corners of a flat page seen by a pinhole camera."""
    a, b = math.radians(tilt), math.radians(turn)
    page = np.array([[-ratio, -1, 0], [ratio, -1, 0], [ratio, 1, 0], [-ratio, 1, 0]]) * 0.5
    tilted = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    turned = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    points = page @ turned.T @ tilted.T + [0.03, 0.02, 2 * lens / 27]
    focal = lens * math.hypot(width, height) / math.hypot(36, 24)
    pixels = points[:, :2] / points[:, 2:] * focal + [(width - 1) / 2, (height - 1) / 2]
    return tuple(tuple(p) for p in pixels / [width - 1, height - 1])


def shape_error(corners, lens_mm=None, page_ratio=None, truth=LETTER):
    recipe = EditRecipe(corners=corners, page_ratio=page_ratio)
    width, height = output_dimensions(1600, 1200, recipe, lens_mm)
    return abs(width / height / truth - 1)


@pytest.mark.parametrize("tilt,turn", [(0, 0), (15, 10), (30, 15), (45, 20), (-30, 25)])
@pytest.mark.parametrize("lens", [24, 50])
def test_tilted_page_gets_its_real_shape_without_metadata(tilt, turn, lens):
    assert shape_error(photographed_page(tilt, turn, lens)) < 0.01


@pytest.mark.parametrize("tilt,turn", [(30, 0), (0, 30), (45, 0)])
def test_lens_metadata_settles_a_single_axis_tilt(tilt, turn):
    corners = photographed_page(tilt, turn, lens=50)
    assert shape_error(corners, lens_mm=50) < 0.01


def test_known_page_shape_is_exact_and_follows_orientation():
    portrait = photographed_page(45, 0, lens=50)
    assert shape_error(portrait, page_ratio=11 / 8.5) < 0.005
    landscape = photographed_page(20, 5, ratio=11 / 8.5)
    assert shape_error(landscape, page_ratio=11 / 8.5, truth=11 / 8.5) < 0.005


def test_correcting_shape_never_reduces_resolution():
    corners = photographed_page(40, 10)
    width, height = output_dimensions(1600, 1200, EditRecipe(corners=corners))
    pixels = np.array(corners) * [1599, 1199]
    sides = np.linalg.norm(np.roll(pixels, -1, axis=0) - pixels, axis=1)
    assert width >= max(sides[0], sides[2]) and height >= max(sides[1], sides[3])


@pytest.mark.parametrize("ratio", [0.5, 11, math.nan])
def test_impossible_page_shape_is_rejected(ratio):
    with pytest.raises(ValidationError):
        EditRecipe(page_ratio=ratio)


def test_lens_is_read_from_the_photo_unless_it_was_cropped(tmp_path):
    exif = Image.Exif()
    exif.get_ifd(0x8769).update({41989: 26, 40962: 400, 40963: 300})
    original, cropped = tmp_path / "original.jpg", tmp_path / "cropped.jpg"
    Image.new("RGB", (400, 300)).save(original, exif=exif)
    Image.new("RGB", (400, 150)).save(cropped, exif=exif)
    assert load_image(original).lens_mm == 26
    assert load_image(cropped).lens_mm is None
