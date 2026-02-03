"""
Database operations for equipment speed tracking.
Handles table creation and record insertion for 1-minute speed monitoring.
"""

import asyncio
import asyncpg
from datetime import datetime
from logger import log


async def create_equipment_speed_table_if_not_exists(config):
    """
    Create the equipment speed table if it doesn't exist.
    
    Args:
        config: Configuration object with database connection details
    """
    table_name = "f_krones_equipment_speed"
    
    create_table_sql = f"""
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
    
    try:
        conn = await asyncpg.connect(
            host=config.PG_HOST,
            port=config.PG_PORT,
            user=config.PG_USER,
            password=config.PG_PASSWORD,
            database=config.PG_DATABASE
        )
        
        await conn.execute(create_table_sql)
        log.info(f"Equipment speed table '{table_name}' created or already exists.")
        
        await conn.close()
        
    except Exception as e:
        log.exception(f"Failed to create equipment speed table '{table_name}': {e}")
        raise


async def insert_equipment_speed_record(config, table_name, record_data):
    """
    Insert a new equipment speed record into the database.
    
    Args:
        config: Configuration object with database connection details
        table_name: Name of the table to insert into
        record_data: Dictionary with keys: filler, blow_molder, labeller, packer, palletizer
    
    Returns:
        int: ID of the inserted record, or None if insertion failed
    """
    insert_sql = f"""
    INSERT INTO {table_name} (
        filler,
        blow_molder,
        labeller,
        packer,
        palletizer,
        created_at,
        updated_at
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7)
    RETURNING id;
    """
    
    try:
        conn = await asyncpg.connect(
            host=config.PG_HOST,
            port=config.PG_PORT,
            user=config.PG_USER,
            password=config.PG_PASSWORD,
            database=config.PG_DATABASE
        )
        
        now = datetime.utcnow()
        
        record_id = await conn.fetchval(
            insert_sql,
            record_data.get('filler'),
            record_data.get('blow_molder'),
            record_data.get('labeller'),
            record_data.get('packer'),
            record_data.get('palletizer'),
            now,
            now
        )
        
        await conn.close()
        
        log.info(f"Inserted equipment speed record with ID {record_id}: {record_data}")
        return record_id
        
    except Exception as e:
        log.exception(f"Failed to insert equipment speed record: {e}")
        return None
