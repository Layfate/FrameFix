"""Desktop orchestration: immutable snapshots, history and generation-safe jobs."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from framefix.branding import application_icon, logo_path
from framefix.domain import (
    CORNER_MARGIN,
    CancellationToken,
    EditRecipe,
    FrameFixError,
    GeometrySuggestion,
    History,
    ImageDocument,
    Quad,
    Region,
    turn_crop,
)
from framefix.imaging.detection import analyze
from framefix.imaging.exporter import ExportOptions, export_image
from framefix.imaging.geometry import (
    fit_preview,
    output_dimensions,
    resolved_ratio,
    suggest_crop,
)
from framefix.imaging.loader import load_image
from framefix.imaging.pipeline import render
from framefix.inference.onnx import SECONDS_PER_TILE, OnnxUpscaler, duration, tile_count
from framefix.inference.registry import MODEL, install_model
from framefix.services.jobs import JobEvent, JobManager
from framefix.ui.canvas import DEFAULT_CORNERS, ImageCanvas
from framefix.ui.controls import Controls
from framefix.ui.export_dialog import ExportDialog

SAMPLE_SIDE = 128  # one AI tile, a few seconds of work
DETAIL_MARGIN = 128  # rendered around the visible part so short pans stay sharp


class MainWindow(QMainWindow):
    def __init__(self, *, model_directory: Path | None = None) -> None:
        super().__init__()
        self.setWindowIcon(application_icon())
        self.setWindowTitle("FrameFix · A better angle")
        self.resize(1280, 850)
        self.setMinimumSize(900, 640)
        self.document: ImageDocument | None = None
        self.history = History()
        self._recipe = EditRecipe()
        self.suggestion = GeometrySuggestion()
        self.jobs = JobManager()
        self._upscaler: OnnxUpscaler | None = None
        self._lock_operation: str | None = None
        self._closing = False
        self._analysis_wanted = False
        self._detail_wanted = False
        self._saved_path: Path | None = None
        self.model_directory = (
            model_directory
            or Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.AppLocalDataLocation
                )
            )
            / "models"
        )

        self.toolbar = QToolBar("Image actions", self)
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        brand = QWidget()
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(4)
        logo = QLabel()
        logo.setAccessibleName("FrameFix official logo")
        logo.setPixmap(
            QPixmap(str(logo_path())).scaled(
                40,
                40,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        brand_layout.addWidget(logo)
        wordmark = QLabel("framefix")
        wordmark.setObjectName("brand")
        brand_layout.addWidget(wordmark)
        self.toolbar.addWidget(brand)
        self.open_button = self._tool("Open image", self.open_dialog, "Ctrl+O")
        self.auto_button = self._tool("Apply auto-fix", self.apply_auto, "Ctrl+L")
        self.undo_button = self._tool("Undo", self.undo, "Ctrl+Z")
        self.redo_button = self._tool("Redo", self.redo, "Ctrl+Shift+Z")
        self.reset_button = self._tool("Reset", self.reset)
        spacer = QWidget()
        from PySide6.QtWidgets import QSizePolicy

        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(spacer)
        self.export_button = self._tool("Export image…", self.export_dialog, "Ctrl+Shift+S")
        self.export_button.setObjectName("primary")

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)
        self.notice = QLabel("Open an image to begin. All processing stays on your device.")
        self.notice.setObjectName("notice")
        self.notice.setWordWrap(True)
        self.notice.setMargin(4)
        center_layout.addWidget(self.notice)
        self.canvas = ImageCanvas()
        center_layout.addWidget(self.canvas, 1)
        canvas_tools = QHBoxLayout()
        canvas_tools.setContentsMargins(16, 10, 16, 10)
        self.compare_button = QPushButton("View original")
        self.compare_button.setCheckable(True)
        self.compare_button.setToolTip(
            "Compare with the source. Hold Space over the canvas for a quick look."
        )
        self.compare_button.toggled.connect(self.canvas.compare)
        canvas_tools.addWidget(self.compare_button)
        self.done_button = QPushButton("Done adjusting")
        self.done_button.clicked.connect(self.end_adjustment)
        self.done_button.hide()
        canvas_tools.addWidget(self.done_button)
        canvas_tools.addStretch()
        fit = QPushButton("Fit")
        fit.clicked.connect(self.canvas.fit)
        canvas_tools.addWidget(fit)
        actual = QPushButton("100%")
        actual.setToolTip("Show the real full-size pixels, exactly as they will be exported.")
        actual.clicked.connect(self.canvas.actual_size)
        canvas_tools.addWidget(actual)
        self.zoom_label = QLabel("—")
        canvas_tools.addWidget(self.zoom_label)
        center_layout.addLayout(canvas_tools)

        self.controls = Controls()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.controls)
        scroll.setMinimumWidth(330)
        splitter = QSplitter()
        splitter.addWidget(center)
        splitter.addWidget(scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([910, 350])
        self.setCentralWidget(splitter)
        self.dimensions_label = QLabel("No image")
        self.statusBar().addWidget(self.dimensions_label)
        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(120)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_job)
        self.cancel_button.hide()
        self.statusBar().addPermanentWidget(self.cancel_button)

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(180)
        self.preview_timer.timeout.connect(self._flush_controls)
        self.detail_timer = QTimer(self)
        self.detail_timer.setSingleShot(True)
        self.detail_timer.setInterval(120)
        self.detail_timer.timeout.connect(self._want_detail)
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(20)
        self.poll_timer.timeout.connect(self._poll)
        self.poll_timer.start()

        self.canvas.file_dropped.connect(lambda path: self.open_path(Path(path)))
        self.canvas.zoom_changed.connect(lambda value: self.zoom_label.setText(f"{value:.0%}"))
        self.canvas.view_changed.connect(self.detail_timer.start)
        self.canvas.compare_held.connect(
            lambda held: self.canvas.compare(held or self.compare_button.isChecked())
        )
        self.canvas.corners_committed.connect(self._corners_committed)
        self.canvas.crop_committed.connect(self._crop_committed)
        self.controls.changed.connect(self._controls_changed)
        self.controls.intent_changed.connect(self._intent_changed)
        self.controls.corners_requested.connect(self.begin_perspective)
        self.controls.numeric_corners_requested.connect(self.numeric_corners)
        self.controls.clear_corners_requested.connect(
            lambda: self.set_recipe(replace(self.recipe, corners=None, page_ratio=None, crop=None))
        )
        self.controls.crop_requested.connect(self.begin_crop)
        self.controls.clear_crop_requested.connect(
            lambda: self.set_recipe(replace(self.recipe, crop=None))
        )
        self.controls.suggest_crop_requested.connect(self.propose_crop)
        self.controls.preset_requested.connect(self._preset)
        self.controls.download_requested.connect(self.download_model)
        self.controls.import_requested.connect(self.import_model)
        self.controls.sample_requested.connect(self.try_upscale)
        self._model_status()
        self._sync_actions()

    @property
    def recipe(self) -> EditRecipe:
        return self._recipe

    def _tool(self, text: str, callback: Any, shortcut: str | None = None) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(callback)
        if shortcut:
            button.setToolTip(f"{text} ({shortcut})")
            binding = QShortcut(QKeySequence(shortcut), self)
            binding.activated.connect(button.click)
        self.toolbar.addWidget(button)
        return button

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open an image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
        )
        if path:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> None:
        if self._closing or self._lock_operation in {"export", "model"}:
            return
        self.preview_timer.stop()
        self._lock_operation = "load"
        intent = self.controls.intent.currentData()

        def work(token: CancellationToken, progress: Any) -> Any:
            progress(10, "Opening image")
            document = load_image(path, token=token)
            preview = fit_preview(document.rgba, 1400)
            progress(60, "Analyzing geometry")
            suggestion = analyze(document, intent, token=token)
            return document, preview, suggestion

        self.jobs.submit("load", work)
        self.status_label.setText("Opening image…")
        self._sync_actions()

    def _controls_changed(self) -> None:
        if not self.document or self._lock_operation:
            return
        try:
            pixel_art = self.controls.pixel_art.isChecked()
            crop = self.recipe.crop
            if crop is not None:
                # A crop belongs to one rotated canvas; only quarter turns map exactly.
                crop = turn_crop(crop, self.controls.angle.value() - self.recipe.rotation_degrees)
                ratio_changed = self.controls.page_ratio() != self.recipe.page_ratio
                if ratio_changed and self.recipe.rotation_degrees % 90:
                    crop = None
                if crop is None:
                    self.notice.setText("The canvas changed, so the crop was cleared. Crop again.")
            self._recipe = replace(
                self.recipe,
                rotation_degrees=self.controls.angle.value(),
                page_ratio=self.controls.page_ratio(),
                crop=crop,
                denoise_strength=0 if pixel_art else self.controls.denoise.value() / 100,
                sharpen_strength=0 if pixel_art else self.controls.sharpen.value() / 100,
                pixel_art=pixel_art,
                upscale=False if pixel_art else self.controls.upscale.isChecked(),
            )
            self.controls.sync(self.recipe)
            self.preview_timer.start()
        except FrameFixError as error:
            self._show_error(error)

    def _intent_changed(self, intent: str) -> None:
        self.suggestion = GeometrySuggestion(diagnostics="Analyzing the selected image type…")
        self.notice.setText(self.suggestion.diagnostics)
        self._analysis_wanted = True
        # Drop any preview or analysis for the old type; _run_idle_work restarts what is needed.
        self._submit_preview()

    def _run_idle_work(self) -> None:
        """Analysis waits for edits instead of being replaced by them."""
        if self.jobs.busy or self._lock_operation or self._closing or not self.document:
            return
        if self._analysis_wanted:
            document, intent = self.document, self.controls.intent.currentData()
            self.jobs.submit("analysis", lambda token, _: analyze(document, intent, token=token))
        elif self._detail_wanted and not self.preview_timer.isActive():
            self._detail_wanted = False
            self._submit_detail(self.document)

    def _want_detail(self) -> None:
        self._detail_wanted = True

    def _submit_detail(self, document: ImageDocument) -> None:
        """Replace the visible part of a zoomed-in preview with full-size pixels."""
        visible = self.canvas.visible_region()
        if visible is None or self.canvas.has_detail(visible):
            return
        source = self.canvas.source_visible
        recipe = EditRecipe() if source else replace(self.recipe, upscale=False)
        if self.canvas.mode == "crop":
            recipe = replace(recipe, crop=None)
        width, height = output_dimensions(document.width, document.height, recipe, document.lens_mm)
        region = (
            max(0, visible[0] - DETAIL_MARGIN),
            max(0, visible[1] - DETAIL_MARGIN),
            min(width, visible[2] + DETAIL_MARGIN),
            min(height, visible[3] + DETAIL_MARGIN),
        )

        def work(token: CancellationToken, _: Any) -> Any:
            return render(document, recipe, region=region, token=token), region, source

        self.jobs.submit("detail", work)

    def _flush_controls(self) -> None:
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        self._submit_preview()

    def set_recipe(self, recipe: EditRecipe, *, commit: bool = True) -> None:
        if not self.document or self._lock_operation:
            return
        self.preview_timer.stop()
        self._recipe = recipe
        if commit:
            self.history.commit(recipe)
        self.controls.sync(recipe)
        self._submit_preview()

    def _submit_preview(self) -> None:
        if not self.document or self._lock_operation or self._closing:
            return
        document, recipe = self.document, self.recipe
        self.controls.shape_label.setText(self._shape_note())
        self.controls.upscale_label.setText(self._upscale_note())

        def work(token: CancellationToken, progress: Any) -> Any:
            # AI is far too slow for every edit; it runs for a sample or an export.
            fast = replace(recipe, upscale=False)
            image = render(document, fast, max_edge=1400, token=token, progress=progress)
            return image, output_dimensions(document.width, document.height, fast, document.lens_mm)

        self.jobs.submit("preview", work)
        self._sync_actions()

    def _shape_note(self) -> str:
        if self.document is None or self.recipe.corners is None:
            return "Page shape applies after a perspective correction."
        size = self.document.width, self.document.height
        ratio, assumed = resolved_ratio(*size, self.recipe, self.document.lens_mm)
        shape = f"Width ÷ height: {ratio:.3f}. "
        if assumed:
            return shape + "This is an estimate; choose the real shape if you know it."
        return shape + "Pages keep their real shape instead of looking stretched."

    def _upscale_note(self) -> str:
        if self.document is None:
            return "Open an image to see how long AI 2× would take."
        width, height = output_dimensions(
            self.document.width, self.document.height, self.recipe, self.document.lens_mm
        )
        if width * height > MODEL.max_input_pixels or max(width, height) > MODEL.max_side:
            return (
                f"{width:,} × {height:,} is too large for AI 2×. Crop to "
                f"{MODEL.max_input_pixels / 1e6:g} megapixels or less."
            )
        speed = self._upscaler.seconds_per_tile if self._upscaler else SECONDS_PER_TILE
        needed = duration(tile_count(width, height) * speed)
        return f"{width * 2:,} × {height * 2:,} result. Exporting takes {needed}."

    def try_upscale(self) -> None:
        """Run AI on one small square so its effect can be judged before a long export."""
        if not self.document or self._lock_operation or self.canvas.mode != "view":
            return
        self._flush_controls()
        self.compare_button.setChecked(False)
        document, recipe = self.document, replace(self.recipe, upscale=True)
        width, height = output_dimensions(document.width, document.height, recipe, document.lens_mm)
        center = self.canvas.center_pixel()
        left = min(max(0, center[0] - SAMPLE_SIDE // 2), max(0, width - SAMPLE_SIDE))
        top = min(max(0, center[1] - SAMPLE_SIDE // 2), max(0, height - SAMPLE_SIDE))
        region: Region = (
            left,
            top,
            min(width, left + SAMPLE_SIDE),
            min(height, top + SAMPLE_SIDE),
        )

        def work(token: CancellationToken, progress: Any) -> Any:
            upscaler = self._get_upscaler()
            preview = render(document, replace(recipe, upscale=False), max_edge=1400, token=token)
            sample = render(
                document, recipe, region=region, token=token, progress=progress, upscaler=upscaler
            )
            return preview, (width, height), sample, region

        self.jobs.submit("sample", work)
        self.status_label.setText("Trying AI 2× on a small square…")
        self._sync_actions()

    def _get_upscaler(self) -> OnnxUpscaler:
        if self._upscaler is None:
            self._upscaler = OnnxUpscaler(self.model_directory / MODEL.filename)
        return self._upscaler

    def undo(self) -> None:
        if self.document and not self._lock_operation:
            self.canvas.clear_overlay()
            self.history.commit(self.recipe)
            self.set_recipe(self.history.undo(), commit=False)

    def redo(self) -> None:
        if self.document and not self._lock_operation:
            self.canvas.clear_overlay()
            self.set_recipe(self.history.redo(), commit=False)

    def reset(self) -> None:
        if self.document and not self._lock_operation:
            self.canvas.clear_overlay()
            self.history.commit(self.recipe)
            self.set_recipe(self.history.reset(), commit=False)
            self.notice.setText("Reset to original. You can undo this reset.")

    def apply_auto(self) -> None:
        if not self.document or self._lock_operation:
            return
        self.history.commit(self.recipe)
        recipe = self.suggestion.apply(self.recipe)
        if recipe == self.recipe:
            self.notice.setText(self.suggestion.diagnostics)
        else:
            self.set_recipe(recipe)
            self.notice.setText("Proposed geometry applied. Review the result; Undo is available.")

    def begin_perspective(self) -> None:
        if not self.document or self._lock_operation:
            return
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        self.jobs.cancel()
        self.compare_button.setChecked(False)
        self.canvas.begin_perspective(self.recipe.corners or self.suggestion.corners)
        self.done_button.show()
        self.notice.setText(
            "Drag corners around the page in the original image. "
            "Arrow keys nudge a focused handle. Choose Done adjusting to review."
        )
        self._sync_actions()

    def _corners_committed(self, corners: Quad) -> None:
        try:
            self.set_recipe(replace(self.recipe, corners=corners, crop=None))
        except FrameFixError as error:
            self._show_error(error)

    def numeric_corners(self) -> None:
        if not self.document or self._lock_operation:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Perspective corners · original image percentages")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        fields = []
        for label, (x, y) in zip(
            ("Top left", "Top right", "Bottom right", "Bottom left"),
            self.recipe.corners or DEFAULT_CORNERS,
            strict=True,
        ):
            row = QHBoxLayout()
            pair = []
            for axis, value in (("X", x), ("Y", y)):
                spin = QDoubleSpinBox()
                spin.setRange(-100 * CORNER_MARGIN, 100 + 100 * CORNER_MARGIN)
                spin.setDecimals(2)
                spin.setSuffix("%")
                spin.setValue(value * 100)
                spin.setAccessibleName(f"{label} {axis} percent")
                row.addWidget(spin)
                pair.append(spin)
            fields.append(pair)
            form.addRow(label, row)
        layout.addLayout(form)
        error_label = QLabel()
        error_label.setWordWrap(True)
        layout.addWidget(error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )

        def accept() -> None:
            corners: Quad = tuple((pair[0].value() / 100, pair[1].value() / 100) for pair in fields)  # type: ignore[assignment]
            try:
                self.set_recipe(replace(self.recipe, corners=corners, crop=None))
                dialog.accept()
            except FrameFixError as error:
                error_label.setText(str(error))

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def end_adjustment(self) -> None:
        self.canvas.clear_overlay()
        self.done_button.hide()
        self._submit_preview()

    def begin_crop(self) -> None:
        self._crop_job("crop")

    def propose_crop(self) -> None:
        self._crop_job("crop-proposal")

    def _crop_job(self, name: str) -> None:
        if not self.document or self._lock_operation:
            return
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        self.compare_button.setChecked(False)
        self.canvas.clear_overlay()
        document, recipe = self.document, replace(self.recipe, crop=None, upscale=False)

        def work(token: CancellationToken, progress: Any) -> Any:
            image = render(document, recipe, max_edge=1400, token=token, progress=progress)
            crop = suggest_crop(image) if name == "crop-proposal" else None
            token.check()
            size = output_dimensions(document.width, document.height, recipe, document.lens_mm)
            return image, crop, size

        self.jobs.submit(name, work)
        self._sync_actions()

    def _crop_committed(self, crop: Any) -> None:
        try:
            self.canvas.clear_overlay()
            self.done_button.hide()
            self.set_recipe(replace(self.recipe, crop=crop))
        except FrameFixError as error:
            self._show_error(error)

    def _preset(self, name: str) -> None:
        values = {
            "No cleanup": (0, 0, False),
            "Gentle cleanup": (0.25, 0.2, False),
            "Document cleanup": (0.2, 0.35, False),
            "Pixel art": (0, 0, True),
        }
        if name in values:
            noise, sharp, pixel_art = values[name]
            self.set_recipe(
                replace(
                    self.recipe,
                    denoise_strength=noise,
                    sharpen_strength=sharp,
                    pixel_art=pixel_art,
                    upscale=False,
                )
            )

    def export_dialog(self) -> None:
        if not self.document or self._lock_operation:
            return
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        dialog = ExportDialog(self.document, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.start_export(dialog.options())

    def start_export(self, options: ExportOptions) -> None:
        if not self.document or self._lock_operation:
            return
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        document, recipe = self.document, self.recipe
        self._lock_operation = "export"

        def work(token: CancellationToken, progress: Any) -> Path:
            return export_image(
                document,
                recipe,
                options,
                token=token,
                progress=progress,
                upscaler=self._get_upscaler() if recipe.upscale else None,
            )

        self.jobs.submit("export", work)
        self.status_label.setText("Rendering full-resolution export…")
        self._sync_actions()

    def _model_status(self) -> None:
        runtime = importlib.util.find_spec("onnxruntime") is not None
        present = (self.model_directory / MODEL.filename).is_file()
        text = "Model present · verified before use" if present else "Approved model not installed"
        self.controls.model_label.setText(
            text + (" · CPU runtime ready" if runtime else " · install optional AI runtime")
        )

    def download_model(self) -> None:
        if self._lock_operation:
            return
        message = (
            f"Download {MODEL.name}?\n\nSize: 54.4 MB\nLicense: {MODEL.license}\n"
            f"Origin: {MODEL.url}\nSHA-256: {MODEL.sha256}\n\n"
            "Only model bytes are downloaded. Your images are never uploaded."
        )
        answer = QMessageBox.question(self, "Install optional AI model", message)
        if answer == QMessageBox.StandardButton.Yes:
            self._install_model(None)

    def import_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import the approved Swin2SR model", "", "ONNX model (*.onnx)"
        )
        if path:
            self._install_model(Path(path))

    def _install_model(self, source: Path | None) -> None:
        if self._lock_operation:
            return
        self.preview_timer.stop()
        self.history.commit(self.recipe)
        self._lock_operation = "model"
        self.jobs.submit(
            "model",
            lambda token, progress: install_model(
                source, self.model_directory / MODEL.filename, token=token, progress=progress
            ),
        )
        self._sync_actions()

    def cancel_job(self) -> None:
        self.preview_timer.stop()
        if self._lock_operation in {"export", "model"}:
            # Preserve a result that has already crossed its atomic publication point.
            self.jobs.cancel(invalidate=False)
            self.status_label.setText("Cancellation requested; waiting for the current stage…")
        else:
            self.jobs.cancel()
            self._lock_operation = None
            if self._analysis_wanted:
                self._finish_analysis(
                    GeometrySuggestion(diagnostics="Analysis cancelled. Adjust manually.")
                )
            self.status_label.setText("Cancelled. Source and edits retained.")
        self._sync_actions()

    def _finish_analysis(self, suggestion: GeometrySuggestion) -> None:
        self._analysis_wanted = False
        self.suggestion = suggestion
        if self.canvas.mode == "view":  # keep crop and corner instructions readable
            self.notice.setText(suggestion.diagnostics)

    def _poll(self) -> None:
        for event in self.jobs.poll():
            if event.kind == "progress":
                percent, label = event.value
                self.progress.setValue(percent)
                self.status_label.setText(label)
            elif event.kind == "result":
                self._result(event)
            elif event.kind in {"error", "cancelled"}:
                self._lock_operation = None
                if event.name == "analysis":
                    self._finish_analysis(GeometrySuggestion())
                if event.kind == "error":
                    self._show_error(event.error)
                else:
                    self.status_label.setText("Cancelled. No partial export was published.")
        if self._closing and not self.jobs.busy:
            self.close()
        self._run_idle_work()
        self._sync_actions()

    def _result(self, event: JobEvent) -> None:
        if event.name == "load":
            self.document, preview, self.suggestion = event.value
            self._analysis_wanted = False
            self.history = History()
            self._recipe = EditRecipe()
            self.controls.sync(self.recipe)
            self.canvas.clear_overlay()
            self.compare_button.setChecked(False)
            self.canvas.set_original(preview, self.document.width)
            self.canvas.set_result(preview, self.document.width)
            self.controls.shape_label.setText(self._shape_note())
            self.controls.upscale_label.setText(self._upscale_note())
            self.done_button.hide()
            self._lock_operation = None
            self.setWindowTitle(f"{self.document.path.name} · FrameFix")
            self.dimensions_label.setText(
                f"{self.document.width:,} × {self.document.height:,} · sRGB"
            )
            self.notice.setText(" ".join(self.document.warnings) or self.suggestion.diagnostics)
            self.status_label.setText("Ready · source preserved")
        elif event.name == "preview":
            image, size = event.value
            self.canvas.set_result(image, size[0], keep_mode=self.canvas.mode == "perspective")
            self.status_label.setText(f"Preview ready · result is {size[0]:,} × {size[1]:,}")
        elif event.name == "detail":
            image, region, source = event.value
            if source == self.canvas.source_visible:
                self.canvas.show_detail(image, region)
        elif event.name == "sample":
            preview, size, image, region = event.value
            self.canvas.set_result(preview, size[0])
            self.canvas.show_sample(image, region)
            self.controls.upscale_label.setText(self._upscale_note())
            self.status_label.setText("AI sample ready · nothing was exported")
            self.notice.setText(
                "The square in the middle shows AI 2×; around it is the normal result. "
                "Any edit removes the sample."
            )
        elif event.name == "analysis":
            self._finish_analysis(event.value)
        elif event.name in {"crop", "crop-proposal"}:
            image, proposal, size = event.value
            self.canvas.set_result(image, size[0])
            self.canvas.begin_crop()
            self.done_button.show()
            self.notice.setText(
                "Draw a rectangle on the uncropped result. "
                "Selection applies immediately and can be undone."
            )
            if proposal:
                self.canvas.show_crop_proposal(proposal)
                answer = QMessageBox.question(
                    self,
                    "Review crop proposal",
                    f"Keep the outlined rectangle ({proposal[2]:.0%} width × "
                    f"{proposal[3]:.0%} height)?\nContent outside this rectangle "
                    "will be cropped. You can undo it.",
                )
                if answer == QMessageBox.StandardButton.Yes:
                    self._crop_committed(proposal)
            elif event.name == "crop-proposal":
                self.notice.setText(
                    "No border crop was needed or no safe rectangle was found. "
                    "Draw a crop manually if desired."
                )
        elif event.name == "export":
            self._saved_path = event.value
            self._lock_operation = None
            self.notice.setText(f"Export saved: {event.value}")
            self.status_label.setText("Export complete · original unchanged")
        elif event.name == "model":
            self._upscaler = None
            self._lock_operation = None
            self._model_status()
            self.notice.setText(
                "Verified model installed. AI 2× is opt-in; try a sample before a long export."
            )

    def _show_error(self, error: Exception | None) -> None:
        text = (
            str(error)
            if isinstance(error, FrameFixError)
            else "Processing failed. Try a smaller image or another file."
        )
        self.notice.setText(text)
        self.status_label.setText("Could not complete this operation · source unchanged")

    def _sync_actions(self) -> None:
        loaded = self.document is not None
        unlocked = self._lock_operation is None and not self._closing
        self.controls.setEnabled(loaded and unlocked)
        self.auto_button.setEnabled(loaded and unlocked and self.canvas.mode == "view")
        self.export_button.setEnabled(loaded and unlocked and self.canvas.mode == "view")
        if self.canvas.mode == "view":
            self.done_button.hide()
        self.reset_button.setEnabled(loaded and unlocked)
        self.undo_button.setEnabled(
            loaded and unlocked and (self.history.can_undo or self.recipe != self.history.current)
        )
        self.redo_button.setEnabled(loaded and unlocked and self.history.can_redo)
        self.compare_button.setEnabled(loaded and unlocked and self.canvas.mode == "view")
        self.open_button.setEnabled(
            self._lock_operation not in {"export", "model"} and not self._closing
        )
        working = self.jobs.busy and self.jobs.current != "detail"
        self.progress.setVisible(working)
        self.cancel_button.setVisible(working and not self._closing)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.preview_timer.stop()
        if self.jobs.busy:
            self._closing = True
            self.jobs.cancel(invalidate=self._lock_operation not in {"export", "model"})
            self.status_label.setText("Finishing the active stage before closing…")
            self._sync_actions()
            event.ignore()
        else:
            self.poll_timer.stop()
            self.jobs.close()
            event.accept()
