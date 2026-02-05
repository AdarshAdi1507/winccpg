from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QListWidget, QListWidgetItem, QLabel, QLineEdit,
    QTableWidget, QTableWidget, QTableWidgetItem, QHeaderView, QSplitter,
    QApplication, QGroupBox, QFormLayout
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QCloseEvent

from ui.custom_widgets import AutoClearingTableWidget


class MainWindow(QWidget):
    configure_requested = Signal()  # Signal when user clicks Configure button
    cleanup_requested = Signal()  # Signal when user clicks Cleanup Subscriptions button
    window_closed = Signal()  # Signal when window is closed
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OPC UA to PostgreSQL - Live Data Monitor")
        self.setMinimumWidth(1000)
        self.setMinimumHeight(600)
        self.resize(1200, 700)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # Top bar with title and Configure button
        top_bar = QHBoxLayout()
        
        title_label = QLabel("Live Data Monitor")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        top_bar.addWidget(title_label)
        
        top_bar.addStretch()
        
        self.oee_monitor_btn = QPushButton("OEE Monitor")
        self.oee_monitor_btn.setStyleSheet("background-color: #2196F3; color: white; font-weight: bold; padding: 8px 16px;")
        top_bar.addWidget(self.oee_monitor_btn)
        
        self.fault_monitor_btn = QPushButton("Fault Monitor")
        self.fault_monitor_btn.setStyleSheet("background-color: #FF9800; color: white; font-weight: bold; padding: 8px 16px;")
        top_bar.addWidget(self.fault_monitor_btn)
        
        self.cleanup_btn = QPushButton("🧹 Cleanup Subscriptions")
        self.cleanup_btn.setStyleSheet("background-color: #F44336; color: white; font-weight: bold; padding: 8px 16px;")
        self.cleanup_btn.setToolTip("Force delete all OPC UA subscriptions (use if 'too many subscriptions' error occurs)")
        top_bar.addWidget(self.cleanup_btn)
        
        self.configure_btn = QPushButton("Configure")
        self.configure_btn.clicked.connect(self.configure_requested.emit)
        top_bar.addWidget(self.configure_btn)
        
        main_layout.addLayout(top_bar)
        
        # Splitter for left (tag list) and right (live data) panels
        splitter = QSplitter(Qt.Horizontal)
        
        # LEFT PANEL - Tag Selection
        left_group = QGroupBox("Tag Selection")
        left_layout = QVBoxLayout(left_group)
        
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search tags...")
        left_layout.addWidget(self.search_box)

        # Loading label
        self.loading_label = QLabel("")
        self.loading_label.setAlignment(Qt.AlignCenter)
        self.loading_label.setStyleSheet("color: blue;")
        self.loading_label.hide()
        left_layout.addWidget(self.loading_label)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.MultiSelection)
        left_layout.addWidget(self.list_widget)

        # Button layout
        button_layout = QHBoxLayout()
        self.select_all_btn = QPushButton("Select All")
        button_layout.addWidget(self.select_all_btn)
        
        self.clear_selection_btn = QPushButton("Clear Selection")
        button_layout.addWidget(self.clear_selection_btn)
        left_layout.addLayout(button_layout)

        self.save_btn = QPushButton("Add Selected Tags")
        left_layout.addWidget(self.save_btn)
        
        splitter.addWidget(left_group)
        
        # RIGHT PANEL - Live Data Display
        right_group = QGroupBox("Live Data")
        right_layout = QVBoxLayout(right_group)
        
        self.live_table = AutoClearingTableWidget(max_rows=1000)  # Use the new auto-clearing table
        self.live_table.setColumnCount(3)
        self.live_table.setHorizontalHeaderLabels(["Tag Name", "Value", "Timestamp"])
        self.live_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.live_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.live_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.live_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.live_table.setAlternatingRowColors(True)
        right_layout.addWidget(self.live_table)
        
        splitter.addWidget(right_group)
        
        # Set initial splitter sizes (35% left, 65% right)
        splitter.setSizes([400, 800])
        
        main_layout.addWidget(splitter)
        
        # Bottom status bar - subtle and compact
        self.status = QLabel("Ready")
        self.status.setStyleSheet("color: #666; font-size: 11px; padding: 2px; margin: 0px;")
        self.status.setMaximumHeight(20)
        main_layout.addWidget(self.status)
        
        self.all_tags = []
        self.is_saving = False
        self.live_data_map = {}  # Map node_id to row in live table
        self.subscribed_tags = set()  # Track which tags are already subscribed
        
        # Connect clear selection button
        self.clear_selection_btn.clicked.connect(self.list_widget.clearSelection)


    def show_loading_message(self, message):
        """Show loading message while tags are being retrieved"""
        self.loading_label.setText(message)
        self.loading_label.show()
        self.list_widget.hide()
        self.select_all_btn.setEnabled(False)
        self.save_btn.setEnabled(False)

    def load_tags(self, tags):
        """Load tags and hide loading message"""
        self.all_tags = tags
        self.loading_label.hide()
        self.list_widget.show()
        self.select_all_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        self._populate_list(tags)
        self.status.setText(f"Ready - {len(tags)} tags available")


    def _populate_list(self, tags):
        self.list_widget.clear()
        for tag in tags:
            item = QListWidgetItem(tag["browse_name"])
            item.setData(Qt.UserRole, tag)
            # Mark already subscribed tags
            if tag["node_id"] in self.subscribed_tags:
                item.setForeground(Qt.gray)
            self.list_widget.addItem(item)


    def get_selected_tags(self):
        """Get selected tags that are not already subscribed"""
        selected = []
        for item in self.list_widget.selectedItems():
            tag = item.data(Qt.UserRole)
            if tag["node_id"] not in self.subscribed_tags:
                selected.append(tag)
        return selected
    
    def mark_tags_subscribed(self, tags):
        """Mark tags as subscribed so they can't be added again"""
        for tag in tags:
            self.subscribed_tags.add(tag["node_id"])
        # Refresh the list to show subscribed tags in gray
        self._populate_list(self.all_tags)
    
    def update_live_data(self, node_id, browse_name, value, timestamp):
        """Update live data table with new values"""
        name_item = QTableWidgetItem(browse_name)
        value_item = QTableWidgetItem(str(value))
        timestamp_item = QTableWidgetItem(timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3])
        
        self.live_table.add_row([name_item, value_item, timestamp_item])
    
    def set_saving_status(self, is_saving, record_count=0):
        """Update status to show saving state"""
        self.is_saving = is_saving
        if is_saving:
            self.status.setText(f"Saving... {record_count} records | {len(self.subscribed_tags)} tags subscribed")
            self.status.setStyleSheet("color: green; font-size: 11px;")
            self.save_btn.setText("Add More Tags")
            # Keep button enabled to allow adding more tags
            self.save_btn.setEnabled(True)
        else:
            self.status.setText("Ready")
            self.status.setStyleSheet("color: #666; font-size: 11px;")
            self.save_btn.setText("Add Selected Tags")
            self.save_btn.setEnabled(True)
    
    def clear_live_data(self):
        """Clear live data table"""
        self.live_table.setRowCount(0)
        self.live_data_map.clear()
        self.subscribed_tags.clear()
    
    def show_cleanup_status(self, message, is_error=False):
        """Show cleanup operation status"""
        if is_error:
            self.status.setText(f"Cleanup Error: {message}")
            self.status.setStyleSheet("color: red; font-size: 11px;")
        else:
            self.status.setText(message)
            self.status.setStyleSheet("color: green; font-size: 11px;")
    
    def closeEvent(self, event: QCloseEvent):
        """Handle window close - quit the application"""
        self.window_closed.emit()
        QApplication.quit()
        event.accept()

