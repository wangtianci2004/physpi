"""TraceQuery DSL over a run's parquet traces (docs/04 §3).

Shared implementation target: the agent's trace_query tool now, bench
checker primitives later (M2) — same semantics, one codebase.

All queries are read-only. Row output is capped (the tool layer tells the
model to refine its query instead of dumping traces into context).
"""

from __future__ import annotations

import fnmatch
import json
import os
from typing import Any, Optional

import duckdb

ROW_CAP = 50


class QueryError(Exception):
    def __init__(self, code: str, message: str, hint: str):
        super().__init__(message)
        self.code = code
        self.hint = hint


def _connect(run_dir: str) -> duckdb.DuckDBPyConnection:
    states = os.path.join(run_dir, "trace", "states.parquet")
    events = os.path.join(run_dir, "trace", "events.parquet")
    if not os.path.isfile(states):
        raise QueryError("NO_TRACE", "this run has no states.parquet",
                         "the run probably crashed before sampling; check logs/stderr.log")
    con = duckdb.connect(":memory:")  # external file access is on by default
    con.execute(f"CREATE VIEW states AS SELECT * FROM read_parquet('{states}')")
    if os.path.isfile(events):
        con.execute(f"CREATE VIEW events AS SELECT * FROM read_parquet('{events}')")
    else:
        con.execute("CREATE VIEW events AS SELECT NULL::DOUBLE t, NULL::VARCHAR kind, "
                    "NULL::VARCHAR entity_a, NULL::VARCHAR entity_b, "
                    "NULL::DOUBLE value, NULL::VARCHAR label WHERE 1=0")
    return con


def _entities(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT entity FROM states").fetchall()]


def _match_entities(con, pattern: Optional[str], arg: str) -> list[str]:
    if not pattern:
        raise QueryError("MISSING_ENTITY", f"query requires '{arg}'",
                         "pass the pp.track() name (globs like 'domino_*' are allowed)")
    names = _entities(con)
    hits = fnmatch.filter(names, pattern)
    if not hits:
        raise QueryError("ENTITY_NOT_FOUND",
                         f"no tracked entity matches '{pattern}'",
                         f"tracked entities in this run: {names}")
    return hits


def run_query(run_dir: str, query: dict) -> dict[str, Any]:
    """Returns {result, row_count, truncated}."""
    kind = query.get("kind")
    con = _connect(run_dir)
    try:
        if kind == "final_pose":
            return _pose(con, query, final=True)
        if kind == "pose_at":
            return _pose(con, query, final=False)
        if kind in ("min_distance", "max_distance"):
            return _distance(con, query, minimize=(kind == "min_distance"))
        if kind == "contact_events":
            return _contact_events(con, query)
        if kind == "aggregate":
            return _aggregate(run_dir, query)
        if kind == "displacement":
            return _displacement(con, query)
        if kind == "inside_region_span":
            return _inside_region_span(con, query)
        if kind == "sql":
            return _sql(con, query)
        raise QueryError("BAD_KIND", f"unknown query kind '{kind}'",
                         "see trace_query tool description for supported kinds")
    finally:
        con.close()


# ---------------------------------------------------------------------------

def _pose(con, q: dict, final: bool) -> dict:
    names = _match_entities(con, q.get("entity"), "entity")
    out = {}
    for n in names:
        if final:
            row = con.execute(
                "SELECT t, pos_x, pos_y, pos_z, quat_w, quat_x, quat_y, quat_z, "
                "linvel_x, linvel_y, linvel_z FROM states WHERE entity=? "
                "ORDER BY step DESC LIMIT 1", [n]).fetchone()
        else:
            t = q.get("t")
            if t is None:
                raise QueryError("MISSING_T", "pose_at requires 't'",
                                 "pass the simulation time in seconds")
            row = con.execute(
                "SELECT t, pos_x, pos_y, pos_z, quat_w, quat_x, quat_y, quat_z, "
                "linvel_x, linvel_y, linvel_z FROM states WHERE entity=? "
                "ORDER BY abs(t - ?) LIMIT 1", [n, float(t)]).fetchone()
        if row:
            out[n] = {
                "t": round(row[0], 4),
                "pos": [_r(row[1]), _r(row[2]), _r(row[3])],
                "quat": None if row[4] is None else [_r(row[4]), _r(row[5]), _r(row[6]), _r(row[7])],
                "linvel": None if row[8] is None else [_r(row[8]), _r(row[9]), _r(row[10])],
            }
    return {"result": out, "row_count": len(out), "truncated": False}


def _distance(con, q: dict, minimize: bool) -> dict:
    a = _match_entities(con, q.get("entity"), "entity")[0]
    b = _match_entities(con, q.get("entity_b"), "entity_b")[0]
    order = "ASC" if minimize else "DESC"
    row = con.execute(
        f"""SELECT s1.t, sqrt((s1.pos_x-s2.pos_x)**2 + (s1.pos_y-s2.pos_y)**2
                          + (s1.pos_z-s2.pos_z)**2) AS d
            FROM states s1 JOIN states s2 USING (step)
            WHERE s1.entity=? AND s2.entity=? AND s1.pos_x IS NOT NULL
              AND s2.pos_x IS NOT NULL
            ORDER BY d {order} LIMIT 1""", [a, b]).fetchone()
    if not row:
        raise QueryError("NO_DATA", f"no overlapping samples for {a} and {b}",
                         "check both entities were tracked for the whole run")
    return {"result": {"entity": a, "entity_b": b, "t": round(row[0], 4),
                       "value": _r(row[1])},
            "row_count": 1, "truncated": False}


def _contact_events(con, q: dict) -> dict:
    pat_a = q.get("entity") or "*"
    pat_b = q.get("entity_b") or "*"
    rows = con.execute(
        "SELECT t, kind, entity_a, entity_b, value FROM events "
        "WHERE kind IN ('contact_start','contact_end') ORDER BY t").fetchall()
    out = []
    for t, kind, ea, eb, val in rows:
        pair_match = (
            (fnmatch.fnmatch(ea or "", pat_a) and fnmatch.fnmatch(eb or "", pat_b))
            or (fnmatch.fnmatch(ea or "", pat_b) and fnmatch.fnmatch(eb or "", pat_a)))
        if pair_match:
            out.append({"t": round(t, 4), "kind": kind, "a": ea, "b": eb, "value": val})
    truncated = len(out) > ROW_CAP
    return {"result": out[:ROW_CAP], "row_count": len(out), "truncated": truncated}


def _aggregate(run_dir: str, q: dict) -> dict:
    metric = q.get("metric")
    log_path = os.path.join(run_dir, "trace", "physics_log.json")
    if not os.path.isfile(log_path):
        raise QueryError("NO_PHYSICS_LOG", "physics_log.json missing for this run",
                         "the run likely crashed before finalize")
    with open(log_path, encoding="utf-8") as f:
        log = json.load(f)
    if metric not in log:
        raise QueryError("BAD_METRIC", f"unknown metric '{metric}'",
                         f"available keys: {sorted(log.keys())}")
    return {"result": {metric: log[metric]}, "row_count": 1, "truncated": False}


def _displacement(con, q: dict) -> dict:
    names = _match_entities(con, q.get("entity"), "entity")
    out = {}
    for n in names:
        row = con.execute(
            """WITH e AS (SELECT step, pos_x, pos_y, pos_z FROM states
                          WHERE entity=? AND pos_x IS NOT NULL ORDER BY step)
               SELECT sum(sqrt((pos_x - lag(pos_x) OVER w)**2
                             + (pos_y - lag(pos_y) OVER w)**2
                             + (pos_z - lag(pos_z) OVER w)**2))
               FROM e WINDOW w AS (ORDER BY step)""", [n]).fetchone()
        out[n] = _r(row[0]) if row and row[0] is not None else 0.0
    return {"result": out, "row_count": len(out), "truncated": False}


def _inside_region_span(con, q: dict) -> dict:
    names = _match_entities(con, q.get("entity"), "entity")
    region = q.get("region") or {}
    rtype = region.get("type")
    if rtype == "aabb":
        lo, hi = region.get("min"), region.get("max")
        if not lo or not hi:
            raise QueryError("BAD_REGION", "aabb region needs min and max",
                             "pass {\"type\":\"aabb\",\"min\":[x,y,z],\"max\":[x,y,z]}")
        cond = (f"pos_x BETWEEN {float(lo[0])} AND {float(hi[0])} AND "
                f"pos_y BETWEEN {float(lo[1])} AND {float(hi[1])} AND "
                f"pos_z BETWEEN {float(lo[2])} AND {float(hi[2])}")
    elif rtype == "sphere":
        c, r = region.get("center"), region.get("radius")
        if not c or r is None:
            raise QueryError("BAD_REGION", "sphere region needs center and radius",
                             "pass {\"type\":\"sphere\",\"center\":[x,y,z],\"radius\":r}")
        cond = (f"((pos_x-{float(c[0])})**2 + (pos_y-{float(c[1])})**2 + "
                f"(pos_z-{float(c[2])})**2) <= {float(r)**2}")
    else:
        raise QueryError("BAD_REGION", f"unknown region type '{rtype}'",
                         "supported: aabb, sphere")
    out = {}
    for n in names:
        rows = con.execute(
            f"SELECT t, ({cond}) AS inside FROM states WHERE entity=? ORDER BY step",
            [n]).fetchall()
        spans, enter = [], None
        for t, inside in rows:
            if inside and enter is None:
                enter = t
            elif not inside and enter is not None:
                spans.append([round(enter, 4), round(t, 4)])
                enter = None
        if enter is not None:
            spans.append([round(enter, 4), round(rows[-1][0], 4)])
        out[n] = {"spans": spans, "total_s": round(sum(b - a for a, b in spans), 4)}
    return {"result": out, "row_count": len(out), "truncated": False}


def _sql(con, q: dict) -> dict:
    sql = (q.get("sql") or "").strip()
    if not sql.lower().startswith(("select", "with")):
        raise QueryError("SQL_NOT_SELECT", "only SELECT/WITH queries are allowed",
                         "tables available: states, events")
    banned = ("insert", "update", "delete", "create", "drop", "attach", "copy",
              "install", "load", "pragma", "set ")
    low = sql.lower()
    if any(b in low for b in banned):
        raise QueryError("SQL_FORBIDDEN", "statement contains a write/DDL keyword",
                         "read-only SELECT over `states` and `events` only")
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(ROW_CAP + 1)
    except duckdb.Error as e:
        raise QueryError("SQL_ERROR", str(e),
                         "check column names: run `SELECT * FROM states LIMIT 1` to see the schema")
    truncated = len(rows) > ROW_CAP
    rows = rows[:ROW_CAP]
    return {"result": {"columns": cols, "rows": [[_j(v) for v in r] for r in rows]},
            "row_count": len(rows), "truncated": truncated}


def _r(v) -> Optional[float]:
    return None if v is None else round(float(v), 5)


def _j(v):
    try:
        json.dumps(v)
        return v
    except TypeError:
        return str(v)
