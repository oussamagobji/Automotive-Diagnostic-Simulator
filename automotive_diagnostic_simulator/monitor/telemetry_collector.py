"""Listener that aggregates CAN telemetry for dashboards or logging."""

from __future__ import annotations

import threading
import time
from typing import Dict, Optional

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager
from automotive_diagnostic_simulator.diagnostic.pid_definitions import lookup_pid
from automotive_diagnostic_simulator.utils.can_message_builder import IsoTpReassembler


class TelemetryCollector(can.Listener):
    """Collect decoded PID data and broadcast telemetry for display layers."""

    def __init__(
        self,
        manager: CANManager,
        channels: Optional[tuple[str, ...]] = None,
        engine_response_id: int = 0x7E8,
        abs_message_id: int = 0x1A0,
        infotainment_message_id: int = 0x5A0,
    ) -> None:
        self._manager = manager
        self._channels = channels or ("vcan0", "vcan1")
        self._engine_response_id = engine_response_id
        self._abs_message_id = abs_message_id
        self._infotainment_message_id = infotainment_message_id
        self._lock = threading.Lock()
        self._reassembler = IsoTpReassembler()
        self._latest_pids: Dict[int, Dict[str, float | str]] = {}
        self._latest_abs: Dict[str, float] = {}
        self._latest_infotainment: Dict[str, str | int] = {}
        self._timestamps: Dict[str, float] = {}

    def start(self) -> None:
        """Register the collector with the CAN manager."""

        for channel in self._channels:
            self._manager.add_listener(channel, self)

    def stop(self) -> None:
        """Detach the collector from all buses."""

        for channel in self._channels:
            self._manager.remove_listener(channel, self)

    def on_message_received(self, message: can.Message) -> None:
        if message.arbitration_id == self._engine_response_id:
            payload = self._reassembler.add_frame(message)
            if payload:
                self._handle_engine_payload(payload.payload)
            return

        if message.arbitration_id == self._abs_message_id:
            self._handle_abs_payload(message.data)
            return

        if message.arbitration_id == self._infotainment_message_id:
            self._handle_infotainment_payload(message.data)

    def snapshot(self) -> Dict[str, object]:
        """Return a copy of the most recent telemetry."""

        with self._lock:
            return {
                "pids": {
                    f"0x{pid:02X}": dict(entry)
                    for pid, entry in sorted(self._latest_pids.items())
                },
                "abs": dict(self._latest_abs),
                "infotainment": dict(self._latest_infotainment),
                "timestamps": dict(self._timestamps),
            }

    def _handle_engine_payload(self, payload: bytes) -> None:
        if len(payload) < 2:
            return
        service = payload[0]
        if (service & 0x40) == 0:
            return
        mode = service & 0x3F
        pid = payload[1]
        definition = lookup_pid(mode, pid)
        if not definition:
            return
        value = definition.decoder(payload[2:])
        with self._lock:
            self._latest_pids[pid] = {
                "description": definition.description,
                "unit": definition.unit,
                "value": value,
            }
            self._timestamps[f"pid_0x{pid:02X}"] = time.time()

    def _handle_abs_payload(self, payload: bytes) -> None:
        if len(payload) < 3:
            return
        front_speed = float(payload[0])
        rear_speed = float(payload[1])
        brake_pressure = float(payload[2])
        with self._lock:
            self._latest_abs = {
                "front_wheel_speed": front_speed,
                "rear_wheel_speed": rear_speed,
                "brake_pressure": brake_pressure,
            }
            self._timestamps["abs"] = time.time()

    def _handle_infotainment_payload(self, payload: bytes) -> None:
        if len(payload) < 5:
            return
        station = payload[:3].decode("ascii", errors="ignore").strip() or "N/A"
        volume = int(payload[3])
        uptime = int(payload[4])
        with self._lock:
            self._latest_infotainment = {
                "station": station,
                "volume": volume,
                "uptime_counter": uptime,
            }
            self._timestamps["infotainment"] = time.time()
