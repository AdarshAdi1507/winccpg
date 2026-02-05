"""Database operations for Equipment Status Tracking"""
from datetime import datetime
from logger import get_logger
from db_async import async_execute, async_executemany

log = get_logger("EQUIP_STATUS_DB")


async def create_equipment_status_table(table_name):
    """
    Create equipment status table if it doesn't exist.
    
    Args:
        table_name: Name of the table to create
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        create_table_query = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            equipment_id   BIGINT NOT NULL,
            equipment_name VARCHAR(64) NOT NULL,
            line_id BIGINT NOT NULL,
            start_time TIMESTAMP NOT NULL,
            end_time   TIMESTAMP NOT NULL,
            status_name VARCHAR(32) NOT NULL,
            status_code BIGINT NOT NULL
        );
        """
        
        await async_execute(create_table_query)
        log.info(f"Table {table_name} created or already exists")
        return True
        
    except Exception as e:
        log.exception(f"Failed to create table {table_name}: {e}")
        return False


async def insert_equipment_status_batch(table_name, records):
    """
    Insert multiple equipment status records in a single batch operation.
    
    Args:
        table_name: Target table name
        records: List of dicts, each containing:
            - equipment_id: int
            - equipment_name: str
            - line_id: int
            - start_time: datetime
            - end_time: datetime
            - status_name: str
            - status_code: int
            
    Returns:
        tuple: (success: bool, count: int)
    """
    if not records:
        log.warning("[DB] No records to insert")
        return False, 0
    
    try:
        # Build INSERT query
        insert_query = f"""
        INSERT INTO {table_name} 
        (equipment_id, equipment_name, line_id, start_time, end_time, status_name, status_code)
        VALUES ($1, $2, $3, $4, $5, $6, $7);
        """
        
        # Convert records to list of tuples
        params_list = []
        for record in records:
            params = (
                record['equipment_id'],
                record['equipment_name'],
                record['line_id'],
                record['start_time'],
                record['end_time'],
                record['status_name'],
                record['status_code']
            )
            params_list.append(params)
        
        log.info(f"[DB] Inserting {len(params_list)} equipment status records into {table_name}")
        log.debug(f"[DB] Sample record: {records[0] if records else 'None'}")
        
        # Execute batch insert
        await async_executemany(insert_query, params_list)
        
        log.info(f"[DB_INSERT] ✓ Successfully inserted {len(params_list)} equipment status records")
        
        return True, len(params_list)
        
    except Exception as e:
        log.exception(f"[DB_ERROR] ✗ Failed to insert equipment status records: {e}")
        log.error(f"[DB_ERROR] Table: {table_name}")
        log.error(f"[DB_ERROR] Record count: {len(records)}")
        if records:
            log.error(f"[DB_ERROR] First record: {records[0]}")
        return False, 0


async def insert_single_equipment_status(table_name, record):
    """
    Insert a single equipment status record.
    
    Args:
        table_name: Target table name
        record: Dict containing:
            - equipment_id: int
            - equipment_name: str
            - line_id: int
            - start_time: datetime
            - end_time: datetime
            - status_name: str
            - status_code: int
            
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        insert_query = f"""
        INSERT INTO {table_name} 
        (equipment_id, equipment_name, line_id, start_time, end_time, status_name, status_code)
        VALUES ($1, $2, $3, $4, $5, $6, $7);
        """
        
        await async_execute(
            insert_query,
            record['equipment_id'],
            record['equipment_name'],
            record['line_id'],
            record['start_time'],
            record['end_time'],
            record['status_name'],
            record['status_code']
        )
        
        log.info(f"[DB_INSERT] Equipment status record inserted: {record['equipment_name']} - {record['status_name']}")
        
        return True
        
    except Exception as e:
        log.exception(f"[DB_ERROR] Failed to insert equipment status record: {e}")
        return False
