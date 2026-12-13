# Linux experiment results

Updated: 2026-12-11. The runs below used the Ubuntu 24.04.5 laptop documented in [environment.md](environment.md). Client and server shared one four-logical-CPU machine and loopback. Source addresses were spread over 127/8 aliases where configured; this is not real NAT, routed campus traffic, or independent clients. Each reported group uses five repetitions. Processed summaries are tracked in `results/processed/`; raw logs and run indexes are retained locally under git-ignored `results/raw/`.

## Results

| Experiment | Configuration and observation |
|---|---|
| E1 concurrency | 100, 500, 1,000, and 2,000 clients; exam workload; threaded and asyncio; five repetitions per group. Every 500-client run completed all clients. At 1,000 and 2,000, the server's shared `MAX_INFLIGHT_REQUESTS=512` limit caused many failures: mean successful clients were async 516.2/516.4 and threaded 512.6/516.6, respectively. This is evidence of configured admission behavior, not a claim that the host served all 1,000/2,000 clients. At 100 clients, mean request rate was 184.2 req/s async and 170.6 threaded; mean p95 was 127 ms async (95% CI 41–213) and 210 ms threaded (100–321). At 500 clients, mean p95 was 2.04 s async (1.47–2.60) and 2.87 s threaded (1.88–3.87). Use the full table and intervals in `E1-concurrency.json`. |
| E2 login burst | 2,000 login-only clients over a 10 s arrival ramp and a separate 60 s ramp; five repetitions/model. All clients succeeded in all runs. For 10 s, mean throughput was 190.7 req/s async and 198.4 threaded; p95 latency was highly variable (async mean 785 ms, CI truncated at 0–1,970; threaded 415 ms, 264–567). For 60 s, mean throughput was 33.3 req/s for both; p95 was 7.55 ms async (7.29–7.81) and 7.03 ms threaded (6.85–7.21). |
| E3 deadline | 50 and 100 clients/model, five repetitions; accelerated 15 s exam timer, final save/submit 3 s before each session deadline, periodic heartbeat. All 1,500 sessions succeeded across configurations. This models per-session near-deadline submissions, not a globally synchronized two-hour exam. |
| E4 reuse | 200 request cycles/repetition, five repetitions/model. Threaded cycle latency: persistent 0.146 ms (95% CI 0.098–0.194), reconnect-per-request 0.494 ms (0.473–0.514). Async: persistent 0.253 ms (0.233–0.273), reconnect 0.778 ms (0.672–0.883). Mean TIME_WAIT delta was about 1 persistent vs 201 reconnecting. Reconnect cycles include a RESUME request before HEARTBEAT. `tcp_fin_timeout` was observed at 60 s and not changed, so its effect is untested. |
| E5 disconnect/resume | 100 and 500 clients/model, five repetitions, 10% random disconnect after acknowledged saves. All 6,000 sessions succeeded across configurations; the harness recorded 1,568 reconnects, with RESUME validating acknowledged state and sequence. |
| Crash recovery | Threaded and asyncio servers each passed a Linux SIGKILL recovery run. Both recovered the acknowledged answer and next sequence from the same SQLite database after restart. |

The intervals are Student-t 95% intervals over repetition-level metrics, not per-request confidence intervals. For nonnegative measures, the analyzer clamps a negative lower interval bound to zero. Results represent this one host and these synthetic workloads; they are not capacity guarantees for a campus deployment.

## Interpretation and limits

- E1's high-client groups reveal the server's 512 in-flight request cap. Their successes and failures should be read alongside that configured cap, not extrapolated as unconstrained scaling.
- E2's 10 s burst showed substantial latency variability. The 60 s ramp had low latency and completed all clients; these are different arrival rates and are not an apples-to-apples server-capacity comparison.
- E3 used a shortened session clock and heartbeat traffic during the wait. E5 used reconnect/resume after acknowledged saves; it did not emulate a lost ACK or a network partition.
- E4 shows the local latency and TIME_WAIT cost of reconnecting in this experiment. Because the sysctl was not changed, no conclusion about `tcp_fin_timeout` tuning is supported.
- The final host snapshot had cumulative TCP counters (including listen drops/overflows) after the experiment suite. It is not a per-run queue measurement. Privileged tcpdump capture and temporary netem/qdisc setup were unavailable, and the scripts left the existing qdisc unchanged.

## Still required by the project proposal

E6 campus/broadband/mobile profiles, per-client heterogeneous fairness/Jain index, and dead-peer comparisons need a permitted network-emulation host. E7 SYN-flood and slow-client experiments need the approved isolated lab and ethics conditions. Packet-level backlog/SYN retransmission, keep-alive versus heartbeat, Nagle/delayed ACK, socket buffer/flow-control, lossy congestion behavior, and measured `tcp_fin_timeout` effect remain outstanding. The six analytical calculations and report are now in `docs/final-report.md`; test and integration checks are recorded in `docs/validation.md`. Finish the remaining experiments if the assessor requires them, or obtain an explicit waiver before treating the whole assignment as final.
