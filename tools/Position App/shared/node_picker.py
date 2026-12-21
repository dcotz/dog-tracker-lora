"""Editable sender search used by Log, Monitor and Telemetry."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QCompleter


# Callers own the item data and decide what to do with unmatched input.
# A label can change when a node advertises a name, but its ID stays stable.
class NodePicker(QComboBox):
    """Filter known node labels while allowing an unlisted ID to be typed."""

    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lineEdit().setPlaceholderText("Search by short name or enter a node ID")
        completion = self.completer()
        completion.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completion.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completion.setFilterMode(Qt.MatchFlag.MatchContains)

    def highlight_senders(self, senders):
        """Bold matching node IDs without changing labels, searches or selection."""
        # FontRole also reaches the completion popup used for typed searches.
        active = self.font()
        active.setBold(True)
        role = Qt.ItemDataRole.FontRole
        for index in range(self.count()):
            font = active if self.itemData(index) in senders else None
            if self.itemData(index, role) != font:
                self.setItemData(index, font, role)

    def showPopup(self):
        # The standard combo popup takes keyboard focus away from the editor.
        # Use the same completion list for the arrow and for subsequent typing.
        self.setFocus()
        self.lineEdit().selectAll()
        if self.count():
            self.completer().setCompletionPrefix("")
            self.completer().complete()
