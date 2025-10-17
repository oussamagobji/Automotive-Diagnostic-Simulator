"""PID definitions and helper routines for translating raw OBD-II data.

The simulator exposes a curated subset of parameter identifiers (PIDs) to keep
things approachable while still covering a variety of encoding styles.  Each
PID definition includes metadata and callable helpers that convert between
physical values and on-the-wire byte representations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Optional

MODE_CURRENT_DATA = 0x01
MODE_VEHICLE_INFO = 0x09


@dataclass(frozen=True)
class PIDDefinition:
    """Describe how to encode and decode a specific OBD-II PID."""

    mode: int
    pid: int
    description: str
    unit: str
    bytes_required: int
    encoder: Callable[[float], bytes]
    decoder: Callable[[bytes], float]


@dataclass(frozen=True)
class TextualPIDDefinition:
    """Simple wrapper for PIDs that carry textual information (e.g. VIN)."""

    mode: int
    pid: int
    description: str
    formatter: Callable[[bytes], str]


def _encode_percentage(value: float) -> bytes:
    """Encode a percentage value according to the OBD-II specification."""

    raw = max(0, min(100, value))
    encoded = int(round(raw * 255 / 100))
    return bytes([encoded])


def _decode_percentage(payload: bytes) -> float:
    """Inverse of :func:`_encode_percentage`."""

    if not payload:
        return 0.0
    return (payload[0] * 100) / 255


def _encode_temperature_celsius(value: float) -> bytes:
    """Encode a temperature where 0 bytes == -40°C."""

    encoded = int(round(value + 40))
    encoded = max(0, min(255, encoded))
    return bytes([encoded])


def _decode_temperature_celsius(payload: bytes) -> float:
    """Decode a temperature encoded using the standard OBD-II offset scheme."""

    if not payload:
        return -40.0
    return payload[0] - 40


def _encode_rpm(value: float) -> bytes:
    """Encode engine speed in revolutions per minute."""

    encoded = int(round(value * 4))
    encoded = max(0, min(0xFFFF, encoded))
    return bytes([(encoded >> 8) & 0xFF, encoded & 0xFF])


def _decode_rpm(payload: bytes) -> float:
    """Decode engine speed back into RPM."""

    if len(payload) < 2:
        return 0.0
    raw = (payload[0] << 8) | payload[1]
    return raw / 4


def _encode_speed(value: float) -> bytes:
    """Encode vehicle speed in kilometres per hour."""

    encoded = int(round(value))
    encoded = max(0, min(255, encoded))
    return bytes([encoded])


def _decode_speed(payload: bytes) -> float:
    """Decode a speed value back into kilometres per hour."""

    if not payload:
        return 0.0
    return float(payload[0])


def _encode_pressure_kpa(value: float) -> bytes:
    """Encode manifold absolute pressure in kilopascals."""

    encoded = int(round(max(0.0, min(255.0, value))))
    return bytes([encoded])


def _decode_pressure_kpa(payload: bytes) -> float:
    """Decode manifold absolute pressure encoded as a single byte."""

    if not payload:
        return 0.0
    return float(payload[0])


def _encode_maf(value: float) -> bytes:
    """Encode mass air flow (grams/second) with 0.01 precision."""

    raw = int(round(max(0.0, min(655.35, value)) * 100))
    return bytes([(raw >> 8) & 0xFF, raw & 0xFF])


def _decode_maf(payload: bytes) -> float:
    """Decode mass air flow back into grams/second."""

    if len(payload) < 2:
        return 0.0
    raw = (payload[0] << 8) | payload[1]
    return raw / 100.0


def _encode_runtime_seconds(value: float) -> bytes:
    """Encode engine runtime in seconds."""

    raw = int(round(max(0.0, min(65535.0, value))))
    return bytes([(raw >> 8) & 0xFF, raw & 0xFF])


def _decode_runtime_seconds(payload: bytes) -> float:
    """Decode engine runtime back into seconds."""

    if len(payload) < 2:
        return 0.0
    raw = (payload[0] << 8) | payload[1]
    return float(raw)


PID_LIBRARY: Dict[int, PIDDefinition] = {
    0x04: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x04,
        description="Calculated engine load",
        unit="%",
        bytes_required=1,
        encoder=_encode_percentage,
        decoder=_decode_percentage,
    ),
    0x05: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x05,
        description="Engine coolant temperature",
        unit="°C",
        bytes_required=1,
        encoder=_encode_temperature_celsius,
        decoder=_decode_temperature_celsius,
    ),
    0x0C: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x0C,
        description="Engine RPM",
        unit="RPM",
        bytes_required=2,
        encoder=_encode_rpm,
        decoder=_decode_rpm,
    ),
    0x0D: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x0D,
        description="Vehicle speed",
        unit="km/h",
        bytes_required=1,
        encoder=_encode_speed,
        decoder=_decode_speed,
    ),
    0x0F: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x0F,
        description="Intake air temperature",
        unit="°C",
        bytes_required=1,
        encoder=_encode_temperature_celsius,
        decoder=_decode_temperature_celsius,
    ),
    0x0B: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x0B,
        description="Intake manifold pressure",
        unit="kPa",
        bytes_required=1,
        encoder=_encode_pressure_kpa,
        decoder=_decode_pressure_kpa,
    ),
    0x10: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x10,
        description="Mass air flow",
        unit="g/s",
        bytes_required=2,
        encoder=_encode_maf,
        decoder=_decode_maf,
    ),
    0x11: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x11,
        description="Throttle position",
        unit="%",
        bytes_required=1,
        encoder=_encode_percentage,
        decoder=_decode_percentage,
    ),
    0x1F: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x1F,
        description="Run time since engine start",
        unit="s",
        bytes_required=2,
        encoder=_encode_runtime_seconds,
        decoder=_decode_runtime_seconds,
    ),
    0x2F: PIDDefinition(
        mode=MODE_CURRENT_DATA,
        pid=0x2F,
        description="Fuel level",
        unit="%",
        bytes_required=1,
        encoder=_encode_percentage,
        decoder=_decode_percentage,
    ),
}

VIN_DEFINITION = TextualPIDDefinition(
    mode=MODE_VEHICLE_INFO,
    pid=0x02,
    description="Vehicle Identification Number",
    formatter=lambda payload: payload.decode("ascii", errors="ignore"),
)


def lookup_pid(mode: int, pid: int) -> Optional[PIDDefinition]:
    """Return the numeric PID definition for the provided identifiers."""

    definition = PID_LIBRARY.get(pid)
    if definition and definition.mode == mode:
        return definition
    return None


def iter_supported_pids(mode: int = MODE_CURRENT_DATA) -> Iterable[PIDDefinition]:
    """Iterate through definitions that belong to the requested diagnostic mode."""

    return (definition for definition in PID_LIBRARY.values() if definition.mode == mode)
