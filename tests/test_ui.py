from dataclasses import replace

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from framefix.domain import EditRecipe
from framefix.imaging.exporter import ExportOptions
from framefix.imaging.pipeline import render
from framefix.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, tmp_path):
    widget = MainWindow(model_directory=tmp_path / "models")
    widget.show()
    yield widget
    widget.close()
    qtbot.waitUntil(lambda: not widget.jobs.busy, timeout=10000)
    widget.deleteLater()


def open_sample(window, qtbot, tmp_path, name="source.png", color=(80, 120, 160, 255)):
    path = tmp_path / name
    Image.new("RGBA", (80, 60), color).save(path)
    window.open_path(path)
    qtbot.waitUntil(lambda: window.document is not None and not window.jobs.busy, timeout=10000)
    return path


def test_open_edit_undo_reset_and_compare(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    assert window.document.width == 80
    window.controls.angle.setValue(12)
    qtbot.waitUntil(lambda: window.history.can_undo and not window.jobs.busy, timeout=5000)
    assert window.history.can_undo
    window.undo()
    assert window.recipe.rotation_degrees == 0
    window.redo()
    assert window.recipe.rotation_degrees == 12
    window.reset()
    assert window.recipe == EditRecipe()
    window.compare_button.setChecked(True)
    assert window.canvas.showing_original


def test_new_image_invalidates_previous_load_and_history(window, qtbot, tmp_path):
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    Image.new("RGB", (100, 80), "red").save(first)
    Image.new("RGB", (40, 30), "blue").save(second)
    window.open_path(first)
    window.open_path(second)
    qtbot.waitUntil(
        lambda: (
            window.document is not None and window.document.path == second and not window.jobs.busy
        ),
        timeout=10000,
    )
    assert window.document.width == 40
    assert not window.history.can_undo
    assert window.document.rgba[0, 0].tolist() == [0, 0, 255, 255]


def test_corner_and_crop_signals_commit_normalized_recipe(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.begin_perspective()
    assert window.canvas.mode == "perspective"
    corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
    window.canvas.corners_committed.emit(corners)
    assert window.recipe.corners == corners
    window.begin_crop()
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=5000)
    assert window.canvas.mode == "crop"
    window.canvas.crop_committed.emit((0.1, 0.2, 0.5, 0.5))
    assert window.recipe.crop == (0.1, 0.2, 0.5, 0.5)
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=5000)


def test_keyboard_corner_nudge_changes_geometry(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.begin_perspective()
    handle = window.canvas.handles[0]
    handle.setFocus()
    before = handle.pos()
    qtbot.keyClick(window.canvas.viewport(), Qt.Key.Key_Right)
    assert handle.pos().x() > before.x()


def test_async_export_writes_snapshot_and_unlocks_controls(window, qtbot, tmp_path):
    source = open_sample(window, qtbot, tmp_path)
    before = source.read_bytes()
    output = tmp_path / "result.png"
    window.start_export(ExportOptions(output))
    assert not window.controls.isEnabled()
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=10000)
    assert output.exists()
    assert window.controls.isEnabled()
    assert source.read_bytes() == before


def test_cancel_keeps_source_and_edits(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    recipe = replace(window.recipe, rotation_degrees=15)
    window.set_recipe(recipe)
    window.cancel_job()
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=5000)
    assert window.recipe == recipe
    assert window.document is not None


def test_pixel_art_preset_disables_smoothing(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.controls.preset.setCurrentText("Pixel art")
    qtbot.waitUntil(lambda: window.recipe.pixel_art, timeout=5000)
    assert window.recipe.denoise_strength == 0
    assert not window.controls.denoise.isEnabled()


def test_changing_intent_invalidates_previous_document_suggestion(window, qtbot, tmp_path):
    from framefix.domain import GeometrySuggestion

    open_sample(window, qtbot, tmp_path)
    window.suggestion = GeometrySuggestion(
        corners=((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)), perspective_confidence=0.95
    )
    window.controls.intent.setCurrentIndex(2)
    window.apply_auto()
    assert window.recipe.corners is None
    assert window.suggestion.perspective_confidence == 0


def test_undo_exits_perspective_with_previous_geometry(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.begin_perspective()
    window.canvas.corners_committed.emit(((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)))
    window.undo()
    assert window.recipe.corners is None
    assert window.canvas.mode == "view"


def test_export_is_disabled_while_source_corners_are_displayed(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.begin_perspective()
    qtbot.wait(30)
    assert not window.export_button.isEnabled()


def test_close_during_native_work_returns_and_eventually_finishes(window, qtbot):
    import threading
    import time

    started, release = threading.Event(), threading.Event()

    def native_call(token, progress):
        started.set()
        release.wait(2)

    window.jobs.submit("preview", native_call)
    assert started.wait(1)
    before = time.monotonic()
    window.close()
    assert time.monotonic() - before < 0.1
    assert window.isVisible()
    release.set()
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=3000)
    assert not window.isVisible()


def test_reset_synchronizes_preset_selector(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.controls.preset.setCurrentText("Pixel art")
    assert window.recipe.pixel_art
    window.reset()
    assert window.controls.preset.currentText() == "No cleanup"
    window.controls.preset.setCurrentText("Pixel art")
    assert window.recipe.pixel_art


def test_editing_during_analysis_keeps_the_suggestion(window, qtbot, tmp_path):
    path = tmp_path / "page.png"
    page = Image.new("RGB", (800, 600), (40, 40, 40))
    page.paste((245, 245, 245), (150, 80, 650, 520))
    page.save(path)
    window.open_path(path)
    qtbot.waitUntil(lambda: window.document is not None and not window.jobs.busy, timeout=10000)
    window.controls.intent.setCurrentIndex(1)
    window.set_recipe(replace(window.recipe, denoise_strength=0.3))
    qtbot.waitUntil(lambda: window.suggestion.perspective_confidence > 0.8, timeout=10000)
    assert "Analyzing" not in window.notice.text()


def test_cancelled_analysis_does_not_stay_pending(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.controls.intent.setCurrentIndex(1)
    window.cancel_job()
    qtbot.waitUntil(lambda: not window.jobs.busy, timeout=5000)
    qtbot.wait(60)
    assert not window.jobs.busy
    assert "Analyzing" not in window.notice.text()


def test_rotating_after_a_crop_clears_it_and_says_so(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    window.set_recipe(replace(window.recipe, crop=(0.1, 0.1, 0.8, 0.8)))
    window.controls.angle.setValue(25)
    assert window.recipe.rotation_degrees == 25
    assert window.recipe.crop is None
    assert "crop" in window.notice.text().lower()


def test_quarter_turn_keeps_the_same_cropped_content(window, qtbot, tmp_path):
    from framefix.imaging.pipeline import render

    path = tmp_path / "quarters.png"
    image = Image.new("RGB", (80, 60), "red")
    image.paste("blue", (0, 0, 40, 30))
    image.save(path)
    window.open_path(path)
    qtbot.waitUntil(lambda: window.document is not None and not window.jobs.busy, timeout=10000)
    window.set_recipe(replace(window.recipe, crop=(0, 0, 0.5, 0.5)))
    for angle, size in ((90, (40, 30)), (-180, (30, 40)), (-90, (40, 30)), (0, (30, 40))):
        window.controls.angle.setValue(angle)
        assert window.recipe.crop is not None
        result = render(window.document, window.recipe)
        assert result.shape[:2] == size
        assert (result[:, :, :3] == (0, 0, 255)).all()


def test_page_shape_control_round_trips_through_undo(window, qtbot, tmp_path):
    open_sample(window, qtbot, tmp_path)
    assert not window.controls.shape.isEnabled()
    corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
    window.set_recipe(replace(window.recipe, corners=corners))
    assert window.controls.shape.isEnabled()
    window.controls.shape.setCurrentText("A4")
    assert window.recipe.page_ratio == pytest.approx(2**0.5)
    window.controls.shape.setCurrentText("Custom")
    window.controls.shape_ratio.setValue(2)
    qtbot.waitUntil(lambda: window.history.current == window.recipe, timeout=5000)
    assert window.recipe.page_ratio == 2
    assert (
        "0.5" in window.controls.shape_label.text() or "2.0" in window.controls.shape_label.text()
    )
    window.undo()
    assert window.controls.shape.currentText() != "Custom"
    window.redo()
    assert window.controls.shape.currentText() == "Custom"
    window.controls.clear_corners_requested.emit()
    assert window.recipe.page_ratio is None


def open_large(window, qtbot, tmp_path):
    rng = np.random.default_rng(6)
    path = tmp_path / "large.png"
    Image.fromarray(rng.integers(0, 256, (1500, 2800, 3), np.uint8)).save(path)
    window.open_path(path)
    qtbot.waitUntil(lambda: window.document is not None and not window.jobs.busy, timeout=10000)


def grab(window):
    window.canvas.viewport().repaint()
    picture = window.canvas.viewport().grab().toImage()
    picture = picture.convertToFormat(QImage.Format.Format_RGBA8888)
    data = np.frombuffer(picture.constBits(), np.uint8)
    return data.reshape(picture.height(), picture.bytesPerLine() // 4, 4)[:, :, :3].copy()


def test_full_size_view_shows_the_exported_pixels(window, qtbot, tmp_path):
    open_large(window, qtbot, tmp_path)
    window.controls.sharpen.setValue(50)
    qtbot.waitUntil(lambda: window.history.can_undo and not window.jobs.busy, timeout=10000)
    assert window.canvas.visible_region() is None  # the fitted preview is sharp enough
    window.canvas.actual_size()
    assert window.zoom_label.text() == "100%"
    qtbot.waitUntil(lambda: window.canvas._detail is not None, timeout=10000)
    shown = grab(window)
    full = render(window.document, window.recipe)[:, :, :3]
    # Find where the middle of the screen sits in the export, then compare exactly.
    x, y = window.canvas.center_pixel()
    row, column = shown.shape[0] // 2, shown.shape[1] // 2
    patch = shown[row : row + 60, column : column + 60].astype(int)
    errors = [
        np.abs(full[y + dy : y + dy + 60, x + dx : x + dx + 60] - patch).mean()
        for dy in range(-3, 4)
        for dx in range(-3, 4)
    ]
    assert min(errors) < 1


def test_comparing_at_full_size_keeps_the_spot(window, qtbot, tmp_path):
    open_large(window, qtbot, tmp_path)
    window.canvas.actual_size()
    qtbot.waitUntil(lambda: window.canvas._detail is not None, timeout=10000)
    before = window.canvas.center_pixel()
    window.compare_button.setChecked(True)
    assert window.canvas._detail is None  # never the edited pixels over the original
    qtbot.waitUntil(lambda: window.canvas._detail is not None, timeout=10000)
    assert window.zoom_label.text() == "100%"
    assert window.canvas.center_pixel() == before


class FakeUpscaler:
    seconds_per_tile = 2.0

    def __init__(self):
        self.calls = []

    def validate_size(self, width, height):
        pass

    def upscale(self, image, token, progress=None):
        self.calls.append(image.shape[:2])
        return image.repeat(2, axis=0).repeat(2, axis=1)


def test_ai_runs_only_for_a_sample_or_an_export(window, qtbot, tmp_path):
    open_large(window, qtbot, tmp_path)
    fake = window._upscaler = FakeUpscaler()
    window.controls.upscale.setChecked(True)
    window.controls.sharpen.setValue(20)
    qtbot.waitUntil(lambda: window.history.can_undo and not window.jobs.busy, timeout=10000)
    assert fake.calls == []
    assert "5,600 × 3,000" in window.controls.upscale_label.text()
    window.controls.sample_button.click()
    qtbot.waitUntil(lambda: window.canvas._sample is not None, timeout=10000)
    assert fake.calls == [(128, 128)]
    window.controls.sharpen.setValue(30)
    qtbot.waitUntil(lambda: window.canvas._sample is None, timeout=10000)
    window.set_recipe(replace(window.recipe, crop=(0, 0, 0.1, 0.1)))
    window.start_export(ExportOptions(tmp_path / "ai.png"))
    qtbot.waitUntil(lambda: window._saved_path is not None, timeout=10000)
    assert Image.open(tmp_path / "ai.png").size == (560, 300)


def test_too_large_ai_export_is_explained_before_it_starts(window, qtbot, tmp_path):
    path = tmp_path / "huge.png"
    Image.new("RGB", (3200, 2400)).save(path)
    window.open_path(path)
    qtbot.waitUntil(lambda: window.document is not None and not window.jobs.busy, timeout=10000)
    assert "too large for AI" in window.controls.upscale_label.text()
