"""Database operations for OEE Availability"""
import asyncio
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_fetchrow, async_fetch

log = get_logger("OEE_DB")


async def create_oee_availability_table_if_not_exists(config, table_name="f_krones_oee_availability_wincc"):
    """
    Create f_krones_oee_availability_wincc table if it doesn't exist - fully async.
    Note: In production, this table likely already exists. This is for development/testing.
    """
    try:
        create_table_query = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            availability_id BIGSERIAL PRIMARY KEY,
            line_id BIGINT NOT NULL,
            equipment_id BIGINT NOT NULL,
            batch_start TIMESTAMP NULL,
            batch_end TIMESTAMP NULL,
            downtime_start TIMESTAMP NULL,
            downtime_end TIMESTAMP NULL,
            cleaning_in_place NUMERIC(10,2) DEFAULT 0,
            change_over NUMERIC(10,2) DEFAULT 0,
            line_issue NUMERIC(10,2) DEFAULT 0,
            planned_maintenance NUMERIC(10,2) DEFAULT 0,
            others NUMERIC(10,2) DEFAULT 0,
            state_code INTEGER,
            created_at TIMESTAMP DEFAULT now(),
            updated_at TIMESTAMP DEFAULT now()
        );
        """
        
        # Create index for better query performance
        create_index_query = f"""
        CREATE INDEX IF NOT EXISTS idx_{table_name}_equipment_created 
        ON {table_name} (equipment_id, created_at DESC);
        """
        
        await async_execute(create_table_query)
        await async_execute(create_index_query)
        
        log.info(f"Table '{table_name}' created/verified successfully with indexes")
        return True
        
    except Exception as e:
        log.exception(f"Failed to create OEE availability table: {e}")
        return False


async def insert_oee_availability_record(config, table_name, record_data):
    """
    Insert a single OEE availability record into the database - fully async.
    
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
        
        log.debug(f"Executing INSERT: columns={columns}, values={values}")
        
        result = await async_fetchrow(insert_query, *values)
        availability_id = result['availability_id']
        
        log.info(f"[DB_INSERT] OEE availability record inserted successfully: availability_id={availability_id}")
        
        return True, availability_id
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert OEE availability record: {e}")
        return False, None


async def get_oee_availability_history(config, table_name, equipment_id=None, limit=100):
    """
    Get recent OEE availability records - fully async.
    
    Args:
        config: Database configuration dict
        table_name: Target table name
        equipment_id: Optional filter by equipment_id
        limit: Maximum number of records to return
        
    Returns:
        list: List of record dicts
    """
    try:
        if equipment_id:
            query = f"""
            SELECT availability_id, line_id, equipment_id, batch_start, batch_end,
                   downtime_start, downtime_end, cleaning_in_place, change_over,
                   line_issue, planned_maintenance, others, state_code,
                   created_at, updated_at
            FROM {table_name}
            WHERE equipment_id = $1
            ORDER BY created_at DESC
            LIMIT $2;
            """
            results = await async_fetch(query, equipment_id, limit)
        else:
            query = f"""
            SELECT availability_id, line_id, equipment_id, batch_start, batch_end,
                   downtime_start, downtime_end, cleaning_in_place, change_over,
                   line_issue, planned_maintenance, others, state_code,
                   created_at, updated_at
            FROM {table_name}
            ORDER BY created_at DESC
            LIMIT $1;
            """
            results = await async_fetch(query, limit)
        
        # Convert asyncpg Records to dicts
        return [dict(record) for record in results]
        
    except Exception as e:
        log.exception(f"Failed to get OEE availability history: {e}")
        return []
