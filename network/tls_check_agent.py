#!/usr/bin/env python3
import argparse
import json
import socket
import ssl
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

def inspect_tls(domain: str, port: int, caf: str | None = None) -> tuple[float, str, str, int]:
    try:
        context = ssl.create_default_context(cafile=caf)
        context.minimum_version = ssl.TLSVersion.TLSv1_3

        with socket.create_connection((domain, port), timeout=5) as sock:
            start_time = time.perf_counter()
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                latency_ms = (time.perf_counter() - start_time) * 1000
                tls_vers = ssock.version() or "UNKNOWN"
                cert = ssock.getpeercert()
                cert_expiry_dt = cert.get("notAfter") if cert else None

        if not cert_expiry_dt:
            raise RuntimeError("CERT_PARSE_ERROR: Peer certificate missing notAfter field")

        expiry_days_left = int((ssl.cert_time_to_seconds(cert_expiry_dt) - time.time()) // 86400)
        return latency_ms, tls_vers, cert_expiry_dt, expiry_days_left

    except ssl.SSLCertVerificationError as err:
        raise RuntimeError(f"CERT_VERIFICATION_FAILED: {err}")
    except ssl.SSLError as err:
        raise RuntimeError(f"TLS_PROTOCOL_FAILED: {err}")
    except socket.gaierror as err:
        raise RuntimeError(f"DNS_LOOKUP_FAILED: {err}")
    except TimeoutError as err:
        raise RuntimeError(f"CONNECTION_TIMED_OUT: {err}")
    except OSError as err:
        raise RuntimeError(f"TCP_OR_CAFILE_ERROR: {err}")

def parser_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enterprise TLS 1.3 Handshake & Certificate Expiry Probe")
    parser.add_argument("--domain", type=str, default="google.com", help="Target domain name (default: google.com)")
    parser.add_argument("--port", type=int, default=443, help="Target port number (default: 443)")
    parser.add_argument("--threshold", type=int, default=30, help="Certificate expiry threshold (default: 30 days)")
    parser.add_argument("--cafile", type=str, default=None, help="Optional path to custom Root CA PEM file")
    return parser.parse_args()

def main() -> None:
    args = parser_args()
    try:
        log("INFO", "Initiating TLS 1.3 probe", domain=args.domain, port=args.port)
        latency, tls_vers, cert_expiry_dt, expiry_days_left = inspect_tls(args.domain, args.port, args.cafile)
        if expiry_days_left <= args.threshold:
            log(
                "WARNING",
                f"Certificate is going to expire in less than {args.threshold} days",
                domain=args.domain,
                port=args.port,
                latency_ms=round(latency, 2),
                protocol=tls_vers,
                certificate_expiry_dt=cert_expiry_dt,
                days_left=expiry_days_left,
            )
            sys.exit(1)
        log(
            "INFO",
            "TLS 1.3 probe completed successfully",
            domain=args.domain,
            port=args.port,
            latency_ms=round(latency, 2),
            protocol=tls_vers,
            certificate_expiry_dt=cert_expiry_dt,
            days_left=expiry_days_left,
        )
        sys.exit(0)
    except RuntimeError as err:
        log("ERROR", f"{err}", domain=args.domain, port=args.port)
        sys.exit(2)
    except KeyboardInterrupt:
        log("ABORTED", f"{__file__} execution cancelled by operator.", domain=args.domain, port=args.port)
        sys.exit(130)

if __name__ == "__main__":
    main()