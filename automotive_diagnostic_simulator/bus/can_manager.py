"""Utilities for creating and interacting with virtual CAN buses.

The simulator relies on :mod:`python-can` to provide event-driven access to the
CAN data link layer.  The :class:`CANManager` orchestrates bus creation,
provides convenience wrappers for sending messages and keeps track of active
listeners so that resources can be released cleanly during shutdown.
"""

from __future__ import annotations

import logging
import platform
from dataclasses import dataclass
from typing import Dict, Iterable, Optional

import can

LOGGER = logging.getLogger(__name__)


@dataclass
class BusConfig:
    """Configuration used when instantiating a CAN bus."""

    channel: str
    bitrate: int = 500_000
    interface: Optional[str] = None


class CANManager:
    """Create and maintain one or more CAN buses backed by :mod:`python-can`."""

    def __init__(self, bus_configs: Optional[Iterable[BusConfig]] = None) -> None:
        self._bus_configs = list(bus_configs) if bus_configs else [
            BusConfig(channel="vcan0"),
            BusConfig(channel="vcan1"),
        ]
        self._buses: Dict[str, can.ThreadSafeBus] = {}
        self._notifiers: Dict[str, can.Notifier] = {}

    def start(self) -> None:
        """Instantiate all configured CAN buses."""

        for config in self._bus_configs:
            if config.channel in self._buses:
                continue
            bus = self._create_bus(config)
            self._buses[config.channel] = bus
            LOGGER.info("Created CAN bus %s (interface=%s)", config.channel, bus.channel_info)

    def _create_bus(self, config: BusConfig) -> can.ThreadSafeBus:
        """Create a CAN bus with sensible defaults and graceful fallbacks."""

        interface = config.interface
        if interface is None:
            if platform.system() == "Linux":
                interface = "socketcan"
            else:
                interface = "virtual"

        creation_kwargs = {
            "channel": config.channel,
            "bitrate": config.bitrate,
            "interface": interface,
        }

        if interface in {"socketcan", "virtual", "pcan"}:
            # Enable loopback so components sharing the same python-can bus
            # instance receive each other's frames, even when injected via the
            # same underlying socket.
            creation_kwargs["receive_own_messages"] = True

        try:
            return can.ThreadSafeBus(**creation_kwargs)  # type: ignore[arg-type]
        except OSError as error:
            LOGGER.warning(
                "Failed to create bus %s via interface %s: %s", config.channel, interface, error
            )
            if interface != "virtual":
                LOGGER.info("Retrying bus creation using python-can's virtual interface")
                creation_kwargs["interface"] = "virtual"
                return can.ThreadSafeBus(**creation_kwargs)  # type: ignore[arg-type]
            raise

    def get_bus(self, channel: str) -> can.ThreadSafeBus:
        """Retrieve the :class:`python-can.BusABC` associated with ``channel``."""

        try:
            return self._buses[channel]
        except KeyError as exc:
            raise KeyError(f"Unknown CAN channel: {channel}") from exc

    def add_listener(self, channel: str, listener: can.Listener) -> None:
        """Attach a listener to an existing bus using a shared notifier."""

        bus = self.get_bus(channel)
        notifier = self._notifiers.get(channel)
        if notifier is None:
            notifier = can.Notifier(bus, [listener], timeout=0.1)
            self._notifiers[channel] = notifier
            return

        notifier.listeners.append(listener)

    def remove_listener(self, channel: str, listener: can.Listener) -> None:
        """Detach a previously registered listener if present."""

        notifier = self._notifiers.get(channel)
        if notifier is None:
            return
        notifier.remove_listener(listener)
        if not notifier.listeners:
            notifier.stop()
            self._notifiers.pop(channel, None)

    def send_message(self, channel: str, message: can.Message) -> None:
        """Send a CAN message on the specified channel, logging any failures."""

        bus = self.get_bus(channel)
        try:
            bus.send(message)
            LOGGER.debug(
                "TX on %s | id=0x%03X dlc=%d data=%s",
                channel,
                message.arbitration_id,
                message.dlc,
                message.data.hex(" "),
            )
        except can.CanError as error:
            LOGGER.error("Failed to send message on %s: %s", channel, error)

    def shutdown(self) -> None:
        """Gracefully dispose of notifiers and close the underlying buses."""

        for notifier in self._notifiers.values():
            notifier.stop()
        self._notifiers.clear()

        for channel, bus in self._buses.items():
            LOGGER.info("Stopping CAN bus %s", channel)
            bus.shutdown()

        self._buses.clear()
