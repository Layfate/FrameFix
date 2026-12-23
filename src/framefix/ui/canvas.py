"""Zoom/pan image canvas with source-space corners and transformed-space crop."""

from __future__ import annotations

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
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
)

from framefix.branding import logo_path
from framefix.domain import CORNER_MARGIN, Crop, Pixels, Quad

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

    def set_original(self, image: Pixels) -> None:
        self._original = pixmap(image)

    def set_result(self, image: Pixels, *, keep_mode: bool = False) -> None:
        old_size = self.image_item.pixmap().size()
        self._result = pixmap(image)
        if not keep_mode:
            self.clear_overlay()
        self._show()
        if self._fit or old_size != self.image_item.pixmap().size():
            self.fit()

    def compare(self, original: bool) -> None:
        self.showing_original = original
        if self.mode == "view":
            self._show()
            self.fit()

    def _show(self) -> None:
        picture = (
            self._original if self.showing_original or self.mode == "perspective" else self._result
        )
        self.image_item.setPixmap(picture)
        self.scene().setSceneRect(self.image_item.boundingRect())
        self.viewport().update()

    def fit(self) -> None:
        if not self.image_item.pixmap().isNull():
            area = self.image_item.sceneBoundingRect()
            for handle in self.handles:
                area = area.united(QRectF(handle.pos(), QSizeF(1, 1)))
            self.fitInView(area, Qt.AspectRatioMode.KeepAspectRatio)
            self._fit = True
            self.zoom_changed.emit(self.transform().m11())

    def actual_size(self) -> None:
        self.resetTransform()
        self._fit = False
        self.zoom_changed.emit(1.0)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.image_item.pixmap().isNull():
            return
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        zoom = self.transform().m11() * factor
        if 0.02 <= zoom <= 32:
            self.scale(factor, factor)
            self._fit = False
            self.zoom_changed.emit(zoom)
        event.accept()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fit:
            self.fit()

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
