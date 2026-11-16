"""Verified float32 RGB/NCHW 2x CPU inference with alpha and size guards."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from framefix.domain import CancellationToken, ImageError, Pixels
from framefix.inference.registry import MODEL, ModelSpec, verify_model


class OnnxUpscaler:
    def __init__(self, path: Path, *, spec: ModelSpec = MODEL) -> None:
        if not verify_model(path, spec):
            raise ImageError(
                "Verified model is missing or its checksum/size is wrong. Import it again."
            )
        self.path = path
        self.spec = spec
        self._session: Any = None

    @property
    def providers(self) -> list[str]:
        return list(self._session.get_providers()) if self._session else []

    def _load(self) -> Any:
        if self._session is None:
            try:
                import onnxruntime as ort
            except ImportError as error:
                raise ImageError(
                    "Install the optional AI runtime: pip install 'framefix[ai]'."
                ) from error
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.enable_cpu_mem_arena = False
            options.log_severity_level = 3
            try:
                # Read the verified bytes again to close the path replacement gap before loading.
                data = self.path.read_bytes()
                import hashlib

                if (
                    len(data) != self.spec.size_bytes
                    or hashlib.sha256(data).hexdigest() != self.spec.sha256
                ):
                    raise ImageError(
                        "Model checksum changed before inference. Import the model again."
                    )
                self._session = ort.InferenceSession(
                    data, options, providers=["CPUExecutionProvider"]
                )
                inputs, outputs = self._session.get_inputs(), self._session.get_outputs()
                if (
                    len(inputs) != 1
                    or inputs[0].name != self.spec.input_name
                    or inputs[0].type != "tensor(float)"
                    or len(outputs) != 1
                    or outputs[0].name != self.spec.output_name
                ):
                    self._session = None
                    raise ImageError(
                        "Model input/output contract does not match the approved manifest."
                    )
            except ImageError:
                raise
            except Exception as error:
                raise ImageError("Could not start CPU inference for this model.") from error
        return self._session

    def validate_size(self, width: int, height: int) -> None:
        if height * width > self.spec.max_input_pixels or max(height, width) > self.spec.max_side:
            raise ImageError(
                f"AI input limit is {self.spec.max_input_pixels:,} pixels and "
                f"{self.spec.max_side} per side. Crop the image or turn AI off."
            )

    def upscale(self, image: Pixels, token: CancellationToken) -> Pixels:
        token.check()
        height, width = image.shape[:2]
        self.validate_size(width, height)
        session = self._load()
        token.check()
        alpha = image[:, :, 3:4].astype(np.float32) / 255
        # White matte avoids feeding arbitrary hidden RGB into the network. Undo the
        # matte against the separately resized alpha after inference.
        rgb = image[:, :, :3].astype(np.float32) / 255 * alpha + (1 - alpha)
        multiple = self.spec.pad_multiple
        pad_h, pad_w = (-height) % multiple, (-width) % multiple
        rgb = np.pad(rgb, ((0, pad_h), (0, pad_w), (0, 0)), mode="symmetric")
        tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
        try:
            output = session.run([self.spec.output_name], {self.spec.input_name: tensor})[0]
        except Exception as error:
            token.check()
            raise ImageError("CPU inference failed. Try a smaller crop or turn AI off.") from error
        token.check()
        expected = (1, 3, rgb.shape[0] * 2, rgb.shape[1] * 2)
        if output.shape != expected or not np.isfinite(output).all():
            raise ImageError("Model returned an invalid shape or non-finite pixels.")
        rgb = output[0, :, : height * 2, : width * 2].transpose(1, 2, 0)
        resized_alpha = np.asarray(
            cv2.resize(alpha, (width * 2, height * 2), interpolation=cv2.INTER_LINEAR),
            dtype=np.float32,
        )[:, :, None]
        rgb = np.divide(
            rgb - (1 - resized_alpha),
            resized_alpha,
            out=np.zeros_like(rgb),
            where=resized_alpha > 1e-5,
        )
        return np.rint(np.clip(np.concatenate((rgb, resized_alpha), axis=2), 0, 1) * 255).astype(
            np.uint8
        )
