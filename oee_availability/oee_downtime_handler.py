"""
OEE Downtime Handler - State-based downtime tracking module

This module is responsible for:
1. Subscribing to the Filler machine's Current Program State tag (MBPCL_KRONES_FL_WS_Cur_State_UDIntValue)
2. Tracking state transitions and calculating downtime durations
3. Logging downtime records to the f_krones_oee_availability table

State Code Mapping:
- 0  = Undefined (Machine Off) - NOT logged as downtime
- 1  = Production - NOT logged, used for batch_start/batch_end calculation only
- 2  = Start up - Log to 'others' column
- 4  = Run Down - Log to 'others' column  
- 8  = Clean - Log to 'cleaning_in_place' column
- 16 = Changeover - Log to 'change_over' column
- 32 = Maintenance - Log to 'planned_maintenance' column
- 64 = Break - Log to 'others' column
"""
import json
import os
from datetime import datetime
from decimal import Decimal
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.oee_downtime_db import insert_downtime_record, create_downtime_columns_if_not_exist

log = get_logger("OEE_DOWNTIME_HANDLER")


# State code constants
STATE_UNDEFINED = 0       # Machine Off - not logged
STATE_PRODUCTION = 1      # Production - not logged (used for batch times)
STATE_STARTUP = 2         # Start up - log to 'others'
STATE_RUNDOWN = 4         # Run Down - log to 'others'
STATE_CLEAN = 8           # Clean - log to 'cleaning_in_place'
STATE_CHANGEOVER = 16     # Changeover - log to 'change_over'
STATE_MAINTENANCE = 32    # Maintenance - log to 'planned_maintenance'
STATE_BREAK = 64          # Break - log to 'others'

# Downtime state codes (states that should be logged)
DOWNTIME_STATES = {STATE_STARTUP, STATE_RUNDOWN, STATE_CLEAN, STATE_CHANGEOVER, STATE_MAINTENANCE, STATE_BREAK}

# State code to column mapping
STATE_TO_COLUMN = {
    STATE_STARTUP: 'others',
    STATE_RUNDOWN: 'others',
    STATE_CLEAN: 'cleaning_in_place',
    STATE_CHANGEOVER: 'change_over',
    STATE_MAINTENANCE: 'planned_maintenance',
    STATE_BREAK: 'others',
}

# State code to description mapping (for logging/display)
STATE_DESCRIPTIONS = {
    STATE_UNDEFINED: 'Undefined (Off)',
    STATE_PRODUCTION: 'Production',
    STATE_STARTUP: 'Start up',
    STATE_RUNDOWN: 'Run Down',
    STATE_CLEAN: 'Clean',
    STATE_CHANGEOVER: 'Changeover',
    STATE_MAINTENANCE: 'Maintenance',
    STATE_BREAK: 'Break',
}


class OEEDowntimeHandler(QObject):
    """
    Handles OEE downtime tracking based on Filler machine state transitions.
    
    This handler:
    - Monitors the MBPCL_KRONES_FL_WS_Cur_State_UDIntValue tag
    - Tracks state transitions and calculates duration in each state
    - Logs downtime records when exiting a downtime state (2, 4, 8, 16, 32, 64)
    - Tracks batch_start (when entering state 1) and batch_end (when leaving state 1)
    """
    
    # Signal: state_code, duration_minutes, availability_id
    downtime_recorded = Signal(int, float, int)
    
    # Signal: old_state, new_state
    state_changed = Signal(int, int)
    
    # Signal: batch_start_time (when production starts)
    production_started = Signal(object)
    
    # Signal: batch_end_time (when production ends)  
    production_ended = Signal(object)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    # The tag we monitor
    MONITORED_TAG = "MBPCL_KRONES_FL_WS_Cur_Prog_UDIntValue"
    
    def __init__(self, db_config, table_name="f_krones_oee_availability", oee_queue=None):
        """
        Initialize the OEE Downtime Handler.
        
        Args:
            db_config: Database configuration dict with pg_host, pg_port, etc.
            table_name: Target table name for downtime records
            oee_queue: Queue for batch writing OEE records (optional)
        """
        super().__init__()
        self.db_config = db_config
        self.table_name = table_name
        self.oee_queue = oee_queue  # Queue for batch writing
        
        # Hardcoded IDs as per requirement
        self.line_id = 1
        self.equipment_id = 1
        
        # State tracking
        self.current_state = None  # Current state code
        self.state_start_time = None  # When the current state started
        
        # Batch tracking (for production state)
        self.last_batch_start = None  # Last time production started (entered state 1)
        self.last_batch_end = None    # Last time production ended (left state 1)
        
        # Statistics
        self.total_downtime_records = 0
        self.state_change_count = 0
        
        log.info(f"OEE Downtime Handler initialized")
        log.info(f"Monitoring tag: {self.MONITORED_TAG}")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Line ID: {self.line_id}, Equipment ID: {self.equipment_id}")
    
    def initialize_tables(self):
        """
        Ensure the required columns exist in the table.
        Call this before starting subscriptions.
        """
        return create_downtime_columns_if_not_exist(self.db_config, self.table_name)
    
    def get_monitored_tag(self):
        """
        Get the tag name that needs to be subscribed.
        
        Returns:
            str: The tag name to monitor
        """
        return self.MONITORED_TAG
    
    async def handle_state_change(self, new_state, timestamp=None):
        """
        Handle a state change event from the monitored tag.
        
        This is the main entry point called when the tag value changes.
        
        Args:
            new_state: New state code (integer)
            timestamp: Timestamp of the change (datetime). If None, uses current time.
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        # Handle None values gracefully - this can happen during subscription initialization
        if new_state is None:
            log.debug("Received None state value (subscription initializing), ignoring")
            return
        
        # Convert to int if needed
        try:
            new_state = int(new_state)
        except (ValueError, TypeError):
            log.error(f"Invalid state value: {new_state}, cannot convert to int")
            self.error_occurred.emit(f"Invalid state value: {new_state}")
            return
        
        old_state = self.current_state
        
        # First time initialization
        if old_state is None:
            log.info(f"[INIT] Initial state: {new_state} ({STATE_DESCRIPTIONS.get(new_state, 'Unknown')})")
            self.current_state = new_state
            self.state_start_time = timestamp
            
            # If starting in production, record batch_start
            if new_state == STATE_PRODUCTION:
                self.last_batch_start = timestamp
                self.production_started.emit(timestamp)
                log.info(f"[BATCH] Production started at {timestamp}")
            
            return
        
        # No change
        if new_state == old_state:
            log.debug(f"State unchanged: {new_state}")
            return
        
        # State has changed
        self.state_change_count += 1
        log.info(f"[STATE CHANGE #{self.state_change_count}] {old_state} ({STATE_DESCRIPTIONS.get(old_state, 'Unknown')}) -> {new_state} ({STATE_DESCRIPTIONS.get(new_state, 'Unknown')})")
        
        # Calculate duration in the previous state
        duration_seconds = (timestamp - self.state_start_time).total_seconds()
        duration_minutes = duration_seconds / 60.0
        
        log.info(f"Duration in state {old_state}: {duration_minutes:.2f} minutes ({duration_seconds:.0f} seconds)")
        
        # If leaving a downtime state, log the downtime
        if old_state in DOWNTIME_STATES:
            await self._log_downtime(old_state, self.state_start_time, timestamp, duration_minutes)
        
        # Handle production state transitions
        if old_state == STATE_PRODUCTION:
            # Leaving production - record batch_end
            self.last_batch_end = timestamp
            self.production_ended.emit(timestamp)
            log.info(f"[BATCH] Production ended at {timestamp}")
        
        if new_state == STATE_PRODUCTION:
            # Entering production - record batch_start
            self.last_batch_start = timestamp
            self.production_started.emit(timestamp)
            log.info(f"[BATCH] Production started at {timestamp}")
        
        # Update current state
        self.current_state = new_state
        self.state_start_time = timestamp
        
        # Emit state changed signal
        self.state_changed.emit(old_state, new_state)
    
    async def _log_downtime(self, state_code, start_time, end_time, duration_minutes):
        """
        Log a downtime record to the database.
        
        Args:
            state_code: The downtime state code (2, 4, 8, 16, 32, or 64)
            start_time: When the downtime started
            end_time: When the downtime ended
            duration_minutes: Duration in minutes
        """
        log.info(f"[LOG DOWNTIME] State: {state_code} ({STATE_DESCRIPTIONS.get(state_code, 'Unknown')}), "
                 f"Duration: {duration_minutes:.2f} min, Start: {start_time}, End: {end_time}")
        
        # Determine which column to use
        column_name = STATE_TO_COLUMN.get(state_code)
        if column_name is None:
            log.error(f"No column mapping for state code: {state_code}")
            self.error_occurred.emit(f"No column mapping for state: {state_code}")
            return
        
        # Build the record
        record_data = {
            'line_id': self.line_id,
            'equipment_id': self.equipment_id,
            'batch_start': self.last_batch_start,  # NULL if no production yet
            'batch_end': self.last_batch_end,      # NULL if no production yet
            'planned_production_time': 0,
            'not_scheduled': 0,
            'cleaning_in_place': 0,
            'external_cleaning': 0,
            'change_over': 0,
            'line_issue': 0,
            'external_cause': 0,
            'planned_maintenance': 0,
            'randd_trials': 0,
            'others': 0,
            # New columns
            'downtime_start': start_time,
            'downtime_end': end_time,
            'state_code': state_code,
        }
        
        # Set the duration in the appropriate column
        record_data[column_name] = Decimal(str(round(duration_minutes, 2)))
        
        log.info(f"Inserting downtime record: {column_name}={duration_minutes:.2f} min")
        
        # Check if we should use queue (batch writing) or direct insert
        if self.oee_queue:
            # Use batch writer via queue
            callback_info = {
                'state_code': state_code,
                'duration_minutes': duration_minutes,
                'downtime_recorded_signal': self.downtime_recorded,
                'error_occurred_signal': self.error_occurred
            }
            
            await self.oee_queue.put({
                'type': 'downtime',
                'table_name': self.table_name,
                'data': record_data,
                'callback': callback_info
            })
            self.total_downtime_records += 1
            log.info(f"[QUEUED] Downtime record queued for state {state_code}")
        else:
            # Direct insert (fallback for backward compatibility)
            success, availability_id = await insert_downtime_record(
                self.db_config,
                self.table_name,
                record_data
            )
            
            if success:
                self.total_downtime_records += 1
                log.info(f"[SUCCESS] Downtime record inserted: availability_id={availability_id}")
                self.downtime_recorded.emit(state_code, duration_minutes, availability_id)
            else:
                log.error(f"[FAILED] Failed to insert downtime record for state {state_code}")
                self.error_occurred.emit(f"Failed to insert downtime for state {state_code}")
    
    def get_current_state_info(self):
        """
        Get information about the current state.
        
        Returns:
            dict: Current state information
        """
        duration = None
        if self.state_start_time:
            duration = (datetime.now() - self.state_start_time).total_seconds() / 60.0
        
        return {
            'current_state': self.current_state,
            'state_description': STATE_DESCRIPTIONS.get(self.current_state, 'Unknown'),
            'state_start_time': self.state_start_time,
            'duration_minutes': duration,
            'is_downtime': self.current_state in DOWNTIME_STATES,
            'is_production': self.current_state == STATE_PRODUCTION,
            'last_batch_start': self.last_batch_start,
            'last_batch_end': self.last_batch_end,
        }
    
    def get_statistics(self):
        """
        Get handler statistics.
        
        Returns:
            dict: Statistics
        """
        return {
            'total_downtime_records': self.total_downtime_records,
            'state_change_count': self.state_change_count,
            'current_state': self.current_state,
            'state_description': STATE_DESCRIPTIONS.get(self.current_state, 'Unknown'),
            'monitored_tag': self.MONITORED_TAG,
            'line_id': self.line_id,
            'equipment_id': self.equipment_id,
        }


class OEEDowntimeSubHandler(BaseSubHandler):
    """
    Custom OPC UA subscription handler for OEE downtime monitoring.
    
    This handler receives data change notifications from OPC UA and forwards
    them to the OEEDowntimeHandler for processing.
    """
    
    def __init__(self, downtime_handler, node_tag_map):
        """
        Initialize the subscription handler.
        
        Args:
            downtime_handler: OEEDowntimeHandler instance
            node_tag_map: Dict mapping node_id to tag_name
        """
        self.downtime_handler = downtime_handler
        self.node_tag_map = node_tag_map
        self.target_tag = downtime_handler.get_monitored_tag()
        log.info(f"OEE Downtime subscription handler initialized")
        log.info(f"Monitoring for tag: {self.target_tag}")
    
    async def datachange_notification(self, node, val, data):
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
            
            log.debug(f"Data change notification: {tag_name} = {val}")
            
            # Only process if this is the tag we're monitoring
            if tag_name == self.target_tag:
                log.info(f"[TAG UPDATE] {tag_name} = {val}")
                await self.downtime_handler.handle_state_change(val, timestamp)
            else:
                log.debug(f"Ignoring tag {tag_name} (not our target)")
                
        except Exception as e:
            log.exception(f"Error in downtime subscription callback: {e}")
