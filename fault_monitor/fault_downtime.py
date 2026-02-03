"""
Fault Downtime Handler - Calculates downtime from fault events and inserts into OEE tables

This module is triggered when a fault clears (returns to 0) and:
1. Queries wincc_ingest_log for the first unresolved fault for the equipment
2. Calculates downtime duration in minutes
3. Inserts downtime records into both f_krones_oee_availability_wincc and f_krones_oee_performance tables
"""
import asyncio
import psycopg2
from datetime import datetime, timedelta
from logger import get_logger
from db_pool import get_connection, return_connection

log = get_logger("FAULT_DOWNTIME")


def _get_latest_fault_clearing_timestamp_sync(config, equipment_id):
    """Synchronous version - internal use only"""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        query = """
        SELECT event_timestamp
        FROM wincc_ingest_log
        WHERE equipment_id = %s
          AND message_id = 0
        ORDER BY event_timestamp DESC
        LIMIT 1;
        """
        
        cursor.execute(query, (equipment_id,))
        result = cursor.fetchone()
        
        cursor.close()
        
        if result:
            return result[0]
        else:
            return None
            
    except Exception as e:
        log.exception(f"Error getting latest fault clearing timestamp: {e}")
        return None
    finally:
        if conn is not None:
            return_connection(conn)


async def get_latest_fault_clearing_timestamp(config, equipment_id):
    """
    Get the timestamp of the most recent fault clearing (message_id=0) from database.
    This uses the database insertion time, not the OPC-UA timestamp.
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID
        
    Returns:
        datetime: Database timestamp of latest fault clearing, or None if not found
    """
    return await asyncio.to_thread(_get_latest_fault_clearing_timestamp_sync, config, equipment_id)


def get_latest_fault_clearing_timestamp_sync(config, equipment_id):
    """Synchronous version for backward compatibility"""
    return _get_latest_fault_clearing_timestamp_sync(config, equipment_id)


def _get_first_unresolved_fault_sync(config, equipment_id, clear_timestamp):
    """Synchronous version - internal use only"""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        # Step 1: Find the last fault clearing (message_id=0) before this one
        query_last_clear = """
        SELECT event_timestamp
        FROM wincc_ingest_log
        WHERE equipment_id = %s
          AND message_id = 0
          AND event_timestamp < %s
        ORDER BY event_timestamp DESC
        LIMIT 1;
        """
        
        cursor.execute(query_last_clear, (equipment_id, clear_timestamp))
        last_clear_result = cursor.fetchone()
        
        if last_clear_result:
            last_clear_time = last_clear_result[0]
            log.info(f"Found last fault clearing at {last_clear_time} for equipment {equipment_id}")
            
            # Step 2: Find the FIRST non-zero fault after that last clearing
            query_first_fault = """
            SELECT message_id, event_timestamp
            FROM wincc_ingest_log
            WHERE equipment_id = %s
              AND message_id != 0
              AND event_timestamp > %s
              AND event_timestamp < %s
            ORDER BY event_timestamp ASC
            LIMIT 1;
            """
            
            cursor.execute(query_first_fault, (equipment_id, last_clear_time, clear_timestamp))
        else:
            # No previous clearing found - get the first non-zero fault ever for this equipment
            log.info(f"No previous fault clearing found for equipment {equipment_id}, searching for first fault")
            query_first_fault = """
            SELECT message_id, event_timestamp
            FROM wincc_ingest_log
            WHERE equipment_id = %s
              AND message_id != 0
              AND event_timestamp < %s
            ORDER BY event_timestamp ASC
            LIMIT 1;
            """
            
            cursor.execute(query_first_fault, (equipment_id, clear_timestamp))
        
        fault_result = cursor.fetchone()
        
        cursor.close()
        
        if fault_result:
            message_id, fault_timestamp = fault_result
            log.info(f"Found first unresolved fault: equipment={equipment_id}, message_id={message_id}, timestamp={fault_timestamp}")
            return message_id, fault_timestamp
        else:
            log.warning(f"No unresolved fault found for equipment {equipment_id} before {clear_timestamp}")
            return None, None
            
    except Exception as e:
        log.exception(f"Error querying first unresolved fault: {e}")
        return None, None
    finally:
        if conn is not None:
            return_connection(conn)


async def get_first_unresolved_fault(config, equipment_id, clear_timestamp):
    """
    Get the FIRST non-zero fault event for this equipment that hasn't been cleared yet.
    
    Looks backwards from clear_timestamp to find the most recent fault sequence:
    - Finds the last zero (fault clearing) before the current clear
    - Returns the first non-zero fault after that last clearing
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID
        clear_timestamp: When the fault cleared (current event)
        
    Returns:
        tuple: (message_id, fault_timestamp) or (None, None) if not found
    """
    return await asyncio.to_thread(_get_first_unresolved_fault_sync, config, equipment_id, clear_timestamp)


def get_first_unresolved_fault_sync(config, equipment_id, clear_timestamp):
    """Synchronous version for backward compatibility"""
    return _get_first_unresolved_fault_sync(config, equipment_id, clear_timestamp)


def _check_downtime_already_recorded_sync(config, equipment_id, batch_start, batch_end):
    """Synchronous version - internal use only"""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        # Check in availability table
        query = """
        SELECT COUNT(*) 
        FROM f_krones_oee_availability_wincc
        WHERE equipment_id = %s
          AND batch_start = %s
          AND batch_end = %s
          AND line_issue IS NOT NULL
          AND line_issue > 0;
        """
        
        cursor.execute(query, (equipment_id, batch_start, batch_end))
        count = cursor.fetchone()[0]
        
        cursor.close()
        
        if count > 0:
            log.warning(f"Downtime already recorded for equipment {equipment_id} from {batch_start} to {batch_end}")
            return True
        
        return False
        
    except Exception as e:
        log.exception(f"Error checking duplicate downtime: {e}")
        # If check fails, assume not recorded to avoid data loss
        return False
    finally:
        if conn is not None:
            return_connection(conn)


async def check_downtime_already_recorded(config, equipment_id, batch_start, batch_end):
    """
    Check if a downtime record already exists for this time period in OEE tables.
    Prevents duplicate insertions after app restarts.
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID
        batch_start: Fault start time
        batch_end: Fault end time
        
    Returns:
        bool: True if already recorded, False otherwise
    """
    return await asyncio.to_thread(_check_downtime_already_recorded_sync, config, equipment_id, batch_start, batch_end)


def check_downtime_already_recorded_sync(config, equipment_id, batch_start, batch_end):
    """Synchronous version for backward compatibility"""
    return _check_downtime_already_recorded_sync(config, equipment_id, batch_start, batch_end)


def _insert_into_availability_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """Synchronous version - internal use only"""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        insert_query = """
        INSERT INTO f_krones_oee_availability_wincc (
            line_id,
            equipment_id,
            batch_start,
            batch_end,
            downtime_start,
            downtime_end,
            line_issue,
            cleaning_in_place,
            change_over,
            planned_maintenance,
            others
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING availability_id;
        """
        
        values = (
            1,                      # line_id = 1
            equipment_id,           # equipment_id from wincc_ingest_log
            batch_start,            # fault start time
            batch_end,              # fault end time
            batch_start,            # downtime_start = fault start time
            batch_end,              # downtime_end = fault end time
            line_issue_minutes,     # line_issue = downtime in minutes
            0, 0, 0, 0              # cleaning_in_place, change_over, planned_maintenance, others = 0
        )
        
        cursor.execute(insert_query, values)
        availability_id = cursor.fetchone()[0]
        conn.commit()
        
        log.info(f"[AVAILABILITY] Inserted downtime record: availability_id={availability_id}, equipment={equipment_id}, downtime={line_issue_minutes:.2f} min")
        
        cursor.close()
        
        return True
        
    except Exception as e:
        log.exception(f"[AVAILABILITY] Failed to insert downtime record: {e}")
        return False
    finally:
        if conn is not None:
            return_connection(conn)


async def insert_into_availability_table(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """
    Insert downtime record into f_krones_oee_availability_wincc table.
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID
        batch_start: Fault start timestamp
        batch_end: Fault end timestamp
        line_issue_minutes: Downtime duration in minutes
        
    Returns:
        bool: Success status
    """
    return await asyncio.to_thread(_insert_into_availability_table_sync, config, equipment_id, batch_start, batch_end, line_issue_minutes)


def insert_into_availability_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """Synchronous version for backward compatibility"""
    return _insert_into_availability_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes)


def _insert_into_performance_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """Synchronous version - internal use only"""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        insert_query = """
        INSERT INTO f_krones_oee_performance (
            equipment_id,
            line_id,
            batch_start,
            batch_end,
            planned_production_time,
            line_issue,
            machine_rated_speed,
            good_units_output,
            not_scheduled,
            cleaning_in_place,
            external_cleaning,
            change_over,
            external_cause,
            planned_maintenance,
            randd_trials,
            others
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING performance_id;
        """
        
        values = (
            equipment_id,           # equipment_id from wincc_ingest_log
            1,                      # line_id = 1
            batch_start,            # fault start time
            batch_end,              # fault end time
            0,                      # planned_production_time = 0
            line_issue_minutes,     # line_issue = downtime in minutes
            0, 0,                   # machine_rated_speed, good_units_output = 0
            0, 0, 0, 0, 0, 0, 0, 0  # All other downtime categories = 0
        )
        
        cursor.execute(insert_query, values)
        performance_id = cursor.fetchone()[0]
        conn.commit()
        
        log.info(f"[PERFORMANCE] Inserted downtime record: performance_id={performance_id}, equipment={equipment_id}, downtime={line_issue_minutes:.2f} min")
        
        cursor.close()
        
        return True
        
    except Exception as e:
        log.exception(f"[PERFORMANCE] Failed to insert downtime record: {e}")
        return False
    finally:
        if conn is not None:
            return_connection(conn)


async def insert_into_performance_table(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """
    Insert downtime record into f_krones_oee_performance table.
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID
        batch_start: Fault start timestamp
        batch_end: Fault end timestamp
        line_issue_minutes: Downtime duration in minutes
        
    Returns:
        bool: Success status
    """
    return await asyncio.to_thread(_insert_into_performance_table_sync, config, equipment_id, batch_start, batch_end, line_issue_minutes)


def insert_into_performance_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes):
    """Synchronous version for backward compatibility"""
    return _insert_into_performance_table_sync(config, equipment_id, batch_start, batch_end, line_issue_minutes)


async def _calculate_and_insert_downtime_async(config, equipment_id, clear_timestamp):
    """Async implementation of calculate_and_insert_downtime"""
    try:
        # Use current database timestamp instead of OPC-UA timestamp for queries
        # This ensures we can find fault records that were just inserted
        db_clear_timestamp = await get_latest_fault_clearing_timestamp(config, equipment_id)
        if db_clear_timestamp is None:
            log.warning(f"Cannot find fault clearing record in database for equipment {equipment_id}")
            return False, None
            
        log.info(f"===== Processing fault clearing for equipment {equipment_id} at {db_clear_timestamp} =====")
        
        # Step 1: Get the first unresolved fault for this equipment
        fault_code, fault_start_time = await get_first_unresolved_fault(config, equipment_id, db_clear_timestamp)
        
        if fault_code is None or fault_start_time is None:
            log.warning(f"Cannot calculate downtime - no unresolved fault found for equipment {equipment_id}")
            return False, None
        
        # Step 2: Calculate downtime in minutes
        time_delta = db_clear_timestamp - fault_start_time
        downtime_minutes = time_delta.total_seconds() / 60.0
        
        log.info(f"Calculated downtime: {downtime_minutes:.2f} minutes")
        log.info(f"  Fault started: {fault_start_time} (code: {fault_code})")
        log.info(f"  Fault cleared: {db_clear_timestamp}")
        
        # Sanity check: downtime should be positive and reasonable
        if downtime_minutes <= 0:
            log.error(f"Invalid downtime: {downtime_minutes} minutes (must be > 0)")
            return False, None
        
        if downtime_minutes > 1440:  # More than 24 hours
            log.warning(f"Unusually long downtime: {downtime_minutes:.2f} minutes (> 24 hours)")
        
        # Step 3: Check if already recorded (prevent duplicates)
        already_recorded = await check_downtime_already_recorded(config, equipment_id, fault_start_time, db_clear_timestamp)
        if already_recorded:
            log.info("Downtime already recorded - skipping insertion")
            return True, downtime_minutes
        
        # Step 4: Insert into f_krones_oee_availability_wincc
        availability_success = await insert_into_availability_table(
            config, equipment_id, fault_start_time, db_clear_timestamp, downtime_minutes
        )
        
        # Step 5: Insert into f_krones_oee_performance
        performance_success = await insert_into_performance_table(
            config, equipment_id, fault_start_time, db_clear_timestamp, downtime_minutes
        )
        
        if availability_success and performance_success:
            log.info(f"[SUCCESS] Successfully inserted downtime records for equipment {equipment_id}: {downtime_minutes:.2f} minutes")
            return True, downtime_minutes
        else:
            log.error(f"[FAILED] Failed to insert downtime records (availability={availability_success}, performance={performance_success})")
            return False, downtime_minutes
            
    except Exception as e:
        log.exception(f"Error calculating and inserting downtime: {e}")
        return False, None


async def calculate_and_insert_downtime(config, equipment_id, clear_timestamp):
    """
    Main function: Calculate downtime and insert into both OEE tables.
    
    This is called when a fault clears (message_id returns to 0).
    
    Args:
        config: Database configuration
        equipment_id: Equipment ID that cleared
        clear_timestamp: When the fault cleared (OPC-UA timestamp, not used for queries)
        
    Returns:
        tuple: (success: bool, downtime_minutes: float or None)
    """
    return await _calculate_and_insert_downtime_async(config, equipment_id, clear_timestamp)


def calculate_and_insert_downtime_sync(config, equipment_id, clear_timestamp):
    """Synchronous version for backward compatibility"""
    # Run the async version in a sync context - not recommended
    # This is only here for compatibility; callers should use the async version
    import asyncio
    try:
        loop = asyncio.get_running_loop()
        # We're already in an async context, so create_task
        raise RuntimeError("calculate_and_insert_downtime_sync called from async context - use async version instead")
    except RuntimeError:
        # No running loop, so we can create one
        return asyncio.run(_calculate_and_insert_downtime_async(config, equipment_id, clear_timestamp))
