"""Database operations for Performance Operating Hours"""
from logger import get_logger
from db_async import async_execute

log = get_logger("PERF_OPERATING_HOURS_DB")


async def add_performance_operating_hours_column_if_not_exists(config, table_name="f_krones_oee_performance"):
    """
    Add operating_hours_production column to performance table if it doesn't exist.
    
    Args:
        config: Database configuration
        table_name: Target table name
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        # Check if column exists
        check_query = f"""
        SELECT column_name 
        FROM information_schema.columns 
        WHERE table_name = '{table_name}' 
        AND column_name = 'operating_hours_production';
        """
        
        from db_async import async_fetchval
        exists = await async_fetchval(check_query)
        
        if exists:
            log.info(f"Column 'operating_hours_production' already exists in {table_name}")
            return True
        
        # Add column
        alter_query = f"""
        ALTER TABLE {table_name} 
        ADD COLUMN operating_hours_production NUMERIC(10,2) DEFAULT 0;
        """
        
        await async_execute(alter_query)
        log.info(f"Column 'operating_hours_production' added to {table_name}")
        
        # Add comment
        comment_query = f"""
        COMMENT ON COLUMN {table_name}.operating_hours_production 
        IS 'Operating hours in minutes when machine was in Operating state (128). 0 during operation, actual hours on exit.';
        """
        await async_execute(comment_query)
        
        return True
        
    except Exception as e:
        log.exception(f"Failed to add operating_hours_production column to {table_name}: {e}")
        return False
