import sys
import asyncio
from asyncua import Client
from qasync import QEventLoop, asyncSlot
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer

from db import create_database_if_not_exists, create_table_if_not_exists
from db_async import init_async_pool, close_async_pool
from db_pool import init_pool, close_all_pools
from opcua.browser import get_all_tags
from opcua.subscription import SubHandler
from db_writer import db_writer
from oee_batch_writer import oee_batch_writer
from ui.main_window import MainWindow
from ui.config_window import ConfigWindow
from logger import get_logger
from ui.tag_search import filter_tags
from fault_monitor.fault_ui import FaultMonitorWindow
from fault_monitor.fault_handler import FaultMonitorHandler, FaultSubHandler
from fault_monitor.fault_db import create_fault_table_if_not_exists, get_fault_history
from oee_availability.oee_ui import OEEAvailabilityWindow
from oee_availability.oee_handler import OEEAvailabilityHandler, OEESubHandler
from oee_availability.oee_db import get_oee_availability_history
from oee_availability.oee_performance_handler import OEEPerformanceHandler, OEEPerformanceSubHandler
from oee_availability.oee_performance_db import get_oee_performance_history
from oee_availability.oee_quality_handler import OEEQualityHandler, OEEQualitySubHandler
from oee_availability.oee_quality_db import get_oee_quality_history
from oee_availability.oee_downtime_handler import OEEDowntimeHandler, OEEDowntimeSubHandler
from oee_availability.oee_downtime_db import get_downtime_history, create_downtime_columns_if_not_exist
from oee_availability.operating_hours_handler import OperatingHoursHandler, OperatingHoursSubHandler
from oee_availability.operating_hours_db import add_operating_hours_column_if_not_exists
from oee_availability.equipment_speed_handler import EquipmentSpeedHandler, EquipmentSpeedSubHandler
from oee_availability.equipment_speed_db import create_equipment_speed_table_if_not_exists
from oee_availability.performance_operating_hours_handler import PerformanceOperatingHoursHandler, PerformanceOperatingHoursSubHandler
from oee_availability.performance_operating_hours_db import add_performance_operating_hours_column_if_not_exists
from oee_availability.dashboard_subarea13_handler import DashboardSubarea13Handler, DashboardSubarea13SubHandler
from oee_availability.dashboard_subarea13_db import create_dashboard_subarea13_table_if_not_exists
from oee_availability.time_quality_handler import TimeQualityHandler, TimeQualitySubHandler
from oee_availability.time_quality_db import create_time_quality_table_if_not_exists
from oee_availability.efficiency_handler import EfficiencyHandler, EfficiencySubHandler
from oee_availability.efficiency_db import create_efficiency_tables_if_not_exists
from oee_availability.equipment_status_handler import EquipmentStatusHandler, EquipmentStatusSubHandler


log = get_logger("MAIN")


class App:
    def __init__(self):
        self.queue = asyncio.Queue()  # Main data queue
        self.oee_queue = asyncio.Queue()  # OaEE batch queue
        self.client = None
        self.subscription = None
        self.handler = None
        self.window = None
        self.config = None
        self.db_writer_task = None
        self.oee_batch_writer_task = None  # OEE batch writer task
        self.record_count = 0
        
        # Fault monitoring components
        self.fault_window = None
        self.fault_handler = None
        self.fault_subscription = None
        
        # OEE Availability monitoring components
        self.oee_window = None
        self.oee_handler = None
        self.oee_subscription = None
        
        # OEE Performance monitoring components
        self.oee_performance_handler = None
        self.oee_performance_subscription = None
        
        # OEE Quality monitoring components
        self.oee_quality_handler = None
        self.oee_quality_subscription = None
        
        # OEE Downtime monitoring components
        self.oee_downtime_handler = None
        self.oee_downtime_subscription = None
        
        # Operating Hours tracking components
        self.operating_hours_handler = None
        self.operating_hours_subscription = None
        
        # Performance Operating Hours tracking components
        self.performance_operating_hours_handler = None
        self.performance_operating_hours_subscription = None
        
        # Dashboard Subarea 13 components
        self.dashboard_subarea13_handler = None
        self.dashboard_subarea13_subscription = None
        
        # Equipment Speed tracking components
        self.equipment_speed_handler = None
        self.equipment_speed_subscription = None
        
        # Time Quality tracking components
        self.time_quality_handler = None
        self.time_quality_subscription = None
        
        # Efficiency tracking components
        self.efficiency_handler = None
        self.efficiency_subscription = None
        
        # Equipment Status tracking components
        self.equipment_status_handler = None
        self.equipment_status_subscription = None
    
    def update_record_count(self, count):
        """Callback from db_writer to update UI with record count"""
        self.record_count = count
        if self.window:
            self.window.set_saving_status(True, count)

    async def connect_and_start(self, config_data):
        """Connect to OPC UA and setup the main window"""
        try:
            self.config = config_data
            
            # Initialize ASYNC database connection pool (PRIMARY - for OEE modules)
            # Using larger pool for async operations (OEE, operating hours, performance)
            await init_async_pool(config_data, min_connections=3, max_connections=15)
            log.info("Async database pool initialized (3-15 connections)")
            
            # Initialize OLD SYNC pool (SECONDARY - only for fault_downtime module)
            # Using minimal pool since it's rarely used
            init_pool(config_data, min_connections=2, max_connections=5)
            log.info("Sync database pool initialized (2-5 connections) - for fault monitoring only")
            
            # Create database and table
            await create_database_if_not_exists(config_data)
            await create_table_if_not_exists(config_data)
            
            # Add operating_hours_production column to availability table if not exists
            await add_operating_hours_column_if_not_exists(config_data)
            
            # Add operating_hours_production column to performance table if not exists
            await add_performance_operating_hours_column_if_not_exists(config_data)
            
            # Create dashboard subarea13 table if not exists
            await create_dashboard_subarea13_table_if_not_exists()
            
            # Start OEE batch writer task
            if self.oee_batch_writer_task is None or self.oee_batch_writer_task.done():
                self.oee_batch_writer_task = asyncio.create_task(
                    oee_batch_writer(self.oee_queue, config_data)
                )
                log.info("OEE Batch Writer task started")
            
            # Connect to OPC UA
            self.client = Client(config_data['opcua_url'])
            # Set message size limits to avoid "request too large" error
            self.client.max_messagesize = 4194304  # 4MB
            self.client.max_chunkcount = 100
            await self.client.connect()
            log.info(f"Connected to OPC UA: {config_data['opcua_url']}")

            # Create and show main window with loading message
            self.window = MainWindow()
            self.window.show_loading_message("Loading tags, please wait...")
            self.window.show()
            
            # Get all tags (this can take time)
            tags = await get_all_tags(self.client)
            log.info(f"Retrieved {len(tags)} tags")
            
            # Load tags into window
            self.window.load_tags(tags)
            
            # Connect signals
            self.window.search_box.textChanged.connect(
                lambda text: self.window._populate_list(
                    filter_tags(self.window.all_tags, text)
                )
            )
            
            self.window.select_all_btn.clicked.connect(
                lambda: self.window.list_widget.selectAll()
            )
            
            self.window.save_btn.clicked.connect(self._start_subscription_slot)
            
            self.window.configure_requested.connect(self._reconfigure_slot)
            
            # Connect fault monitor button
            self.window.fault_monitor_btn.clicked.connect(self._open_fault_monitor)
            
            # Connect OEE availability monitor button
            self.window.oee_monitor_btn.clicked.connect(self._open_oee_monitor)
            
            return True
            
        except Exception as e:
            log.exception("Failed to connect")
            QMessageBox.critical(
                None,
                "Connection Failed",
                f"Failed to connect to OPC UA server:\n{str(e)}"
            )
            return False

    @asyncSlot()
    async def _start_subscription_slot(self):
        """Slot wrapper for start_subscription"""
        await self.start_subscription()

    async def start_subscription(self):
        """Start subscription for selected tags"""
        try:
            selected = self.window.get_selected_tags()
            if not selected:
                self.window.status.setText("No new tags selected")
                return

            node_map = {t["node_id"]: t["browse_name"] for t in selected}

            # Create subscription handler if not exists
            if self.subscription is None:
                # The main subscription should not emit to UI directly
                # We will handle UI updates based on queue processing
                self.handler = SubHandler(self.queue, node_map, emit_to_ui=False)
                self.subscription = await self.client.create_subscription(1000, self.handler)
                
                # Start a separate task to process the queue and update the UI
                asyncio.create_task(self.process_subscription_queue())
            else:
                # Add new nodes to existing handler's node_map
                self.handler.node_map.update(node_map)

            # Subscribe to all selected tags
            subscribed_count = 0
            failed_tags = []
            
            for tag in selected:
                try:
                    node = self.client.get_node(tag["node_id"])
                    await self.subscription.subscribe_data_change(node)
                    subscribed_count += 1
                except Exception as sub_error:
                    log.warning(f"Failed to subscribe to tag {tag['browse_name']}: {sub_error}")
                    failed_tags.append(tag["browse_name"])
                    # Remove from node_map if subscription failed
                    self.handler.node_map.pop(tag["node_id"], None)

            log.info(f"Subscribed to {subscribed_count} new tags")
            if failed_tags:
                log.warning(f"Failed to subscribe to {len(failed_tags)} tags: {', '.join(failed_tags[:5])}")
            
            # Mark only successfully subscribed tags in the UI
            successfully_subscribed = [tag for tag in selected if tag["browse_name"] not in failed_tags]
            self.window.mark_tags_subscribed(successfully_subscribed)
            
            # Start database writer if not already running
            if self.db_writer_task is None or self.db_writer_task.done():
                self.db_writer_task = asyncio.create_task(
                    db_writer(self.queue, self.config, self.update_record_count)
                )
            
            # Update UI status
            if subscribed_count > 0:
                self.window.set_saving_status(True, self.record_count)
                if failed_tags:
                    self.window.status.setText(
                        f"Saving... {self.record_count} records | {len(self.window.subscribed_tags)} tags subscribed | {len(failed_tags)} failed"
                    )
            elif failed_tags:
                self.window.status.setText(f"Failed to subscribe to {len(failed_tags)} tags. Check logs for details.")
            
        except Exception as e:
            log.exception("Failed to start subscription")
            self.window.status.setText(f"Error: {str(e)}")

    @asyncSlot()
    async def _reconfigure_slot(self):
        """Slot wrapper for reconfigure"""
        await self.reconfigure()

    async def reconfigure(self):
        """Disconnect current connection and show config dialog"""
        try:
            # Stop fault monitoring if active
            if self.fault_subscription:
                await self._stop_fault_monitoring()
            
            # Stop OEE batch writer task
            if self.oee_batch_writer_task and not self.oee_batch_writer_task.done():
                self.oee_batch_writer_task.cancel()
                try:
                    await self.oee_batch_writer_task
                except asyncio.CancelledError:
                    log.info("OEE batch writer task cancelled")
            
            # Stop subscription
            if self.subscription:
                await self.subscription.delete()
                self.subscription = None
                self.handler = None
            
            # Disconnect client
            if self.client:
                await self.client.disconnect()
                self.client = None
            
            # Clear live data
            self.window.clear_live_data()
            self.window.set_saving_status(False)
            
            # Hide main window
            self.window.hide()
            
            # Show config dialog
            self.show_config_dialog()
            
        except Exception as e:
            log.exception("Failed to reconfigure")

    def show_config_dialog(self):
        """Show configuration dialog"""
        self.config_dialog = ConfigWindow()
        self.config_dialog.connection_successful.connect(self._on_connection_config_received)
        self.config_dialog.show()
    
    @asyncSlot(dict)
    async def _on_connection_config_received(self, cfg):
        """Handle connection config received from dialog"""
        log.info(f"Connection config received: {cfg}")
        try:
            result = await self.connect_and_start(cfg)
            log.info(f"connect_and_start result: {result}")
        except Exception as e:
            log.exception(f"Error in _on_connection_config_received: {e}")
    
    # ===== FAULT MONITORING METHODS =====
    
    def _open_fault_monitor(self):
        """Open the fault monitor window"""
        if not self.fault_window:
            # Create fault table in database
            create_fault_table_if_not_exists(self.config)
            
            # Create fault window
            self.fault_window = FaultMonitorWindow()
            
            # Connect signals
            self.fault_window.start_monitoring_requested.connect(self._start_fault_monitoring_slot)
            self.fault_window.stop_monitoring_requested.connect(self._stop_fault_monitoring_slot)
            self.fault_window.refresh_history_requested.connect(self._refresh_fault_history)
            
            # Load initial history (use QTimer to avoid re-entrancy)
            QTimer.singleShot(100, lambda: asyncio.create_task(self._refresh_fault_history()))
        
        self.fault_window.show()
        self.fault_window.raise_()
        self.fault_window.activateWindow()
    
    @asyncSlot()
    async def _start_fault_monitoring_slot(self):
        """Slot wrapper for starting fault monitoring.
        
        We use create_task to run the setup in the background, preventing
        the asyncSlot from blocking and causing re-entrancy errors with
        the asyncua publish loop.
        """
        self.fault_window.show_info("Initializing fault monitoring...")
        # Yield control immediately to prevent reentrancy
        await asyncio.sleep(0)
        asyncio.create_task(self._start_fault_monitoring())
    
    async def _start_fault_monitoring(self):
        """Start monitoring fault tags"""
        # Yield control to the event loop to prevent re-entrancy errors
        await asyncio.sleep(0.01)
        
        if not self.client or not self.client.uaclient:
            QMessageBox.critical(self.fault_window, "Error", "Not connected to OPC UA server.")
            return

        self.fault_window.set_monitoring_state(False)
        self.fault_window.show_info("Starting fault monitoring...")

        try:
            # Create fault handler if it doesn't exist
            if self.fault_handler is None:
                self.fault_handler = FaultMonitorHandler(self.config)
                self.fault_handler.fault_changed.connect(self._on_fault_changed)

            # Yield control again before validation
            await asyncio.sleep(0.01)
            
            fault_tags_to_monitor = self.fault_handler.get_monitored_tags()
            nodes_to_subscribe, failed_validation = await self.validate_fault_tags(fault_tags_to_monitor)

            if not nodes_to_subscribe:
                msg = "Could not find or validate any fault tags."
                if failed_validation:
                    msg += f"\nFailed tags: {', '.join(failed_validation)}"
                self.fault_window.show_error(msg)
                return

            # Create subscription handler
            node_tag_map = {node_id: tag_name for node_id, tag_name in nodes_to_subscribe}
            fault_sub_handler = FaultSubHandler(self.fault_handler, node_tag_map)

            # Yield before creating subscription
            await asyncio.sleep(0.01)

            # Create subscription with faster publishing interval (100ms)
            if self.fault_subscription is None:
                self.fault_subscription = await self.client.create_subscription(100, fault_sub_handler)
                log.info("Fault subscription created with 100ms interval")

            # Yield after subscription creation
            await asyncio.sleep(0.05)

            # Subscribe to tags (without reading initial values)
            subscribed_count = await self.subscribe_fault_tags(nodes_to_subscribe)

            if subscribed_count > 0:
                self.fault_window.set_monitoring_state(True)
                info_msg = f"Monitoring {subscribed_count} fault tags."
                if failed_validation:
                    info_msg += f" ({len(failed_validation)} failed validation)"
                self.fault_window.show_info(info_msg)
                log.info(f"Fault monitoring started for {subscribed_count} tags.")
                
                # Read initial values in a separate background task to avoid reentrancy
                asyncio.create_task(self.read_initial_fault_values(nodes_to_subscribe))
            else:
                self.fault_window.show_error("Failed to subscribe to any fault tags.")

        except Exception as e:
            log.exception("Failed to start fault monitoring")
            self.fault_window.show_error(f"Error: {e}")

    
    @asyncSlot()
    async def _stop_fault_monitoring_slot(self):
        """Slot wrapper for stopping fault monitoring"""
        # Yield control immediately
        await asyncio.sleep(0)
        asyncio.create_task(self._stop_fault_monitoring())
    
    async def _stop_fault_monitoring(self):
        """Stop fault monitoring"""
        try:
            # Yield control before deletion operations
            await asyncio.sleep(0.01)
            
            if self.fault_subscription:
                await self.fault_subscription.delete()
                self.fault_subscription = None
            
            # Yield after subscription deletion
            await asyncio.sleep(0.01)
            
            self.fault_handler = None
            
            if self.fault_window:
                self.fault_window.set_monitoring_state(False)
            
            log.info("Fault monitoring stopped")
            
        except Exception as e:
            log.exception("Failed to stop fault monitoring")
    
    async def _refresh_fault_history(self):
        """Refresh the fault history table"""
        try:
            history = await get_fault_history(self.config, limit=100)
            if self.fault_window:
                self.fault_window.load_history(history)
        except Exception as e:
            log.exception("Failed to refresh fault history")
    
    def _on_fault_changed(self, equipment_name, fault_code, timestamp):
        """Handle fault changed signal - update UI and refresh history"""
        try:
            log.info(f"Fault change signal received: {equipment_name} = {fault_code}")
            if self.fault_window:
                self.fault_window.update_fault_status(equipment_name, fault_code, timestamp)
                # Use QTimer to avoid re-entrancy with qasync event loop
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_fault_history()))
        except Exception as e:
            log.exception(f"Error handling fault change: {e}")
    
    async def process_subscription_queue(self):
        """Process items from the subscription queue to update the UI."""
        while True:
            try:
                payload = await self.queue.get()
                if self.window:
                    self.window.update_live_data(
                        payload["node_id"],
                        payload["browse_name"],
                        payload["value"],
                        payload["source_timestamp"]
                    )
                self.queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.exception(f"Error processing subscription queue: {e}")

    async def validate_fault_tags(self, tag_names):
        """Find and validate fault tags from the main tag list.
        
        Handles duplicate tags by selecting the one with valid/readable data.
        Priority: Good status + non-null value > Good status + null value > Bad status
        """
        nodes_to_subscribe = []
        failed_validation = []
        
        # Build a map of tag_name -> list of node_ids (to handle duplicates)
        all_tags_by_name = {}
        for tag in self.window.all_tags:
            browse_name = tag["browse_name"]
            node_id = tag["node_id"]
            if browse_name not in all_tags_by_name:
                all_tags_by_name[browse_name] = []
            all_tags_by_name[browse_name].append(node_id)
        
        # Log duplicate tags for debugging
        for tag_name in tag_names:
            if tag_name in all_tags_by_name:
                count = len(all_tags_by_name[tag_name])
                if count > 1:
                    log.warning(f"FAULT tag '{tag_name}' has {count} duplicates. Will select the one with actual data.")
                    for i, nid in enumerate(all_tags_by_name[tag_name]):
                        log.info(f"  Duplicate {i+1}: {nid}")

        for tag_name in tag_names:
            await asyncio.sleep(0)
            
            if tag_name not in all_tags_by_name:
                log.warning(f"FAULT tag not found in global tag list: {tag_name}")
                failed_validation.append(tag_name)
                continue
            
            # Try each node_id for this tag name
            # Priority: Pick the one with good status AND non-null value
            node_ids = all_tags_by_name[tag_name]
            best_node_id = None
            best_node_has_value = False
            
            for node_id in node_ids:
                try:
                    node = self.client.get_node(node_id)
                    data_value = await node.read_data_value()
                    
                    # Check if status is good
                    if data_value.StatusCode.is_good():
                        has_value = data_value.Value.Value is not None
                        
                        log.debug(f"  Checking {node_id}: status=Good, value={data_value.Value.Value}, has_value={has_value}")
                        
                        # Prefer nodes with actual values over nodes with None
                        if has_value:
                            # Found a node with good status AND actual value - this is the best choice
                            best_node_id = node_id
                            best_node_has_value = True
                            log.info(f"[BEST] FAULT tag '{tag_name}' found with DATA: node_id={node_id}, value={data_value.Value.Value}")
                            break  # Found the best possible, stop searching
                        elif best_node_id is None:
                            # Node with good status but null value - use as fallback
                            best_node_id = node_id
                            log.debug(f"[FALLBACK] FAULT tag '{tag_name}' node {node_id} has good status but null value")
                    else:
                        log.debug(f"FAULT tag '{tag_name}' node {node_id} has bad status: {data_value.StatusCode}")
                except Exception as e:
                    log.debug(f"FAULT tag '{tag_name}' node {node_id} read failed: {e}")
                    continue
            
            if best_node_id:
                nodes_to_subscribe.append((best_node_id, tag_name))
                if best_node_has_value:
                    log.info(f"[VALID] FAULT tag '{tag_name}' selected node_id: {best_node_id} (has data)")
                else:
                    log.warning(f"[VALID-NO-DATA] FAULT tag '{tag_name}' selected node_id: {best_node_id} (no data yet)")
            else:
                log.warning(f"[INVALID] FAULT tag '{tag_name}' - no valid node found among {len(node_ids)} candidates")
                failed_validation.append(tag_name)
        
        return nodes_to_subscribe, failed_validation

    async def subscribe_fault_tags(self, nodes_to_subscribe):
        """Subscribe to fault tags (without reading initial values to avoid reentrancy)."""
        subscribed_count = 0
        for node_id, tag_name in nodes_to_subscribe:
            # Yield control before each subscription to prevent reentrancy
            await asyncio.sleep(0.01)
            
            try:
                node = self.client.get_node(node_id)
                # Just subscribe - initial values will be read separately
                await self.fault_subscription.subscribe_data_change(node)
                subscribed_count += 1
                log.info(f"Subscribed to fault tag: {tag_name}")
            except Exception as e:
                log.error(f"Failed to subscribe to fault tag {tag_name}: {e}")
        return subscribed_count
    
    async def read_initial_fault_values(self, nodes_to_subscribe):
        """Read initial fault values in a separate task to avoid reentrancy issues."""
        # Wait for subscriptions to stabilize
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)  # Yield between reads
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.fault_handler.handle_fault_data_change(
                    node_id,
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for fault tag: {tag_name}")
            except Exception as e:
                log.error(f"Failed to read initial value for fault tag {tag_name}: {e}")

    # ===== OEE AVAILABILITY MONITORING METHODS =====
    
    def _open_oee_monitor(self):
        """Open the OEE Availability & Performance monitor window"""
        if not self.oee_window:
            # Create OEE window
            self.oee_window = OEEAvailabilityWindow()
            
            # Connect signals for Availability
            self.oee_window.start_monitoring_requested.connect(self._start_oee_monitoring_slot)
            self.oee_window.stop_monitoring_requested.connect(self._stop_oee_monitoring_slot)
            self.oee_window.refresh_history_requested.connect(self._refresh_oee_history)
            
            # Connect signals for Performance
            self.oee_window.refresh_performance_history_requested.connect(self._refresh_oee_performance_history)
            
            # Connect signals for Quality
            self.oee_window.refresh_quality_history_requested.connect(self._refresh_oee_quality_history)
            
            # Connect signals for Downtime
            self.oee_window.refresh_downtime_history_requested.connect(self._refresh_oee_downtime_history)
            
            # Load initial history for all four (use QTimer to avoid re-entrancy)
            QTimer.singleShot(100, lambda: asyncio.create_task(self._refresh_oee_history()))
            QTimer.singleShot(150, lambda: asyncio.create_task(self._refresh_oee_performance_history()))
            QTimer.singleShot(200, lambda: asyncio.create_task(self._refresh_oee_quality_history()))
            QTimer.singleShot(250, lambda: asyncio.create_task(self._refresh_oee_downtime_history()))
        
        self.oee_window.show()
        self.oee_window.raise_()
        self.oee_window.activateWindow()
    
    @asyncSlot()
    async def _start_oee_monitoring_slot(self):
        """Slot wrapper for starting OEE monitoring (Availability, Performance & Quality)"""
        self.oee_window.show_info("Initializing OEE monitoring (Availability, Performance & Quality)...")
        await asyncio.sleep(0)
        asyncio.create_task(self._start_oee_monitoring())
    
    async def _start_oee_monitoring(self):
        """Start monitoring OEE availability, performance and quality tags"""
        await asyncio.sleep(0.01)
        
        if not self.client or not self.client.uaclient:
            QMessageBox.critical(self.oee_window, "Error", "Not connected to OPC UA server.")
            return
        
        self.oee_window.set_monitoring_state(False)
        self.oee_window.show_info("Starting OEE monitoring (Availability & Performance)...")
        
        try:
            # ====== AVAILABILITY SETUP ======
            if self.oee_handler is None:
                self.oee_handler = OEEAvailabilityHandler(self.config, oee_queue=self.oee_queue)
                
                # Connect signals for UI updates
                self.oee_handler.record_inserted.connect(self._on_oee_record_inserted)
                self.oee_handler.insert_failed.connect(self._on_oee_insert_failed)
                
                # Initialize the database table
                self.oee_handler.initialize_tables()
            
            # ====== PERFORMANCE SETUP ======
            if self.oee_performance_handler is None:
                self.oee_performance_handler = OEEPerformanceHandler(self.config, oee_queue=self.oee_queue)
                
                # Connect signals for UI updates
                self.oee_performance_handler.record_inserted.connect(self._on_oee_performance_record_inserted)
                self.oee_performance_handler.insert_failed.connect(self._on_oee_performance_insert_failed)
            
            # ====== QUALITY SETUP ======
            if self.oee_quality_handler is None:
                self.oee_quality_handler = OEEQualityHandler(self.config, oee_queue=self.oee_queue)
                
                # Connect signals for UI updates
                self.oee_quality_handler.record_inserted.connect(self._on_oee_quality_record_inserted)
                self.oee_quality_handler.insert_failed.connect(self._on_oee_quality_insert_failed)
            
            # ====== DOWNTIME SETUP ======
            if self.oee_downtime_handler is None:
                self.oee_downtime_handler = OEEDowntimeHandler(self.config, oee_queue=self.oee_queue)
                
                # Connect signals for UI updates
                self.oee_downtime_handler.downtime_recorded.connect(self._on_oee_downtime_recorded)
                self.oee_downtime_handler.state_changed.connect(self._on_oee_state_changed)
                self.oee_downtime_handler.error_occurred.connect(self._on_oee_downtime_error)
                
                # Initialize the downtime columns in the table
                self.oee_downtime_handler.initialize_tables()
            
            # ====== OPERATING HOURS SETUP ======
            if self.operating_hours_handler is None:
                self.operating_hours_handler = OperatingHoursHandler(self.config)
                
                # Connect signals for UI updates
                self.operating_hours_handler.operating_hours_recorded.connect(self._on_operating_hours_recorded)
                self.operating_hours_handler.error_occurred.connect(self._on_operating_hours_error)
            
            # ====== PERFORMANCE OPERATING HOURS SETUP ======
            if self.performance_operating_hours_handler is None:
                self.performance_operating_hours_handler = PerformanceOperatingHoursHandler(self.config)
                
                # Connect signals for UI updates
                self.performance_operating_hours_handler.performance_recorded.connect(self._on_performance_operating_hours_recorded)
                self.performance_operating_hours_handler.error_occurred.connect(self._on_performance_operating_hours_error)
            
            # ====== DASHBOARD SUBAREA 13 SETUP ======
            if self.dashboard_subarea13_handler is None:
                self.dashboard_subarea13_handler = DashboardSubarea13Handler()
                
                # Connect signals for UI updates
                self.dashboard_subarea13_handler.record_inserted.connect(self._on_dashboard_subarea13_recorded)
                self.dashboard_subarea13_handler.error_occurred.connect(self._on_dashboard_subarea13_error)
            
            # ====== EQUIPMENT SPEED SETUP ======
            if self.equipment_speed_handler is None:
                self.equipment_speed_handler = EquipmentSpeedHandler(self.config)
                
                # Connect signals for UI updates
                self.equipment_speed_handler.record_inserted.connect(self._on_equipment_speed_recorded)
                self.equipment_speed_handler.error_occurred.connect(self._on_equipment_speed_error)
                
                # Create table if not exists
                await create_equipment_speed_table_if_not_exists(self.equipment_speed_handler.table_name)
            
            # ====== TIME QUALITY SETUP ======
            if self.time_quality_handler is None:
                self.time_quality_handler = TimeQualityHandler(self.config)
                
                # Connect signals for UI updates
                self.time_quality_handler.record_inserted.connect(self._on_time_quality_recorded)
                self.time_quality_handler.error_occurred.connect(self._on_time_quality_error)
                
                # Create table if not exists
                await create_time_quality_table_if_not_exists(self.time_quality_handler.table_name)
            
            # ====== EFFICIENCY SETUP ======
            if self.efficiency_handler is None:
                self.efficiency_handler = EfficiencyHandler(self.config)
                
                # Connect signals for UI updates
                self.efficiency_handler.records_inserted.connect(self._on_efficiency_recorded)
                self.efficiency_handler.error_occurred.connect(self._on_efficiency_error)
                
                # Create tables if not exists
                await create_efficiency_tables_if_not_exists(self.config)
            
            # ====== EQUIPMENT STATUS SETUP ======
            if self.equipment_status_handler is None:
                self.equipment_status_handler = EquipmentStatusHandler(self.config)
                
                # Connect signals for UI updates
                self.equipment_status_handler.batch_inserted.connect(self._on_equipment_status_batch_inserted)
                self.equipment_status_handler.insert_failed.connect(self._on_equipment_status_error)
                
                # Start monitoring (creates table and starts timer)
                await self.equipment_status_handler.start_monitoring()
            
            await asyncio.sleep(0.01)
            
            # Get tags to monitor from ALL configs (Availability, Performance, Quality, Downtime, Operating Hours, Performance Operating Hours, Dashboard, Equipment Speed, Time Quality, Efficiency, Equipment Status)
            availability_tags = self.oee_handler.get_all_subscribed_tags()
            performance_tags = self.oee_performance_handler.get_all_monitored_tags()
            quality_tags = self.oee_quality_handler.get_all_monitored_tags()
            downtime_tag = self.oee_downtime_handler.get_monitored_tag()
            operating_hours_tags = self.operating_hours_handler.get_monitored_tags()
            performance_operating_hours_tags = self.performance_operating_hours_handler.get_all_monitored_tags()
            dashboard_subarea13_tags = self.dashboard_subarea13_handler.get_monitored_tags()
            equipment_speed_tags = self.equipment_speed_handler.get_monitored_tags()
            time_quality_tags = self.time_quality_handler.get_monitored_tags()
            efficiency_tags = self.efficiency_handler.get_monitored_tags()
            equipment_status_tags = self.equipment_status_handler.get_all_monitored_tags()
            
            # Combine unique tags (avoid duplicates)
            all_oee_tags = list(set(availability_tags + performance_tags + quality_tags + [downtime_tag] + operating_hours_tags + performance_operating_hours_tags + dashboard_subarea13_tags + equipment_speed_tags + time_quality_tags + efficiency_tags + equipment_status_tags))

            
            enabled_equipment = list(set(
                self.oee_handler.get_enabled_equipment() + 
                self.oee_performance_handler.get_enabled_equipment() +
                self.oee_quality_handler.get_enabled_equipment()
            ))
            
            if not all_oee_tags:
                self.oee_window.show_error("No OEE tags configured for monitoring. Check config files.")
                return
            
            log.info(f"OEE Availability tags: {availability_tags}")
            log.info(f"OEE Performance tags: {performance_tags}")
            log.info(f"OEE Quality tags: {quality_tags}")
            log.info(f"OEE Downtime tag: {downtime_tag}")
            log.info(f"Combined unique OEE tags: {all_oee_tags}")
            log.info(f"Enabled equipment: {enabled_equipment}")
            
            # Update UI with enabled equipment
            self.oee_window.set_enabled_equipment(enabled_equipment)
            
            # Validate and find ALL tags
            nodes_to_subscribe, failed_validation = await self.validate_oee_tags(all_oee_tags)
            
            if not nodes_to_subscribe:
                msg = "Could not find or validate any OEE tags."
                if failed_validation:
                    msg += f"\nFailed tags: {', '.join(failed_validation)}"
                self.oee_window.show_error(msg)
                return
            
            # Build tag info for UI - Availability
            availability_tags_info = []
            for node_id, tag_name in nodes_to_subscribe:
                if tag_name in availability_tags:
                    for equip_code in self.oee_handler.tag_to_equipment.get(tag_name, []):
                        availability_tags_info.append({'equipment_code': equip_code, 'tag_name': tag_name})
            
            self.oee_window.set_subscribed_tags(availability_tags_info)
            
            # Build tag info for UI - Performance
            performance_tags_info = []
            for node_id, tag_name in nodes_to_subscribe:
                if tag_name in performance_tags:
                    for equip_code in self.oee_performance_handler.tag_to_equipment.get(tag_name, []):
                        performance_tags_info.append({'equipment_code': equip_code, 'tag_name': tag_name})
            
            self.oee_window.set_performance_subscribed_tags(performance_tags_info)
            
            # Build tag info for UI - Quality
            quality_tags_info = []
            for node_id, tag_name in nodes_to_subscribe:
                if tag_name in quality_tags:
                    for equip_code in self.oee_quality_handler.tag_to_equipment.get(tag_name, []):
                        quality_tags_info.append({'equipment_code': equip_code, 'tag_name': tag_name})
            
            self.oee_window.set_quality_subscribed_tags(quality_tags_info)
            
            # Separate nodes for availability, performance, quality, downtime, operating hours, performance operating hours, dashboard, equipment speed, time quality, and efficiency subscriptions
            availability_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in availability_tags]
            performance_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in performance_tags]
            quality_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in quality_tags]
            downtime_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname == downtime_tag]
            operating_hours_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in operating_hours_tags]
            performance_operating_hours_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in performance_operating_hours_tags]
            dashboard_subarea13_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in dashboard_subarea13_tags]
            equipment_speed_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in equipment_speed_tags]
            time_quality_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in time_quality_tags]
            efficiency_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in efficiency_tags]
            equipment_status_nodes = [(nid, tname) for nid, tname in nodes_to_subscribe if tname in equipment_status_tags]
            
            await asyncio.sleep(0.01)
            
            # ====== CREATE AVAILABILITY SUBSCRIPTION ======
            if availability_nodes:
                node_tag_map_avail = {node_id: tag_name for node_id, tag_name in availability_nodes}
                oee_sub_handler = OEESubHandler(self.oee_handler, node_tag_map_avail)
                
                if self.oee_subscription is None:
                    self.oee_subscription = await self.client.create_subscription(100, oee_sub_handler)
                    log.info("OEE Availability subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to availability tags
                avail_subscribed = await self.subscribe_oee_tags(availability_nodes, self.oee_subscription)
                log.info(f"Subscribed to {avail_subscribed} availability tags")
            
            # ====== CREATE PERFORMANCE SUBSCRIPTION ======
            if performance_nodes:
                node_tag_map_perf = {node_id: tag_name for node_id, tag_name in performance_nodes}
                perf_sub_handler = OEEPerformanceSubHandler(self.oee_performance_handler, node_tag_map_perf)
                
                if self.oee_performance_subscription is None:
                    self.oee_performance_subscription = await self.client.create_subscription(100, perf_sub_handler)
                    log.info("OEE Performance subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to performance tags
                perf_subscribed = await self.subscribe_oee_tags(performance_nodes, self.oee_performance_subscription)
                log.info(f"Subscribed to {perf_subscribed} performance tags")
            
            # ====== CREATE QUALITY SUBSCRIPTION ======
            if quality_nodes:
                node_tag_map_qual = {node_id: tag_name for node_id, tag_name in quality_nodes}
                quality_sub_handler = OEEQualitySubHandler(self.oee_quality_handler, node_tag_map_qual)
                
                if self.oee_quality_subscription is None:
                    self.oee_quality_subscription = await self.client.create_subscription(100, quality_sub_handler)
                    log.info("OEE Quality subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to quality tags
                quality_subscribed = await self.subscribe_oee_tags(quality_nodes, self.oee_quality_subscription)
                log.info(f"Subscribed to {quality_subscribed} quality tags")
            
            # ====== CREATE DOWNTIME SUBSCRIPTION ======
            downtime_subscribed = 0
            if downtime_nodes:
                node_tag_map_downtime = {node_id: tag_name for node_id, tag_name in downtime_nodes}
                downtime_sub_handler = OEEDowntimeSubHandler(self.oee_downtime_handler, node_tag_map_downtime)
                
                if self.oee_downtime_subscription is None:
                    self.oee_downtime_subscription = await self.client.create_subscription(100, downtime_sub_handler)
                    log.info("OEE Downtime subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to downtime tag
                downtime_subscribed = await self.subscribe_oee_tags(downtime_nodes, self.oee_downtime_subscription)
                log.info(f"Subscribed to {downtime_subscribed} downtime tag(s)")
            
            # ====== CREATE OPERATING HOURS SUBSCRIPTION ======
            operating_hours_subscribed = 0
            if operating_hours_nodes:
                node_tag_map_operating = {node_id: tag_name for node_id, tag_name in operating_hours_nodes}
                operating_sub_handler = OperatingHoursSubHandler(self.operating_hours_handler, node_tag_map_operating)
                
                if self.operating_hours_subscription is None:
                    self.operating_hours_subscription = await self.client.create_subscription(100, operating_sub_handler)
                    log.info("Operating Hours subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to operating hours tags
                operating_hours_subscribed = await self.subscribe_oee_tags(operating_hours_nodes, self.operating_hours_subscription)
                log.info(f"Subscribed to {operating_hours_subscribed} operating hours tag(s)")
            
            # ====== CREATE PERFORMANCE OPERATING HOURS SUBSCRIPTION ======
            performance_operating_hours_subscribed = 0
            if performance_operating_hours_nodes:
                node_tag_map_perf_operating = {node_id: tag_name for node_id, tag_name in performance_operating_hours_nodes}
                perf_operating_sub_handler = PerformanceOperatingHoursSubHandler(self.performance_operating_hours_handler, node_tag_map_perf_operating)
                
                if self.performance_operating_hours_subscription is None:
                    self.performance_operating_hours_subscription = await self.client.create_subscription(100, perf_operating_sub_handler)
                    log.info("Performance Operating Hours subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to performance operating hours tags (state + bottle + speed)
                performance_operating_hours_subscribed = await self.subscribe_oee_tags(performance_operating_hours_nodes, self.performance_operating_hours_subscription)
                log.info(f"Subscribed to {performance_operating_hours_subscribed} performance operating hours tag(s)")
            
            # ====== CREATE DASHBOARD SUBAREA 13 SUBSCRIPTION ======
            dashboard_subarea13_subscribed = 0
            if dashboard_subarea13_nodes:
                node_tag_map_dashboard = {node_id: tag_name for node_id, tag_name in dashboard_subarea13_nodes}
                dashboard_sub_handler = DashboardSubarea13SubHandler(self.dashboard_subarea13_handler, node_tag_map_dashboard)
                
                if self.dashboard_subarea13_subscription is None:
                    self.dashboard_subarea13_subscription = await self.client.create_subscription(100, dashboard_sub_handler)
                    log.info("Dashboard Subarea13 subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to dashboard tags (state + operating hours + bottles)
                dashboard_subarea13_subscribed = await self.subscribe_oee_tags(dashboard_subarea13_nodes, self.dashboard_subarea13_subscription)
                log.info(f"Subscribed to {dashboard_subarea13_subscribed} dashboard subarea13 tag(s)")
            
            # ====== CREATE EQUIPMENT SPEED SUBSCRIPTION ======
            equipment_speed_subscribed = 0
            if equipment_speed_nodes:
                node_tag_map_speed = {node_id: tag_name for node_id, tag_name in equipment_speed_nodes}
                speed_sub_handler = EquipmentSpeedSubHandler(self.equipment_speed_handler, node_tag_map_speed)
                
                if self.equipment_speed_subscription is None:
                    self.equipment_speed_subscription = await self.client.create_subscription(100, speed_sub_handler)
                    log.info("Equipment Speed subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to equipment speed tags
                equipment_speed_subscribed = await self.subscribe_oee_tags(equipment_speed_nodes, self.equipment_speed_subscription)
                log.info(f"Subscribed to {equipment_speed_subscribed} equipment speed tag(s)")
            
            # ====== CREATE TIME QUALITY SUBSCRIPTION ======
            time_quality_subscribed = 0
            if time_quality_nodes:
                node_tag_map_time_quality = {node_id: tag_name for node_id, tag_name in time_quality_nodes}
                time_quality_sub_handler = TimeQualitySubHandler(self.time_quality_handler, node_tag_map_time_quality)
                
                if self.time_quality_subscription is None:
                    self.time_quality_subscription = await self.client.create_subscription(100, time_quality_sub_handler)
                    log.info("Time Quality subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to time quality tags
                time_quality_subscribed = await self.subscribe_oee_tags(time_quality_nodes, self.time_quality_subscription)
                log.info(f"Subscribed to {time_quality_subscribed} time quality tag(s)")
            
            # ====== CREATE EFFICIENCY SUBSCRIPTION ======
            efficiency_subscribed = 0
            if efficiency_nodes:
                node_tag_map_efficiency = {node_id: tag_name for node_id, tag_name in efficiency_nodes}
                efficiency_sub_handler = EfficiencySubHandler(self.efficiency_handler, node_tag_map_efficiency)
                
                if self.efficiency_subscription is None:
                    self.efficiency_subscription = await self.client.create_subscription(100, efficiency_sub_handler)
                    log.info("Efficiency subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to efficiency tags
                efficiency_subscribed = await self.subscribe_oee_tags(efficiency_nodes, self.efficiency_subscription)
                log.info(f"Subscribed to {efficiency_subscribed} efficiency tag(s)")
            
            # ====== CREATE EQUIPMENT STATUS SUBSCRIPTION ======
            equipment_status_subscribed = 0
            if equipment_status_nodes:
                node_tag_map_equip_status = {node_id: tag_name for node_id, tag_name in equipment_status_nodes}
                equip_status_sub_handler = EquipmentStatusSubHandler(self.equipment_status_handler, node_tag_map_equip_status)
                
                if self.equipment_status_subscription is None:
                    self.equipment_status_subscription = await self.client.create_subscription(100, equip_status_sub_handler)
                    log.info("Equipment Status subscription created with 100ms interval")
                
                await asyncio.sleep(0.05)
                
                # Subscribe to equipment status tags
                equipment_status_subscribed = await self.subscribe_oee_tags(equipment_status_nodes, self.equipment_status_subscription)
                log.info(f"Subscribed to {equipment_status_subscribed} equipment status tag(s)")
            
            total_subscribed = len(availability_nodes) + len(performance_nodes) + len(quality_nodes) + downtime_subscribed + operating_hours_subscribed + performance_operating_hours_subscribed + dashboard_subarea13_subscribed + equipment_speed_subscribed + time_quality_subscribed + efficiency_subscribed + equipment_status_subscribed
            
            if total_subscribed > 0:
                self.oee_window.set_monitoring_state(True)
                info_msg = f"Monitoring {len(availability_nodes)} availability + {len(performance_nodes)} performance + {len(quality_nodes)} quality + {downtime_subscribed} downtime + {operating_hours_subscribed} operating hours + {performance_operating_hours_subscribed} performance operating hours + {dashboard_subarea13_subscribed} dashboard + {equipment_speed_subscribed} equipment speed + {time_quality_subscribed} time quality + {efficiency_subscribed} efficiency + {equipment_status_subscribed} equipment status tags."
                if failed_validation:
                    info_msg += f" ({len(failed_validation)} failed validation)"
                self.oee_window.show_info(info_msg)
                log.info(f"OEE monitoring started for {total_subscribed} tags.")
                
                # Read initial values for ALL modules
                if availability_nodes:
                    asyncio.create_task(self.read_initial_oee_values(availability_nodes, self.oee_handler))
                if performance_nodes:
                    asyncio.create_task(self.read_initial_oee_values(performance_nodes, self.oee_performance_handler))
                if quality_nodes:
                    asyncio.create_task(self.read_initial_oee_values(quality_nodes, self.oee_quality_handler))
                if downtime_nodes:
                    asyncio.create_task(self.read_initial_downtime_values(downtime_nodes))
                if operating_hours_nodes:
                    asyncio.create_task(self.read_initial_operating_hours_values(operating_hours_nodes))
                if performance_operating_hours_nodes:
                    asyncio.create_task(self.read_initial_performance_operating_hours_values(performance_operating_hours_nodes))
                if dashboard_subarea13_nodes:
                    asyncio.create_task(self.read_initial_dashboard_subarea13_values(dashboard_subarea13_nodes))
                if equipment_speed_nodes:
                    asyncio.create_task(self.read_initial_equipment_speed_values(equipment_speed_nodes))
                if time_quality_nodes:
                    asyncio.create_task(self.read_initial_time_quality_values(time_quality_nodes))
                if efficiency_nodes:
                    asyncio.create_task(self.read_initial_efficiency_values(efficiency_nodes))
                if equipment_status_nodes:
                    asyncio.create_task(self.read_initial_equipment_status_values(equipment_status_nodes))
                
                # Polling removed - using event-driven subscriptions only
                log.info("OEE monitoring active (event-driven via subscriptions)")
            else:
                self.oee_window.show_error("Failed to subscribe to any OEE tags.")
        
        except Exception as e:
            log.exception("Failed to start OEE monitoring")
            self.oee_window.show_error(f"Error: {e}")
    
    @asyncSlot()
    async def _stop_oee_monitoring_slot(self):
        """Slot wrapper for stopping OEE monitoring"""
        await asyncio.sleep(0)
        asyncio.create_task(self._stop_oee_monitoring())
    
    async def _stop_oee_monitoring(self):
        """Stop OEE monitoring (Availability, Performance & Quality)"""
        try:
            await asyncio.sleep(0.01)
            
            # Old polling tasks have been removed - nothing to stop
            log.info("OEE monitoring stopped (subscriptions will be handled by main disconnect)")
            
            # Delete Availability subscription
            if self.oee_subscription:
                await self.oee_subscription.delete()
                self.oee_subscription = None
            
            # Delete Performance subscription
            if self.oee_performance_subscription:
                await self.oee_performance_subscription.delete()
                self.oee_performance_subscription = None
            
            # Delete Quality subscription
            if self.oee_quality_subscription:
                await self.oee_quality_subscription.delete()
                self.oee_quality_subscription = None
            
            # Delete Downtime subscription
            if self.oee_downtime_subscription:
                await self.oee_downtime_subscription.delete()
                self.oee_downtime_subscription = None
            
            # Delete Operating Hours subscription
            if self.operating_hours_subscription:
                await self.operating_hours_subscription.delete()
                self.operating_hours_subscription = None
            
            # Delete Performance Operating Hours subscription
            if self.performance_operating_hours_subscription:
                await self.performance_operating_hours_subscription.delete()
                self.performance_operating_hours_subscription = None
            
            # Delete Dashboard Subarea 13 subscription
            if self.dashboard_subarea13_subscription:
                await self.dashboard_subarea13_subscription.delete()
                self.dashboard_subarea13_subscription = None
            
            # Delete Equipment Status subscription
            if self.equipment_status_subscription:
                await self.equipment_status_subscription.delete()
                self.equipment_status_subscription = None
            
            await asyncio.sleep(0.01)
            
            self.oee_handler = None
            self.oee_performance_handler = None
            self.oee_quality_handler = None
            self.oee_downtime_handler = None
            self.operating_hours_handler = None
            self.performance_operating_hours_handler = None
            self.dashboard_subarea13_handler = None
            
            # Stop equipment status monitoring
            if self.equipment_status_handler:
                await self.equipment_status_handler.stop_monitoring()
                self.equipment_status_handler = None
            
            if self.oee_window:
                self.oee_window.set_monitoring_state(False)
            
            log.info("OEE monitoring stopped (Availability, Performance, Quality & Downtime)")
            
        except Exception as e:
            log.exception("Failed to stop OEE monitoring")
    
    async def _refresh_oee_history(self):
        """Refresh the OEE availability history table"""
        try:
            if self.oee_handler:
                table_name = self.oee_handler.table_name
            else:
                table_name = "f_krones_oee_availability_wincc"
            
            history = await get_oee_availability_history(self.config, table_name, limit=100)
            if self.oee_window:
                self.oee_window.load_history(history)
        except Exception as e:
            log.exception("Failed to refresh OEE history")
    
    async def _refresh_performance_history(self):
        """Refresh the OEE performance history table"""
        try:
            table_name = "f_krones_oee_performance"
            history = await get_oee_performance_history(self.config, table_name, limit=100)
            if self.oee_window:
                self.oee_window.load_performance_history(history)
        except Exception as e:
            log.exception("Failed to refresh OEE performance history")
    
    def _on_oee_record_inserted(self, equipment_code, tag_name, value, availability_id):
        """Handle OEE record inserted signal - update UI and refresh history"""
        try:
            log.info(f"OEE record inserted signal received: {equipment_code}/{tag_name} = {value}, id={availability_id}")
            if self.oee_window:
                self.oee_window.on_record_inserted(equipment_code, tag_name, value, availability_id)
                # Use QTimer to avoid re-entrancy with qasync event loop
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_oee_history()))
        except Exception as e:
            log.exception(f"Error handling OEE record insert: {e}")
    
    def _on_oee_insert_failed(self, equipment_code, tag_name, error_message):
        """Handle OEE insert failed signal"""
        log.error(f"OEE insert failed: {equipment_code}/{tag_name} - {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Insert failed for {equipment_code}: {error_message}")
    
    async def _refresh_oee_performance_history(self):
        """Refresh the OEE performance history table"""
        try:
            if self.oee_performance_handler:
                table_name = self.oee_performance_handler.table_name
            else:
                table_name = "f_krones_oee_performance"
            
            history = await get_oee_performance_history(self.config, table_name, limit=100)
            if self.oee_window:
                self.oee_window.load_performance_history(history)
        except Exception as e:
            log.exception("Failed to refresh OEE performance history")
    
    def _on_oee_performance_record_inserted(self, equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id):
        """Handle OEE performance record inserted signal - update UI and refresh history"""
        try:
            log.info(f"OEE Performance record inserted: {equipment_name} - bottles={bottle_delta}, speed={machine_speed:.2f}, operating_mins={operating_minutes:.2f}, id={performance_id}")
            if self.oee_window:
                self.oee_window.on_performance_record_inserted(equipment_name, "performance", f"Δ{bottle_delta}", performance_id)
                # Use QTimer to avoid re-entrancy with qasync event loop
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_oee_performance_history()))
        except Exception as e:
            log.exception(f"Error handling OEE performance record insert: {e}")
    
    def _on_oee_performance_insert_failed(self, equipment_name, error_message):
        """Handle OEE performance insert failed signal"""
        log.error(f"OEE Performance insert failed: {equipment_name} - {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Performance insert failed for {equipment_name}: {error_message}")
    
    async def _refresh_oee_quality_history(self):
        """Refresh the OEE quality history table"""
        try:
            if self.oee_quality_handler:
                table_name = self.oee_quality_handler.table_name
            else:
                table_name = "f_krones_oee_quality"
            
            history = await get_oee_quality_history(self.config, table_name, limit=100)
            if self.oee_window:
                self.oee_window.load_quality_history(history)
        except Exception as e:
            log.exception("Failed to refresh OEE quality history")
    
    def _on_oee_quality_record_inserted(self, equipment_name, bottle_delta, quality_id):
        """Handle OEE quality record inserted signal - update UI and refresh history"""
        try:
            log.info(f"OEE Quality record inserted: {equipment_name} - bottles_delta={bottle_delta}, id={quality_id}")
            if self.oee_window:
                self.oee_window.on_quality_record_inserted(equipment_name, "quality", f"Δ{bottle_delta}", quality_id)
                # Use QTimer to avoid re-entrancy with qasync event loop
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_oee_quality_history()))
        except Exception as e:
            log.exception(f"Error handling OEE quality record insert: {e}")
    
    def _on_oee_quality_insert_failed(self, equipment_name, error_message):
        """Handle OEE quality insert failed signal"""
        log.error(f"OEE Quality insert failed: {equipment_name} - {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Quality insert failed for {equipment_name}: {error_message}")
    
    async def _refresh_oee_downtime_history(self):
        """Refresh the OEE downtime history table"""
        try:
            table_name = "f_krones_oee_availability_wincc"
            history = await get_downtime_history(self.config, table_name, limit=100)
            if self.oee_window:
                self.oee_window.load_downtime_history(history)
        except Exception as e:
            log.exception("Failed to refresh OEE downtime history")
    
    def _on_oee_downtime_recorded(self, state_code, duration_minutes, availability_id):
        """Handle OEE downtime record inserted signal - update UI and refresh history"""
        try:
            log.info(f"OEE Downtime record inserted signal: state={state_code}, duration={duration_minutes:.2f}min, id={availability_id}")
            if self.oee_window:
                self.oee_window.on_downtime_record_inserted(state_code, duration_minutes, availability_id)
                # Use QTimer to avoid re-entrancy with qasync event loop
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_oee_downtime_history()))
        except Exception as e:
            log.exception(f"Error handling OEE downtime record insert: {e}")
    
    def _on_oee_state_changed(self, old_state, new_state):
        """Handle OEE state changed signal - update UI with current state"""
        try:
            log.info(f"OEE State changed: {old_state} -> {new_state}")
            if self.oee_window and self.oee_downtime_handler:
                state_info = self.oee_downtime_handler.get_current_state_info()
                self.oee_window.update_downtime_state(state_info)
        except Exception as e:
            log.exception(f"Error handling OEE state change: {e}")
    
    def _on_oee_downtime_error(self, error_message):
        """Handle OEE downtime error signal"""
        log.error(f"OEE Downtime error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Downtime error: {error_message}")
    
    def _on_operating_hours_recorded(self, operating_minutes, records_count):
        """Handle operating hours recorded signal (all equipment)"""
        try:
            log.info(f"Operating hours recorded: {records_count} equipment × {operating_minutes:.2f} min")
            if self.oee_window:
                # Notify UI with aggregate info
                self.oee_window.on_operating_hours_recorded(f"ALL_{records_count}", operating_minutes, 0)
                # Refresh history to show new records
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_oee_history()))
        except Exception as e:
            log.exception(f"Error handling operating hours record: {e}")
    
    def _on_operating_hours_error(self, error_message):
        """Handle operating hours error signal"""
        log.error(f"Operating hours error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Operating hours error: {error_message}")
    
    def _on_performance_operating_hours_recorded(self, equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id):
        """Handle performance operating hours recorded signal"""
        try:
            log.info(f"Performance operating hours recorded: {equipment_name} = {bottle_delta} bottles, {machine_speed} speed, {operating_minutes:.2f} min, id={performance_id}")
            if self.oee_window:
                self.oee_window.on_performance_operating_hours_recorded(equipment_name, bottle_delta, machine_speed, operating_minutes, performance_id)
                # Refresh performance history
                QTimer.singleShot(0, lambda: asyncio.create_task(self._refresh_performance_history()))
        except Exception as e:
            log.exception(f"Error handling performance operating hours record: {e}")
    
    def _on_performance_operating_hours_error(self, equipment_name, error_message):
        """Handle performance operating hours error signal"""
        log.error(f"Performance operating hours error for {equipment_name}: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Performance operating hours error ({equipment_name}): {error_message}")
    
    def _on_dashboard_subarea13_recorded(self, bottle_delta, operating_hours, record_id):
        """Handle dashboard subarea13 record inserted signal"""
        try:
            log.info(f"Dashboard Subarea13 recorded: bottles={bottle_delta}, hours={operating_hours:.2f}, id={record_id}")
            if self.oee_window:
                self.oee_window.show_info(f"Dashboard: {bottle_delta:.0f} bottles in {operating_hours:.2f} hrs (ID: {record_id})")
        except Exception as e:
            log.exception(f"Error handling dashboard subarea13 record: {e}")
    
    def _on_dashboard_subarea13_error(self, error_message):
        """Handle dashboard subarea13 error signal"""
        log.error(f"Dashboard Subarea13 error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Dashboard error: {error_message}")
    
    def _on_time_quality_recorded(self, record_id):
        """Handle time quality record inserted signal"""
        try:
            log.info(f"Time Quality recorded: id={record_id}")
            if self.oee_window:
                self.oee_window.show_info(f"Time Quality record inserted (ID: {record_id})")
        except Exception as e:
            log.exception(f"Error handling time quality record: {e}")
    
    def _on_time_quality_error(self, error_message):
        """Handle time quality error signal"""
        log.error(f"Time Quality error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Time Quality error: {error_message}")
    
    def _on_efficiency_recorded(self, process_id, mechanical_id):
        """Handle efficiency records inserted signal"""
        try:
            log.info(f"Efficiency recorded: process_id={process_id}, mechanical_id={mechanical_id}")
            if self.oee_window:
                self.oee_window.show_info(f"Efficiency records inserted (Process ID: {process_id}, Mechanical ID: {mechanical_id})")
        except Exception as e:
            log.exception(f"Error handling efficiency records: {e}")
    
    def _on_efficiency_error(self, error_message):
        """Handle efficiency error signal"""
        log.error(f"Efficiency error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Efficiency error: {error_message}")
    
    def _on_equipment_status_batch_inserted(self, count, start_time, end_time):
        """Handle equipment status batch inserted signal"""
        try:
            log.info(f"Equipment Status batch inserted: count={count}, {start_time.strftime('%H:%M:%S')} - {end_time.strftime('%H:%M:%S')}")
            if self.oee_window:
                self.oee_window.show_info(f"Equipment Status: {count} records inserted [{start_time.strftime('%H:%M:%S')} - {end_time.strftime('%H:%M:%S')}]")
        except Exception as e:
            log.exception(f"Error handling equipment status batch: {e}")
    
    def _on_equipment_status_error(self, error_message):
        """Handle equipment status error signal"""
        log.error(f"Equipment Status error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Equipment Status error: {error_message}")
    
    def _on_equipment_speed_recorded(self, record_id):
        """Handle equipment speed record inserted signal"""
        try:
            log.info(f"Equipment Speed recorded: id={record_id}")
            if self.oee_window:
                self.oee_window.show_info(f"Equipment Speed record inserted (ID: {record_id})")
        except Exception as e:
            log.exception(f"Error handling equipment speed record: {e}")
    
    def _on_equipment_speed_error(self, error_message):
        """Handle equipment speed error signal"""
        log.error(f"Equipment Speed error: {error_message}")
        if self.oee_window:
            self.oee_window.show_error(f"Equipment Speed error: {error_message}")
    
    async def read_initial_downtime_values(self, nodes_to_subscribe):
        """Read initial downtime tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.oee_downtime_handler.handle_state_change(
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for downtime tag: {tag_name} = {initial_value.Value.Value}")
                
                # Update UI with initial state
                if self.oee_window:
                    state_info = self.oee_downtime_handler.get_current_state_info()
                    self.oee_window.update_downtime_state(state_info)
            except Exception as e:
                log.error(f"Failed to read initial value for downtime tag {tag_name}: {e}")
    
    async def continuous_downtime_polling(self, nodes_to_subscribe):
        """Continuously poll downtime tag to ensure we catch all changes"""
        log.info("[POLLING] Starting continuous downtime polling loop")
        poll_count = 0
        
        while True:
            try:
                await asyncio.sleep(5)  # Poll every 5 seconds for state changes
                poll_count += 1
                
                if poll_count % 12 == 0:  # Log every minute
                    log.info(f"[POLLING] Downtime polling active... (poll #{poll_count})")
                
                for node_id, tag_name in nodes_to_subscribe:
                    try:
                        node = self.client.get_node(node_id)
                        value = await node.read_data_value()
                        
                        # Process the value through the downtime handler
                        await self.oee_downtime_handler.handle_state_change(
                            value.Value.Value,
                            value.SourceTimestamp or value.ServerTimestamp
                        )
                        
                        # Update UI with current state info
                        if self.oee_window:
                            state_info = self.oee_downtime_handler.get_current_state_info()
                            self.oee_window.update_downtime_state(state_info)
                    except Exception as e:
                        log.error(f"Error polling downtime tag {tag_name}: {e}")
                    
                    await asyncio.sleep(0.05)
                    
            except asyncio.CancelledError:
                log.info("[POLLING] Continuous downtime polling cancelled")
                break
            except Exception as e:
                log.exception(f"Error in continuous downtime polling: {e}")
                await asyncio.sleep(1.0)

    async def validate_oee_tags(self, tag_names):
        """Find and validate OEE tags from the main tag list.
        
        Handles duplicate tags by selecting the one with valid/readable data.
        Priority: Good status + non-null value > Good status + null value > Bad status
        """
        nodes_to_subscribe = []
        failed_validation = []
        
        # Build a map of tag_name -> list of node_ids (to handle duplicates)
        all_tags_by_name = {}
        for tag in self.window.all_tags:
            browse_name = tag["browse_name"]
            node_id = tag["node_id"]
            if browse_name not in all_tags_by_name:
                all_tags_by_name[browse_name] = []
            all_tags_by_name[browse_name].append(node_id)
        
        # Log duplicate tags for debugging
        for tag_name in tag_names:
            if tag_name in all_tags_by_name:
                count = len(all_tags_by_name[tag_name])
                if count > 1:
                    log.warning(f"OEE tag '{tag_name}' has {count} duplicates. Will select the one with actual data.")
                    for i, nid in enumerate(all_tags_by_name[tag_name]):
                        log.info(f"  Duplicate {i+1}: {nid}")
        
        for tag_name in tag_names:
            await asyncio.sleep(0)
            
            if tag_name not in all_tags_by_name:
                log.warning(f"OEE tag not found in global tag list: {tag_name}")
                failed_validation.append(tag_name)
                continue
            
            # Try each node_id for this tag name
            # Priority: Pick the one with good status AND non-null value
            node_ids = all_tags_by_name[tag_name]
            best_node_id = None
            best_node_has_value = False
            
            for node_id in node_ids:
                try:
                    node = self.client.get_node(node_id)
                    data_value = await node.read_data_value()
                    
                    # Check if status is good
                    if data_value.StatusCode.is_good():
                        has_value = data_value.Value.Value is not None
                        
                        log.debug(f"  Checking {node_id}: status=Good, value={data_value.Value.Value}, has_value={has_value}")
                        
                        # Prefer nodes with actual values over nodes with None
                        if has_value:
                            # Found a node with good status AND actual value - this is the best choice
                            best_node_id = node_id
                            best_node_has_value = True
                            log.info(f"[BEST] OEE tag '{tag_name}' found with DATA: node_id={node_id}, value={data_value.Value.Value}")
                            break  # Found the best possible, stop searching
                        elif best_node_id is None:
                            # Node with good status but null value - use as fallback
                            best_node_id = node_id
                            log.debug(f"[FALLBACK] OEE tag '{tag_name}' node {node_id} has good status but null value")
                    else:
                        log.debug(f"OEE tag '{tag_name}' node {node_id} has bad status: {data_value.StatusCode}")
                except Exception as e:
                    log.debug(f"OEE tag '{tag_name}' node {node_id} read failed: {e}")
                    continue
            
            if best_node_id:
                nodes_to_subscribe.append((best_node_id, tag_name))
                if best_node_has_value:
                    log.info(f"[VALID] OEE tag '{tag_name}' selected node_id: {best_node_id} (has data)")
                else:
                    log.warning(f"[VALID-NO-DATA] OEE tag '{tag_name}' selected node_id: {best_node_id} (no data yet)")
            else:
                log.warning(f"[INVALID] OEE tag '{tag_name}' - no valid node found among {len(node_ids)} candidates")
                failed_validation.append(tag_name)
        
        return nodes_to_subscribe, failed_validation
    
    async def subscribe_oee_tags(self, nodes_to_subscribe, subscription):
        """Subscribe to OEE tags."""
        subscribed_count = 0
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.01)
            
            try:
                node = self.client.get_node(node_id)
                await subscription.subscribe_data_change(node)
                subscribed_count += 1
                log.info(f"Subscribed to OEE tag: {tag_name}")
            except Exception as e:
                log.error(f"Failed to subscribe to OEE tag {tag_name}: {e}")
        return subscribed_count
    
    async def read_initial_oee_values(self, nodes_to_subscribe, handler):
        """Read initial OEE tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await handler.handle_tag_data_change(
                    node_id,
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for OEE tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for OEE tag {tag_name}: {e}")
    
    async def read_initial_operating_hours_values(self, nodes_to_subscribe):
        """Read initial operating hours tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.operating_hours_handler.handle_state_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for operating hours tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for operating hours tag {tag_name}: {e}")
    
    async def read_initial_performance_operating_hours_values(self, nodes_to_subscribe):
        """Read initial performance operating hours tag values (state + bottle + speed)."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.performance_operating_hours_handler.handle_tag_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for performance operating hours tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for performance operating hours tag {tag_name}: {e}")
    
    async def read_initial_dashboard_subarea13_values(self, nodes_to_subscribe):
        """Read initial dashboard subarea13 tag values (state + operating hours + bottles)."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.dashboard_subarea13_handler.handle_tag_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for dashboard subarea13 tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for dashboard subarea13 tag {tag_name}: {e}")
    
    async def read_initial_equipment_speed_values(self, nodes_to_subscribe):
        """Read initial equipment speed tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.equipment_speed_handler.handle_tag_data_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for equipment speed tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for equipment speed tag {tag_name}: {e}")
    
    async def read_initial_time_quality_values(self, nodes_to_subscribe):
        """Read initial time quality tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.time_quality_handler.handle_tag_data_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
                log.info(f"Read initial value for time quality tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for time quality tag {tag_name}: {e}")
    
    async def read_initial_efficiency_values(self, nodes_to_subscribe):
        """Read initial efficiency tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                await self.efficiency_handler.handle_tag_data_change(
                    tag_name,
                    initial_value.Value.Value,
                    initial_value.SourceTimestamp or initial_value.ServerTimestamp
                )
            except Exception as e:
                log.exception(f"Error reading initial efficiency value for {tag_name}: {e}")
    
    async def read_initial_equipment_status_values(self, nodes_to_subscribe):
        """Read initial equipment status tag values."""
        await asyncio.sleep(0.2)
        
        for node_id, tag_name in nodes_to_subscribe:
            await asyncio.sleep(0.05)
            
            try:
                node = self.client.get_node(node_id)
                initial_value = await node.read_data_value()
                self.equipment_status_handler.update_tag_value(
                    tag_name,
                    initial_value.Value.Value
                )
                log.info(f"Initial equipment status value read: {tag_name} = {initial_value.Value.Value}")
                log.info(f"Read initial value for efficiency tag: {tag_name} = {initial_value.Value.Value}")
            except Exception as e:
                log.error(f"Failed to read initial value for efficiency tag {tag_name}: {e}")


def main():
    """Main entry point for the application"""
    app = QApplication(sys.argv)
    
    # Prevent app from quitting when config dialog closes
    # We'll manually control when the app exits
    app.setQuitOnLastWindowClosed(False)
    
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    controller = App()
    
    # Show config dialog first
    controller.show_config_dialog()
    
    # Cleanup connection pools when app exits
    def cleanup():
        """Cleanup both async and sync database pools"""
        try:
            # Close async pool
            loop = asyncio.get_event_loop()
            if loop and not loop.is_closed():
                loop.run_until_complete(close_async_pool())
            log.info("Async pool closed")
        except Exception as e:
            log.error(f"Error closing async pool: {e}")
        
        try:
            # Close sync pool
            close_all_pools()
            log.info("Sync pool closed")
        except Exception as e:
            log.error(f"Error closing sync pool: {e}")
        
        log.info(" All database connections closed")
    
    app.aboutToQuit.connect(cleanup)

    with loop:
        loop.run_forever()


if __name__ == "__main__":
    main()
