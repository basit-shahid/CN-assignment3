# Phase 7: Transport experiments

## Goal

Measure how TCP and the Linux network stack affect this exam server. A TCP
connection is not just a pipe: the kernel manages connection queues, retries,
buffers, retransmission, congestion control, and cleanup. We need observations
from the Ubuntu test host to explain those effects; Windows logic checks cannot
replace them.

## Current evidence inventory

| Topic | Status | Evidence or next action |
|---|---|---|
| Connection reuse (E4) | Captured | `results/processed/E4-connection-reuse.json` compares persistent requests with reconnect/RESUME. TIME_WAIT was observed; `tcp_fin_timeout` was not changed, so its effect is unknown. |
| Listen backlog and accept queue | Missing | Capture `ss -lnt` and per-run `nstat` around controlled bursts; vary backlog only when permitted and record effective settings. |
| SYN queue and SYN retransmissions | Missing | Needs controlled packet loss and pcap. Record actual retransmission times on the test kernel; do not assume a fixed schedule. |
| TIME_WAIT and `tcp_fin_timeout` | Partial | E4 recorded TIME_WAIT and the current sysctl value. A permitted before/change/restore experiment is needed to test the tuning claim. |
| TCP keep-alive versus app heartbeat | Missing | Compare failure-detection time after a controlled dead-peer event, recording keep-alive settings and heartbeat interval/timeout. |
| Nagle and delayed ACK | Missing | Compare `TCP_NODELAY` settings with a short pcap and request-latency records. |
| Socket buffers and flow control | Missing | Record socket buffer settings and `ss -ti`; use a constrained path and observe throughput/window behavior. |
| Congestion on a lossy path | Missing | Needs an approved netem profile and captured throughput/retransmission evidence. |
| Heterogeneous clients / E6 | Missing | Needs per-group path emulation, per-client latency records, and Jain's fairness calculation. One loopback qdisc cannot create different client paths. |
| Optional tuning / E8 | Not started | Run only after required evidence; compare one setting at a time and retain a baseline. |

## Step-by-step work

### Step 1: Confirm the lab can capture safely

On Ubuntu, record the commit, host details, current qdisc, relevant sysctls,
and tool availability using the commands in `linux-runbook.md`. Confirm the
operator has permission for packet capture and temporary network emulation.
Do not replace an existing qdisc or change a sysctl without recording its
original value and restoration command. The currently documented managed host
does not have the required qdisc and capture privileges, so do not run the
blocked experiments there.

### Step 2: Complete the focused transport captures

Use a separate output directory per experiment. Capture before/after `ss`,
`nstat`, `/proc/net/sockstat`, sysctl values, process information, and a short
pcap where the item requires packet evidence. Keep exact commands, seeds,
commit ID, and raw outputs. Change one variable at a time and restore temporary
settings even if the workload fails.

Recommended order: backlog/accept queue; SYN loss and retransmissions; TIME_WAIT
and the `tcp_fin_timeout` check; keep-alive versus heartbeat; `TCP_NODELAY` and
delayed ACK; socket buffers/flow control; lossy-path congestion behavior.
Reuse the E4 result for the connection-reuse item unless a repeat is needed on
the privileged host.

### Step 3: Run E6 and calculate fairness

Emulate separate client groups only with a suitable Linux lab setup that can
apply different paths to different groups. For each group, collect per-client
latency and success data over at least five seeded repetitions. Calculate
Jain's fairness index from the same clearly defined per-client metric, and
describe that a single-host emulation shares CPU between clients and server.

The first E6 analysis helper is `experiments/analyze_fairness.py`. It counts
per-client acknowledged SAVE replies, includes expected clients with zero
results, and calculates Jain's index overall and within each group. Prepare a
manifest for every expected student:

```csv
student_id,group
campus-00001,campus
mobile-00001,mobile
```

For one run, pass the manifest and all worker latency CSVs from that same run:

```bash
python3 -m experiments.analyze_fairness \
  --manifest results/raw/E6/seed-1/clients.csv \
  --latencies results/raw/E6/seed-1/worker-01.csv results/raw/E6/seed-1/worker-02.csv \
  --output results/raw/E6/seed-1/fairness.json
```

Use equal session durations and save schedules when comparing counts. The
helper's result is a per-run summary; calculate confidence intervals across
the five or more independently seeded run summaries. It does not emulate
network paths or generate the workload itself.

### Step 4: Optional E8 tuning

After required captures, choose a small number of useful settings. Keep an
untuned baseline, vary only one setting per comparison, repeat at least five
times, and report both benefit and side effects. E8 is lower priority than the
required transport evidence, E6, security work, and analysis.

## Completion criteria

- Each required transport item has a raw capture from the Ubuntu lab, a
  processed summary, and a short explanation tied to the observed data.
- At least five seeded repetitions are used for reported comparisons, with
  means and 95% confidence intervals.
- E6 includes per-group results and Jain's fairness index.
- Original qdisc/sysctl state and cleanup are recorded; temporary settings are
  restored and verified.
- Results clearly state limitations of the single-host/loopback emulation.

## What is still blocked

The current friend-host notes say privileged qdisc and packet-capture
operations were unavailable. Step 1 therefore produces this execution plan,
and the fairness processor is development work only until its input is
validated against real Ubuntu cohort logs. No new transport measurements have
been collected. E7 attack tests are separate and must only run in the approved
isolated lab under the assignment's ethics conditions.
