"""
Equipment Speed Handler - 1-Minute Interval

Logic:
- Track machine speeds for all 5 equipment
- Every 1 minute: Insert a row with all current speeds
- Runs continuously regardless of Filler state
- Speeds are rounded to integers (bigint)

Equipment: Filler, Blow Moulder, Labeller, Packer (VarioFlash), Palletizer
"""
import asyncio
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.equipment_speed_db import insert_equipment_speed_record

log = get_logger("EQUIPMENT_SPEED")

# Tracking interval (1 minute in seconds)
TRACKING_INTERVAL = 60  # 60 seconds

# Equipment speed tags
SPEED_TAGS = {
    "FILLER": "MBPCL_KRONES_FL_WS_Cur_Mach_Spd",
    "BLOW_MOULDER": "MBPCL_KRONES_BM_WS_Cur_Mach_Spd",
    "LABELLER": "MBPCL_KRONES_LB_WS_Cur_Mach_Spd",
    "PACKER": "MBPCL_KRONES_PK_WS_Cur_Mach_Spd_000",
    "PALLETIZER": "MBPCL_KRONES_PT_WS_Cur_Mach_Spd_000"
}


class EquipmentSpeedHandler(QObject):
    """
    Handles equipment speed tracking with 1-minute intervals.
    
    Logic:
    - Track speeds for all equipment continuously
    - Every 1 minute: Insert row with all 5 speeds (rounded to int)
    - Runs regardless of Filler state
    """
    
    # Signal: record_id
    record_inserted = Signal(int)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    def __init__(self, db_config, table_name="f_krones_equipment_speed"):
        super().__init__()
        self.db_config = db_config
        self.table_name = table_name
        
        # Track speeds for each equipment
        self.speeds = {
            "filler": 0,
            "blow_molder": 0,
            "labeller": 0,
            "packer": 0,
            "palletizer": 0
        }
        
        # Build reverse tag mapping
        self.tag_to_equipment = self._build_tag_mapping()
        
        # Tracking variables
        self.tracking_task = None
        self.monitoring_started = False
        
        # Statistics
        self.insert_count = 0
        self.error_count = 0
        
        log.info("Equipment Speed Handler initialized (1-minute interval)")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL} seconds")
    
    def _build_tag_mapping(self):
        """Build reverse mapping from tag names to equipment"""
        tag_map = {}
        tag_map[SPEED_TAGS["FILLER"]] = "filler"
        tag_map[SPEED_TAGS["BLOW_MOULDER"]] = "blow_molder"
        tag_map[SPEED_TAGS["LABELLER"]] = "labeller"
        tag_map[SPEED_TAGS["PACKER"]] = "packer"
        tag_map[SPEED_TAGS["PALLETIZER"]] = "palletizer"
        return tag_map
    
    def get_monitored_tags(self):
        """Get list of all tags to subscribe"""
        return list(SPEED_TAGS.values())
    
    def start_monitoring(self):
        """Start the 1-minute tracking timer immediately"""
        if self.monitoring_started:
            return
        
        self.monitoring_started = True
        
        log.info("[START] Equipment speed monitoring started")
        log.info(f"  Current speeds: Filler={self.speeds['filler']}, BM={self.speeds['blow_molder']}, "
                f"LB={self.speeds['labeller']}, PK={self.speeds['packer']}, PT={self.speeds['palletizer']}")
        
        # Start the 1-minute periodic task
        self.tracking_task = asyncio.create_task(self._periodic_tracking_loop())
        log.info(f"[START] Inserting speed data every {TRACKING_INTERVAL} seconds")
    
    async def handle_tag_data_change(self, tag_name, value, timestamp=None):
        """Handle tag value change"""
        if timestamp is None:
            timestamp = datetime.now()
        
        # Start monitoring on first tag change
        if not self.monitoring_started:
            self.start_monitoring()
        
        # Look up equipment
        equipment_key = self.tag_to_equipment.get(tag_name)
        if not equipment_key:
            return
        
        # Update speed (rounded to integer)
        try:
            speed_value = float(value) if value else 0.0
            self.speeds[equipment_key] = round(speed_value)
            log.debug(f"[SPEED] {equipment_key}: {self.speeds[equipment_key]}")
        except (ValueError, TypeError):
            self.speeds[equipment_key] = 0
            log.error(f"Invalid speed value for {equipment_key}: {value}")
    
    async def _periodic_tracking_loop(self):
        """Periodic loop - insert records every 1 minute"""
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                await self._insert_speed_record()
        
        except asyncio.CancelledError:
            log.debug("Tracking loop cancelled")
            raise
        except Exception as e:
            log.exception(f"Error in tracking loop: {e}")
    
    async def _insert_speed_record(self):
        """Insert speed record for all equipment"""
        try:
            # Build record with current speeds (all rounded integers)
            record_data = {
                'filler': self.speeds['filler'],
                'blow_molder': self.speeds['blow_molder'],
                'labeller': self.speeds['labeller'],
                'packer': self.speeds['packer'],
                'palletizer': self.speeds['palletizer']
            }
            
            log.info(f"[1-MIN] Inserting speeds: FL={record_data['filler']}, "
                    f"BM={record_data['blow_molder']}, LB={record_data['labeller']}, "
                    f"PK={record_data['packer']}, PT={record_data['palletizer']}")
            
            # Insert to database
            success, record_id = await insert_equipment_speed_record(
                self.db_config,
                self.table_name,
                record_data
            )
            
            if success:
                self.insert_count += 1
                self.record_inserted.emit(record_id)
                log.info(f"[SUCCESS] Speed record inserted: id={record_id}, total={self.insert_count}")
            else:
                self.error_count += 1
                error_msg = "Failed to insert speed record"
                log.error(f"[ERROR] {error_msg}")
                self.error_occurred.emit(error_msg)
        
        except Exception as e:
            self.error_count += 1
            log.exception(f"Error inserting speed record: {e}")
            self.error_occurred.emit(str(e))
    
    def get_statistics(self):
        """Get handler statistics"""
        return {
            'insert_count': self.insert_count,
            'error_count': self.error_count,
            'monitoring_started': self.monitoring_started,
            'current_speeds': self.speeds.copy()
        }


class EquipmentSpeedSubHandler(BaseSubHandler):
    """Subscription handler for Equipment Speed tags"""
    
    def __init__(self, speed_handler, node_tag_map):
        super().__init__()
        self.speed_handler = speed_handler
        self.node_tag_map = node_tag_map
        log.info(f"EquipmentSpeedSubHandler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if tag_name is None:
                return
            
            timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp or datetime.now()
            
            log.debug(f"[SPEED TAG] {tag_name} = {val}")
            
            await self.speed_handler.handle_tag_data_change(tag_name, val, timestamp)
        except Exception as e:
            log.exception(f"Error in datachange_notification: {e}")
