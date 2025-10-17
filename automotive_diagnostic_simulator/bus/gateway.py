"""Implementation of a simple gateway ECU that bridges two CAN networks."""

from __future__ import annotations

import logging
import time
from typing import Dict, Tuple

import can

from .can_manager import CANManager

LOGGER = logging.getLogger(__name__)


class CANGateway:
    """Route CAN frames between two virtual networks with basic filtering."""

    def __init__(
        self,
        manager: CANManager,
        channel_a: str = "vcan0",
        channel_b: str = "vcan1",
        propagation_delay: float = 0.002,
    ) -> None:
        self._manager = manager
        self._channel_a = channel_a
        self._channel_b = channel_b
        self._propagation_delay = propagation_delay
        self._leg_a = _GatewayLeg(self, channel_a, channel_b)
        self._leg_b = _GatewayLeg(self, channel_b, channel_a)
        self._recent_messages: Dict[Tuple[str, str, int, bytes], float] = {}
        self._recent_expiry = 0.05

    def start(self) -> None:
        """Begin bridging traffic between the configured channels."""

        LOGGER.info(
            "Starting CAN gateway between %s and %s", self._channel_a, self._channel_b
        )
        self._manager.add_listener(self._channel_a, self._leg_a)
        self._manager.add_listener(self._channel_b, self._leg_b)

    def stop(self) -> None:
        """Stop the gateway worker threads and flush routing state."""

        LOGGER.info("Stopping CAN gateway")
        self._manager.remove_listener(self._channel_a, self._leg_a)
        self._manager.remove_listener(self._channel_b, self._leg_b)
        self._recent_messages.clear()

    def _should_forward(
        self, source_channel: str, destination_channel: str, message: can.Message
    ) -> bool:
        """Determine whether ``message`` should be relayed to ``destination_channel``."""

        key = (source_channel, destination_channel, message.arbitration_id, bytes(message.data))
        now = time.monotonic()
        last_seen = self._recent_messages.get(key)
        if last_seen and (now - last_seen) < self._recent_expiry:
            return False
        self._recent_messages[key] = now
        return True

    def _purge_expired_entries(self) -> None:
        """Remove routing fingerprints that have aged past the expiry threshold."""

        now = time.monotonic()
        to_delete = [key for key, timestamp in self._recent_messages.items() if (now - timestamp) > self._recent_expiry]
        for key in to_delete:
            self._recent_messages.pop(key, None)

    def forward(self, source_channel: str, destination_channel: str, message: can.Message) -> None:
        """Forward ``message`` from ``source_channel`` to ``destination_channel`` if allowed."""

        self._purge_expired_entries()
        if not self._should_forward(source_channel, destination_channel, message):
            return
        forwarded_message = can.Message(
            arbitration_id=message.arbitration_id,
            data=bytes(message.data),
            is_extended_id=message.is_extended_id,
        )
        time.sleep(self._propagation_delay)
        self._manager.send_message(destination_channel, forwarded_message)
        LOGGER.debug(
            "Gateway forwarded id=0x%03X from %s to %s",
            message.arbitration_id,
            source_channel,
            destination_channel,
        )


class _GatewayLeg(can.Listener):
    """Internal listener that feeds frames into the parent gateway."""

    def __init__(self, gateway: CANGateway, source_channel: str, destination_channel: str) -> None:
        self._gateway = gateway
        self._source = source_channel
        self._destination = destination_channel

    def on_message_received(self, message: can.Message) -> None:
        self._gateway.forward(self._source, self._destination, message)
