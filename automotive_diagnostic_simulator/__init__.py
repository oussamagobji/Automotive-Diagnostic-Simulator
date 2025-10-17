"""Top-level package for the automotive diagnostic simulator project.

This package contains modules that collectively implement a virtual CAN bus
environment featuring multiple electronic control units (ECUs), a gateway, and
an interactive diagnostic tester. The intent is to provide an educational and
self-contained environment for exploring OBD-II and general CAN communication.
"""

from .main import main

__all__ = ["main"]
