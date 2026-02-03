"""Async database operations for OEE Availability - now using native async"""
from datetime import datetime
from logger import get_logger
from .oee_db import (
    create_oee_availability_table_if_not_exists,
    insert_oee_availability_record,
    get_oee_availability_history,
)

log = get_logger("OEE_DB_ASYNC")

# All functions are now natively async in oee_db.py, so we just re-export them
# This file is kept for backward compatibility

__all__ = [
    'create_oee_availability_table_if_not_exists',
    'insert_oee_availability_record',
    'get_oee_availability_history',
]
