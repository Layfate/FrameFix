import hashlib
from dataclasses import replace

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper

from framefix.domain import CancellationToken, Cancelled, ImageError
from framefix.inference.onnx import OnnxUpscaler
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
