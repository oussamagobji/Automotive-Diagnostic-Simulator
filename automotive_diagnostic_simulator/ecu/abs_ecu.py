"""Anti-lock braking system (ABS) ECU simulator."""

from __future__ import annotations

import logging
import math
import threading
import time

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager

LOGGER = logging.getLogger(__name__)


class ABSECU:
    """Broadcast synthetic wheel speed and brake pressure measurements."""

    def __init__(
        self,
        manager: CANManager,
        channel: str = "vcan0",
        broadcast_id: int = 0x1A0,
        interval: float = 0.1,
    ) -> None:
        self._manager = manager
        self._channel = channel
        self._broadcast_id = broadcast_id
        self._interval = interval
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="ABSECU-loop", daemon=True)

    def start(self) -> None:
        """Start the continuous publishing loop."""

        LOGGER.info("Starting ABS ECU on channel %s", self._channel)
        self._stop_event.clear()
        if not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="ABSECU-loop", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the publishing loop."""

        LOGGER.info("Stopping ABS ECU")
        self._stop_event.set()
        self._thread.join(timeout=1.0)

    def _loop(self) -> None:
        """Publish wheel speed and brake pressure at a fixed cadence."""

        while not self._stop_event.is_set():
            timestamp = time.monotonic()
            wheel_speed = 45 + 10 * math.sin(timestamp / 4)
            rear_speed = 45 + 12 * math.sin(timestamp / 4 + math.pi / 4)
            brake_pressure = max(0, 50 * math.sin(timestamp / 2))

            data = bytes(
                [
                    int(max(0, min(255, wheel_speed))),
                    int(max(0, min(255, rear_speed))),
                    int(max(0, min(255, brake_pressure))),
                    0,
                    0,
                    0,
                    0,
                    0,
                ]
            )
            message = can.Message(
                arbitration_id=self._broadcast_id,
                data=data,
                is_extended_id=False,
            )
            self._manager.send_message(self._channel, message)
            LOGGER.debug(
                "ABS broadcast speed front=%.1f rear=%.1f pressure=%.1f",
                wheel_speed,
                rear_speed,
                brake_pressure,
            )
            time.sleep(self._interval)
