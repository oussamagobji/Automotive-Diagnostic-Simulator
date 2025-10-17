"""Simple Flask-based dashboard for visualising simulator telemetry."""

from __future__ import annotations

import logging
import threading
from typing import Optional

from flask import Flask, jsonify, render_template_string
from werkzeug.serving import make_server

from automotive_diagnostic_simulator.monitor.telemetry_collector import TelemetryCollector

LOGGER = logging.getLogger(__name__)

_TEMPLATE = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <title>Automotive Diagnostic Dashboard</title>
    <style>
      body { font-family: Arial, sans-serif; margin: 2rem; background: #111; color: #eee; }
      h1 { margin-top: 0; }
      section { margin-bottom: 2rem; }
      table { border-collapse: collapse; width: 100%; max-width: 700px; }
      th, td { border: 1px solid #444; padding: 0.5rem; text-align: left; }
      th { background: #222; }
      tr:nth-child(even) { background: #1b1b1b; }
      code { background: #222; padding: 0.2rem 0.4rem; border-radius: 4px; }
    </style>
  </head>
  <body>
    <h1>Automotive Diagnostic Dashboard</h1>
    <p>Data refreshes every 2 seconds. Use <code>--dashboard</code> when starting the simulator.</p>
    <section>
      <h2>Mode 01 PIDs</h2>
      <table>
        <thead>
          <tr><th>PID</th><th>Description</th><th>Value</th><th>Unit</th><th>Updated</th></tr>
        </thead>
        <tbody id="pid-table"></tbody>
      </table>
    </section>
    <section>
      <h2>ABS</h2>
      <div id="abs"></div>
    </section>
    <section>
      <h2>Infotainment</h2>
      <div id="infotainment"></div>
    </section>
    <script>
      async function refresh() {
        const response = await fetch('/api/telemetry');
        if (!response.ok) return;
        const data = await response.json();
        const pidBody = document.getElementById('pid-table');
        pidBody.innerHTML = '';
        const timestamps = data.timestamps || {};
        Object.entries(data.pids || {}).forEach(([pid, entry]) => {
          const tr = document.createElement('tr');
          tr.innerHTML = `<td>${pid}</td><td>${entry.description}</td><td>${entry.value.toFixed(2)}</td><td>${entry.unit}</td><td>${relativeTime(timestamps['pid_' + pid.toLowerCase()])}</td>`;
          pidBody.appendChild(tr);
        });
        const absDiv = document.getElementById('abs');
        const abs = data.abs || {};
        absDiv.textContent = Object.keys(abs).length ? `Front ${abs.front_wheel_speed?.toFixed(1)} km/h | Rear ${abs.rear_wheel_speed?.toFixed(1)} km/h | Brake ${abs.brake_pressure?.toFixed(1)} kPa` : 'No data yet';
        const infoDiv = document.getElementById('infotainment');
        const infotainment = data.infotainment || {};
        infoDiv.textContent = Object.keys(infotainment).length ? `Station ${infotainment.station} | Volume ${infotainment.volume} | Uptime counter ${infotainment.uptime_counter}` : 'No data yet';
      }
      function relativeTime(timestamp) {
        if (!timestamp) return '—';
        const delta = (Date.now() / 1000) - timestamp;
        if (delta < 1) return 'just now';
        if (delta < 60) return `${delta.toFixed(0)}s ago`;
        return `${(delta/60).toFixed(1)}m ago`;
      }
      refresh();
      setInterval(refresh, 2000);
    </script>
  </body>
</html>
"""


class DashboardServer:
    """Embed a lightweight HTTP server for real-time telemetry visualisation."""

    def __init__(
        self,
        collector: TelemetryCollector,
        host: str = "127.0.0.1",
        port: int = 5000,
    ) -> None:
        self._collector = collector
        self._host = host
        self._port = port
        self._app = Flask("automotive_diagnostic_dashboard")
        self._app.add_url_rule("/", "index", self._render_index)
        self._app.add_url_rule("/api/telemetry", "telemetry", self._telemetry_endpoint)
        self._server = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._server is not None:
            return
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        LOGGER.info("Starting dashboard on http://%s:%d", self._host, self._port)
        self._server = make_server(self._host, self._port, self._app)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is None:
            return
        LOGGER.info("Stopping dashboard server")
        self._server.shutdown()
        self._server = None
        if self._thread:
            self._thread.join(timeout=1.0)
        self._thread = None

    def _render_index(self):
        return render_template_string(_TEMPLATE)

    def _telemetry_endpoint(self):
        return jsonify(self._collector.snapshot())
