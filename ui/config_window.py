from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QLineEdit, QPushButton, QGroupBox, QFormLayout,
    QMessageBox, QSpinBox
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont
import asyncio
import psycopg2
from asyncua import Client
from qasync import asyncSlot


class ConfigWindow(QDialog):
    connection_successful = Signal(dict)  # Emits config when connection succeeds
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("OPC UA to PostgreSQL - Configuration")
        self.setModal(True)
        self.setMinimumWidth(600)
        self.setMinimumHeight(400)
        
        self.config_data = {}
        self.init_ui()
        self.load_default_config()
        
    def init_ui(self):
        layout = QVBoxLayout()
        
        # Title
        title = QLabel("Configuration")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # OPC UA Group
        opcua_group = QGroupBox("OPC UA Server")
        opcua_layout = QFormLayout()
        
        self.opcua_url_input = QLineEdit()
        self.opcua_url_input.setPlaceholderText("opc.tcp://10.5.0.146:4862")
        opcua_layout.addRow("OPC UA URL:", self.opcua_url_input)
        
        opcua_group.setLayout(opcua_layout)
        layout.addWidget(opcua_group)
        
        # PostgreSQL Group
        pg_group = QGroupBox("PostgreSQL Database")
        pg_layout = QFormLayout()
        
        self.pg_host_input = QLineEdit()
        self.pg_host_input.setPlaceholderText("localhost")
        pg_layout.addRow("Host:", self.pg_host_input)
        
        self.pg_port_input = QSpinBox()
        self.pg_port_input.setRange(1, 65535)
        self.pg_port_input.setValue(5432)
        pg_layout.addRow("Port:", self.pg_port_input)
        
        self.pg_user_input = QLineEdit()
        self.pg_user_input.setPlaceholderText("postgres")
        pg_layout.addRow("Username:", self.pg_user_input)
        
        self.pg_password_input = QLineEdit()
        self.pg_password_input.setEchoMode(QLineEdit.Password)
        self.pg_password_input.setPlaceholderText("password")
        pg_layout.addRow("Password:", self.pg_password_input)
        
        self.pg_database_input = QLineEdit()
        self.pg_database_input.setPlaceholderText("opcua_data")
        pg_layout.addRow("Database:", self.pg_database_input)
        
        self.pg_table_input = QLineEdit()
        self.pg_table_input.setPlaceholderText("opcua_live_data")
        pg_layout.addRow("Table:", self.pg_table_input)
        
        pg_group.setLayout(pg_layout)
        layout.addWidget(pg_group)
        
        # Status Label
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        
        # Buttons
        button_layout = QHBoxLayout()
        
        self.test_btn = QPushButton("Test Connection")
        self.test_btn.clicked.connect(self.test_connections)
        button_layout.addWidget(self.test_btn)
        
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setEnabled(False)
        self.connect_btn.clicked.connect(self.on_connect)
        button_layout.addWidget(self.connect_btn)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(self.cancel_btn)
        
        layout.addLayout(button_layout)
        
        self.setLayout(layout)
        
    def load_default_config(self):
        """Load default configuration from config.py"""
        try:
            import config
            self.opcua_url_input.setText(config.OPC_UA_URL)
            self.pg_host_input.setText(config.PG_HOST)
            self.pg_port_input.setValue(config.PG_PORT)
            self.pg_user_input.setText(config.PG_USER)
            self.pg_password_input.setText(config.PG_PASSWORD)
            self.pg_database_input.setText(config.PG_DATABASE)
            self.pg_table_input.setText(config.PG_TABLE)
        except Exception as e:
            self.status_label.setText(f"Warning: Could not load default config: {e}")
            self.status_label.setStyleSheet("color: orange;")
    
    def get_config(self):
        """Get current configuration from inputs"""
        return {
            'opcua_url': self.opcua_url_input.text().strip(),
            'pg_host': self.pg_host_input.text().strip(),
            'pg_port': self.pg_port_input.value(),
            'pg_user': self.pg_user_input.text().strip(),
            'pg_password': self.pg_password_input.text(),
            'pg_database': self.pg_database_input.text().strip(),
            'pg_table': self.pg_table_input.text().strip(),
        }
    
    @asyncSlot()
    async def test_connections(self):
        """Test both PostgreSQL and OPC UA connections"""
        self.status_label.setText("Testing connections...")
        self.status_label.setStyleSheet("color: blue;")
        self.test_btn.setEnabled(False)
        
        config = self.get_config()
        
        pg_success = False
        opcua_success = False
        messages = []
        
        # Test PostgreSQL
        try:
            conn = psycopg2.connect(
                host=config['pg_host'],
                port=config['pg_port'],
                user=config['pg_user'],
                password=config['pg_password'],
                database='postgres',  # Connect to default database
                connect_timeout=5
            )
            conn.close()
            pg_success = True
            messages.append("[OK] PostgreSQL: Connected successfully")
        except Exception as e:
            messages.append(f"[FAIL] PostgreSQL: {str(e)}")
        
        # Test OPC UA
        client = None
        try:
            client = Client(config['opcua_url'], timeout=10)
            # Set message size limits to avoid "request too large" error
            client.max_messagesize = 4194304  # 4MB
            client.max_chunkcount = 100
            await client.connect()
            opcua_success = True
            messages.append("[OK] OPC UA: Connected successfully")
        except Exception as e:
            messages.append(f"[FAIL] OPC UA: {str(e)}")
        finally:
            if client:
                try:
                    await client.disconnect()
                except:
                    pass
        
        # Update UI
        status_text = "\n".join(messages)
        self.status_label.setText(status_text)
        
        if pg_success and opcua_success:
            self.status_label.setStyleSheet("color: green;")
            self.connect_btn.setEnabled(True)
            self.config_data = config
        else:
            self.status_label.setStyleSheet("color: red;")
            self.connect_btn.setEnabled(False)
        
        self.test_btn.setEnabled(True)
    
    def on_connect(self):
        """Emit signal with config and close dialog"""
        # Emit the config data and close the dialog
        # The connection will be handled by the main controller
        self.connection_successful.emit(self.get_config())
        self.accept()
