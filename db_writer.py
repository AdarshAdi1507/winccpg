import asyncio
from logger import get_logger
from db_async import async_executemany

log = get_logger("DB_WRITER")

BATCH_SIZE = 20          # small for testing
FLUSH_INTERVAL = 2.0     # seconds


async def db_writer(queue: asyncio.Queue, db_config, record_callback=None):
    """
    Database writer that continuously saves data from queue
    db_config: dict with pg_host, pg_port, pg_user, pg_password, pg_database, pg_table
    record_callback: optional callback function(count) called after each batch
    """
    log.info("DB writer started")

    batch = []
    last_flush = asyncio.get_event_loop().time()
    total_records = 0

    while True:
        try:
            timeout = FLUSH_INTERVAL - (
                asyncio.get_event_loop().time() - last_flush
            )
            if timeout < 0:
                timeout = 0.1

            try:
                item = await asyncio.wait_for(queue.get(), timeout)
                batch.append(item)
            except asyncio.TimeoutError:
                pass  # time-based flush

            # flush conditions
            if batch and (
                len(batch) >= BATCH_SIZE
                or asyncio.get_event_loop().time() - last_flush >= FLUSH_INTERVAL
            ):
                log.info(f"Flushing {len(batch)} records to DB")

                try:
                    # Prepare data for batch insert
                    insert_query = f"""
                        INSERT INTO {db_config['pg_table']}
                        (node_id, browse_name, value, source_timestamp, server_timestamp)
                        VALUES ($1, $2, $3, $4, $5)
                    """
                    
                    params_list = [
                        (
                            r["node_id"],
                            r["browse_name"],
                            r["value"],
                            r["source_timestamp"],
                            r["server_timestamp"]
                        )
                        for r in batch
                    ]

                    # Execute batch insert using async pool
                    await async_executemany(insert_query, params_list)

                    total_records += len(batch)
                    log.info(f"DB insert successful. Total records: {total_records}")
                    
                    # Call callback to update UI
                    if record_callback:
                        record_callback(total_records)
                    
                    batch.clear()
                    last_flush = asyncio.get_event_loop().time()
                
                except Exception as e:
                    log.exception(f" DB batch insert failed: {e}")
                    # Clear batch to avoid retrying bad data
                    batch.clear()
                    last_flush = asyncio.get_event_loop().time()

        except Exception:
            log.exception("DB writer crashed, retrying...")
            await asyncio.sleep(2)
