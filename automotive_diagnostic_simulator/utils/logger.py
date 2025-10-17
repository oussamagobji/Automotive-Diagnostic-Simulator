"""Utility helpers for configuring consistent logging across the simulator.

The project makes extensive use of Python's :mod:`logging` module to trace the
flow of CAN frames and diagnostic requests.  This module centralises the
configuration logic so that every component relies on the same formatter and
log file destinations.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_LOG_FILE_NAME = "can_activity.log"


def configure_logging(level: int = logging.INFO, log_directory: Optional[Path] = None) -> None:
    """Configure root logging handlers for console and rotating file output.

    Parameters
    ----------
    level:
        The desired log level for the root logger.  Defaults to ``logging.INFO``
        so that CAN message traces are visible without being overly verbose.
    log_directory:
        Optional directory where the rotating log file should be created.  When
        omitted, the log file is stored in the current working directory.

    Notes
    -----
    The configuration is idempotent: calling the function multiple times will
    not create duplicate handlers.  A rotating file handler is used to prevent
    the log file from growing without bound during long simulator sessions.
    """

    logger = logging.getLogger()
    if logger.handlers:
        # Assume logging has already been configured by a previous call.
        logger.setLevel(level)
        return

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(level)
    logger.addHandler(console_handler)

    target_dir = Path.cwd() if log_directory is None else log_directory
    target_dir.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        filename=target_dir / _LOG_FILE_NAME,
        maxBytes=1_000_000,
        backupCount=5,
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    logger.addHandler(file_handler)

    logger.setLevel(level)
