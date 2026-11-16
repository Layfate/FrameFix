"""Create the portable Windows release ZIP and checksums from a verified build."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

# FrameFix has no video workflow and uses Python, rather than Qt, for downloads.
# Omit unused FFmpeg and the old, unused Qt OpenSSL backend from public artifacts.
OMIT = {
    "_internal/cv2/opencv_videoio_ffmpeg4140_64.dll",
    "_internal/libcrypto-3-x64.dll",
    "_internal/libssl-3-x64.dll",
    "_internal/PySide6/plugins/tls/qopensslbackend.dll",
}


def package(build_directory: Path, output_directory: Path, tag: str) -> Path:
    if not (build_directory / "FrameFix.exe").is_file():
        raise ValueError("Build directory must contain FrameFix.exe")
    if output_directory.resolve().is_relative_to(build_directory.resolve()):
        raise ValueError("Release output must be outside the build directory")
    source_manifest = output_directory / "THIRD_PARTY_SOURCES.json"
    sources = json.loads(source_manifest.read_text(encoding="utf-8"))
    for item in sources:
        path = output_directory / item["filename"]
        with path.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != item["sha256"]:
            raise ValueError(f"Source checksum mismatch: {path.name}")
    output = output_directory / f"FrameFix-{tag}-Windows-x64.zip"
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(build_directory.rglob("*")):
            if path.is_file():
                relative = path.relative_to(build_directory).as_posix()
                if relative not in OMIT:
                    archive.write(path, "FrameFix/" + relative)
        archive.write(source_manifest, "FrameFix/THIRD_PARTY_SOURCES.json")
    assets = [output, source_manifest] + [output_directory / x["filename"] for x in sources]
    checksums = []
    for path in assets:
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        checksums.append(f"{digest}  {path.name}")
    (output_directory / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-directory", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    print(package(args.build_directory, args.output_directory, args.tag))
