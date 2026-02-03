"""
Time Quality Handler - 1-Minute Interval

Logic:
- Track operating hours, labeller bottles, and filler rejects
- Every 1 minute: Insert a row with all data
- Runs continuously regardless of Filler state
- Calculates delta values for bottles and rejects

Tags:
- MBPCL_KRONES_FL_OperatingHoursProduction → theoretical_available_time (direct value)
- MBPCL_KRONES_LB_WS_Tot_Bottles → actual_production, total_good_count (delta)
- MBPCL_KRONES_FL_WS_Tot_Rej → qc_reject_count (delta)
"""
import asyncio
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.time_quality_db import insert_time_quality_record

log = get_logger("TIME_QUALITY")

# Tracking interval (1 minute in seconds)
TRACKING_INTERVAL = 60  # 60 seconds

# Tag definitions
TAGS = {
    "operating_hours": "MBPCL_KRONES_FL_OperatingHoursProduction",
    "labeller_bottles": "MBPCL_KRONES_LB_WS_Tot_Bottles",
    "filler_rejects": "MBPCL_KRONES_FL_WS_Tot_Rej"
}


class TimeQualityHandler(QObject):
    """
    Handles time quality tracking with 1-minute intervals.
    
    Logic:
    - Track 3 tags continuously
    - Every 1 minute: Insert row with delta calculations
    - Runs regardless of Filler state
    """
    
    # Signal: record_id
    record_inserted = Signal(int)
    
    # Signal: error_message
    error_occurred = Signal(str)
    
    def __init__(self, db_config, table_name="f_krones_time_quality_metrics"):
        super().__init__()
        self.db_config = db_config
        self.table_name = table_name
        
        # Track tag values
        self.operating_hours = 0.0
        self.labeller_bottles = 0
        self.filler_rejects = 0
        
        # Baselines for delta calculation
        self.baseline_labeller_bottles = None
        self.baseline_filler_rejects = None
        
        # Tracking variables
        self.tracking_task = None
        self.monitoring_started = False
        self.last_tracking_time = None
        
        # Statistics
        self.insert_count = 0
        self.error_count = 0
        
        log.info("Time Quality Handler initialized (1-minute interval)")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL} seconds")
        log.info(f"Tags: {TAGS}")
    
    def get_monitored_tags(self):
        """Get list of all tags to subscribe"""
        return list(TAGS.values())
    
    def start_monitoring(self):
        """Start the 1-minute tracking timer immediately"""
        if self.monitoring_started:
            return
        
        self.monitoring_started = True
        self.last_tracking_time = datetime.now()
        
        # Set baselines
        self.baseline_labeller_bottles = self.labeller_bottles
        self.baseline_filler_rejects = self.filler_rejects
        
        log.info("[START] Time quality monitoring started")
        log.info(f"  Operating hours: {self.operating_hours}")
        log.info(f"  Labeller bottles baseline: {self.baseline_labeller_bottles}")
        log.info(f"  Filler rejects baseline: {self.baseline_filler_rejects}")
        
        # Start the 1-minute periodic task
        self.tracking_task = asyncio.create_task(self._periodic_tracking_loop())
        log.info(f"[START] Inserting time quality data every {TRACKING_INTERVAL} seconds")
    
    async def handle_tag_data_change(self, tag_name, value, timestamp=None):
        """Handle tag value change"""
        if timestamp is None:
            timestamp = datetime.now()
        
        # Start monitoring on first tag change
        if not self.monitoring_started:
            self.start_monitoring()
        
        # Update corresponding value
        if tag_name == TAGS["operating_hours"]:
            try:
                self.operating_hours = float(value) if value else 0.0
                log.debug(f"[HOURS] Operating hours: {self.operating_hours}")
            except (ValueError, TypeError):
                self.operating_hours = 0.0
                log.error(f"Invalid operating hours value: {value}")
        
        elif tag_name == TAGS["labeller_bottles"]:
            try:
                self.labeller_bottles = int(value) if value else 0
                log.debug(f"[BOTTLES] Labeller bottles: {self.labeller_bottles}")
            except (ValueError, TypeError):
                self.labeller_bottles = 0
                log.error(f"Invalid labeller bottles value: {value}")
        
        elif tag_name == TAGS["filler_rejects"]:
            try:
                self.filler_rejects = int(value) if value else 0
                log.debug(f"[REJECTS] Filler rejects: {self.filler_rejects}")
            except (ValueError, TypeError):
                self.filler_rejects = 0
                log.error(f"Invalid filler rejects value: {value}")
    
    async def _periodic_tracking_loop(self):
        """Periodic loop - insert records every 1 minute"""
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                await self._insert_time_quality_record()
        
        except asyncio.CancelledError:
            log.debug("Tracking loop cancelled")
            raise
        except Exception as e:
            log.exception(f"Error in tracking loop: {e}")
    
    async def _insert_time_quality_record(self):
        """Insert time quality record with current data"""
        try:
            current_time = datetime.now()
            
            # Calculate deltas
            if self.baseline_labeller_bottles is None:
                self.baseline_labeller_bottles = self.labeller_bottles
            if self.baseline_filler_rejects is None:
                self.baseline_filler_rejects = self.filler_rejects
            
            bottles_delta = max(0, self.labeller_bottles - self.baseline_labeller_bottles)
            rejects_delta = max(0, self.filler_rejects - self.baseline_filler_rejects)
            
            # Calculate time_per_bottle (seconds per bottle)
            time_per_bottle = None
            if bottles_delta > 0:
                time_per_bottle = 60.0 / bottles_delta
            
            # Calculate quality_production = total_good_count - qc_reject_count
            quality_production = bottles_delta - rejects_delta
            
            # Calculate quality_operation_time = qc_reject_count * time_per_bottle
            quality_operation_time = None
            if time_per_bottle is not None and rejects_delta > 0:
                quality_operation_time = rejects_delta * time_per_bottle
            
            log.info(f"[1-MIN] Operating hours: {self.operating_hours}, Bottles delta: {bottles_delta}, Rejects delta: {rejects_delta}, Time/bottle: {time_per_bottle}")
            log.info(f"[1-MIN] Quality production: {quality_production}, Quality operation time: {quality_operation_time}")
            
            # Build record
            record_data = {
                'line_id': 1,
                'equipment_id': 1,
                'batch_start': self.last_tracking_time,
                'batch_end': current_time,
                'theoretical_available_time': self.operating_hours,
                'planned_operating_time': None,
                'planned_production_time': None,
                'actual_operation_time': None,
                'actual_production': bottles_delta,
                'total_good_count': bottles_delta,
                'qc_reject_count': rejects_delta,
                'quality_production': quality_production,
                'time_per_bottle': time_per_bottle,
                'quality_operation_time': quality_operation_time
            }
            
            # Insert to database
            success, record_id = await insert_time_quality_record(
                self.db_config,
                self.table_name,
                record_data
            )
            
            if success:
                self.insert_count += 1
                self.record_inserted.emit(record_id)
                log.info(f"[SUCCESS] Time quality record inserted: record_id={record_id}, total={self.insert_count}")
                
                # Update baselines for next interval
                self.baseline_labeller_bottles = self.labeller_bottles
                self.baseline_filler_rejects = self.filler_rejects
                self.last_tracking_time = current_time
            else:
                self.error_count += 1
                error_msg = "Failed to insert time quality record"
                log.error(f"[ERROR] {error_msg}")
                self.error_occurred.emit(error_msg)
        
        except Exception as e:
            self.error_count += 1
            log.exception(f"Error inserting time quality record: {e}")
            self.error_occurred.emit(str(e))
    
    def get_statistics(self):
        """Get handler statistics"""
        return {
            'insert_count': self.insert_count,
            'error_count': self.error_count,
            'monitoring_started': self.monitoring_started,
            'operating_hours': self.operating_hours,
            'labeller_bottles': self.labeller_bottles,
            'filler_rejects': self.filler_rejects
        }


class TimeQualitySubHandler(BaseSubHandler):
    """Subscription handler for Time Quality tags"""
    
    def __init__(self, time_quality_handler, node_tag_map):
        super().__init__()
        self.time_quality_handler = time_quality_handler
        self.node_tag_map = node_tag_map
        log.info(f"TimeQualitySubHandler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if tag_name is None:
                return
            
            timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp or datetime.now()
            
            log.debug(f"[TIME_QUAL TAG] {tag_name} = {val}")
            
            await self.time_quality_handler.handle_tag_data_change(tag_name, val, timestamp)
        except Exception as e:
            log.exception(f"Error in datachange_notification: {e}")
