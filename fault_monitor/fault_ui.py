"""Fault Monitor UI Window"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel,
    QGroupBox, QSplitter, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QColor
from datetime import datetime
from logger import get_logger
from ui.custom_widgets import AutoClearingTableWidget

log = get_logger("FAULT_UI")


# Equipment name mapping for display
EQUIPMENT_DISPLAY_NAMES = {
    "FILLER": "Filler",
    "BLOW_MOULDER": "Blow Moulder", 
    "LABELLER": "Labeller"
}


class FaultMonitorWindow(QWidget):
    """Window for monitoring machine fault codes"""
    
    start_monitoring_requested = Signal()  # Signal when user clicks Start Monitoring
    stop_monitoring_requested = Signal()   # Signal when user clicks Stop Monitoring
    refresh_history_requested = Signal()   # Signal when user clicks Refresh History
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Fault Monitor - WinCC Ingest Log")
        self.setMinimumWidth(1000)
        self.setMinimumHeight(700)
        self.resize(1200, 800)
        
        self.is_monitoring = False
        
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # Top bar with title and control buttons
        top_bar = QHBoxLayout()
        
        title_label = QLabel("Fault Code Monitor")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        top_bar.addWidget(title_label)
        
        top_bar.addStretch()
        
        self.start_btn = QPushButton("Start Monitoring")
        self.start_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 8px 16px;")
        self.start_btn.clicked.connect(self._on_start_clicked)
        top_bar.addWidget(self.start_btn)
        
        self.stop_btn = QPushButton("Stop Monitoring")
        self.stop_btn.setStyleSheet("background-color: #f44336; color: white; font-weight: bold; padding: 8px 16px;")
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        self.stop_btn.setEnabled(False)
        top_bar.addWidget(self.stop_btn)
        
        main_layout.addLayout(top_bar)
        
        # Status label
        self.status_label = QLabel("Status: Not monitoring")
        self.status_label.setStyleSheet("color: #666; padding: 5px; background-color: #f0f0f0; border-radius: 3px;")
        main_layout.addWidget(self.status_label)
        
        # Splitter for current status (top) and history (bottom)
        splitter = QSplitter(Qt.Vertical)
        
        # CURRENT STATUS PANEL
        current_group = QGroupBox("Current Fault Status")
        current_layout = QVBoxLayout(current_group)
        
        self.status_table = QTableWidget()
        self.status_table.setColumnCount(3)
        self.status_table.setHorizontalHeaderLabels(["Equipment", "Fault Code", "Last Updated"])
        self.status_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.status_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.status_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.status_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.status_table.setAlternatingRowColors(True)
        self.status_table.setMaximumHeight(200)
        
        # Initialize with 3 equipment rows
        self._initialize_status_table()
        
        current_layout.addWidget(self.status_table)
        splitter.addWidget(current_group)
        
        # HISTORY PANEL
        history_group = QGroupBox("Fault History Log (wincc_ingest_log)")
        history_layout = QVBoxLayout(history_group)
        
        # Refresh button for history
        refresh_layout = QHBoxLayout()
        refresh_layout.addStretch()
        self.refresh_btn = QPushButton("Refresh History")
        self.refresh_btn.clicked.connect(self.refresh_history_requested.emit)
        refresh_layout.addWidget(self.refresh_btn)
        history_layout.addLayout(refresh_layout)
        
        self.history_table = AutoClearingTableWidget(max_rows=2000) # Use auto-clearing table
        self.history_table.setColumnCount(3)
        self.history_table.setHorizontalHeaderLabels(["Equipment ID", "Message ID (Fault Code)", "Event Timestamp"])
        self.history_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.history_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.history_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_table.setAlternatingRowColors(True)
        
        history_layout.addWidget(self.history_table)
        splitter.addWidget(history_group)
        
        # Set splitter sizes (30% current, 70% history)
        splitter.setSizes([250, 550])
        
        main_layout.addWidget(splitter)
        
        # Bottom info label
        info_label = QLabel(
            "Monitored Tags: MBPCL_KRONES_FL_FirstFault (Filler), "
            "MBPCL_KRONES_BM_FirstFault_1 (Blow Moulder), "
            "MBPCL_KRONES_LB_FirstFault_4 (Labeller)"
        )
        info_label.setStyleSheet("color: #888; font-size: 10px; padding: 5px;")
        info_label.setWordWrap(True)
        main_layout.addWidget(info_label)
    
    def _initialize_status_table(self):
        """Initialize the current status table with 3 equipment rows"""
        self.status_table.setRowCount(3)
        
        equipment_order = ["FILLER", "BLOW_MOULDER", "LABELLER"]
        
        for row, equipment in enumerate(equipment_order):
            # Equipment name
            name_item = QTableWidgetItem(EQUIPMENT_DISPLAY_NAMES[equipment])
            name_item.setData(Qt.UserRole, equipment)  # Store internal name
            self.status_table.setItem(row, 0, name_item)
            
            # Fault code - initially "Waiting..."
            fault_item = QTableWidgetItem("Waiting...")
            fault_item.setTextAlignment(Qt.AlignCenter)
            self.status_table.setItem(row, 1, fault_item)
            
            # Last updated
            time_item = QTableWidgetItem("-")
            time_item.setTextAlignment(Qt.AlignCenter)
            self.status_table.setItem(row, 2, time_item)
    
    def _on_start_clicked(self):
        """Handle Start Monitoring button click"""
        self.start_monitoring_requested.emit()
    
    def _on_stop_clicked(self):
        """Handle Stop Monitoring button click"""
        self.stop_monitoring_requested.emit()
    
    def set_monitoring_state(self, is_monitoring):
        """Update UI to reflect monitoring state"""
        self.is_monitoring = is_monitoring
        
        if is_monitoring:
            self.status_label.setText("Status: Monitoring active - Logging fault changes to database")
            self.status_label.setStyleSheet("color: white; background-color: #4CAF50; padding: 5px; border-radius: 3px; font-weight: bold;")
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
        else:
            self.status_label.setText("Status: Not monitoring")
            self.status_label.setStyleSheet("color: #666; padding: 5px; background-color: #f0f0f0; border-radius: 3px;")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
    
    def update_fault_status(self, equipment_name, fault_code, timestamp):
        """Update current status table with new fault code"""
        # Find the row for this equipment
        for row in range(self.status_table.rowCount()):
            name_item = self.status_table.item(row, 0)
            if name_item and name_item.data(Qt.UserRole) == equipment_name:
                # Update fault code
                fault_item = QTableWidgetItem(str(fault_code))
                fault_item.setTextAlignment(Qt.AlignCenter)
                
                # Color code: green for 0 (running), red for non-zero (fault)
                if fault_code == 0:
                    fault_item.setBackground(QColor(200, 255, 200))  # Light green
                else:
                    fault_item.setBackground(QColor(255, 200, 200))  # Light red
                
                self.status_table.setItem(row, 1, fault_item)
                
                # Update timestamp
                time_str = timestamp.strftime("%Y-%m-%d %H:%M:%S")
                time_item = QTableWidgetItem(time_str)
                time_item.setTextAlignment(Qt.AlignCenter)
                self.status_table.setItem(row, 2, time_item)
                
                break
    
    def load_history(self, history_data):
        """Load fault history into the history table"""
        self.history_table.setRowCount(0) # Clear existing data before loading
        
        for equipment_id, message_id, event_timestamp in history_data:
            # Equipment ID
            eq_item = QTableWidgetItem(str(equipment_id))
            eq_item.setTextAlignment(Qt.AlignCenter)
            
            # Message ID (fault code)
            msg_item = QTableWidgetItem(str(message_id))
            msg_item.setTextAlignment(Qt.AlignCenter)
            
            # Color code
            if message_id == 0:
                msg_item.setBackground(QColor(200, 255, 200))
            else:
                msg_item.setBackground(QColor(255, 200, 200))
            
            # Timestamp
            if isinstance(event_timestamp, datetime):
                time_str = event_timestamp.strftime("%Y-%m-%d %H:%M:%S")
            else:
                time_str = str(event_timestamp)
            
            time_item = QTableWidgetItem(time_str)
            
            # Add row using the centralized method
            self.history_table.add_row([eq_item, msg_item, time_item])
    
    def show_error(self, message):
        """Show error message dialog"""
        QMessageBox.critical(self, "Error", message)
    
    def show_info(self, message):
        """Show info message dialog"""
        QMessageBox.information(self, "Information", message)
