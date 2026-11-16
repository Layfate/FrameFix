"""Export configuration with explicit naming, format and JPEG matte."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from framefix.domain import ImageDocument
from framefix.imaging.exporter import ExportOptions, unique_output_path


class ExportDialog(QDialog):
    def __init__(self, document: ImageDocument, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export a new image")
        self.setMinimumWidth(510)
        self.document = document
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.format = QComboBox()
        for label, suffix in [
            ("PNG · lossless + alpha", ".png"),
            ("JPEG · white/solid background", ".jpg"),
            ("WebP · quality + alpha", ".webp"),
        ]:
            self.format.addItem(label, suffix)
        form.addRow("Format", self.format)
        self.path = QLineEdit(str(unique_output_path(document.path, document.path.parent)))
        row = QHBoxLayout()
        row.addWidget(self.path)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        form.addRow("New file", row)
        self.quality = QSpinBox()
        self.quality.setRange(1, 100)
        self.quality.setValue(92)
        self.quality.setEnabled(False)
        form.addRow("Quality", self.quality)
        self.background = QComboBox()
        self.background.addItem("White", (255, 255, 255))
        self.background.addItem("Black", (0, 0, 0))
        self.background.addItem("Neutral gray", (128, 128, 128))
        self.background.setEnabled(False)
        form.addRow("JPEG background", self.background)
        layout.addLayout(form)
        notice = QLabel(
            "Full-resolution export. Existing files are never overwritten.\n"
            "Color is saved as sRGB; EXIF and location metadata are removed."
        )
        notice.setWordWrap(True)
        notice.setObjectName("notice")
        layout.addWidget(notice)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.format.currentIndexChanged.connect(self._format_changed)

    def _format_changed(self) -> None:
        suffix = self.format.currentData()
        current = Path(self.path.text())
        self.path.setText(str(unique_output_path(self.document.path, current.parent, suffix)))
        self.quality.setEnabled(suffix != ".png")
        self.background.setEnabled(suffix == ".jpg")

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Choose a new output file",
            self.path.text(),
            "Images (*.png *.jpg *.jpeg *.webp)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if path:
            self.path.setText(path)

    def options(self) -> ExportOptions:
        return ExportOptions(
            Path(self.path.text()), self.quality.value(), self.background.currentData()
        )

    def _accept(self) -> None:
        from framefix.domain import ImageError

        try:
            options = self.options()
            suffix = options.path.suffix.lower()
            if suffix == ".jpeg":
                suffix = ".jpg"
            if suffix != self.format.currentData():
                raise ImageError("The filename extension must match the selected format.")
            if options.path.exists() or options.path.is_symlink():
                raise ImageError("That file exists. Please choose a new name.")
            if not options.path.parent.is_dir():
                raise ImageError("Choose an existing output directory.")
            self.accept()
        except ImageError as error:
            self.error_label.setText(str(error))
