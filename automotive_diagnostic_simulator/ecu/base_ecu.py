"""Common utilities shared by ECU implementations."""

from __future__ import annotations

import logging
import time
from typing import Iterable, Sequence

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager

LOGGER = logging.getLogger(__name__)


class BaseECU(can.Listener):
    """Base class providing a receive loop and helper methods for ECUs."""

    def __init__(
        self,
        name: str,
        manager: CANManager,
        listen_channel: str,
        respond_channel: str,
        request_ids: Iterable[int],
    ) -> None:
        self._name = name
        self._manager = manager
        self._listen_channel = listen_channel
        self._respond_channel = respond_channel
        self._request_ids = set(request_ids)

    @property
    def name(self) -> str:
        """Return the human readable name of the ECU."""

        return self._name

    def start(self) -> None:
        """Start the ECU receive loop."""

        LOGGER.info("Starting %s on channel %s", self._name, self._listen_channel)
        self._manager.add_listener(self._listen_channel, self)

    def stop(self) -> None:
        """Stop the ECU receive loop."""

        LOGGER.info("Stopping %s", self._name)
        self._manager.remove_listener(self._listen_channel, self)

    def on_message_received(self, message: can.Message) -> None:
        """Dispatch incoming frames from python-can's notifier."""

        if self._request_ids and message.arbitration_id not in self._request_ids:
            return
        LOGGER.debug(
            "%s RX id=0x%03X data=%s",
            self._name,
            message.arbitration_id,
            message.data.hex(" "),
        )
        try:
            self.handle_message(message)
        except Exception as error:  # pragma: no cover - defensive logging
            LOGGER.exception("Unhandled exception in %s: %s", self._name, error)

    def handle_message(self, message: can.Message) -> None:  # pragma: no cover - abstract
        """React to an incoming CAN message.

        Subclasses must implement application-specific logic to parse the
        message and respond as needed.
        """

        raise NotImplementedError

    def send_frames(self, frames: Sequence[can.Message], delay: float = 0.001) -> None:
        """Send frames sequentially on the response channel."""

        for frame in frames:
            time.sleep(delay)
            self._manager.send_message(self._respond_channel, frame)
