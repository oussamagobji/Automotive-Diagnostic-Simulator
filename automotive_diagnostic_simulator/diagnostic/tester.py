"""Interactive diagnostic tester capable of sending OBD-II requests."""

from __future__ import annotations

import logging
import queue
import time
from typing import Optional, Tuple

import can

from automotive_diagnostic_simulator.bus.can_manager import CANManager
from automotive_diagnostic_simulator.utils.can_message_builder import (
    IsoTpReassembler,
    build_obd_request,
    build_isotp_responses,
)
from .pid_definitions import (
    MODE_CURRENT_DATA,
    MODE_VEHICLE_INFO,
    PID_LIBRARY,
    VIN_DEFINITION,
    lookup_pid,
)

LOGGER = logging.getLogger(__name__)


class DiagnosticTester(can.Listener):
    """Send diagnostic requests and display decoded responses to the user."""

    def __init__(
        self,
        manager: CANManager,
        request_channel: str = "vcan0",
        receive_channel: str = "vcan0",
        functional_id: int = 0x7DF,
    ) -> None:
        self._manager = manager
        self._request_channel = request_channel
        self._receive_channel = receive_channel
        self._functional_id = functional_id
        self._uds_request_id = 0x600
        self._uds_response_id = 0x650
        self._reassembler = IsoTpReassembler()
        self._response_queue: "queue.Queue[Tuple[int, bytes, float]]" = queue.Queue()

    def start(self) -> None:
        """Start the listener thread that captures responses from the bus."""

        LOGGER.info("Starting diagnostic tester listening on %s", self._receive_channel)
        self._manager.add_listener(self._receive_channel, self)

    def stop(self) -> None:
        """Stop the listener thread."""

        LOGGER.info("Stopping diagnostic tester")
        self._manager.remove_listener(self._receive_channel, self)

    def on_message_received(self, message: can.Message) -> None:
        """Collect CAN frames and feed them into the ISO-TP reassembler."""

        LOGGER.debug(
            "Tester RX id=0x%03X data=%s",
            message.arbitration_id,
            message.data.hex(" "),
        )
        payload = self._reassembler.add_frame(message)
        if payload:
            self._response_queue.put((payload.arbitration_id, payload.payload, time.time()))

    def send_request(self, mode: int, pid: int) -> None:
        """Transmit an OBD-II request for ``mode``/``pid``."""

        message = build_obd_request(self._functional_id, mode, pid)
        self._manager.send_message(self._request_channel, message)
        LOGGER.info("Tester requested mode=0x%02X pid=0x%02X", mode, pid)

    def request_and_wait(
        self,
        mode: int,
        pid: int,
        timeout: float = 2.0,
    ) -> Optional[Tuple[int, bytes]]:
        """Send a request and return the decoded payload when available."""

        self.send_request(mode, pid)
        deadline = time.time() + timeout
        expected_service = 0x40 | mode

        while time.time() < deadline:
            remaining = deadline - time.time()
            try:
                arbitration_id, payload, _ = self._response_queue.get(timeout=max(0.0, remaining))
            except queue.Empty:
                break

            if not payload:
                continue
            if payload[0] != expected_service or len(payload) < 2 or payload[1] != pid:
                continue
            return arbitration_id, payload
        return None

    def run_cli(self) -> None:
        """Present a blocking command-line interface for interactive testing."""

        self.start()
        print("Interactive OBD-II tester. Enter commands like '01 0C' or type 'vin'.")
        print("Type 'help' to list supported PIDs or 'quit' to exit.")
        try:
            while True:
                user_input = input("tester> ").strip().lower()
                if user_input in {"quit", "exit"}:
                    break
                if user_input == "help":
                    self._print_supported_pids()
                    continue
                if user_input == "vin":
                    result = self.request_and_wait(MODE_VEHICLE_INFO, VIN_DEFINITION.pid)
                    if result is None:
                        print("No response received")
                        continue
                    _, payload = result
                    vin = VIN_DEFINITION.formatter(payload[2:])
                    print(f"VIN: {vin}")
                    continue
                if user_input.startswith("uds"):
                    parts = user_input.split()
                    if len(parts) not in {2, 3}:
                        print("Usage: uds <did> [service]")
                        continue
                    try:
                        did = int(parts[1], 16)
                    except ValueError:
                        print("Invalid DID value")
                        continue
                    service = 0x22
                    if len(parts) == 3:
                        try:
                            service = int(parts[2], 16)
                        except ValueError:
                            print("Invalid service value")
                            continue
                    response = self.request_uds(service, did)
                    if response is None:
                        print("No response received")
                        continue
                    print(response)
                    continue
                parts = user_input.split()
                if len(parts) != 2:
                    print("Expected two hexadecimal bytes, e.g. '01 0C'.")
                    continue
                try:
                    mode = int(parts[0], 16)
                    pid = int(parts[1], 16)
                except ValueError:
                    print("Invalid hexadecimal values.")
                    continue

                result = self.request_and_wait(mode, pid)
                if result is None:
                    print("No response received")
                    continue
                _, payload = result
                decoded = self._decode_payload(mode, pid, payload)
                print(decoded)
        finally:
            self.stop()

    def _decode_payload(self, mode: int, pid: int, payload: bytes) -> str:
        """Decode a response payload into a human readable string."""

        definition = lookup_pid(mode, pid)
        if definition:
            value = definition.decoder(payload[2:])
            return (
                f"PID 0x{pid:02X} ({definition.description}): {value:.2f} {definition.unit}"
            )
        if mode == MODE_VEHICLE_INFO and pid == VIN_DEFINITION.pid:
            vin = VIN_DEFINITION.formatter(payload[2:])
            return f"VIN: {vin}"
        return f"Raw payload: {payload.hex(' ')}"

    def _print_supported_pids(self) -> None:
        """Print the PIDs implemented by the simulator."""

        print("Supported mode 0x01 PIDs:")
        mode_01_definitions = sorted(
            (
                definition
                for definition in PID_LIBRARY.values()
                if definition.mode == MODE_CURRENT_DATA
            ),
            key=lambda definition: definition.pid,
        )
        for definition in mode_01_definitions:
            print(
                f"  0x{definition.mode:02X} 0x{definition.pid:02X} -> {definition.description}"
            )
        print("Additional commands: 'vin' for Mode 09 PID 02, 'uds <did>' for UDS reads")

    def request_uds(self, service: int, did: int, timeout: float = 2.0) -> Optional[str]:
        """Send a UDS request and decode the positive response if present."""

        payload = bytes([service, (did >> 8) & 0xFF, did & 0xFF])
        frames = build_isotp_responses(self._uds_request_id, payload)
        for frame in frames:
            time.sleep(0.002)
            self._manager.send_message(self._request_channel, frame)
        deadline = time.time() + timeout
        expected_positive = service | 0x40
        while time.time() < deadline:
            remaining = deadline - time.time()
            try:
                arbitration_id, payload, _ = self._response_queue.get(timeout=max(0.0, remaining))
            except queue.Empty:
                break
            if arbitration_id != self._uds_response_id:
                # Not a UDS response; re-queue for other consumers.
                self._response_queue.put((arbitration_id, payload, time.time()))
                continue
            if not payload:
                continue
            if payload[0] == expected_positive and len(payload) >= 3:
                response_did = (payload[1] << 8) | payload[2]
                data = payload[3:]
                decoded = data.decode("ascii", errors="ignore") if data else ""
                rendered = decoded if decoded.strip() else data.hex(" ")
                return f"UDS 0x{service:02X} DID 0x{response_did:04X}: {rendered}"
            if payload[0] == 0x7F and len(payload) >= 3:
                return (
                    f"UDS negative response: service 0x{payload[1]:02X}, code 0x{payload[2]:02X}"
                )
        return None
