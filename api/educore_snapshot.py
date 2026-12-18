"""
Where the app's EDUcore rows come from: the live Neo4j graph, or a JSON snapshot of the same rows.

Both loaders (graph_mappings and educore_translator) run a few read-only queries and build their model from the
rows. On a host that cannot reach the graph (Vercel: the EDUcore Neo4j listens only on its own server), the same rows
come from a snapshot that educore/export_snapshot.py writes from the graph:

    NEO4J_URL set      -> read the live graph; if that fails, fall back to the snapshot
    NEO4J_URL not set  -> read the snapshot
    neither            -> the caller uses its built-in behaviour

EDUCORE_SNAPSHOT names the snapshot file (default: api/educore_snapshot.json next to this module); set it to "off"
to never read a snapshot.
"""
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_PATH = Path(__file__).with_name("educore_snapshot.json")

_snapshot_cache: Dict[str, Any] = {}
# The last live failure (time, error): for a minute after one, both loaders go straight to the snapshot.
_live_failure: Dict[str, Any] = {"at": 0.0, "error": None}
RETRY_LIVE_AFTER_SECONDS = 60


class NoSource(RuntimeError):
    """Neither the graph nor a snapshot could supply the rows."""


def snapshot_path() -> Optional[Path]:
    setting = os.environ.get("EDUCORE_SNAPSHOT", "").strip()
    if setting.lower() in ("off", "none", "0", "false"):
        return None
    return Path(setting) if setting else DEFAULT_PATH


def read_snapshot() -> Optional[Dict[str, Any]]:
    path = snapshot_path()
    if not path or not path.is_file():
        return None
    key = str(path)
    if key not in _snapshot_cache:
        _snapshot_cache[key] = json.loads(path.read_text(encoding="utf8"))
    return _snapshot_cache[key]


def snapshot_label(snapshot: Dict[str, Any]) -> str:
    return f"snapshot of {snapshot.get('graph') or snapshot.get('exportedFrom')} ({snapshot.get('exportedAt', 'undated')})"


def run_live(queries: Dict[str, str], **params) -> Dict[str, List[Dict[str, Any]]]:
    from neo4j import GraphDatabase

    url = os.environ["NEO4J_URL"]
    auth = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", ""))
    rows = {}
    # Fail fast: an unreachable graph should fall back to the snapshot in seconds, not after the driver's 30 s of retries.
    timeout = float(os.environ.get("NEO4J_TIMEOUT_SECONDS", "5"))
    with GraphDatabase.driver(url, auth=auth, connection_timeout=timeout, max_transaction_retry_time=timeout) as driver:
        for key, query in queries.items():
            records, _, _ = driver.execute_query(query, **params)
            rows[key] = [r.data() for r in records]
    return rows


def fetch(section: str, queries: Dict[str, str], **params) -> Tuple[Dict[str, List[Dict[str, Any]]], str, Optional[str]]:
    """Rows for each query: (rows, where they came from, why the live graph was not used or None).

    section names the snapshot's part for these queries ('graphMappings' or 'educoreModel').
    """
    live_error = None
    url = os.environ.get("NEO4J_URL")
    if url and time.monotonic() - _live_failure["at"] < RETRY_LIVE_AFTER_SECONDS:
        live_error = _live_failure["error"]
    elif url:
        try:
            return run_live(queries, **params), url, None
        except Exception as error:  # fall back to the snapshot
            live_error = f"{type(error).__name__}: {error}"
            _live_failure.update(at=time.monotonic(), error=live_error)
    else:
        live_error = "NEO4J_URL is not set"
    snapshot = read_snapshot()
    if snapshot and section in snapshot:
        part = snapshot[section]
        missing = [k for k in queries if k not in part]
        if missing:
            raise NoSource(f"the snapshot's {section} has no {missing}; re-export it ({live_error})")
        return {k: part[k] for k in queries}, snapshot_label(snapshot), live_error
    raise NoSource(f"{live_error}, and there is no snapshot at {snapshot_path()}")
