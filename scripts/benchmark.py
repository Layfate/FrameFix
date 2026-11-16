"""Synthetic pipeline timings; never a real-photo quality claim."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from framefix.domain import CancellationToken, EditRecipe
from framefix.imaging.detection import analyze
from framefix.imaging.exporter import ExportOptions, export_image
from framefix.imaging.loader import load_image
from framefix.imaging.pipeline import render


def peak_working_set_mib() -> float | None:
    if platform.system() != "Windows":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("faults", ctypes.c_ulong),
            ("peak", ctypes.c_size_t),
            ("working", ctypes.c_size_t),
            ("paged_peak", ctypes.c_size_t),
            ("paged", ctypes.c_size_t),
            ("nonpaged_peak", ctypes.c_size_t),
            ("nonpaged", ctypes.c_size_t),
            ("pagefile", ctypes.c_size_t),
            ("pagefile_peak", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    get_current = ctypes.windll.kernel32.GetCurrentProcess
    get_current.restype = ctypes.c_void_p
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    if get_memory(get_current(), ctypes.byref(counters), counters.cb):
        return round(counters.peak / 1024**2, 1)
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, help="Approved local model; no downloads")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = {
        "os": platform.platform(),
        "python": platform.python_version(),
        "processor": platform.processor(),
        "input": [2400, 1800],
        "repeats": 3,
        "method": "one warmup then median of 3; synthetic RGBA page",
        "seconds": {},
    }
    with tempfile.TemporaryDirectory(prefix="framefix-benchmark-") as temporary:
        directory = Path(temporary)
        image = np.full((1800, 2400, 4), [245, 242, 235, 255], np.uint8)
        cv2.rectangle(image, (350, 200), (2050, 1600), (255, 255, 255, 255), -1)
        for y in range(360, 1480, 70):
            cv2.line(image, (500, y), (1850, y), (40, 60, 70, 255), 5)
        source = directory / "page.png"
        Image.fromarray(image).save(source)
        document = load_image(source)
        recipe = EditRecipe(rotation_degrees=7, denoise_strength=0.2, sharpen_strength=0.2)
        count = 0

        def do_export() -> Path:
            nonlocal count
            count += 1
            return export_image(document, recipe, ExportOptions(directory / f"export-{count}.png"))

        operations = {
            "load": lambda: load_image(source),
            "analysis": lambda: analyze(document, "document"),
            "preview_geometry_cleanup": lambda: render(document, recipe, max_edge=1400),
            "full_geometry_cleanup": lambda: render(document, recipe),
            "full_pipeline_and_png_export": do_export,
        }
        if args.model:
            from framefix.inference.onnx import OnnxUpscaler
            from framefix.inference.registry import MODEL

            start = time.perf_counter()
            model = OnnxUpscaler(args.model)
            small = image[:64, :64].copy()
            model.upscale(small, CancellationToken())
            result["model"] = {
                "id": MODEL.id,
                "sha256": MODEL.sha256,
                "provider": model.providers,
                "input": [64, 64],
                "first_call_seconds": round(time.perf_counter() - start, 4),
            }
            operations["ai_64x64_warm"] = lambda: model.upscale(small, CancellationToken())
        for name, operation in operations.items():
            operation()
            samples = []
            for _ in range(3):
                start = time.perf_counter()
                operation()
                samples.append(time.perf_counter() - start)
            result["seconds"][name] = round(statistics.median(samples), 4)
        result["process_peak_working_set_mib"] = peak_working_set_mib()
    encoded = json.dumps(result, indent=2)
    print(encoded)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
