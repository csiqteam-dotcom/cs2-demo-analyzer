# Offline only: this application reads demo files from disk; it never uses the
# network or game memory.

from __future__ import annotations

import math
import traceback
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from cs2_analyzer.metrics import compute_player_stats, stats_to_dataframe
from cs2_analyzer.parser import ParsedDemo, parse_demo

try:
    from cs2_analyzer.radar_widget import RadarReplayWidget
except ImportError:
    RadarReplayWidget = None


FLOAT_COLUMNS = {"K/D", "ADR", "HS%"}
PLAYER_COLUMN = "Player"


def _as_float(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


class _NumericItem(QTableWidgetItem):
    def __init__(self, value: float, text: str) -> None:
        super().__init__(text)
        self.setData(Qt.ItemDataRole.UserRole, float(value))
        self.setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

    def __lt__(self, other: QTableWidgetItem) -> bool:
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole)
        if left is not None and right is not None:
            try:
                return float(left) < float(right)
            except (TypeError, ValueError):
                pass
        return super().__lt__(other)


class _ParseWorker(QObject):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, path: Path) -> None:
        super().__init__()
        self._path = path

    @Slot()
    def run(self) -> None:
        try:
            demo = parse_demo(str(self._path))
        except Exception as exc:
            self.error.emit(f"{exc}\n\n{traceback.format_exc(limit=6)}")
        else:
            self.finished.emit(demo)


class MainWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        app = QApplication.instance()
        if app is not None:
            _apply_dark_palette(app)
        self._demo: ParsedDemo | None = None
        self._parse_thread: QThread | None = None
        self._parse_worker: QObject | None = None
        self._stats_columns: list[str] = []
        self.setWindowTitle("CS2 Demo Analyzer")
        self.resize(1200, 800)
        self.setAcceptDrops(True)
        self._build_actions()
        self._build_ui()
        self._build_status_bar()
        self.clear_demo()

    def _build_actions(self) -> None:
        toolbar = QToolBar("Main", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        self._open_action = QAction("Open demo...", self)
        self._open_action.setShortcut("Ctrl+O")
        self._open_action.triggered.connect(self.open_demo)
        self._clear_action = QAction("Clear", self)
        self._clear_action.triggered.connect(self.clear_demo)
        about_action = QAction("About", self)
        about_action.triggered.connect(self.show_about)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.quit)
        toolbar.addAction(self._open_action)
        toolbar.addAction(self._clear_action)
        toolbar.addSeparator()
        toolbar.addAction(about_action)
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self._open_action)
        file_menu.addAction(self._clear_action)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction(about_action)

    def _build_ui(self) -> None:
        self._tabs = QTabWidget(self)
        self.setCentralWidget(self._tabs)

        stats_tab = QWidget()
        stats_layout = QVBoxLayout(stats_tab)
        self._stats_stack = QStackedWidget()
        placeholder = QLabel(
            "No demo loaded.\n\n"
            "Open a .dem file with File > Open demo..., or drag and drop one "
            "onto this window, to see player statistics."
        )
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setWordWrap(True)
        self._stats_stack.addWidget(placeholder)

        stats_page = QWidget()
        page_layout = QVBoxLayout(stats_page)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Round:"))
        self._round_combo = QComboBox()
        self._round_combo.currentIndexChanged.connect(self._on_round_changed)
        controls.addWidget(self._round_combo, 1)
        controls.addStretch(1)
        page_layout.addLayout(controls)
        self._stats_table = self._make_table()
        self._stats_table.setMinimumHeight(240)
        page_layout.addWidget(self._stats_table, 3)
        self._detail_label = QLabel("Player detail (select a player above)")
        page_layout.addWidget(self._detail_label)
        self._detail_table = self._make_table()
        self._detail_table.setMinimumHeight(130)
        page_layout.addWidget(self._detail_table, 2)
        self._stats_stack.addWidget(stats_page)
        stats_layout.addWidget(self._stats_stack)
        self._tabs.addTab(stats_tab, "Stats")

        replay_tab = QWidget()
        replay_layout = QVBoxLayout(replay_tab)
        if RadarReplayWidget is not None:
            self._radar = RadarReplayWidget(replay_tab)
            replay_layout.addWidget(self._radar)
        else:
            self._radar = None
            unavailable = QLabel(
                "2D replay is unavailable: the radar widget module could not be imported."
            )
            unavailable.setAlignment(Qt.AlignmentFlag.AlignCenter)
            unavailable.setWordWrap(True)
            replay_layout.addWidget(unavailable)
        self._tabs.addTab(replay_tab, "2D Replay")

        self._stats_table.cellClicked.connect(self._on_player_clicked)
        self._stats_table.currentItemChanged.connect(self._on_current_item_changed)

    def _build_status_bar(self) -> None:
        status = QStatusBar(self)
        self.setStatusBar(status)
        self._file_label = QLabel()
        self._map_label = QLabel()
        self._rounds_label = QLabel()
        self._warnings_button = QPushButton("Warnings (0)")
        self._warnings_button.setEnabled(False)
        self._warnings_button.clicked.connect(self._show_warnings)
        self._progress = QProgressBar()
        self._progress.setMinimum(0)
        self._progress.setMaximum(0)
        self._progress.setFixedWidth(140)
        self._progress.setVisible(False)
        status.addPermanentWidget(self._file_label)
        status.addPermanentWidget(self._map_label)
        status.addPermanentWidget(self._rounds_label)
        status.addPermanentWidget(self._warnings_button)
        status.addPermanentWidget(self._progress)

    @staticmethod
    def _make_table() -> QTableWidget:
        table = QTableWidget()
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSortingEnabled(False)
        table.verticalHeader().setVisible(False)
        return table

    @staticmethod
    def _configure_header(table: QTableWidget, stretch_column: int = -1) -> None:
        header = table.horizontalHeader()
        header.setHighlightSections(False)
        for index in range(table.columnCount()):
            if index == stretch_column:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(
                    index, QHeaderView.ResizeMode.ResizeToContents
                )

    def open_demo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open CS2 demo", "", "CS2 Demo (*.dem);;All files (*)"
        )
        if path:
            self.start_parse(Path(path))

    def start_parse(self, path: str | Path) -> None:
        path = Path(path)
        if self._parse_thread is not None and self._parse_thread.isRunning():
            return
        self._set_busy(True, f"Parsing {path.name}...")
        thread = QThread(self)
        worker = _ParseWorker(path)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_parse_finished)
        worker.error.connect(self._on_parse_error)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(self._on_parse_thread_finished)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._parse_thread = thread
        self._parse_worker = worker
        thread.start()

    def load_demo(self, demo: ParsedDemo) -> None:
        self._demo = demo
        self._populate_round_combo(demo)
        self._refresh_stats()
        if self._radar is not None:
            self._radar.set_demo(demo)
        self._tabs.setTabEnabled(0, True)
        self._tabs.setTabEnabled(1, True)
        self._stats_stack.setCurrentIndex(1)
        self._tabs.setCurrentIndex(0)
        name = Path(str(demo.path)).name
        self._file_label.setText(f"File: {name}")
        self._map_label.setText(f"Map: {demo.map_name or 'unknown'}")
        self._rounds_label.setText(f"Rounds: {demo.rounds}")
        count = len(demo.warnings)
        self._warnings_button.setText(f"Warnings ({count})")
        self._warnings_button.setEnabled(count > 0)
        self.statusBar().showMessage(f"Loaded {name}", 5000)

    def clear_demo(self) -> None:
        self._demo = None
        self._round_combo.blockSignals(True)
        self._round_combo.clear()
        self._round_combo.blockSignals(False)
        for table in (self._stats_table, self._detail_table):
            table.setSortingEnabled(False)
            table.clear()
            table.setRowCount(0)
            table.setColumnCount(0)
        self._stats_columns = []
        self._detail_label.setText("Player detail (select a player above)")
        if self._radar is not None:
            self._radar.set_demo(None)
        self._tabs.setTabEnabled(0, False)
        self._tabs.setTabEnabled(1, False)
        self._stats_stack.setCurrentIndex(0)
        self._tabs.setCurrentIndex(0)
        self._file_label.setText("File: none")
        self._map_label.setText("Map: -")
        self._rounds_label.setText("Rounds: -")
        self._warnings_button.setText("Warnings (0)")
        self._warnings_button.setEnabled(False)
        self.statusBar().showMessage("No demo loaded")

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About CS2 Demo Analyzer",
            "CS2 Demo Analyzer\n\n"
            "Offline analysis of Counter-Strike 2 demo files: player statistics "
            "and a 2D round replay. No network access and no game memory access.",
        )

    def _show_warnings(self) -> None:
        if self._demo is None:
            return
        warnings = [str(item) for item in self._demo.warnings]
        if warnings:
            QMessageBox.information(self, "Warnings", "\n\n".join(warnings))

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._open_action.setEnabled(not busy)
        self._clear_action.setEnabled(not busy)
        self._progress.setVisible(busy)
        if message:
            self.statusBar().showMessage(message)

    @Slot(object)
    def _on_parse_finished(self, demo: object) -> None:
        self._set_busy(False)
        if isinstance(demo, ParsedDemo):
            self.load_demo(demo)
        else:
            QMessageBox.critical(
                self, "Parse error", "The parser returned an unexpected result."
            )

    @Slot(str)
    def _on_parse_error(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.critical(self, "Could not parse demo", message)
        self.statusBar().showMessage("Parsing failed")

    @Slot()
    def _on_parse_thread_finished(self) -> None:
        self._parse_thread = None
        self._parse_worker = None

    def _populate_round_combo(self, demo: ParsedDemo) -> None:
        self._round_combo.blockSignals(True)
        self._round_combo.clear()
        self._round_combo.addItem("All rounds", None)
        for number in range(1, max(int(demo.rounds), 0) + 1):
            self._round_combo.addItem(str(number), number)
        self._round_combo.setCurrentIndex(0)
        self._round_combo.blockSignals(False)

    def _selected_rounds(self) -> list[int] | None:
        index = self._round_combo.currentIndex()
        if index < 0:
            return None
        value = self._round_combo.itemData(index)
        if value is None:
            return None
        return [int(value)]

    def _on_round_changed(self, _index: int) -> None:
        self._refresh_stats()

    def _refresh_stats(self) -> None:
        if self._demo is None:
            return
        stats = compute_player_stats(self._demo, rounds=self._selected_rounds())
        self._populate_stats(stats_to_dataframe(stats))
        self._detail_table.setSortingEnabled(False)
        self._detail_table.clear()
        self._detail_table.setRowCount(0)
        self._detail_table.setColumnCount(0)
        self._detail_label.setText("Player detail (select a player above)")

    def _populate_stats(self, frame: pd.DataFrame) -> None:
        columns = [str(column) for column in frame.columns]
        self._stats_columns = columns
        self._stats_table.setSortingEnabled(False)
        self._stats_table.clear()
        self._stats_table.setRowCount(len(frame))
        self._stats_table.setColumnCount(len(columns))
        self._stats_table.setHorizontalHeaderLabels(columns)
        player_column = columns.index(PLAYER_COLUMN) if PLAYER_COLUMN in columns else 0
        for row_index, (_, row) in enumerate(frame.iterrows()):
            for column_index, name in enumerate(columns):
                value = row[name] if name in frame.columns else None
                if name == PLAYER_COLUMN:
                    item = QTableWidgetItem(str(value))
                else:
                    number = _as_float(value)
                    text = (
                        f"{number:.2f}"
                        if name in FLOAT_COLUMNS
                        else str(int(round(number)))
                    )
                    item = _NumericItem(number, text)
                self._stats_table.setItem(row_index, column_index, item)
        self._configure_header(self._stats_table, player_column)
        self._stats_table.setSortingEnabled(True)
        if len(frame) > 1 and len(columns) > 1:
            self._stats_table.sortItems(1, Qt.SortOrder.DescendingOrder)

    def _on_player_clicked(self, row: int, _column: int) -> None:
        self._show_player(row)

    def _on_current_item_changed(self, current, _previous) -> None:
        if current is not None:
            self._show_player(current.row())

    def _show_player(self, row: int) -> None:
        if self._demo is None or row < 0 or row >= self._stats_table.rowCount():
            return
        item = self._stats_table.item(row, 0)
        if item is None:
            return
        name = item.text()
        self._detail_label.setText(f"Player detail - {name}")
        self._populate_detail(self._detail_rows(name))

    @staticmethod
    def _frame(value: object) -> pd.DataFrame:
        return value if isinstance(value, pd.DataFrame) else pd.DataFrame()

    @classmethod
    def _round_series(cls, frame: object, column: str, player: str) -> pd.Series:
        frame = cls._frame(frame)
        if frame.empty or "round" not in frame.columns or column not in frame.columns:
            return pd.Series(dtype="int64")
        mask = frame[column].astype(str) == player
        values = pd.to_numeric(frame.loc[mask, "round"], errors="coerce")
        return values.dropna().astype(int)

    @classmethod
    def _damage_by_round(cls, frame: object, player: str) -> pd.Series:
        frame = cls._frame(frame)
        if (
            frame.empty
            or "round" not in frame.columns
            or "attacker_name" not in frame.columns
            or "dmg_health" not in frame.columns
        ):
            return pd.Series(dtype="float64")
        mask = frame["attacker_name"].astype(str) == player
        rounds = pd.to_numeric(frame.loc[mask, "round"], errors="coerce")
        damage = pd.to_numeric(frame.loc[mask, "dmg_health"], errors="coerce")
        frame = pd.DataFrame({"round": rounds, "damage": damage}).dropna()
        return frame.groupby("round")["damage"].sum()

    def _detail_rows(self, player: str) -> list[tuple[int, int, int, float]]:
        if self._demo is None or not player:
            return []
        try:
            total_rounds = int(self._demo.rounds)
        except (TypeError, ValueError):
            total_rounds = 0
        kill_counts = self._round_series(self._demo.kills, "attacker_name", player).value_counts()
        death_counts = self._round_series(self._demo.kills, "victim_name", player).value_counts()
        damage = self._damage_by_round(self._demo.damage, player)
        rounds = set(range(1, total_rounds + 1))
        rounds.update(int(value) for value in kill_counts.index)
        rounds.update(int(value) for value in death_counts.index)
        rounds.update(int(value) for value in damage.index)
        return [
            (
                number,
                int(kill_counts.get(number, 0)),
                int(death_counts.get(number, 0)),
                _as_float(damage.get(number, 0.0)),
            )
            for number in sorted(rounds)
        ]

    def _populate_detail(self, rows: list[tuple[int, int, int, float]]) -> None:
        self._detail_table.setSortingEnabled(False)
        self._detail_table.clear()
        self._detail_table.setRowCount(len(rows))
        self._detail_table.setColumnCount(4)
        self._detail_table.setHorizontalHeaderLabels(["Round", "K", "D", "Damage"])
        for row_index, (round_number, kills, deaths, damage) in enumerate(rows):
            values = (
                (round_number, str(round_number)),
                (kills, str(kills)),
                (deaths, str(deaths)),
                (damage, f"{damage:.0f}"),
            )
            for column_index, (value, text) in enumerate(values):
                self._detail_table.setItem(
                    row_index, column_index, _NumericItem(float(value), text)
                )
        self._configure_header(self._detail_table)
        self._detail_table.setSortingEnabled(True)
        self._detail_table.sortItems(0, Qt.SortOrder.AscendingOrder)

    def dragEnterEvent(self, event) -> None:
        if self._dropped_path(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        path = self._dropped_path(event)
        if path is not None:
            event.acceptProposedAction()
            self.start_parse(path)
        else:
            event.ignore()

    @staticmethod
    def _dropped_path(event) -> Path | None:
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.suffix.lower() == ".dem":
                return path
        return None

    def closeEvent(self, event) -> None:
        thread = self._parse_thread
        if thread is not None and thread.isRunning():
            self.statusBar().showMessage("Finishing parse before closing...")
            thread.quit()
            thread.wait()
        super().closeEvent(event)


def _apply_dark_palette(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: QColor(32, 33, 36),
        QPalette.ColorRole.WindowText: QColor(232, 234, 237),
        QPalette.ColorRole.Base: QColor(24, 25, 28),
        QPalette.ColorRole.AlternateBase: QColor(40, 42, 46),
        QPalette.ColorRole.ToolTipBase: QColor(45, 47, 51),
        QPalette.ColorRole.ToolTipText: QColor(232, 234, 237),
        QPalette.ColorRole.Text: QColor(232, 234, 237),
        QPalette.ColorRole.Button: QColor(45, 47, 51),
        QPalette.ColorRole.ButtonText: QColor(232, 234, 237),
        QPalette.ColorRole.BrightText: QColor(255, 255, 255),
        QPalette.ColorRole.Link: QColor(110, 168, 254),
        QPalette.ColorRole.Highlight: QColor(58, 110, 165),
        QPalette.ColorRole.HighlightedText: QColor(255, 255, 255),
        QPalette.ColorRole.PlaceholderText: QColor(150, 153, 158),
    }
    for role, color in colors.items():
        palette.setColor(role, color)
    app.setPalette(palette)


def main() -> None:
    """Create QApplication, show the main window, run the event loop."""
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("CS2 Demo Analyzer")
    _apply_dark_palette(app)
    window = MainWindow()
    window.show()
    app.exec()