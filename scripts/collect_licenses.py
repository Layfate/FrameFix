"""Collect installed dependency notices without copying model weights or image data."""

from __future__ import annotations

import importlib.metadata
import json
import shutil
import sys
from pathlib import Path


def collect(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    inventory = []
    # Inventory the build environment as a superset; dev packages need not be bundled.
    for distribution in sorted(
        importlib.metadata.distributions(), key=lambda d: d.metadata["Name"]
    ):
        name = distribution.metadata["Name"]
        if name == "framefix":
            continue
        inventory.append(
            {
                "name": name,
                "version": distribution.version,
                "declared_license": distribution.metadata.get("License-Expression")
                or distribution.metadata.get("License", "See bundled license files"),
            }
        )
        for file in distribution.files or []:
            path = Path(str(file))
            if ".dist-info" not in str(path) or not any(
                word in str(path).lower() for word in ("license", "copying", "notice")
            ):
                continue
            source = Path(distribution.locate_file(file))
            if source.is_file():
                parts = path.parts
                start = next(i for i, part in enumerate(parts) if ".dist-info" in part) + 1
                relative = Path(*parts[start:])
                if ".." in relative.parts:
                    continue
                target = destination / name / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    (destination / "environment-inventory.json").write_text(
        json.dumps(inventory, indent=2), encoding="utf-8"
    )
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copy2(python_license, destination / "Python-LICENSE.txt")


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
