"""Database operations for OEE Downtime Tracking"""
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_fetchrow, async_fetch, async_fetchval

log = get_logger("OEE_DOWNTIME_DB")


async def create_downtime_columns_if_not_exist(config, table_name="f_krones_oee_availability_wincc"):
    """
    Add the 3 additional columns (downtime_start, downtime_end, state_code) to the table if they don't exist - fully async.
    """
    try:
        # Check and add downtime_start column
        exists = await async_fetchval(
            f"SELECT column_name FROM information_schema.columns WHERE table_name = $1 AND column_name = 'downtime_start';",
            table_name
        )
        if not exists:
            await async_execute(f"ALTER TABLE {table_name} ADD COLUMN downtime_start TIMESTAMP WITHOUT TIME ZONE;")
            log.info(f"Added 'downtime_start' column to {table_name}")
        
        # Check and add downtime_end column
        exists = await async_fetchval(
            f"SELECT column_name FROM information_schema.columns WHERE table_name = $1 AND column_name = 'downtime_end';",
            table_name
        )
        if not exists:
            await async_execute(f"ALTER TABLE {table_name} ADD COLUMN downtime_end TIMESTAMP WITHOUT TIME ZONE;")
            log.info(f"Added 'downtime_end' column to {table_name}")
        
        # Check and add state_code column
        exists = await async_fetchval(
            f"SELECT column_name FROM information_schema.columns WHERE table_name = $1 AND column_name = 'state_code';",
            table_name
        )
        if not exists:
            await async_execute(f"ALTER TABLE {table_name} ADD COLUMN state_code INTEGER;")
            log.info(f"Added 'state_code' column to {table_name}")
        
        log.info(f"Downtime columns verified/added for table '{table_name}'")
        return True
        
    except Exception as e:
        log.exception(f"Failed to add downtime columns: {e}")
        return False


async def insert_downtime_record(config, table_name, record_data):
    """
    Insert a downtime record into the OEE availability table - fully async.
    
    Args:
        config: Database configuration dict
        table_name: Target table name
        record_data: Dict containing column names and values to insert
        
    Returns:
        tuple: (success: bool, availability_id: int or None)
    """
    try:
        # Build dynamic INSERT query based on provided columns
        columns = list(record_data.keys())
        placeholders = [f"${i+1}" for i in range(len(columns))]
        values = list(record_data.values())
        
        # Add created_at and updated_at
        current_time = datetime.now()
        columns.extend(['created_at', 'updated_at'])
        placeholders.extend([f"${len(columns)-1}", f"${len(columns)}"])
        values.extend([current_time, current_time])
        
        insert_query = f"""
        INSERT INTO {table_name} ({', '.join(columns)})
        VALUES ({', '.join(placeholders)})
        RETURNING availability_id;
        """
        
        log.debug(f"Executing INSERT: columns={columns}")
        log.debug(f"Values: {values}")
        
        result = await async_fetchrow(insert_query, *values)
        availability_id = result['availability_id']
        
        log.info(f"[DB_INSERT] Downtime record inserted successfully: availability_id={availability_id}")
        
        return True, availability_id
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert downtime record: {e}")
        return False, None


async def insert_production_start(config, table_name, record_data):
    """
    Insert a production start record into the OEE availability table - fully async.
    Called when machine enters Production state (state_code = 1).
    
    Args:
        config: Database configuration dict
        table_name: Target table name
        record_data: Dict containing line_id, equipment_id, batch_start, state_code
        
    Returns:
        tuple: (success: bool, availability_id: int or None)
    """
    try:
        # Build dynamic INSERT query based on provided columns
        columns = list(record_data.keys())
        placeholders = [f"${i+1}" for i in range(len(columns))]
        values = list(record_data.values())
        
        # Add created_at and updated_at
        current_time = datetime.now()
        columns.extend(['created_at', 'updated_at'])
        placeholders.extend([f"${len(columns)-1}", f"${len(columns)}"])
        values.extend([current_time, current_time])
        
        insert_query = f"""
        INSERT INTO {table_name} ({', '.join(columns)})
        VALUES ({', '.join(placeholders)})
        RETURNING availability_id;
        """
        
        log.debug(f"Executing INSERT for production start: columns={columns}")
        log.debug(f"Values: {values}")
        
        result = await async_fetchrow(insert_query, *values)
        availability_id = result['availability_id']
        
        log.info(f"[DB_INSERT] Production start record inserted: availability_id={availability_id}")
        
        return True, availability_id
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert production start record: {e}")
        return False, None


async def update_production_end(config, table_name, availability_id, batch_end):
    """
    Update a production record with batch_end time - fully async.
    Called when machine exits Production state (state_code = 1).
    
    Args:
        config: Database configuration dict
        table_name: Target table name
        availability_id: The ID of the production record to update
        batch_end: Timestamp when production ended
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        update_query = f"""
        UPDATE {table_name}
        SET batch_end = $1, updated_at = $2
        WHERE availability_id = $3;
        """
        
        current_time = datetime.now()
        result = await async_execute(update_query, batch_end, current_time, availability_id)
        
        # asyncpg returns command tag like "UPDATE 1"
        if "UPDATE" in result:
            log.info(f"[DB_UPDATE] Production end updated: availability_id={availability_id}, batch_end={batch_end}")
            return True
        else:
            log.warning(f"[DB_UPDATE] No rows updated for availability_id={availability_id}")
            return False
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to update production end: {e}")
        return False


async def get_downtime_history(config, table_name, equipment_id=None, limit=100):
    """
    Get recent downtime records - fully async.
    
    Args:
        config: Database configuration dict
        table_name: Target table name
        equipment_id: Optional filter by equipment_id
        limit: Maximum number of records to return
        
    Returns:
        list: List of record dicts
    """
    try:
        # Check if downtime columns exist before querying
        exists = await async_fetchval(
            f"SELECT column_name FROM information_schema.columns WHERE table_name = $1 AND column_name = 'downtime_start';",
            table_name
        )
        if not exists:
            # Downtime columns don't exist yet - return empty list
            log.info(f"Downtime columns not yet created in {table_name}, returning empty history")
            return []
        
        if equipment_id:
            query = f"""
            SELECT availability_id, line_id, equipment_id, batch_start, batch_end,
                   cleaning_in_place, change_over, line_issue,
                   planned_maintenance, others,
                   downtime_start, downtime_end, state_code,
                   created_at, updated_at
            FROM {table_name}
            WHERE equipment_id = $1 AND state_code IS NOT NULL
            ORDER BY created_at DESC
            LIMIT $2;
            """
            results = await async_fetch(query, equipment_id, limit)
        else:
            query = f"""
            SELECT availability_id, line_id, equipment_id, batch_start, batch_end,
                   cleaning_in_place, change_over, line_issue,
                   planned_maintenance, others,
                   downtime_start, downtime_end, state_code,
                   created_at, updated_at
            FROM {table_name}
            WHERE state_code IS NOT NULL
            ORDER BY created_at DESC
            LIMIT $1;
            """
            results = await async_fetch(query, limit)
        
        # Convert asyncpg Records to dicts
        return [dict(record) for record in results]
        
    except Exception as e:
        log.exception(f"Failed to get downtime history: {e}")
        return []
