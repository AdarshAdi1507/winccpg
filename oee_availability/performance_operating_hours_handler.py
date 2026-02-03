"""
Performance Operating Hours Handler

Tracks machine operating hours AND bottle production every 30 minutes:
- During Operating (128): Insert every 30 min with bottle delta, speed, operating_hours=0
- On Exit Operating: Insert final record with bottle delta, speed, operating_hours=actual minutes

Monitors 3 machines: Filler, Blow Moulder, Labeller
"""
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
import asyncio
from logger import get_logger

log = get_logger("PERF_OPERATING_HOURS")

# State code for Operating
STATE_OPERATING = 128

# Equipment mapping with state and bottle/speed tags
EQUIPMENT_MAP = {
    "FILLER": {
        "equipment_id": 1,
        "line_id": 1,
        "state_tag": "MBPCL_KRONES_FL_WS_Cur_State_UDIntValue",
        "bottle_tag": "MBPCL_KRONES_FL_WS_Tot_Bottles",
        "speed_tag": "MBPCL_KRONES_FL_WS_Cur_Mach_Spd"
    },
    "BLOW_MOULDER": {
        "equipment_id": 2,
        "line_id": 1,
        "state_tag": "MBPCL_KRONES_BM_WS_Cur_State_UDIntValue",
        "bottle_tag": "MBPCL_KRONES_BM_WS_Tot_Bottles",
        "speed_tag": "MBPCL_KRONES_BM_WS_Cur_Mach_Spd"
    },
    "LABELLER": {
        "equipment_id": 3,
        "line_id": 1,
        "state_tag": "MBPCL_KRONES_LB_WS_Cur_State_UDIntValue",
        "bottle_tag": "MBPCL_KRONES_LB_WS_Tot_Bottles",
        "speed_tag": "MBPCL_KRONES_LB_WS_Cur_Mach_Spd"
    }
}

# Interval for bottle tracking (30 minutes in seconds)
TRACKING_INTERVAL = 30 * 60  # 1800 seconds


class PerformanceOperatingHoursHandler(QObject):
    """Handles performance operating hours and bottle production tracking"""
    
    # Signal: equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id
    performance_recorded = Signal(str, int, float, float, int)
    
    # Signal: equipment_name, error_message
    error_occurred = Signal(str, str)
    
    def __init__(self, db_config, table_name="f_krones_oee_performance"):
        super().__init__()
        self.db_config = db_config
        self.table_name = table_name
        
        # Track data for each equipment
        # {equipment_name: {
        #     "current_state": int,
        #     "operating_start": datetime,
        #     "last_bottle_count": int,
        #     "last_machine_speed": float,
        #     "last_tracking_time": datetime,
        #     "tracking_task": asyncio.Task,
        #     "initialized": bool
        # }}
        self.equipment_data = {}
        
        # Initialize tracking for all equipment
        for equipment_name in EQUIPMENT_MAP.keys():
            self.equipment_data[equipment_name] = {
                "current_state": None,
                "operating_start": None,
                "last_bottle_count": None,
                "last_machine_speed": None,
                "last_tracking_time": None,
                "tracking_task": None,
                "initialized": False
            }
        
        log.info("Performance Operating Hours Handler initialized")
        log.info(f"Monitoring {len(EQUIPMENT_MAP)} equipment")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL / 60} minutes")
    
    def get_all_monitored_tags(self):
        """Get all tags to subscribe (state + bottle + speed)"""
        tags = []
        for equipment_info in EQUIPMENT_MAP.values():
            tags.append(equipment_info["state_tag"])
            tags.append(equipment_info["bottle_tag"])
            tags.append(equipment_info["speed_tag"])
        return tags
    
    def get_equipment_by_tag(self, tag_name):
        """Get equipment name and type for a given tag"""
        for equipment_name, info in EQUIPMENT_MAP.items():
            if tag_name == info["state_tag"]:
                return equipment_name, "state"
            elif tag_name == info["bottle_tag"]:
                return equipment_name, "bottle"
            elif tag_name == info["speed_tag"]:
                return equipment_name, "speed"
        return None, None
    
    async def handle_tag_change(self, tag_name, value, timestamp=None):
        """
        Handle tag value change.
        
        Args:
            tag_name: Tag name
            value: New value
            timestamp: Timestamp of change
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        equipment_name, tag_type = self.get_equipment_by_tag(tag_name)
        if equipment_name is None:
            return
        
        data = self.equipment_data[equipment_name]
        
        if tag_type == "state":
            await self._handle_state_change(equipment_name, value, timestamp)
        elif tag_type == "bottle":
            self._handle_bottle_change(equipment_name, value)
        elif tag_type == "speed":
            self._handle_speed_change(equipment_name, value)
    
    async def _handle_state_change(self, equipment_name, new_state, timestamp):
        """Handle state change for equipment"""
        try:
            new_state = int(new_state)
        except (ValueError, TypeError):
            log.error(f"Invalid state value for {equipment_name}: {new_state}")
            return
        
        data = self.equipment_data[equipment_name]
        old_state = data["current_state"]
        
        # First time initialization
        if not data["initialized"]:
            log.info(f"[INIT] {equipment_name} initial state: {new_state}")
            data["current_state"] = new_state
            data["initialized"] = True
            
            # If starting in Operating state
            if new_state == STATE_OPERATING:
                data["operating_start"] = timestamp
                data["last_tracking_time"] = timestamp
                # Set baseline to current bottle count
                data["baseline_bottle_count"] = data["last_bottle_count"]
                # Start 30-minute tracking task
                data["tracking_task"] = asyncio.create_task(self._periodic_tracking(equipment_name))
                log.info(f"[START] {equipment_name} entered Operating, started tracking")
            
            return
        
        # No change
        if new_state == old_state:
            return
        
        # State changed
        log.info(f"[STATE CHANGE] {equipment_name}: {old_state} → {new_state}")
        
        # EXITING Operating state
        if old_state == STATE_OPERATING and new_state != STATE_OPERATING:
            log.info(f"[EXIT OPERATING] {equipment_name} exited Operating state")
            
            # Cancel tracking task
            if data["tracking_task"] and not data["tracking_task"].done():
                data["tracking_task"].cancel()
                try:
                    await data["tracking_task"]
                except asyncio.CancelledError:
                    pass
            
            # Insert final record with actual operating hours
            if data["operating_start"] is not None:
                duration_seconds = (timestamp - data["operating_start"]).total_seconds()
                duration_minutes = duration_seconds / 60.0
                
                await self._insert_performance_record(
                    equipment_name,
                    data["operating_start"],
                    timestamp,
                    duration_minutes,  # Actual operating hours
                    is_final=True
                )
            
            # Clear tracking data
            data["operating_start"] = None
            data["last_tracking_time"] = None
            data["tracking_task"] = None
            # Reset baseline for next operating period
            data["baseline_bottle_count"] = None
        
        # ENTERING Operating state
        if new_state == STATE_OPERATING and old_state != STATE_OPERATING:
            log.info(f"[ENTER OPERATING] {equipment_name} entered Operating state")
            data["operating_start"] = timestamp
            data["last_tracking_time"] = timestamp
            # Reset baseline bottle count for new operating period
            data["baseline_bottle_count"] = data["last_bottle_count"]
            # Start 30-minute tracking task
            data["tracking_task"] = asyncio.create_task(self._periodic_tracking(equipment_name))
        
        # Update current state
        data["current_state"] = new_state
    
    def _handle_bottle_change(self, equipment_name, value):
        """Handle bottle count change"""
        try:
            bottle_count = int(value)
            data = self.equipment_data[equipment_name]
            data["last_bottle_count"] = bottle_count
            log.debug(f"{equipment_name} bottle count: {bottle_count}")
        except (ValueError, TypeError):
            log.warning(f"Invalid bottle count for {equipment_name}: {value}")
    
    def _handle_speed_change(self, equipment_name, value):
        """Handle machine speed change"""
        try:
            speed = float(value)
            data = self.equipment_data[equipment_name]
            data["last_machine_speed"] = speed
            log.debug(f"{equipment_name} machine speed: {speed}")
        except (ValueError, TypeError):
            log.warning(f"Invalid machine speed for {equipment_name}: {value}")
    
    async def _periodic_tracking(self, equipment_name):
        """Periodic 30-minute tracking task"""
        log.info(f"[TRACKING START] {equipment_name} 30-minute tracking started")
        
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                
                data = self.equipment_data[equipment_name]
                
                # Check if still operating
                if data["current_state"] != STATE_OPERATING:
                    log.info(f"[TRACKING STOP] {equipment_name} no longer operating")
                    break
                
                # Insert 30-minute record with operating_hours = 0
                now = datetime.now()
                await self._insert_performance_record(
                    equipment_name,
                    data["last_tracking_time"],
                    now,
                    0,  # operating_hours = 0 during operation
                    is_final=False
                )
                
                # Update last tracking time
                data["last_tracking_time"] = now
                
        except asyncio.CancelledError:
            log.info(f"[TRACKING CANCELLED] {equipment_name} tracking task cancelled")
        except Exception as e:
            log.exception(f"Error in periodic tracking for {equipment_name}: {e}")
    
    async def _insert_performance_record(self, equipment_name, start_time, end_time, 
                                        operating_minutes, is_final=False):
        """
        Insert performance record to database.
        
        Args:
            equipment_name: Equipment name
            start_time: Period start time
            end_time: Period end time
            operating_minutes: Operating hours (0 during operation, actual on exit)
            is_final: Whether this is the final record on exit
        """
        from oee_availability.oee_performance_db import insert_oee_performance_record
        
        data = self.equipment_data[equipment_name]
        equipment_info = EQUIPMENT_MAP[equipment_name]
        
        # Calculate bottle delta
        current_bottle_count = data["last_bottle_count"]
        if current_bottle_count is None:
            log.warning(f"{equipment_name}: No bottle count available, skipping insert")
            return
        
        # For first record, use current count as starting point
        if data.get("baseline_bottle_count") is None:
            data["baseline_bottle_count"] = current_bottle_count
            bottle_delta = 0  # First record has no delta
        else:
            bottle_delta = current_bottle_count - data["baseline_bottle_count"]
            data["baseline_bottle_count"] = current_bottle_count
        
        # Get current machine speed
        machine_speed = data["last_machine_speed"] if data["last_machine_speed"] is not None else 0
        
        record_type = "FINAL" if is_final else "30MIN"
        log.info(f"[DB INSERT {record_type}] {equipment_name}: "
                f"bottles={bottle_delta}, speed={machine_speed}, op_hrs={operating_minutes:.2f} min")
        
        try:
            # Build record
            record_data = {
                'line_id': equipment_info["line_id"],
                'equipment_id': equipment_info["equipment_id"],
                'batch_start': start_time,
                'batch_end': end_time,
                'good_units_output': bottle_delta,
                'machine_rated_speed': machine_speed,
                'operating_hours_production': round(operating_minutes, 2)
            }
            
            # Insert to database
            success, performance_id = await insert_oee_performance_record(
                self.db_config,
                self.table_name,
                record_data
            )
            
            if success:
                log.info(f"Performance record inserted: {equipment_name}, "
                        f"bottles={bottle_delta}, speed={machine_speed}, "
                        f"op_hrs={operating_minutes:.2f} min, id={performance_id}")
                self.performance_recorded.emit(equipment_name, bottle_delta, machine_speed, 
                                              operating_minutes, performance_id)
            else:
                log.error(f"Failed to insert performance record for {equipment_name}")
                self.error_occurred.emit(equipment_name, "Database insert failed")
                
        except Exception as e:
            log.exception(f"Error inserting performance record for {equipment_name}: {e}")
            self.error_occurred.emit(equipment_name, str(e))


class PerformanceOperatingHoursSubHandler(BaseSubHandler):
    """OPC UA subscription handler for performance operating hours tracking"""
    
    def __init__(self, handler, node_tag_map):
        """
        Initialize subscription handler.
        
        Args:
            handler: PerformanceOperatingHoursHandler instance
            node_tag_map: Dict mapping node_id to tag_name
        """
        self.handler = handler
        self.node_tag_map = node_tag_map
        log.info(f"Performance Operating Hours subscription handler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        """Called when subscribed tag value changes"""
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id, "UNKNOWN")
            timestamp = data.monitored_item.Value.SourceTimestamp or datetime.now()
            
            log.debug(f"Performance data change: {tag_name} = {val}")
            
            # Forward to handler
            await self.handler.handle_tag_change(tag_name, val, timestamp)
            
        except Exception as e:
            log.exception(f"Error in performance operating hours subscription callback: {e}")
