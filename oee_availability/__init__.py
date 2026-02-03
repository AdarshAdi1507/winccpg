"""OEE Availability & Performance module - Dynamic tag-to-database mapping for OEE metrics"""

# Downtime tracking
from oee_availability.oee_downtime_handler import (
    OEEDowntimeHandler,
    OEEDowntimeSubHandler,
    STATE_UNDEFINED,
    STATE_PRODUCTION,
    STATE_STARTUP,
    STATE_RUNDOWN,
    STATE_CLEAN,
    STATE_CHANGEOVER,
    STATE_MAINTENANCE,
    STATE_BREAK,
    DOWNTIME_STATES,
    STATE_TO_COLUMN,
    STATE_DESCRIPTIONS,
)
from oee_availability.oee_downtime_db import (
    create_downtime_columns_if_not_exist,
    insert_downtime_record,
    get_downtime_history,
)

