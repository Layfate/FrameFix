import hashlib
from dataclasses import replace

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper

from framefix.domain import CancellationToken, Cancelled, ImageError
from framefix.inference.onnx import OnnxUpscaler, duration, tile_count, tile_spans
from framefix.inference.registry import MODEL, ModelSpec, install_model, verify_model


@pytest.fixture
def tiny_model(tmp_path):
    path = tmp_path / "fixture.onnx"
    scales = helper.make_tensor("scales", TensorProto.FLOAT, [4], [1, 1, 2, 2])
    roi = helper.make_tensor("roi", TensorProto.FLOAT, [0], [])
    graph = helper.make_graph(
        [
            helper.make_node(
                "Resize",
                ["pixel_values", "roi", "scales"],
                ["reconstruction"],
                mode="nearest",
                coordinate_transformation_mode="asymmetric",
            )
        ],
        "test-2x-contract",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, "h", "w"])],
        [helper.make_tensor_value_info("reconstruction", TensorProto.FLOAT, [1, 3, "oh", "ow"])],
        [scales, roi],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], ir_version=8)
    onnx.save(model, path)
    spec = ModelSpec(
        id="test-fixture",
        name="Synthetic nearest test graph (not an enhancement model)",
        filename="fixture.onnx",
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        size_bytes=path.stat().st_size,
        url="https://invalid.example/fixture",
        license="CC0",
        max_input_pixels=4096,
    )
    return path, spec


def test_model_import_verifies_hash_and_does_not_replace_good_file(tmp_path, tiny_model):
    source, spec = tiny_model
    destination = tmp_path / "installed" / spec.filename
    install_model(source, destination, spec=spec)
    assert verify_model(destination, spec)
    bad = tmp_path / "bad.onnx"
    bad.write_bytes(b"wrong")
    before = destination.read_bytes()
    with pytest.raises(ImageError, match="checksum|size"):
        install_model(bad, destination, spec=spec)
    assert destination.read_bytes() == before


def test_real_onnx_session_exact_2x_with_odd_dimensions_and_alpha(tiny_model):
    path, spec = tiny_model
    model = OnnxUpscaler(path, spec=spec)
    image = np.full((13, 17, 4), [60, 100, 140, 128], np.uint8)
    result = model.upscale(image, CancellationToken())
    assert result.shape == (26, 34, 4)
    np.testing.assert_allclose(result[10, 10], [60, 100, 140, 128], atol=1)
    assert model.providers == ["CPUExecutionProvider"]


def test_inference_ceiling_and_cancellation_are_enforced(tiny_model):
    path, spec = tiny_model
    model = OnnxUpscaler(path, spec=replace(spec, max_input_pixels=64))
    with pytest.raises(ImageError, match="limit"):
        model.upscale(np.zeros((9, 9, 4), np.uint8), CancellationToken())
    token = CancellationToken()
    token.cancel()
    with pytest.raises(Cancelled):
        model.upscale(np.zeros((2, 2, 4), np.uint8), token)


def test_missing_or_tampered_model_is_never_executed(tmp_path):
    with pytest.raises(ImageError, match="model|Model"):
        OnnxUpscaler(tmp_path / "missing.onnx")
    path = tmp_path / "bad.onnx"
    path.write_bytes(b"untrusted")
    with pytest.raises(ImageError, match="model|checksum|size"):
        OnnxUpscaler(path)


def test_registry_pins_a_revision_not_a_moving_branch():
    assert "/resolve/main/" not in MODEL.url
    assert MODEL.size_bytes == 54_428_699
    assert len(MODEL.sha256) == 64


def test_downscaled_preview_cannot_bypass_full_resolution_ai_ceiling(tiny_model, make_document):
    from framefix.domain import EditRecipe
    from framefix.imaging.pipeline import render

    path, spec = tiny_model
    model = OnnxUpscaler(path, spec=replace(spec, max_input_pixels=64))
    doc = make_document(np.full((20, 20, 4), 255, np.uint8))
    with pytest.raises(ImageError, match="limit"):
        render(doc, EditRecipe(upscale=True), max_edge=8, upscaler=model)


@pytest.mark.parametrize("size", [1, 127, 128, 129, 200, 256, 1000, 4001])
def test_tiles_cover_every_pixel_once_with_context_at_each_seam(size):
    spans = tile_spans(size, 128, 8)
    assert spans[0][2] == 0
    assert spans[-1][3] == size
    for (start, end, low, high), following in zip(spans, spans[1:], strict=False):
        assert start <= low < high <= end
        assert high == following[2]
        assert end - high >= 8
        assert following[2] - following[0] >= 8
    assert all(end - start <= 128 for start, end, _, _ in spans)


def test_tiled_upscale_matches_one_pass_and_reports_progress(tiny_model):
    path, spec = tiny_model
    rng = np.random.default_rng(2)
    image = rng.integers(0, 256, (75, 90, 4), np.uint8)
    image[:, :, 3] = 255
    whole = OnnxUpscaler(path, spec=replace(spec, max_input_pixels=10_000))
    tiled_spec = replace(spec, max_input_pixels=10_000, tile=32, overlap=4)
    tiled = OnnxUpscaler(path, spec=tiled_spec)
    seen = []
    result = tiled.upscale(image, CancellationToken(), lambda *event: seen.append(event))
    np.testing.assert_array_equal(result, whole.upscale(image, CancellationToken()))
    assert len(seen) == tile_count(90, 75, tiled_spec) > 4
    assert "left" in seen[-1][1]
    assert [percent for percent, _ in seen] == sorted(percent for percent, _ in seen)


def test_cancelling_stops_between_tiles(tiny_model):
    path, spec = tiny_model
    model = OnnxUpscaler(path, spec=replace(spec, max_input_pixels=10_000, tile=32, overlap=4))
    token, seen = CancellationToken(), []

    def progress(percent, label):
        seen.append(label)
        if len(seen) == 2:
            token.cancel()

    with pytest.raises(Cancelled):
        model.upscale(np.zeros((90, 90, 4), np.uint8), token, progress)
    assert len(seen) == 2


def test_durations_read_naturally():
    assert duration(2) == "about 5 s"
    assert duration(41) == "about 45 s"
    assert duration(600) == "about 10 min"
    assert duration(9000) == "about 2.5 hours"
