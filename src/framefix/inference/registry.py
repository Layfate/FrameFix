"""Pinned model provenance and bounded, checksum-verified installation."""

from __future__ import annotations

import hashlib
import os
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from framefix.domain import CancellationToken, ImageError
from framefix.imaging.pipeline import Progress


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    filename: str
    sha256: str
    size_bytes: int
    url: str
    license: str
    max_input_pixels: int = 6_000_000  # the 2x result must fit the render budget
    max_side: int = 10_000
    tile: int = 128
    overlap: int = 8  # context at each seam; measured differences are invisible
    pad_multiple: int = 8
    input_name: str = "pixel_values"
    output_name: str = "reconstruction"
    scale: int = 2


MODEL = ModelSpec(
    id="swin2sr-classical-x2",
    name="Swin2SR classical 2× (Conde et al.; ONNX by Xenova)",
    filename="swin2sr-classical-x2.onnx",
    sha256="6dde3fe2440543ccae7c40d175609f83c18aeaa3d8456745c4329ef97ae744bd",
    size_bytes=54_428_699,
    url=(
        "https://huggingface.co/Xenova/swin2SR-classical-sr-x2-64/resolve/"
        "71e28a83cfb61f5dc95bafdeebf2815167914f2b/onnx/model.onnx"
    ),
    license="Apache-2.0",
)


def verify_model(path: Path, spec: ModelSpec = MODEL) -> bool:
    try:
        if path.stat().st_size != spec.size_bytes:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest() == spec.sha256
    except OSError:
        return False


def install_model(
    source: Path | None,
    destination: Path,
    *,
    spec: ModelSpec = MODEL,
    token: CancellationToken | None = None,
    progress: Progress | None = None,
) -> Path:
    """source=None explicitly requests download; UI must show origin/license first."""
    token = token or CancellationToken()
    token.check()
    temporary: Path | None = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".framefix-model-", dir=destination.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as output:
            stream = source.open("rb") if source else urllib.request.urlopen(spec.url, timeout=20)
            with stream:
                count = 0
                digest = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    token.check()
                    count += len(chunk)
                    if count > spec.size_bytes:
                        raise ImageError("Model size exceeds the approved artifact size.")
                    digest.update(chunk)
                    output.write(chunk)
                    if progress:
                        progress(min(99, int(count / spec.size_bytes * 100)), "Verifying model")
                if count != spec.size_bytes or digest.hexdigest() != spec.sha256:
                    raise ImageError("Model checksum or size does not match the approved artifact.")
            output.flush()
            os.fsync(output.fileno())
        token.check()
        os.replace(temporary, destination)
        return destination
    except OSError as error:
        raise ImageError(
            "Model installation failed. Check the file, network or model folder access."
        ) from error
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
