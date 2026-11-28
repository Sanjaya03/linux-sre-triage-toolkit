#!/usr/bin/env python3

import argparse
import json
import random
import socket
import sys
import time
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

def resolve_dns_with_backoff(
    hostname: str, max_retry: int = 3, base_delay: float = 0.5, max_delay: float = 5.0
) -> tuple[str, float, int]:
    for attempt in range(1, max_retry + 1):
        try:
            start_time = time.perf_counter()
            addr_info = socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM)
            latency_ms = (time.perf_counter() - start_time) * 1000
            ipaddr = addr_info[0][4][0]
            return ipaddr, latency_ms, attempt
        except socket.gaierror as err:
            if attempt == max_retry:
                raise RuntimeError(f"DNS_RESOLUTION_EXHAUSTED: All {max_retry} attempts failed for {hostname} ({err})")
            exp_ceiling = min(max_delay, base_delay * (2 ** (attempt - 1)))
            sleep_sec = random.uniform(0, exp_ceiling)
            time.sleep(sleep_sec)
    raise RuntimeError(f"DNS_RESOLUTION_EXHAUSTED: Failed to resolve {hostname}")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise CoreDNS Resolution Latency & Backoff Probe")
    parser.add_argument("--hostname", type=str, default="localhost", help="Target hostname (default: localhost)")
    parser.add_argument("--retries", type=int, default=3, help="Max DNS retry attempts (default: 3)")
    parser.add_argument("--threshold", type=float, default=100.0, help="DNS latency warning threshold in ms (default: 100.0)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    try:
        log("INFO", "Initiating DNS resolution probe", hostname=args.hostname, max_retries=args.retries)
        ip, latency, attempts_used = resolve_dns_with_backoff(args.hostname, args.retries)

        if latency >= args.threshold:
            log(
                "WARNING",
                "DNS resolution latency breached threshold",
                hostname=args.hostname,
                resolved_ip=ip,
                latency_ms=round(latency, 2),
                threshold_ms=args.threshold,
                attempts_used=attempts_used,
            )
            sys.exit(1)

        log(
            "INFO",
            "DNS resolution probe completed successfully",
            hostname=args.hostname,
            resolved_ip=ip,
            latency_ms=round(latency, 2),
            attempts_used=attempts_used,
        )
        sys.exit(0)

    except RuntimeError as err:
        log("ERROR", str(err), hostname=args.hostname, max_retries=args.retries)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution interrupted by operator", hostname=args.hostname)
        sys.exit(130)

if __name__ == "__main__":
    main()