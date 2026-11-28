#!/usr/bin/env python3
import argparse
import json
import re
import socket
import sys
from collections import Counter
from datetime import datetime, timezone

LOG_PATTERN = re.compile(r'"[A-Z]+\s+(\S+)\s+HTTP/[0-9.]+"\s+(5\d\d)')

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

def stream_error_endpoints(file_path: str):
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                match = LOG_PATTERN.search(line)
                if match:
                    yield match.group(1).split("?")[0]
    except OSError as err:
        raise RuntimeError(f"FILE_READ_ERROR: {err}")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise Zero-OOM HTTP 5xx Log Error Reporter")
    parser.add_argument("--file", required=True, type=str, help="Log file path")
    parser.add_argument("--top", type=int, default=5, help="Top N failing endpoints (default: 5)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()

    try:
        log("INFO", "Initiating zero-OOM HTTP 5xx log scan", file=args.file, top_n=args.top)
        error_count = Counter(stream_error_endpoints(args.file))
        total_err_count = sum(error_count.values())
        top_err_endpoints = error_count.most_common(args.top)

        if top_err_endpoints:
            for rank, (endpoint, count) in enumerate(top_err_endpoints, start=1):
                log(
                    "WARNING",
                    "Failing HTTP 5xx endpoint detected",
                    file=args.file,
                    rank=rank,
                    endpoint=endpoint,
                    error_count=count,
                    total_5xx_events=total_err_count,
                )
            sys.exit(1)

        log("INFO", "Zero HTTP 5xx errors detected in log file", file=args.file, total_5xx_events=0)
        sys.exit(0)

    except RuntimeError as err:
        log("ERROR", str(err), file=args.file)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator", file=args.file)
        sys.exit(130)

if __name__ == "__main__":
    main()