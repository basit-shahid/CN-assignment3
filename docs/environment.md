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

- `python3 -m compileall -q exam loadgen experiments analysis`: passed.
- Bash syntax checks for `experiments/linux_sanity.sh`, `experiments/linux_capture.sh`, and `labnet/with_profile.sh`: passed.
- Ubuntu rerun on 2026-12-13: all 36 unit tests passed with zero failures/errors and clean process exit after listener shutdown was fixed. See `docs/validation.md` for commands and current integration results.
- Threaded and asyncio servers both passed the Linux SIGKILL crash/recovery experiment (`experiments/phase3_crash_recovery.py`); see the ignored `results/crash-recovery/` artifacts.
- E1–E5 measured on Ubuntu; processed five-repetition summaries are in `results/processed/`, with raw logs/indexes under ignored `results/raw/`.

## Limits on remaining Linux evidence

This host cannot grant root networking capabilities to the managed process. The following still need a permitted Ubuntu VM or physical host with `CAP_NET_ADMIN` and, for packet capture, tcpdump privileges: E6 campus/broadband/mobile emulation and heterogeneous fairness; packet-level SYN/backlog, retransmission, keep-alive, Nagle/delayed-ACK, buffers/flow-control, and lossy congestion observations; and measurement of the effect of changing `tcp_fin_timeout`. E7 SYN-flood and slow-client security experiments also require the isolated lab and ethics conditions described in the proposal.

The current runbook is [linux-runbook.md](linux-runbook.md). Do not treat this laptop loopback workload as production capacity: client and server share one host, 127/8 aliases do not represent real NAT diversity, and exam/deadline runs use synthetic workloads.

## Additional validation on Linux Mint

Captured on **2026-12-12** in the development workspace. The host is Linux Mint
22.2 (`basit-HP-EliteBook-8440p`), kernel `6.14.0-29-generic`, Python 3.12.3,
Intel Core i5 M 520 (2 cores / 4 threads), 3.6 GiB memory, no swap, and a file
descriptor limit of 1,048,576. It is not the documented Ubuntu measurement
host. The complete read-only host capture is
`results/raw/linux-validation/mint-environment-20261212T140754Z.txt`. The
loopback qdisc query failed with `Operation not permitted`; no qdisc or sysctl
was changed. The validation commands used loopback only.

- `python3 -m compileall -q exam loadgen experiments analysis`: passed.
- `bash -n run_all.sh experiments/linux_sanity.sh experiments/linux_capture.sh labnet/with_profile.sh labnet/e6_namespaces.sh labnet/run_lab.sh`: passed.
- `--help` checks passed for the analytical model calculator, fairness analyzer
  and aggregator, keep-alive probe, slow-client probe, and `run_all.sh`.
- The bounded slow-client probe ran against the local asyncio server with a
  one-second incomplete-frame timeout: **2/2 connections were closed by the
  server** in 1.006–1.007 seconds. This validates the probe and timeout path on
  loopback; it is not an E7 security result.
- The focused async-writer module passed outside the restricted sandbox:
  `python3 -m unittest tests.test_async_writer -v` (**3 tests, OK; 1.260
  seconds**). No async-writer code change was needed.
- Full suite command: `source .venv/bin/activate && python -m unittest discover
  -s tests -v`. All **36 tests reported `OK`** in 13.517 seconds, but the
  process did not exit during the five-minute guard. The timeout sent an
  interrupt during Python thread shutdown, and the recorded exit status is
  **124**; count this run as **incomplete**, not a clean suite pass. Full output
  and status are in `results/raw/linux-validation/mint-tests-20261212T140118Z.log`
  and `.status`.
- Shutdown investigation: a focused faulthandler run showed the non-daemon
  `test_server_limits` server thread blocked in `accept()` while teardown was
  joining it. Closing the listening socket from the teardown thread did not
  wake `accept()` on this host. The listener now uses a 0.25-second accept
  timeout, checks the stop event after wakeup, and closes any socket accepted
  during shutdown; test teardown asserts the thread stopped. Focused lifecycle
  tests passed (**9 tests, exit 0**).
- Full suite rerun after that fix: **36 tests passed**, process exit status
  **0**, 8.031 seconds. Output and status are in
  `results/raw/linux-validation/mint-tests-fix-20261212T142408Z.log` and
  `.status`. The status file's `commit` field is the branch base before the
  local fix; the tested worktree included the listener and teardown changes in
  `exam/server_threaded.py` and `tests/test_server_limits.py`. The exact patch
  checksum is recorded in the run's `.context` sidecar.
- Linux SIGKILL crash/recovery command:
  `source .venv/bin/activate && python -m experiments.phase3_crash_recovery
  --model both` (exit status **0**). Both threaded and asyncio results were
  `PASS`, each reported `kill_method: SIGKILL`,
  `linux_kill_9_evidence: True`, `acknowledged_answer_recovered: True`, and
  `next_seq: 2`. Preserve the generated databases under
  `results/crash-recovery/{threaded,async}/` and logs under `logs/`; the
  captured command output is `results/raw/linux-validation/mint-crash-recovery-20261212T140644Z.log`.
- Small pilot command:
  `python -m experiments.load_measure --models threaded async --clients 10
  --ramp-seconds 5 --saves 2 --repetitions 1 --source-ip-count 4 --output
  results/raw/linux-validation/mint-pilot` (exit status **0**). Each model
  completed 10/10 clients with 0 failures and 50 requests. Recorded
  load-generator CPU was **0.116962 s (2.278% of one core)** for threaded and
  **0.111906 s (2.185%)** for asyncio. Per-model summaries, request logs,
  server logs, and databases are retained in `mint-pilot/`; this single
  repetition is a pilot, not reportable performance evidence. Full console
  output is `results/raw/linux-validation/mint-pilot-20261212T140712Z.log`.
- The full `run_all.sh full` experiment suite was not run: E1–E5 are full
  multi-run workloads. No analytical values were generated because the required
  transport observations and explicitly justified model inputs are still
  missing. The keep-alive blackhole probe and E6/E7 remain isolated-lab tasks.

### Verified external evidence archive

- File: `mint-evidence-20261212-191619.tar.gz`
- Storage: sibling directory `../CN-assignment3-evidence/`, outside Git.
- Exact size: **39,883 bytes**.
- SHA-256: `85e678061faf9f9aef109f9d162c48cb626f99d8a7a194ecf39e9257a1b3d0c3`;
  it matches the supplied checksum. `tar -tzf` confirmed that the archive
  contains the initial Mint validation output, pilot artifacts, and
  crash-recovery databases/logs. It predates the clean suite rerun; that rerun
  is separately preserved under `results/raw/linux-validation/`.
- The default `python3 -m venv .venv` command failed on this Mint install
  because `ensurepip` was unavailable. `python3 -m venv --without-pip .venv`
  succeeded; the project needs only the standard library. The README and Linux
  runbook now document this verified fallback.
