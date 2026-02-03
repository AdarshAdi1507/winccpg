"""
Database Connection Pool Manager

Provides a singleton connection pool to avoid creating new connections for each operation.
This significantly improves performance by reusing connections across the application.
"""

from psycopg2 import pool
from logger import get_logger

log = get_logger("DB_POOL")

# Global connection pool instance
_connection_pool = None


def init_pool(pg_config, min_connections=5, max_connections=20):
    """
    Initialize the global database connection pool.
    
    Call this once at application startup with your database configuration.
    
    Args:
        pg_config: Dict with keys: pg_host, pg_port, pg_database, pg_user, pg_password
        min_connections: Minimum connections to keep in pool (default: 5)
        max_connections: Maximum connections pool can create (default: 20)
    """
    global _connection_pool
    
    try:
        _connection_pool = pool.SimpleConnectionPool(
            min_connections,
            max_connections,
            host=pg_config['pg_host'],
            port=pg_config['pg_port'],
            database=pg_config['pg_database'],
            user=pg_config['pg_user'],
            password=pg_config['pg_password']
        )
        log.info(f"Connection pool initialized: min={min_connections}, max={max_connections}")
    except Exception as e:
        log.exception(f"Failed to initialize connection pool: {e}")
        raise


def get_connection():
    """
    Get a connection from the pool.
    
    Returns:
        psycopg2 connection object
        
    Raises:
        RuntimeError: If pool not initialized
        pool.PoolError: If no connections available
    """
    global _connection_pool
    
    if _connection_pool is None:
        raise RuntimeError("Connection pool not initialized. Call init_pool() first.")
    
    return _connection_pool.getconn()


def return_connection(conn):
    """
    Return a connection to the pool.
    
    Args:
        conn: The psycopg2 connection to return
    """
    global _connection_pool
    
    if _connection_pool is None:
        log.warning("Connection pool not initialized when returning connection")
        return
    
    if conn is not None:
        _connection_pool.putconn(conn)


def close_all_pools():
    """
    Close all connections in the pool.
    Call this at application shutdown.
    """
    global _connection_pool
    
    if _connection_pool is not None:
        _connection_pool.closeall()
        _connection_pool = None
        log.info("Connection pool closed")
