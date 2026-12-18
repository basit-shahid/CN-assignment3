# Validation Record

Date: 2026-12-13. Host: Ubuntu 24.04.5 LTS, Python 3.12.3, kernel `7.0.0-44-generic`.

## Automated checks

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests -v` | **PASS:** 36 tests, zero failures/errors, clean exit (latest run completed in about 2.2 seconds). |
| `python3 -m compileall -q exam loadgen experiments analysis` | **PASS** |
| `bash -n experiments/linux_sanity.sh experiments/linux_capture.sh labnet/with_profile.sh labnet/e6_namespaces.sh` | **PASS** |
| `git diff --check` | **PASS** after report edits and before commit. |

The first validation run exposed two issues: the threaded listener test threads could remain blocked in `accept()` after close, and the 10-second socket inactivity timeout was shorter than the normal 15-second application heartbeat. The threaded server now calls `shutdown(SHUT_RDWR)` before closing its listener, waking the accept loop. The default read-idle timeout is 30 seconds, allowing two default heartbeat intervals. After those fixes, the full suite passed and exited cleanly.

## Integration checks

- **Asyncio heartbeat:** 16-second simulated student session; one 15-second HEARTBEAT ACK and final SUBMIT ACK succeeded.
- **Threaded heartbeat:** same 16-second workload; one HEARTBEAT ACK and final SUBMIT ACK succeeded; server thread stopped cleanly.
- **Linux crash recovery:** re-run on 2026-12-13 passed for both models using SIGKILL; each recovered the acknowledged answer and next sequence. Detailed local evidence is under `results/crash-recovery/threaded/20261213T110607Z/` and `results/crash-recovery/async/20261213T110608Z/`, with matching server logs under `logs/`. These generated artifacts are git-ignored.
- **Load experiments:** five-repetition E1–E8 results are summarized in `results/processed/` and interpreted in the generated final report (`report/build_docs.py`).

## Re-run commands

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q exam loadgen experiments
bash -n experiments/linux_sanity.sh experiments/linux_capture.sh labnet/with_profile.sh
python3 -m experiments.phase3_crash_recovery --model both
```

## Scope of this validation

The test suite covers protocol, limits, storage/session behavior, asyncio server flow, timeouts, and async writer batching/shutdown. E6 privileged network emulation, packet capture, and E7 isolated-lab security tests were not run in this managed host. The host cannot use sudo/CAP_NET_ADMIN. See `docs/final-report.md` Section 9 before claiming every proposal requirement is complete.
