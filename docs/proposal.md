# Assignment 3 Proposal: Transport-Layer Design, Load Testing and Hardening

## Problem and stakeholders

The server must handle login bursts, deliver exam papers, accept periodic saves and heartbeats, resume disconnected students, preserve acknowledged answers, and handle a deadline submission spike. It must bound resource use and remain observable under slow-client and connection overload.

| Stakeholder | Need | Priority and trade-off |
|---|---|---|
| Students | Durable answers, resume after reconnect, authoritative remaining time | Correctness first; durable writes can increase ACK latency. |
| Exam operator | Availability during start and deadline peaks | Bounded admission may return BUSY to some clients. |
| Server operator | Bounded connections/work and useful metrics | Limits must account for NAT and be measured. |
| Assessor | Fair, reproducible comparison with transport evidence | Performance evidence must be from Ubuntu and include limitations. |
| Student developer | Explainable solo implementation within five days | Prioritize required models and experiments; cut optional work. |

## Requirements and priorities

Functional requirements: LOGIN returns a token and remaining time; GET_PAPER returns questions; SAVE is idempotent by session and question; HEARTBEAT returns authoritative remaining time; RESUME returns saved question IDs and next sequence; SUBMIT is idempotent; restart recovers sessions and answers. A save ACK is released only after its durable write policy completes.

Frames use a four-byte big-endian length followed by UTF-8 JSON containing a `type` field. The decoder must handle partial and coalesced TCP reads and reject oversized or invalid messages.

Implement two required models: V1 thread-per-connection and V3 asyncio. Share protocol, session, storage, limits, and metrics so only connection handling differs. V2 bounded thread pool is optional; selectors, prefork, and process-per-connection are out of scope. Bound connections and in-flight work; use a loose pre-login per-IP cap and strict post-login per-session cap; use timeouts, keep-alive where supported, application heartbeat, BUSY responses, and jittered retries. Async SQLite fsync must run in a writer thread, never the event loop.

## Architecture and protocol

```text
Async or threaded load clients
             | TCP: length-prefixed JSON
       +-----+-------------------+
       |                         |
  V1 threaded                V3 asyncio
       +------------+------------+
                    |
  shared protocol, session, store, limits, metrics
                    |
              SQLite WAL
```

| Request | Response |
|---|---|
| `LOGIN{student_id,password}` | `LOGIN_OK{token,remaining}` |
| `GET_PAPER{}` | `PAPER{questions}` |
| `SAVE{seq,qid,answer}` | `ACK{seq,remaining}` |
| `HEARTBEAT{}` | `ACK{remaining}` |
| `RESUME{token}` | `RESUME_OK{saved_qids,next_seq,remaining}` |
| `SUBMIT{seq}` | `ACK{seq,remaining,final:true}` |
| Capacity/validation error | `BUSY{retry_after}` or `ERROR{code,msg}` |

## Experiments and evidence

All performance results come from Ubuntu. Windows is for logic checks only. Run at least five repetitions per configuration with distinct seeds; report means, 95% confidence intervals, and Jain fairness where applicable. Record load-generator CPU. Retain raw logs, `ss`/`nstat` captures, and pcaps; commit processed results.

| Experiment | Main question/evidence |
|---|---|
| E1 | Threaded versus asyncio throughput and latency from 100 to 2,000 clients, subject to host capacity. |
| E2 | 2,000 login burst over 10 s and 60 s; backlog/`somaxconn`, listen drops/overflows, SYN timing. |
| E3 | Deadline save/submit spike; TCP_NODELAY and per-save versus group commit latency. |
| E4 | Persistent versus per-request connections; TIME_WAIT, port use, and actual `tcp_fin_timeout` effect. |
| E5 | Disconnects, crash/restart, reconnect storm, and zero acknowledged-answer loss. |
| E6 | Campus/broadband/mobile-like profiles; fairness and dead-peer detection. |
| E7 | Isolated-lab SYN flood and slow clients; defense and legitimate-client side effects. |
| E8 | Focused tuning and remaining transport evidence; optional comparisons may be reduced. |

Capture listen/accept and SYN queues, SYN retransmit timing, TIME_WAIT, keep-alive versus heartbeat, Nagle/delayed ACK with pcap, buffers/flow control, congestion behavior on loss, and connection reuse.

## Analytical calculations

1. Listen and SYN queue sizing.
2. Little's Law.
3. M/M/1 or M/M/c latency versus measurements and model failure conditions.
4. TIME_WAIT estimate and ephemeral-port limit.
5. Expected setup delay under SYN loss probability.
6. Dead-peer detection time for keep-alive and heartbeat settings.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Five-day solo schedule | Preserve durability, idempotency, resume, E1/E2/E3/E5/E7 and required transport items; cut optional work first. |
| Load generator bottleneck | Async clients, multiple processes, sufficient file descriptors, and CPU recording. |
| Single-host results overstate deployment capacity | Disclose shared CPU, loopback/veth, shortened save intervals, and missing real network diversity. |
| SQLite blocks async service | Dedicated writer thread; measure group-commit delay; ACK after completion. |
| NAT clients unfairly rejected | Loose pre-login IP cap; test 40+ clients sharing a source IP. |
| Security test affects others | Isolated VM/container/Mininet only, no external connectivity, ethics undertaking first. |
| Kernel behavior differs | Capture and verify settings on the Ubuntu test host. |

## Work plan and contribution

Aizaz Noor and Abdul Basit Shahid share responsibility for this project.
[D6](../report/out/D6-Contributions-and-Ethics.pdf) describes each member's work.
Section 11 of [D4](../report/out/D4-Final-Report.pdf) records the tools used.

| Phase | Deliverable |
|---|---|
| 0 | Repo/environment skeleton; Ubuntu check deferred. |
| 1 | Proposal and framed JSON protocol with decoder tests. |
| 2–4 | Durable shared core and the two server models. |
| 5–8 | Load generation, experiments, transport and security evidence. |
| 9–11 | Analysis, report, reproducibility, demo and viva. |

## Limitations, ethics, recommendation

A single Ubuntu laptop running clients and server shares CPU and memory. Loopback/veth does not reproduce campus routing, independent machines, NAT diversity, or real wireless conditions; shortened save intervals will be disclosed. SYN-flood and slow-client tests occur only in an isolated lab after the ethics undertaking. The initial recommendation is to implement both required concurrency models with identical shared behavior, demonstrate durability and recovery first, and recommend deployment settings only from measured Ubuntu evidence.
