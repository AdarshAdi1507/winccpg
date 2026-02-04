"""Operating Hours Tracking Handler - 5-Minute Interval, Always Insert

Logic:
- Timer starts immediately when monitoring starts
- Every 5 minutes: ALWAYS insert availability records for ALL equipment
- If Filler is in state 128: Fill batch_start/batch_end, operating_hours_production = 5 minutes
- If Filler is in downtime state (8,16,32,64): Fill downtime_start/downtime_end, operating_hours_production = 0, fill appropriate downtime column
- Records are inserted regardless of Filler state to capture all time periods

State Mapping for Downtime:
- 8  = Clean → cleaning_in_place
- 16 = Changeover → change_over
- 32 = Maintenance → planned_maintenance
- 64 = Break → others
"""
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
import asyncio
from logger import get_logger

log = get_logger("OPERATING_HOURS")

# State codes
STATE_PRODUCTION = 1      # Production state (not logged)
STATE_CLEAN = 8           # Clean - log to cleaning_in_place
STATE_CHANGEOVER = 16     # Changeover - log to change_over
STATE_MAINTENANCE = 32    # Maintenance - log to planned_maintenance
STATE_BREAK = 64          # Break - log to others
STATE_OPERATING = 128     # Operating state

# Downtime states that should be tracked
DOWNTIME_STATES = {STATE_CLEAN, STATE_CHANGEOVER, STATE_MAINTENANCE, STATE_BREAK}

# State to column mapping for downtime
STATE_TO_COLUMN = {
    STATE_CLEAN: 'cleaning_in_place',
    STATE_CHANGEOVER: 'change_over',
    STATE_MAINTENANCE: 'planned_maintenance',
    STATE_BREAK: 'others'
}

# Tracking interval (5 minutes in seconds)
TRACKING_INTERVAL = 5 * 60  # 300 seconds

# Filler state tag (the ONLY tag we monitor)
FILLER_STATE_TAG = "MBPCL_KRONES_FL_WS_Cur_State_UDIntValue"

# ALL equipment to insert records for
ALL_EQUIPMENT = [
    {"equipment_id": 1, "line_id": 1, "name": "FILLER"},
    {"equipment_id": 2, "line_id": 1, "name": "BLOW_MOULDER"},
    {"equipment_id": 3, "line_id": 1, "name": "LABELLER"},
    {"equipment_id": 4, "line_id": 1, "name": "VARIOFLASH_H"},
    {"equipment_id": 5, "line_id": 1, "name": "PALLETIZER"}
]


class OperatingHoursHandler(QObject):
    """Handles operating hours tracking based on Filler state only"""
    
    # Signal: operating_minutes, records_inserted_count
    operating_hours_recorded = Signal(float, int)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    def __init__(self, db_config, table_name="f_krones_oee_availability_wincc"):
        super().__init__()
        self.db_config = db_config
        self.table_name = table_name
        
        # Track Filler state only
        self.filler_state = None
        self.last_tracking_time = None  # When we last inserted records
        self.tracking_task = None  # Periodic task
        self.monitoring_started = False
        
        log.info("Operating Hours Handler initialized (5-minute interval mode)")
        log.info(f"Monitoring: {FILLER_STATE_TAG} ONLY")
        log.info(f"Applies to {len(ALL_EQUIPMENT)} equipment")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL / 60} minutes")
    
    def get_monitored_tags(self):
        """Get list of tags to subscribe (only Filler state)"""
        return [FILLER_STATE_TAG]
    
    def start_monitoring(self):
        """Start the 5-minute tracking timer immediately"""
        if self.monitoring_started:
            return
        
        self.monitoring_started = True
        self.last_tracking_time = datetime.now()
        
        # Start periodic tracking task (every 5 minutes)
        self.tracking_task = asyncio.create_task(self._periodic_tracking_loop())
        log.info("[START] Availability monitoring started - 5-minute timer running")
    
    async def handle_state_change(self, tag_name, new_state, timestamp=None):
        """
        Handle Filler state change.
        
        Args:
            tag_name: Tag name (should be Filler state tag)
            new_state: New state code
            timestamp: Timestamp of change
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        # Start monitoring on first tag change
        if not self.monitoring_started:
            self.start_monitoring()
        
        # Only process Filler state tag
        if tag_name != FILLER_STATE_TAG:
            return
        
        # Convert state to int
        try:
            new_state = int(new_state)
        except (ValueError, TypeError):
            log.error(f"Invalid state value: {new_state}")
            return
        
        old_state = self.filler_state
        self.filler_state = new_state
        
        if old_state != new_state:
            log.debug(f"[STATE] Filler state updated: {old_state} → {new_state}")
    
    async def _periodic_tracking_loop(self):
        """Periodic loop to insert records every 5 minutes (always insert, regardless of Filler state)"""
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                current_time = datetime.now()
                
                # Determine record type based on Filler state
                current_state = self.filler_state
                log.info(f"[5-MIN] Inserting for ALL equipment (Filler state={current_state})")
                await self._insert_for_all_equipment(current_time, current_state)
                
                self.last_tracking_time = current_time
        
        except asyncio.CancelledError:
            log.debug("Tracking loop cancelled")
            raise
        except Exception as e:
            log.exception(f"Error in tracking loop: {e}")
    
    async def _insert_for_all_equipment(self, current_time, filler_state):
        """
        Insert operating hours records for ALL equipment.
        
        Args:
            current_time: Current timestamp
            filler_state: Current Filler state code
        """
        if self.last_tracking_time is None:
            log.warning("No last tracking time, skipping insert")
            return
        
        # Calculate time delta
        time_delta = (current_time - self.last_tracking_time).total_seconds()
        interval_minutes = round(time_delta / 60.0, 2)
        
        # Determine record type based on Filler state
        is_operating = (filler_state == STATE_OPERATING)
        is_downtime = (filler_state in DOWNTIME_STATES and filler_state != STATE_PRODUCTION)
        
        if is_operating:
            log.info(f"[INSERT] Operating (state={filler_state}) - Interval: {interval_minutes:.2f} min for {len(ALL_EQUIPMENT)} equipment")
        elif is_downtime:
            downtime_column = STATE_TO_COLUMN.get(filler_state, 'others')
            log.info(f"[INSERT] Downtime (state={filler_state}) - {downtime_column} - Interval: {interval_minutes:.2f} min for {len(ALL_EQUIPMENT)} equipment")
        else:
            # For any other state (0=undefined, 1=production, etc.), insert with batch times and 0 operating hours
            log.info(f"[INSERT] Non-operating state ({filler_state}) - Interval: {interval_minutes:.2f} min for {len(ALL_EQUIPMENT)} equipment")
        
        # Import here to avoid circular dependency
        from oee_availability.oee_db import insert_oee_availability_record
        
        success_count = 0
        
        # Insert record for each equipment
        for equipment in ALL_EQUIPMENT:
            try:
                # Build record based on state
                if is_operating:
                    # Operating: Use batch_start/batch_end, set operating_hours_production
                    record_data = {
                        'line_id': equipment['line_id'],
                        'equipment_id': equipment['equipment_id'],
                        'batch_start': self.last_tracking_time,
                        'batch_end': current_time,
                        'operating_hours_production': interval_minutes
                    }
                elif is_downtime:
                    # Downtime: Use downtime_start/downtime_end, set downtime column, operating_hours_production = 0
                    downtime_column = STATE_TO_COLUMN.get(filler_state, 'others')
                    record_data = {
                        'line_id': equipment['line_id'],
                        'equipment_id': equipment['equipment_id'],
                        'downtime_start': self.last_tracking_time,
                        'downtime_end': current_time,
                        'operating_hours_production': 0.0,
                        downtime_column: interval_minutes
                    }
                else:
                    # Other states: Use batch_start/batch_end, operating_hours_production = 0
                    record_data = {
                        'line_id': equipment['line_id'],
                        'equipment_id': equipment['equipment_id'],
                        'batch_start': self.last_tracking_time,
                        'batch_end': current_time,
                        'operating_hours_production': 0.0
                    }
                
                # Insert to database
                success, availability_id = await insert_oee_availability_record(
                    self.db_config,
                    self.table_name,
                    record_data
                )
                
                if success:
                    success_count += 1
                    log.debug(f"  [OK] {equipment['name']}: availability_id={availability_id}")
                else:
                    log.error(f"  [FAIL] {equipment['name']}: Insert failed")
            
            except Exception as e:
                log.exception(f"  [FAIL] {equipment['name']}: Exception - {e}")
        
        if success_count > 0:
            log.info(f"[SUCCESS] Inserted {success_count}/{len(ALL_EQUIPMENT)} availability records")
            self.operating_hours_recorded.emit(interval_minutes, success_count)
        else:
            error_msg = "Failed to insert any operating hours records"
            log.error(f"[ERROR] {error_msg}")
            self.error_occurred.emit(error_msg)
    
    def get_current_status(self):
        """Get current status"""
        return {
            "filler_state": self.filler_state,
            "is_operating": self.filler_state == STATE_OPERATING,
            "last_tracking_time": self.last_tracking_time,
            "monitoring_started": self.monitoring_started
        }


class OperatingHoursSubHandler(BaseSubHandler):
    """OPC UA subscription handler for operating hours tracking"""
    
    def __init__(self, handler, node_tag_map):
        """
        Initialize subscription handler.
        
        Args:
            handler: OperatingHoursHandler instance
            node_tag_map: Dict mapping node_id to tag_name
        """
        self.handler = handler
        self.node_tag_map = node_tag_map
        log.info(f"Operating Hours subscription handler initialized")
    
    async def datachange_notification(self, node, val, data):
        """Called when subscribed tag value changes"""
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id, "UNKNOWN")
            timestamp = data.monitored_item.Value.SourceTimestamp or datetime.now()
            
            log.debug(f"Filler state change: {tag_name} = {val}")
            
            # Forward to handler
            await self.handler.handle_state_change(tag_name, val, timestamp)
            
        except Exception as e:
            log.exception(f"Error in operating hours subscription callback: {e}")
