"""Zoom/pan image canvas with source-space corners and transformed-space crop.

The scene is measured in preview pixels. When the user zooms past what the preview holds,
the window supplies the visible part at full size, drawn on top of the preview.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
)

from framefix.branding import logo_path
from framefix.domain import CORNER_MARGIN, Crop, Pixels, Quad, Region

DEFAULT_CORNERS: Quad = ((0.03, 0.03), (0.97, 0.03), (0.97, 0.97), (0.03, 0.97))


def pixmap(pixels: Pixels) -> QPixmap:
    height, width = pixels.shape[:2]
    image = QImage(pixels.data, width, height, pixels.strides[0], QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(image.copy())


class _Handle(QGraphicsEllipseItem):
    def __init__(self, canvas: ImageCanvas, position: QPointF, label: str) -> None:
        super().__init__(-7, -7, 14, 14)
        self.canvas = canvas
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsFocusable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
            | QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations
        )
        self.setBrush(QColor("#c4f6e4"))
        self.setPen(QPen(QColor("#172b24"), 2))
        self.setZValue(3)
        self.setToolTip(f"{label} corner. Drag or use arrow keys (Shift: 10 pixels).")
        self.setPos(position)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene():
            # A page corner may lie just outside the photo.
            rect = self.canvas.image_item.boundingRect()
            width, height = rect.width() - 1, rect.height() - 1
            low, high = -CORNER_MARGIN, 1 + CORNER_MARGIN
            return QPointF(
                min(max(value.x(), low * width), high * width),
                min(max(value.y(), low * height), high * height),
            )
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.canvas.update_corner_lines()
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        self.canvas.commit_corners()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        movements: dict[int, tuple[int, int]] = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        movement = movements.get(event.key())
        if movement:
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self.setPos(self.pos() + QPointF(movement[0] * step, movement[1] * step))
            self.canvas.commit_corners()
            event.accept()
        else:
            super().keyPressEvent(event)


class ImageCanvas(QGraphicsView):
    corners_committed = Signal(object)
    crop_committed = Signal(object)
    zoom_changed = Signal(float)
    view_changed = Signal()
    file_dropped = Signal(str)
    compare_held = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.image_item = self.scene().addPixmap(QPixmap())
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setBackgroundBrush(QBrush(QColor("#11151c")))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Image preview. Wheel to zoom; drag to pan.")
        self._original = QPixmap()
        self._result = QPixmap()
        self._original_width = 0  # full-size pixels across, not preview pixels
        self._result_width = 0
        self._detail: QGraphicsPixmapItem | None = None
        self._detail_region: Region | None = None
        self._sample: QGraphicsPixmapItem | None = None
        self._logo = QPixmap(str(logo_path())).scaled(
            112, 112, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.showing_original = False
        self.mode = "view"
        self.handles: list[_Handle] = []
        self._lines: list[QGraphicsItem] = []
        self._crop_item: QGraphicsRectItem | None = None
        self._crop_start: QPointF | None = None
        self._fit = True

    def set_original(self, image: Pixels, full_width: int | None = None) -> None:
        self._original = pixmap(image)
        self._original_width = full_width or image.shape[1]

    def set_result(
        self, image: Pixels, full_width: int | None = None, *, keep_mode: bool = False
    ) -> None:
        old_size = self.image_item.pixmap().size()
        self._result = pixmap(image)
        self._result_width = full_width or image.shape[1]
        self._remove(self._sample)
        self._sample = None
        if not keep_mode:
            self.clear_overlay()
        self._show()
        if self._fit or old_size != self.image_item.pixmap().size():
            self.fit()

    def compare(self, original: bool) -> None:
        self.showing_original = original
        if self.mode == "view":
            old_size = self.image_item.pixmap().size()
            self._show()
            # Images of one size line up, so keep the spot being compared.
            if self._fit or old_size != self.image_item.pixmap().size():
                self.fit()

    @property
    def source_visible(self) -> bool:
        return self.showing_original or self.mode == "perspective"

    def _show(self) -> None:
        self._remove(self._detail)
        self._detail = self._detail_region = None
        if self._sample:
            self._sample.setVisible(not self.source_visible)
        self.image_item.setPixmap(self._original if self.source_visible else self._result)
        self.scene().setSceneRect(self.image_item.boundingRect())
        self.viewport().update()
        self.view_changed.emit()

    def _remove(self, item: QGraphicsPixmapItem | None) -> None:
        if item:
            self.scene().removeItem(item)

    @property
    def _density(self) -> float:
        """Full-size pixels per preview pixel."""
        across = self._original_width if self.source_visible else self._result_width
        return across / max(1, self.image_item.pixmap().width())

    @property
    def zoom(self) -> float:
        """Screen pixels per full-size pixel."""
        return self.transform().m11() * self.devicePixelRatioF() / self._density

    def visible_region(self) -> Region | None:
        """Full-size pixels on screen, or None while the preview has enough detail."""
        rect = self.image_item.boundingRect()
        density = self._density
        if rect.isEmpty() or density <= 1 or self.zoom * density <= 1.05:
            return None
        view = self.mapToScene(self.viewport().rect()).boundingRect().intersected(rect)
        if view.isEmpty():
            return None
        full_width, full_height = round(rect.width() * density), round(rect.height() * density)
        left, top = int(view.left() * density), int(view.top() * density)
        return (
            left,
            top,
            max(left + 1, min(full_width, math.ceil(view.right() * density))),
            max(top + 1, min(full_height, math.ceil(view.bottom() * density))),
        )

    def center_pixel(self) -> tuple[int, int]:
        """Full-size pixel in the middle of the visible part of the image."""
        rect = self.image_item.boundingRect()
        view = self.mapToScene(self.viewport().rect()).boundingRect().intersected(rect)
        center = (rect if view.isEmpty() else view).center() * self._density
        return int(center.x()), int(center.y())

    def has_detail(self, region: Region) -> bool:
        have = self._detail_region
        return have is not None and (
            have[0] <= region[0]
            and have[1] <= region[1]
            and have[2] >= region[2]
            and have[3] >= region[3]
        )

    def _overlay(self, image: Pixels, region: Region, z: float) -> QGraphicsPixmapItem:
        item = self.scene().addPixmap(pixmap(image))
        item.setPos(region[0] / self._density, region[1] / self._density)
        item.setScale((region[2] - region[0]) / self._density / image.shape[1])
        item.setZValue(z)
        return item

    def show_detail(self, image: Pixels, region: Region) -> None:
        self._remove(self._detail)
        self._detail = self._overlay(image, region, 0.5)
        self._detail_region = region

    def show_sample(self, image: Pixels, region: Region) -> None:
        """Show an AI sample in place, zoomed in so its extra pixels are visible."""
        self._remove(self._sample)
        self._sample = self._overlay(image, region, 1)
        self._sample.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        pen = QPen(QColor("#158a71"), 2)
        pen.setCosmetic(True)
        outline = QGraphicsRectItem(self._sample.boundingRect(), self._sample)
        outline.setPen(pen)
        if self.zoom < 2:
            self._set_zoom(2)
        self.centerOn(self._sample)

    def _set_zoom(self, zoom: float) -> None:
        center = self.mapToScene(self.viewport().rect().center())
        scale = zoom * self._density / self.devicePixelRatioF()
        self.setTransform(QTransform.fromScale(scale, scale))
        self.centerOn(center)
        self._fit = False
        self.zoom_changed.emit(self.zoom)
        self.view_changed.emit()

    def fit(self) -> None:
        if not self.image_item.pixmap().isNull():
            area = self.image_item.sceneBoundingRect()
            for handle in self.handles:
                area = area.united(QRectF(handle.pos(), QSizeF(1, 1)))
            self.fitInView(area, Qt.AspectRatioMode.KeepAspectRatio)
            self._fit = True
            self.zoom_changed.emit(self.zoom)
            self.view_changed.emit()

    def actual_size(self) -> None:
        if not self.image_item.pixmap().isNull():
            self._set_zoom(1)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.view_changed.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.image_item.pixmap().isNull():
            return
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        zoom = self.transform().m11() * factor
        if 0.02 <= zoom <= 32:
            self.scale(factor, factor)
            self._fit = False
            self.zoom_changed.emit(self.zoom)
            self.view_changed.emit()
        event.accept()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fit:
            self.fit()
        self.view_changed.emit()

    def clear_overlay(self) -> None:
        for item in [*self.handles, *self._lines]:
            self.scene().removeItem(item)
        self.handles.clear()
        self._lines.clear()
        if self._crop_item:
            self.scene().removeItem(self._crop_item)
        self._crop_item = None
        self._crop_start = None
        self.mode = "view"
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def begin_perspective(self, corners: Quad | None = None) -> None:
        self.clear_overlay()
        self.mode = "perspective"
        self._show()
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        rect = self.image_item.boundingRect()
        for (x, y), name in zip(
            corners or DEFAULT_CORNERS,
            ("Top left", "Top right", "Bottom right", "Bottom left"),
            strict=True,
        ):
            handle = _Handle(self, QPointF(x * (rect.width() - 1), y * (rect.height() - 1)), name)
            self.scene().addItem(handle)
            self.handles.append(handle)
        self.update_corner_lines()
        # Leave room to reach a corner that is outside the photo.
        side_x, side_y = rect.width() * CORNER_MARGIN, rect.height() * CORNER_MARGIN
        self.scene().setSceneRect(rect.adjusted(-side_x, -side_y, side_x, side_y))
        self.fit()

    def update_corner_lines(self) -> None:
        for item in self._lines:
            self.scene().removeItem(item)
        self._lines.clear()
        if len(self.handles) != 4:
            return
        pen = QPen(QColor("#a7dbc9"), 2)
        pen.setCosmetic(True)
        for i in range(4):
            a, b = self.handles[i].pos(), self.handles[(i + 1) % 4].pos()
            line = self.scene().addLine(a.x(), a.y(), b.x(), b.y(), pen)
            line.setZValue(2)
            self._lines.append(line)

    def commit_corners(self) -> None:
        rect = self.image_item.boundingRect()
        if len(self.handles) == 4 and min(rect.width(), rect.height()) > 1:
            corners = tuple(
                (h.pos().x() / (rect.width() - 1), h.pos().y() / (rect.height() - 1))
                for h in self.handles
            )
            self.corners_committed.emit(corners)

    def begin_crop(self) -> None:
        self.clear_overlay()
        self.showing_original = False
        self.mode = "crop"
        self._show()
        self.setDragMode(QGraphicsView.DragMode.NoDrag)

    def show_crop_proposal(self, crop: Crop) -> None:
        if self._crop_item:
            self.scene().removeItem(self._crop_item)
        rect = self.image_item.boundingRect()
        x, y, w, h = crop
        pen = QPen(QColor("#a7dbc9"), 3)
        pen.setCosmetic(True)
        self._crop_item = self.scene().addRect(
            QRectF(x * rect.width(), y * rect.height(), w * rect.width(), h * rect.height()),
            pen,
            QBrush(QColor(167, 219, 201, 30)),
        )

    def _clamp(self, point: QPointF) -> QPointF:
        rect = self.image_item.boundingRect()
        return QPointF(min(max(0, point.x()), rect.width()), min(max(0, point.y()), rect.height()))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.mode == "crop" and event.button() == Qt.MouseButton.LeftButton:
            self._crop_start = self._clamp(self.mapToScene(event.position().toPoint()))
            if self._crop_item:
                self.scene().removeItem(self._crop_item)
            pen = QPen(QColor("#a7dbc9"), 2)
            pen.setCosmetic(True)
            self._crop_item = self.scene().addRect(QRectF(), pen, QBrush(QColor(167, 219, 201, 30)))
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.mode == "crop" and self._crop_start is not None and self._crop_item:
            end = self._clamp(self.mapToScene(event.position().toPoint()))
            self._crop_item.setRect(QRectF(self._crop_start, end).normalized())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.mode == "crop" and self._crop_start is not None and self._crop_item:
            end = self._clamp(self.mapToScene(event.position().toPoint()))
            selection = QRectF(self._crop_start, end).normalized()
            rect = self.image_item.boundingRect()
            self._crop_start = None
            if selection.width() >= 2 and selection.height() >= 2:
                self.crop_committed.emit(
                    (
                        selection.x() / rect.width(),
                        selection.y() / rect.height(),
                        selection.width() / rect.width(),
                        selection.height() / rect.height(),
                    )
                )
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat() and self.mode == "view":
            self.compare_held.emit(True)
            event.accept()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.compare_held.emit(False)
            event.accept()
        else:
            super().keyReleaseEvent(event)

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event: Any) -> None:
        event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.file_dropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                break

    def drawForeground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        super().drawForeground(painter, rect)
        if self.image_item.pixmap().isNull():
            painter.save()
            painter.resetTransform()
            area = self.viewport().rect()
            painter.drawPixmap(
                round(area.center().x() - self._logo.width() / 2),
                round(area.center().y() - 204),
                self._logo,
            )
            painter.setPen(QColor("#dce7f7"))
            font = painter.font()
            font.setPointSize(24)
            painter.setFont(font)
            painter.drawText(
                area.adjusted(20, -65, -20, 0),
                Qt.AlignmentFlag.AlignCenter,
                "A better angle on your images",
            )
            font.setPointSize(11)
            painter.setFont(font)
            painter.setPen(QColor("#9baec6"))
            painter.drawText(
                area.adjusted(30, 25, -30, 0),
                Qt.AlignmentFlag.AlignCenter,
                "Drop an image here, or choose Open image\n"
                "Straighten · correct perspective · clean up\nEverything stays on your device",
            )
            painter.restore()
