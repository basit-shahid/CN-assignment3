# Phase 9: Analytical model and measurements

## Goal

Use simple queueing and transport formulas to predict rough behavior, then
compare those predictions with the Ubuntu measurements. The formulas are
models: they make assumptions that the bursty exam workload often violates.
Use only Ubuntu measurements in the input file. Label design assumptions
separately from measured values.

## Six calculations

1. **Accept and SYN queue sizing.** Approximate required queue capacity as
   arrival rate multiplied by the time connections wait in that queue, with a
   stated safety factor. Keep the completed-connection accept queue separate
   from incomplete SYN handshakes.
2. **Little's Law.** Estimate average concurrent sessions with
   `L = arrival_rate × mean_session_lifetime`.
3. **M/M/c.** Estimate utilization, wait probability, and mean time in the
   system from request arrival rate, per-worker service rate, and worker count.
   Compare the predicted latency with measured latency and explain where
   Poisson arrivals/exponential service do not match login bursts, autosaves,
   fsync batches, or a deadline spike.
4. **TIME_WAIT and ephemeral ports.** Estimate TIME_WAIT occupancy with
   `close_rate × TIME_WAIT_duration`. Estimate the per-second new-connection
   ceiling for one local IP and one remote address/port tuple from the
   ephemeral-port range and TIME_WAIT duration.
5. **SYN-loss setup delay.** Use the measured retransmission delays from the
   pcap and a stated independent SYN-loss probability to estimate the extra
   delay conditional on eventual success and the probability all attempts
   fail. Do not assume a remembered 1/3/7-second schedule.
6. **Dead-peer detection.** Compare an approximate TCP keep-alive detection
   time with application-heartbeat interval plus response timeout. Compare
   both estimates with the isolated blackhole probe.

## Prepare the inputs

Copy `analysis/model_inputs.template.json` to a new analysis-input file and
replace every `null` with values from the experiment records or a clearly
stated design assumption. For the SYN retry list, use timestamps measured on
the Ubuntu kernel. Get the ephemeral port range and queue settings from the
capture output, and use measured request rates/latencies from processed run
summaries. Do not substitute Windows logic-check numbers.

Required inputs are grouped by calculation in the JSON template. In
particular, `accept_stall_seconds`, service rate per worker, mean session
lifetime, SYN loss probability, and mean close rate require explicit
justification; do not silently pick convenient values.

## Produce the calculations

From the repository root:

```bash
python3 -m analysis.analytical_models \
  analysis/model_inputs.json \
  --output results/processed/analytical-models.json
```

The script uses only the Python standard library and writes each formula's
result plus assumptions and limitations. Its M/M/c calculation is an Erlang-C
estimate. An unstable queue (`utilization >= 1`) is reported as unstable, not
as a finite latency prediction.

For E6, run `experiments.analyze_fairness` once per seed, then aggregate the
run-level fairness and latency summaries with Student-t 95% intervals:

```bash
python3 -m analysis.aggregate_fairness \
  results/raw/E6/async/seed-1/fairness.json \
  results/raw/E6/async/seed-2/fairness.json \
  results/raw/E6/async/seed-3/fairness.json \
  results/raw/E6/async/seed-4/fairness.json \
  results/raw/E6/async/seed-5/fairness.json \
  --output results/processed/E6-async-fairness.json
```

Repeat for the threaded server. Intervals are over independent repetition-level
summaries, not individual packets or requests. Keep the raw per-client CSVs for
D3 and report the fairness metric definition exactly.

## Interpretation and limits

- Queue sizing uses an assumed wait/stall duration; a real Linux backlog is
  also affected by kernel caps and application accept behavior.
- Little's Law describes averages over a stable observation window. It does
  not describe a ten-second login spike by itself.
- M/M/c assumes independent Poisson arrivals and exponential service times.
  Disk flushes, writer group commits, synchronized deadlines, admission caps,
  and a shared client/server CPU violate those assumptions.
- TIME_WAIT occupancy uses an observed close rate and duration. Port limits
  depend on local addresses and remote tuples; state that scope.
- The SYN calculation assumes independent losses and the observed retry
  schedule. A queue overflow, loss of SYN-ACK, or changing RTO needs separate
  treatment.
- Keep-alive formulas are estimates. Kernel timers and application read
  timeouts can cause different observed closure times.

**Current status:** calculator and E6 interval aggregation are prepared, but
the input file is intentionally unfilled. Final calculations await validated
Ubuntu captures for the missing transport values.
