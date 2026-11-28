#!/usr/bin/env python3

import argparse
import json
import os
import socket
import sys
from datetime import datetime, timedelta, timezone
import psycopg2

def log(level: str, message: str, **metrics) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "host": socket.gethostname(),
        "message": message,
        **metrics,
    }
    out = sys.stderr if level in ("ERROR", "ABORTED") else sys.stdout
    print(json.dumps(record), file=out, flush=True)

def get_db_connection():
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise RuntimeError("MISSING_CREDENTIAL: DB_PASSWORD environment variable is required")
    try:
        return psycopg2.connect(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "prod_app_db"),
            user=os.getenv("DB_USER", "sre_app_user"),
            password=password,
            connect_timeout=5,
        )
    except (psycopg2.Error, ValueError) as err:
        raise RuntimeError(f"DB_CONNECT_FAILED: {err}")

def find_stale_sessions(conn, threshold_sec: int) -> list[tuple[int, str, int, str]]:
    query = """
        SELECT pid, usename, EXTRACT(EPOCH FROM (now() - state_change))::int, left(query, 120)
        FROM pg_stat_activity
        WHERE state = 'idle in transaction'
          AND pid <> pg_backend_pid()
          AND usename <> 'postgres'
          AND (now() - state_change) > %s;
    """
    try:
        with conn.cursor() as cur:
            cur.execute(query, (timedelta(seconds=threshold_sec),))
            return cur.fetchall()
    except psycopg2.Error as err:
        raise RuntimeError(f"DB_QUERY_FAILED: {err}")

def terminate_session(conn, pid: int) -> bool:
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_terminate_backend(%s);", (pid,))
            row = cur.fetchone()
            return bool(row and row[0])
    except psycopg2.Error as err:
        raise RuntimeError(f"DB_TERMINATE_FAILED (pid={pid}): {err}")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audited PostgreSQL Stale Idle-in-Transaction Lock Remediator")
    parser.add_argument("--threshold", type=int, default=30, help="Stale idle-in-transaction threshold in seconds (default: 30)")
    parser.add_argument("--execute", action="store_true", help="Terminate stale sessions (default is read-only dry-run)")
    parser.add_argument("--ticket-id", type=str, default=None, help="Approved Incident/Change Ticket ID (required with --execute)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    mode = "EXECUTE" if args.execute else "DRY_RUN"

    try:
        if args.execute and not args.ticket_id:
            raise RuntimeError("SOX_AUDIT_GUARD: --ticket-id (e.g., INC123456) is mandatory when using --execute")

        log("INFO", "Initiating PostgreSQL stale lock audit", mode=mode, threshold_sec=args.threshold, ticket_id=args.ticket_id)

        with get_db_connection() as conn:
            stale_rows = find_stale_sessions(conn, args.threshold)

            if not stale_rows:
                log("INFO", "Zero stale idle-in-transaction sessions detected", mode=mode, threshold_sec=args.threshold)
                sys.exit(0)

            for pid, usename, age_sec, sql_snippet in stale_rows:
                if args.execute:
                    killed = terminate_session(conn, pid)
                    log(
                        "WARNING",
                        "Terminated stale idle-in-transaction session",
                        mode=mode,
                        ticket_id=args.ticket_id,
                        pid=pid,
                        db_user=usename,
                        age_sec=age_sec,
                        terminated=killed,
                        query_snippet=sql_snippet,
                    )
                else:
                    log(
                        "WARNING",
                        "Dry-run detected stale idle-in-transaction session",
                        mode=mode,
                        pid=pid,
                        db_user=usename,
                        age_sec=age_sec,
                        query_snippet=sql_snippet,
                    )

            sys.exit(0 if args.execute else 1)

    except RuntimeError as err:
        log("ERROR", str(err), mode=mode, ticket_id=args.ticket_id)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator", mode=mode)
        sys.exit(130)

if __name__ == "__main__":
    main()
