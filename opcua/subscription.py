from logger import get_logger
from PySide6.QtCore import QObject, Signal

log = get_logger("OPCUA_SUBSCRIPTION")

class SubHandler(QObject):
    data_changed = Signal(str, str, object, object)  # node_id, browse_name, value, timestamp
    
    def __init__(self, queue, node_map, emit_to_ui=True):
        super().__init__()
        self.queue = queue
        self.node_map = node_map
        self.emit_to_ui = emit_to_ui

    def datachange_notification(self, node, val, data):
        try:
            node_id = node.nodeid.to_string()

            payload = {
                "node_id": node_id,
                "browse_name": self.node_map.get(node_id, "UNKNOWN"),
                "value": str(val),
                "source_timestamp": data.monitored_item.Value.SourceTimestamp,
                "server_timestamp": data.monitored_item.Value.ServerTimestamp,
            }

            self.queue.put_nowait(payload)
            
            # Emit signal for UI update
            if self.emit_to_ui:
                self.data_changed.emit(
                    node_id,
                    payload["browse_name"],
                    val,
                    data.monitored_item.Value.SourceTimestamp
                )

        except Exception:
            log.exception("Subscription callback error")
