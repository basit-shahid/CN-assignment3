"""Create the expected student/group CSV used by the E6 fairness analyzer."""

import argparse
import csv
from pathlib import Path


def parse_group(value):
    try:
        name, count_text = value.split("=", 1)
        count = int(count_text)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("groups must use NAME=COUNT")
    if not name or not name.replace("-", "").isalnum() or count < 1:
        raise argparse.ArgumentTypeError("group name must be simple and count positive")
    return name, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", action="append", required=True, type=parse_group,
                        help="expected clients for a path group, e.g. campus=50")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    names = [name for name, _ in args.group]
    if len(names) != len(set(names)):
        parser.error("each group name may be supplied only once")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(("student_id", "group"))
        for name, count in args.group:
            for index in range(1, count + 1):
                writer.writerow(("{}-{:05d}".format(name, index), name))
    print("Wrote expected-client manifest to {}".format(args.output))


if __name__ == "__main__":
    main()
