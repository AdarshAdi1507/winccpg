"""
Database operations for Process Efficiency and Mechanical Efficiency tables.
Both tables track the same data - inserted simultaneously every 1 minute.
"""
import asyncpg
from logger import get_logger

log = get_logger("EFFICIENCY_DB")


async def create_efficiency_tables_if_not_exists(db_config):
    """
    Create both efficiency tables if they don't exist.
    Both tables have identical structure and data.
    """
    try:
        conn = await asyncpg.connect(
            host=db_config['pg_host'],
            port=db_config['pg_port'],
            user=db_config['pg_user'],
            password=db_config['pg_password'],
            database=db_config['pg_database']
        )
        
        # Create f_krones_process_efficiency table
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS f_krones_process_efficiency (
                id BIGSERIAL PRIMARY KEY,
                line_id BIGINT,
                equipment_id BIGINT,
                idle_time NUMERIC(10,2),
                line_speed NUMERIC(10,2),
                total_units_produced_bottles NUMERIC(12,2),
                created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
            )
        ''')
        
        # Create f_krones_mechanical_efficiency table
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS f_krones_mechanical_efficiency (
                id BIGSERIAL PRIMARY KEY,
                line_id BIGINT,
                equipment_id BIGINT,
                idle_time NUMERIC(10,2),
                line_speed NUMERIC(10,2),
                total_good_units_bottles NUMERIC(12,2),
                created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
            )
        ''')
        
        await conn.close()
        log.info("Efficiency tables created/verified successfully")
        return True
    
    except Exception as e:
        log.exception(f"Error creating efficiency tables: {e}")
        return False


async def insert_efficiency_records(db_config, record_data):
    """
    Insert the same data into BOTH efficiency tables simultaneously.
    
    Args:
        db_config: Database configuration
        record_data: Dictionary with keys:
            - line_id
            - equipment_id
            - idle_time
            - line_speed
            - bottle_delta (inserted as total_units_produced_bottles / total_good_units_bottles)
    
    Returns:
        (success, process_efficiency_id, mechanical_efficiency_id)
    """
    try:
        conn = await asyncpg.connect(
            host=db_config['pg_host'],
            port=db_config['pg_port'],
            user=db_config['pg_user'],
            password=db_config['pg_password'],
            database=db_config['pg_database']
        )
        
        # Insert into f_krones_process_efficiency
        process_record_id = await conn.fetchval('''
            INSERT INTO f_krones_process_efficiency (
                line_id, equipment_id, idle_time, line_speed, total_units_produced_bottles
            ) VALUES ($1, $2, $3, $4, $5)
            RETURNING id
        ''',
            record_data['line_id'],
            record_data['equipment_id'],
            record_data['idle_time'],
            record_data['line_speed'],
            record_data['bottle_delta']
        )
        
        # Insert into f_krones_mechanical_efficiency
        mechanical_record_id = await conn.fetchval('''
            INSERT INTO f_krones_mechanical_efficiency (
                line_id, equipment_id, idle_time, line_speed, total_good_units_bottles
            ) VALUES ($1, $2, $3, $4, $5)
            RETURNING id
        ''',
            record_data['line_id'],
            record_data['equipment_id'],
            record_data['idle_time'],
            record_data['line_speed'],
            record_data['bottle_delta']
        )
        
        await conn.close()
        
        log.info(f"Efficiency records inserted - Process ID: {process_record_id}, Mechanical ID: {mechanical_record_id}")
        return True, process_record_id, mechanical_record_id
    
    except Exception as e:
        log.exception(f"Error inserting efficiency records: {e}")
        return False, None, None
