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

def inspect_tcp_queue(port: int) -> tuple[int, int, float]:
    try:
        cmd = subprocess.run(
            ["ss", "-4tlnH", f"sport = :{port}"],
            check=True,
            text=True,
            capture_output=True,
            timeout=5,
        )
    except FileNotFoundError as err:
        raise RuntimeError(f"BINARY_NOT_FOUND: Required binary ss missing ({err})")
    except subprocess.CalledProcessError as err:
        raise RuntimeError(f"COMMAND_FAILED: ss exited with error ({err.stderr.strip()})")
    except subprocess.TimeoutExpired:
        raise RuntimeError("COMMAND_TIMEOUT: ss execution timed out after 5s")

    lines = cmd.stdout.splitlines()
    if not lines:
        raise RuntimeError(f"NO_LISTENER_FOUND: No active IPv4 TCP LISTEN socket on port {port}")

    cols = lines[0].split()
    recv_q = int(cols[1])
    send_q = int(cols[2])
    saturation = (recv_q / send_q) * 100.0 if send_q > 0 else 0.0

    return recv_q, send_q, saturation

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise TCP Listen Queue Saturation Probe")
    parser.add_argument("--port", type=int, default=5432, help="Target TCP port (default: 5432)")
    parser.add_argument("--threshold", type=float, default=80.0, help="Saturation alert threshold percentage (default: 80.0)")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    try:
        log("INFO", "Initiating TCP listen queue saturation probe", port=args.port)
        recv_q, send_q, saturation = inspect_tcp_queue(args.port)

        if saturation >= args.threshold:
            log(
                "WARNING",
                "TCP listen queue saturation breached threshold",
                port=args.port,
                recv_q=recv_q,
                send_q=send_q,
                saturation_pct=round(saturation, 2),
                threshold_pct=args.threshold,
            )
            sys.exit(1)

        log(
            "INFO",
            "TCP listen queue is healthy",
            port=args.port,
            recv_q=recv_q,
            send_q=send_q,
            saturation_pct=round(saturation, 2),
        )
        sys.exit(0)

    except RuntimeError as err:
        log("ERROR", str(err), port=args.port)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator", port=args.port)
        sys.exit(130)

if __name__ == "__main__":
    main()