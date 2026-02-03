from PySide6.QtWidgets import QTableWidget, QHeaderView


class AutoClearingTableWidget(QTableWidget):
    """
    A QTableWidget that automatically removes the oldest rows when the row count exceeds a specified limit.
    """

    def __init__(self, max_rows=1000, parent=None):
        super().__init__(parent)
        self.max_rows = max_rows
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def add_row(self, data):
        """
        Adds a new row to the table with the given data.
        If the row count exceeds max_rows, the oldest row is removed.
        :param data: A list of QTableWidgetItems for the new row.
        """
        row_count = self.rowCount()
        if row_count >= self.max_rows:
            self.removeRow(0)

        self.insertRow(self.rowCount())
        for i, item in enumerate(data):
            self.setItem(self.rowCount() - 1, i, item)
