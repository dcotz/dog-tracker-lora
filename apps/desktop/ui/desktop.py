"""Shared desktop presentation. No receiver access or capture state."""

import subprocess
from pathlib import Path

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QHBoxLayout, QPushButton

VERSION = "1.10.0"
SPACING = 8
TEXT = "#e0e9ef"
SELECTED = "#65ed99"


def configure(app):
    """Apply common controls once. Keep native palette and focus behaviour."""
    app.setApplicationVersion(VERSION)
    app.setStyleSheet("""
        QPushButton, QComboBox, QSpinBox { min-height: 1.6em; }
        QPushButton { padding: 3px 9px; }
        QTabBar::tab { padding: 6px 12px; }
    """)


def build_label():
    """Include the checkout revision when available, including for Git worktrees."""
    root = Path(__file__).resolve().parents[3]
    label = f"v{VERSION}"
    if (root / ".git").exists():
        try:
            revision = subprocess.check_output(
                ["git", "rev-parse", "--short=10", "HEAD"], cwd=root,
                timeout=1, stderr=subprocess.DEVNULL, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            label += f" • {revision.strip()}"
        except (OSError, subprocess.SubprocessError):
            pass  # A source archive or missing Git must not prevent startup.
    return label


def console_header(label, console, clear=None):
    """Style a console and return its header with a display-only clear action."""
    console.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    console.setStyleSheet(f"background: #12202c; color: {TEXT}; padding: 6px;")
    row = QHBoxLayout()
    row.addWidget(label, 1)
    button = QPushButton("Clear Diagnostic Console")
    button.clicked.connect(clear or console.clear)
    row.addWidget(button)
    return row
