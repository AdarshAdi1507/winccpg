"""Database operations for Time Quality tracking"""
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_fetchrow

log = get_logger("TIME_QUALITY_DB")


async def create_time_quality_table_if_not_exists(table_name):
    """
    Create the time quality table if it doesn't exist.
    
    Args:
        table_name: Name of the table to create (f_krones_time_quality_metrics)
    """
    try:
        create_table_query = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            record_id BIGSERIAL PRIMARY KEY,
            line_id BIGINT,
            equipment_id BIGINT,
            batch_start TIMESTAMP WITHOUT TIME ZONE,
            batch_end TIMESTAMP WITHOUT TIME ZONE,
            theoretical_available_time NUMERIC,
            planned_operating_time NUMERIC,
            planned_production_time NUMERIC,
            actual_operation_time NUMERIC,
            actual_production NUMERIC,
            total_good_count NUMERIC,
            qc_reject_count NUMERIC,
            quality_production NUMERIC,
            time_per_bottle NUMERIC,
            quality_operation_time NUMERIC,
            created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP
        );
        """
        
        await async_execute(create_table_query)
        log.info(f"[DB_INIT] Time quality table '{table_name}' created or already exists")
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to create time quality table '{table_name}': {e}")
        raise


async def insert_time_quality_record(config, table_name, record_data):
    """
    Insert time quality record into the database.
    
    Args:
        config: Database configuration dict
        table_name: Target table name (f_krones_time_quality)
        record_data: Dict with time quality data
        
    Returns:
        tuple: (success: bool, record_id: int or None)
    """
    try:
        # Add timestamps
        current_time = datetime.now()
        
        insert_query = f"""
        INSERT INTO {table_name} (
            line_id, equipment_id, batch_start, batch_end,
            theoretical_available_time, planned_operating_time, planned_production_time,
            actual_operation_time, actual_production, total_good_count,
            qc_reject_count, quality_production, time_per_bottle, quality_operation_time,
            created_at, updated_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16)
        RETURNING record_id;
        """
        
        result = await async_fetchrow(
            insert_query,
            record_data.get('line_id'),
            record_data.get('equipment_id'),
            record_data.get('batch_start'),
            record_data.get('batch_end'),
            record_data.get('theoretical_available_time'),
            record_data.get('planned_operating_time'),
            record_data.get('planned_production_time'),
            record_data.get('actual_operation_time'),
            record_data.get('actual_production'),
            record_data.get('total_good_count'),
            record_data.get('qc_reject_count'),
            record_data.get('quality_production'),
            record_data.get('time_per_bottle'),
            record_data.get('quality_operation_time'),
            current_time,
            current_time
        )
        
        record_id = result['record_id'] if result else None
        
        log.info(f"[DB_INSERT] Time quality record inserted: record_id={record_id}")
        
        return True, record_id
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert time quality record: {e}")
        return False, None
