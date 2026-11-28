"""Offline 2D tactical radar replay widget for CS2 demos."""

from __future__ import annotations

import bisect
import math
from typing import Any

import pandas as pd
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from cs2_analyzer.maps import get_calibration, radar_available, radar_path, world_to_pixel
from cs2_analyzer.parser import ParsedDemo

__all__ = ["RadarReplayWidget"]

_SCENE_SIZE = 1024
_TICKS_PER_SECOND = 64
_FRAME_INTERVAL_MS = 125
_TRAIL_FRAMES = 12
_KILL_FRAMES = 12
_MAX_UTILITY_ITEMS = 256
_MAX_KILL_ITEMS = 32

_CT_COLOR = QColor("#4a90e2")
_T_COLOR = QColor("#f5a623")
_NEUTRAL_COLOR = QColor("#aeb4bb")


def _missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _text(value: Any) -> str:
    if _missing(value):
        return ""
    result = str(value).strip()
    return "" if result.lower() in ("nan", "none", "nat", "<na>") else result


def _number(value: Any, default: float = 0.0) -> float:
    if _missing(value):
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(result) else result


def _team_color(team: str) -> QColor:
    key = team.upper().replace(" ", "").replace("-", "")
    if key in ("CT", "COUNTERTERRORIST"):
        return _CT_COLOR
    if key in ("T", "TERRORIST"):
        return _T_COLOR
    return _NEUTRAL_COLOR


class _RadarView(QGraphicsView):
    """Graphics view with wheel zoom and right/middle-drag panning."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self._panning = False
        self._pan_origin = QPointF()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 if delta > 0 else 1.0 / 1.15
        current = self.transform().m11()
        if not current:
            return
        target = current * factor
        if target > 8.0 or target < 0.15:
            return
        self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._panning = True
            self._pan_origin = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            position = event.position()
            delta = position - self._pan_origin
            self._pan_origin = position
            scale_x = self.transform().m11() or 1.0
            scale_y = self.transform().m22() or 1.0
            self.translate(delta.x() / scale_x, delta.y() / scale_y)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.RightButton,
            Qt.MouseButton.MiddleButton,
        ):
            self._panning = False
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class RadarReplayWidget(QWidget):
    """A 2D replay of sampled player positions drawn on a CS2 radar image."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._scene = QGraphicsScene(self)
        self._scene.setSceneRect(0.0, 0.0, _SCENE_SIZE, _SCENE_SIZE)
        self._scene.setBackgroundBrush(QBrush(QColor("#e9ebee")))
        self._view = _RadarView(self)
        self._view.setScene(self._scene)
        self._view.setMinimumSize(320, 320)

        self._play_button = QPushButton("▶ Play", self)
        self._speed_combo = QComboBox(self)
        self._speed_combo.addItems(["0.5x", "1x", "2x", "4x"])
        self._speed_combo.setCurrentIndex(1)
        self._round_combo = QComboBox(self)
        self._round_combo.addItem("All rounds")
        self._slider = QSlider(Qt.Orientation.Horizontal, self)
        self._slider.setEnabled(False)
        self._time_label = QLabel("No demo loaded", self)
        self._time_label.setMinimumWidth(170)

        control_row = QHBoxLayout()
        control_row.addWidget(self._play_button)
        control_row.addWidget(self._speed_combo)
        control_row.addWidget(self._round_combo)
        control_row.addStretch(1)
        control_row.addWidget(self._time_label)

        timeline_row = QHBoxLayout()
        timeline_row.addWidget(self._slider, 1)

        layout = QVBoxLayout(self)
        layout.addWidget(self._view, 1)
        layout.addLayout(control_row)
        layout.addLayout(timeline_row)

        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)

        self._speed_values = (0.5, 1.0, 2.0, 4.0)
        self._updating_slider = False
        self._reset_state()

        self._play_button.clicked.connect(self._toggle_play)
        self._speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        self._round_combo.currentIndexChanged.connect(self._on_round_changed)
        self._slider.valueChanged.connect(self._on_slider_changed)
        self._set_controls_enabled(False)

    def _reset_state(self) -> None:
        self._all_frames: list[dict[int, dict[str, Any]]] = []
        self._frame_ticks: list[int] = []
        self._frame_rounds: list[int] = []
        self._frames: list[dict[int, dict[str, Any]]] = []
        self._active_ticks: list[int] = []
        self._frame_index = 0
        self._steamids: list[int] = []
        self._dots: dict[int, QGraphicsEllipseItem] = {}
        self._labels: dict[int, QGraphicsTextItem] = {}
        self._trails: dict[int, QGraphicsPathItem] = {}
        self._player_names: dict[int, str] = {}
        self._name_index: dict[str, list[tuple[int, float, float]]] = {}
        self._sid_index: dict[int, list[tuple[int, float, float]]] = {}
        self._kills: list[dict[str, Any]] = []
        self._kill_ticks: list[int] = []
        self._kill_items: list[QGraphicsTextItem] = []
        self._utility: list[dict[str, Any]] = []
        self._cal = None
        self._use_calibration = False
        self._scale = 1.0
        self._origin_x = 0.0
        self._origin_y = 0.0

    def set_demo(self, demo: ParsedDemo | None) -> None:
        """Load a parsed demo, or clear the replay when passed ``None``."""
        self._timer.stop()
        self._play_button.setText("▶ Play")
        self._scene.clear()
        self._reset_state()

        if demo is None:
            self._round_combo.blockSignals(True)
            self._round_combo.clear()
            self._round_combo.addItem("All rounds")
            self._round_combo.blockSignals(False)
            self._slider.blockSignals(True)
            self._slider.setRange(0, 0)
            self._slider.setValue(0)
            self._slider.blockSignals(False)
            self._time_label.setText("No demo loaded")
            self._set_controls_enabled(False)
            return

        self._set_controls_enabled(True)
        map_name = _text(getattr(demo, "map_name", ""))
        cal = get_calibration(map_name)
        self._use_calibration = cal is not None and radar_available(cal)
        self._cal = cal if self._use_calibration else None
        if self._use_calibration and cal is not None and cal.scale > 0:
            self._scale = float(cal.scale)
        self._install_background(map_name)

        self._build_frames(demo)
        self._build_players()
        self._build_kills(demo)
        self._build_utility(demo)
        self._populate_rounds(demo)
        self._apply_round_filter()
        self._set_frame(0)
        self._view.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _install_background(self, map_name: str) -> None:
        background = QGraphicsRectItem(0.0, 0.0, _SCENE_SIZE, _SCENE_SIZE)
        background.setBrush(QBrush(QColor("#e9ebee")))
        background.setPen(QPen(Qt.PenStyle.NoPen))
        background.setZValue(-100)
        self._scene.addItem(background)

        if self._use_calibration and self._cal is not None:
            pixmap = QPixmap(str(radar_path(self._cal)))
            if not pixmap.isNull():
                if pixmap.width() != _SCENE_SIZE or pixmap.height() != _SCENE_SIZE:
                    pixmap = pixmap.scaled(
                        _SCENE_SIZE,
                        _SCENE_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                radar_item = QGraphicsPixmapItem(pixmap)
                radar_item.setZValue(-90)
                self._scene.addItem(radar_item)
                return

        warning = QGraphicsTextItem(
            f"No radar bundled for {map_name or '<unknown>'} — positions use auto-fit"
        )
        warning.setDefaultTextColor(QColor("#8a2c2c"))
        warning.setFont(QFont("Sans Serif", 14))
        warning.setPos(16.0, 16.0)
        warning.setZValue(50)
        self._scene.addItem(warning)

    def _build_frames(self, demo: ParsedDemo) -> None:
        positions = getattr(demo, "positions", None)
        if not isinstance(positions, pd.DataFrame) or positions.empty:
            return
        if not {"tick", "steamid", "X", "Y"}.issubset(positions.columns):
            return

        index = positions.index
        tick_series = pd.to_numeric(positions["tick"], errors="coerce")
        sid_series = pd.to_numeric(positions["steamid"], errors="coerce")
        x_series = pd.to_numeric(positions["X"], errors="coerce")
        y_series = pd.to_numeric(positions["Y"], errors="coerce")
        health_series = (
            pd.to_numeric(positions["health"], errors="coerce")
            if "health" in positions.columns
            else pd.Series(float("nan"), index=index)
        )
        name_series = (
            positions["name"].map(_text)
            if "name" in positions.columns
            else pd.Series("", index=index)
        )
        team_series = (
            positions["team_name"].map(_text)
            if "team_name" in positions.columns
            else pd.Series("", index=index)
        )
        round_series = (
            pd.to_numeric(positions["round"], errors="coerce")
            if "round" in positions.columns
            else pd.Series(float("nan"), index=index)
        )
        alive_series = health_series > 0
        if "is_alive" in positions.columns:
            override = positions["is_alive"].map(
                lambda value: None if _missing(value) else bool(value)
            )
            alive_series = override.fillna(alive_series)

        data = pd.DataFrame(
            {
                "tick": tick_series,
                "steamid": sid_series,
                "x": x_series,
                "y": y_series,
                "health": health_series.fillna(0.0),
                "name": name_series,
                "team": team_series,
                "round": round_series,
                "alive": alive_series,
            },
            index=index,
        )
        data = data.dropna(subset=["tick", "steamid", "x", "y"])
        if data.empty:
            return
        data["tick"] = data["tick"].astype("int64")
        data["steamid"] = data["steamid"].astype("int64")

        if not self._use_calibration:
            min_x = float(data["x"].min())
            min_y = float(data["y"].min())
            x_range = float(data["x"].max()) - min_x
            y_range = float(data["y"].max()) - min_y
            fitted = max(x_range, y_range) / _SCENE_SIZE
            self._scale = fitted if math.isfinite(fitted) and fitted > 0 else 1.0
            self._origin_x = min_x
            self._origin_y = min_y

        bounds = getattr(demo, "round_bounds", None) or {}
        by_tick: dict[int, dict[int, dict[str, Any]]] = {}
        name_index: dict[str, list[tuple[int, float, float]]] = {}
        sid_index: dict[int, list[tuple[int, float, float]]] = {}

        for record in data.to_dict("records"):
            tick = int(record["tick"])
            sid = int(record["steamid"])
            x_value = float(record["x"])
            y_value = float(record["y"])
            if self._use_calibration and self._cal is not None:
                px, py = world_to_pixel(x_value, y_value, self._cal)
            else:
                px = (x_value - self._origin_x) / self._scale
                py = (y_value - self._origin_y) / self._scale
            name = _text(record["name"])
            team = _text(record["team"])
            row = {
                "steamid": sid,
                "name": name,
                "team": team,
                "color": _team_color(team),
                "health": _number(record["health"]),
                "alive": bool(record["alive"]),
                "round": int(_number(record["round"])),
                "px": float(px),
                "py": float(py),
            }
            by_tick.setdefault(tick, {})[sid] = row
            self._player_names[sid] = name or self._player_names.get(sid, "")
            entry = (tick, row["px"], row["py"])
            if name:
                name_index.setdefault(name, []).append(entry)
            sid_index.setdefault(sid, []).append(entry)

        for lookup in (name_index, sid_index):
            for entries in lookup.values():
                entries.sort(key=lambda item: item[0])

        self._name_index = name_index
        self._sid_index = sid_index
        sorted_ticks = sorted(by_tick)
        self._all_frames = [by_tick[tick] for tick in sorted_ticks]
        self._frame_ticks = sorted_ticks
        self._frame_rounds = [
            self._tick_round(tick, by_tick[tick], bounds) for tick in sorted_ticks
        ]

    @staticmethod
    def _tick_round(
        tick: int, rows: dict[int, dict[str, Any]], bounds: Any
    ) -> int:
        for row in rows.values():
            value = int(_number(row.get("round")))
            if value > 0:
                return value
        if isinstance(bounds, dict):
            for number, span in bounds.items():
                try:
                    start, end = span
                    if int(start) <= tick <= int(end):
                        return int(number)
                except (TypeError, ValueError):
                    continue
        return 0

    def _build_players(self) -> None:
        self._steamids = sorted({sid for frame in self._all_frames for sid in frame})
        for sid in self._steamids:
            dot = QGraphicsEllipseItem(-6.0, -6.0, 12.0, 12.0)
            dot.setBrush(QBrush(_NEUTRAL_COLOR))
            dot.setPen(QPen(QColor("#202124"), 1.0))
            dot.setAcceptHoverEvents(True)
            dot.setVisible(False)
            dot.setZValue(20)
            self._scene.addItem(dot)
            self._dots[sid] = dot

            label = QGraphicsTextItem(self._player_names.get(sid, ""))
            label.setDefaultTextColor(QColor("#ffffff"))
            label.setFont(QFont("Sans Serif", 10, QFont.Weight.Bold))
            label.setVisible(False)
            label.setZValue(25)
            self._scene.addItem(label)
            self._labels[sid] = label

            trail = QGraphicsPathItem()
            trail.setPen(QPen(QColor("#ffffff"), 2.0))
            trail.setVisible(False)
            trail.setZValue(10)
            self._scene.addItem(trail)
            self._trails[sid] = trail

    def _build_kills(self, demo: ParsedDemo) -> None:
        if not self._all_frames:
            return
        kills = getattr(demo, "kills", None)
        if not isinstance(kills, pd.DataFrame) or kills.empty or "tick" not in kills.columns:
            return
        index = kills.index
        ticks = pd.to_numeric(kills["tick"], errors="coerce")
        names = (
            kills["victim_name"].map(_text)
            if "victim_name" in kills.columns
            else pd.Series("", index=index)
        )
        sids = (
            pd.to_numeric(kills["victim_steamid"], errors="coerce")
            if "victim_steamid" in kills.columns
            else pd.Series(float("nan"), index=index)
        )
        for tick_value, name, sid_value in zip(ticks, names, sids):
            if _missing(tick_value):
                continue
            position = self._lookup_position(name, sid_value, int(tick_value))
            if position is None:
                continue
            self._kills.append({"tick": int(tick_value), "px": position[0], "py": position[1]})
        self._kills.sort(key=lambda item: item["tick"])
        self._kill_ticks = [kill["tick"] for kill in self._kills]
        for _ in range(min(len(self._kills), _MAX_KILL_ITEMS)):
            item = QGraphicsTextItem("✕")
            item.setDefaultTextColor(QColor("#ff3b30"))
            item.setFont(QFont("Sans Serif", 18, QFont.Weight.Bold))
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            item.setVisible(False)
            item.setZValue(40)
            self._scene.addItem(item)
            self._kill_items.append(item)

    def _lookup_position(self, name: str, sid: Any, tick: int) -> tuple[float, float] | None:
        candidates: list[tuple[int, float, float]] = []
        if not _missing(sid):
            try:
                candidates = self._sid_index.get(int(sid), [])
            except (TypeError, ValueError):
                candidates = []
        if not candidates and name:
            candidates = self._name_index.get(name, [])
        if not candidates:
            return None
        ticks = [entry[0] for entry in candidates]
        index = bisect.bisect_right(ticks, tick) - 1
        if index < 0:
            return None
        entry = candidates[index]
        return (entry[1], entry[2])

    def _build_utility(self, demo: ParsedDemo) -> None:
        utility = getattr(demo, "utility", None)
        if not isinstance(utility, pd.DataFrame) or utility.empty:
            return
        if not {"tick", "event_name", "x", "y"}.issubset(utility.columns):
            return
        index = utility.index
        ticks = pd.to_numeric(utility["tick"], errors="coerce")
        xs = pd.to_numeric(utility["x"], errors="coerce")
        ys = pd.to_numeric(utility["y"], errors="coerce")
        events = utility["event_name"].map(_text)

        for tick_value, event, x_value, y_value in zip(ticks, events, xs, ys):
            if len(self._utility) >= _MAX_UTILITY_ITEMS:
                break
            if _missing(tick_value) or _missing(x_value) or _missing(y_value):
                continue
            style = self._utility_style(event)
            if style is None:
                continue
            color, radius, duration = style
            if self._use_calibration and self._cal is not None:
                px, py = world_to_pixel(float(x_value), float(y_value), self._cal)
            else:
                px = (float(x_value) - self._origin_x) / self._scale
                py = (float(y_value) - self._origin_y) / self._scale
            item = QGraphicsEllipseItem(-radius, -radius, radius * 2.0, radius * 2.0)
            item.setPen(QPen(color, 2.0))
            item.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 70)))
            item.setPos(px, py)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            item.setVisible(False)
            item.setZValue(5)
            self._scene.addItem(item)
            tick = int(tick_value)
            self._utility.append({"tick": tick, "end": tick + duration, "item": item})

    def _utility_style(self, event: str) -> tuple[QColor, float, int] | None:
        name = event.lower()
        scale = self._scale if self._scale > 0 else 1.0
        if name.startswith("smokegrenade"):
            return QColor("#9aa0a6"), 144.0 / scale, 18 * _TICKS_PER_SECOND
        if name == "inferno_startburn":
            return QColor("#ff7a1a"), 150.0 / scale, 7 * _TICKS_PER_SECOND
        if name == "hegrenade_detonate":
            return QColor("#ff9f43"), 40.0 / scale, _TICKS_PER_SECOND
        if name == "flashbang_detonate":
            return QColor("#fff3a0"), 70.0 / scale, _TICKS_PER_SECOND
        if name == "decoy_detonate":
            return QColor("#4dd0e1"), 24.0 / scale, _TICKS_PER_SECOND
        return None

    def _populate_rounds(self, demo: ParsedDemo) -> None:
        try:
            count = max(0, int(_number(getattr(demo, "rounds", 0))))
        except (TypeError, ValueError):
            count = 0
        self._round_combo.blockSignals(True)
        self._round_combo.clear()
        self._round_combo.addItem("All rounds")
        self._round_combo.addItems([str(value) for value in range(1, count + 1)])
        self._round_combo.setCurrentIndex(0)
        self._round_combo.blockSignals(False)

    def _apply_round_filter(self) -> None:
        selected = self._round_combo.currentIndex()
        if selected <= 0:
            self._frames = self._all_frames
            self._active_ticks = self._frame_ticks
        else:
            keep = [
                index
                for index, number in enumerate(self._frame_rounds)
                if number == selected
            ]
            self._frames = [self._all_frames[index] for index in keep]
            self._active_ticks = [self._frame_ticks[index] for index in keep]
        self._slider.blockSignals(True)
        self._slider.setRange(0, max(0, len(self._frames) - 1))
        self._slider.setValue(0)
        self._slider.blockSignals(False)
        has_frames = bool(self._frames)
        self._play_button.setEnabled(has_frames)
        self._slider.setEnabled(has_frames)

    def _on_round_changed(self, index: int) -> None:
        self._apply_round_filter()
        self._set_frame(0)

    def _set_frame(self, index: int) -> None:
        if not self._frames:
            self._frame_index = 0
            return
        index = max(0, min(index, len(self._frames) - 1))
        self._updating_slider = True
        self._slider.setValue(index)
        self._updating_slider = False
        self._frame_index = index
        self._render_frame()

    def _on_slider_changed(self, value: int) -> None:
        if self._updating_slider:
            return
        self._frame_index = value
        self._render_frame()

    def _render_frame(self) -> None:
        index = self._frame_index
        frame = self._frames[index] if index < len(self._frames) else {}
        tick = self._active_ticks[index] if index < len(self._active_ticks) else 0
        minutes, seconds = divmod(max(0, tick) // _TICKS_PER_SECOND, 60)
        self._time_label.setText(f"Tick {tick}  •  {minutes:02d}:{seconds:02d}")

        low_index = max(0, index - _TRAIL_FRAMES + 1)
        for sid in self._steamids:
            dot = self._dots[sid]
            label = self._labels[sid]
            trail = self._trails[sid]
            row = frame.get(sid)
            if row is None or not row["alive"]:
                dot.setVisible(False)
                label.setVisible(False)
                trail.setVisible(False)
                continue

            px, py = row["px"], row["py"]
            color = row["color"]
            dot.setPos(px, py)
            dot.setBrush(QBrush(color))
            dot.setToolTip(
                f"{row['name'] or 'Unknown'}\nTeam: {row['team'] or 'Unknown'}"
                f"\nHealth: {int(round(row['health']))}"
            )
            dot.setVisible(True)
            label.setPlainText(row["name"] or "Unknown")
            label.setPos(px + 9.0, py - 16.0)
            label.setVisible(True)

            path = QPainterPath()
            points = 0
            for previous in range(low_index, index + 1):
                earlier = self._frames[previous].get(sid)
                if earlier is None:
                    continue
                if points == 0:
                    path.moveTo(earlier["px"], earlier["py"])
                else:
                    path.lineTo(earlier["px"], earlier["py"])
                points += 1
            if points >= 2:
                faded = QColor(color.red(), color.green(), color.blue(), 110)
                trail.setPen(
                    QPen(faded, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                )
                trail.setPath(path)
                trail.setVisible(True)
            else:
                trail.setVisible(False)

        self._render_kills(index)
        self._render_utility(tick)

    def _render_kills(self, index: int) -> None:
        if not self._kill_items:
            return
        low_tick = self._active_ticks[max(0, index - _KILL_FRAMES + 1)]
        high_tick = self._active_ticks[index]
        start = bisect.bisect_left(self._kill_ticks, low_tick)
        end = bisect.bisect_right(self._kill_ticks, high_tick)
        visible = self._kills[start:end]
        for slot, kill in enumerate(visible[: len(self._kill_items)]):
            item = self._kill_items[slot]
            item.setPos(kill["px"] - 9.0, kill["py"] - 14.0)
            item.setVisible(True)
        for item in self._kill_items[len(visible) :]:
            item.setVisible(False)

    def _render_utility(self, tick: int) -> None:
        for event in self._utility:
            event["item"].setVisible(event["tick"] <= tick <= event["end"])

    def _on_tick(self) -> None:
        if not self._frames:
            self._timer.stop()
            return
        next_index = self._frame_index + 1
        if next_index >= len(self._frames):
            next_index = 0
        self._set_frame(next_index)

    def _toggle_play(self) -> None:
        if not self._frames:
            return
        if self._timer.isActive():
            self._timer.stop()
            self._play_button.setText("▶ Play")
        else:
            self._timer.start()
            self._play_button.setText("⏸ Pause")

    def _on_speed_changed(self, index: int) -> None:
        speed = (
            self._speed_values[index]
            if 0 <= index < len(self._speed_values)
            else 1.0
        )
        self._timer.setInterval(max(1, int(round(_FRAME_INTERVAL_MS / speed))))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._toggle_play()
            event.accept()
            return
        speed_keys = {
            Qt.Key.Key_1: 0,
            Qt.Key.Key_2: 1,
            Qt.Key.Key_3: 2,
            Qt.Key.Key_4: 3,
        }
        if key in speed_keys:
            self._speed_combo.setCurrentIndex(speed_keys[key])
            event.accept()
            return
        super().keyPressEvent(event)

    def _set_controls_enabled(self, enabled: bool) -> None:
        self._play_button.setEnabled(enabled)
        self._speed_combo.setEnabled(enabled)
        self._round_combo.setEnabled(enabled)
        self._slider.setEnabled(enabled)