"""Temporary encoding, validation and exclusive publication without overwrites."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from framefix.domain import CancellationToken, EditRecipe, ImageDocument, ImageError, Upscaler
from framefix.imaging.loader import srgb_profile
from framefix.imaging.pipeline import Progress, render

FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


@dataclass(frozen=True)
class ExportOptions:
    path: Path
    quality: int = 92
    background: tuple[int, int, int] = (255, 255, 255)

    def __post_init__(self) -> None:
        if self.path.suffix.lower() not in FORMATS:
            raise ImageError("Choose a .png, .jpg, .jpeg or .webp output filename.")
        if not 1 <= self.quality <= 100:
            raise ImageError("Export quality must be between 1 and 100.")
        if len(self.background) != 3 or any(not 0 <= v <= 255 for v in self.background):
            raise ImageError("JPEG background must contain three RGB values between 0 and 255.")


def unique_output_path(source: Path, directory: Path, suffix: str = ".png") -> Path:
    if suffix.lower() not in FORMATS:
        raise ImageError("Unsupported output extension.")
    for number in range(1, 10001):
        tag = "" if number == 1 else f"_{number}"
        candidate = directory / f"{source.stem}_framefix{tag}{suffix.lower()}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
    raise ImageError("Could not find an unused output name. Choose another directory.")


def export_image(
    document: ImageDocument,
    recipe: EditRecipe,
    options: ExportOptions,
    *,
    token: CancellationToken | None = None,
    progress: Progress | None = None,
    upscaler: Upscaler | None = None,
) -> Path:
    token = token or CancellationToken()
    output = options.path.absolute()
    temporary: Path | None = None

    def stage(percent: int, label: str) -> None:
        if progress:
            progress(percent, label)
        token.check()

    try:
        token.check()
        if output.resolve() == document.path.resolve() or output.exists() or output.is_symlink():
            raise ImageError("That file already exists or is the source. Choose a new output name.")
        if not output.parent.is_dir():
            raise ImageError("The output directory does not exist.")
        image = render(
            document,
            recipe,
            token=token,
            progress=(lambda p, label: progress(round(p * 0.7), label)) if progress else None,
            upscaler=upscaler,
        )
        stage(72, "Encoding export")
        picture = Image.fromarray(image)
        format_name = FORMATS[output.suffix.lower()]
        kwargs: dict[str, object] = {"icc_profile": document.icc_profile or srgb_profile()}
        if format_name == "JPEG":
            background = Image.new("RGBA", picture.size, (*options.background, 255))
            picture = Image.alpha_composite(background, picture).convert("RGB")
            kwargs.update(quality=options.quality, subsampling=0)
        elif format_name == "WEBP":
            kwargs.update(quality=options.quality, method=4)
        descriptor, name = tempfile.mkstemp(prefix=".framefix-", suffix=".tmp", dir=output.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "w+b") as handle:
            picture.save(handle, format=format_name, **kwargs)
            handle.flush()
            os.fsync(handle.fileno())
        stage(90, "Validating export")
        with Image.open(temporary) as decoded:
            decoded.load()
            if decoded.size != picture.size or decoded.format != format_name:
                raise ImageError("Export validation failed; no output was published.")
        stage(98, "Publishing export")
        # A same-filesystem hard link atomically creates a new name and fails if it exists.
        # Unlike replace/rename, it cannot clobber a file created after the first check.
        os.link(temporary, output)
        # Publication is the commit point. Do not check cancellation after it succeeds.
        return output
    except FileExistsError as error:
        raise ImageError("Another file now uses that name. Choose a new output name.") from error
    except OSError as error:
        raise ImageError(
            "Could not save the export. Check disk space, folder access and hard-link support."
        ) from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
