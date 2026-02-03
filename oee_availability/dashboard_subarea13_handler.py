"""
Dashboard Subarea 13 Handler - Filler Hourly Production Tracking

Tracks Filler machine production every 1 hour during Operating state (128):
- Monitors: OperatingHoursProduction (hours), Total Bottles (count), State
- Inserts: Every 1 hour while Operating + final record on exit
- Table: f_krones_dashboard1_subarea13
"""
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
import asyncio
from logger import get_logger

log = get_logger("DASHBOARD_SUBAREA13")

# State code for Operating
STATE_OPERATING = 128

# Tracking interval: 1 hour in seconds
TRACKING_INTERVAL = 60 * 60  # 3600 seconds

# Equipment: Filler only
EQUIPMENT_CONFIG = {
    "line_id": 1,
    "equipment_id": 1,
    "name": "FILLER",
    "state_tag": "MBPCL_KRONES_FL_WS_Cur_State_UDIntValue",
    "operating_hours_tag": "MBPCL_KRONES_FL_OperatingHoursProduction",
    "bottle_tag": "MBPCL_KRONES_FL_WS_Tot_Bottles"
}


class DashboardSubarea13Handler(QObject):
    """Handles Filler hourly production tracking for Dashboard Subarea 13"""
    
    # Signal: bottle_delta, operating_hours, record_id
    record_inserted = Signal(float, float, int)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    def __init__(self):
        super().__init__()
        
        # Track current data
        self.tracking_data = {
            "current_state": None,
            "operating_start": None,
            "last_tracking_time": None,
            "baseline_bottle_count": None,
            "baseline_operating_hours": None,
            "last_bottle_count": None,
            "last_operating_hours": None,
            "tracking_task": None,
            "initialized": False
        }
        
        log.info("Dashboard Subarea13 Handler initialized")
        log.info(f"Monitoring: {EQUIPMENT_CONFIG['name']}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL / 60} minutes")
    
    def get_monitored_tags(self):
        """Get all tags to monitor"""
        return [
            EQUIPMENT_CONFIG["state_tag"],
            EQUIPMENT_CONFIG["operating_hours_tag"],
            EQUIPMENT_CONFIG["bottle_tag"]
        ]
    
    def get_tag_type(self, tag_name):
        """Determine tag type"""
        if tag_name == EQUIPMENT_CONFIG["state_tag"]:
            return "state"
        elif tag_name == EQUIPMENT_CONFIG["operating_hours_tag"]:
            return "operating_hours"
        elif tag_name == EQUIPMENT_CONFIG["bottle_tag"]:
            return "bottle"
        return None
    
    async def handle_tag_change(self, tag_name, value, timestamp=None):
        """Handle tag value change"""
        if timestamp is None:
            timestamp = datetime.now()
        
        tag_type = self.get_tag_type(tag_name)
        if tag_type is None:
            return
        
        if tag_type == "state":
            await self._handle_state_change(value, timestamp)
        elif tag_type == "operating_hours":
            self._handle_operating_hours_change(value)
        elif tag_type == "bottle":
            self._handle_bottle_change(value)
    
    async def _handle_state_change(self, new_state, timestamp):
        """Handle state change"""
        try:
            new_state = int(new_state)
        except (ValueError, TypeError):
            log.error(f"Invalid state value: {new_state}")
            return
        
        data = self.tracking_data
        old_state = data["current_state"]
        
        # First time initialization
        if not data["initialized"]:
            log.info(f"[INIT] Initial state: {new_state}")
            data["current_state"] = new_state
            data["initialized"] = True
            
            # If starting in Operating state
            if new_state == STATE_OPERATING:
                data["operating_start"] = timestamp
                data["last_tracking_time"] = timestamp
                data["baseline_bottle_count"] = data["last_bottle_count"]
                data["baseline_operating_hours"] = data["last_operating_hours"]
                # Start 1-hour tracking task
                data["tracking_task"] = asyncio.create_task(self._periodic_tracking())
                log.info(f"[START] Filler entered Operating, started 1-hour tracking")
            
            return
        
        # No change
        if new_state == old_state:
            return
        
        # State changed
        log.info(f"[STATE CHANGE] Filler: {old_state} → {new_state}")
        
        # EXITING Operating state
        if old_state == STATE_OPERATING and new_state != STATE_OPERATING:
            log.info(f"[EXIT OPERATING] Filler exited Operating state")
            
            # Cancel tracking task
            if data["tracking_task"] and not data["tracking_task"].done():
                data["tracking_task"].cancel()
                try:
                    await data["tracking_task"]
                except asyncio.CancelledError:
                    pass
            
            # Insert final record
            if data["operating_start"] is not None:
                await self._insert_record(
                    data["operating_start"],
                    timestamp,
                    is_final=True
                )
            
            # Clear tracking data
            data["operating_start"] = None
            data["last_tracking_time"] = None
            data["tracking_task"] = None
            data["baseline_bottle_count"] = None
            data["baseline_operating_hours"] = None
        
        # ENTERING Operating state
        if new_state == STATE_OPERATING and old_state != STATE_OPERATING:
            log.info(f"[ENTER OPERATING] Filler entered Operating state")
            data["operating_start"] = timestamp
            data["last_tracking_time"] = timestamp
            data["baseline_bottle_count"] = data["last_bottle_count"]
            data["baseline_operating_hours"] = data["last_operating_hours"]
            # Start 1-hour tracking task
            data["tracking_task"] = asyncio.create_task(self._periodic_tracking())
        
        # Update current state
        data["current_state"] = new_state
    
    def _handle_operating_hours_change(self, value):
        """Handle operating hours tag change"""
        try:
            hours = float(value)
            self.tracking_data["last_operating_hours"] = hours
            log.debug(f"Filler operating hours: {hours}")
        except (ValueError, TypeError):
            log.warning(f"Invalid operating hours value: {value}")
    
    def _handle_bottle_change(self, value):
        """Handle bottle count change"""
        try:
            bottle_count = int(value)
            self.tracking_data["last_bottle_count"] = bottle_count
            log.debug(f"Filler bottle count: {bottle_count}")
        except (ValueError, TypeError):
            log.warning(f"Invalid bottle count: {value}")
    
    async def _periodic_tracking(self):
        """Periodic 1-hour tracking task"""
        log.info(f"[TRACKING START] Filler 1-hour tracking started")
        
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                
                data = self.tracking_data
                
                # Check if still operating
                if data["current_state"] != STATE_OPERATING:
                    log.info(f"[TRACKING STOP] Filler no longer operating")
                    break
                
                # Insert 1-hour record
                now = datetime.now()
                await self._insert_record(
                    data["last_tracking_time"],
                    now,
                    is_final=False
                )
                
                # Update tracking time and baselines for next period
                data["last_tracking_time"] = now
                data["baseline_bottle_count"] = data["last_bottle_count"]
                data["baseline_operating_hours"] = data["last_operating_hours"]
                
        except asyncio.CancelledError:
            log.info(f"[TRACKING CANCELLED] Filler tracking task cancelled")
        except Exception as e:
            log.exception(f"Error in periodic tracking: {e}")
    
    async def _insert_record(self, start_time, end_time, is_final=False):
        """Insert dashboard record"""
        from oee_availability.dashboard_subarea13_db import insert_dashboard_subarea13_record
        
        data = self.tracking_data
        
        # Calculate bottle delta
        current_bottle_count = data["last_bottle_count"]
        baseline_bottle_count = data["baseline_bottle_count"]
        
        if current_bottle_count is None or baseline_bottle_count is None:
            log.warning(f"Filler: No bottle count data available, skipping insert")
            return
        
        bottle_delta = current_bottle_count - baseline_bottle_count
        
        # Get operating hours value (current value, not delta)
        operating_hours = data["last_operating_hours"]
        if operating_hours is None:
            log.warning(f"Filler: No operating hours data available, skipping insert")
            return
        
        record_type = "FINAL" if is_final else "1HOUR"
        log.info(f"[DB INSERT {record_type}] Filler: "
                f"bottles={bottle_delta}, op_hours={operating_hours:.2f} hrs")
        
        try:
            record_data = {
                'line_id': EQUIPMENT_CONFIG["line_id"],
                'equipment_id': EQUIPMENT_CONFIG["equipment_id"],
                'batch_start': start_time,
                'batch_end': end_time,
                'theoretical_available_time': round(operating_hours, 2),
                'actual_production': float(bottle_delta)
            }
            
            success, record_id = await insert_dashboard_subarea13_record(record_data)
            
            if success:
                log.info(f" Dashboard record inserted: "
                        f"bottles={bottle_delta}, op_hours={operating_hours:.2f} hrs, id={record_id}")
                self.record_inserted.emit(bottle_delta, operating_hours, record_id)
            else:
                log.error(f"Failed to insert dashboard record")
                self.error_occurred.emit("Database insert failed")
                
        except Exception as e:
            log.exception(f"Error inserting dashboard record: {e}")
            self.error_occurred.emit(str(e))


class DashboardSubarea13SubHandler(BaseSubHandler):
    """OPC UA subscription handler for Dashboard Subarea 13"""
    
    def __init__(self, handler, node_tag_map):
        self.handler = handler
        self.node_tag_map = node_tag_map
        log.info(f"Dashboard Subarea13 subscription handler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        """Called when subscribed tag value changes"""
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id, "UNKNOWN")
            timestamp = data.monitored_item.Value.SourceTimestamp or datetime.now()
            
            log.debug(f"Dashboard data change: {tag_name} = {val}")
            
            await self.handler.handle_tag_change(tag_name, val, timestamp)
            
        except Exception as e:
            log.exception(f"Error in dashboard subarea13 subscription callback: {e}")
