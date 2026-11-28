# Linux Systems Triage & Auto-Remediation Toolkit

> **Personal Reference Project:** Built to practice and demonstrate Senior SRE Linux internals diagnostics, synthetic network probing, POSIX Bash concurrency guards, and audited PostgreSQL lock remediation patterns.

## Architecture & Design Standards

Every Python CLI in this repository follows a consistent **4-block operational blueprint**:
1. **Structured JSON Logging (`json.dumps`):** UTC ISO-8601 timestamps, host attribution (`socket.gethostname()`), numeric telemetry fields, and strict `stdout`/`stderr` separation (`flush=True`) for ingestion by Splunk or Loki.
2. **Decoupled Worker Functions:** Pure, PEP 484 type-annotated worker functions with zero logging side effects.
3. **Explicit Exit Code Contract:**
   - `0` — Healthy / OK
   - `1` — Warning / Threshold Breached (e.g., 5xx errors found, expiring TLS cert, high queue/memory, stale DB locks in dry-run)
   - `2` — Critical / Execution Error (e.g., DNS exhausted, TLS 1.3 handshake failed, missing file/container, missing audit ticket)
   - `130` — Operator Interrupted (`SIGINT` / `Ctrl+C`)
4. **Zero-`fork()` Host Reads:** Host telemetry reads `/proc` and kernel `statfs()` (`shutil.disk_usage`) directly in Python rather than spawning `top`/`free`/`df` child processes that can fail under OOM or PID exhaustion.

## Toolkit Inventory

| Category | Script | Purpose & Key Mechanics |
| :--- | :--- | :--- |
| **Bash** | `bash/idempotent_batch.sh` | POSIX defensive batch wrapper (`set -euo pipefail`, atomic `flock -n 200` overlap lock, `trap` cleanup, POSIX `df -P` disk guard). |
| **System** | `system/system_triage_cli.py` | 4-pillar Linux host triage parsing `/proc/loadavg` (`os.cpu_count()` normalized), `/proc/meminfo` (`MemAvailable`), root/mount disk usage (`shutil.disk_usage`), and `/proc/<pid>/stat` (`R, S, D, Z` state scan). |
| **System** | `system/sre_log_analyzer.py` | Zero-OOM HTTP 5xx access log streamer (`with open`, `yield` generator, pre-compiled `re.compile`, query-string stripping `.split("?")[0]`, `Counter.most_common`). |
| **System** | `system/cgroup_inspector.py` | Container cgroup v2 inspector auditing `memory.max`, `memory.current`, `memory.events` (`oom_kill`), and `cpu.stat` (`nr_throttled`). |
| **Network** | `network/tls_check_agent.py` | Native Python `ssl` TLS 1.3 handshake latency and X.509 expiry probe (`TLSv1_3` enforcement, `--cafile` corporate PKI support, locale-safe `ssl.cert_time_to_seconds`, separated error classes). |
| **Network** | `network/tcp_queue_agent.py` | Kernel-filtered IPv4 TCP listen accept queue probe (`ss -4tlnH "sport = :<port>"`, `Recv-Q / Send-Q` saturation alerting). |
| **Network** | `network/dns_triage_agent.py` | POSIX `socket.getaddrinfo` DNS latency probe with Exponential Backoff and Full Jitter (`random.uniform(0, min(cap, base * 2^attempt))`). |
| **Database** | `database/auto_remediate_locks.py` | Audited PostgreSQL `idle in transaction` lock inspector and remediator (read-only dry-run default, zero hardcoded credentials, mandatory `--ticket-id` required for `--execute`). |

## Production Context & What I Would Improve at Scale

- **24x7 Fleet Monitoring:** In continuous enterprise production, these checks are handled by **Prometheus** (`node_exporter`, `blackbox_exporter`, `cAdvisor`, `postgres_exporter`) and centralized logs (**Loki / Splunk**) rather than cron-scheduled Python scripts. These scripts serve as zero-dependency break-glass CLI triage tools and pattern references.
- **Multi-Target Concurrency:** Extending the network probes to audit 100+ endpoints concurrently using `concurrent.futures.ThreadPoolExecutor` with bounded worker pools and per-target timeouts.
- **Distroless Containers & Host Cgroups:** Reading `/sys/fs/cgroup/kubepods.slice/...` directly on the node (via `cAdvisor`) so inspection works even on distroless containers lacking `/bin/cat`.
- **Preventative Database Controls & Auth:** Relying on native PostgreSQL `idle_in_transaction_session_timeout` as the primary preventative control, fetching short-lived DB credentials via AWS Secrets Manager or RDS IAM authentication instead of shell environment variables, and adding `pytest` unit test coverage in CI.
