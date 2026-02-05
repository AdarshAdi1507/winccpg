"""
Equipment Status Handler - 1-Minute Interval Tracking

Logic:
- Monitor status codes from all 5 equipment every minute
- Track status codes from OPC UA tags
- Every 1 minute: Insert status records for ALL 5 equipment
- Timer starts immediately when monitoring starts
- Determine if equipment is "Operating" or "Stopped" based on status code

Equipment: Filler, Blow Moulder, Labeller, VarioFlash-H, Palletizer
"""
import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.equipment_status_db import (
    create_equipment_status_table,
    insert_equipment_status_batch
)

log = get_logger("EQUIP_STATUS_HANDLER")

# Default tracking interval (1 minute in seconds)
DEFAULT_TRACKING_INTERVAL = 60  # 60 seconds


class EquipmentStatusHandler(QObject):
    """
    Handles equipment status tracking with 1-minute intervals.
    
    Logic:
    - Monitor status codes from all 5 equipment
    - Every 1 minute: Insert status records for ALL equipment
    - Timer starts immediately when monitoring starts
    - Determine Operating vs Stopped based on status code
    """
    
    # Signal: count, start_time, end_time
    batch_inserted = Signal(int, object, object)
    
    # Signal: error_message
    insert_failed = Signal(str)
    
    def __init__(self, db_config, config_file_path=None):
        super().__init__()
        self.db_config = db_config
        
        # Load configuration
        self.config = self._load_config(config_file_path)
        self.table_name = self.config.get("table_name", "f_krones_production_progress_equipment_status")
        self.tracking_interval = self.config.get("tracking_interval", DEFAULT_TRACKING_INTERVAL)
        self.line_id = self.config.get("line_id", 1)
        
        # Equipment configuration
        self.equipment_master = self.config.get("equipment_master", {})
        self.status_code_mapping = self.config.get("status_code_mapping", {})
        
        # Tracking variables
        self.tracking_task = None
        self.last_tracking_time = None
        self.monitoring_started = False
        self.table_created = False
        
        # Track current status code for each equipment
        # {equipment_name: status_code}
        self.equipment_status = {}
        
        # Tag to equipment mapping for quick lookup
        # {tag_name: equipment_name}
        self.tag_to_equipment = {}
        
        # Initialize equipment data structures
        for eq_name, eq_config in self.equipment_master.items():
            if eq_config.get("enabled", True):
                self.equipment_status[eq_name] = None
                status_tag = eq_config.get("status_tag")
                if status_tag:
                    self.tag_to_equipment[status_tag] = eq_name
        
        log.info(f"EquipmentStatusHandler initialized: {len(self.equipment_status)} equipment enabled")
        log.info(f"Tracking interval: {self.tracking_interval} seconds")
    
    def _load_config(self, config_file_path):
        """Load configuration from JSON file"""
        if config_file_path is None:
            # Use default path
            config_file_path = Path(__file__).parent / "equipment_status_config.json"
        else:
            config_file_path = Path(config_file_path)
        
        try:
            with open(config_file_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                log.info(f"Configuration loaded from {config_file_path}")
                return config
        except Exception as e:
            log.error(f"Failed to load config from {config_file_path}: {e}")
            # Return default config
            return {
                "table_name": "f_krones_production_progress_equipment_status",
                "tracking_interval": DEFAULT_TRACKING_INTERVAL,
                "line_id": 1,
                "equipment_master": {},
                "status_code_mapping": {}
            }
    
    def get_status_category(self, status_code):
        """
        Determine if status code represents Operating or Stopped.
        
        Args:
            status_code: Integer status code
            
        Returns:
            str: "Operating" or "Stopped"
        """
        status_str = str(status_code)
        status_info = self.status_code_mapping.get(status_str, {})
        category = status_info.get("category", "Stopped")
        return category
    
    def get_status_name(self, status_code):
        """
        Get the human-readable status name for a status code.
        
        Args:
            status_code: Integer status code
            
        Returns:
            str: Status name (e.g., "Operating", "Stopped", "Starting")
        """
        status_str = str(status_code)
        status_info = self.status_code_mapping.get(status_str, {})
        return status_info.get("name", f"Unknown_{status_code}")
    
    def get_all_monitored_tags(self):
        """Get list of all tags that need to be monitored"""
        tags = []
        for eq_name, eq_config in self.equipment_master.items():
            if eq_config.get("enabled", True):
                status_tag = eq_config.get("status_tag")
                if status_tag:
                    tags.append(status_tag)
        return tags
    
    def get_enabled_equipment(self):
        """Get list of enabled equipment names"""
        return [
            eq_name for eq_name, eq_config in self.equipment_master.items()
            if eq_config.get("enabled", True)
        ]
    
    def update_tag_value(self, tag_name, value):
        """
        Update tag value when received from OPC UA subscription.
        
        Args:
            tag_name: OPC UA tag name
            value: New value (status code as integer)
        """
        equipment_name = self.tag_to_equipment.get(tag_name)
        
        if equipment_name is None:
            log.debug(f"[EQUIPMENT_STATUS] Tag {tag_name} not mapped to any equipment")
            return
        
        # Update status code
        old_value = self.equipment_status.get(equipment_name)
        self.equipment_status[equipment_name] = value
        
        if old_value != value:
            log.info(f"[EQUIPMENT_STATUS] {equipment_name} status changed: {old_value} → {value} ({self.get_status_name(value)})")
        else:
            log.debug(f"[EQUIPMENT_STATUS] {equipment_name} status updated: {value} ({self.get_status_name(value)})")
    
    async def ensure_table_exists(self):
        """Ensure the database table exists"""
        if not self.table_created:
            success = await create_equipment_status_table(self.table_name)
            if success:
                self.table_created = True
                log.info(f"Table {self.table_name} is ready")
            else:
                log.error(f"Failed to create table {self.table_name}")
                return False
        return True
    
    async def start_monitoring(self):
        """Start the periodic tracking task"""
        if self.monitoring_started:
            log.warning("Monitoring already started")
            return
        
        # Ensure table exists
        if not await self.ensure_table_exists():
            log.error("Cannot start monitoring: table creation failed")
            return
        
        self.monitoring_started = True
        self.last_tracking_time = datetime.now()
        
        log.info(f"[EQUIPMENT_STATUS] Starting monitoring (interval: {self.tracking_interval}s)")
        log.info(f"[EQUIPMENT_STATUS] Monitoring {len(self.equipment_status)} equipment: {list(self.equipment_status.keys())}")
        
        # Start the periodic tracking task
        self.tracking_task = asyncio.create_task(self._periodic_tracking())
    
    async def stop_monitoring(self):
        """Stop the periodic tracking task"""
        if not self.monitoring_started:
            return
        
        self.monitoring_started = False
        
        if self.tracking_task:
            self.tracking_task.cancel()
            try:
                await self.tracking_task
            except asyncio.CancelledError:
                pass
            self.tracking_task = None
        
        log.info("Equipment status monitoring stopped")
    
    async def _periodic_tracking(self):
        """
        Periodic task that runs every tracking_interval seconds.
        Inserts equipment status records for all equipment.
        Inserts IMMEDIATELY on start, then every interval.
        """
        try:
            # Insert immediately on start (don't wait first time)
            log.info(f"[EQUIPMENT_STATUS] Starting immediate first insert...")
            await self._insert_status_records()
            
            # Then continue with periodic inserts
            while self.monitoring_started:
                # Wait for the tracking interval
                await asyncio.sleep(self.tracking_interval)
                
                # Insert records for all equipment
                await self._insert_status_records()
                
        except asyncio.CancelledError:
            log.info("[EQUIPMENT_STATUS] Periodic tracking task cancelled")
            raise
        except Exception as e:
            log.exception(f"[EQUIPMENT_STATUS] Error in periodic tracking: {e}")
    
    async def _insert_status_records(self):
        """
        Insert status records for all equipment.
        Called every tracking_interval seconds.
        """
        try:
            current_time = datetime.now()
            start_time = self.last_tracking_time
            end_time = current_time
            
            log.info(f"[EQUIPMENT_STATUS] Preparing to insert records for period [{start_time.strftime('%H:%M:%S')} - {end_time.strftime('%H:%M:%S')}]")
            
            # Build records for all enabled equipment
            records = []
            skipped_equipment = []
            
            for eq_name, eq_config in self.equipment_master.items():
                if not eq_config.get("enabled", True):
                    continue
                
                equipment_id = eq_config.get("equipment_id")
                equipment_name = eq_config.get("equipment_name")
                status_code = self.equipment_status.get(eq_name)
                
                # Skip if we don't have a status code yet
                if status_code is None:
                    log.warning(f"[EQUIPMENT_STATUS] No status code available for {eq_name}, skipping")
                    skipped_equipment.append(eq_name)
                    continue
                
                # Determine status category (Operating or Stopped)
                status_category = self.get_status_category(status_code)
                
                # Build record
                record = {
                    'equipment_id': equipment_id,
                    'equipment_name': equipment_name,
                    'line_id': self.line_id,
                    'start_time': start_time,
                    'end_time': end_time,
                    'status_name': status_category,
                    'status_code': status_code
                }
                
                records.append(record)
                log.debug(f"[EQUIPMENT_STATUS] Record prepared: {equipment_name} = {status_code} ({status_category})")
            
            # Log summary
            if skipped_equipment:
                log.warning(f"[EQUIPMENT_STATUS] Skipped equipment (no data): {skipped_equipment}")
            
            # Insert all records in a batch
            if records:
                log.info(f"[EQUIPMENT_STATUS] Attempting to insert {len(records)} records into {self.table_name}")
                success, count = await insert_equipment_status_batch(self.table_name, records)
                
                if success:
                    log.info(f"[EQUIPMENT_STATUS] ✓ Successfully inserted {count} records "
                            f"[{start_time.strftime('%H:%M:%S')} - {end_time.strftime('%H:%M:%S')}]")
                    self.batch_inserted.emit(count, start_time, end_time)
                else:
                    error_msg = f"Failed to insert equipment status records"
                    log.error(f"[EQUIPMENT_STATUS] ✗ {error_msg}")
                    self.insert_failed.emit(error_msg)
            else:
                log.warning(f"[EQUIPMENT_STATUS] ⚠ No records to insert - all equipment missing status codes")
                log.warning(f"[EQUIPMENT_STATUS] Current status: {self.equipment_status}")
            
            # Update tracking time for next interval
            self.last_tracking_time = current_time
            
        except Exception as e:
            error_msg = f"Error inserting equipment status records: {e}"
            log.exception(f"[EQUIPMENT_STATUS] ✗ {error_msg}")
            self.insert_failed.emit(error_msg)


class EquipmentStatusSubHandler(BaseSubHandler):
    """
    OPC UA Subscription Handler for Equipment Status.
    Forwards tag updates to the EquipmentStatusHandler.
    """
    
    def __init__(self, status_handler, node_tag_map):
        """
        Args:
            status_handler: EquipmentStatusHandler instance
            node_tag_map: Dict mapping node objects to tag names
        """
        super().__init__()
        self.status_handler = status_handler
        self.node_tag_map = node_tag_map
        log.info(f"[EQUIPMENT_STATUS_SUB] Initialized with {len(node_tag_map)} nodes")
        log.info(f"[EQUIPMENT_STATUS_SUB] Monitoring tags: {list(node_tag_map.values())}")
    
    def datachange_notification(self, node, val, data):
        """
        Called when a subscribed value changes.
        
        Args:
            node: OPC UA Node object
            val: New value
            data: Additional metadata
        """
        try:
            tag_name = self.node_tag_map.get(node)
            if tag_name is None:
                log.debug(f"[EQUIPMENT_STATUS_SUB] Node not in tag map")
                return
            
            log.debug(f"[EQUIPMENT_STATUS_SUB] Data change: {tag_name} = {val}")
            
            # Forward to handler
            self.status_handler.update_tag_value(tag_name, val)
            
        except Exception as e:
            log.exception(f"[EQUIPMENT_STATUS_SUB] Error in datachange_notification: {e}")
