"""Database operations for Equipment Speed tracking"""
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_fetchrow

log = get_logger("EQUIPMENT_SPEED_DB")


async def create_equipment_speed_table_if_not_exists(table_name):
    """
    Create the equipment speed table if it doesn't exist.
    
    Args:
        table_name: Name of the table to create (f_krones_equipment_speed)
    """
    try:
        create_table_query = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id SERIAL PRIMARY KEY,
            filler BIGINT,
            blow_molder BIGINT,
            labeller BIGINT,
            packer BIGINT,
            palletizer BIGINT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
        
        await async_execute(create_table_query)
        log.info(f"[DB_INIT] Equipment speed table '{table_name}' created or already exists")
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to create equipment speed table '{table_name}': {e}")
        raise


async def insert_equipment_speed_record(config, table_name, record_data):
    """
    Insert equipment speed record into the database.
    
    Args:
        config: Database configuration dict
        table_name: Target table name (f_krones_equipment_speed)
        record_data: Dict with equipment speeds
        
    Returns:
        tuple: (success: bool, record_id: int or None)
    """
    try:
        # Add timestamps
        current_time = datetime.now()
        
        insert_query = f"""
        INSERT INTO {table_name} (
            filler, blow_molder, labeller, packer, palletizer,
            created_at, updated_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        RETURNING id;
        """
        
        result = await async_fetchrow(
            insert_query,
            record_data['filler'],
            record_data['blow_molder'],
            record_data['labeller'],
            record_data['packer'],
            record_data['palletizer'],
            current_time,
            current_time
        )
        
        record_id = result['id'] if result else None
        
        log.info(f"[DB_INSERT] Equipment speed record inserted: id={record_id}")
        
        return True, record_id
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert equipment speed record: {e}")
        return False, None
