"""Shared narrow exception tuples for browser, DOM, SQLite, and I/O parsing boundaries.

Prefer these tuples over broad ``except Exception`` so programmer errors such as
``TypeError``, ``AttributeError``, and ``NameError`` surface loudly instead of
being masked during fallback escalation.
"""
from __future__ import annotations

import json
import sqlite3

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

# playwright.sync_api.{Error, TimeoutError} are the exact same classes as async_api.
PLAYWRIGHT_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
)
PLAYWRIGHT_LIFECYCLE_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    RuntimeError,
)
DOM_PROBE_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    ValueError,
)
DOM_PROBE_RUNTIME_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    ValueError,
    RuntimeError,
)
PLAYWRIGHT_IO_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    OSError,
    ValueError,
)
PLAYWRIGHT_LIFECYCLE_IO_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    OSError,
    ValueError,
    RuntimeError,
)
IO_PARSE_ERRORS: tuple[type[Exception], ...] = (
    OSError,
    json.JSONDecodeError,
    ValueError,
    KeyError,
)
SQLITE_ERRORS: tuple[type[Exception], ...] = (
    sqlite3.Error,
    OSError,
)
DOM_PROBE_SQLITE_ERRORS: tuple[type[Exception], ...] = (
    PlaywrightError,
    PlaywrightTimeoutError,
    TimeoutError,
    ValueError,
    sqlite3.Error,
    OSError,
)
