"""Entry point wiring together the simulated automotive diagnostic network."""


from __future__ import annotations

import argparse
import logging
import signal
import sys
from contextlib import suppress
from typing import Optional, Sequence

from automotive_diagnostic_simulator.bus.can_manager import CANManager
from automotive_diagnostic_simulator.bus.gateway import CANGateway
from automotive_diagnostic_simulator.dashboard.server import DashboardServer
from automotive_diagnostic_simulator.diagnostic.tester import DiagnosticTester
from automotive_diagnostic_simulator.diagnostic.uds_server import UDSServer
from automotive_diagnostic_simulator.ecu.abs_ecu import ABSECU
from automotive_diagnostic_simulator.ecu.engine_ecu import EngineECU
from automotive_diagnostic_simulator.ecu.infotainment_ecu import InfotainmentECU
from automotive_diagnostic_simulator.monitor.telemetry_collector import TelemetryCollector
from automotive_diagnostic_simulator.utils.logger import configure_logging


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the simulator and optional services, then drop into the CLI."""

    args = _parse_args(argv)
    configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("Automotive Diagnostic Simulator starting up")

    manager = CANManager()
    manager.start()

    gateway = CANGateway(manager)
    engine = EngineECU(manager)
    abs_ecu = ABSECU(manager)
    infotainment = InfotainmentECU(manager)
    tester = DiagnosticTester(manager)

    collector = TelemetryCollector(manager) if args.dashboard else None
    dashboard = (
        DashboardServer(collector, host=args.dashboard_host, port=args.dashboard_port)
        if collector
        else None
    )
    uds_server = UDSServer(manager) if args.uds else None

    components = [gateway, engine, abs_ecu, infotainment]

    try:
        for component in components:
            component.start()
        if uds_server:
            uds_server.start()
        if collector:
            collector.start()
        if dashboard:
            dashboard.start()

        _install_signal_handlers(tester)
        tester.run_cli()
    except KeyboardInterrupt:
        print("\nSimulation interrupted by user.")
    finally:
        with suppress(Exception):
            tester.stop()
        if dashboard:
            with suppress(Exception):
                dashboard.stop()
        if collector:
            with suppress(Exception):
                collector.stop()
        if uds_server:
            with suppress(Exception):
                uds_server.stop()
        for component in reversed(components):
            with suppress(Exception):
                component.stop()
        manager.shutdown()

    logger.info("Automotive Diagnostic Simulator stopped")
    return 0


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automotive Diagnostic Simulator")
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Start the optional Flask dashboard on http://<host>:<port>",
    )
    parser.add_argument(
        "--dashboard-host",
        default="127.0.0.1",
        help="Host interface for the dashboard (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--dashboard-port",
        type=int,
        default=5000,
        help="TCP port for the dashboard (default: 5000)",
    )
    parser.add_argument(
        "--uds",
        action="store_true",
        help="Enable the udsoncan-powered UDS responder on IDs 0x600/0x650",
    )
    return parser.parse_args(argv)


def _install_signal_handlers(tester: DiagnosticTester) -> None:
    """Ensure CTRL+C is handled gracefully when running the CLI."""

    def handler(signum, frame):  # pragma: no cover - signal handler
        tester.stop()
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGINT, handler)
    except (ValueError, AttributeError):  # pragma: no cover - unsupported platform
        pass


if __name__ == "__main__":
    sys.exit(main())

