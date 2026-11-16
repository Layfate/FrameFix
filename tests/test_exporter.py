import hashlib

import numpy as np
import pytest
from PIL import Image

from framefix.domain import CancellationToken, Cancelled, EditRecipe, ImageError
from framefix.imaging.exporter import ExportOptions, export_image, unique_output_path
from framefix.imaging.loader import load_image


@pytest.mark.parametrize("suffix,format", [(".png", "PNG"), (".jpg", "JPEG"), (".webp", "WEBP")])
def test_export_decodes_at_full_resolution_and_preserves_source(tmp_path, suffix, format):
    source = tmp_path / "source.png"
    Image.new("RGBA", (40, 30), (40, 100, 180, 160)).save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    doc = load_image(source)
    output = tmp_path / ("out" + suffix)
    export_image(doc, EditRecipe(rotation_degrees=90), ExportOptions(output))
    with Image.open(output) as decoded:
        decoded.load()
        assert decoded.format == format
        assert decoded.size == (30, 40)
        assert decoded.info.get("icc_profile")
        assert not decoded.getexif()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_jpeg_alpha_flattened_to_chosen_background(tmp_path, make_document):
    doc = make_document(np.full((8, 8, 4), [255, 0, 0, 0], np.uint8))
    output = tmp_path / "white.jpg"
    export_image(doc, EditRecipe(), ExportOptions(output, quality=100, background=(20, 80, 120)))
    with Image.open(output) as decoded:
        np.testing.assert_allclose(decoded.getpixel((4, 4)), [20, 80, 120], atol=2)


def test_existing_file_and_source_are_never_overwritten(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (10, 10), "blue").save(source)
    before = source.read_bytes()
    doc = load_image(source)
    with pytest.raises(ImageError):
        export_image(doc, EditRecipe(), ExportOptions(source))
    assert source.read_bytes() == before
    existing = tmp_path / "existing.png"
    existing.write_bytes(b"precious")
    with pytest.raises(ImageError):
        export_image(doc, EditRecipe(), ExportOptions(existing))
    assert existing.read_bytes() == b"precious"


def test_collision_appearing_during_encode_does_not_overwrite(tmp_path, make_document):
    output = tmp_path / "race.png"
    doc = make_document(np.full((10, 10, 4), 255, np.uint8))

    def progress(percent, label):
        if label == "Publishing export":
            output.write_bytes(b"other process")

    with pytest.raises(ImageError):
        export_image(doc, EditRecipe(), ExportOptions(output), progress=progress)
    assert output.read_bytes() == b"other process"
    assert not list(tmp_path.glob(".framefix-*"))


def test_cancel_after_encode_removes_temporary_and_final(tmp_path, make_document):
    token = CancellationToken()
    output = tmp_path / "cancel.png"
    doc = make_document(np.full((10, 10, 4), 255, np.uint8))

    def progress(percent, label):
        if label == "Validating export":
            token.cancel()

    with pytest.raises(Cancelled):
        export_image(doc, EditRecipe(), ExportOptions(output), token=token, progress=progress)
    assert list(tmp_path.iterdir()) == []


def test_unique_name_and_extension_validation(tmp_path):
    source = tmp_path / "photo.png"
    (tmp_path / "photo_framefix.png").touch()
    assert unique_output_path(source, tmp_path, ".png").name == "photo_framefix_2.png"
    with pytest.raises(ImageError):
        ExportOptions(tmp_path / "bad.exe")
