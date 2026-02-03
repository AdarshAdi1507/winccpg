"""Database operations for Dashboard Subarea 13 (Filler Hourly Tracking)"""
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_fetchval, async_fetchrow

log = get_logger("DASHBOARD_SUBAREA13_DB")


async def create_dashboard_subarea13_table_if_not_exists():
    """Create f_krones_dashboard1_subarea13 table if it doesn't exist"""
    try:
        create_table_query = """
        CREATE TABLE IF NOT EXISTS f_krones_dashboard1_subarea13 (
            id BIGSERIAL PRIMARY KEY,
            line_id BIGINT,
            equipment_id BIGINT,
            batch_start TIMESTAMP,
            batch_end TIMESTAMP,
            theoretical_available_time NUMERIC(10,2),
            planned_operating_time NUMERIC(10,2),
            planned_production_time NUMERIC(10,2),
            actual_production NUMERIC(10,2),
            created_at TIMESTAMP DEFAULT now(),
            updated_at TIMESTAMP DEFAULT now()
        );
        """
        
        await async_execute(create_table_query)
        log.info(" Table f_krones_dashboard1_subarea13 verified/created")
        
        # Add indexes for better query performance
        index_query = """
        CREATE INDEX IF NOT EXISTS idx_dashboard_subarea13_batch_times 
        ON f_krones_dashboard1_subarea13(batch_start, batch_end);
        
        CREATE INDEX IF NOT EXISTS idx_dashboard_subarea13_equipment 
        ON f_krones_dashboard1_subarea13(line_id, equipment_id);
        """
        
        await async_execute(index_query)
        log.info(" Indexes created for f_krones_dashboard1_subarea13")
        
        return True
        
    except Exception as e:
        log.exception(f"Failed to create dashboard_subarea13 table: {e}")
        return False


async def insert_dashboard_subarea13_record(record_data):
    """
    Insert a dashboard subarea13 record.
    
    Args:
        record_data: Dict with keys:
            - line_id
            - equipment_id
            - batch_start
            - batch_end
            - theoretical_available_time
            - actual_production
            
    Returns:
        tuple: (success: bool, record_id: int or None)
    """
    try:
        insert_query = """
        INSERT INTO f_krones_dashboard1_subarea13 
        (line_id, equipment_id, batch_start, batch_end, 
         theoretical_available_time, planned_operating_time, 
         planned_production_time, actual_production, 
         created_at, updated_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        RETURNING id;
        """
        
        current_time = datetime.now()
        
        result = await async_fetchrow(
            insert_query,
            record_data['line_id'],
            record_data['equipment_id'],
            record_data['batch_start'],
            record_data['batch_end'],
            record_data.get('theoretical_available_time'),
            None,  # planned_operating_time
            None,  # planned_production_time
            record_data.get('actual_production'),
            current_time,
            current_time
        )
        
        record_id = result['id']
        
        log.info(f"Dashboard Subarea13 record inserted: id={record_id}, "
                f"bottles={record_data.get('actual_production')}, "
                f"hours={record_data.get('theoretical_available_time')}")
        
        return True, record_id
        
    except Exception as e:
        log.exception(f"Failed to insert dashboard subarea13 record: {e}")
        return False, None


async def get_dashboard_subarea13_history(limit=100):
    """Get recent dashboard subarea13 records"""
    try:
        from db_async import async_fetch
        
        query = """
        SELECT id, line_id, equipment_id, batch_start, batch_end,
               theoretical_available_time, planned_operating_time,
               planned_production_time, actual_production,
               created_at, updated_at
        FROM f_krones_dashboard1_subarea13
        ORDER BY batch_end DESC
        LIMIT $1;
        """
        
        records = await async_fetch(query, limit)
        return records
        
    except Exception as e:
        log.exception(f"Failed to get dashboard subarea13 history: {e}")
        return []
