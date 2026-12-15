"""Browse a local position logger CSV and plot its recorded reception gaps."""

import csv
import math
import statistics
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator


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


class Viewer:
    """Display one capture at a time without modifying the source CSV."""

    def __init__(self, root):
        self.root = root
        root.title("Position receptions")
        root.geometry("1080x720")
        root.minsize(650, 480)
        bar = ttk.Frame(root, padding=12)
        bar.pack(fill="x")
        ttk.Button(bar, text="Open CSV…", command=self.open_csv).pack(side="left")
        self.filename = ttk.Label(bar, text="Choose a position logger CSV")
        self.filename.pack(side="left", padx=12)
        self.summary = ttk.Label(root, padding=(12, 0, 12, 6))
        self.summary.pack(fill="x")

        panes = ttk.Panedwindow(root, orient="vertical")
        panes.pack(fill="both", expand=True)
        chart = ttk.Frame(panes)
        data = ttk.Frame(panes, padding=8)
        panes.add(chart, weight=3)
        panes.add(data, weight=2)
        figure = Figure(figsize=(8, 3), dpi=100, layout="constrained")
        self.axes = figure.add_subplot()
        self.canvas = FigureCanvasTkAgg(figure, master=chart)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.plot([])

        self.table = ttk.Treeview(data, show="headings", height=9, selectmode="browse")
        vertical = ttk.Scrollbar(data, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(data, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        data.rowconfigure(0, weight=1)
        data.columnconfigure(0, weight=1)

    def open_csv(self):
        name = filedialog.askopenfilename(
            parent=self.root, title="Open position log", filetypes=[("CSV files", "*.csv")]
        )
        if not name:
            return
        path = Path(name)
        try:
            header, rows, gaps = read_capture(path)
        except (OSError, ValueError, csv.Error) as exc:
            messagebox.showerror("Could not open capture", str(exc), parent=self.root)
            return

        self.filename.configure(text=path.name)
        self.table.delete(*self.table.get_children())
        columns = ["Reception", *header]
        self.table.configure(columns=[f"col{i}" for i in range(len(columns))])
        for index, title in enumerate(columns):
            column = f"col{index}"
            self.table.heading(column, text=title)
            width = 270 if title == "received_utc" else max(105, len(title) * 10 + 20)
            self.table.column(column, width=width, stretch=False)
        for number, row in enumerate(rows, start=1):
            self.table.insert("", "end", values=(number, *row))
        self.table.yview_moveto(0)
        self.table.xview_moveto(0)
        self.plot(gaps)

    def plot(self, gaps):
        ax = self.axes
        ax.clear()
        ax.set(xlabel="Reception number", ylabel="Gap (seconds)")
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.grid(axis="y", color="#dce4ec")
        valid = [gap for gap in gaps if math.isfinite(gap)]
        summary = f"{len(gaps)} receptions   •   {len(valid)} measured gaps"
        if valid:
            summary += (f"   •   Median {statistics.median(valid):.2f} s"
                        f"   •   Min {min(valid):.2f} s   •   Max {max(valid):.2f} s")
            ax.plot(range(1, len(gaps) + 1), gaps, "o-", color="#086b83", markersize=4)
            ax.axhline(30, color="#bd641b", linestyle="--", label="30 s reference")
            ax.legend(loc="upper right")
            ax.set_xlim(0.9, len(gaps) + 0.1)
            ax.set_ylim(bottom=0, top=max(30, max(valid)) * 1.18)
        else:
            ax.text(0.5, 0.5, "No measured intervals to display", ha="center",
                    va="center", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
        self.summary.configure(text=summary)
        self.canvas.draw_idle()


if __name__ == "__main__":
    window = tk.Tk()
    Viewer(window)
    window.mainloop()
