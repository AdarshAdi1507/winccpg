import asyncio
from logger import get_logger
from db_async import async_execute, async_fetch, async_fetchval

log = get_logger("DB")


async def create_database_if_not_exists(db_config):
    """
    Create database if it doesn't exist - now fully async.
    Uses asyncpg connection to 'postgres' database to check/create target database.
    """
    import asyncpg
    
    try:
        # Connect to default 'postgres' database to create our database
        conn = await asyncpg.connect(
            host=db_config['pg_host'],
            port=db_config['pg_port'],
            user=db_config['pg_user'],
            password=db_config['pg_password'],
            database='postgres'
        )

        # Check if database exists
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname=$1",
            db_config['pg_database']
        )

        if not exists:
            log.info(f"Database '{db_config['pg_database']}' not found. Creating...")
            # CREATE DATABASE cannot be executed in a transaction, so we use a separate connection
            await conn.execute(f"CREATE DATABASE {db_config['pg_database']}")
            log.info("Database created successfully")
        else:
            log.info(f"Database '{db_config['pg_database']}' already exists")

        await conn.close()

    except Exception as e:
        log.exception("Failed to create database")
        raise


async def get_db_connection(db_config):
    """
    Get an async database connection.
    Note: Use db_async module functions instead of direct connections.
    This is kept for backward compatibility but should be migrated.
    """
    import asyncpg
    
    try:
        conn = await asyncpg.connect(
            host=db_config['pg_host'],
            port=db_config['pg_port'],
            user=db_config['pg_user'],
            password=db_config['pg_password'],
            database=db_config['pg_database']
        )
        return conn
    except Exception:
        log.exception("Database connection failed")
        raise


async def create_table_if_not_exists(db_config):
    """
    Create table if it doesn't exist - now fully async.
    Creates indexes for better query performance.
    """
    CREATE_TABLE_SQL = f"""
    CREATE TABLE IF NOT EXISTS {db_config['pg_table']} (
        id SERIAL PRIMARY KEY,
        node_id TEXT NOT NULL,
        browse_name TEXT NOT NULL,
        value TEXT,
        source_timestamp TIMESTAMP,
        server_timestamp TIMESTAMP
    );
    """
    
    # Create index on timestamp for faster queries
    CREATE_INDEX_SQL = f"""
    CREATE INDEX IF NOT EXISTS idx_{db_config['pg_table']}_source_timestamp 
    ON {db_config['pg_table']} (source_timestamp DESC);
    """
    
    try:
        await async_execute(CREATE_TABLE_SQL)
        await async_execute(CREATE_INDEX_SQL)
        log.info(f"Table '{db_config['pg_table']}' created/verified successfully with indexes")
    except Exception as e:
        log.exception("Failed to create table")
        raise
