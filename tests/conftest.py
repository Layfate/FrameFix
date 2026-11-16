from pathlib import Path

import numpy as np
import pytest

from framefix.domain import ImageDocument


@pytest.fixture
def make_document():
    def create(pixels):
        rgba = np.array(pixels, dtype=np.uint8)
        rgba.setflags(write=False)
        return ImageDocument(Path("synthetic.png"), rgba, "synthetic")

    return create
