# OPC UA
OPC_UA_URL = "opc.tcp://192.168.5.11:4862"

# PostgreSQL - Change PG_HOST to remote machine IP
PG_HOST = "localhost"  # <-- CHANGE THIS TO YOUR POSTGRESQL SERVER IP
PG_PORT = 5432
PG_USER = "postgres"
PG_PASSWORD = "123456789"

# Default database & table
PG_DATABASE = "opcua_data"
PG_TABLE = "opcua_live_data"

# Tag filter
TAG_PREFIX = "MBPCL"