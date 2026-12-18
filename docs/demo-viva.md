# Demo and viva preparation

## Ten-minute demo outline

Use a clean Ubuntu checkout and the commit recorded in the report. Keep the
demo network local/isolated. Do not run a security attack during the demo.

| Time | Demonstration | Explain |
|---|---|---|
| 0:00–1:00 | Show the architecture and protocol framing | Four-byte length prefix, JSON message, shared server logic |
| 1:00–2:30 | Start V1 and V3 briefly; run the smoke client | Thread-per-connection versus asyncio; same protocol and storage |
| 2:30–4:00 | Run one student/cohort save flow | LOGIN, GET_PAPER, SAVE/ACK, heartbeat, deadline, SUBMIT |
| 4:00–6:30 | Run `experiments/phase3_crash_recovery.py --model both` | ACK before kill, SIGKILL, restart, RESUME, recovered answer/sequence |
| 6:30–8:30 | Show one processed comparison and its raw evidence | Repetitions, CI, load-generator CPU, server cap and limitations |
| 8:30–10:00 | Show the transport/security evidence ledger | What was captured, what still needs privileged lab/ethics approval |

Before the live demo, verify the run uses a fresh temporary database and logs,
record the commit ID, and preserve the output. If the live crash demo fails,
show the previously captured run honestly; do not edit results to make it look
successful.

## Viva question bank

### Protocol and correctness

1. TCP is a byte stream. Why does the application need a length prefix?
2. How does `FrameDecoder` handle a split frame and multiple frames in one read?
3. Why is a SAVE idempotent, and what does the `(session, qid, seq)` state
   prevent?
4. Why must an ACK wait until the durable commit completes?
5. How does RESUME recover the student's next sequence and saved question IDs?

### Concurrency and storage

6. What work occupies a thread in V1, and what work suspends a coroutine in V3?
7. Why can blocking SQLite/fsync stall an asyncio event loop?
8. What does the writer thread batch, and when are waiting ACK futures released?
9. What is the practical trade-off between per-save durability and group
   commit latency?

### Limits and workload

10. Why is the pre-login per-IP cap looser than the authenticated per-session
    cap?
11. How can a 40-student NAT test expose an overly strict IP limit?
12. How do arrival ramp, think time, saves, heartbeats, and reconnect backoff
    make the workload more realistic?
13. How do you know the load generator did not become the bottleneck?

### Transport and analysis

14. What does `Recv-Q` mean for a listening socket, and how can `somaxconn`
    cap the requested backlog?
15. Why should SYN retransmission timing be read from this host's pcap?
16. What did E4 show about persistent connections and TIME_WAIT? What did it
    not prove about `tcp_fin_timeout`?
17. Explain the difference between TCP keep-alive and an application
    heartbeat.
18. State Little's Law and one reason an M/M/c model breaks during an exam
    deadline spike.
19. What metric did you use for Jain's fairness index, and why must the client
    groups use the same workload duration?
20. What limitations come from running clients and server on one laptop?

### Security and integrity

21. Why must SYN-flood and slow-client tests run only in the approved isolated
    lab?
22. What changed for legitimate students when overload defenses were enabled?
23. Which parts of the implementation and analysis used outside tools,
    and how did you verify those results? See D4, section 11.

## Practice rule

Answer in your own words, point to the relevant file or captured result, and
state uncertainty when a measurement is missing. Do not claim Phase 7 or E7 is
complete until its required evidence exists.
