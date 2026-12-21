"""Browse a local position logger CSV and plot reception gaps and map reported positions."""

import csv
import math
import statistics
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.backend_bases import MouseButton
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator


# The standalone viewer needs the same Position App import root as the launcher.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.position_map import PositionMap
from ui.desktop import SPACING, configure


def read_capture(path):
    """Return original header and rows plus one gap per reception, in file order."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if not {"received_utc", "gap_s"}.issubset(header):
            raise ValueError("Choose a logger CSV containing received_utc and gap_s.")
        if len(set(header)) != len(header):
            raise ValueError("The CSV contains duplicate column names.")
        gap_column = header.index("gap_s")
        rows = []
        gaps = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"Unexpected column count on line {reader.line_num}.")
            # Preserve the logger's monotonic measurement even if the host clock changed.
            # NaN breaks the line across missing intervals instead of drawing a zero.
            value = row[gap_column].strip()
            gap = math.nan
            if rows and value.upper() not in ("", "NA"):
                try:
                    gap = float(value)
                except ValueError:
                    raise ValueError(f"Invalid gap_s on line {reader.line_num}.") from None
                if not math.isfinite(gap) or gap < 0:
                    raise ValueError(f"Invalid gap_s on line {reader.line_num}.")
            rows.append(row)
            gaps.append(gap)
    return header, rows, gaps


def group_positions(header, rows):
    """Index valid coordinate pairs by their original one-based reception numbers."""
    if not {"latitude_deg", "longitude_deg"}.issubset(header):
        return {}
    lat_index = header.index("latitude_deg")
    lon_index = header.index("longitude_deg")
    positions = {}
    for number, row in enumerate(rows, start=1):
        try:
            lat = float(row[lat_index])
            lon = float(row[lon_index])
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            positions.setdefault((lat, lon), []).append(number)
    return positions


def position_summary(positions):
    """Report the spherical mean and horizontal RMS radius of valid receptions."""
    if not positions:
        return "Mean position unavailable • No valid coordinates"

    # Average unit vectors so points across the date line stay close together.
    # A shared map dot still contributes once per reception.
    vectors = []
    for (latitude, longitude), numbers in positions.items():
        lat, lon = math.radians(latitude), math.radians(longitude)
        vector = (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))
        vectors.append((vector, len(numbers)))

    count = sum(weight for _, weight in vectors)
    total = [math.fsum(vector[i] * weight for vector, weight in vectors) for i in range(3)]
    length = math.hypot(*total)
    if length < count * 1e-12:
        return "Mean position undefined • No unique centre"
    centre = tuple(component / length for component in total)
    x, y, z = centre
    lat = math.degrees(math.atan2(z, math.hypot(x, y)))
    lon = math.degrees(math.atan2(y, x))
    mean = f"Mean lat/lon   {lat:.7f}°, {lon:.7f}°"
    if count == 1:
        return mean + "\nGPS spread requires two positions"

    # Chord distance retains precision for fixes only centimetres apart.
    earth_radius_m = 6_371_008.8
    squared_distances = []
    for vector, weight in vectors:
        half_chord = min(1.0, math.dist(vector, centre) / 2)
        distance = 2 * earth_radius_m * math.asin(half_chord)
        squared_distances.append(weight * distance ** 2)
    radius = math.sqrt(math.fsum(squared_distances) / count)
    return mean + f"\nGPS spread (RMS radius)   {radius:.2f} m"


class Viewer(QWidget):
    """Show reception timing, a resizable map and the raw rows in one window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Position receptions")
        self.resize(1200, 780)
        self.settings = QSettings("dog-tracker-lora", "position-viewer")
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        open_button = QPushButton("Open CSV…")
        open_button.clicked.connect(self.open_csv)
        bar.addWidget(open_button)
        self.filename = QLabel("Choose a position logger CSV")
        self.filename.setTextFormat(Qt.TextFormat.PlainText)
        bar.addWidget(self.filename, 1)
        self.map_view = PositionMap(bar)
        self.map_view.distance.setToolTip("Measure to the selected reception or the latest valid point")
        self.map_view.distance.setChecked(True)
        self.map_view.reception_clicked.connect(self.select_reception_row)
        self.map_view.unavailable.connect(lambda text: QMessageBox.warning(self, "Map", text))

        panes = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(panes, 1)
        self.charts = QSplitter(Qt.Orientation.Horizontal)
        panes.addWidget(self.charts)
        figure = Figure(figsize=(6, 4), dpi=100, layout="constrained")
        self.axes = figure.add_subplot()
        self.canvas = FigureCanvasQTAgg(figure)
        self.canvas.setToolTip("Click a gap dot to select the reception that ended the interval.")
        self.canvas.mpl_connect("button_press_event", self.select_gap)
        self.charts.addWidget(self.canvas)
        self.charts.addWidget(self.map_view)
        self.charts.setChildrenCollapsible(False)
        self.map_view.hide()

        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self.highlight_selection)
        self.table.verticalHeader().hide()
        lower = QSplitter(Qt.Orientation.Horizontal)
        panes.addWidget(lower)
        lower.addWidget(self.table)
        panel = QWidget()
        stats = QVBoxLayout(panel)
        stats.setContentsMargins(10, 4, 6, 0)
        self.position_stats = QLabel()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.gap_stats = QLabel()
        stats.addWidget(self.position_stats)
        stats.addWidget(self.summary)
        stats.addWidget(self.gap_stats)
        histogram = Figure(figsize=(4, 2), dpi=100, layout="constrained")
        self.histogram = histogram.add_subplot()
        stats.addWidget(FigureCanvasQTAgg(histogram), 1)
        lower.addWidget(panel)
        lower.setSizes([740, 440])
        panes.setSizes([400, 310])
        self.plot([], {})

    def open_csv(self):
        data_dir = Path(__file__).resolve().parents[1] / "position_logger" / "data"
        folder = Path(self.settings.value("csvFolder", str(Path.home()), type=str))
        # Migrate the former home-folder default while retaining custom folders.
        if folder == Path.home() or not folder.is_dir():
            folder = data_dir if data_dir.is_dir() else Path.home()
        name, _ = QFileDialog.getOpenFileName(
            self, "Open position log", str(folder), "CSV files (*.csv)"
        )
        if not name:
            return
        self.load_capture(Path(name))

    def load_capture(self, path):
        """Display a CSV snapshot and return success, preserving the prior view on read errors."""
        try:
            header, rows, gaps = read_capture(path)
        except (OSError, ValueError, csv.Error) as exc:
            QMessageBox.warning(self, "Could not open capture", str(exc))
            return False

        # A failed open must not change the default folder for the next attempt.
        self.settings.setValue("csvFolder", str(path.parent))
        self.map_view.reset_capture()
        self.table.clearSelection()
        positions = group_positions(header, rows)
        mapped = sum(len(numbers) for numbers in positions.values())
        self.filename.setText(f"{path.name}    •    {mapped}/{len(rows)} with coordinates")
        self.table.clear()
        self.table.setColumnCount(len(header) + 1)
        self.table.setHorizontalHeaderLabels(["Reception", *header])
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, value in enumerate([str(index + 1), *row]):
                self.table.setItem(index, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.table.scrollToTop()
        self.table.horizontalScrollBar().setValue(0)
        self.plot(gaps, positions)
        if positions:
            self.map_view.show_positions(positions)
            self.charts.setSizes([1_000, 1_000])
        return True

    def select_gap(self, event):
        """Select the nearest measured dot within eight display points of a left click."""
        if event.button != MouseButton.LEFT or event.inaxes is not self.axes or not self.gaps:
            return

        # Search only nearby reception numbers. Compare screen distances so chart
        # resizing, DPI and a large outlier on the time axis don't bias the pick.
        radius = 8 * self.canvas.figure.dpi / 72
        transform = self.axes.transData
        inverse = transform.inverted()
        left = inverse.transform((event.x - radius, event.y))[0]
        right = inverse.transform((event.x + radius, event.y))[0]
        nearest = None
        best = radius ** 2
        for number in range(max(1, math.ceil(left)), min(len(self.gaps), math.floor(right)) + 1):
            gap = self.gaps[number - 1]
            if not math.isfinite(gap):
                continue
            x, y = transform.transform((number, gap))
            distance = (x - event.x) ** 2 + (y - event.y) ** 2
            if distance <= best:
                nearest, best = number, distance
        if nearest is not None:
            self.select_reception_row(nearest)

    def select_reception_row(self, number):
        """Let the table drive both highlights for mouse and keyboard selections."""
        if number == 0:
            self.table.clearSelection()
        elif 1 <= number <= self.table.rowCount():
            row = number - 1
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, 0), QAbstractItemView.ScrollHint.PositionAtCenter)

    def highlight_selection(self):
        rows = self.table.selectionModel().selectedRows()
        self.selected_number = rows[0].row() + 1 if rows else None
        self.highlight.set_data([], [])
        if self.selected_number is not None:
            gap = self.gaps[self.selected_number - 1]
            if math.isfinite(gap):
                self.highlight.set_data([self.selected_number], [gap])
        self.canvas.draw_idle()
        self.map_view.select_reception(self.selected_number)

    def plot_histogram(self, valid):
        ax = self.histogram
        ax.clear()
        if valid:
            ax.set_axis_on()
            mean = statistics.fmean(valid)
            spread = f"{statistics.pstdev(valid):.3f} s" if len(valid) > 1 else "N/A"
            self.gap_stats.setText(f"Mean gap   {mean:.3f} s    •    Std dev   {spread}")
            bins = min(30, math.ceil(math.sqrt(len(valid)))) if min(valid) < max(valid) else 1
            ax.hist(valid, bins=bins, color="#086b83", edgecolor="white")
            ax.set(xlabel="Reception gap (seconds)", ylabel="Count")
            ax.yaxis.set_major_locator(MaxNLocator(integer=True))
            ax.ticklabel_format(axis="x", useOffset=False)
        else:
            self.gap_stats.setText("No measured reception gaps")
            ax.set_axis_off()
        ax.figure.canvas.draw_idle()

    def plot(self, gaps, positions):
        ax = self.axes
        ax.clear()
        ax.set(xlabel="Reception number", ylabel="Gap (seconds)")
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.grid(axis="y", color="#dce4ec")
        valid = [gap for gap in gaps if math.isfinite(gap)]
        self.position_stats.setText(position_summary(positions))
        self.plot_histogram(valid)
        summary = f"{len(gaps)} receptions   •   {len(valid)} measured gaps"
        if valid:
            summary += (f"\nMedian {statistics.median(valid):.2f} s"
                        f"   •   Min {min(valid):.2f} s   •   Max {max(valid):.2f} s")
            ax.plot(range(1, len(gaps) + 1), gaps, "o-", color="#086b83", markersize=4)
            # Keep endpoint markers visible as the number of receptions grows.
            padding = max(0.1, (len(gaps) - 1) * 0.025)
            ax.set_xlim(1 - padding, len(gaps) + padding)
            ax.set_ylim(bottom=0, top=max(valid) * 1.18 or 1.0)
        else:
            ax.text(0.5, 0.5, "No measured intervals to display", ha="center",
                    va="center", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
        self.gaps = gaps
        self.selected_number = None
        self.highlight, = ax.plot([], [], "o", markersize=11, markerfacecolor="none",
                                  markeredgecolor="#e05216", markeredgewidth=2.5,
                                  zorder=5, clip_on=False)
        # The empty, unclipped selection ring can reserve space at the canvas
        # origin. Only the axes and their labels should determine plot margins.
        self.highlight.set_in_layout(False)
        self.summary.setText(summary)
        self.canvas.draw_idle()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    configure(app)
    window = Viewer()
    window.show()
    try:
        app.exec()
    finally:
        window.map_view.shutdown()
