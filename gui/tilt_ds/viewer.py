from __future__ import annotations

from collections import deque
import math
import time

import requests

try:
    from PyQt6 import QtCore, QtGui, QtWidgets
except ImportError:
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError("Install PyQt6 or PySide6 to use the tilt viewer.") from exc

try:
    import pyqtgraph as pg
except ImportError as exc:  # pragma: no cover - import guard
    raise RuntimeError("Install pyqtgraph to use the tilt viewer.") from exc

from .client import DEFAULT_REQUEST_TIMEOUT_S, DEFAULT_TILT_NODE_URL, TiltNodeClient, TiltSnapshot
from .geometry import (
    CORNER_ORDER,
    ChamberPose,
    DISPLAY_SOURCE_AVERAGE,
    DISPLAY_SOURCE_SENSOR_A,
    DISPLAY_SOURCE_SENSOR_B,
    GeometryCalibration,
    GeometryConfig,
    SensorAxisConfig,
    build_chamber_pose,
    capture_calibration,
    select_display_pose,
)


if hasattr(QtCore, "pyqtSignal"):
    Signal = QtCore.pyqtSignal
    Slot = QtCore.pyqtSlot
else:
    Signal = QtCore.Signal
    Slot = QtCore.Slot

pg.setConfigOptions(antialias=True, background="#f7f5ef", foreground="#17324d")


CARD_STYLE = """
QFrame {
    background: #fffdfa;
    border: 1px solid #d7c6ae;
    border-radius: 18px;
}
QLabel#cardTitle {
    color: #7a5d38;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.12em;
}
QLabel#cardValue {
    color: #17324d;
    font-size: 34px;
    font-weight: 700;
}
QLabel#cardNote {
    color: #5f6b76;
    font-size: 12px;
}
"""

WINDOW_STYLE = """
QMainWindow, QWidget {
    background: #f3efe5;
    color: #17324d;
    font-family: "Avenir Next", "Helvetica Neue", sans-serif;
}
QGroupBox {
    border: 1px solid #d7c6ae;
    border-radius: 14px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    background: #fbf8f2;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
}
QPushButton {
    background: #d98d31;
    color: white;
    border: none;
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #c97a1e;
}
QPushButton:pressed {
    background: #ab6310;
}
QLineEdit, QDoubleSpinBox, QComboBox {
    background: white;
    border: 1px solid #d7c6ae;
    border-radius: 8px;
    padding: 5px 7px;
}
QTableWidget {
    background: white;
    border: 1px solid #d7c6ae;
    border-radius: 10px;
    gridline-color: #e7dcc9;
}
QHeaderView::section {
    background: #efe7d8;
    color: #17324d;
    border: none;
    padding: 6px;
    font-weight: 700;
}
QLabel#errorLabel {
    color: #b23b2f;
    font-weight: 600;
}
"""

PLOT_COLORS = {
    "tilt_x": "#0d6e8a",
    "tilt_y": "#d46c1a",
    "front_left": "#0d6e8a",
    "front_right": "#2f8f46",
    "rear_left": "#b23b2f",
    "rear_right": "#8a54b0",
}

DISPLAY_SOURCE_LABELS = {
    DISPLAY_SOURCE_AVERAGE: "Average of valid sensors",
    DISPLAY_SOURCE_SENSOR_A: "Sensor A only",
    DISPLAY_SOURCE_SENSOR_B: "Sensor B only",
}

CORNER_DISPLAY_LABELS = {
    "front_left": "downstream back",
    "front_right": "upstream back",
    "rear_left": "downstream front",
    "rear_right": "upstream front",
}


def _fmt_deg(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value:+.3f} deg"


def _fmt_mm(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value:+.3f} mm"


def _fmt_mm_per_m(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value:+.3f} mm/m"


def _sensor_key(sensor_id: str) -> tuple[int, str]:
    if sensor_id == "sensor_A":
        return (0, sensor_id)
    if sensor_id == "sensor_B":
        return (1, sensor_id)
    return (2, sensor_id)


def _display_source_label(display_source: str) -> str:
    return DISPLAY_SOURCE_LABELS.get(display_source, display_source)


def _corner_display_label(corner_name: str) -> str:
    return CORNER_DISPLAY_LABELS.get(corner_name, corner_name.replace("_", " "))


def _display_pitch_deg(pose: ChamberPose) -> float:
    return pose.chamber_tilt_x_deg


def _display_roll_deg(pose: ChamberPose) -> float:
    return -pose.chamber_tilt_y_deg


def _display_corner_heights_mm(
    pose: ChamberPose,
    geometry_config: GeometryConfig,
) -> dict[str, float]:
    half_length = geometry_config.chamber_length_mm / 2.0
    half_width = geometry_config.chamber_width_mm / 2.0
    # The chamber sketch uses the beamline convention requested by the user:
    # positive Pitch lifts the downstream side while positive Roll lowers the front side.
    slope_pitch_mm_per_mm = -math.tan(math.radians(_display_pitch_deg(pose)))
    slope_roll_mm_per_mm = math.tan(math.radians(_display_roll_deg(pose)))

    corner_positions = {
        "front_left": (-half_length, -half_width),
        "front_right": (half_length, -half_width),
        "rear_left": (-half_length, half_width),
        "rear_right": (half_length, half_width),
    }
    corner_heights = {
        corner_name: (slope_pitch_mm_per_mm * x_mm) + (slope_roll_mm_per_mm * y_mm)
        for corner_name, (x_mm, y_mm) in corner_positions.items()
    }
    mean_height = sum(corner_heights.values()) / len(corner_heights)
    return {
        corner_name: height_mm - mean_height
        for corner_name, height_mm in corner_heights.items()
    }


def _display_sensor_height_delta_mm(
    pose: ChamberPose,
    geometry_config: GeometryConfig,
) -> float | None:
    corner_heights = _display_corner_heights_mm(pose, geometry_config)
    corner_a = geometry_config.sensor_corners.get("sensor_A")
    corner_b = geometry_config.sensor_corners.get("sensor_B")
    if corner_a not in corner_heights or corner_b not in corner_heights:
        return None
    return corner_heights[corner_b] - corner_heights[corner_a]


class ValueCard(QtWidgets.QFrame):
    def __init__(self, title: str, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(CARD_STYLE)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(6)

        self.title_label = QtWidgets.QLabel(title)
        self.title_label.setObjectName("cardTitle")
        self.value_label = QtWidgets.QLabel("--")
        self.value_label.setObjectName("cardValue")
        self.note_label = QtWidgets.QLabel("Waiting for data")
        self.note_label.setObjectName("cardNote")

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.note_label)
        layout.addStretch(1)

    def set_value(self, value: str, note: str) -> None:
        self.value_label.setText(value)
        self.note_label.setText(note)


class ChamberView(QtWidgets.QWidget):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.pose: ChamberPose | None = None
        self.sensor_corners: dict[str, str] = {}
        self.corner_heights_mm: dict[str, float] = {}
        self.setMinimumSize(420, 320)

    def set_pose(
        self,
        pose: ChamberPose,
        sensor_corners: dict[str, str],
        corner_heights_mm: dict[str, float],
    ) -> None:
        self.pose = pose
        self.sensor_corners = dict(sensor_corners)
        self.corner_heights_mm = dict(corner_heights_mm)
        self.update()

    @staticmethod
    def _draw_arrow(
        painter: QtGui.QPainter,
        start: QtCore.QPointF,
        end: QtCore.QPointF,
        color: QtGui.QColor,
        width: float = 2.0,
        head_size: float = 9.0,
    ) -> None:
        painter.save()
        painter.setPen(QtGui.QPen(color, width, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
        painter.drawLine(start, end)

        angle = math.atan2(end.y() - start.y(), end.x() - start.x())
        left = QtCore.QPointF(
            end.x() - head_size * math.cos(angle - math.pi / 6.0),
            end.y() - head_size * math.sin(angle - math.pi / 6.0),
        )
        right = QtCore.QPointF(
            end.x() - head_size * math.cos(angle + math.pi / 6.0),
            end.y() - head_size * math.sin(angle + math.pi / 6.0),
        )
        painter.setBrush(color)
        painter.drawPolygon(QtGui.QPolygonF([end, left, right]))
        painter.restore()

    def paintEvent(self, event) -> None:  # pragma: no cover - GUI painting
        painter = QtGui.QPainter(self)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

            rect = self.rect().adjusted(14, 14, -14, -14)
            painter.fillRect(rect, QtGui.QColor("#fbf8f2"))
            painter.setPen(QtGui.QPen(QtGui.QColor("#d7c6ae"), 1))
            painter.drawRoundedRect(rect, 18, 18)

            title_font = QtGui.QFont(self.font())
            title_font.setPointSize(12)
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(QtGui.QColor("#7a5d38"))
            painter.drawText(
                QtCore.QPointF(rect.left() + 16.0, rect.top() + 28.0),
                "Chamber Plane",
            )

            if self.pose is None:
                painter.setPen(QtGui.QColor("#5f6b76"))
                painter.drawText(
                    rect.adjusted(16, 52, -16, -16),
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    "Waiting for live tilt data",
                )
                return

            inner = rect.adjusted(22, 54, -22, -22)
            center_x = inner.center().x()
            center_y = inner.center().y() + 14
            scale_x = inner.width() * 0.22
            scale_y = inner.height() * 0.16
            height_scale = max(4.0, inner.height() * 0.03)

            def project(corner_name: str) -> QtCore.QPointF:
                base_x = {
                    "front_left": -1.0,
                    "front_right": 1.0,
                    "rear_left": -1.0,
                    "rear_right": 1.0,
                }[corner_name]
                base_y = {
                    "front_left": 1.0,
                    "front_right": 1.0,
                    "rear_left": -1.0,
                    "rear_right": -1.0,
                }[corner_name]
                z_mm = self.corner_heights_mm.get(corner_name, 0.0)
                return QtCore.QPointF(
                    center_x + (base_x * scale_x) - (base_y * scale_y * 0.55),
                    center_y - (base_y * scale_y) - (z_mm * height_scale),
                )

            def anchor_project(corner_name: str) -> QtCore.QPointF:
                base_x = {
                    "front_left": -1.0,
                    "front_right": 1.0,
                    "rear_left": -1.0,
                    "rear_right": 1.0,
                }[corner_name]
                base_y = {
                    "front_left": 1.0,
                    "front_right": 1.0,
                    "rear_left": -1.0,
                    "rear_right": -1.0,
                }[corner_name]
                return QtCore.QPointF(
                    center_x + (base_x * scale_x) - (base_y * scale_y * 0.55),
                    center_y - (base_y * scale_y),
                )

            polygon_order = ("rear_left", "rear_right", "front_right", "front_left")
            polygon = QtGui.QPolygonF([project(name) for name in polygon_order])

            fill = QtGui.QLinearGradient(
                polygon.boundingRect().topLeft(), polygon.boundingRect().bottomRight()
            )
            fill.setColorAt(0.0, QtGui.QColor("#c9e5ec"))
            fill.setColorAt(1.0, QtGui.QColor("#f9d4b0"))
            painter.setBrush(fill)
            painter.setPen(QtGui.QPen(QtGui.QColor("#17324d"), 2))
            painter.drawPolygon(polygon)

            diagonal_pen = QtGui.QPen(QtGui.QColor("#b0a187"), 1, QtCore.Qt.PenStyle.DashLine)
            painter.setPen(diagonal_pen)
            painter.drawLine(project("front_left"), project("rear_right"))
            painter.drawLine(project("front_right"), project("rear_left"))

            guide_font = QtGui.QFont(self.font())
            guide_font.setPointSize(10)
            guide_font.setBold(True)
            painter.setFont(guide_font)

            downstream_point = QtCore.QPointF(rect.left() + 96.0, rect.bottom() - 56.0)
            upstream_point = QtCore.QPointF(rect.right() - 96.0, rect.bottom() - 56.0)
            self._draw_arrow(
                painter,
                upstream_point,
                downstream_point,
                QtGui.QColor("#d98d31"),
                width=2.4,
                head_size=10.0,
            )
            painter.setPen(QtGui.QColor("#7a5d38"))
            painter.drawText(
                QtCore.QRectF(inner.center().x() - 100.0, upstream_point.y() - 28.0, 200.0, 20.0),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "+Pitch -> downstream side rises",
            )

            roll_arrow_top = QtCore.QPointF(rect.left() + 42.0, inner.top() + 18.0)
            roll_arrow_bottom = QtCore.QPointF(rect.left() + 42.0, inner.bottom() - 26.0)
            self._draw_arrow(
                painter,
                roll_arrow_top,
                roll_arrow_bottom,
                QtGui.QColor("#0d6e8a"),
                width=2.2,
                head_size=9.0,
            )
            painter.drawText(
                QtCore.QRectF(roll_arrow_top.x() - 4.0, roll_arrow_top.y() - 20.0, 70.0, 18.0),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                "back",
            )
            painter.drawText(
                QtCore.QRectF(roll_arrow_bottom.x() - 4.0, roll_arrow_bottom.y() - 2.0, 70.0, 18.0),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                "front",
            )
            painter.drawText(
                QtCore.QRectF(roll_arrow_bottom.x() - 18.0, inner.center().y() - 10.0, 170.0, 20.0),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                "+Roll -> front side lowers",
            )
            painter.setFont(QtGui.QFont(self.font()))

            label_font = QtGui.QFont(self.font())
            label_font.setPointSize(10)
            painter.setFont(label_font)
            for corner_name in CORNER_ORDER:
                point = project(corner_name)
                label_point = anchor_project(corner_name)
                painter.setBrush(QtGui.QColor("#17324d"))
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.drawEllipse(point, 4.5, 4.5)

                painter.setPen(QtGui.QColor("#17324d"))
                text_rect = QtCore.QRectF(label_point.x() - 54, label_point.y() - 30, 108, 24)
                painter.drawText(
                    text_rect,
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    _corner_display_label(corner_name),
                )
                height_rect = QtCore.QRectF(point.x() - 54, point.y() - 10, 108, 24)
                painter.drawText(
                    height_rect,
                    QtCore.Qt.AlignmentFlag.AlignCenter,
                    _fmt_mm(self.corner_heights_mm.get(corner_name)),
                )

            sensor_colors = {
                "sensor_A": QtGui.QColor("#0d6e8a"),
                "sensor_B": QtGui.QColor("#b23b2f"),
            }
            sensor_font = QtGui.QFont(self.font())
            sensor_font.setPointSize(10)
            sensor_font.setBold(True)
            painter.setFont(sensor_font)
            for sensor_id, corner_name in self.sensor_corners.items():
                if corner_name not in CORNER_ORDER:
                    continue
                anchor_point = anchor_project(corner_name)
                marker_rect = QtCore.QRectF(anchor_point.x() - 12, anchor_point.y() - 52, 24, 24)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(sensor_colors.get(sensor_id, QtGui.QColor("#d98d31")))
                painter.drawRoundedRect(marker_rect, 7, 7)
                painter.setPen(QtGui.QColor("white"))
                painter.drawText(marker_rect, QtCore.Qt.AlignmentFlag.AlignCenter, sensor_id[-1])

            painter.setPen(QtGui.QColor("#5f6b76"))
            painter.setFont(label_font)
            footer_rect = QtCore.QRectF(
                rect.left() + 16.0,
                rect.bottom() - 32.0,
                rect.width() - 32.0,
                20.0,
            )
            painter.drawText(
                footer_rect,
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                f"Relative heights are referenced to the chamber center = 0 mm ({self.pose.reference_name}).",
            )
        finally:
            if painter.isActive():
                painter.end()


class PositionTableWindow(QtWidgets.QWidget):
    closed = Signal()

    def __init__(
        self,
        table_widget: QtWidgets.QTableWidget,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent, QtCore.Qt.WindowType.Window)
        self.setWindowTitle("CHIARA Position Table")
        self.resize(980, 860)
        self.setStyleSheet(WINDOW_STYLE)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QtWidgets.QLabel("Position Table")
        title_font = QtGui.QFont(self.font())
        title_font.setPointSize(18)
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QtWidgets.QLabel(
            "Full numeric view of raw sensor data and derived chamber-position quantities."
        )
        subtitle.setStyleSheet("color: #5f6b76;")

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(table_widget, 1)

    def closeEvent(self, event) -> None:  # pragma: no cover - GUI shutdown
        self.closed.emit()
        super().closeEvent(event)


class PollWorker(QtCore.QObject):
    snapshot_ready = Signal(object)
    error = Signal(str)
    finished = Signal()

    def __init__(self, url: str, timeout_s: float, interval_s: float) -> None:
        super().__init__()
        self.url = url
        self.timeout_s = timeout_s
        self.interval_s = interval_s
        self._running = False

    @Slot()
    def start(self) -> None:
        self._running = True
        client = TiltNodeClient(url=self.url, timeout_s=self.timeout_s, cache_ttl_s=0.0)
        try:
            while self._running:
                try:
                    snapshot = client.get_snapshot(force=True)
                except requests.RequestException as exc:
                    self.error.emit(str(exc))
                else:
                    self.snapshot_ready.emit(snapshot)

                deadline = time.monotonic() + self.interval_s
                while self._running and time.monotonic() < deadline:
                    time.sleep(0.05)
        finally:
            client.close()
            self.finished.emit()

    @Slot()
    def stop(self) -> None:
        self._running = False


class TiltViewerWindow(QtWidgets.QMainWindow):
    def __init__(
        self,
        url: str = DEFAULT_TILT_NODE_URL,
        timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
        interval_s: float = 0.25,
        geometry_config: GeometryConfig | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("CHIARA Chamber Tilt Viewer")
        self.resize(1540, 980)
        self.setStyleSheet(WINDOW_STYLE)

        self.url = url
        self.timeout_s = timeout_s
        self.interval_s = interval_s
        self.geometry_config = geometry_config or GeometryConfig()
        self.calibration = GeometryCalibration()
        self.latest_snapshot: TiltSnapshot | None = None
        self.latest_pose: ChamberPose | None = None
        self.latest_display_pose: ChamberPose | None = None
        self.history: deque[tuple[float, ChamberPose]] = deque(maxlen=900)

        self._build_ui()
        self._apply_controls_to_config()
        self._start_worker()

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)
        self.setCentralWidget(central)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(14)
        title_block = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel("CHIARA Chamber Motion")
        title_font = QtGui.QFont(self.font())
        title_font.setPointSize(24)
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QtWidgets.QLabel(
            "Live chamber tilt, relative corner heights, and sensor consistency from the Portenta node."
        )
        subtitle.setStyleSheet("color: #5f6b76; font-size: 13px;")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header.addLayout(title_block, 1)

        self.error_label = QtWidgets.QLabel("")
        self.error_label.setObjectName("errorLabel")
        self.error_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.error_label)
        root.addLayout(header)

        controls_layout = QtWidgets.QHBoxLayout()
        controls_layout.setSpacing(14)
        controls_layout.addWidget(self._build_alignment_group(), 3)
        controls_layout.addWidget(self._build_sensor_axes_group(), 2)
        root.addLayout(controls_layout)

        cards_layout = QtWidgets.QHBoxLayout()
        cards_layout.setSpacing(12)
        self.card_tilt_x = ValueCard("Pitch")
        self.card_tilt_y = ValueCard("Roll")
        self.card_tilt_mag = ValueCard("Pitch / Roll Magnitude")
        self.card_height_span = ValueCard("Height Span")
        self.card_sensor_delta = ValueCard("A to B Height")
        self.card_agreement = ValueCard("Sensor Agreement")
        for card in (
            self.card_tilt_x,
            self.card_tilt_y,
            self.card_tilt_mag,
            self.card_height_span,
            self.card_sensor_delta,
            self.card_agreement,
        ):
            cards_layout.addWidget(card)
        root.addLayout(cards_layout)

        main_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        main_splitter.setChildrenCollapsible(False)

        left_panel = QtWidgets.QWidget()
        left_layout = QtWidgets.QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)

        self.chamber_view = ChamberView()
        left_layout.addWidget(self.chamber_view, 3)

        notes_box = QtWidgets.QGroupBox("Interpretation")
        notes_layout = QtWidgets.QVBoxLayout(notes_box)
        self.notes_label = QtWidgets.QLabel(
            "Two tilt sensors can recover the chamber plane and relative corner-height changes. "
            "Absolute XYZ translation and yaw are not observable from this setup alone."
        )
        self.notes_label.setWordWrap(True)
        self.notes_label.setStyleSheet("color: #5f6b76;")
        notes_layout.addWidget(self.notes_label)
        left_layout.addWidget(notes_box, 1)

        main_splitter.addWidget(left_panel)

        right_panel = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)

        history_group = QtWidgets.QGroupBox("History")
        history_layout = QtWidgets.QVBoxLayout(history_group)
        history_layout.setSpacing(10)
        history_controls = QtWidgets.QHBoxLayout()
        history_controls.setSpacing(10)
        history_controls.addWidget(QtWidgets.QLabel("Plot"))
        self.plot_selector = QtWidgets.QComboBox()
        self.plot_selector.addItem("Pitch / Roll history", "tilt")
        self.plot_selector.addItem("Corner height history", "height")
        self.plot_selector.currentIndexChanged.connect(self._plot_selection_changed)
        history_controls.addWidget(self.plot_selector)
        history_controls.addStretch(1)
        history_layout.addLayout(history_controls)

        self.history_stack = QtWidgets.QStackedWidget()
        self.tilt_plot = self._build_plot_widget("Pitch / Roll History", "Degrees")
        self.height_plot = self._build_plot_widget("Corner Height History", "Millimetres")
        self.history_stack.addWidget(self.tilt_plot)
        self.history_stack.addWidget(self.height_plot)
        history_layout.addWidget(self.history_stack, 1)
        right_layout.addWidget(history_group, 1)

        main_splitter.addWidget(right_panel)
        main_splitter.setSizes([820, 760])
        root.addWidget(main_splitter, 8)

        self.tilt_curves = {
            "tilt_x": self.tilt_plot.plot(
                pen=pg.mkPen(PLOT_COLORS["tilt_x"], width=2.4), name="Pitch"
            ),
            "tilt_y": self.tilt_plot.plot(
                pen=pg.mkPen(PLOT_COLORS["tilt_y"], width=2.4), name="Roll"
            ),
        }
        self.height_curves = {
            corner_name: self.height_plot.plot(
                pen=pg.mkPen(PLOT_COLORS[corner_name], width=2.1),
                name=_corner_display_label(corner_name),
            )
            for corner_name in CORNER_ORDER
        }

        self.metrics_table = self._build_metrics_table()
        self.table_window = PositionTableWindow(self.metrics_table, self)
        self.table_window.closed.connect(self._table_window_closed)
        self._plot_selection_changed()
        self._update_plot_titles()

        self.status_bar = self.statusBar()
        self.status_bar.showMessage(f"Connecting to {self.url}")

    def _build_metrics_table(self) -> QtWidgets.QTableWidget:
        table = QtWidgets.QTableWidget(0, 3)
        table.setHorizontalHeaderLabels(["Metric", "Value", "Units / Notes"])
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        table.horizontalHeader().setSectionResizeMode(
            0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        )
        table.horizontalHeader().setSectionResizeMode(
            1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        )
        table.horizontalHeader().setSectionResizeMode(
            2, QtWidgets.QHeaderView.ResizeMode.Stretch
        )
        table.setMinimumWidth(760)
        return table

    def _build_alignment_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Alignment Setup")
        layout = QtWidgets.QGridLayout(group)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(10)

        length_label = QtWidgets.QLabel("Chamber length (mm)")
        self.length_spin = QtWidgets.QDoubleSpinBox()
        self.length_spin.setRange(10.0, 10000.0)
        self.length_spin.setDecimals(1)
        self.length_spin.setValue(self.geometry_config.chamber_length_mm)
        self.length_spin.setSuffix(" mm")
        self.length_spin.valueChanged.connect(self._geometry_changed)

        width_label = QtWidgets.QLabel("Chamber width (mm)")
        self.width_spin = QtWidgets.QDoubleSpinBox()
        self.width_spin.setRange(10.0, 10000.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setValue(self.geometry_config.chamber_width_mm)
        self.width_spin.setSuffix(" mm")
        self.width_spin.valueChanged.connect(self._geometry_changed)

        interval_label = QtWidgets.QLabel("Polling interval (s)")
        self.interval_spin = QtWidgets.QDoubleSpinBox()
        self.interval_spin.setRange(0.1, 10.0)
        self.interval_spin.setSingleStep(0.05)
        self.interval_spin.setDecimals(2)
        self.interval_spin.setValue(self.interval_s)
        self.interval_spin.valueChanged.connect(self._interval_changed)

        display_source_label = QtWidgets.QLabel("Display source")
        self.display_source_combo = QtWidgets.QComboBox()
        self.display_source_combo.addItem(
            _display_source_label(DISPLAY_SOURCE_AVERAGE), DISPLAY_SOURCE_AVERAGE
        )
        self.display_source_combo.addItem(
            _display_source_label(DISPLAY_SOURCE_SENSOR_A), DISPLAY_SOURCE_SENSOR_A
        )
        self.display_source_combo.addItem(
            _display_source_label(DISPLAY_SOURCE_SENSOR_B), DISPLAY_SOURCE_SENSOR_B
        )
        self.display_source_combo.currentIndexChanged.connect(self._display_source_changed)

        self.reference_label = QtWidgets.QLabel("Reference: raw sensor angles")
        self.reference_label.setStyleSheet("color: #5f6b76; font-weight: 600;")
        self.show_table_checkbox = QtWidgets.QCheckBox("Show position table window")
        self.show_table_checkbox.stateChanged.connect(self._toggle_table_window)

        zero_button = QtWidgets.QPushButton("Zero Current Pose")
        zero_button.clicked.connect(self._zero_current_pose)
        clear_button = QtWidgets.QPushButton("Clear History")
        clear_button.clicked.connect(self._clear_history)

        layout.addWidget(length_label, 0, 0)
        layout.addWidget(self.length_spin, 0, 1)
        layout.addWidget(width_label, 0, 2)
        layout.addWidget(self.width_spin, 0, 3)
        layout.addWidget(interval_label, 1, 0)
        layout.addWidget(self.interval_spin, 1, 1)
        layout.addWidget(display_source_label, 1, 2)
        layout.addWidget(self.display_source_combo, 1, 3)
        layout.addWidget(self.reference_label, 2, 0, 1, 2)
        layout.addWidget(self.show_table_checkbox, 2, 2, 1, 2)
        layout.addWidget(zero_button, 3, 0, 1, 2)
        layout.addWidget(clear_button, 3, 2, 1, 2)
        return group

    def _build_sensor_axes_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Sensor Axes")
        layout = QtWidgets.QGridLayout(group)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(10)

        layout.addWidget(QtWidgets.QLabel("Sensor"), 0, 0)
        layout.addWidget(QtWidgets.QLabel("Swap X/Y"), 0, 1)
        layout.addWidget(QtWidgets.QLabel("X sign"), 0, 2)
        layout.addWidget(QtWidgets.QLabel("Y sign"), 0, 3)
        layout.addWidget(QtWidgets.QLabel("Corner"), 0, 4)

        self.sensor_controls: dict[str, dict[str, QtWidgets.QWidget]] = {}
        for row, sensor_id in enumerate(("sensor_A", "sensor_B"), start=1):
            label = QtWidgets.QLabel(sensor_id)
            swap_box = QtWidgets.QCheckBox()
            x_sign = QtWidgets.QComboBox()
            x_sign.addItems(["+1", "-1"])
            y_sign = QtWidgets.QComboBox()
            y_sign.addItems(["+1", "-1"])
            corner = QtWidgets.QComboBox()
            corner.addItems([_corner_display_label(name) for name in CORNER_ORDER])

            axis_config = self.geometry_config.sensor_axes.get(sensor_id, SensorAxisConfig())
            swap_box.setChecked(axis_config.swap_xy)
            x_sign.setCurrentText("+1" if axis_config.x_sign >= 0 else "-1")
            y_sign.setCurrentText("+1" if axis_config.y_sign >= 0 else "-1")
            corner_name = self.geometry_config.sensor_corners.get(sensor_id, CORNER_ORDER[min(row - 1, 3)])
            corner.setCurrentIndex(CORNER_ORDER.index(corner_name))

            swap_box.stateChanged.connect(self._geometry_changed)
            x_sign.currentIndexChanged.connect(self._geometry_changed)
            y_sign.currentIndexChanged.connect(self._geometry_changed)
            corner.currentIndexChanged.connect(self._geometry_changed)

            layout.addWidget(label, row, 0)
            layout.addWidget(swap_box, row, 1, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(x_sign, row, 2)
            layout.addWidget(y_sign, row, 3)
            layout.addWidget(corner, row, 4)

            self.sensor_controls[sensor_id] = {
                "swap": swap_box,
                "x_sign": x_sign,
                "y_sign": y_sign,
                "corner": corner,
            }

        note = QtWidgets.QLabel(
            "Use these only if a sensor is mounted with different axis orientation or mirrored corner placement."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #5f6b76;")
        layout.addWidget(note, 3, 0, 1, 5)
        return group

    def _build_plot_widget(self, title: str, left_label: str) -> pg.PlotWidget:
        plot = pg.PlotWidget()
        plot.setTitle(title, color="#17324d", size="14pt")
        plot.showGrid(x=True, y=True, alpha=0.18)
        plot.addLegend(offset=(10, 10))
        plot.setLabel("left", left_label)
        plot.setLabel("bottom", "Time", units="s")
        plot.getAxis("bottom").setStyle(tickTextOffset=8)
        plot.getAxis("left").setStyle(tickTextOffset=8)
        plot.setMouseEnabled(x=False, y=False)
        return plot

    def _current_display_source(self) -> str:
        return str(self.display_source_combo.currentData())

    def _current_display_source_label(self) -> str:
        return _display_source_label(self._current_display_source())

    def _display_pose_for(self, pose: ChamberPose) -> ChamberPose:
        return select_display_pose(pose, self.geometry_config, self._current_display_source())

    def _plot_selection_changed(self, *_args) -> None:
        if self.plot_selector.currentData() == "height":
            self.history_stack.setCurrentWidget(self.height_plot)
        else:
            self.history_stack.setCurrentWidget(self.tilt_plot)

    def _display_source_changed(self, *_args) -> None:
        self._update_plot_titles()
        if self.latest_pose is not None:
            self.latest_display_pose = self._display_pose_for(self.latest_pose)
            self._update_display_views()

    def _toggle_table_window(self, *_args) -> None:
        if self.show_table_checkbox.isChecked():
            self.table_window.show()
            self.table_window.raise_()
            self.table_window.activateWindow()
        else:
            self.table_window.hide()

    def _table_window_closed(self) -> None:
        self.show_table_checkbox.blockSignals(True)
        self.show_table_checkbox.setChecked(False)
        self.show_table_checkbox.blockSignals(False)

    def _update_plot_titles(self) -> None:
        source_label = self._current_display_source_label()
        self.tilt_plot.setTitle(
            f"Pitch / Roll History ({source_label})",
            color="#17324d",
            size="14pt",
        )
        self.height_plot.setTitle(
            f"Corner Height History ({source_label})",
            color="#17324d",
            size="14pt",
        )

    def _apply_controls_to_config(self) -> None:
        self.geometry_config.chamber_length_mm = self.length_spin.value()
        self.geometry_config.chamber_width_mm = self.width_spin.value()

        corners_in_use: set[str] = set()
        for sensor_id, controls in self.sensor_controls.items():
            corner_name = CORNER_ORDER[controls["corner"].currentIndex()]
            if corner_name in corners_in_use:
                for candidate in CORNER_ORDER:
                    if candidate not in corners_in_use:
                        corner_name = candidate
                        controls["corner"].setCurrentIndex(CORNER_ORDER.index(candidate))
                        break
            corners_in_use.add(corner_name)

            self.geometry_config.sensor_axes[sensor_id] = SensorAxisConfig(
                swap_xy=controls["swap"].isChecked(),
                x_sign=1 if controls["x_sign"].currentText() == "+1" else -1,
                y_sign=1 if controls["y_sign"].currentText() == "+1" else -1,
            )
            self.geometry_config.sensor_corners[sensor_id] = corner_name

    @Slot()
    def _geometry_changed(self) -> None:
        self._apply_controls_to_config()
        self._clear_history()
        if self.latest_snapshot is not None:
            self._consume_snapshot(self.latest_snapshot, refresh_history=True)

    @Slot()
    def _interval_changed(self) -> None:
        new_interval_s = self.interval_spin.value()
        if abs(new_interval_s - self.interval_s) < 1e-9:
            return
        self.interval_s = new_interval_s
        self._restart_worker()

    def _start_worker(self) -> None:
        self.worker_thread = QtCore.QThread(self)
        self.worker = PollWorker(self.url, self.timeout_s, self.interval_s)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.start)
        self.worker.snapshot_ready.connect(self._on_snapshot)
        self.worker.error.connect(self._on_error)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.start()

    def _restart_worker(self) -> None:
        self._stop_worker()
        self._start_worker()
        self.status_bar.showMessage(
            f"Polling {self.url} every {self.interval_s:.2f} s"
        )

    def _stop_worker(self) -> None:
        if hasattr(self, "worker"):
            self.worker.stop()
        if hasattr(self, "worker_thread"):
            self.worker_thread.quit()
            self.worker_thread.wait(2000)

    @Slot(object)
    def _on_snapshot(self, snapshot: TiltSnapshot) -> None:
        self.error_label.setText("")
        self._consume_snapshot(snapshot, refresh_history=True)

    def _consume_snapshot(self, snapshot: TiltSnapshot, refresh_history: bool) -> None:
        self.latest_snapshot = snapshot
        pose = build_chamber_pose(snapshot, self.calibration, self.geometry_config)
        self.latest_pose = pose
        if refresh_history:
            self.history.append((time.time(), pose))
        self.latest_display_pose = self._display_pose_for(pose)
        self._update_display_views()

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self.error_label.setText(f"Network warning: {message}")
        self.status_bar.showMessage(f"Last network warning: {message}")

    def _update_display_views(self) -> None:
        if self.latest_pose is None or self.latest_display_pose is None:
            return

        pose = self.latest_display_pose
        base_pose = self.latest_pose
        display_corner_heights = _display_corner_heights_mm(pose, self.geometry_config)
        self._update_cards(pose)
        self._update_table(pose, base_pose)
        self._update_plots()
        self._update_notes(pose, base_pose)
        self.chamber_view.set_pose(
            pose,
            self.geometry_config.sensor_corners,
            display_corner_heights,
        )
        self.reference_label.setText(f"Reference: {pose.reference_name}")
        self.status_bar.showMessage(
            f"{pose.ip_address} | MAC {pose.mac_address} | display {self._current_display_source_label()} | "
            f"valid sensors overall {sum(1 for sensor in base_pose.sensors if sensor.valid)}/2 | update age {pose.update_age_s:.2f} s"
        )

    def _update_cards(self, pose: ChamberPose) -> None:
        source_label = self._current_display_source_label()
        pitch_deg = _display_pitch_deg(pose)
        roll_deg = _display_roll_deg(pose)
        display_sensor_delta_mm = _display_sensor_height_delta_mm(pose, self.geometry_config)
        if pose.valid_sensor_count == 0:
            self.card_tilt_x.set_value("--", f"{source_label} is not currently valid")
            self.card_tilt_y.set_value("--", f"{source_label} is not currently valid")
            self.card_tilt_mag.set_value("--", f"{source_label} is not currently valid")
            self.card_height_span.set_value("--", f"{source_label} is not currently valid")
            self.card_sensor_delta.set_value("--", f"{source_label} is not currently valid")
            self.card_agreement.set_value(
                _fmt_deg(pose.sensor_agreement_deg),
                "Cross-check between sensor_A and sensor_B",
            )
            return

        angle_note = (
            "Average chamber angle from all valid sensors"
            if pose.display_source == DISPLAY_SOURCE_AVERAGE
            else f"Plane estimate using {source_label.lower()}"
        )
        self.card_tilt_x.set_value(
            _fmt_deg(pitch_deg),
            f"{angle_note}; positive = downstream side rises",
        )
        self.card_tilt_y.set_value(
            _fmt_deg(roll_deg),
            f"{angle_note}; positive = front side lowers",
        )
        self.card_tilt_mag.set_value(
            _fmt_deg(pose.tilt_magnitude_deg),
            f"Net pitch/roll magnitude ({source_label})",
        )
        self.card_height_span.set_value(
            _fmt_mm(pose.height_span_mm),
            f"Highest corner minus lowest corner ({source_label})",
        )
        self.card_sensor_delta.set_value(
            _fmt_mm(display_sensor_delta_mm),
            f"Relative height between configured sensor corners ({source_label})",
        )
        self.card_agreement.set_value(
            _fmt_deg(pose.sensor_agreement_deg),
            "Difference between the two sensor tilt vectors",
        )

    def _update_notes(self, pose: ChamberPose, base_pose: ChamberPose) -> None:
        heading = (
            f"{pose.gradient_heading_deg:+.2f} deg"
            if pose.gradient_heading_deg is not None
            else "--"
        )
        total_valid = sum(1 for sensor in base_pose.sensors if sensor.valid)
        self.notes_label.setText(
            "Two tilt sensors define the chamber plane and relative corner-height changes. "
            "Absolute XYZ translation and yaw remain unobservable. "
            f"Display source: {self._current_display_source_label()}. "
            "Positive Pitch raises the downstream side; positive Roll lowers the front side. "
            f"Current steepest-rise heading in the chamber plane: {heading}. "
            f"Reference mode: {pose.reference_name}. "
            f"Valid sensors available right now: {total_valid}/2."
        )

    def _update_table(self, pose: ChamberPose, base_pose: ChamberPose) -> None:
        total_valid = sum(1 for sensor in base_pose.sensors if sensor.valid)
        pitch_deg = _display_pitch_deg(pose)
        roll_deg = _display_roll_deg(pose)
        display_corner_heights = _display_corner_heights_mm(pose, self.geometry_config)
        display_sensor_delta_mm = _display_sensor_height_delta_mm(pose, self.geometry_config)
        rows: list[tuple[str, str, str]] = [
            ("Display source", self._current_display_source_label(), "Source used for live pose, cards, sketch, and plots"),
            ("Reference", pose.reference_name, "Raw angles or zeroed working reference"),
            ("Node IP", pose.ip_address, "HTTP node address"),
            ("Node MAC", pose.mac_address, "Ethernet MAC address"),
            ("Timestamp", str(pose.timestamp_ms), "Milliseconds from node uptime"),
            ("Update age", f"{pose.update_age_s:.3f}", "Seconds since this sample was fetched"),
            ("Valid sensors overall", str(total_valid), "Expected: 2"),
            ("Valid sensors used", str(pose.valid_sensor_count), "Used by the selected display source"),
            ("Pitch", f"{pitch_deg:+.6f}", "deg; positive = downstream side rises"),
            ("Roll", f"{roll_deg:+.6f}", "deg; positive = front side lowers"),
            ("Pitch / Roll magnitude", f"{pose.tilt_magnitude_deg:+.6f}", "deg"),
            ("Pitch slope", f"{pose.slope_x_mm_per_m:+.6f}", "mm/m"),
            ("Roll slope", f"{-pose.slope_y_mm_per_m:+.6f}", "mm/m"),
            ("Height span", f"{pose.height_span_mm:+.6f}", "mm"),
            (
                "Sensor A -> B height",
                "--" if display_sensor_delta_mm is None else f"{display_sensor_delta_mm:+.6f}",
                "mm",
            ),
            (
                "Sensor agreement",
                "--" if pose.sensor_agreement_deg is None else f"{pose.sensor_agreement_deg:+.6f}",
                "deg",
            ),
            (
                "Gradient heading",
                "--" if pose.gradient_heading_deg is None else f"{pose.gradient_heading_deg:+.6f}",
                "deg in chamber XY plane",
            ),
        ]

        for corner_name in CORNER_ORDER:
            rows.append(
                (
                    f"{_corner_display_label(corner_name).title()} height",
                    f"{display_corner_heights.get(corner_name, 0.0):+.6f}",
                    "mm relative to chamber center",
                )
            )

        for sensor in sorted(pose.sensors, key=lambda item: _sensor_key(item.sensor_id)):
            rows.extend(
                [
                    (f"{sensor.sensor_id} valid", "1" if sensor.valid else "0", "Sensor data validity"),
                    (
                        f"{sensor.sensor_id} pitch",
                        f"{sensor.tilt_x_deg:+.6f}",
                        "deg; positive = downstream side rises",
                    ),
                    (
                        f"{sensor.sensor_id} roll",
                        f"{-sensor.tilt_y_deg:+.6f}",
                        "deg; positive = front side lowers",
                    ),
                    (f"{sensor.sensor_id} raw X", f"{sensor.raw_angle_x_deg:+.6f}", "deg"),
                    (f"{sensor.sensor_id} raw Y", f"{sensor.raw_angle_y_deg:+.6f}", "deg"),
                    (f"{sensor.sensor_id} raw Z", f"{sensor.angle_z_deg:+.6f}", "deg"),
                    (f"{sensor.sensor_id} accel X", f"{sensor.accel_x_g:+.6f}", "g"),
                    (f"{sensor.sensor_id} accel Y", f"{sensor.accel_y_g:+.6f}", "g"),
                    (f"{sensor.sensor_id} accel Z", f"{sensor.accel_z_g:+.6f}", "g"),
                    (f"{sensor.sensor_id} temperature", f"{sensor.temperature_c:+.4f}", "deg C"),
                ]
            )

        self.metrics_table.setRowCount(len(rows))
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(11)
        for row_index, (metric, value, notes) in enumerate(rows):
            self.metrics_table.setItem(row_index, 0, QtWidgets.QTableWidgetItem(metric))
            value_item = QtWidgets.QTableWidgetItem(value)
            value_item.setFont(mono)
            self.metrics_table.setItem(row_index, 1, value_item)
            self.metrics_table.setItem(row_index, 2, QtWidgets.QTableWidgetItem(notes))
            self.metrics_table.setRowHeight(row_index, 28)

    def _clear_plot_curves(self) -> None:
        for curve in self.tilt_curves.values():
            curve.setData([], [])
        for curve in self.height_curves.values():
            curve.setData([], [])

    def _update_plots(self) -> None:
        if not self.history:
            self._clear_plot_curves()
            return

        latest_time = self.history[-1][0]
        xs = [timestamp - latest_time for timestamp, _ in self.history]
        display_history = [
            self._display_pose_for(base_pose)
            for _, base_pose in self.history
        ]

        tilt_x_values = [_display_pitch_deg(pose) for pose in display_history]
        tilt_y_values = [_display_roll_deg(pose) for pose in display_history]
        self.tilt_curves["tilt_x"].setData(xs, tilt_x_values)
        self.tilt_curves["tilt_y"].setData(xs, tilt_y_values)

        for corner_name in CORNER_ORDER:
            values = [
                _display_corner_heights_mm(pose, self.geometry_config).get(corner_name, 0.0)
                for pose in display_history
            ]
            self.height_curves[corner_name].setData(xs, values)

    @Slot()
    def _zero_current_pose(self) -> None:
        if self.latest_snapshot is None:
            return
        self.calibration = capture_calibration(self.latest_snapshot)
        self.history.clear()
        self._consume_snapshot(self.latest_snapshot, refresh_history=True)

    @Slot()
    def _clear_history(self) -> None:
        self.history.clear()
        self._clear_plot_curves()

    def closeEvent(self, event) -> None:  # pragma: no cover - GUI shutdown
        if hasattr(self, "table_window"):
            self.table_window.close()
        self._stop_worker()
        super().closeEvent(event)


def run_viewer(
    url: str = DEFAULT_TILT_NODE_URL,
    timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
    interval_s: float = 0.25,
    chamber_length_mm: float = 76.0,
    chamber_width_mm: float = 46.0,
) -> int:
    app = QtWidgets.QApplication.instance()
    owns_app = app is None
    if app is None:
        app = QtWidgets.QApplication([])

    config = GeometryConfig(
        chamber_length_mm=chamber_length_mm,
        chamber_width_mm=chamber_width_mm,
    )
    window = TiltViewerWindow(
        url=url,
        timeout_s=timeout_s,
        interval_s=interval_s,
        geometry_config=config,
    )
    window.show()
    if owns_app:
        return app.exec()
    return 0
