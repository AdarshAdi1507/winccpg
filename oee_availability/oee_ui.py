"""OEE Availability, Performance & Quality Monitor UI Window"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel,
    QGroupBox, QSplitter, QMessageBox, QTabWidget
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QColor
from datetime import datetime
from logger import get_logger
from ui.custom_widgets import AutoClearingTableWidget

log = get_logger("OEE_UI")


class OEEAvailabilityWindow(QWidget):
    """Window for monitoring OEE Availability, Performance and Quality data inserts"""
    
    start_monitoring_requested = Signal()  # Signal when user clicks Start Monitoring
    stop_monitoring_requested = Signal()   # Signal when user clicks Stop Monitoring
    refresh_history_requested = Signal()   # Signal when user clicks Refresh History (Availability)
    refresh_performance_history_requested = Signal()  # Signal when user clicks Refresh History (Performance)
    refresh_quality_history_requested = Signal()  # Signal when user clicks Refresh History (Quality)
    refresh_downtime_history_requested = Signal()  # Signal when user clicks Refresh History (Downtime)
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OEE Monitor - Availability, Performance & Quality")
        self.setMinimumWidth(1200)
        self.setMinimumHeight(700)
        self.resize(1400, 800)
        
        self.is_monitoring = False
        self.insert_count = 0
        self.performance_insert_count = 0
        self.quality_insert_count = 0
        self.downtime_insert_count = 0
        
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # Top bar with title and control buttons
        top_bar = QHBoxLayout()
        
        title_label = QLabel("OEE Monitor (Availability, Performance & Quality)")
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
        
        # Statistics panel
        stats_layout = QHBoxLayout()
        
        self.insert_count_label = QLabel("Availability Records: 0")
        self.insert_count_label.setStyleSheet("font-weight: bold; padding: 5px;")
        stats_layout.addWidget(self.insert_count_label)
        
        self.performance_insert_count_label = QLabel("Performance Records: 0")
        self.performance_insert_count_label.setStyleSheet("font-weight: bold; padding: 5px; color: #9C27B0;")
        stats_layout.addWidget(self.performance_insert_count_label)
        
        self.quality_insert_count_label = QLabel("Quality Records: 0")
        self.quality_insert_count_label.setStyleSheet("font-weight: bold; padding: 5px; color: #FF9800;")
        stats_layout.addWidget(self.quality_insert_count_label)
        
        self.downtime_insert_count_label = QLabel("Downtime Records: 0")
        self.downtime_insert_count_label.setStyleSheet("font-weight: bold; padding: 5px; color: #E91E63;")
        stats_layout.addWidget(self.downtime_insert_count_label)
        
        stats_layout.addStretch()
        
        self.enabled_equipment_label = QLabel("Enabled Equipment: None")
        self.enabled_equipment_label.setStyleSheet("color: #2196F3; padding: 5px;")
        stats_layout.addWidget(self.enabled_equipment_label)
        
        main_layout.addLayout(stats_layout)
        
        # Tab widget for Availability, Performance and Quality
        self.tab_widget = QTabWidget()
        
        # =====================
        # AVAILABILITY TAB (with Downtime sub-section)
        # =====================
        availability_tab = QWidget()
        availability_layout = QVBoxLayout(availability_tab)
        
        # Sub-tab widget for Availability Data and Downtime Tracking
        self.availability_sub_tabs = QTabWidget()
        
        # --- SUB-TAB 1: Availability Data ---
        avail_data_tab = QWidget()
        avail_data_layout = QVBoxLayout(avail_data_tab)
        
        # Splitter for current tag values (top) and history (bottom)
        splitter = QSplitter(Qt.Vertical)
        
        # CURRENT TAG VALUES PANEL
        current_group = QGroupBox("Current Tag Values")
        current_layout = QVBoxLayout(current_group)
        
        self.tag_table = QTableWidget()
        self.tag_table.setColumnCount(4)
        self.tag_table.setHorizontalHeaderLabels(["Equipment", "Tag Name", "Current Value", "Last Updated"])
        self.tag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tag_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tag_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tag_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tag_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tag_table.setAlternatingRowColors(True)
        self.tag_table.setMaximumHeight(200)
        
        current_layout.addWidget(self.tag_table)
        splitter.addWidget(current_group)
        
        # HISTORY PANEL
        history_group = QGroupBox("Recent Inserts (f_krones_oee_availability_wincc)")
        history_layout = QVBoxLayout(history_group)
        
        # Refresh button for history
        refresh_layout = QHBoxLayout()
        refresh_layout.addStretch()
        self.refresh_btn = QPushButton("Refresh History")
        self.refresh_btn.clicked.connect(self.refresh_history_requested.emit)
        refresh_layout.addWidget(self.refresh_btn)
        history_layout.addLayout(refresh_layout)
        
        self.history_table = AutoClearingTableWidget(max_rows=1000)
        self.history_table.setColumnCount(12)
        self.history_table.setHorizontalHeaderLabels([
            "ID", "Line ID", "Equipment ID", "Downtime Start", "Downtime End",
            "Cleaning In Place", "Change Over", "Line Issue",
            "Planned Maint.", "Others", "Operating Hrs (min)", "Created At"
        ])
        
        # Set column resize modes
        for i in range(12):
            self.history_table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        
        self.history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_table.setAlternatingRowColors(True)
        
        history_layout.addWidget(self.history_table)
        splitter.addWidget(history_group)
        
        # Set splitter sizes (25% current, 75% history)
        splitter.setSizes([200, 600])
        
        avail_data_layout.addWidget(splitter)
        self.availability_sub_tabs.addTab(avail_data_tab, "📈 Availability Data")
        
        # --- SUB-TAB 2: Downtime Tracking ---
        downtime_tab = QWidget()
        downtime_layout = QVBoxLayout(downtime_tab)
        
        # Downtime splitter for current state (top) and history (bottom)
        downtime_splitter = QSplitter(Qt.Vertical)
        
        # CURRENT DOWNTIME STATE PANEL
        downtime_state_group = QGroupBox("Current Machine State (Filler)")
        downtime_state_layout = QVBoxLayout(downtime_state_group)
        
        # State info layout
        state_info_layout = QHBoxLayout()
        
        self.current_state_label = QLabel("Current State: Unknown")
        self.current_state_label.setStyleSheet("font-weight: bold; font-size: 14px; padding: 10px;")
        state_info_layout.addWidget(self.current_state_label)
        
        self.state_duration_label = QLabel("Duration: --")
        self.state_duration_label.setStyleSheet("font-size: 12px; padding: 10px; color: #666;")
        state_info_layout.addWidget(self.state_duration_label)
        
        self.last_batch_start_label = QLabel("Last Batch Start: --")
        self.last_batch_start_label.setStyleSheet("font-size: 12px; padding: 10px; color: #4CAF50;")
        state_info_layout.addWidget(self.last_batch_start_label)
        
        self.last_batch_end_label = QLabel("Last Batch End: --")
        self.last_batch_end_label.setStyleSheet("font-size: 12px; padding: 10px; color: #f44336;")
        state_info_layout.addWidget(self.last_batch_end_label)
        
        state_info_layout.addStretch()
        downtime_state_layout.addLayout(state_info_layout)
        
        # State code legend
        legend_label = QLabel(
            "<b>State Codes:</b> 0=Off | 1=Production | 2=Start up | 4=Run Down | "
            "8=Clean | 16=Changeover | 32=Maintenance | 64=Break"
        )
        legend_label.setStyleSheet("color: #888; font-size: 10px; padding: 5px; background-color: #f5f5f5;")
        legend_label.setWordWrap(True)
        downtime_state_layout.addWidget(legend_label)
        
        downtime_splitter.addWidget(downtime_state_group)
        
        # DOWNTIME HISTORY PANEL
        downtime_history_group = QGroupBox("Recent Downtime Records")
        downtime_history_layout = QVBoxLayout(downtime_history_group)
        
        # Refresh button for downtime history
        downtime_refresh_layout = QHBoxLayout()
        downtime_refresh_layout.addStretch()
        self.downtime_refresh_btn = QPushButton("Refresh Downtime History")
        self.downtime_refresh_btn.clicked.connect(self.refresh_downtime_history_requested.emit)
        downtime_refresh_layout.addWidget(self.downtime_refresh_btn)
        downtime_history_layout.addLayout(downtime_refresh_layout)
        
        self.downtime_history_table = AutoClearingTableWidget(max_rows=1000)
        self.downtime_history_table.setColumnCount(10)
        self.downtime_history_table.setHorizontalHeaderLabels([
            "ID", "Line ID", "Equip ID", "State Code", "State Name",
            "Downtime Start", "Downtime End", "Duration (min)",
            "Column", "Created At"
        ])
        
        # Set column resize modes
        for i in range(10):
            self.downtime_history_table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        
        self.downtime_history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.downtime_history_table.setAlternatingRowColors(True)
        
        downtime_history_layout.addWidget(self.downtime_history_table)
        downtime_splitter.addWidget(downtime_history_group)
        
        # Set splitter sizes (30% state, 70% history)
        downtime_splitter.setSizes([150, 500])
        
        downtime_layout.addWidget(downtime_splitter)
        self.availability_sub_tabs.addTab(downtime_tab, "⏱️ Downtime Tracking")
        
        availability_layout.addWidget(self.availability_sub_tabs)
        self.tab_widget.addTab(availability_tab, "📊 Availability")
        
        # =====================
        # PERFORMANCE TAB
        # =====================
        performance_tab = QWidget()
        performance_layout = QVBoxLayout(performance_tab)
        
        # Splitter for current tag values (top) and history (bottom)
        perf_splitter = QSplitter(Qt.Vertical)
        
        # CURRENT TAG VALUES PANEL (Performance)
        perf_current_group = QGroupBox("Current Performance Tag Values")
        perf_current_layout = QVBoxLayout(perf_current_group)
        
        self.perf_tag_table = QTableWidget()
        self.perf_tag_table.setColumnCount(4)
        self.perf_tag_table.setHorizontalHeaderLabels(["Equipment", "Tag Name", "Current Value", "Last Updated"])
        self.perf_tag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.perf_tag_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.perf_tag_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.perf_tag_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.perf_tag_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.perf_tag_table.setAlternatingRowColors(True)
        self.perf_tag_table.setMaximumHeight(200)
        
        perf_current_layout.addWidget(self.perf_tag_table)
        perf_splitter.addWidget(perf_current_group)
        
        # HISTORY PANEL (Performance)
        perf_history_group = QGroupBox("Recent Inserts (f_krones_oee_performance)")
        perf_history_layout = QVBoxLayout(perf_history_group)
        
        # Refresh button for performance history
        perf_refresh_layout = QHBoxLayout()
        perf_refresh_layout.addStretch()
        self.perf_refresh_btn = QPushButton("Refresh History")
        self.perf_refresh_btn.clicked.connect(self.refresh_performance_history_requested.emit)
        perf_refresh_layout.addWidget(self.perf_refresh_btn)
        perf_history_layout.addLayout(perf_refresh_layout)
        
        self.perf_history_table = AutoClearingTableWidget(max_rows=1000)
        self.perf_history_table.setColumnCount(9)
        self.perf_history_table.setHorizontalHeaderLabels([
            "ID", "Line ID", "Equipment ID", "Batch Start", "Batch End",
            "Machine Speed", "Good Units", "Planned Prod Time", "Created At"
        ])
        
        # Set column resize modes
        for i in range(9):
            self.perf_history_table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        
        self.perf_history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.perf_history_table.setAlternatingRowColors(True)
        
        perf_history_layout.addWidget(self.perf_history_table)
        perf_splitter.addWidget(perf_history_group)
        
        # Set splitter sizes (25% current, 75% history)
        perf_splitter.setSizes([200, 600])
        
        performance_layout.addWidget(perf_splitter)
        self.tab_widget.addTab(performance_tab, "⚡ Performance")
        
        # =====================
        # QUALITY TAB (with sub-tabs)
        # =====================
        quality_tab = QWidget()
        quality_main_layout = QVBoxLayout(quality_tab)
        
        # Create sub-tabs for Quality
        self.quality_sub_tabs = QTabWidget()
        
        # --- SUB-TAB 1: Quality Data ---
        quality_data_tab = QWidget()
        quality_layout = QVBoxLayout(quality_data_tab)
        
        # Splitter for current tag values (top) and history (bottom)
        quality_splitter = QSplitter(Qt.Vertical)
        
        # CURRENT TAG VALUES PANEL (Quality)
        quality_current_group = QGroupBox("Current Quality Tag Values")
        quality_current_layout = QVBoxLayout(quality_current_group)
        
        self.quality_tag_table = QTableWidget()
        self.quality_tag_table.setColumnCount(4)
        self.quality_tag_table.setHorizontalHeaderLabels(["Equipment", "Tag Name", "Current Value", "Last Updated"])
        self.quality_tag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.quality_tag_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.quality_tag_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.quality_tag_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.quality_tag_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.quality_tag_table.setAlternatingRowColors(True)
        self.quality_tag_table.setMaximumHeight(200)
        
        quality_current_layout.addWidget(self.quality_tag_table)
        quality_splitter.addWidget(quality_current_group)
        
        # HISTORY PANEL (Quality)
        quality_history_group = QGroupBox("Recent Inserts (f_krones_oee_quality)")
        quality_history_layout = QVBoxLayout(quality_history_group)
        
        # Refresh button for quality history
        quality_refresh_layout = QHBoxLayout()
        quality_refresh_layout.addStretch()
        self.quality_refresh_btn = QPushButton("Refresh History")
        self.quality_refresh_btn.clicked.connect(self.refresh_quality_history_requested.emit)
        quality_refresh_layout.addWidget(self.quality_refresh_btn)
        quality_history_layout.addLayout(quality_refresh_layout)
        
        self.quality_history_table = AutoClearingTableWidget(max_rows=1000)
        self.quality_history_table.setColumnCount(8)
        self.quality_history_table.setHorizontalHeaderLabels([
            "ID", "Line ID", "Equipment ID", "Batch Start", "Batch End",
            "Good Units", "Total Processed", "Created At"
        ])
        
        # Set column resize modes
        for i in range(8):
            self.quality_history_table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        
        self.quality_history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.quality_history_table.setAlternatingRowColors(True)
        
        quality_history_layout.addWidget(self.quality_history_table)
        quality_splitter.addWidget(quality_history_group)
        
        # Set splitter sizes (25% current, 75% history)
        quality_splitter.setSizes([200, 600])
        
        quality_layout.addWidget(quality_splitter)
        self.quality_sub_tabs.addTab(quality_data_tab, "📊 Quality Data")
        
        # --- SUB-TAB 2: Dashboard (Subarea 13) ---
        dashboard_tab = QWidget()
        dashboard_layout = QVBoxLayout(dashboard_tab)
        
        # Dashboard info panel
        dashboard_info_group = QGroupBox("Dashboard Subarea 13 - Filler Hourly Production")
        dashboard_info_layout = QVBoxLayout(dashboard_info_group)
        
        info_label1 = QLabel("📊 Tracks Filler production every 1 hour during Operating state (128)")
        info_label1.setStyleSheet("font-size: 12px; padding: 5px;")
        dashboard_info_layout.addWidget(info_label1)
        
        info_label2 = QLabel("📈 Columns: Theoretical Available Time (hours) | Actual Production (bottle delta)")
        info_label2.setStyleSheet("font-size: 11px; padding: 5px; color: #666;")
        dashboard_info_layout.addWidget(info_label2)
        
        info_label3 = QLabel("📍 Table: f_krones_dashboard1_subarea13")
        info_label3.setStyleSheet("font-size: 11px; padding: 5px; color: #2196F3; font-weight: bold;")
        dashboard_info_layout.addWidget(info_label3)
        
        dashboard_layout.addWidget(dashboard_info_group)
        
        # Dashboard history table
        dashboard_history_group = QGroupBox("Recent Dashboard Records (1-hour intervals)")
        dashboard_history_layout = QVBoxLayout(dashboard_history_group)
        
        # Refresh button for dashboard history
        dashboard_refresh_layout = QHBoxLayout()
        dashboard_refresh_layout.addStretch()
        self.dashboard_refresh_btn = QPushButton("🔄 Refresh Dashboard")
        self.dashboard_refresh_btn.clicked.connect(self._refresh_dashboard_history)
        dashboard_refresh_layout.addWidget(self.dashboard_refresh_btn)
        dashboard_history_layout.addLayout(dashboard_refresh_layout)
        
        self.dashboard_history_table = AutoClearingTableWidget(max_rows=500)
        self.dashboard_history_table.setColumnCount(7)
        self.dashboard_history_table.setHorizontalHeaderLabels([
            "ID", "Batch Start", "Batch End", 
            "Theoretical Time (hrs)", "Actual Production (bottles)",
            "Duration (min)", "Created At"
        ])
        
        # Set column resize modes
        for i in range(7):
            self.dashboard_history_table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        
        self.dashboard_history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.dashboard_history_table.setAlternatingRowColors(True)
        
        # Color coding for better visibility
        self.dashboard_history_table.setStyleSheet("""
            QTableWidget {
                gridline-color: #d0d0d0;
            }
            QTableWidget::item {
                padding: 5px;
            }
        """)
        
        dashboard_history_layout.addWidget(self.dashboard_history_table)
        dashboard_layout.addWidget(dashboard_history_group)
        
        self.quality_sub_tabs.addTab(dashboard_tab, "📊 Dashboard (1hr)")
        
        quality_main_layout.addWidget(self.quality_sub_tabs)
        self.tab_widget.addTab(quality_tab, "✅ Quality")
        
        main_layout.addWidget(self.tab_widget)
        
        # Bottom info label
        self.info_label = QLabel("Configuration: oee_config.json (Availability) | oee_performance_config.json (Performance) | oee_quality_config.json (Quality)")
        self.info_label.setStyleSheet("color: #888; font-size: 10px; padding: 5px;")
        self.info_label.setWordWrap(True)
        main_layout.addWidget(self.info_label)
        
        # Track tag rows for updates (Availability)
        self.tag_row_map = {}  # {(equipment_code, tag_name): row_index}
        
        # Track tag rows for updates (Performance)
        self.perf_tag_row_map = {}  # {(equipment_code, tag_name): row_index}
        
        # Track tag rows for updates (Quality)
        self.quality_tag_row_map = {}  # {(equipment_code, tag_name): row_index}
    
    def _on_start_clicked(self):
        """Handle start button click"""
        self.start_monitoring_requested.emit()
    
    def _on_stop_clicked(self):
        """Handle stop button click"""
        self.stop_monitoring_requested.emit()
    
    def set_monitoring_state(self, is_monitoring):
        """Update UI based on monitoring state"""
        self.is_monitoring = is_monitoring
        
        self.start_btn.setEnabled(not is_monitoring)
        self.stop_btn.setEnabled(is_monitoring)
        
        if is_monitoring:
            self.status_label.setText("Status: Monitoring active ✓")
            self.status_label.setStyleSheet("color: white; padding: 5px; background-color: #4CAF50; border-radius: 3px;")
        else:
            self.status_label.setText("Status: Not monitoring")
            self.status_label.setStyleSheet("color: #666; padding: 5px; background-color: #f0f0f0; border-radius: 3px;")
    
    def show_info(self, message):
        """Show info message in status"""
        self.status_label.setText(f"Status: {message}")
        self.status_label.setStyleSheet("color: #2196F3; padding: 5px; background-color: #E3F2FD; border-radius: 3px;")
    
    def show_error(self, message):
        """Show error message"""
        self.status_label.setText(f"Error: {message}")
        self.status_label.setStyleSheet("color: white; padding: 5px; background-color: #f44336; border-radius: 3px;")
    
    def set_enabled_equipment(self, equipment_list):
        """Update the enabled equipment display"""
        if equipment_list:
            self.enabled_equipment_label.setText(f"Enabled Equipment: {', '.join(equipment_list)}")
        else:
            self.enabled_equipment_label.setText("Enabled Equipment: None")
    
    def set_subscribed_tags(self, tags_info):
        """
        Initialize the tag table with subscribed tags (Availability).
        
        Args:
            tags_info: List of dicts with 'equipment_code' and 'tag_name'
        """
        self.tag_table.setRowCount(len(tags_info))
        self.tag_row_map.clear()
        
        for row, info in enumerate(tags_info):
            equipment_code = info['equipment_code']
            tag_name = info['tag_name']
            
            self.tag_row_map[(equipment_code, tag_name)] = row
            
            # Equipment
            equip_item = QTableWidgetItem(equipment_code)
            self.tag_table.setItem(row, 0, equip_item)
            
            # Tag name
            tag_item = QTableWidgetItem(tag_name)
            self.tag_table.setItem(row, 1, tag_item)
            
            # Value - initially waiting
            value_item = QTableWidgetItem("Waiting...")
            value_item.setTextAlignment(Qt.AlignCenter)
            self.tag_table.setItem(row, 2, value_item)
            
            # Timestamp
            time_item = QTableWidgetItem("-")
            time_item.setTextAlignment(Qt.AlignCenter)
            self.tag_table.setItem(row, 3, time_item)
        
        # Update info label with monitored tags
        tag_list = [f"{t['tag_name']} ({t['equipment_code']})" for t in tags_info]
        self.info_label.setText(f"Availability Tags: {', '.join(tag_list) if tag_list else 'None'}")
    
    def set_performance_subscribed_tags(self, tags_info):
        """
        Initialize the performance tag table with subscribed tags.
        
        Args:
            tags_info: List of dicts with 'equipment_code' and 'tag_name'
        """
        self.perf_tag_table.setRowCount(len(tags_info))
        self.perf_tag_row_map.clear()
        
        for row, info in enumerate(tags_info):
            equipment_code = info['equipment_code']
            tag_name = info['tag_name']
            
            self.perf_tag_row_map[(equipment_code, tag_name)] = row
            
            # Equipment
            equip_item = QTableWidgetItem(equipment_code)
            self.perf_tag_table.setItem(row, 0, equip_item)
            
            # Tag name
            tag_item = QTableWidgetItem(tag_name)
            self.perf_tag_table.setItem(row, 1, tag_item)
            
            # Value - initially waiting
            value_item = QTableWidgetItem("Waiting...")
            value_item.setTextAlignment(Qt.AlignCenter)
            self.perf_tag_table.setItem(row, 2, value_item)
            
            # Timestamp
            time_item = QTableWidgetItem("-")
            time_item.setTextAlignment(Qt.AlignCenter)
            self.perf_tag_table.setItem(row, 3, time_item)
    
    def set_quality_subscribed_tags(self, tags_info):
        """
        Initialize the quality tag table with subscribed tags.
        
        Args:
            tags_info: List of dicts with 'equipment_code' and 'tag_name'
        """
        self.quality_tag_table.setRowCount(len(tags_info))
        self.quality_tag_row_map.clear()
        
        for row, info in enumerate(tags_info):
            equipment_code = info['equipment_code']
            tag_name = info['tag_name']
            
            self.quality_tag_row_map[(equipment_code, tag_name)] = row
            
            # Equipment
            equip_item = QTableWidgetItem(equipment_code)
            self.quality_tag_table.setItem(row, 0, equip_item)
            
            # Tag name
            tag_item = QTableWidgetItem(tag_name)
            self.quality_tag_table.setItem(row, 1, tag_item)
            
            # Value - initially waiting
            value_item = QTableWidgetItem("Waiting...")
            value_item.setTextAlignment(Qt.AlignCenter)
            self.quality_tag_table.setItem(row, 2, value_item)
            
            # Timestamp
            time_item = QTableWidgetItem("-")
            time_item.setTextAlignment(Qt.AlignCenter)
            self.quality_tag_table.setItem(row, 3, time_item)
    
    def update_tag_value(self, equipment_code, tag_name, value, timestamp):
        """
        Update a tag value in the current values table (Availability).
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag name
            value: Current value
            timestamp: Timestamp of the value
        """
        key = (equipment_code, tag_name)
        if key not in self.tag_row_map:
            log.warning(f"Availability tag not found in table: {key}")
            return
        
        row = self.tag_row_map[key]
        
        # Update value
        value_item = QTableWidgetItem(str(value))
        value_item.setTextAlignment(Qt.AlignCenter)
        value_item.setBackground(QColor("#E8F5E9"))  # Light green to indicate recent update
        self.tag_table.setItem(row, 2, value_item)
        
        # Update timestamp
        if timestamp:
            if hasattr(timestamp, 'strftime'):
                time_str = timestamp.strftime("%Y-%m-%d %H:%M:%S")
            else:
                time_str = str(timestamp)
        else:
            time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        time_item = QTableWidgetItem(time_str)
        time_item.setTextAlignment(Qt.AlignCenter)
        self.tag_table.setItem(row, 3, time_item)
    
    def update_performance_tag_value(self, equipment_code, tag_name, value, timestamp):
        """
        Update a tag value in the performance current values table.
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag name
            value: Current value
            timestamp: Timestamp of the value
        """
        key = (equipment_code, tag_name)
        if key not in self.perf_tag_row_map:
            log.warning(f"Performance tag not found in table: {key}")
            return
        
        row = self.perf_tag_row_map[key]
        
        # Update value
        value_item = QTableWidgetItem(str(value))
        value_item.setTextAlignment(Qt.AlignCenter)
        value_item.setBackground(QColor("#F3E5F5"))  # Light purple to indicate recent update
        self.perf_tag_table.setItem(row, 2, value_item)
        
        # Update timestamp
        if timestamp:
            if hasattr(timestamp, 'strftime'):
                time_str = timestamp.strftime("%Y-%m-%d %H:%M:%S")
            else:
                time_str = str(timestamp)
        else:
            time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        time_item = QTableWidgetItem(time_str)
        time_item.setTextAlignment(Qt.AlignCenter)
        self.perf_tag_table.setItem(row, 3, time_item)
    
    def update_quality_tag_value(self, equipment_code, tag_name, value, timestamp):
        """
        Update a tag value in the quality current values table.
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag name
            value: Current value
            timestamp: Timestamp of the value
        """
        key = (equipment_code, tag_name)
        if key not in self.quality_tag_row_map:
            log.warning(f"Quality tag not found in table: {key}")
            return
        
        row = self.quality_tag_row_map[key]
        
        # Update value
        value_item = QTableWidgetItem(str(value))
        value_item.setTextAlignment(Qt.AlignCenter)
        value_item.setBackground(QColor("#FFF3E0"))  # Light orange to indicate recent update
        self.quality_tag_table.setItem(row, 2, value_item)
        
        # Update timestamp
        if timestamp:
            if hasattr(timestamp, 'strftime'):
                time_str = timestamp.strftime("%Y-%m-%d %H:%M:%S")
            else:
                time_str = str(timestamp)
        else:
            time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        time_item = QTableWidgetItem(time_str)
        time_item.setTextAlignment(Qt.AlignCenter)
        self.quality_tag_table.setItem(row, 3, time_item)
    
    def on_record_inserted(self, equipment_code, tag_name, value, availability_id):
        """
        Handle notification that an availability record was inserted.
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag that triggered the insert
            value: Tag value
            availability_id: ID of the inserted record
        """
        self.insert_count += 1
        self.insert_count_label.setText(f"Availability Records: {self.insert_count}")
        
        # Update tag value display
        self.update_tag_value(equipment_code, tag_name, value, datetime.now())
        
        log.info(f"Availability record inserted: {equipment_code}, availability_id={availability_id}")
    
    def on_performance_record_inserted(self, equipment_code, tag_name, value, performance_id):
        """
        Handle notification that a performance record was inserted.
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag that triggered the insert
            value: Tag value
            performance_id: ID of the inserted record
        """
        self.performance_insert_count += 1
        self.performance_insert_count_label.setText(f"Performance Records: {self.performance_insert_count}")
        
        # Update tag value display
        self.update_performance_tag_value(equipment_code, tag_name, value, datetime.now())
        
        log.info(f"Performance record inserted: {equipment_code}, performance_id={performance_id}")
    
    def on_quality_record_inserted(self, equipment_name, tag_type, display_value, quality_id):
        """
        Handle notification that a quality record was inserted.
        
        Args:
            equipment_name: Equipment name (e.g., "FILLER", "BLOW_MOULDER")
            tag_type: Type of record (e.g., "quality")
            display_value: Display value (e.g., "Δ1234" for bottle delta)
            quality_id: ID of the inserted record
        """
        self.quality_insert_count += 1
        self.quality_insert_count_label.setText(f"Quality Records: {self.quality_insert_count}")
        
        # Update tag value display
        self.update_quality_tag_value(equipment_name, tag_type, display_value, datetime.now())
        
        log.info(f"Quality record inserted: {equipment_name}, quality_id={quality_id}")
    
    def load_history(self, records):
        """
        Load history records into the availability history table.
        
        Args:
            records: List of record dicts from the database
        """
        self.history_table.setRowCount(0) # Clear before loading
        
        for record in records:
            # Downtime Start
            downtime_start = record.get('downtime_start', '')
            if hasattr(downtime_start, 'strftime'):
                downtime_start = downtime_start.strftime("%Y-%m-%d %H:%M:%S")
            
            # Downtime End
            downtime_end = record.get('downtime_end', '')
            if hasattr(downtime_end, 'strftime'):
                downtime_end = downtime_end.strftime("%Y-%m-%d %H:%M:%S")

            # Created At
            created_at = record.get('created_at', '')
            if hasattr(created_at, 'strftime'):
                created_at = created_at.strftime("%Y-%m-%d %H:%M:%S")

            row_data = [
                QTableWidgetItem(str(record.get('availability_id', ''))),
                QTableWidgetItem(str(record.get('line_id', ''))),
                QTableWidgetItem(str(record.get('equipment_id', ''))),
                QTableWidgetItem(str(downtime_start) if downtime_start else ''),
                QTableWidgetItem(str(downtime_end) if downtime_end else ''),
                QTableWidgetItem(str(record.get('cleaning_in_place', ''))),
                QTableWidgetItem(str(record.get('change_over', ''))),
                QTableWidgetItem(str(record.get('line_issue', ''))),
                QTableWidgetItem(str(record.get('planned_maintenance', ''))),
                QTableWidgetItem(str(record.get('others', ''))),
                QTableWidgetItem(str(record.get('operating_hours_production', '0'))),
                QTableWidgetItem(str(created_at))
            ]
            self.history_table.add_row(row_data)
        
        log.info(f"Loaded {len(records)} availability history records")
    
    def load_performance_history(self, records):
        """
        Load history records into the performance history table.
        
        Args:
            records: List of record dicts from the database
        """
        self.perf_history_table.setRowCount(0) # Clear before loading
        
        for record in records:
            # Batch Start
            batch_start = record.get('batch_start', '')
            if hasattr(batch_start, 'strftime'):
                batch_start = batch_start.strftime("%Y-%m-%d %H:%M:%S")
            
            # Batch End
            batch_end = record.get('batch_end', '')
            if hasattr(batch_end, 'strftime'):
                batch_end = batch_end.strftime("%Y-%m-%d %H:%M:%S")

            # Created At
            created_at = record.get('created_at', '')
            if hasattr(created_at, 'strftime'):
                created_at = created_at.strftime("%Y-%m-%d %H:%M:%S")

            row_data = [
                QTableWidgetItem(str(record.get('performance_id', ''))),
                QTableWidgetItem(str(record.get('line_id', ''))),
                QTableWidgetItem(str(record.get('equipment_id', ''))),
                QTableWidgetItem(str(batch_start)),
                QTableWidgetItem(str(batch_end)),
                QTableWidgetItem(str(record.get('machine_rated_speed', ''))),
                QTableWidgetItem(str(record.get('good_units_output', ''))),
                QTableWidgetItem(str(record.get('planned_production_time', ''))),
                QTableWidgetItem(str(created_at))
            ]
            self.perf_history_table.add_row(row_data)
        
        log.info(f"Loaded {len(records)} performance history records")
    
    def load_quality_history(self, records):
        """
        Load history records into the quality history table.
        
        Args:
            records: List of record dicts from the database
        """
        self.quality_history_table.setRowCount(0) # Clear before loading
        
        for record in records:
            # Batch Start
            batch_start = record.get('batch_start', '')
            if hasattr(batch_start, 'strftime'):
                batch_start = batch_start.strftime("%Y-%m-%d %H:%M:%S")
            
            # Batch End
            batch_end = record.get('batch_end', '')
            if hasattr(batch_end, 'strftime'):
                batch_end = batch_end.strftime("%Y-%m-%d %H:%M:%S")

            # Created At
            created_at = record.get('created_at', '')
            if hasattr(created_at, 'strftime'):
                created_at = created_at.strftime("%Y-%m-%d %H:%M:%S")

            row_data = [
                QTableWidgetItem(str(record.get('quality_id', ''))),
                QTableWidgetItem(str(record.get('line_id', ''))),
                QTableWidgetItem(str(record.get('equipment_id', ''))),
                QTableWidgetItem(str(batch_start)),
                QTableWidgetItem(str(batch_end)),
                QTableWidgetItem(str(record.get('good_units_output', ''))),
                QTableWidgetItem(str(record.get('total_units_processed', ''))),
                QTableWidgetItem(str(created_at))
            ]
            self.quality_history_table.add_row(row_data)
        
        log.info(f"Loaded {len(records)} quality history records")
    
    def reset_insert_count(self):
        """Reset the insert counters"""
        self.insert_count = 0
        self.insert_count_label.setText("Availability Records: 0")
        self.performance_insert_count = 0
        self.performance_insert_count_label.setText("Performance Records: 0")
        self.quality_insert_count = 0
        self.quality_insert_count_label.setText("Quality Records: 0")
        self.downtime_insert_count = 0
        self.downtime_insert_count_label.setText("Downtime Records: 0")
    
    # =====================
    # DOWNTIME TRACKING METHODS
    # =====================
    
    def update_downtime_state(self, state_info):
        """
        Update the current machine state display.
        
        Args:
            state_info: Dict with keys: current_state, state_description, state_start_time,
                       duration_minutes, is_downtime, is_production, last_batch_start, last_batch_end
        """
        state_code = state_info.get('current_state', 'Unknown')
        state_desc = state_info.get('state_description', 'Unknown')
        is_downtime = state_info.get('is_downtime', False)
        is_production = state_info.get('is_production', False)
        
        # Update state label with color coding
        if is_production:
            self.current_state_label.setText(f"Current State: {state_code} - {state_desc}")
            self.current_state_label.setStyleSheet(
                "font-weight: bold; font-size: 14px; padding: 10px; "
                "background-color: #E8F5E9; color: #2E7D32; border-radius: 5px;"
            )
        elif is_downtime:
            self.current_state_label.setText(f"Current State: {state_code} - {state_desc}")
            self.current_state_label.setStyleSheet(
                "font-weight: bold; font-size: 14px; padding: 10px; "
                "background-color: #FFEBEE; color: #C62828; border-radius: 5px;"
            )
        else:
            self.current_state_label.setText(f"Current State: {state_code} - {state_desc}")
            self.current_state_label.setStyleSheet(
                "font-weight: bold; font-size: 14px; padding: 10px; "
                "background-color: #FFF3E0; color: #EF6C00; border-radius: 5px;"
            )
        
        # Update duration
        duration = state_info.get('duration_minutes')
        if duration is not None:
            self.state_duration_label.setText(f"Duration: {duration:.1f} min")
        else:
            self.state_duration_label.setText("Duration: --")
        
        # Update batch times
        batch_start = state_info.get('last_batch_start')
        if batch_start:
            if hasattr(batch_start, 'strftime'):
                batch_start = batch_start.strftime("%Y-%m-%d %H:%M:%S")
            self.last_batch_start_label.setText(f"Last Batch Start: {batch_start}")
        
        batch_end = state_info.get('last_batch_end')
        if batch_end:
            if hasattr(batch_end, 'strftime'):
                batch_end = batch_end.strftime("%Y-%m-%d %H:%M:%S")
            self.last_batch_end_label.setText(f"Last Batch End: {batch_end}")
    
    def on_downtime_record_inserted(self, state_code, duration_minutes, availability_id):
        """
        Handle notification that a downtime record was inserted.
        
        Args:
            state_code: The state code that was logged
            duration_minutes: Duration in minutes
            availability_id: ID of the inserted record
        """
        self.downtime_insert_count += 1
        self.downtime_insert_count_label.setText(f"Downtime Records: {self.downtime_insert_count}")
        
        log.info(f"Downtime record inserted: state={state_code}, duration={duration_minutes:.2f}min, id={availability_id}")
    
    def load_downtime_history(self, records):
        """
        Load downtime history records into the downtime history table.
        
        Args:
            records: List of record dicts from the database
        """
        self.downtime_history_table.setRowCount(0) # Clear before loading

        # State code to name mapping
        state_names = {
            0: 'Undefined (Off)',
            1: 'Production',
            2: 'Start up',
            4: 'Run Down',
            8: 'Clean',
            16: 'Changeover',
            32: 'Maintenance',
            64: 'Break',
        }
        
        # State code to column mapping
        state_to_column = {
            2: 'others',
            4: 'others',
            8: 'cleaning_in_place',
            16: 'change_over',
            32: 'planned_maintenance',
            64: 'others',
        }
        
        for record in records:
            state_code = record.get('state_code', '')
            
            # Downtime Start
            downtime_start = record.get('downtime_start', '')
            if hasattr(downtime_start, 'strftime'):
                downtime_start = downtime_start.strftime("%Y-%m-%d %H:%M:%S")
            
            # Downtime End
            downtime_end = record.get('downtime_end', '')
            if hasattr(downtime_end, 'strftime'):
                downtime_end = downtime_end.strftime("%Y-%m-%d %H:%M:%S")
            
            # Duration
            duration = ''
            if state_code:
                column_name = state_to_column.get(state_code, '')
                if column_name:
                    duration = record.get(column_name, '')

            # Created At
            created_at = record.get('created_at', '')
            if hasattr(created_at, 'strftime'):
                created_at = created_at.strftime("%Y-%m-%d %H:%M:%S")

            row_data = [
                QTableWidgetItem(str(record.get('availability_id', ''))),
                QTableWidgetItem(str(record.get('line_id', ''))),
                QTableWidgetItem(str(record.get('equipment_id', ''))),
                QTableWidgetItem(str(state_code)),
                QTableWidgetItem(state_names.get(state_code, 'Unknown') if state_code else ''),
                QTableWidgetItem(str(downtime_start) if downtime_start else ''),
                QTableWidgetItem(str(downtime_end) if downtime_end else ''),
                QTableWidgetItem(str(duration) if duration else ''),
                QTableWidgetItem(state_to_column.get(state_code, '') if state_code else ''),
                QTableWidgetItem(str(created_at))
            ]
            self.downtime_history_table.add_row(row_data)
        
        log.info(f"Loaded {len(records)} downtime history records")
    
    def on_operating_hours_recorded(self, equipment_name, operating_minutes, availability_id):
        """
        Handle operating hours recorded event - show notification.
        
        Args:
            equipment_name: Name of equipment (FILLER, BLOW_MOULDER, LABELLER)
            operating_minutes: Duration in minutes
            availability_id: Database record ID
        """
        log.info(f"Operating hours recorded: {equipment_name}, {operating_minutes:.2f} min, id={availability_id}")
        
        # Update status to show the recording
        self.show_info(f"✅ {equipment_name} operated for {operating_minutes:.2f} minutes (ID: {availability_id})")
    
    def on_performance_operating_hours_recorded(self, equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id):
        """
        Handle performance operating hours recorded event - show notification.
        
        Args:
            equipment_name: Name of equipment (FILLER, BLOW_MOULDER, LABELLER)
            bottle_delta: Number of bottles produced
            machine_speed: Machine speed during period
            operating_minutes: Operating duration (0 during operation, actual on exit)
            performance_id: Database record ID
        """
        log.info(f"Performance operating hours recorded: {equipment_name}, {bottle_delta} bottles, {machine_speed} speed, {operating_minutes:.2f} min, id={performance_id}")
        
        # Show performance metric update
        record_type = "30-min interval" if operating_minutes == 0 else f"Final ({operating_minutes:.2f} min)"
        self.show_info(f"📊 {equipment_name} [{record_type}]: {bottle_delta} bottles @ {machine_speed} BPH (ID: {performance_id})")    
    def _refresh_dashboard_history(self):
        """Request dashboard history refresh"""
        import asyncio
        from oee_availability.dashboard_subarea13_db import get_dashboard_subarea13_history
        
        async def load_data():
            try:
                records = await get_dashboard_subarea13_history(limit=100)
                self.load_dashboard_history(records)
                self.show_info(f"✅ Dashboard history refreshed: {len(records)} records")
            except Exception as e:
                log.exception(f"Failed to refresh dashboard history: {e}")
                self.show_error(f"Dashboard refresh failed: {e}")
        
        asyncio.create_task(load_data())
    
    def load_dashboard_history(self, records):
        """
        Load dashboard history records into table.
        
        Args:
            records: List of dashboard record dicts from database
        """
        self.dashboard_history_table.clear_all_rows()
        
        for record in records:
            # Calculate duration in minutes
            if record.get('batch_start') and record.get('batch_end'):
                duration = (record['batch_end'] - record['batch_start']).total_seconds() / 60.0
                duration_str = f"{duration:.1f}"
            else:
                duration_str = "--"
            
            row_data = [
                str(record.get('id', '')),
                record.get('batch_start').strftime('%Y-%m-%d %H:%M:%S') if record.get('batch_start') else '',
                record.get('batch_end').strftime('%Y-%m-%d %H:%M:%S') if record.get('batch_end') else '',
                f"{record.get('theoretical_available_time', 0):.2f}" if record.get('theoretical_available_time') else "0.00",
                f"{record.get('actual_production', 0):.0f}" if record.get('actual_production') else "0",
                duration_str,
                record.get('created_at').strftime('%Y-%m-%d %H:%M:%S') if record.get('created_at') else ''
            ]
            
            self.dashboard_history_table.add_row(row_data)
        
        log.info(f"Loaded {len(records)} dashboard history records")