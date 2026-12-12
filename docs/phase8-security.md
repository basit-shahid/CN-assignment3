# Phase 8: Security hardening and isolated tests

## Safety gate

The SYN-flood and slow-client tests are permitted only inside the assignment's
isolated lab, with the required ethics undertaking signed. The target and
clients must be in a VM, container network, or namespaces with no external
connectivity. Do not bridge the test network to campus, home, or public
networks. No attack test has been run for this project yet.

## Existing defenses

- `exam/limits.py` caps total connections, in-flight work, pre-login clients
  per IP, and connections per authenticated session.
- Both server models close clients that do not finish a frame within the
  configured header timeout. The default is five seconds and can be changed
  with `--header-timeout-seconds`.
- Both server models reject invalid backlog, timeout, and socket-buffer values
  at startup.
- The load generator can hold a small number of connections before LOGIN; the
  partial-frame test below checks the server's frame timeout separately.

## Bounded slow-client check

`experiments/slow_client_probe.py` opens at most 20 connections to either
`127.0.0.1` or the private E6 server address `10.77.0.1`. Each connection sends
a length prefix and one byte of an incomplete body, then observes whether the
server closes it. The E6 address is accepted only when the project namespace
lab marker exists. The probe waits no more than 30 seconds and does not target
arbitrary hosts.

On the isolated Ubuntu lab, start one model with the default five-second frame
timeout:

```bash
python3 -m exam.server_async --host 127.0.0.1 --port 9001 \
  --header-timeout-seconds 5 --db-path results/raw/E7/slow/async.db
```

In another terminal, run a small probe and retain its JSON output:

```bash
python3 -m experiments.slow_client_probe --host 127.0.0.1 --port 9001 \
  --connections 10 --hold-seconds 12 \
  --output results/raw/E7/slow/async-probe.json
```

Repeat for the threaded model on port 9000 and, where permitted, run a small
legitimate cohort at the same time to measure the defense's side effects.
Capture server logs, `ss`, `nstat`, CPU, and the exact command. The result
should show how quickly incomplete-frame sockets are closed; do not describe
this ten-client check as a large-scale attack simulation.

## SYN-flood experiment plan

The required SYN-flood comparison is still gated on the signed undertaking and
an isolated lab with no external interface. Before that gate is met, do not
generate SYN-flood traffic. Once approved, the operator should use the
instructor-approved bounded command inside the isolated client namespace,
compare the baseline and `tcp_syncookies` configurations, and preserve pcap,
`ss -lnt`, SYN-RECV samples, `nstat` deltas, CPU, and legitimate-client results.
Save the original sysctl value and restore it after the run, including on
failure. Never infer success from the command's packet count alone; record
queue behavior and service to legitimate clients.

## NAT-aware limits

The existing tests exercise 40 clients sharing one source IP and the
pre-login/post-login limit distinction. Preserve those correctness results.
For the Ubuntu demonstration, run at least 40 clients from one isolated source
namespace, then compare a higher per-IP cap with a strict per-session cap.
Record legitimate-client completion and latency alongside rejected requests.
Do not treat loopback aliases as a real NAT gateway.

## Evidence checklist

- Signed ethics undertaking and a diagram showing the lab has no external
  connectivity.
- Baseline and hardened settings, exact commands, commit ID, and cleanup.
- At least five seeded repetitions for reported comparisons.
- Attack-side and legitimate-client success, latency, and resource use.
- Raw pcap/log/counter evidence retained for D3; processed results tracked in
  `results/processed/`.

**Current status:** defenses and a bounded slow-client probe are prepared.
Neither the isolated lab nor signed ethics undertaking has been confirmed, so
E7 remains incomplete and no attack traffic has been generated.
