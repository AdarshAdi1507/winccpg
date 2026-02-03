"""Fault monitoring handler - tracks fault code changes and logs them"""
import asyncio
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from fault_monitor.fault_db import insert_fault_log
from fault_monitor.fault_downtime import calculate_and_insert_downtime

log = get_logger("FAULT_HANDLER")


# Equipment ID mapping
EQUIPMENT_MAP = {
    "FILLER": 1,
    "BLOW_MOULDER": 2,
    "LABELLER": 3,
    "VARIOFLASH_H": 4,
    "PALLETIZER": 5,
    "PACK_CONVEYOR": 6,
    "NR_PACKER": 7
}


# Fault tag to equipment mapping
FAULT_TAG_MAP = {
    "MBPCL_KRONES_FL_FirstFault": "FILLER",
    "MBPCL_KRONES_BM_FirstFault_1": "BLOW_MOULDER",
    "MBPCL_KRONES_LB_FirstFault_4": "LABELLER"
}


class FaultMonitorHandler(QObject):
    """Handles fault tag monitoring and logging"""
    
    # Signal: equipment_name, fault_code, timestamp
    fault_changed = Signal(str, int, object)
    
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.fault_states = {}  # Track current fault code for each equipment
        self.initialized = {}   # Track if we've seen the first value (to ignore initial zero)
        
        # Initialize tracking for monitored equipment
        for tag_name, equipment_name in FAULT_TAG_MAP.items():
            self.fault_states[equipment_name] = None  # None means not yet initialized
            self.initialized[equipment_name] = False
    
    async def handle_fault_data_change(self, node_id, tag_name, value, timestamp):
        """Handle fault tag data changes"""
        # Check if this is one of our monitored fault tags
        if tag_name not in FAULT_TAG_MAP:
            log.warning(f"Tag {tag_name} not in FAULT_TAG_MAP")
            return
        
        equipment_name = FAULT_TAG_MAP[tag_name]
        equipment_id = EQUIPMENT_MAP[equipment_name]
        
        # Convert value to int
        try:
            fault_code = int(value)
        except:
            log.warning(f"Invalid fault code value for {tag_name}: {value}")
            return
        
        log.info(f"Processing fault data: {equipment_name} ({tag_name}) = {fault_code}")
        
        # Check if this is the first value we're receiving
        if not self.initialized[equipment_name]:
            # First time seeing this tag's value
            self.fault_states[equipment_name] = fault_code
            self.initialized[equipment_name] = True
            
            # If initial value is non-zero, log it to database
            if fault_code != 0:
                success = await insert_fault_log(self.config, equipment_id, fault_code)
                if success:
                    log.info(f"Initial value for {equipment_name}: {fault_code} (logged to DB)")
                    self.fault_changed.emit(equipment_name, fault_code, timestamp)
                else:
                    log.error(f"Failed to log initial fault for {equipment_name}")
                    self.fault_changed.emit(equipment_name, fault_code, timestamp)
            else:
                # Initial value is 0, just emit for UI update
                self.fault_changed.emit(equipment_name, fault_code, timestamp)
                log.info(f"Initial value for {equipment_name}: {fault_code} (zero, not logged)")
            return
        
        # Check if value has changed
        previous_value = self.fault_states[equipment_name]
        if fault_code != previous_value:
            # Value changed - log it!
            log.info(f"[CHANGE] {equipment_name} fault changed: {previous_value} -> {fault_code}")
            
            # Update state
            self.fault_states[equipment_name] = fault_code
            
            # Log fault changes to database (both non-zero faults AND fault clearings)
            if fault_code != 0:
                # Fault occurred - log it
                log.info(f" Logging FAULT to DB: {equipment_name} (ID={equipment_id}) = {fault_code}")
                success = await insert_fault_log(self.config, equipment_id, fault_code)
                if success:
                    log.info(f"Fault logged to DB: {equipment_name} = {fault_code}")
                    self.fault_changed.emit(equipment_name, fault_code, timestamp)
                else:
                    log.error(f"Failed to log fault for {equipment_name}")
                    self.fault_changed.emit(equipment_name, fault_code, timestamp)
            else:
                # Fault cleared (back to 0) - log this too for downtime calculation
                # Only log if previous value was non-zero (actual fault clearing)
                if previous_value != 0 and previous_value is not None:
                    log.info(f"Logging FAULT CLEARING to DB: {equipment_name} (ID={equipment_id}) 0 (was {previous_value})")
                    success = await insert_fault_log(self.config, equipment_id, 0)
                    if success:
                        log.info(f"{equipment_name} fault cleared - logged to DB: {previous_value} -> 0")
                        self.fault_changed.emit(equipment_name, fault_code, timestamp)
                        
                        # TRIGGER DOWNTIME CALCULATION AND OEE TABLE INSERTION
                        log.info(f"[DOWNTIME] Triggering downtime calculation for equipment {equipment_id}")
                        downtime_success, downtime_minutes = await calculate_and_insert_downtime(
                            self.config, equipment_id, timestamp
                        )
                        
                        if downtime_success:
                            log.info(f"[DOWNTIME] Successfully recorded downtime: {downtime_minutes:.2f} minutes")
                        else:
                            log.error(f"[DOWNTIME] Failed to record downtime for equipment {equipment_id}")
                    else:
                        log.error(f"Failed to log fault clearing for {equipment_name}")
                        self.fault_changed.emit(equipment_name, fault_code, timestamp)
                else:
                    # Just a zero-to-zero or None-to-zero change, don't log
                    log.info(f"[INFO] {equipment_name} changed to 0 (not a fault clearing, not logged)")
                    self.fault_changed.emit(equipment_name, fault_code, timestamp)
        else:
            # No change in value
            log.info(f" {equipment_name} value unchanged: {fault_code} (not logging)")
    
    def get_monitored_tags(self):
        """Get list of fault tags to monitor"""
        return list(FAULT_TAG_MAP.keys())
    
    def get_current_status(self):
        """Get current fault status for all monitored equipment"""
        return {
            equipment: {
                "fault_code": self.fault_states[equipment],
                "initialized": self.initialized[equipment]
            }
            for equipment in FAULT_TAG_MAP.values()
        }


class FaultSubHandler(BaseSubHandler):
    """Custom subscription handler for fault monitoring"""
    
    def __init__(self, fault_handler, node_tag_map):
        """
        Args:
            fault_handler: FaultMonitorHandler instance
            node_tag_map: Dict mapping node_id to tag_name
        """
        super().__init__()
        self.fault_handler = fault_handler
        self.node_tag_map = node_tag_map
        self._pending_changes = []  # Queue for pending data changes
    
    async def datachange_notification(self, node, val, data):
        """Called when monitored item changes - now async to properly handle async operations"""
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if tag_name:
                timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp
                log.info(f"FAULT DATACHANGE RECEIVED: {tag_name} = {val} at {timestamp}")
                
                # Directly await the async handler
                await self.fault_handler.handle_fault_data_change(node_id, tag_name, val, timestamp)
                log.info(f"Successfully processed fault change for {tag_name}")
            else:
                log.warning(f"Received datachange for unknown node: {node_id}")
        except Exception as e:
            log.exception(f"Error in fault datachange_notification: {e}")
    
    async def _safe_handle_change(self, node_id, tag_name, val, timestamp):
        """Safely handle the data change on the main thread"""
        try:
            log.info(f"Processing fault change on main thread: {tag_name} = {val}")
            await self.fault_handler.handle_fault_data_change(node_id, tag_name, val, timestamp)
            log.info(f"Successfully processed fault change for {tag_name}")
        except Exception as e:
            log.exception(f"Error processing fault change: {e}")
