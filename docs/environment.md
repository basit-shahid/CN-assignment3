# Ubuntu test environment

Captured on **2026-12-11** from the Ubuntu host used for the Linux experiments. This is a managed execution context on a physical Latitude laptop. Local loopback sockets work, so the measured experiments and crash-recovery checks ran here. Privileged networking remains unavailable: `sudo` is blocked by the environment's `no new privileges` restriction, so qdisc changes and tcpdump capture could not be performed.

- Host: `aizaz-noor-Latitude-7480` (physical laptop)
- CPU: Intel Core i7-7600U; 2 cores / 4 threads visible (`nproc`: 4)
- OS: Ubuntu 24.04.5 LTS (Noble)
- Python: 3.12.3
- Kernel: `7.0.0-44-generic` (`x86_64`)
- Memory: 7.6 GiB total; 2.1 GiB available in the final snapshot; 7.8 GiB swap
- File descriptor limit: 1,048,576
- Tools: tcpdump 4.99.4, iproute2 `tc` 6.1.0
- TCP settings: `somaxconn=4096`, `tcp_max_syn_backlog=512`, `tcp_syncookies=1`, `tcp_fin_timeout=60`, local port range `32768 60999`, congestion control `cubic`
- Networking: local TCP bind/connect succeeded for the experiments. No sudo/CAP_NET_ADMIN; `tc` netem setup and privileged pcap capture were skipped without changing qdisc state.

The complete last sanity capture was saved locally at `results/raw/ubuntu-sanity/final-run.txt`. Raw results are git-ignored, so this file is not included in the repository; preserve it in the separate D3 evidence archive. It includes the exact command output and the failed safe netem probe. That snapshot was taken after experiments, so `ss` and `nstat` counters are cumulative host counters, not per-experiment deltas.

## Validation completed

- `python3 -m compileall -q exam loadgen experiments`: passed.
- Bash syntax checks for `experiments/linux_sanity.sh`, `experiments/linux_capture.sh`, and `labnet/with_profile.sh`: passed.
- Unit suite: 34 tests reported `OK`; the runner did not exit after its summary and was interrupted, so record this as a passing test summary with a runner-shutdown issue, not a clean exit.
- Threaded and asyncio servers both passed the Linux SIGKILL crash/recovery experiment; see [Phase 3 notes](phase3.md) and the ignored `results/crash-recovery/` artifacts.
- E1–E5 measured on Ubuntu; processed five-repetition summaries are in `results/processed/`, with raw logs/indexes under ignored `results/raw/`.

## Limits on remaining Linux evidence

This host cannot grant root networking capabilities to the managed process. The following still need a permitted Ubuntu VM or physical host with `CAP_NET_ADMIN` and, for packet capture, tcpdump privileges: E6 campus/broadband/mobile emulation and heterogeneous fairness; packet-level SYN/backlog, retransmission, keep-alive, Nagle/delayed-ACK, buffers/flow-control, and lossy congestion observations; and measurement of the effect of changing `tcp_fin_timeout`. E7 SYN-flood and slow-client security experiments also require the isolated lab and ethics conditions described in the proposal.

The current runbook is [linux-runbook.md](linux-runbook.md). Do not treat this laptop loopback workload as production capacity: client and server share one host, 127/8 aliases do not represent real NAT diversity, and exam/deadline runs use synthetic workloads.

## Additional validation on Linux Mint

Captured on **2026-12-12** in the development workspace. This machine is Linux
Mint 22.2 (`basit-HP-EliteBook-8440p`), kernel `6.14.0-29-generic`, Python
3.12.3, with a file descriptor limit of 1,048,576. These checks are Linux
validation only and do not replace evidence from the documented Ubuntu
measurement host.

- `python3 -m compileall -q exam loadgen experiments analysis`: passed.
- `bash -n run_all.sh run_linux_container.sh experiments/linux_sanity.sh experiments/linux_capture.sh labnet/with_profile.sh labnet/e6_namespaces.sh`: passed.
- `--help` checks passed for the analytical model calculator, fairness analyzer
  and aggregator, keep-alive probe, slow-client probe, and `run_all.sh`.
- The bounded slow-client probe ran against the local asyncio server with a
  one-second incomplete-frame timeout: **2/2 connections were closed by the
  server** in 1.006–1.007 seconds. This validates the probe and timeout path on
  loopback; it is not an E7 security result.
- `timeout 180s python3 -m unittest discover -s tests -v` inside the restricted
  execution sandbox: **incomplete**, status 124. It stalled while the async
  writer tried to wake the event loop. Local socket operations were also
  denied in that sandbox. Rerunning the focused module outside the sandbox
  passed all three tests: `python3 -m unittest tests.test_async_writer -v`
  (**3 tests, OK; 1.260 seconds**). No async-writer code change was needed.
- The full `run_all.sh full` experiment suite was not run: E1–E5 are full
  multi-run workloads. No analytical values were generated because the required
  transport observations and explicitly justified model inputs are still
  missing. The keep-alive blackhole probe and E6/E7 remain isolated-lab tasks.
