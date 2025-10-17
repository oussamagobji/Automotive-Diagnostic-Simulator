"""Implementation of a simple engine control unit (ECU) model."""

from __future__ import annotations

import logging
import math
import time
from typing import Callable, Dict, Sequence

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager
from automotive_diagnostic_simulator.diagnostic.pid_definitions import (
    MODE_CURRENT_DATA,
    MODE_VEHICLE_INFO,
    VIN_DEFINITION,
    lookup_pid,
)
from automotive_diagnostic_simulator.utils.can_message_builder import build_isotp_responses

from .base_ecu import BaseECU

LOGGER = logging.getLogger(__name__)


class EngineECU(BaseECU):
    """Simulates powertrain responses for a subset of OBD-II requests."""

    def __init__(
        self,
        manager: CANManager,
        listen_channel: str = "vcan0",
        request_ids: Sequence[int] = (0x7DF, 0x7E0),
        response_id: int = 0x7E8,
    ) -> None:
        super().__init__(
            name="EngineECU",
            manager=manager,
            listen_channel=listen_channel,
            respond_channel=listen_channel,
            request_ids=request_ids,
        )
        self._response_id = response_id
        self._vin = "WVWZZZ1JZXW000001"
        self._start_time = time.monotonic()
        self._value_generators: Dict[int, Callable[[], float]] = {
            0x04: self._simulate_engine_load,
            0x05: self._simulate_coolant_temperature,
            0x0C: self._simulate_rpm,
            0x0D: self._simulate_vehicle_speed,
            0x0F: self._simulate_intake_air_temperature,
            0x0B: self._simulate_manifold_pressure,
            0x10: self._simulate_mass_air_flow,
            0x11: self._simulate_throttle_position,
            0x1F: self._simulate_runtime,
            0x2F: self._simulate_fuel_level,
        }

    def handle_message(self, message: can.Message) -> None:
        """Parse an incoming diagnostic request and craft a response."""

        data = bytes(message.data)
        if len(data) < 3:
            LOGGER.debug("%s received malformed request: %s", self.name, data.hex(" "))
            return

        mode = data[1]
        pid = data[2]
        if mode == MODE_CURRENT_DATA:
            definition = lookup_pid(mode, pid)
            if not definition:
                LOGGER.debug("PID 0x%02X not implemented", pid)
                return
            generator = self._value_generators.get(pid)
            if generator is None:
                LOGGER.debug("No generator configured for PID 0x%02X", pid)
                return
            value = generator()
            encoded = definition.encoder(value)
            payload = bytes([(0x40 | mode), pid]) + encoded
            frames = build_isotp_responses(self._response_id, payload)
            self.send_frames(frames)
            LOGGER.info(
                "%s responded to PID 0x%02X with value %.2f %s",
                self.name,
                pid,
                value,
                definition.unit,
            )
            return

        if mode == MODE_VEHICLE_INFO and pid == VIN_DEFINITION.pid:
            payload = bytes([0x40 | mode, pid]) + self._vin.encode("ascii")
            frames = build_isotp_responses(self._response_id, payload)
            self.send_frames(frames, delay=0.005)
            LOGGER.info("%s provided VIN %s", self.name, self._vin)
            return

        LOGGER.debug("Unsupported diagnostic mode 0x%02X", mode)

    def _simulate_engine_load(self) -> float:
        """Generate a pseudo-realistic engine load percentage."""

        tick = time.monotonic()
        return 30 + 25 * math.sin(tick / 5) + 15 * math.sin(tick / 11)

    def _simulate_coolant_temperature(self) -> float:
        """Simulate coolant temperature oscillating near normal operating levels."""

        tick = time.monotonic()
        return 88 + 3 * math.sin(tick / 17)

    def _simulate_rpm(self) -> float:
        """Simulate an engine RPM trace that varies smoothly over time."""

        tick = time.monotonic()
        base = 900 + 1500 * abs(math.sin(tick / 8))
        return base

    def _simulate_vehicle_speed(self) -> float:
        """Produce a plausible vehicle speed profile."""

        tick = time.monotonic()
        speed = 40 + 30 * abs(math.sin(tick / 6))
        return speed

    def _simulate_intake_air_temperature(self) -> float:
        """Estimate intake air temperature near ambient values."""

        tick = time.monotonic()
        return 25 + 2.5 * math.sin(tick / 9)

    def _simulate_manifold_pressure(self) -> float:
        """Generate manifold absolute pressure in kilopascals."""

        tick = time.monotonic()
        return 85 + 20 * math.sin(tick / 7)

    def _simulate_mass_air_flow(self) -> float:
        """Approximate mass air flow in grams/second."""

        tick = time.monotonic()
        return 12 + 6 * abs(math.sin(tick / 5)) + 3 * math.sin(tick / 3)

    def _simulate_throttle_position(self) -> float:
        """Model throttle opening as a smooth oscillation."""

        tick = time.monotonic()
        return 18 + 42 * abs(math.sin(tick / 4.5))

    def _simulate_runtime(self) -> float:
        """Return elapsed time since the ECU instance started."""

        return max(0.0, time.monotonic() - self._start_time)

    def _simulate_fuel_level(self) -> float:
        """Simulate a slowly varying fuel level percentage."""

        tick = time.monotonic()
        return 65 + 5 * math.sin(tick / 60)
