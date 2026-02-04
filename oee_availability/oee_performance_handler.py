"""OEE Performance Handler - 5-Minute Interval, Always Insert

Logic:
- Monitor Filler state to track operating status
- Track speed and bottles for ALL 5 equipment continuously
- Every 5 minutes: ALWAYS insert for ALL equipment (regardless of Filler state)
- Captures whatever values occurred in the 5-minute period
- Timer starts immediately when monitoring starts

Equipment: Filler, Blow Moulder, Labeller, VarioFlash-H, Palletizer
"""
import asyncio
from decimal import Decimal
from datetime import datetime
from PySide6.QtCore import QObject, Signal
from asyncua.common.subscription import SubHandler as BaseSubHandler
from logger import get_logger
from oee_availability.oee_performance_db import insert_oee_performance_record

log = get_logger("OEE_PERF_HANDLER")

# State code for Operating
STATE_OPERATING = 128

# Tracking interval (5 minutes in seconds)
TRACKING_INTERVAL = 5 * 60  # 300 seconds

# Filler state tag - THE ONLY TAG WE CHECK FOR STATE
FILLER_STATE_TAG = "MBPCL_KRONES_FL_WS_Cur_State_UDIntValue"

# Equipment configuration - speed and bottle tags for each
EQUIPMENT_CONFIG = {
    "FILLER": {
        "equipment_id": 1,
        "line_id": 1,
        "speed_tag": "MBPCL_KRONES_FL_WS_Cur_Mach_Spd",
        "bottle_tag": "MBPCL_KRONES_FL_WS_Tot_Bottles"
    },
    "BLOW_MOULDER": {
        "equipment_id": 2,
        "line_id": 1,
        "speed_tag": "MBPCL_KRONES_BM_WS_Cur_Mach_Spd",
        "bottle_tag": "MBPCL_KRONES_BM_WS_Tot_Bottles"
    },
    "LABELLER": {
        "equipment_id": 3,
        "line_id": 1,
        "speed_tag": "MBPCL_KRONES_LB_WS_Cur_Mach_Spd",
        "bottle_tag": "MBPCL_KRONES_LB_WS_Tot_Bottles"
    },
    "VARIOFLASH_H": {
        "equipment_id": 4,
        "line_id": 1,
        "speed_tag": "MBPCL_KRONES_PK_WS_Cur_Mach_Spd_000",
        "bottle_tag": "MBPCL_KRONES_PK_WS_Tot_Bottles_000"
    },
    "PALLETIZER": {
        "equipment_id": 5,
        "line_id": 1,
        "speed_tag": "MBPCL_KRONES_PT_WS_Cur_Mach_Spd_000",
        "bottle_tag": "MBPCL_KRONES_PT_WS_Tot_Bottles_000"
    }
}


class OEEPerformanceHandler(QObject):
    """
    Handles OEE performance tracking with 5-minute intervals.
    
    Logic:
    - Monitor Filler state for status tracking
    - Track speed and bottles for all equipment continuously
    - Every 5 minutes: ALWAYS insert for ALL equipment (regardless of Filler state)
    - Captures actual values from the 5-minute period
    - Timer starts immediately when monitoring starts
    """
    
    # Signal: equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id
    record_inserted = Signal(str, int, float, float, int)
    
    # Signal: equipment_name, error_message
    insert_failed = Signal(str, str)
    
    def __init__(self, db_config, config_file_path=None, oee_queue=None):
        super().__init__()
        self.db_config = db_config
        self.oee_queue = oee_queue
        self.table_name = "f_krones_oee_performance"
        
        # Filler state (the ONLY state we check)
        self.filler_state = None
        
        # Tracking variables
        self.tracking_task = None
        self.last_tracking_time = None
        self.monitoring_started = False
        
        # Track speed and bottles for each equipment
        # {equipment_name: {"speed": float, "bottles": int, "baseline_bottles": int}}
        self.equipment_data = {}
        for eq_name, eq_config in EQUIPMENT_CONFIG.items():
            self.equipment_data[eq_name] = {
                "speed": 0.0,
                "bottles": 0,
                "baseline_bottles": None,
                "equipment_id": eq_config["equipment_id"],
                "line_id": eq_config["line_id"]
            }
        
        # Build reverse tag mapping
        self.tag_to_equipment = self._build_tag_mapping()
        
        # Statistics
        self.insert_count = 0
        self.error_count = 0
        
        log.info("OEE Performance Handler initialized (Filler-based, 5-minute interval)")
        log.info(f"Target table: {self.table_name}")
        log.info(f"Tracking interval: {TRACKING_INTERVAL / 60} minutes")
        log.info(f"Filler state tag: {FILLER_STATE_TAG}")
        log.info(f"Equipment: {list(EQUIPMENT_CONFIG.keys())}")
    
    def _build_tag_mapping(self):
        """Build reverse mapping from tag names to equipment"""
        tag_map = {}
        # Filler state tag
        tag_map[FILLER_STATE_TAG] = ("FILLER", "state")
        # Speed and bottle tags for each equipment
        for eq_name, eq_config in EQUIPMENT_CONFIG.items():
            tag_map[eq_config["speed_tag"]] = (eq_name, "speed")
            tag_map[eq_config["bottle_tag"]] = (eq_name, "bottle")
        return tag_map
    
    def get_all_monitored_tags(self):
        """Get list of all tags to subscribe"""
        tags = [FILLER_STATE_TAG]  # Filler state
        for eq_config in EQUIPMENT_CONFIG.values():
            tags.append(eq_config["speed_tag"])
            tags.append(eq_config["bottle_tag"])
        return tags
    
    def get_enabled_equipment(self):
        """Get list of enabled equipment codes"""
        return list(EQUIPMENT_CONFIG.keys())
    
    def start_monitoring(self):
        """Start the 5-minute tracking timer immediately"""
        if self.monitoring_started:
            return
        
        self.monitoring_started = True
        self.last_tracking_time = datetime.now()
        
        # Set baseline bottles for all equipment
        log.info("[START] Setting baseline bottles:")
        for eq_name, data in self.equipment_data.items():
            data["baseline_bottles"] = data["bottles"]
            log.info(f"  {eq_name}: baseline={data['baseline_bottles']}, speed={data['speed']:.2f}")
        
        # Start the 5-minute periodic task
        self.tracking_task = asyncio.create_task(self._periodic_tracking_loop())
        log.info("[START] Performance monitoring started - 5-minute timer running")
    
    async def handle_tag_data_change(self, tag_name, value, timestamp=None):
        """Handle tag value change"""
        if timestamp is None:
            timestamp = datetime.now()
        
        # Start monitoring on first tag change
        if not self.monitoring_started:
            self.start_monitoring()
        
        # Look up equipment and tag type
        mapping = self.tag_to_equipment.get(tag_name)
        if not mapping:
            return
        
        equipment_name, tag_type = mapping
        
        if tag_type == "state":
            # Only Filler state
            try:
                self.filler_state = int(value)
                log.debug(f"[STATE] Filler state updated: {self.filler_state}")
            except (ValueError, TypeError):
                log.error(f"Invalid state value: {value}")
        
        elif tag_type == "speed":
            try:
                self.equipment_data[equipment_name]["speed"] = float(value) if value else 0.0
                log.debug(f"[SPEED] {equipment_name}: {self.equipment_data[equipment_name]['speed']:.2f}")
            except (ValueError, TypeError):
                self.equipment_data[equipment_name]["speed"] = 0.0
        
        elif tag_type == "bottle":
            try:
                self.equipment_data[equipment_name]["bottles"] = int(value) if value else 0
                log.debug(f"[BOTTLE] {equipment_name}: {self.equipment_data[equipment_name]['bottles']}")
            except (ValueError, TypeError):
                self.equipment_data[equipment_name]["bottles"] = 0
    
    async def _periodic_tracking_loop(self):
        """Periodic loop - insert records every 5 minutes (always insert, regardless of Filler state)"""
        try:
            while True:
                await asyncio.sleep(TRACKING_INTERVAL)
                current_time = datetime.now()
                
                # Always insert for all equipment, regardless of Filler state
                log.info(f"[5-MIN] Inserting for ALL equipment (Filler state={self.filler_state})")
                await self._insert_for_all_equipment(current_time)
                
                self.last_tracking_time = current_time
        
        except asyncio.CancelledError:
            log.debug("Tracking loop cancelled")
            raise
        except Exception as e:
            log.exception(f"Error in tracking loop: {e}")
    
    def _update_baselines(self):
        """Update baseline bottles for all equipment"""
        for eq_name, data in self.equipment_data.items():
            data["baseline_bottles"] = data["bottles"]
    
    async def _insert_for_all_equipment(self, current_time):
        """Insert performance records for ALL equipment"""
        if self.last_tracking_time is None:
            log.warning("No last tracking time, skipping")
            return
        
        # Calculate time delta
        time_delta = (current_time - self.last_tracking_time).total_seconds()
        interval_minutes = round(time_delta / 60.0, 2)
        
        # Set operating_hours_production: full interval if Filler operating, 0 if not
        is_operating = (self.filler_state == STATE_OPERATING)
        operating_minutes = interval_minutes if is_operating else 0.0
        
        success_count = 0
        
        for eq_name, data in self.equipment_data.items():
            try:
                # Calculate bottle delta
                current_bottles = data["bottles"]
                baseline = data["baseline_bottles"] if data["baseline_bottles"] is not None else current_bottles
                bottle_delta = max(0, current_bottles - baseline)
                
                # Get speed
                machine_speed = data["speed"]
                
                log.info(f"  [{eq_name}] current={current_bottles}, baseline={baseline}, delta={bottle_delta}, speed={machine_speed:.2f}, operating_mins={operating_minutes:.2f}")
                
                # Build record - only columns that exist in f_krones_oee_performance
                # Columns: performance_id (auto), equipment_id, line_id, batch_start, batch_end,
                #          planned_production_time, machine_rated_speed, good_units_output,
                #          not_scheduled, cleaning_in_place, external_cleaning, change_over,
                #          line_issue, external_cause, planned_maintenance, randd_trials,
                #          others, created_at (auto), updated_at (auto), operating_hours_production
                record_data = {
                    'equipment_id': data["equipment_id"],
                    'line_id': data["line_id"],
                    'batch_start': self.last_tracking_time,
                    'batch_end': current_time,
                    'machine_rated_speed': Decimal(str(machine_speed)),
                    'good_units_output': bottle_delta,
                    'operating_hours_production': Decimal(str(operating_minutes))
                }
                
                # Update baseline for next interval
                data["baseline_bottles"] = current_bottles
                
                # Insert via queue or directly
                if self.oee_queue:
                    queue_item = {
                        'table_name': self.table_name,
                        'data': record_data,
                        'callback': {
                            'equipment_code': eq_name,
                            'bottle_delta': bottle_delta,
                            'machine_speed': machine_speed,
                            'operating_minutes': operating_minutes,
                            'record_inserted_signal': self.record_inserted
                        }
                    }
                    await self.oee_queue.put(('performance', queue_item))
                    success_count += 1
                else:
                    success, perf_id = await insert_oee_performance_record(
                        self.db_config, self.table_name, record_data
                    )
                    if success:
                        success_count += 1
                        self.record_inserted.emit(eq_name, bottle_delta, machine_speed, operating_minutes, perf_id)
            
            except Exception as e:
                log.exception(f"  [{eq_name}] Error: {e}")
                self.error_count += 1
        
        self.insert_count += success_count
        log.info(f"[SUCCESS] Inserted {success_count}/{len(EQUIPMENT_CONFIG)} performance records")
    
    def get_statistics(self):
        """Get handler statistics"""
        return {
            'insert_count': self.insert_count,
            'error_count': self.error_count,
            'filler_state': self.filler_state,
            'monitoring_started': self.monitoring_started
        }


class OEEPerformanceSubHandler(BaseSubHandler):
    """Subscription handler for OEE Performance tags"""
    
    def __init__(self, performance_handler, node_tag_map):
        super().__init__()
        self.performance_handler = performance_handler
        self.node_tag_map = node_tag_map
        log.info(f"OEEPerformanceSubHandler initialized with {len(node_tag_map)} tags")
    
    async def datachange_notification(self, node, val, data):
        try:
            node_id = node.nodeid.to_string()
            tag_name = self.node_tag_map.get(node_id)
            
            if tag_name is None:
                log.debug(f"Unknown node_id: {node_id}")
                return
            
            timestamp = data.monitored_item.Value.SourceTimestamp or data.monitored_item.Value.ServerTimestamp or datetime.now()
            
            log.debug(f"[PERF] Tag change: {tag_name} = {val}")
            
            await self.performance_handler.handle_tag_data_change(tag_name, val, timestamp)
        except Exception as e:
            log.exception(f"Error in datachange_notification: {e}")
