# Automotive Diagnostic Simulator

An end-to-end Python project that emulates a small automotive CAN network.
Multiple virtual ECUs publish traffic and answer diagnostic requests routed
through a lightweight gateway. Everything runs in plain Python so you can clone
the repository, install the dependencies, and start exploring OBD-II concepts in
minutes—even if you have never touched a CAN bus before.

---

## Why this project?

- Learn how ECUs exchange data on a CAN network without special hardware
- Practise sending OBD-II Mode 01 and Mode 09 requests from an interactive CLI
- Experiment with UDS (ISO 14229) `ReadDataByIdentifier` calls using udsoncan
- Visualise live telemetry through a Flask dashboard
- Extend or replace ECUs to simulate new behaviours

---

## Quick start (GitHub friendly)

```bash
# 1. Clone the repository
git clone https://github.com/<your-account>/automotive_diagnostic_simulator.git
cd automotive_diagnostic_simulator

# 2. (Optional but recommended) create a virtual environment
python3 -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1

# 3. Install dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 4. Launch the simulator with the dashboard enabled
python -m automotive_diagnostic_simulator.main --dashboard
```

Open `http://127.0.0.1:5000` in your browser and, in the terminal where the
simulator is running, follow the on-screen prompt to send commands (for example
`01 0C` to read engine RPM).

> **Windows tip** – After activating the virtual environment, tell Visual Studio
> Code to use the interpreter from `.venv`. This keeps the editor from showing
> warnings about missing packages such as `python-can`, `Flask`, or `udsoncan`.

---

## Requirements

- Python 3.10 or newer (CPython on Windows, macOS, or Linux)
- `pip` to install the Python dependencies listed in `requirements.txt`
- For the most realistic CAN experience: a Linux host with SocketCAN support

If `socketcan` is unavailable (for example on Windows), the simulator
automatically uses python-can’s `virtual` backend so you can still run every
component.

---

## Setting up virtual CAN (Linux)

Run these commands once per boot to create the loopback CAN interfaces that the
gateway expects:

```bash
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link add dev vcan1 type vcan
sudo ip link set up vcan0
sudo ip link set up vcan1
```

Troubleshooting check: `ip link show vcan0` should report `state UNKNOWN`.

---

## Starting the simulator

```bash
python -m automotive_diagnostic_simulator.main [options]
```

Common options:

- `--dashboard` – launch the Flask dashboard (default `http://127.0.0.1:5000`)
- `--dashboard-host 0.0.0.0` – allow access from other machines on your network
- `--dashboard-port 8080` – change the HTTP port
- `--uds` – enable the udsoncan-powered UDS responder (IDs 0x600/0x650)

The CLI prompt appears in the same terminal. Type commands such as:

- `01 0C` – request engine RPM
- `01 0D` – request vehicle speed
- `01 04` – request calculated engine load
- `01 10` – request mass air flow
- `vin` – fetch Mode 09 PID 02 (VIN) using ISO-TP multi-frame responses
- `uds f190` – query UDS DID 0xF190 (VIN) via `ReadDataByIdentifier`
- `help` – display the list of supported commands
- `quit` – exit the simulator

Sample interaction:

```
Interactive OBD-II tester. Enter commands like '01 0C' or type 'vin'.
Type 'help' to list supported PIDs or 'quit' to exit.
tester> 01 0C
PID 0x0C (Engine RPM): 1485.25 RPM
tester> 01 10
PID 0x10 (Mass air flow): 15.60 g/s
tester> vin
VIN: WVWZZZ1JZXW000001
tester> uds f190
UDS 0x22 DID 0xF190: WVWZZZ1JZXW000001
tester> quit
```

> **One process is enough** – Run the simulator only once. The dashboard,
> telemetry collector, and tester all live inside the same process so you can
> type commands while the browser polls `/api/telemetry`.

---

## Real-time dashboard

The dashboard polls every two seconds and renders:

- All Mode 01 PID values with descriptions and timestamps
- ABS metrics (front/rear wheel speeds, brake pressure)
- Infotainment status (station, volume, uptime counter)

To expose the dashboard on your LAN:

```bash
python -m automotive_diagnostic_simulator.main --dashboard --dashboard-host 0.0.0.0 --dashboard-port 8080
```

Then open `http://<your-ip>:8080` in a browser (use `ip addr` or `ipconfig` to
discover the address). The terminal remains usable because verbose HTTP logging
is muted.

---

## UDS responder

Start the simulator with `--uds` to enable ISO 14229 support. The built-in UDS
server replies to `ReadDataByIdentifier` requests for:

- `0xF190` – Vehicle Identification Number (VIN)
- `0xF18C` – ECU name
- `0xF110` – Software version

From the tester prompt use `uds <did>` (e.g. `uds f18c`). You can also connect a
separate udsoncan client if you prefer.

---

## Supported Mode 01 PIDs

| PID | Description                     | Unit |
| --- | -------------------------------- | ---- |
| 0x04 | Calculated engine load          | %    |
| 0x05 | Engine coolant temperature      | °C   |
| 0x0B | Intake manifold pressure        | kPa  |
| 0x0C | Engine RPM                      | RPM  |
| 0x0D | Vehicle speed                   | km/h |
| 0x0F | Intake air temperature          | °C   |
| 0x10 | Mass air flow                   | g/s  |
| 0x11 | Throttle position               | %    |
| 0x1F | Run time since engine start     | s    |
| 0x2F | Fuel level input                | %    |

The CLI `help` command prints this table dynamically, so new PIDs automatically
appear once you implement them.

---

## Project layout

```
automotive_diagnostic_simulator/
├── automotive_diagnostic_simulator/
│   ├── bus/
│   │   ├── can_manager.py
│   │   └── gateway.py
│   ├── dashboard/
│   │   ├── __init__.py
│   │   └── server.py
│   ├── diagnostic/
│   │   ├── pid_definitions.py
│   │   ├── tester.py
│   │   └── uds_server.py
│   ├── ecu/
│   │   ├── abs_ecu.py
│   │   ├── base_ecu.py
│   │   ├── engine_ecu.py
│   │   └── infotainment_ecu.py
│   ├── monitor/
│   │   ├── __init__.py
│   │   └── telemetry_collector.py
│   ├── utils/
│   │   ├── can_message_builder.py
│   │   └── logger.py
│   ├── __init__.py
│   └── main.py
├── README.md
└── requirements.txt
```

Each ECU inherits from `BaseECU`, registers interest in specific arbitration IDs,
and emits responses through the `CANManager`. The gateway bridges traffic between
`vcan0` and `vcan1` using python-can’s listener infrastructure. The telemetry
collector subscribes to the same buses to feed the dashboard.

---

## Logging

- Console output shows high-level events (startup, requests served)
- Detailed CAN activity is written to `can_activity.log` with timestamps

Sample lines:

```
2025-10-17 14:02:11 | INFO     | automotive_diagnostic_simulator.main | Automotive Diagnostic Simulator starting up
2025-10-17 14:02:11 | INFO     | automotive_diagnostic_simulator.bus.can_manager | Created CAN bus vcan0 (interface=vcan0)
2025-10-17 14:02:11 | INFO     | automotive_diagnostic_simulator.ecu.engine_ecu | EngineECU responded to PID 0x0C with value 1460.00 RPM
2025-10-17 14:02:12 | INFO     | automotive_diagnostic_simulator.ecu.engine_ecu | EngineECU provided VIN WVWZZZ1JZXW000001
```

---

## Troubleshooting

- **`OSError: [Errno 19] No such device` on Linux** – ensure you created both
	`vcan0` and `vcan1` interfaces (`ip link add dev vcan0 type vcan`).
- **No responses received** – confirm that `receive_own_messages=True` is
	supported (already handled for SocketCAN, virtual, and PCAN backends). Also
	check that only one simulator process is running at a time.
- **Editor shows missing imports** – point your IDE at the correct Python
	interpreter (the virtual environment if you created one).
- **Dashboard shows nothing** – it takes a few seconds for the ECUs to publish
	initial data. Send a PID request from the CLI to force an update.

---

## Extending the project

- Add new ECUs or expand existing ones with additional PIDs or DIDs
- Enhance the dashboard (charts, WebSocket streaming, historical traces)
- Integrate data persistence to replay telemetry offline
- Write automated tests for your new logic (pytest works nicely here)

Pull requests and GitHub issues are welcome. Have fun exploring the virtual CAN
universe! 
