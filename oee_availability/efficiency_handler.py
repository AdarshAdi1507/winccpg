"""
Efficiency Handler - 1-Minute Interval
Tracks Blow Moulder speed and Palletizer bottles.
Inserts into BOTH f_krones_process_efficiency and f_krones_mechanical_efficiency tables.

Logic:
- Track line speed from Blow Moulder
- Track bottles from Palletizer (cumulative counter)
- Every 1 minute: Calculate bottle delta and insert into BOTH tables
- Runs continuously

Tags:
- MBPCL_KRONES_BM_WS_Cur_Mach_Spd → line_speed (direct value)
- MBPCL_KRONES_PT_WS_Cur_Mach_Spd_000 → bottle_delta (calculate delta from cumulative)
"""
import asyncio
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.efficiency_db import insert_efficiency_records

log = get_logger("EFFICIENCY")

# Tracking interval (1 minute in seconds)
TRACKING_INTERVAL = 60  # 60 seconds

# Tag definitions
TAGS = {
    "blow_moulder_speed": "MBPCL_KRONES_BM_WS_Cur_Mach_Spd",
    "palletizer_bottles": "MBPCL_KRONES_PT_WS_Cur_Mach_Spd_000"
}


class EfficiencyHandler(QObject):
    """
    Handles efficiency tracking with 1-minute intervals.
    Inserts the same data into BOTH process and mechanical efficiency tables.
    
    Logic:
    - Track Blow Moulder speed (direct value)
    - Track Palletizer bottles (delta calculation)
    - Every 1 minute: Insert into BOTH tables
    - Runs continuously
    """
    
    # Signal: (process_record_id, mechanical_record_id)
    records_inserted = Signal(int, int)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    def __init__(self, db_config):
        super().__init__()
        self.db_config = db_config
        
        # Track tag values
        self.blow_moulder_speed = 0.0
        self.palletizer_bottles = 0
        
        # Baseline for delta calculation
        self.baseline_palletizer_bottles = None
        
        # Tracking variables
        self.tracking_task = None
        self.monitoring_started = False
        
        # Statistics
        self.insert_count = 0
        self.error_count = 0
        
        log.info("Efficiency Handler initialized (1-minute interval)")
        log.info(f"Tracking interval: {TRACKING_INTERVAL} seconds")
        log.info(f"Tags: {TAGS}")
        log.info("Data will be inserted into BOTH tables: f_krones_process_efficiency & f_krones_mechanical_efficiency")
    
    def get_monitored_tags(self):
        """Get list of all tags to subscribe"""
        return list(TAGS.values())
    
    def start_monitoring(self):
        """Start the 1-minute tracking timer"""
        if self.monitoring_started:
            return
        
        self.monitoring_started = True
        
        # Set baseline only if not already set
        if self.baseline_palletizer_bottles is None:
            self.baseline_palletizer_bottles = self.palletizer_bottles
        
        log.info("[START] Efficiency monitoring started")
        log.info(f"  Blow Moulder speed: {self.blow_moulder_speed}")
        log.info(f"  Palletizer bottles baseline: {self.baseline_palletizer_bottles}")
        
        # Start the 1-minute periodic task
        self.tracking_task = asyncio.create_task(self._periodic_tracking_loop())
        log.info(f"[START] Inserting efficiency data every {TRACKING_INTERVAL} seconds")
    
    async def handle_tag_data_change(self, tag_name, value, timestamp=None):
        """Handle tag value change"""
        if timestamp is None:
            timestamp = datetime.now()
        
        # Update corresponding value first
        if tag_name == TAGS["blow_moulder_speed"]:
            try:
                old_value = self.blow_moulder_speed
                self.blow_moulder_speed = float(value) if value else 0.0
                log.debug(f"[BM_SPEED] Blow Moulder speed: {old_value} → {self.blow_moulder_speed}")
            except (ValueError, TypeError):
                self.blow_moulder_speed = 0.0
                log.error(f"Invalid Blow Moulder speed value: {value}")
        
        elif tag_name == TAGS["palletizer_bottles"]:
            try:
                old_value = self.palletizer_bottles
                self.palletizer_bottles = int(value) if value else 0
                log.debug(f"[PT_BOTTLES] Palletizer bottles: {old_value} → {self.palletizer_bottles}")
                # Set baseline on first value if not set
                if self.baseline_palletizer_bottles is None:
                    self.baseline_palletizer_bottles = self.palletizer_bottles
                    log.info(f"[BASELINE] Palletizer bottles baseline set: {self.baseline_palletizer_bottles}")
            except (ValueError, TypeError):
                self.palletizer_bottles = 0
                log.error(f"Invalid Palletizer bottles value: {value}")
        
        # Start monitoring after updating values
        if not self.monitoring_started:
            self.start_monitoring()
    
    async def _periodic_tracking_loop(self):
        """Periodic loop - insert records every 1 minute"""
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                await self._insert_efficiency_records()
        
        except asyncio.CancelledError:
            log.debug("Tracking loop cancelled")
            raise
        except Exception as e:
            log.exception(f"Error in tracking loop: {e}")
    
    async def _insert_efficiency_records(self):
        """Insert efficiency records into BOTH tables with current data"""
        try:
            # Calculate delta for bottles
            if self.baseline_palletizer_bottles is None:
                self.baseline_palletizer_bottles = self.palletizer_bottles
            
            bottle_delta = max(0, self.palletizer_bottles - self.baseline_palletizer_bottles)
            
            log.info(f"[DELTA CALC] Palletizer: {self.palletizer_bottles} - {self.baseline_palletizer_bottles} = {bottle_delta}")
            log.info(f"[1-MIN] BM speed: {self.blow_moulder_speed}, Bottle delta: {bottle_delta}")
            
            # Build record (same data for both tables)
            record_data = {
                'line_id': 1,
                'equipment_id': 2,  # Blow Moulder
                'idle_time': 0.0,   # Keep as 0 for now
                'line_speed': self.blow_moulder_speed,
                'bottle_delta': bottle_delta
            }
            
            # Insert to BOTH tables
            success, process_id, mechanical_id = await insert_efficiency_records(
                self.db_config,
                record_data
            )
            
            if success:
                self.insert_count += 1
                self.records_inserted.emit(process_id, mechanical_id)
                log.info(f"[SUCCESS] Efficiency records inserted: process_id={process_id}, mechanical_id={mechanical_id}, total={self.insert_count}")
                
                # Update baseline for next interval
                self.baseline_palletizer_bottles = self.palletizer_bottles
            else:
                self.error_count += 1
                error_msg = "Failed to insert efficiency records"
                log.error(f"[ERROR] {error_msg}")
                self.error_occurred.emit(error_msg)
        
        except Exception as e:
            self.error_count += 1
            log.exception(f"Error inserting efficiency records: {e}")
            self.error_occurred.emit(str(e))
    
    def get_statistics(self):
        """Get handler statistics"""
        return {
            'insert_count': self.insert_count,
            'error_count': self.error_count,
            'monitoring_started': self.monitoring_started,
            'blow_moulder_speed': self.blow_moulder_speed,
            'palletizer_bottles': self.palletizer_bottles
        }


class EfficiencySubHandler(BaseSubHandler):
    """Subscription handler for Efficiency tags"""
    
    def __init__(self, efficiency_handler, node_tag_map):
        super().__init__()
        self.efficiency_handler = efficiency_handler
        self.node_tag_map = node_tag_map
        log.info(f"EfficiencySubHandler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if tag_name is None:
                return
            
            timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp or datetime.now()
            
            log.debug(f"[EFFICIENCY TAG] {tag_name} = {val}")
            
            await self.efficiency_handler.handle_tag_data_change(tag_name, val, timestamp)
        except Exception as e:
            log.exception(f"Error in datachange_notification: {e}")
