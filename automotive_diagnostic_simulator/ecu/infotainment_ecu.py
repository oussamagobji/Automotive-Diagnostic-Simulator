"""Infotainment ECU simulator broadcasting cabin-related data."""

from __future__ import annotations

import logging
import random
import threading
import time

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager

LOGGER = logging.getLogger(__name__)


class InfotainmentECU:
    """Broadcast simplified infotainment metrics on a dedicated CAN bus."""

    _STATIONS = [
        "JazzFM",
        "News24",
        "Top40",
        "Classic",
        "Podcasts",
    ]

    def __init__(
        self,
        manager: CANManager,
        channel: str = "vcan1",
        broadcast_id: int = 0x5A0,
        interval: float = 0.5,
    ) -> None:
        self._manager = manager
        self._channel = channel
        self._broadcast_id = broadcast_id
        self._interval = interval
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._loop,
            name="InfotainmentECU-loop",
            daemon=True,
        )
        self._current_station = random.choice(self._STATIONS)
        self._volume = 12

    def start(self) -> None:
        """Start broadcasting infotainment metrics."""

        LOGGER.info("Starting infotainment ECU on %s", self._channel)
        self._stop_event.clear()
        if not self._thread.is_alive():
            self._thread = threading.Thread(
                target=self._loop,
                name="InfotainmentECU-loop",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        """Stop the infotainment broadcast loop."""

        LOGGER.info("Stopping infotainment ECU")
        self._stop_event.set()
        self._thread.join(timeout=1.0)

    def _loop(self) -> None:
        """Publish randomised infotainment state at a relaxed cadence."""

        while not self._stop_event.is_set():
            timestamp = time.monotonic()
            if random.random() < 0.1:
                self._current_station = random.choice(self._STATIONS)
            self._volume = max(0, min(30, self._volume + random.choice([-1, 0, 1])))

            station_bytes = self._current_station.encode("ascii")[:3]
            station_bytes = station_bytes.ljust(3, b" ")
            data = station_bytes + bytes([self._volume, int(timestamp) & 0xFF, 0, 0, 0])

            message = can.Message(
                arbitration_id=self._broadcast_id,
                data=data,
                is_extended_id=False,
            )
            self._manager.send_message(self._channel, message)
            LOGGER.debug(
                "Infotainment broadcast station=%s volume=%d",
                self._current_station,
                self._volume,
            )
            time.sleep(self._interval)
