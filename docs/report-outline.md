# Final report drafting scaffold (12–15 pages)

Use this outline to turn the repository evidence into the submitted report.
Replace every bracketed prompt with your own explanation and measured values.
Do not present a planned experiment as a result. Only Ubuntu runs count as
performance/transport evidence.

## Suggested page budget

| Section | Pages | Main evidence |
|---|---:|---|
| Abstract and problem/stakeholders | 1 | Exam scenario, student/instructor/admin priorities, conflicts |
| Transport background | 1.5 | TCP handshake, framing, reliability, retransmission, congestion, keep-alive |
| Requirements and design | 1.5 | Requirement matrix, protocol, architecture diagram, trade-offs |
| Implementation and correctness | 1.5 | Shared session/store/limits, V1/V3 differences, crash recovery |
| Methodology and environment | 1.5 | Ubuntu hardware/kernel, topology, workload, seeds, repetitions, captures |
| Results and transport evidence | 3 | E1–E6/E8 where measured, all eight transport items, plots/tables |
| Analytical model vs measurement | 1.5 | Six calculations, assumptions, model failures |
| Security and ethics | 1 | Hardening, isolated-lab evidence or explicit pending status, side effects |
| Recommendation and limitations | 1 | Per-stakeholder configuration and emulation limits |
| Reproducibility, lessons, references, declarations | 1 | Commands, D3 archive, references, AI/tool declaration |

Adjust the budget to fit the instructor's page-count rules. Keep figures and
tables readable and discuss each one in the text.

## Section prompts

### 1. Problem and stakeholders

- Who uses the exam service, and what does each group need during login,
  autosave, disconnect/reconnect, and final submission?
- Identify the conflict between strict per-IP limits and many students behind
  one NAT. State priorities if correctness, fairness, latency, and cost conflict.

### 2. Transport background

Explain the TCP behavior relevant to the measured system in your own words:
connection setup, stream framing, retransmission, delayed ACK/Nagle, buffers,
congestion, TIME_WAIT, keep-alive, and SYN backlog defenses. Cite the RFCs in
the reference list and connect each concept to an experiment rather than
copying RFC text.

### 3. Design

Include a component diagram and a LOGIN/SAVE/ACK sequence diagram. Explain the
shared protocol, SQLite durability boundary, idempotency key, resume token,
server-authoritative deadline, NAT-aware limits, and why the two servers share
core behavior. State that V2, prefork, and a framework server are outside scope.

### 4. Implementation and correctness

Describe the thread-per-connection and asyncio connection layers, the bounded
writer thread, read/header timeouts, TCP options, and common tests. Include the
kill-9 recovery result only if the run log confirms zero lost acknowledged
answers for both models.

### 5. Method and environment

Record commit ID, Ubuntu/Python/kernel/hardware, topology, backlog and sysctl
values, client/server placement, source-IP approach, load-generator CPU,
arrival model, save interval, repetitions/seeds, confidence-interval method,
and capture commands. State the single-host CPU sharing, loopback/veth paths,
and any shortened session clocks.

### 6. Results

Use processed files in `results/processed/` and raw evidence from the separate
D3 archive. Report mean and 95% CI for at least five repetitions, plus Jain's
index for heterogeneous clients. Discuss E1's 512 in-flight cap explicitly;
do not call 1,000/2,000-client admission failures unconstrained capacity.
For each transport item, show the capture or state that it remains pending.

### 7. Analytical model

Use `analysis/analytical_models.py` output and explain all six calculations.
For each, compare the model with a measurement, name its assumptions, and say
why burst arrivals, fsync, client/server CPU sharing, or kernel limits change
the result.

### 8. Security and ethics

Describe defenses and side effects. Include SYN-flood or slow-client findings
only if captured in the signed, isolated lab. If that lab was unavailable,
state the limitation clearly and do not imply the attack test ran.

### 9. Recommendation and limitations

Recommend settings separately for students, instructors, and administrators.
Discuss admission behavior, durability/latency trade-offs, fairness, operational
cost, the single-host emulator, missing privileges, and evidence that is still
pending.

### 10. Reproducibility, references, declarations

Link commands in `README.md`/`run_all.sh`, identify raw and processed evidence,
include ethics and contribution statements, and disclose AI/tool assistance in
the form required by the instructor. AI-assisted code was added to the
experiment harness and analysis utilities; do not imply it was all written
solely by the student.

## Reference starting points

- [RFC 9293 — Transmission Control Protocol (TCP)](https://www.rfc-editor.org/rfc/rfc9293.html)
- [RFC 1122 — Requirements for Internet Hosts: Communication Layers](https://www.rfc-editor.org/rfc/rfc1122.html)
- [RFC 6298 — Computing TCP's Retransmission Timer](https://www.rfc-editor.org/rfc/rfc6298.html)
- [RFC 5681 — TCP Congestion Control](https://www.rfc-editor.org/rfc/rfc5681.html)
- [RFC 4987 — TCP SYN Flooding Attacks and Common Mitigations](https://www.rfc-editor.org/rfc/rfc4987.html)

Verify the instructor's required citation format and check whether an RFC has
been updated before final submission.
