"""
Centralized Async Database Module using asyncpg

This module provides:
- Async connection pool management
- Centralized database operations
- Automatic query format conversion (psycopg2 %s -> asyncpg $1)
- Connection lifecycle management

Usage:
    await init_async_pool(config)
    result = await async_execute(query, params)
    await close_async_pool()
"""

import asyncpg
from logger import get_logger

log = get_logger("DB_ASYNC")

# Global async connection pool
_async_pool = None


async def init_async_pool(pg_config, min_connections=5, max_connections=20):
    """
    Initialize the global async database connection pool.
    
    Args:
        pg_config: Dict with keys: pg_host, pg_port, pg_database, pg_user, pg_password
        min_connections: Minimum connections to keep in pool (default: 5)
        max_connections: Maximum connections pool can create (default: 20)
    """
    global _async_pool
    
    try:
        _async_pool = await asyncpg.create_pool(
            host=pg_config['pg_host'],
            port=pg_config['pg_port'],
            database=pg_config['pg_database'],
            user=pg_config['pg_user'],
            password=pg_config['pg_password'],
            min_size=min_connections,
            max_size=max_connections,
            command_timeout=60
        )
        log.info(f"Async connection pool initialized: min={min_connections}, max={max_connections}")
        return _async_pool
    except Exception as e:
        log.exception(f"Failed to initialize async connection pool: {e}")
        raise


def convert_query_to_asyncpg(query, params=None):
    """
    Convert psycopg2-style query (%s) to asyncpg-style ($1, $2, ...).
    
    Args:
        query: SQL query string with %s placeholders
        params: Optional tuple/list of parameters
        
    Returns:
        tuple: (converted_query, params)
    """
    if '%s' not in query:
        return query, params
    
    # Count placeholders
    placeholder_count = query.count('%s')
    
    # Replace %s with $1, $2, $3, etc.
    converted_query = query
    for i in range(1, placeholder_count + 1):
        converted_query = converted_query.replace('%s', f'${i}', 1)
    
    return converted_query, params


async def async_execute(query, *params):
    """
    Execute a query that doesn't return results (INSERT, UPDATE, DELETE).
    Automatically converts psycopg2 format to asyncpg format.
    
    Args:
        query: SQL query string
        *params: Query parameters
        
    Returns:
        str: Command status (e.g., "INSERT 0 1")
        
    Raises:
        RuntimeError: If pool not initialized
        Exception: Database errors
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    # Convert query format
    converted_query, converted_params = convert_query_to_asyncpg(query, params)
    
    async with _async_pool.acquire() as conn:
        try:
            if converted_params:
                result = await conn.execute(converted_query, *converted_params)
            else:
                result = await conn.execute(converted_query)
            return result
        except Exception as e:
            log.exception(f"Query execution failed: {query[:100]}...")
            raise


async def async_fetch(query, *params):
    """
    Execute a query and fetch all results.
    Automatically converts psycopg2 format to asyncpg format.
    
    Args:
        query: SQL query string
        *params: Query parameters
        
    Returns:
        list: List of Record objects (dict-like)
        
    Raises:
        RuntimeError: If pool not initialized
        Exception: Database errors
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    # Convert query format
    converted_query, converted_params = convert_query_to_asyncpg(query, params)
    
    async with _async_pool.acquire() as conn:
        try:
            if converted_params:
                result = await conn.fetch(converted_query, *converted_params)
            else:
                result = await conn.fetch(converted_query)
            return result
        except Exception as e:
            log.exception(f"Query fetch failed: {query[:100]}...")
            raise


async def async_fetchrow(query, *params):
    """
    Execute a query and fetch one row.
    Automatically converts psycopg2 format to asyncpg format.
    
    Args:
        query: SQL query string
        *params: Query parameters
        
    Returns:
        Record: Single row record (dict-like) or None
        
    Raises:
        RuntimeError: If pool not initialized
        Exception: Database errors
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    # Convert query format
    converted_query, converted_params = convert_query_to_asyncpg(query, params)
    
    async with _async_pool.acquire() as conn:
        try:
            if converted_params:
                result = await conn.fetchrow(converted_query, *converted_params)
            else:
                result = await conn.fetchrow(converted_query)
            return result
        except Exception as e:
            log.exception(f"Query fetchrow failed: {query[:100]}...")
            raise


async def async_fetchval(query, *params, column=0):
    """
    Execute a query and fetch a single value.
    Automatically converts psycopg2 format to asyncpg format.
    
    Args:
        query: SQL query string
        *params: Query parameters
        column: Column index to fetch (default: 0)
        
    Returns:
        Any: Single value or None
        
    Raises:
        RuntimeError: If pool not initialized
        Exception: Database errors
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    # Convert query format
    converted_query, converted_params = convert_query_to_asyncpg(query, params)
    
    async with _async_pool.acquire() as conn:
        try:
            if converted_params:
                result = await conn.fetchval(converted_query, *converted_params, column=column)
            else:
                result = await conn.fetchval(converted_query, column=column)
            return result
        except Exception as e:
            log.exception(f"Query fetchval failed: {query[:100]}...")
            raise


async def async_executemany(query, params_list):
    """
    Execute a query multiple times with different parameters (batch insert/update).
    Automatically converts psycopg2 format to asyncpg format.
    
    Args:
        query: SQL query string
        params_list: List of parameter tuples/lists
        
    Returns:
        None
        
    Raises:
        RuntimeError: If pool not initialized
        Exception: Database errors
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    # Convert query format
    converted_query, _ = convert_query_to_asyncpg(query, None)
    
    async with _async_pool.acquire() as conn:
        try:
            await conn.executemany(converted_query, params_list)
        except Exception as e:
            log.exception(f"Query executemany failed: {query[:100]}...")
            raise


async def get_async_connection():
    """
    Acquire a connection from the pool for manual transaction management.
    Remember to release it after use!
    
    Returns:
        asyncpg.Connection: Database connection
        
    Raises:
        RuntimeError: If pool not initialized
    """
    global _async_pool
    
    if _async_pool is None:
        raise RuntimeError("Async connection pool not initialized. Call init_async_pool() first.")
    
    return await _async_pool.acquire()


async def release_async_connection(conn):
    """
    Release a connection back to the pool.
    
    Args:
        conn: asyncpg.Connection to release
    """
    global _async_pool
    
    if _async_pool is None:
        log.warning("Async connection pool not initialized when releasing connection")
        return
    
    if conn is not None:
        await _async_pool.release(conn)


async def close_async_pool():
    """
    Close all connections in the async pool.
    Call this at application shutdown.
    """
    global _async_pool
    
    if _async_pool is not None:
        await _async_pool.close()
        _async_pool = None
        log.info("Async connection pool closed")


def get_pool_status():
    """
    Get current pool statistics.
    
    Returns:
        dict: Pool statistics or None if pool not initialized
    """
    global _async_pool
    
    if _async_pool is None:
        return None
    
    return {
        'size': _async_pool.get_size(),
        'min_size': _async_pool.get_min_size(),
        'max_size': _async_pool.get_max_size(),
        'free_connections': _async_pool.get_idle_size(),
    }
