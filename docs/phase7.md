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

The two servers now accept `--backlog N`, with the shared default still set in
`exam/config.py`. `experiments.load_measure` accepts the same `--backlog` value
and records it in each repetition summary. Both servers also accept
`--tcp-nodelay on|off`, `--tcp-keepalive on|off`, and optional
`--send-buffer-bytes N` / `--receive-buffer-bytes N`; existing defaults remain
NODELAY and keep-alive on, with kernel-default buffer sizes. The load harness
records these requested settings. On Linux, inspect actual socket values and
flow-control state with `ss -ti`; requested buffer sizes may not equal the
kernel's reported effective values.

The capture helper can sample live listen queues and TCP counters during a workload when
`CAPTURE_SAMPLE_INTERVAL` is set to a positive number of seconds; it writes
those samples to `live-network-samples.txt`. Sampling is off by default to
avoid adding extra measurement work to unrelated runs.

For keep-alive versus heartbeat, `experiments/keepalive_probe.py` is limited to
the isolated E6 topology. It sends LOGIN and a heartbeat, drops only
client-to-server packets in `e6-mobile`, records the client's heartbeat
response timeout and when the server closes the connection, then restores the
mobile profile. Run it only as root inside that namespace. Set the server's
application read timeout longer than the full keep-alive probe window; otherwise
the application timeout would close the socket first. For an accelerated
comparison, use a 30-second server read timeout and keep-alive idle/interval/
count values of 3/1/3 seconds. These shortened values are for measuring the
mechanism and must be labeled; they are not the production recommendation.

Start a fresh server/database for each repetition. Example asyncio server:

```bash
mkdir -p results/raw/phase7/keepalive/async/on
sudo ip netns exec e6-server python3 -m exam.server_async \
  --host 0.0.0.0 --port 9001 \
  --db-path results/raw/phase7/keepalive/async/on/exam.sqlite3 \
  --metrics-path results/raw/phase7/keepalive/async/on/metrics.csv \
  --read-timeout-seconds 30 --keepalive-idle-seconds 3 \
  --keepalive-interval-seconds 1 --keepalive-count 3 --tcp-keepalive on
```

In another terminal, run the probe:

```bash
sudo ip netns exec e6-mobile python3 -m experiments.keepalive_probe \
  --port 9001 --heartbeat-interval-seconds 1 \
  --response-timeout-seconds 2 --wait-for-server-close-seconds 40 \
  --output results/raw/phase7/keepalive/async/on/probe.json
```

Repeat with `--tcp-keepalive off`, new output/database paths, and at least five
repetitions for each comparison. Here the option belongs on the **server
startup command**; the probe itself has no keep-alive switch. Repeat both
settings for the threaded server on port 9000. Preserve probe output, server
metrics, and capture-helper data.
The probe restores the mobile qdisc after the blackhole; still verify it with
`sudo bash labnet/e6_namespaces.sh status` after every run.

On the authorized Ubuntu host, compare modest and larger requested queues
using the same workload for both models. For example:

```bash
for backlog in 16 128 512; do
  CAPTURE_SAMPLE_INTERVAL=0.1 bash experiments/linux_capture.sh \
    "results/raw/phase7/backlog-${backlog}" -- \
    python3 -m experiments.load_measure --models threaded async \
      --clients 1000 --ramp-seconds 0 --workload login-only \
      --source-ip-count 32 --max-inflight 1000 --backlog "$backlog" \
      --repetitions 5 \
      --output "results/raw/phase7/backlog-${backlog}/load"
done
```

This is a workload recipe, not a claim that the queue will fill. Record the
effective `somaxconn` with every run: Linux may cap the requested backlog.
Compare live `ss -lnt` Recv-Q/Send-Q samples with `nstat` deltas and the client
success/latency summary. Sampling itself adds some host work, so use the same
sampling interval for every compared configuration and document it.

### Step 3: Run E6 and calculate fairness

Emulate separate client groups only with a suitable Linux lab setup that can
apply different paths to different groups. For each group, collect per-client
latency and success data over at least five seeded repetitions. Calculate
Jain's fairness index from the same clearly defined per-client metric, and
describe that a single-host emulation shares CPU between clients and server.

The first E6 analysis helper is `experiments/analyze_fairness.py`. It counts
per-client acknowledged SAVE replies, includes expected clients with zero
results, and calculates Jain's index overall and within each group. Prepare a
manifest for every expected student. For per-client successful SAVE counts
`x_i`, Jain's index is `(sum(x_i) ** 2) / (n * sum(x_i ** 2))`; equal counts
produce 1, and a zero total is reported as undefined.

Use equal session durations and save schedules when comparing counts. The
helper's result is a per-run summary; calculate confidence intervals across
the five or more independently seeded run summaries. It does not emulate
network paths or generate the workload itself.

`labnet/e6_namespaces.sh` prepares three network
namespaces joined only to a private Linux bridge. It has no uplink/default
route, refuses fixed-name collisions, applies netem to both directions, and
provides a matching cleanup action. The profiles approximate the requested
RTTs by splitting delay across the two directions: campus 2 ms, broadband
15 ms, mobile 60 ms. The mobile jitter is configured as 10 ms per direction;
record this emulation choice in the report. These rates/jitter/loss values are
Linux emulation settings, not real campus/mobile measurements.

Create the lab on Ubuntu from the repository root:

```bash
sudo bash labnet/e6_namespaces.sh create
sudo bash labnet/e6_namespaces.sh status
mkdir -p results/raw/E6/async/seed-1
```

In one terminal, start the server inside its namespace:

```bash
sudo ip netns exec e6-server python3 -m exam.server_async \
  --host 0.0.0.0 --port 9001 \
  --db-path results/raw/E6/async/seed-1/server.sqlite3 --no-metrics
```

In three other terminals, start equal cohorts concurrently, changing the
namespace, prefix, and output directory for each path group. The launcher
reports load-generator CPU and writes the cohort's per-client CSV:

```bash
sudo ip netns exec e6-campus python3 -m loadgen.launcher --host 10.77.0.1 \
  --port 9001 --total-clients 50 --processes 1 --concurrency-per-process 50 \
  --duration 60 \
  --save-interval 5 --heartbeat-interval 15 --ramp-seconds 10 \
  --seed 1 --student-prefix campus \
  --latency-dir results/raw/E6/async/seed-1/campus
```

Start a capture window in another terminal immediately before the three
cohorts. Adjust its duration to exceed the cohort duration and ramp:

```bash
sudo ip netns exec e6-server env CAPTURE_IFACE=eth0 \
  CAPTURE_SAMPLE_INTERVAL=0.25 bash experiments/linux_capture.sh \
    results/raw/E6/async/seed-1/capture -- sleep 80
```

For the other commands, replace `e6-campus`/`campus` with `e6-broadband`/
`broadband` and `e6-mobile`/`mobile`. Capture each launcher's full terminal
output to a separate text file so its load-generator CPU result is retained.
Repeat the three concurrent cohort launches for each server model, one model
at a time; use a separate server database and output directory per model and
seed. Use a new seed for each repetition, and keep the same workload across
groups. Create the expected-client manifest and analyze the three worker CSVs
after each run:

```bash
python3 -m experiments.make_e6_manifest \
  --group campus=50 --group broadband=50 --group mobile=50 \
  --output results/raw/E6/async/seed-1/clients.csv
python3 -m experiments.analyze_fairness \
  --manifest results/raw/E6/async/seed-1/clients.csv \
  --latencies results/raw/E6/async/seed-1/campus/worker-01.csv \
              results/raw/E6/async/seed-1/broadband/worker-01.csv \
              results/raw/E6/async/seed-1/mobile/worker-01.csv \
  --output results/raw/E6/async/seed-1/fairness.json
```

For threaded results, restart the server with `python3 -m
exam.server_threaded`, use port 9000, and write to the corresponding
`results/raw/E6/threaded/seed-1/` paths. Repeat each model with seeds 1 through
5 (or more). The three group commands must overlap in time for each seed.
Create that model/seed directory before starting its server. Use a fresh
server database for every model and seed.

The requested NODELAY and socket-buffer switches are ready for focused E8
comparisons. Keep the capture interval and load constant, and change one
setting per set of five runs. For example, use the same command with
`--tcp-nodelay on` and `--tcp-nodelay off`, writing to separate output
directories; then compare default buffers with a single explicit buffer size.
Capture a short pcap for NODELAY runs and use `ss -ti` during buffer runs.
These options make the experiments configurable; no E8 result is claimed yet.

Example NODELAY comparison on Ubuntu:

```bash
for mode in on off; do
  CAPTURE_IFACE=lo CAPTURE_SAMPLE_INTERVAL=0.25 \
    bash experiments/linux_capture.sh "results/raw/phase7/nodelay-${mode}/capture" -- \
    python3 -m experiments.load_measure --models threaded async \
      --clients 100 500 --ramp-seconds 10 --saves 10 --save-interval 0.1 \
      --tcp-nodelay "$mode" --repetitions 5 \
      --output "results/raw/phase7/nodelay-${mode}/load"
done
```

Run buffer-size comparisons separately, changing only one of
`--send-buffer-bytes` or `--receive-buffer-bytes` against the default. For SYN
loss/retransmission captures in the namespace lab, run the capture helper
inside `e6-server` with `CAPTURE_IFACE=eth0` so `ss` sees the listening socket
and tcpdump sees its traffic. Use only a controlled, short loss profile in
the isolated namespaces and restore the original profile afterward.
Do not infer a retransmission schedule from memory: extract the timestamps
from that run's pcap.

Example buffer comparison (run once with the default buffer and once with one
explicit option, keeping all other arguments fixed):

```bash
CAPTURE_IFACE=lo CAPTURE_SAMPLE_INTERVAL=0.25 \
  bash experiments/linux_capture.sh results/raw/phase7/receive-buffer/capture -- \
  python3 -m experiments.load_measure --models threaded async \
    --clients 100 500 --max-inflight 500 --source-ip-count 16 \
    --ramp-seconds 10 --saves 10 --save-interval 0.1 --repetitions 5 \
    --receive-buffer-bytes 16384 \
    --output results/raw/phase7/receive-buffer/load
```

The live samples include `ss -ti`; compare its per-socket memory/window
information with throughput and latency. Repeat separately for send buffers.

For a controlled SYN-loss sample in E6, use the campus client namespace so the
loss is isolated from the host network. First change that namespace's qdisc,
then wrap one short client burst with the capture helper:

```bash
sudo ip netns exec e6-campus tc qdisc change dev eth0 root netem \
  delay 1ms loss 10% rate 100mbit
sudo ip netns exec e6-server env CAPTURE_IFACE=eth0 \
  CAPTURE_SAMPLE_INTERVAL=0.1 bash experiments/linux_capture.sh \
    results/raw/phase7/syn-loss/capture -- \
  sudo ip netns exec e6-campus python3 -m loadgen.launcher --host 10.77.0.1 \
    --port 9001 --total-clients 50 --processes 1 \
    --concurrency-per-process 50 --duration 10 --save-interval 2 \
    --heartbeat-interval 5 --student-prefix syn-test \
    --latency-dir results/raw/phase7/syn-loss/clients
sudo ip netns exec e6-campus tc qdisc change dev eth0 root netem \
  delay 1ms loss 0% rate 100mbit
```

If the run is interrupted, restore the campus profile before continuing or
delete the isolated E6 topology. Read the pcap timestamps and correlate them
with the live SYN-RECV and `nstat` samples; this is a controlled loss test, not
a SYN flood.

For the `tcp_fin_timeout` question, save the original value and restore it even
if the E4 command fails. Change only this one sysctl on a host where the
operator is authorized to do so, run the same reconnect-per-request experiment
before and after, and compare TIME_WAIT observations. Do not claim the setting
changes TIME_WAIT unless the captured data supports that conclusion.

On a permitted Ubuntu test host, a shell trap can restore the original value:

```bash
original_fin_timeout=$(sudo sysctl -n net.ipv4.tcp_fin_timeout)
restore_fin_timeout() {
  sudo sysctl -w "net.ipv4.tcp_fin_timeout=${original_fin_timeout}"
}
trap restore_fin_timeout EXIT
sudo sysctl -w net.ipv4.tcp_fin_timeout=30
python3 -m experiments.connection_reuse --repetitions 5 \
  --output results/raw/phase7/fin-timeout-30
restore_fin_timeout
trap - EXIT
```

Record the original and test values, and repeat with the untouched baseline
first. If sysctl changes are not permitted on the host, leave this item marked
incomplete rather than attempting to bypass the restriction.

When all repetitions are done, remove the isolated topology and verify it is
gone:

```bash
sudo bash labnet/e6_namespaces.sh delete
sudo bash labnet/e6_namespaces.sh status
```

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
operations were unavailable. The backlog/socket controls, capture sampler,
namespace topology, liveness probe, manifest generator, and fairness processor
are development work only until validated on Ubuntu. No new transport
measurements have been collected. Packet capture and several kernel-level
transport comparisons still need the permitted lab. E7 attack tests are
separate and must only run in the approved isolated lab under the assignment's
ethics conditions.
