"""Helpers for constructing and parsing CAN frames used by the simulator.

The project implements a lightweight ISO-TP style framing scheme on top of
CAN to deliver OBD-II diagnostic payloads.  This module centralises the
creation of request frames, segmentation of multi-frame responses and the
reassembly logic required by the diagnostic tester.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

import can

_FILL_BYTE = 0x00


@dataclass
class IsoTpPayload:
    """Container describing a fully reassembled ISO-TP payload.

    Attributes
    ----------
    arbitration_id:
        The CAN arbitration identifier used by the sender.
    payload:
        The payload bytes that were transported across one or more CAN frames.
    """

    arbitration_id: int
    payload: bytes


class IsoTpReassembler:
    """Rebuild ISO-TP payloads from a stream of CAN frames.

    The class maintains a buffer per arbitration identifier and handles the
    sequencing rules defined by the ISO-TP (ISO 15765-2) standard.  Only the
    features required by the simulator are implemented; flow control frames are
    not modelled because the ECUs always transmit responses at a manageable
    cadence.
    """

    def __init__(self) -> None:
        self._partial_payloads: Dict[int, bytearray] = {}
        self._expected_lengths: Dict[int, int] = {}
        self._next_sequence_number: Dict[int, int] = {}

    def add_frame(self, message: can.Message) -> Optional[IsoTpPayload]:
        """Add a CAN message to the reassembler.

        Parameters
        ----------
        message:
            The CAN message carrying ISO-TP segmented data.

        Returns
        -------
        IsoTpPayload or ``None``
            Fully reconstructed payload when the last frame is processed or
            ``None`` if more frames are required.
        """

        data = bytes(message.data)
        pci = data[0]
        frame_type = pci >> 4

        if frame_type == 0x0:
            length = pci & 0x0F
            payload = data[1 : 1 + length]
            return IsoTpPayload(message.arbitration_id, payload)

        if frame_type == 0x1:
            length = ((pci & 0x0F) << 8) | data[1]
            payload_start = data[2:]
            self._partial_payloads[message.arbitration_id] = bytearray(payload_start)
            self._expected_lengths[message.arbitration_id] = length
            self._next_sequence_number[message.arbitration_id] = 1
            return None

        if frame_type == 0x2:
            sequence_number = pci & 0x0F
            expected_sequence = self._next_sequence_number.get(message.arbitration_id)
            if expected_sequence is None or sequence_number != expected_sequence:
                self._reset(message.arbitration_id)
                return None

            self._next_sequence_number[message.arbitration_id] = (sequence_number + 1) & 0x0F
            buffer = self._partial_payloads.get(message.arbitration_id)
            if buffer is None:
                return None
            buffer.extend(data[1:])

            expected_length = self._expected_lengths.get(message.arbitration_id)
            if expected_length is None:
                return None

            if len(buffer) >= expected_length:
                payload = bytes(buffer[:expected_length])
                self._reset(message.arbitration_id)
                return IsoTpPayload(message.arbitration_id, payload)

        return None

    def _reset(self, arbitration_id: int) -> None:
        """Clear any cached state for the provided arbitration identifier."""

        self._partial_payloads.pop(arbitration_id, None)
        self._expected_lengths.pop(arbitration_id, None)
        self._next_sequence_number.pop(arbitration_id, None)


def build_obd_request(arbitration_id: int, mode: int, pid: int) -> can.Message:
    """Construct an OBD-II request frame compatible with ISO-TP single frames.

    Parameters
    ----------
    arbitration_id:
        Identifier for the request.  ``0x7DF`` is the functional broadcast ID
        defined by the OBD-II specification.
    mode:
        Diagnostic service number (for example 0x01 for current powertrain data).
    pid:
        Parameter identifier to query.  Only a subset is implemented by the
        simulator but any value can be encoded.

    Returns
    -------
    can.Message
        The CAN message ready to be sent via :mod:`python-can`.
    """

    payload = bytes([mode, pid])
    data = bytes([len(payload)]) + payload + bytes([_FILL_BYTE] * (8 - (len(payload) + 1)))
    return can.Message(arbitration_id=arbitration_id, data=data, is_extended_id=False)


def build_isotp_responses(arbitration_id: int, payload: bytes) -> List[can.Message]:
    """Generate CAN frames implementing ISO-TP segmentation for a payload.

    Parameters
    ----------
    arbitration_id:
        Identifier used by the responding ECU.
    payload:
        Raw OBD-II payload (service byte followed by PID and the data bytes).

    Returns
    -------
    list of can.Message
        The frames that need to be transmitted sequentially.
    """

    if len(payload) <= 7:
        data = bytes([len(payload)]) + payload
        padded = data + bytes([_FILL_BYTE] * (8 - len(data)))
        return [can.Message(arbitration_id=arbitration_id, data=padded, is_extended_id=False)]

    length = len(payload)
    first_byte = 0x10 | ((length >> 8) & 0x0F)
    first_frame = bytes([first_byte, length & 0xFF]) + payload[:6]
    first_frame = first_frame + bytes([_FILL_BYTE] * (8 - len(first_frame)))

    frames = [
        can.Message(arbitration_id=arbitration_id, data=first_frame, is_extended_id=False)
    ]

    remaining = payload[6:]
    sequence_number = 1

    while remaining:
        chunk = remaining[:7]
        remaining = remaining[7:]
        frame_data = bytes([0x20 | (sequence_number & 0x0F)]) + chunk
        frame_data = frame_data + bytes([_FILL_BYTE] * (8 - len(frame_data)))
        frames.append(
            can.Message(arbitration_id=arbitration_id, data=frame_data, is_extended_id=False)
        )
        sequence_number = (sequence_number + 1) & 0x0F
        if sequence_number == 0:
            sequence_number = 1

    return frames
