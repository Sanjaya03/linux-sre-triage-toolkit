#!/usr/bin/env python3

import argparse
import json
import os
import shutil
import socket
import sys
from collections import Counter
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

def get_cpu_load_pct() -> tuple[float, int, float]:
    try:
        with open("/proc/loadavg", "r", encoding="utf-8") as f:
            load_1m = float(f.read().split()[0])
        cpu_cores = os.cpu_count() or 1
        cpu_pct = (load_1m / cpu_cores) * 100.0
        return load_1m, cpu_cores, cpu_pct
    except (OSError, ValueError, IndexError) as err:
        raise RuntimeError(f"PROC_LOADAVG_ERROR: {err}")

def get_memory_usage_pct() -> float:
    try:
        mem_info: Counter[str] = Counter()
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if not line.startswith(("MemTotal:", "MemAvailable:")):
                    continue
                parts = line.split()
                mem_info[parts[0]] = int(parts[1])
        total, avail = mem_info["MemTotal:"], mem_info["MemAvailable:"]
        return ((total - avail) / total) * 100.0 if total > 0 else 0.0
    except (OSError, KeyError, ValueError) as err:
        raise RuntimeError(f"PROC_MEMINFO_ERROR: {err}")

def get_disk_usage_pct(path: str = "/") -> float:
    try:
        total, used, _ = shutil.disk_usage(path)
        return (used / total) * 100.0 if total > 0 else 0.0
    except OSError as err:
        raise RuntimeError(f"DISK_USAGE_ERROR: {err}")

def scan_process_states() -> tuple[dict[str, int], list[str], list[str]]:
    state_counts: Counter[str] = Counter()
    d_procs: list[str] = []
    z_procs: list[str] = []
    try:
        entries = os.listdir("/proc")
    except OSError as err:
        raise RuntimeError(f"PROC_LISTDIR_ERROR: {err}")

    for pid in entries:
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as f:
                data = f.read()
            lpar = data.find("(")
            rpar = data.rfind(")")
            if lpar == -1 or rpar == -1:
                continue
            comm = data[lpar + 1 : rpar]
            state = data[rpar + 2]
            state_counts[state] += 1
            if state == "D":
                d_procs.append(f"{pid}:{comm}")
            elif state == "Z":
                z_procs.append(f"{pid}:{comm}")
        except (OSError, IndexError):
            continue

    return dict(state_counts), d_procs, z_procs

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise Linux Kernel & Host Telemetry Triage CLI")
    parser.add_argument("--cpu-threshold", type=float, default=85.0, help="CPU load saturation warning percentage (default: 85.0)")
    parser.add_argument("--mem-threshold", type=float, default=85.0, help="Memory usage warning percentage (default: 85.0)")
    parser.add_argument("--disk-threshold", type=float, default=85.0, help="Disk usage warning percentage (default: 85.0)")
    parser.add_argument("--disk-path", type=str, default="/", help="Target filesystem mount path (default: /)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    try:
        log("INFO", "Initiating Linux 4-pillar host triage scan", disk_path=args.disk_path)
        load_1m, cpu_cores, cpu_pct = get_cpu_load_pct()
        mem_pct = get_memory_usage_pct()
        disk_pct = get_disk_usage_pct(args.disk_path)
        process_states, d_procs, z_procs = scan_process_states()

        if (
            cpu_pct >= args.cpu_threshold
            or mem_pct >= args.mem_threshold
            or disk_pct >= args.disk_threshold
            or d_procs
            or z_procs
        ):
            log(
                "WARNING",
                "System triage threshold breached",
                cpu_cores=cpu_cores,
                load_1m=load_1m,
                cpu_load_pct=round(cpu_pct, 2),
                mem_used_pct=round(mem_pct, 2),
                disk_path=args.disk_path,
                disk_used_pct=round(disk_pct, 2),
                process_states=process_states,
                d_state_procs=d_procs,
                z_state_procs=z_procs,
            )
            sys.exit(1)

        log(
            "INFO",
            "System triage completed: host is healthy",
            cpu_cores=cpu_cores,
            load_1m=load_1m,
            cpu_load_pct=round(cpu_pct, 2),
            mem_used_pct=round(mem_pct, 2),
            disk_path=args.disk_path,
            disk_used_pct=round(disk_pct, 2),
            process_states=process_states,
            d_state_procs=d_procs,
            z_state_procs=z_procs,
        )
        sys.exit(0)

    except RuntimeError as err:
        log("ERROR", str(err))
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator")
        sys.exit(130)

if __name__ == "__main__":
    main()
