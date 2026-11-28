#!/usr/bin/env python3

import argparse
import json
import socket
import subprocess
import sys
from datetime import datetime, timezone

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

def read_cgroup_file(container: str, cgroup_file: str) -> str:
    try:
        cmd = subprocess.run(
            ["docker", "exec", container, "cat", cgroup_file],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return cmd.stdout.strip()
    except FileNotFoundError as err:
        raise RuntimeError(f"BINARY_NOT_FOUND: Docker binary missing ({err})")
    except subprocess.CalledProcessError as err:
        detail = err.stderr.strip() or err.stdout.strip()
        raise RuntimeError(f"CGROUP_READ_FAILED ({cgroup_file}): {detail}")
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"CGROUP_READ_TIMEOUT: docker exec timed out on {container}")

def parse_kv_int(raw_text: str, key: str) -> int:
    for line in raw_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == key:
            return int(parts[1])
    return 0

def inspect_cgroup(container: str) -> tuple[float | None, float, float | None, int, int]:
    max_raw = read_cgroup_file(container, "/sys/fs/cgroup/memory.max")
    curr_raw = read_cgroup_file(container, "/sys/fs/cgroup/memory.current")
    mem_events = read_cgroup_file(container, "/sys/fs/cgroup/memory.events")
    cpu_stat = read_cgroup_file(container, "/sys/fs/cgroup/cpu.stat")

    try:
        curr_bytes = int(curr_raw)
        mem_current_mb = curr_bytes / (1024 * 1024)

        if max_raw.isdigit():
            limit_bytes = int(max_raw)
            mem_limit_mb: float | None = limit_bytes / (1024 * 1024)
            mem_used_pct: float | None = (curr_bytes / limit_bytes) * 100.0 if limit_bytes > 0 else 0.0
        else:
            mem_limit_mb = None
            mem_used_pct = None

        oom_kills = parse_kv_int(mem_events, "oom_kill")
        nr_throttled = parse_kv_int(cpu_stat, "nr_throttled")
        return mem_limit_mb, mem_current_mb, mem_used_pct, oom_kills, nr_throttled
    except ValueError as err:
        raise RuntimeError(f"CGROUP_PARSE_ERROR: {err}")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise Container cgroup v2 Memory & CPU Throttle Inspector")
    parser.add_argument("--container", required=True, type=str, help="Running Docker container name or ID")
    parser.add_argument("--mem-threshold", type=float, default=80.0, help="Memory usage warning percentage (default: 80.0)")
    parser.add_argument("--throttle-threshold", type=int, default=100, help="CPU nr_throttled warning count (default: 100)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    try:
        log("INFO", "Initiating container cgroup v2 inspection", container=args.container)
        limit_mb, curr_mb, used_pct, oom_kills, nr_throttled = inspect_cgroup(args.container)

        mem_breached = used_pct is not None and used_pct >= args.mem_threshold
        if mem_breached or oom_kills > 0 or nr_throttled >= args.throttle_threshold:
            log(
                "WARNING",
                "Container cgroup v2 pressure detected",
                container=args.container,
                mem_limit_mb=round(limit_mb, 2) if limit_mb is not None else "unlimited",
                mem_current_mb=round(curr_mb, 2),
                mem_used_pct=round(used_pct, 2) if used_pct is not None else "unlimited",
                oom_kills=oom_kills,
                cpu_nr_throttled=nr_throttled,
            )
            sys.exit(1)

        log(
            "INFO",
            "Container cgroup v2 state is healthy",
            container=args.container,
            mem_limit_mb=round(limit_mb, 2) if limit_mb is not None else "unlimited",
            mem_current_mb=round(curr_mb, 2),
            mem_used_pct=round(used_pct, 2) if used_pct is not None else "unlimited",
            oom_kills=oom_kills,
            cpu_nr_throttled=nr_throttled,
        )
        sys.exit(0)

    except RuntimeError as err:
        log("ERROR", str(err), container=args.container)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator", container=args.container)
        sys.exit(130)

if __name__ == "__main__":
    main()
