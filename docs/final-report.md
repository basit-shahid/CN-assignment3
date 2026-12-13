# Assignment 3 Final Report

**Project:** Online Exam Server: TCP Transport Design, Load Testing, and Hardening

**Report date:** 2026-12-13

**Repository:** `basit-shahid/CN-assignment3`

**Measurement host:** Ubuntu 24.04.5 LTS, Latitude 7480, Intel Core i7-7600U, four logical CPUs, Python 3.12.3, kernel `7.0.0-44-generic`.

## 1. Executive summary

The project implements a framed TCP online-exam service with two connection models: thread-per-connection and asyncio. Both use shared session, SQLite WAL storage, admission limits, and metrics. SAVE requests are committed before their ACK is returned; sessions can resume after reconnect or process restart.

Five-repetition Ubuntu measurements cover E1–E5: concurrency/load, login bursts, deadline traffic, connection reuse, and reconnect/resume. Both server models also passed Linux SIGKILL recovery. The full 36-test suite now passes and exits cleanly after a shutdown fix; default-heartbeat integration checks passed for each server model after correcting an idle-timeout mismatch.

These findings characterize a single laptop running the server and load generator on loopback. They do not establish campus deployment capacity or prove behavior on heterogeneous real networks. The repository does not contain E6/E7 results or packet-level captures for several proposal requirements. The claim that the project is otherwise complete cannot be independently confirmed from the artifacts currently present; missing measurements are listed in Section 9.

## 2. Requirements and implementation

The protocol sends a four-byte big-endian length followed by a JSON message with a `type`. It supports LOGIN, GET_PAPER, SAVE, HEARTBEAT, RESUME, and SUBMIT, along with framed validation and BUSY errors. `FrameDecoder` supports split and coalesced frames and rejects malformed or oversized messages.

The shared core uses SQLite WAL with full synchronous commits, idempotent saves/submission, sequence checks, server-authoritative deadlines, resume tokens, and persisted answer recovery. The threaded and asyncio servers share this core. Admission controls bound global connections, in-flight requests, pre-login connections per source IP, and connections per session. The asyncio server moves SQLite work off its event loop and batches saves on a bounded writer thread.

Both servers enable TCP_NODELAY and SO_KEEPALIVE. Configured per-socket keepalive values are 60 seconds idle, 15 seconds between probes, and three probes. The application read timeout is now 30 seconds so the default 15-second heartbeat can be sent with scheduling margin; a socket with no application traffic is closed after that idle period.

## 3. Validation and correctness

Validation details and commands are in [validation.md](validation.md). The current run completed 34 unit tests with zero failures/errors and clean process exit. It also checked Python compilation, shell-script syntax, and normal 15-second heartbeat behavior against both server models. Threaded and asyncio Linux SIGKILL recovery runs recovered the acknowledged answer and next sequence.

## 4. Linux experiment setup

The server and load generator ran on the same Ubuntu laptop using loopback. Where needed, simulated clients bound to multiple `127/8` aliases to avoid having the high-client test rejected only by the pre-login per-IP limit. These aliases do not model real NAT diversity or multiple machines. E3 used an accelerated 15-second session clock; E5 used short autosave intervals and random disconnections after acknowledged saves. All are explicitly synthetic workloads.

Each processed group uses five repetitions. The analyzer reports means and two-sided Student-t 95% confidence intervals over repetition-level metrics. It clamps lower bounds at zero for nonnegative quantities. Raw logs are local and git-ignored under `results/raw/`; processed summaries are tracked under `results/processed/`.

## 5. Results

| Experiment | Configuration | Result |
|---|---|---|
| E1: concurrency | 100, 500, 1,000, 2,000 clients; exam flow; 5 repetitions/model | All 100- and 500-client runs completed. At 100 clients, throughput was 184.2 req/s async and 170.6 threaded; p95 latency was 127 ms (CI 41–213) and 210 ms (100–321), respectively. At 500 clients, throughput was 335.9 and 264.1 req/s; p95 was 2.04 s (1.47–2.60) and 2.87 s (1.88–3.87). At 1,000 and 2,000, the configured 512 in-flight request cap constrained successful clients to roughly 513–517 per run on average. Those runs measure the admission limit, not unconstrained capacity. |
| E2: login burst | 2,000 clients over 10 s, then 60 s; 5 repetitions/model | All clients succeeded. At the 10 s ramp, throughput was 190.7 req/s async and 198.4 threaded; p95 was 785 ms (CI 0–1,970) and 415 ms (264–567). At the 60 s ramp, throughput was 33.3 req/s for both; p95 was 7.55 ms (7.29–7.81) async and 7.03 ms (6.85–7.21) threaded. The two ramps are different offered loads and should not be treated as the same capacity point. |
| E3: deadline | 50 and 100 students/model; 5 repetitions; 15 s accelerated session, final save/submit 3 s before each deadline | All 1,500 simulated sessions completed successfully across the configurations. It is near-deadline traffic per session, not a synchronized two-hour exam cutoff. |
| E4: connection reuse | 200 cycles/repetition; 5 repetitions/model | Threaded mean cycle latency: 0.146 ms persistent (CI 0.098–0.194), 0.494 ms reconnecting (0.473–0.514). Async: 0.253 ms persistent (0.233–0.273), 0.778 ms reconnecting (0.672–0.883). TIME_WAIT increased by about 1 for persistent mode and 201 for reconnect mode. Reconnect includes RESUME then HEARTBEAT. `tcp_fin_timeout` was observed as 60 s and was not changed. |
| E5: reconnect/resume | 100 and 500 clients/model; 5 repetitions; 10% random disconnect after acknowledged save | All 6,000 sessions succeeded across configurations; 1,568 reconnects were recorded, and RESUME validated saved answers and sequence state. This does not model a lost ACK or network partition. |
| Crash recovery | Threaded and asyncio; Ubuntu SIGKILL | Both recovered the acknowledged answer and next sequence after restart from the same SQLite database. |

The complete group metrics, CPU/RSS data, and confidence intervals are in the corresponding processed JSON files.

## 6. Analytical calculations

The calculations below meet the proposal's six analysis items where current evidence supports an estimate. Assumptions are stated and the calculations are not substituted for missing packet captures.

### 6.1 Listen and SYN queue sizing

The application calls `listen(128)`. Linux reports `net.core.somaxconn=4096`, so the effective completed-connection accept backlog is capped by the smaller value: **min(128, 4,096) = 128**. The configured `net.ipv4.tcp_max_syn_backlog=512` is the incomplete-connection queue setting. The server's `MAX_CONNECTIONS=2,000` and `MAX_INFLIGHT_REQUESTS=512` are application limits; they are not backlog sizes.

At an approximate 200 connection attempts/s (2,000 logins arriving over 10 seconds), a 128-entry completed queue corresponds to 128/200 = **0.64 s** of arrivals if the accept loop stopped draining it. A 512-entry SYN queue corresponds to 512/200 = **2.56 s** if all arrivals remained half-open. These are queue occupancy estimates under a deliberately simplified assumption, not observed queue residence times. Final host TCP counters were cumulative; per-run listen overflow/drop deltas and SYN queue occupancy were not captured.

Linux caps the `listen()` backlog using `somaxconn`; the incomplete SYN queue is controlled separately. See [`listen(2)`](https://man7.org/linux/man-pages/man2/listen.2.html).

### 6.2 Little's Law

Little's Law is **L = λW**, where L is average work in the system, λ is throughput, and W is mean response time.

For the 60-second E2 ramp, λ≈33.30 logins/s. Async mean latency 4.521 ms gives L≈33.30×0.004521 = **0.151 concurrent login requests**; threaded mean latency 4.168 ms gives **0.139**. These are time-averaged in-flight login operations, not logged-in student counts.

For the 10-second ramp, using measured request rate and mean latency gives async L≈190.71×0.14715 = **28.1** and threaded L≈198.45×0.08689 = **17.2**. Since this is a short burst rather than a stationary workload, interpret these as descriptive averages only.

### 6.3 M/M/1 comparison and model limits

As a rough single-server calibration from the 60-second E2 run, take measured mean W and λ and estimate μ≈λ+1/W. This gives async μ≈**254.5 req/s** and threaded μ≈**273.2 req/s**. Using those estimates, an M/M/1 model predicts mean response times at the 10-second ramp's measured rates of approximately **15.7 ms async** and **13.4 ms threaded**. Actual measured means were **147 ms** and **86.9 ms**.

The mismatch shows that a stationary M/M/1 model with one constant service rate does not describe the short burst well. Arrival rates vary during the ramp; server work includes SQLite operations, task/thread scheduling, and batching, and host contention is shared with the load generator. The model is useful as a reference, not as a prediction of burst latency.

### 6.4 TIME_WAIT and ephemeral ports

The configured local ephemeral port range is 32768–60999, or **28,232 ports** per source IP. E4 created about 201 TIME_WAIT sockets for 200 reconnect cycles, approximately one per closed connection; persistent mode added about one. Under a simplified 60-second TIME_WAIT hold assumption, a single source IP would have a rough reuse ceiling of 28,232/60 ≈ **471 new connections/s**. At 200 new connections/s, expected occupancy would be about **12,000** TIME_WAIT sockets.

This is a sizing estimate only. The measured kernel TIME_WAIT lifetime was not separately timed, and `tcp_fin_timeout=60` was not varied. Linux documents `tcp_fin_timeout` as the timeout for orphaned FIN_WAIT2 sockets; do not infer that changing it controls TIME_WAIT. See [`tcp(7)`](https://man7.org/linux/man-pages/man7/tcp.7.html).

### 6.5 Expected connection delay under SYN loss

For a simplified independent-loss model, let each SYN attempt be lost with probability p and retransmission waits be t0, 2t0, 4t0, … . The expected retransmission waiting time before an eventual successful attempt is:

**E[D] = Σ(j=0…∞) p^(j+1)·2^j·t0 = p·t0/(1−2p)**, for p<0.5.

With illustrative assumptions p=0.10 and t0=1 second, E[D]≈**0.125 seconds** of expected retransmission wait, excluding the successful handshake RTT. This is a mathematical example, not an observed value for this host. Actual TCP uses a measured retransmission timer and backoff; packet capture was unavailable. RFC 6298 describes the retransmission timer and exponential backoff behavior: [RFC 6298](https://www.rfc-editor.org/rfc/rfc6298.html).

### 6.6 Dead-peer detection

Application HEARTBEATs are sent every 15 seconds by default. The server's 30-second read-idle timeout therefore allows about two heartbeat intervals before closing an idle connection. A 16-second session test sent one heartbeat and completed SUBMIT successfully on each server model.

TCP keepalive is configured per socket with 60-second idle, 15-second probe interval, and three probes. A rough detection time after the last received traffic is **60 + (3×15) ≈ 105 seconds**, depending on the kernel's probe accounting and scheduling. The application timeout is therefore the quicker check when client heartbeats are configured. This timing is calculated from configured values; no pcap-based dead-peer comparison was available. Per-socket keepalive options are described by [`tcp(7)`](https://man7.org/linux/man-pages/man7/tcp.7.html).

## 7. Recommendation

Use the async server as the candidate for further load evaluation, since it had higher observed throughput and lower mean/p95 latency in the tested 100- and 500-client E1 configurations. The five-repetition confidence intervals overlap, the host is small and shared with the load generator, and the result is loopback-only; this is a tentative test-harness recommendation, not a deployment decision. Both models provide the same protocol and durable recovery behavior in the tested flows.

Before a real exam deployment, test on independent client/server hosts, increase admission limits only with measured memory/CPU evidence, capture per-run queue and transport data, test disconnect behavior on representative real networks, and complete the security review in the isolated lab.

## 8. Reproducibility

- Environment and limitations: [environment.md](environment.md)
- Run commands and raw evidence guidance: [linux-runbook.md](linux-runbook.md)
- Experiment interpretation: [linux-results.md](linux-results.md)
- Process validation: [validation.md](validation.md)
- Processed metrics: `results/processed/`
- Raw run artifacts: local `results/raw/` (git-ignored; retain the archive used for assessment)
- Crash evidence: local `results/crash-recovery/` and `logs/` (git-ignored; retain output/evidence separately)

## 9. Remaining evidence / completion boundary

The repository contains tools and runbooks for E6 namespace emulation/fairness analysis and E7 bounded slow-client checks, but it lacks measured E6 results and Jain fairness values; approved E7 isolated SYN-flood/slow-client evidence; packet-level SYN/backlog and retransmission observations; a measured `tcp_fin_timeout` comparison; keepalive-vs-heartbeat packet traces; TCP_NODELAY on/off comparison; socket-buffer/flow-control observations; and lossy congestion measurements. E7 must only run in the approved isolated lab under the ethics conditions. The assignment can be called fully complete only if those items were waived by the instructor or their evidence is supplied by the team and incorporated into the submission. They are not invented in this report.
