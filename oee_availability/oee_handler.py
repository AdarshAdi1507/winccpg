"""
OEE Availability Handler - Dynamic tag-to-database mapping module

This module is responsible for:
1. Loading configuration from JSON
2. Subscribing to WinCC tags based on config
3. Mapping tag values to database columns
4. Inserting rows into the OEE availability table on tag value changes
"""
import json
import os
import sys
import asyncio
from decimal import Decimal
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.oee_db_async import (
    insert_oee_availability_record,
    create_oee_availability_table_if_not_exists,
)

log = get_logger("OEE_HANDLER")


def get_resource_path(relative_path):
    """Get the path to a resource, works for dev and PyInstaller bundle."""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.dirname(os.path.abspath(__file__))
        base_path = os.path.dirname(base_path)  # Go up one level
    return os.path.join(base_path, relative_path)


class OEEAvailabilityHandler(QObject):
    """
    Handles OEE availability tag monitoring and database inserts.
    
    This handler:
    - Loads configuration from JSON file
    - Tracks subscribed tags for each equipment
    - Maps tag values to database columns based on config
    - Inserts a new row whenever a subscribed tag value changes
    """
    
    # Signal: equipment_code, tag_name, value, availability_id
    record_inserted = Signal(str, str, object, int)
    
    # Signal: equipment_code, tag_name, error_message
    insert_failed = Signal(str, str, str)
    
    def __init__(self, db_config, config_file_path=None, oee_queue=None):
        """
        Initialize the OEE Availability Handler.
        
        Args:
            db_config: Database configuration dict with pg_host, pg_port, etc.
            config_file_path: Path to the JSON configuration file. 
                              If None, uses default path relative to this module.
            oee_queue: Queue for batch writing OEE records (optional)
        """
        super().__init__()
        self.db_config = db_config
        self.oee_queue = oee_queue  # Queue for batch writing
        
        # Load configuration
        if config_file_path is None:
            config_file_path = get_resource_path(os.path.join('oee_availability', 'oee_config.json'))
        
        self.oee_config = self._load_config(config_file_path)
        self.table_name = self.oee_config.get('table_name', 'f_krones_oee_availability_wincc')
        
        # Track tag values for each equipment
        self.tag_values = {}  # {equipment_code: {tag_name: value}}
        self.initialized_tags = {}  # {equipment_code: {tag_name: bool}}
        
        # Build reverse mapping: tag_name -> list of equipment_codes
        self.tag_to_equipment = self._build_tag_to_equipment_map()
        
        # Statistics
        self.insert_count = 0
        self.error_count = 0
        
        log.info(f"OEE Availability Handler initialized with config from: {config_file_path}")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tag to equipment mapping: {self.tag_to_equipment}")
    
    def _load_config(self, config_file_path):
        """Load configuration from JSON file."""
        try:
            with open(config_file_path, 'r') as f:
                config = json.load(f)
            log.info(f"Configuration loaded successfully from {config_file_path}")
            return config
        except Exception as e:
            log.exception(f"Failed to load configuration from {config_file_path}")
            raise
    
    def _build_tag_to_equipment_map(self):
        """
        Build a reverse mapping from tag names to equipment codes.
        Returns: {tag_name: [equipment_code1, equipment_code2, ...]}
        """
        tag_to_equipment = {}
        
        subscribed_tags = self.oee_config.get('subscribed_tags', {})
        equipment_master = self.oee_config.get('equipment_master', {})
        
        for equipment_code, tags in subscribed_tags.items():
            # Only include enabled equipment
            if equipment_master.get(equipment_code, {}).get('enabled', False):
                for tag_name in tags:
                    if tag_name not in tag_to_equipment:
                        tag_to_equipment[tag_name] = []
                    tag_to_equipment[tag_name].append(equipment_code)
        
        return tag_to_equipment
    
    def get_all_subscribed_tags(self):
        """
        Get list of all unique tag names that need to be subscribed.
        Only returns tags for enabled equipment.
        
        Returns:
            list: List of unique tag names
        """
        return list(self.tag_to_equipment.keys())
    
    def get_enabled_equipment(self):
        """
        Get list of enabled equipment codes.
        
        Returns:
            list: List of equipment codes that are enabled
        """
        equipment_master = self.oee_config.get('equipment_master', {})
        return [
            code for code, info in equipment_master.items()
            if info.get('enabled', False)
        ]
    
    async def initialize_tables(self):
        """
        Create the OEE availability table if it doesn't exist.
        Call this before starting subscriptions.
        """
        return await create_oee_availability_table_if_not_exists(self.db_config, self.table_name)
    
    async def handle_tag_data_change(self, node_id, tag_name, value, timestamp):
        """
        Handle a tag data change event.
        
        This method is called whenever a subscribed tag value changes.
        It maps the tag value to the appropriate database columns and inserts a new row.
        
        Args:
            node_id: OPC UA node ID
            tag_name: Browse name of the tag
            value: New value of the tag
            timestamp: Timestamp of the change
        """
        # Check if this tag is one we're monitoring
        if tag_name not in self.tag_to_equipment:
            log.debug(f"Tag {tag_name} not in OEE subscription list, ignoring")
            return
        
        # Process for each equipment that uses this tag
        for equipment_code in self.tag_to_equipment[tag_name]:
            await self._process_tag_change_for_equipment(equipment_code, tag_name, value, timestamp)
    
    async def _process_tag_change_for_equipment(self, equipment_code, tag_name, value, timestamp):
        """
        Process a tag change for a specific equipment.
        
        Args:
            equipment_code: Equipment code (e.g., "FILLER")
            tag_name: Name of the tag that changed
            value: New value
            timestamp: Timestamp of the change
        """
        log.info(f"Processing OEE tag change: {equipment_code} / {tag_name} = {value}")
        
        # Initialize tracking structures if needed
        if equipment_code not in self.tag_values:
            self.tag_values[equipment_code] = {}
            self.initialized_tags[equipment_code] = {}
        
        # Check if this is the first time we're seeing this tag
        if tag_name not in self.initialized_tags[equipment_code]:
            self.initialized_tags[equipment_code][tag_name] = True
            self.tag_values[equipment_code][tag_name] = value
            log.info(f"Initial value for {equipment_code}/{tag_name}: {value}")
            # Insert record for initial value
            await self._insert_record_for_equipment(equipment_code, tag_name, value, timestamp)
            return
        
        # Check if value has changed
        previous_value = self.tag_values[equipment_code].get(tag_name)
        if value != previous_value:
            log.info(f"[CHANGE] {equipment_code}/{tag_name} changed: {previous_value} -> {value}")
            self.tag_values[equipment_code][tag_name] = value
            await self._insert_record_for_equipment(equipment_code, tag_name, value, timestamp)
        else:
            log.debug(f"[SKIP] {equipment_code}/{tag_name} unchanged: {value}")
    
    async def _insert_record_for_equipment(self, equipment_code, tag_name, tag_value, timestamp):
        """
        Insert a new OEE availability record for the given equipment.
        
        This method builds the record based on the equipment's column mapping configuration.
        
        Args:
            equipment_code: Equipment code
            tag_name: Tag that triggered the insert
            tag_value: Value of the tag
            timestamp: Timestamp of the change
        """
        try:
            # Get equipment mapping configuration
            equipment_mappings = self.oee_config.get('equipment_mappings', {})
            if equipment_code not in equipment_mappings:
                log.error(f"No mapping configuration found for equipment: {equipment_code}")
                self.insert_failed.emit(equipment_code, tag_name, "No mapping configuration")
                return
            
            mapping = equipment_mappings[equipment_code]
            equipment_master = self.oee_config.get('equipment_master', {})
            equipment_info = equipment_master.get(equipment_code, {})
            
            # Build record data based on mapping
            record_data = {}
            
            # Current timestamp for batch_start and batch_end
            from datetime import datetime
            current_time = datetime.now()
            
            for column_name, column_config in mapping.items():
                column_type = column_config.get('type')
                
                if column_type == 'hardcoded':
                    # Use hardcoded value from config
                    record_data[column_name] = column_config.get('value')
                    
                elif column_type == 'from_config':
                    # Get value from equipment master config
                    source = column_config.get('source')
                    if source == 'equipment_master':
                        record_data[column_name] = equipment_info.get('equipment_id')
                    
                elif column_type == 'tag':
                    # Map from WinCC tag value
                    mapped_tag_name = column_config.get('tag_name')
                    data_type = column_config.get('data_type', 'numeric')
                    
                    # Get the value - either from current tag or from stored values
                    if mapped_tag_name == tag_name:
                        raw_value = tag_value
                    else:
                        # Get from stored values if available
                        raw_value = self.tag_values.get(equipment_code, {}).get(mapped_tag_name)
                    
                    # Convert value based on data type
                    record_data[column_name] = self._convert_value(raw_value, data_type)
                    
                elif column_type == 'null':
                    # Explicitly set to None
                    record_data[column_name] = None
                    
                elif column_type == 'current_timestamp':
                    # Use current timestamp
                    record_data[column_name] = current_time
                    
                elif column_type == 'timestamp':
                    # Use provided timestamp from the tag
                    record_data[column_name] = timestamp
            
            # Insert the record
            log.info(f"[INSERT] Inserting OEE availability record for {equipment_code}: {record_data}")
            
            # Check if we should use queue (batch writing) or direct insert
            if self.oee_queue:
                # Use batch writer via queue
                callback_info = {
                    'equipment_code': equipment_code,
                    'tag_name': tag_name,
                    'tag_value': tag_value,
                    'record_inserted_signal': self.record_inserted,
                    'insert_failed_signal': self.insert_failed
                }
                
                await self.oee_queue.put({
                    'type': 'availability',
                    'table_name': self.table_name,
                    'data': record_data,
                    'callback': callback_info
                })
                self.insert_count += 1
                log.info(f"[QUEUED] OEE availability record queued for {equipment_code}")
            else:
                # Direct insert (fallback for backward compatibility)
                success, availability_id = await insert_oee_availability_record(
                    self.db_config, 
                    self.table_name, 
                    record_data
                )
                
                if success:
                    self.insert_count += 1
                    log.info(f"[SUCCESS] OEE record inserted: {equipment_code}, availability_id={availability_id}")
                    self.record_inserted.emit(equipment_code, tag_name, tag_value, availability_id)
                else:
                    self.error_count += 1
                    log.error(f"[FAILED] Failed to insert OEE record for {equipment_code}")
                    self.insert_failed.emit(equipment_code, tag_name, "Database insert failed")
                
        except Exception as e:
            self.error_count += 1
            log.exception(f"Error inserting OEE record for {equipment_code}: {e}")
            self.insert_failed.emit(equipment_code, tag_name, str(e))
    
    def _convert_value(self, value, data_type):
        """
        Convert a tag value to the appropriate database type.
        
        Args:
            value: Raw value from tag
            data_type: Target data type ('numeric', 'bigint', 'timestamp', 'text')
            
        Returns:
            Converted value or None if conversion fails
        """
        if value is None:
            return None
            
        try:
            if data_type == 'numeric':
                # Convert to Decimal for numeric columns
                return Decimal(str(value))
            elif data_type == 'bigint':
                return int(value)
            elif data_type == 'text':
                return str(value)
            elif data_type == 'timestamp':
                return value  # Assume already a datetime
            else:
                # Default: return as-is
                return value
        except Exception as e:
            log.warning(f"Failed to convert value '{value}' to {data_type}: {e}")
            return None
    
    def get_statistics(self):
        """
        Get handler statistics.
        
        Returns:
            dict: Statistics including insert count, error count, etc.
        """
        return {
            'insert_count': self.insert_count,
            'error_count': self.error_count,
            'enabled_equipment': self.get_enabled_equipment(),
            'subscribed_tags': self.get_all_subscribed_tags(),
            'tag_values': dict(self.tag_values)
        }


class OEESubHandler(BaseSubHandler):
    """
    Custom OPC UA subscription handler for OEE availability monitoring.
    
    This handler receives data change notifications from OPC UA and forwards
    them to the OEEAvailabilityHandler for processing.
    """
    
    def __init__(self, oee_handler, node_tag_map):
        """
        Initialize the subscription handler.
        
        Args:
            oee_handler: OEEAvailabilityHandler instance
            node_tag_map: Dict mapping node_id to tag_name
        """
        self.oee_handler = oee_handler
        self.node_tag_map = node_tag_map
        log.info(f"OEE subscription handler initialized with {len(node_tag_map)} tags")
    
    def datachange_notification(self, node, val, data):
        """
        Called by OPC UA client when a subscribed tag value changes.
        
        Args:
            node: OPC UA node
            val: New value
            data: Additional data including timestamps
        """
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id, "UNKNOWN")
            timestamp = data.monitored_item.Value.SourceTimestamp
            
            log.debug(f"OEE data change: {tag_name} = {val}")
            
            # Forward to OEE handler
            asyncio.create_task(self.oee_handler.handle_tag_data_change(node_id, tag_name, val, timestamp))
            
        except Exception as e:
            log.exception(f"Error in OEE subscription callback: {e}")
