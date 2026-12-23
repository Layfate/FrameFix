"""Labeled edit controls; recipes and job lifecycles live in the main window."""

from __future__ import annotations

import math

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from framefix.domain import MAX_PAGE_RATIO, EditRecipe

CUSTOM_SHAPE = -1.0
PAGE_SHAPES: tuple[tuple[str, float | None], ...] = (
    ("Auto", None),
    ("A4", math.sqrt(2)),
    ("US Letter", 11 / 8.5),
    ("Square", 1.0),
    ("Custom", CUSTOM_SHAPE),
)


def note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


class Controls(QWidget):
    changed = Signal()
    intent_changed = Signal(str)
    corners_requested = Signal()
    numeric_corners_requested = Signal()
    clear_corners_requested = Signal()
    crop_requested = Signal()
    suggest_crop_requested = Signal()
    clear_crop_requested = Signal()
    download_requested = Signal()
    import_requested = Signal()
    sample_requested = Signal()
    preset_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumWidth(305)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 18)
        layout.setSpacing(12)
        title = QLabel("MAKE IT CLEAR")
        title.setObjectName("muted")
        layout.addWidget(title)
        self.preset = QComboBox()
        self.preset.addItems(["No cleanup", "Gentle cleanup", "Document cleanup", "Pixel art"])
        self.preset.setPlaceholderText("Custom settings")
        self.preset.setAccessibleName("Cleanup preset")
        layout.addWidget(self.preset)
        # currentTextChanged also supports keyboard/programmatic selection consistently.
        self.preset.currentTextChanged.connect(self.preset_requested)

        group = QGroupBox("GEOMETRY")
        form = QFormLayout(group)
        self.intent = QComboBox()
        for label, value in [
            ("General photo", "photo"),
            ("Document / page", "document"),
            ("Manual only", "manual"),
        ]:
            self.intent.addItem(label, value)
        form.addRow("Image type", self.intent)
        self.intent.currentIndexChanged.connect(
            lambda _: self.intent_changed.emit(self.intent.currentData())
        )
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-180, 180)
        self.angle.setDecimals(2)
        self.angle.setSingleStep(0.1)
        self.angle.setSuffix("°")
        self.angle.setAccessibleName("Counterclockwise rotation angle")
        form.addRow("Rotation", self.angle)
        self.angle.valueChanged.connect(self.changed)
        turns = QHBoxLayout()
        for label, delta in [("↶ 90°", 90), ("↷ 90°", -90)]:
            button = QPushButton(label)
            button.clicked.connect(
                lambda checked=False, d=delta: self.angle.setValue(
                    (self.angle.value() + d + 180) % 360 - 180
                )
            )
            turns.addWidget(button)
        form.addRow(turns)
        self.corners_button = QPushButton("Adjust perspective corners")
        self.corners_button.clicked.connect(self.corners_requested)
        form.addRow(self.corners_button)
        numeric = QPushButton("Edit corner coordinates…")
        numeric.clicked.connect(self.numeric_corners_requested)
        form.addRow(numeric)
        clear = QPushButton("Clear perspective")
        clear.clicked.connect(self.clear_corners_requested)
        form.addRow(clear)
        self.shape = QComboBox()
        self.shape.setAccessibleName("Page shape")
        for label, ratio in PAGE_SHAPES:
            self.shape.addItem(label, ratio)
        form.addRow("Page shape", self.shape)
        self.shape.currentIndexChanged.connect(self.changed)
        self.shape_ratio = QDoubleSpinBox()
        self.shape_ratio.setRange(1, MAX_PAGE_RATIO)
        self.shape_ratio.setDecimals(3)
        self.shape_ratio.setSingleStep(0.05)
        self.shape_ratio.setValue(1.5)
        self.shape_ratio.setAccessibleName("Long side divided by short side")
        form.addRow("Long ÷ short", self.shape_ratio)
        self.shape_ratio.valueChanged.connect(self.changed)
        self.shape_label = note("")
        form.addRow(self.shape_label)
        form.addRow(note("Corners use the original image. Rotation follows perspective."))
        layout.addWidget(group)

        group = QGroupBox("CROP")
        crop_layout = QVBoxLayout(group)
        self.crop_button = QPushButton("Draw a crop")
        self.crop_button.clicked.connect(self.crop_requested)
        crop_layout.addWidget(self.crop_button)
        self.suggest_crop_button = QPushButton("Suggest crop without borders")
        self.suggest_crop_button.clicked.connect(self.suggest_crop_requested)
        crop_layout.addWidget(self.suggest_crop_button)
        clear = QPushButton("Keep the whole canvas")
        clear.clicked.connect(self.clear_crop_requested)
        crop_layout.addWidget(clear)
        self.crop_label = note("No crop · all content retained")
        crop_layout.addWidget(self.crop_label)
        layout.addWidget(group)

        group = QGroupBox("CLEAN UP")
        form = QFormLayout(group)
        self.denoise = QSlider(Qt.Orientation.Horizontal)
        self.sharpen = QSlider(Qt.Orientation.Horizontal)
        for slider, name in [
            (self.denoise, "Denoise strength"),
            (self.sharpen, "Sharpen strength"),
        ]:
            slider.setRange(0, 100)
            slider.setAccessibleName(name)
            slider.valueChanged.connect(self.changed)
        form.addRow("Noise", self.denoise)
        form.addRow("Sharpness", self.sharpen)
        self.pixel_art = QCheckBox("Preserve pixel art")
        self.pixel_art.setToolTip("Nearest-neighbor geometry; cleanup and AI are disabled.")
        self.pixel_art.toggled.connect(self.changed)
        form.addRow(self.pixel_art)
        form.addRow(note("Edits start from the original. Zero strength leaves pixels unchanged."))
        layout.addWidget(group)

        group = QGroupBox("UPSCALE")
        box = QVBoxLayout(group)
        self.upscale = QCheckBox("AI 2× · CPU")
        self.upscale.toggled.connect(self.changed)
        box.addWidget(self.upscale)
        self.upscale_label = note("")
        box.addWidget(self.upscale_label)
        self.sample_button = QPushButton("Try AI on the middle of this view")
        self.sample_button.clicked.connect(self.sample_requested)
        box.addWidget(self.sample_button)
        self.model_label = note("Optional verified model · not installed")
        box.addWidget(self.model_label)
        box.addWidget(
            note(
                "AI runs on the processor when you export, so large images take a long "
                "time. It can change fine detail; try a sample first."
            )
        )
        self.download_button = QPushButton("Download approved model…")
        self.download_button.clicked.connect(self.download_requested)
        box.addWidget(self.download_button)
        self.import_button = QPushButton("Import model from file…")
        self.import_button.clicked.connect(self.import_requested)
        box.addWidget(self.import_button)
        layout.addWidget(group)
        layout.addStretch()

    def page_ratio(self) -> float | None:
        ratio = self.shape.currentData()
        return self.shape_ratio.value() if ratio == CUSTOM_SHAPE else ratio

    def sync(self, recipe: EditRecipe) -> None:
        blockers = [
            QSignalBlocker(widget)
            for widget in (
                self.angle,
                self.shape,
                self.shape_ratio,
                self.denoise,
                self.sharpen,
                self.pixel_art,
                self.upscale,
                self.preset,
            )
        ]
        self.angle.setValue(recipe.rotation_degrees)
        if recipe.page_ratio != self.page_ratio():
            ratios = [ratio for _, ratio in PAGE_SHAPES]
            if recipe.page_ratio in ratios:
                self.shape.setCurrentIndex(ratios.index(recipe.page_ratio))
            else:
                self.shape.setCurrentIndex(ratios.index(CUSTOM_SHAPE))
                self.shape_ratio.setValue(recipe.page_ratio or 1)
        custom = self.shape.currentData() == CUSTOM_SHAPE
        self.shape.setEnabled(recipe.corners is not None)
        self.shape_ratio.setEnabled(recipe.corners is not None and custom)
        self.denoise.setValue(round(recipe.denoise_strength * 100))
        self.sharpen.setValue(round(recipe.sharpen_strength * 100))
        self.pixel_art.setChecked(recipe.pixel_art)
        self.upscale.setChecked(recipe.upscale)
        presets = {
            (0, 0, False): "No cleanup",
            (0.25, 0.2, False): "Gentle cleanup",
            (0.2, 0.35, False): "Document cleanup",
            (0, 0, True): "Pixel art",
        }
        name = presets.get((recipe.denoise_strength, recipe.sharpen_strength, recipe.pixel_art))
        if name is None:
            self.preset.setCurrentIndex(-1)
        else:
            self.preset.setCurrentText(name)
        self.denoise.setEnabled(not recipe.pixel_art)
        self.sharpen.setEnabled(not recipe.pixel_art)
        self.upscale.setEnabled(not recipe.pixel_art)
        self.sample_button.setEnabled(not recipe.pixel_art)
        self.crop_label.setText(
            "Crop applied · draw again to replace"
            if recipe.crop
            else "No crop · all content retained"
        )
        del blockers
