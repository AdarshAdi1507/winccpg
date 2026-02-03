"""Database operations for fault monitoring"""
import asyncio
from logger import get_logger
from db_async import async_execute, async_fetch, async_fetchrow

log = get_logger("FAULT_DB")


async def create_fault_table_if_not_exists(config):
    """Create wincc_ingest_log table if it doesn't exist - fully async"""
    try:
        create_table_query = """
        CREATE TABLE IF NOT EXISTS public.wincc_ingest_log (
            id SERIAL PRIMARY KEY,
            equipment_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            event_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
        
        # Create index for better query performance
        create_index_query = """
        CREATE INDEX IF NOT EXISTS idx_wincc_ingest_log_equipment_timestamp 
        ON public.wincc_ingest_log (equipment_id, event_timestamp DESC);
        """
        
        await async_execute(create_table_query)
        await async_execute(create_index_query)
        
        log.info("wincc_ingest_log table created/verified with indexes")
        
    except Exception as e:
        log.exception(f"Failed to create fault table: {e}")


async def insert_fault_log(config, equipment_id, message_id):
    """Insert fault log into database - fully async"""
    try:
        log.info(f"Attempting to insert fault log: equipment_id={equipment_id}, message_id={message_id}")
        
        insert_query = """
        INSERT INTO wincc_ingest_log (equipment_id, message_id)
        VALUES ($1, $2);
        """
        
        await async_execute(insert_query, equipment_id, message_id)
        
        log.info(f"Fault log SUCCESSFULLY INSERTED to DB: equipment_id={equipment_id}, message_id={message_id}")
        
        return True
        
    except Exception as e:
        log.exception(f"FAILED to insert fault log: {e}")
        return False


async def get_fault_history(config, limit=100):
    """Get fault history from database - fully async"""
    try:
        query = """
        SELECT equipment_id, message_id, event_timestamp
        FROM wincc_ingest_log
        ORDER BY event_timestamp DESC
        LIMIT $1;
        """
        
        results = await async_fetch(query, limit)
        
        # Convert asyncpg Records to tuples for backward compatibility
        return [(record['equipment_id'], record['message_id'], record['event_timestamp']) 
                for record in results]
        
    except Exception as e:
        log.exception(f"Failed to get fault history: {e}")
        return []
