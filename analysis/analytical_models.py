"""Calculate six assignment capacity/transport models from explicit inputs."""

import argparse
import json
import math
from pathlib import Path


def require_number(section, name, minimum=None, maximum=None, integer=False):
    value = section.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("{} must be a number in the input JSON".format(name))
    if integer and not float(value).is_integer():
        raise ValueError("{} must be an integer".format(name))
    value = int(value) if integer else float(value)
    if not math.isfinite(value):
        raise ValueError("{} must be finite".format(name))
    if minimum is not None and value < minimum:
        raise ValueError("{} must be at least {}".format(name, minimum))
    if maximum is not None and value > maximum:
        raise ValueError("{} must be at most {}".format(name, maximum))
    return value


def mmc_metrics(arrival_rate, service_rate, workers):
    """Return Erlang-C M/M/c estimates; return infinite delay if unstable."""
    offered_load = arrival_rate / service_rate
    utilization = offered_load / workers
    if utilization >= 1:
        return {"utilization": utilization, "stable": False,
                "probability_of_wait": None, "mean_queue_seconds": None,
                "mean_system_seconds": None}

    log_terms = [n * math.log(offered_load) - math.lgamma(n + 1)
                 for n in range(workers)]
    log_extra = (workers * math.log(offered_load)
                 - math.lgamma(workers + 1) - math.log1p(-utilization))
    largest = max(log_terms + [log_extra])
    log_denominator = largest + math.log(
        sum(math.exp(term - largest) for term in log_terms)
        + math.exp(log_extra - largest)
    )
    probability_wait = math.exp(log_extra - log_denominator)
    mean_queue = probability_wait / (workers * service_rate - arrival_rate)
    return {"utilization": utilization, "stable": True,
            "probability_of_wait": probability_wait,
            "mean_queue_seconds": mean_queue,
            "mean_system_seconds": mean_queue + 1 / service_rate}


def expected_syn_extra_delay(loss_probability, retransmission_delays):
    """Expected retry delay conditional on eventual SYN success."""
    attempts_after_first = len(retransmission_delays)
    success_probability = 1 - loss_probability ** (attempts_after_first + 1)
    if success_probability <= 0:
        return None, 1.0
    weighted_delay = 0.0
    cumulative_delay = 0.0
    for failures, delay in enumerate(retransmission_delays, start=1):
        cumulative_delay += delay
        weighted_delay += ((loss_probability ** failures)
                           * (1 - loss_probability) * cumulative_delay)
    return weighted_delay / success_probability, 1 - success_probability


def calculate(inputs):
    queue = inputs["queue"]
    login_clients = require_number(queue, "login_clients", minimum=1)
    arrival_window = require_number(queue, "arrival_window_seconds", minimum=0.001)
    accept_stall = require_number(queue, "accept_stall_seconds", minimum=0.001)
    syn_rate = require_number(queue, "syn_arrival_rate_per_second", minimum=0)
    syn_hold = require_number(queue, "syn_queue_hold_seconds", minimum=0.001)
    safety = require_number(queue, "safety_factor", minimum=1)
    login_rate = login_clients / arrival_window

    little = inputs["little_law"]
    session_rate = require_number(little, "session_arrival_rate_per_second", minimum=0.001)
    session_lifetime = require_number(little, "mean_session_lifetime_seconds", minimum=0.001)

    mmc = inputs["mmc"]
    request_rate = require_number(mmc, "request_rate_per_second", minimum=0.001)
    service_rate = require_number(mmc, "service_rate_per_worker_per_second", minimum=0.001)
    workers = require_number(mmc, "workers", minimum=1, maximum=512, integer=True)
    measured_latency = mmc.get("measured_mean_latency_seconds")
    if measured_latency is not None:
        measured_latency = require_number(
            mmc, "measured_mean_latency_seconds", minimum=0
        )

    time_wait = inputs["time_wait"]
    close_rate = require_number(time_wait, "new_connections_per_second", minimum=0)
    tw_seconds = require_number(time_wait, "time_wait_seconds", minimum=0.001)
    port_start = require_number(time_wait, "ephemeral_port_start", minimum=1,
                                 integer=True)
    port_end = require_number(time_wait, "ephemeral_port_end", minimum=port_start,
                               integer=True)
    port_count = port_end - port_start + 1

    syn = inputs["syn_loss"]
    loss_probability = require_number(syn, "probability", minimum=0, maximum=1)
    baseline_rtt_ms = require_number(syn, "baseline_rtt_ms", minimum=0)
    raw_delays = syn.get("observed_retransmission_delays_seconds")
    if not isinstance(raw_delays, list) or not raw_delays:
        raise ValueError("observed_retransmission_delays_seconds must be a nonempty list")
    delays = []
    for value in raw_delays:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("each observed SYN retry delay must be numeric")
        if not math.isfinite(value) or value <= 0:
            raise ValueError("each observed SYN retry delay must be positive and finite")
        delays.append(float(value))
    extra_delay, failure_probability = expected_syn_extra_delay(
        loss_probability, delays
    )

    dead_peer = inputs["dead_peer"]
    keepalive_idle = require_number(dead_peer, "keepalive_idle_seconds", minimum=1)
    keepalive_interval = require_number(dead_peer, "keepalive_interval_seconds", minimum=1)
    keepalive_count = require_number(dead_peer, "keepalive_probe_count", minimum=1,
                                     integer=True)
    heartbeat_interval = require_number(dead_peer, "heartbeat_interval_seconds", minimum=0.001)
    heartbeat_timeout = require_number(
        dead_peer, "heartbeat_response_timeout_seconds", minimum=0.001
    )

    mmc_result = mmc_metrics(request_rate, service_rate, workers)
    return {
        "inputs": inputs,
        "calculations": {
            "queue_sizing": {
                "login_arrival_rate_per_second": login_rate,
                "estimated_accept_queue": math.ceil(login_rate * accept_stall * safety),
                "estimated_syn_queue": math.ceil(syn_rate * syn_hold * safety),
                "method": "arrival rate times queue hold/stall duration, with safety factor",
            },
            "little_law": {
                "expected_concurrent_sessions": session_rate * session_lifetime,
                "method": "L = arrival rate times mean session lifetime",
            },
            "mmc_model": {
                **mmc_result,
                "measured_mean_latency_seconds": measured_latency,
                "measured_minus_model_seconds": (
                    measured_latency - mmc_result["mean_system_seconds"]
                    if measured_latency is not None and mmc_result["stable"] else None
                ),
                "method": "Erlang-C M/M/c; assumes independent Poisson arrivals and exponential service",
            },
            "time_wait_and_ephemeral_ports": {
                "estimated_time_wait_sockets": close_rate * tw_seconds,
                "ephemeral_port_count": port_count,
                "max_new_connections_per_second_one_local_ip_one_remote_tuple":
                    port_count / tw_seconds,
                "port_pool_fill_seconds_at_input_close_rate": (
                    port_count / close_rate if close_rate > 0 else None
                ),
                "method": "TIME_WAIT occupancy = close rate times TIME_WAIT duration",
            },
            "syn_loss_setup_delay": {
                "loss_probability_per_syn_attempt": loss_probability,
                "baseline_rtt_ms": baseline_rtt_ms,
                "expected_extra_retry_delay_seconds_given_success": extra_delay,
                "expected_total_setup_seconds_given_success": (
                    baseline_rtt_ms / 1000 + extra_delay
                    if extra_delay is not None else None
                ),
                "probability_all_attempts_fail": failure_probability,
                "observed_retry_delays_seconds": delays,
                "method": "independent SYN losses; retry schedule must come from this host's capture",
            },
            "dead_peer_detection": {
                "estimated_tcp_keepalive_seconds": (
                    keepalive_idle + keepalive_interval * keepalive_count
                ),
                "estimated_application_heartbeat_seconds": (
                    heartbeat_interval + heartbeat_timeout
                ),
                "method": "configuration estimate; compare with measured blackhole probe",
            },
        },
        "limitations": [
            "These are analytical estimates, not measurements or capacity guarantees.",
            "Linux may cap queue sizes and adjust socket buffers; use captured effective values.",
            "M/M/c assumptions often fail during bursts, autosaves, database fsync, and correlated deadlines.",
            "Ephemeral port capacity assumes one local IP and one remote address/port tuple.",
            "The SYN model treats loss as independent SYN-segment loss and uses the measured retry schedule.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="completed JSON based on the template")
    parser.add_argument("--output", type=Path, help="write JSON (default: stdout)")
    args = parser.parse_args()
    try:
        inputs = json.loads(args.input.read_text(encoding="utf-8"))
        result = calculate(inputs)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
