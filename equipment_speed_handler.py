"""
Equipment Speed Handler - 1-minute interval speed tracking.
Continuously monitors and records machine speeds for all 5 equipment types.
Operates independently of Filler state (unlike 5-minute OEE handlers).
"""

import asyncio
from datetime import datetime
from PyQt6.QtCore import QObject, pyqtSignal
from logger import log
from equipment_speed_db import insert_equipment_speed_record


class EquipmentSpeedHandler(QObject):
    """
    Handler for equipment speed tracking at 1-minute intervals.
    Monitors speed tags for all 5 equipment types and inserts records every 60 seconds.
    """
    
    # Signals for UI updates
    record_inserted = pyqtSignal(dict, int)  # (speeds_dict, record_id)
    error_occurred = pyqtSignal(str)         # (error_message)
    
    # Configuration
    TABLE_NAME = "f_krones_equipment_speed"
    TRACKING_INTERVAL = 60  # seconds (1 minute)
    
    # Speed tag definitions
    SPEED_TAGS = {
        'filler': 'MBPCL_KRONES_FL_WS_Cur_Mach_Spd',
        'blow_molder': 'MBPCL_KRONES_BM_WS_Cur_Mach_Spd',
        'labeller': 'MBPCL_KRONES_LB_WS_Cur_Mach_Spd',
        'packer': 'MBPCL_KRONES_PK_WS_Cur_Mach_Spd_000',
        'palletizer': 'MBPCL_KRONES_PT_WS_Cur_Mach_Spd_000'
    }
    
    def __init__(self, config):
        """
        Initialize the equipment speed handler.
        
        Args:
            config: Configuration object with database connection details
        """
        super().__init__()
        self.config = config
        
        # Current speed values (updated by tag subscriptions)
        self.current_speeds = {
            'filler': 0,
            'blow_molder': 0,
            'labeller': 0,
            'packer': 0,
            'palletizer': 0
        }
        
        # Tracking state
        self.timer_task = None
        self.is_tracking = False
        self.first_tag_received = False
        
        log.info("EquipmentSpeedHandler initialized for 1-minute speed tracking")
    
    def get_monitored_tags(self):
        """Return list of all speed tags to monitor."""
        return list(self.SPEED_TAGS.values())
    
    async def handle_tag_change(self, tag_name, value, timestamp):
        """
        Handle tag value changes from OPC UA subscriptions.
        
        Args:
            tag_name: Name of the tag that changed
            value: New value of the tag
            timestamp: Timestamp of the change
        """
        try:
            # Round to integer for bigint storage
            int_value = int(round(value))
            
            # Update the corresponding speed value
            for equipment, tag in self.SPEED_TAGS.items():
                if tag == tag_name:
                    self.current_speeds[equipment] = int_value
                    log.debug(f"Speed updated: {equipment} = {int_value} (from {tag_name})")
                    break
            
            # Start the timer when we receive the first tag
            if not self.first_tag_received:
                self.first_tag_received = True
                log.info("First speed tag received - starting 1-minute timer")
                await self.start_tracking()
        
        except Exception as e:
            log.exception(f"Error handling tag change for {tag_name}: {e}")
            self.error_occurred.emit(f"Tag change error: {e}")
    
    async def start_tracking(self):
        """Start the 1-minute interval timer for speed recording."""
        if self.is_tracking:
            log.warning("Speed tracking already active")
            return
        
        self.is_tracking = True
        log.info(f"Starting equipment speed tracking (1-minute intervals)")
        
        # Start the async timer task
        self.timer_task = asyncio.create_task(self._tracking_loop())
    
    async def stop_tracking(self):
        """Stop the 1-minute interval timer."""
        self.is_tracking = False
        
        if self.timer_task:
            self.timer_task.cancel()
            try:
                await self.timer_task
            except asyncio.CancelledError:
                pass
            self.timer_task = None
        
        log.info("Equipment speed tracking stopped")
    
    async def _tracking_loop(self):
        """
        Main tracking loop - inserts speed records every 60 seconds.
        Runs independently of equipment state.
        """
        try:
            while self.is_tracking:
                # Wait for the interval
                await asyncio.sleep(self.TRACKING_INTERVAL)
                
                if not self.is_tracking:
                    break
                
                # Insert the current speeds
                await self._insert_speed_record()
        
        except asyncio.CancelledError:
            log.info("Equipment speed tracking loop cancelled")
        except Exception as e:
            log.exception(f"Error in equipment speed tracking loop: {e}")
            self.error_occurred.emit(f"Tracking loop error: {e}")
    
    async def _insert_speed_record(self):
        """Insert a speed record with current values."""
        try:
            # Prepare record data (all speeds are already rounded to int)
            record_data = {
                'filler': self.current_speeds['filler'],
                'blow_molder': self.current_speeds['blow_molder'],
                'labeller': self.current_speeds['labeller'],
                'packer': self.current_speeds['packer'],
                'palletizer': self.current_speeds['palletizer']
            }
            
            log.info(f"Inserting equipment speed record: {record_data}")
            
            # Insert into database
            record_id = await insert_equipment_speed_record(
                self.config,
                self.TABLE_NAME,
                record_data
            )
            
            if record_id:
                log.info(f"Equipment speed record inserted successfully (ID: {record_id})")
                self.record_inserted.emit(record_data, record_id)
            else:
                error_msg = "Failed to insert equipment speed record (no ID returned)"
                log.error(error_msg)
                self.error_occurred.emit(error_msg)
        
        except Exception as e:
            log.exception(f"Error inserting equipment speed record: {e}")
            self.error_occurred.emit(f"Insert error: {e}")


class EquipmentSpeedSubHandler:
    """
    Subscription handler for equipment speed tags.
    Routes tag changes to the main EquipmentSpeedHandler.
    """
    
    def __init__(self, speed_handler, node_tag_map):
        """
        Initialize the subscription handler.
        
        Args:
            speed_handler: EquipmentSpeedHandler instance
            node_tag_map: Dictionary mapping node IDs to tag names
        """
        self.speed_handler = speed_handler
        self.node_tag_map = node_tag_map
        log.info(f"EquipmentSpeedSubHandler initialized with {len(node_tag_map)} tags")
    
    def datachange_notification(self, node, val, data):
        """
        Handle data change notifications from OPC UA subscription.
        
        Args:
            node: OPC UA node that changed
            val: New value
            data: Data value object with timestamp
        """
        try:
            # Get tag name from node_tag_map
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if not tag_name:
                log.warning(f"No tag name found for node {node_id}")
                return
            
            timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp
            
            # Forward to handler (async call)
            asyncio.create_task(
                self.speed_handler.handle_tag_change(tag_name, val, timestamp)
            )
        
        except Exception as e:
            log.exception(f"Error in equipment speed datachange_notification: {e}")
