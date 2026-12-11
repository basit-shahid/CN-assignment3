# Ubuntu Linux Runbook

This guide is for the person operating the Ubuntu test machine. Use it to capture the environment and run the current project checks. **Only Ubuntu runs count as performance or Linux transport evidence.** The Windows tests are for logic checks only.

## 1. Before starting

- Use an Ubuntu machine or VM where you have permission to run the project and capture network data.
- Record whether it is a physical laptop, VM, or container and whether the client and server share the same machine.
- Do not run SYN-flood or other attack traffic on a campus, public, or shared network. Phase 7 security tests must use an isolated lab with no external connectivity and only after the required ethics undertaking.
- Keep raw terminal output, logs, packet captures, and processed results separate. Do not edit or invent measurements.

## 2. Get the project

Open a terminal and run:

```bash
git clone https://github.com/basit-shahid/CN-assignment3.git
cd CN-assignment3
git switch main
git pull --ff-only origin main
```

If the repository is already cloned, `cd` into it and run the `git switch` and `git pull` commands. Record the commit used:

```bash
git rev-parse --short HEAD
git status --short --branch
```

## 3. Capture Ubuntu environment information

Run these from the repository root. Record the date/time, Ubuntu version, hardware/VM details, and full command output in `docs/environment.md`.

```bash
date -Is
lsb_release -a
python3 --version
uname -r
uname -a
nproc
free -h
ulimit -n
ss -s
nstat -az
tcpdump --version
tc -V
sysctl net.core.somaxconn net.ipv4.tcp_max_syn_backlog net.ipv4.tcp_syncookies net.ipv4.tcp_fin_timeout net.ipv4.ip_local_port_range net.ipv4.tcp_congestion_control
```

Some tools may be missing. Record the exact error rather than omitting the item. Do not change system-wide sysctl settings for the sanity check.

### Check whether loopback netem is available

This applies a temporary 10 ms delay to loopback and removes it immediately afterward. Run the cleanup even if the add command fails:

```bash
sudo tc qdisc add dev lo root netem delay 10ms
sudo tc qdisc show dev lo
sudo tc qdisc del dev lo root
sudo tc qdisc show dev lo
```

If `tc` says a qdisc already exists, do not replace or delete an unknown rule. Record the output and ask the project owner before changing it. Confirm the final `tc qdisc show dev lo` output does not show the temporary netem delay.

## 4. Create the Python environment and run logic checks

The project uses the Python standard library for its server and load generator. Create a virtual environment and run the current unit suite:

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
python -m unittest discover -s tests -v
```

The repository also includes helper scripts. Run them with `bash` so executable file mode is not required:

```bash
bash experiments/linux_sanity.sh docs/environment-output.txt
```

The sanity script records environment output and probes loopback netem only when the loopback root qdisc is the default `noqueue`. It cleans up the qdisc it adds. Review the output and transfer the relevant machine information into `docs/environment.md`.

Record the Python version, command, pass/fail summary, and commit ID. These tests check logic; they are not performance results.

## 5. Run the current server smoke check

In terminal 1, from the repository root with the venv active:

```bash
python -m exam.server_threaded
```

In terminal 2, also from the repository root with the venv active:

```bash
python -m loadgen.smoke_client
```

The demonstration login uses student ID `student-001` and password `exam-demo`. The server binds to `127.0.0.1:9000`. The smoke client should show LOGIN_OK, three paper questions, SAVE ACK, heartbeat ACK, and final SUBMIT ACK. Stop the server with Ctrl+C. This password is a demo placeholder, not production authentication.

### Phase 5 load-generator smoke check

Start one server in a terminal, then run the launcher in another terminal. Begin with a small count before trying 200 clients.

Threaded server:

```bash
python -m exam.server_threaded --host 127.0.0.1 --port 9000
```

Async server:

```bash
python -m exam.server_async --host 127.0.0.1 --port 9001
```

Run a 200-client logic/load-generator smoke check against one server at a time:

```bash
python -m loadgen.launcher --host 127.0.0.1 --port 9000 --total-clients 200 --processes 1 --concurrency-per-process 200 --duration 30 --save-interval 5 --heartbeat-interval 10 --ramp-seconds 10 --source-ips 127.0.0.2,127.0.0.3,127.0.0.4,127.0.0.5 --latency-dir logs/phase5_threaded
```

Change the port to `9001` to check the asyncio server. The launcher prints its measured child-process CPU seconds and average percent of one CPU core on Linux; it also prints each worker's result and latency CSV path. Preserve the complete terminal output and `logs/phase5_*` files. The 127/8 source addresses are loopback aliases; confirm they bind on this host before a large run, for example with `ip route get 127.0.0.1 from 127.0.0.2`. If binding fails, record the error and use the machine's configured loopback addresses rather than inventing a result.

These initial checks validate workload behavior and generator capacity. They are not E1-E8 experiment results. For reported results, use the experiment scripts, record each configuration and seed, collect server and load-generator CPU, and complete at least five repetitions.

## 6. Run the Phase 3 crash/restart check

Run from the repository root:

```bash
python -m experiments.phase3_crash_recovery
```

The script launches a local server on a selected loopback port, logs in, saves an answer, waits for the ACK, force-kills the process, restarts it using the same SQLite database, and tries RESUME. A successful result reports that the acknowledged question and next sequence were recovered.

On Linux the script sends SIGKILL (equivalent to `kill -9`). Preserve the complete output and commit ID in the experiment notes. The Windows process-kill result does not count as Linux crash evidence. This test uses one local machine and does not simulate disk-device failure.

The script keeps its SQLite database in `results/phase3-crash-recovery.sqlite3` and its log in `logs/phase3-crash-recovery.log`. These generated artifacts are ignored by Git. Copy or archive them to the agreed evidence location before cleaning anything.

## 7. Evidence to capture for every performance experiment

The experiment harness is still being developed. Do not claim an experiment was run just because a plan exists. Once the matching script is present, capture:

- Experiment name/configuration, commit ID, date/time, seed, repetition number, and exact command.
- Client count and arrival schedule, autosave interval, reconnect rate, network profile, backlog, and relevant server options.
- Server CPU/memory and **load-generator CPU** during the run.
- `ss -s`, `ss -lnt`, `ss -ti`, `nstat -az`, `/proc/net/sockstat`, relevant sysctl settings, and a short pcap when the experiment needs packet evidence.
- Raw client latency/output logs and processed summaries. Run at least five repetitions with different seeds for each reported configuration; calculate means and 95% confidence intervals. Calculate Jain fairness for heterogeneous-client fairness results.

Create a separate directory per experiment and repetition, for example:

```text
results/raw/E1/threaded/seed-1/
results/raw/E1/async/seed-1/
results/processed/
```

Keep raw evidence unchanged. Commit only processed results and small reproducibility materials when appropriate; raw databases, logs, and pcaps are ignored by Git.

## 8. Transport evidence still required by the assignment

Capture these from actual Ubuntu runs and explain the observed result:

1. Listen backlog and accept queue behavior.
2. SYN queue behavior and retransmission timing under controlled loss; capture observations rather than assuming a fixed 1/3/7 second schedule.
3. TIME_WAIT count and whether changing `tcp_fin_timeout` changes TIME_WAIT on this kernel.
4. TCP keep-alive versus application heartbeat dead-peer detection.
5. Nagle/delayed-ACK behavior, including TCP_NODELAY on/off and pcap evidence.
6. Socket buffers and flow-control behavior.
7. Congestion behavior on the lossy mobile-like path.
8. Connection reuse versus opening a new connection for each request.

Do not change sysctls or qdisc settings without recording the before value, exact command, after value, and restoration command. Kernel behavior must be measured on this host.

## 9. Network emulation and cleanup

The `labnet/with_profile.sh` wrapper can run one loopback command using a planned campus, broadband, or mobile-like profile. Example:

```bash
bash labnet/with_profile.sh campus -- python -m loadgen.smoke_client
```

It only operates on loopback, refuses to replace a non-default root qdisc, and removes its qdisc on exit. A single loopback profile affects all local client/server traffic equally; it cannot create heterogeneous per-client paths. The load generator accepts `--source-ips` for client source binding; confirm the aliases work on this Ubuntu host before scaling. Per-group profiles, sysctl tuning, Docker/Mininet validation, and isolated security lab setup are still pending. Do not guess commands or run an attack.

Capture before/after snapshots around a command with:

```bash
bash experiments/linux_capture.sh results/raw/smoke -- python -m loadgen.smoke_client
```

The capture wrapper records socket, host, sysctl, process, and nstat snapshots and attempts a pcap on loopback if tcpdump and sudo are available. It does not replace the experiment-specific harness; record load-generator CPU continuously for load tests.

When a later experiment changes a qdisc, save its original state first and ensure a cleanup command runs on success and failure. After each run, verify:

```bash
tc qdisc show dev lo
ss -s
```

Do not leave temporary netem settings on the machine.

## 10. What to send back to the project owner

Send or commit:

- Completed `docs/environment.md` and the commit ID used.
- Exact commands and full results for each experiment/repetition.
- Raw logs, pcap, `ss`/`nstat`/sockstat/sysctl captures, and load-generator CPU records.
- Any errors, deviations, missing tools, or cleanup issues.
- Confirmation that all temporary qdisc settings were removed.

## Current readiness

- Environment sanity check: ready to run.
- Unit tests: ready to run.
- Threaded server smoke client: ready to run.
- Phase 3 crash/restart: ready to run; Linux SIGKILL result is required.
- E1–E8 experiment harness, netem profiles, capture helper, and isolated security lab: not all implemented yet. Wait for the relevant scripts before collecting those results.
