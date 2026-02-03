"""
Unified OEE Batch Writer

Handles batched database writes for all OEE modules:
- Availability
- Performance  
- Quality
- Downtime

This reduces database calls from hundreds per minute to dozens,
dramatically improving performance and UI responsiveness.
"""

import asyncio
from datetime import datetime
from logger import get_logger
from oee_availability.oee_db import insert_oee_availability_record
from oee_availability.oee_performance_db import insert_oee_performance_record
from oee_availability.oee_quality_db import insert_oee_quality_record
from oee_availability.oee_downtime_db import insert_downtime_record

log = get_logger("OEE_BATCH_WRITER")

# Batch configuration
BATCH_SIZE = 50              # Flush when 50 records accumulated across all types
FLUSH_INTERVAL = 3.0         # Or flush every 3 seconds
MAX_BATCH_SIZE_PER_TYPE = 100  # Max per OEE type


async def oee_batch_writer(queue: asyncio.Queue, config):
    """
    Unified batch writer for all OEE database operations.
    
    Collects OEE records from queue and writes them in batches,
    grouped by type (availability, performance, quality, downtime).
    
    Args:
        queue: asyncio.Queue containing OEE record messages
        config: Database configuration dict
    """
    log.info("OEE Batch Writer started")
    
    # Separate batches for each OEE type
    batches = {
        'availability': [],
        'performance': [],
        'quality': [],
        'downtime': []
    }
    
    last_flush = asyncio.get_event_loop().time()
    total_records = {
        'availability': 0,
        'performance': 0,
        'quality': 0,
        'downtime': 0
    }
    
    while True:
        try:
            # Calculate timeout for flush interval
            timeout = FLUSH_INTERVAL - (asyncio.get_event_loop().time() - last_flush)
            if timeout < 0:
                timeout = 0.1
            
            # Try to get item from queue with timeout
            try:
                item = await asyncio.wait_for(queue.get(), timeout)
                
                # Handle both tuple format (type, data) and dict format {'type': ..., 'data': ...}
                if isinstance(item, tuple) and len(item) == 2:
                    record_type, record_data = item
                    item = record_data  # Use the data part
                elif isinstance(item, dict):
                    record_type = item.get('type')
                else:
                    log.warning(f"Unknown item format: {type(item)}")
                    continue
                
                # Add to appropriate batch
                if record_type in batches:
                    batches[record_type].append(item)
                    log.debug(f"[QUEUE] Added {record_type} record to batch (total: {len(batches[record_type])})")
                else:
                    log.warning(f"Unknown OEE record type: {record_type}")
                    
            except asyncio.TimeoutError:
                pass  # Time-based flush
            
            # Calculate total pending records
            total_pending = sum(len(batch) for batch in batches.values())
            
            # Flush conditions: batch size reached OR time interval elapsed
            should_flush = (
                total_pending >= BATCH_SIZE or
                asyncio.get_event_loop().time() - last_flush >= FLUSH_INTERVAL
            )
            
            if should_flush and total_pending > 0:
                log.info(f"Flushing OEE batches: Avail={len(batches['availability'])}, "
                        f"Perf={len(batches['performance'])}, Qual={len(batches['quality'])}, "
                        f"Down={len(batches['downtime'])}")
                
                # Flush each type independently
                await _flush_availability_batch(batches['availability'], config, total_records)
                await _flush_performance_batch(batches['performance'], config, total_records)
                await _flush_quality_batch(batches['quality'], config, total_records)
                await _flush_downtime_batch(batches['downtime'], config, total_records)
                
                # Clear batches
                for batch_type in batches:
                    batches[batch_type].clear()
                
                last_flush = asyncio.get_event_loop().time()
                
        except Exception as e:
            log.exception(f"OEE Batch Writer error: {e}")
            await asyncio.sleep(2)


async def _flush_availability_batch(batch, config, total_records):
    """Flush availability records batch"""
    if not batch:
        return
    
    success_count = 0
    
    for item in batch:
        try:
            table_name = item.get('table_name', 'f_krones_oee_availability_wincc')
            record_data = item['data']
            callback = item.get('callback')  # Optional callback for UI update
            
            # Insert record
            success, availability_id = await insert_oee_availability_record(
                config, table_name, record_data
            )
            
            if success:
                success_count += 1
                total_records['availability'] += 1
                
                # Emit signal if callback info provided
                if callback:
                    try:
                        equipment_code = callback.get('equipment_code')
                        tag_name = callback.get('tag_name')
                        tag_value = callback.get('tag_value')
                        signal = callback.get('record_inserted_signal')
                        if signal:
                            signal.emit(equipment_code, tag_name, tag_value, availability_id)
                    except Exception as cb_error:
                        log.error(f"Availability callback error: {cb_error}")
            
        except Exception as e:
            log.error(f"Failed to insert availability record: {e}")
    
    if success_count > 0:
        log.info(f"[OK] Availability: {success_count}/{len(batch)} records inserted. Total: {total_records['availability']}")


async def _flush_performance_batch(batch, config, total_records):
    """Flush performance records batch"""
    if not batch:
        return
    
    success_count = 0
    
    for item in batch:
        try:
            table_name = item.get('table_name', 'f_krones_oee_performance')
            record_data = item['data']
            callback = item.get('callback')
            
            # Insert record
            success, performance_id = await insert_oee_performance_record(
                config, table_name, record_data
            )
            
            if success:
                success_count += 1
                total_records['performance'] += 1
                
                # Emit signal if callback info provided
                if callback:
                    try:
                        equipment_code = callback.get('equipment_code')
                        tag_name = callback.get('tag_name')
                        tag_value = callback.get('tag_value')
                        signal = callback.get('record_inserted_signal')
                        if signal:
                            signal.emit(equipment_code, tag_name, tag_value, performance_id)
                    except Exception as cb_error:
                        log.error(f"Performance callback error: {cb_error}")
            
        except Exception as e:
            log.error(f"Failed to insert performance record: {e}")
    
    if success_count > 0:
        log.info(f"[OK] Performance: {success_count}/{len(batch)} records inserted. Total: {total_records['performance']}")


async def _flush_quality_batch(batch, config, total_records):
    """Flush quality records batch"""
    if not batch:
        return
    
    success_count = 0
    
    for item in batch:
        try:
            table_name = item.get('table_name', 'f_krones_oee_quality')
            record_data = item['data']
            callback = item.get('callback')
            
            # Insert record
            success, quality_id = await insert_oee_quality_record(
                config, table_name, record_data
            )
            
            if success:
                success_count += 1
                total_records['quality'] += 1
                
                # Emit signal if callback info provided
                if callback:
                    try:
                        equipment_code = callback.get('equipment_code')
                        bottle_delta = callback.get('bottle_delta', 0)
                        signal = callback.get('record_inserted_signal')
                        if signal:
                            signal.emit(equipment_code, bottle_delta, quality_id)
                    except Exception as cb_error:
                        log.error(f"Quality callback error: {cb_error}")
            
        except Exception as e:
            log.error(f"Failed to insert quality record: {e}")
    
    if success_count > 0:
        log.info(f"[OK] Quality: {success_count}/{len(batch)} records inserted. Total: {total_records['quality']}")


async def _flush_downtime_batch(batch, config, total_records):
    """Flush downtime records batch"""
    if not batch:
        return
    
    success_count = 0
    
    for item in batch:
        try:
            table_name = item.get('table_name', 'f_krones_oee_availability_wincc')
            record_data = item['data']
            callback = item.get('callback')
            
            # Insert record
            success, availability_id = await insert_downtime_record(
                config, table_name, record_data
            )
            
            if success:
                success_count += 1
                total_records['downtime'] += 1
                
                # Emit signal if callback info provided
                if callback:
                    try:
                        state_code = callback.get('state_code')
                        duration_minutes = callback.get('duration_minutes')
                        signal = callback.get('downtime_recorded_signal')
                        if signal:
                            signal.emit(state_code, duration_minutes, availability_id)
                    except Exception as cb_error:
                        log.error(f"Downtime callback error: {cb_error}")
            
        except Exception as e:
            log.error(f"Failed to insert downtime record: {e}")
    
    if success_count > 0:
        log.info(f"[OK] Downtime: {success_count}/{len(batch)} records inserted. Total: {total_records['downtime']}")

