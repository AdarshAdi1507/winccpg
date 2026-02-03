import asyncio
from asyncua import ua
from logger import get_logger
import config

log = get_logger("OPCUA_BROWSER")

# Counter for tracking skipped tags
skipped_bad_status = 0
skipped_unreadable = 0
skipped_browse_error = 0
skipped_null_value = 0

# Batch size for concurrent operations
BATCH_SIZE = 50


async def browse_tags_fast(node, collected, seen_node_ids):
    """Recursively browse nodes using batch operations for speed.
    
    OPTIMIZED: Collects nodes first, then validates in batches.
    """
    global skipped_browse_error
    
    # Collect all candidate nodes first (without reading values)
    candidate_nodes = []
    await _collect_candidate_nodes(node, candidate_nodes, seen_node_ids)
    
    log.info(f"Found {len(candidate_nodes)} candidate tags, validating in batches...")
    
    # Validate in batches for speed
    for i in range(0, len(candidate_nodes), BATCH_SIZE):
        batch = candidate_nodes[i:i + BATCH_SIZE]
        await _validate_batch(batch, collected)
        # Yield control periodically to keep UI responsive
        await asyncio.sleep(0)


async def _collect_candidate_nodes(node, candidates, seen_node_ids):
    """Recursively collect candidate variable nodes without reading values."""
    global skipped_browse_error
    
    try:
        children = await node.get_children()
    except Exception as e:
        skipped_browse_error += 1
        return

    # Process children in parallel batches for speed
    tasks = []
    for child in children:
        tasks.append(_process_child_node(child, candidates, seen_node_ids))
    
    # Run in batches to avoid overwhelming the server
    for i in range(0, len(tasks), BATCH_SIZE):
        batch = tasks[i:i + BATCH_SIZE]
        await asyncio.gather(*batch, return_exceptions=True)


async def _process_child_node(child, candidates, seen_node_ids):
    """Process a single child node - collect if variable, recurse if object."""
    try:
        node_class = await child.read_node_class()
        
        if node_class == ua.NodeClass.Variable:
            browse_name_obj = await child.read_browse_name()
            browse_name = browse_name_obj.Name

            # Check prefix filter (empty prefix means include all)
            if config.TAG_PREFIX == "" or browse_name.startswith(config.TAG_PREFIX):
                node_id_str = child.nodeid.to_string()
                
                if node_id_str not in seen_node_ids:
                    seen_node_ids.add(node_id_str)
                    candidates.append({
                        "node": child,
                        "node_id": node_id_str,
                        "browse_name": browse_name
                    })
        
        # Recursively browse child nodes (for objects/folders)
        if node_class in (ua.NodeClass.Object, ua.NodeClass.Variable):
            await _collect_candidate_nodes(child, candidates, seen_node_ids)
            
    except Exception:
        pass  # Skip problematic nodes silently


async def _validate_batch(batch, collected):
    """Validate a batch of candidate nodes concurrently."""
    global skipped_bad_status, skipped_unreadable, skipped_null_value
    
    async def validate_one(candidate):
        try:
            data_value = await candidate["node"].read_data_value()
            
            # Check status code
            if not data_value.StatusCode.is_good():
                return ("bad_status", None)
            
            # Check if value is not None/null
            if data_value.Value.Value is None:
                return ("null_value", None)
            
            # Tag is valid
            return ("valid", {
                "node_id": candidate["node_id"],
                "browse_name": candidate["browse_name"]
            })
            
        except Exception:
            return ("unreadable", None)
    
    # Validate all in batch concurrently
    results = await asyncio.gather(*[validate_one(c) for c in batch], return_exceptions=True)
    
    for result in results:
        if isinstance(result, Exception):
            skipped_unreadable += 1
        elif result[0] == "valid":
            collected.append(result[1])
        elif result[0] == "bad_status":
            skipped_bad_status += 1
        elif result[0] == "null_value":
            skipped_null_value += 1
        elif result[0] == "unreadable":
            skipped_unreadable += 1


# Legacy function for compatibility
async def browse_tags(node, collected, seen_node_ids):
    """Recursively browse nodes, validating and collecting tags."""
    global skipped_browse_error
    try:
        children = await node.get_children()
    except Exception as e:
        skipped_browse_error += 1
        log.warning(f"Could not get children of node {node}, skipping: {e}")
        return

    for child in children:
        try:
            node_class = await child.read_node_class()
            
            if node_class == ua.NodeClass.Variable:
                browse_name_obj = await child.read_browse_name()
                browse_name = browse_name_obj.Name

                # Check prefix filter (empty prefix means include all)
                if config.TAG_PREFIX == "" or browse_name.startswith(config.TAG_PREFIX):
                    node_id_str = child.nodeid.to_string()
                    
                    if node_id_str not in seen_node_ids:
                        seen_node_ids.add(node_id_str)
                        await validate_and_add_tag(child, browse_name, node_id_str, collected)
            
            # Recursively browse child nodes (for objects/folders)
            if node_class in (ua.NodeClass.Object, ua.NodeClass.Variable):
                await browse_tags(child, collected, seen_node_ids)
                
        except Exception as e:
            log.debug(f"Error processing child node: {e}")
            continue


async def validate_and_add_tag(node, browse_name, node_id_str, collected):
    """Read a node's value to validate it and add it to the collected list.
    
    Only adds tags that have:
    1. Good status code
    2. Non-null value (actual data)
    """
    global skipped_bad_status, skipped_unreadable, skipped_null_value
    
    try:
        data_value = await node.read_data_value()
        
        # Check status code
        if not data_value.StatusCode.is_good():
            skipped_bad_status += 1
            log.debug(f"Skipping tag with bad status: {browse_name} - {data_value.StatusCode}")
            return
        
        # Check if value is not None/null
        if data_value.Value.Value is None:
            skipped_null_value += 1
            log.debug(f"Skipping tag with null value: {browse_name}")
            return
        
        # Tag is valid - add it
        collected.append({
            "node_id": node_id_str,
            "browse_name": browse_name
        })
        log.debug(f"Added valid tag: {browse_name} = {data_value.Value.Value}")
        
    except Exception as read_error:
        skipped_unreadable += 1
        log.debug(f"Skipping unreadable tag: {browse_name} - {read_error}")


async def get_all_tags(client, fast_mode=True):
    """Get all tags from the OPC UA server.
    
    Args:
        client: OPC UA client
        fast_mode: If True, use optimized batch browsing (default). 
                   If False, use legacy sequential browsing.
    """
    global skipped_bad_status, skipped_unreadable, skipped_browse_error, skipped_null_value
    
    # Reset counters
    skipped_bad_status = 0
    skipped_unreadable = 0
    skipped_browse_error = 0
    skipped_null_value = 0
    
    collected = []
    seen_node_ids = set()
    log.info("Browsing OPC UA server for tags...")
    
    if fast_mode:
        # Use optimized batch browsing
        await browse_tags_fast(client.nodes.objects, collected, seen_node_ids)
    else:
        # Use legacy sequential browsing
        await browse_tags(client.nodes.objects, collected, seen_node_ids)
    
    log.info(f" Total valid tags found: {len(collected)}")
    log.info(f" Skipped - Bad status: {skipped_bad_status}, Null value: {skipped_null_value}, Unreadable: {skipped_unreadable}, Browse errors: {skipped_browse_error}")
    
    return collected
