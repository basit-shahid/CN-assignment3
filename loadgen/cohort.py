"""Run a bounded cohort of simulated students concurrently."""

import argparse
import asyncio
import json

from loadgen.student import run_student


async def run_cohort(
    host, port, count, max_concurrent, password,
    duration, save_interval, heartbeat_interval,
):
    """Start unique student sessions with a cap on simultaneous clients."""
    if count < 1 or max_concurrent < 1:
        raise ValueError("count and max_concurrent must both be positive")

    semaphore = asyncio.Semaphore(max_concurrent)

    async def run_one(index):
        student_id = "cohort-student-{:05d}".format(index)
        async with semaphore:
            try:
                return await run_student(
                    host, port, student_id, password, duration,
                    save_interval, heartbeat_interval,
                )
            except Exception as exc:
                return {"student_id": student_id, "error": str(exc)}

    results = await asyncio.gather(
        *(run_one(index) for index in range(1, count + 1))
    )
    failures = [result for result in results if "error" in result]
    return {
        "requested_students": count,
        "successful_students": count - len(failures),
        "failed_students": len(failures),
        "failures": failures,
    }


def main():
    parser = argparse.ArgumentParser(description="Run concurrent exam students")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--password", default="exam-demo")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--save-interval", type=float, default=30.0)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    args = parser.parse_args()
    result = asyncio.run(run_cohort(
        args.host, args.port, args.count, args.concurrency, args.password,
        args.duration, args.save_interval, args.heartbeat_interval,
    ))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
