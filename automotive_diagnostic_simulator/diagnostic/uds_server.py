"""Lightweight UDS (ISO 14229) responder built on top of udsoncan."""

from __future__ import annotations

import logging
import time
from typing import Dict

import can
from udsoncan import DidCodec

from automotive_diagnostic_simulator.bus.can_manager import CANManager
from automotive_diagnostic_simulator.utils.can_message_builder import (
    IsoTpReassembler,
    build_isotp_responses,
)

LOGGER = logging.getLogger(__name__)


class _ASCIIStringCodec(DidCodec):
    """Codec leveraging udsoncan helpers for textual DIDs."""

    def encode(self, data: str) -> bytes:
        return data.encode("ascii")

    def decode(self, payload: bytes) -> str:
        return payload.decode("ascii", errors="ignore")


class _Unsigned16Codec(DidCodec):
    """Codec for simple unsigned 16-bit integer values."""

    def encode(self, data: int) -> bytes:
        value = max(0, min(0xFFFF, int(data)))
        return bytes([(value >> 8) & 0xFF, value & 0xFF])

    def decode(self, payload: bytes) -> int:
        if len(payload) < 2:
            return 0
        return (payload[0] << 8) | payload[1]


class UDSServer(can.Listener):
    """Respond to a subset of UDS ReadDataByIdentifier requests."""

    def __init__(
        self,
        manager: CANManager,
        channel: str = "vcan0",
        request_id: int = 0x600,
        response_id: int = 0x650,
    ) -> None:
        self._manager = manager
        self._channel = channel
        self._request_id = request_id
        self._response_id = response_id
        self._reassembler = IsoTpReassembler()
        self._codecs: Dict[int, DidCodec] = {
            0xF190: _ASCIIStringCodec(),
            0xF18C: _ASCIIStringCodec(),
            0xF110: _Unsigned16Codec(),
        }
        self._values: Dict[int, object] = {
            0xF190: "WVWZZZ1JZXW000001",  # Vehicle identification number
            0xF18C: "SIM-ENGINE-CTRL",    # ECU name string
            0xF110: 0x0123,               # ECU software version mock
        }

    def start(self) -> None:
        LOGGER.info(
            "UDS responder listening on %s for 0x%03X requests", self._channel, self._request_id
        )
        self._manager.add_listener(self._channel, self)

    def stop(self) -> None:
        self._manager.remove_listener(self._channel, self)

    def on_message_received(self, message: can.Message) -> None:
        if message.arbitration_id != self._request_id:
            return
        payload = self._reassembler.add_frame(message)
        if payload is None:
            return
        self._handle_payload(payload.payload)

    def _handle_payload(self, payload: bytes) -> None:
        if not payload:
            return
        service = payload[0]
        if service == 0x22 and len(payload) >= 3:
            did = (payload[1] << 8) | payload[2]
            self._handle_read_data_by_identifier(did)
            return
        # Negative response: service not supported
        self._send_negative_response(service, 0x11)

    def _handle_read_data_by_identifier(self, did: int) -> None:
        codec = self._codecs.get(did)
        value = self._values.get(did)
        if codec is None or value is None:
            # Request out of range
            self._send_negative_response(0x22, 0x31)
            return
        encoded = codec.encode(value)
        response_payload = bytes([0x62, (did >> 8) & 0xFF, did & 0xFF]) + encoded
        frames = build_isotp_responses(self._response_id, response_payload)
        for frame in frames:
            time.sleep(0.002)
            self._manager.send_message(self._channel, frame)
        LOGGER.info("UDS responded to DID 0x%04X", did)

    def _send_negative_response(self, service: int, code: int) -> None:
        payload = bytes([0x7F, service, code])
        frames = build_isotp_responses(self._response_id, payload)
        for frame in frames:
            self._manager.send_message(self._channel, frame)
        LOGGER.debug("UDS negative response for service 0x%02X (code 0x%02X)", service, code)
