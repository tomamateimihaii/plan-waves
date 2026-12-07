"""Find the tasks an agent can start from a dependency plan."""

import argparse
from dataclasses import asdict, dataclass
from graphlib import CycleError, TopologicalSorter
import json
from pathlib import Path
import sys


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class Schedule:
    done: list[str]
    ready: list[str]
    waves: list[list[str]]
    blocked: dict[str, list[str]]


def distinct_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def labels(tasks: list[str]) -> str:
    return ", ".join(repr(task) for task in tasks)


def read_graph(path: Path) -> dict[str, list[str]]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_keys)
    if not isinstance(raw, dict) or set(raw) != {"tasks"} or not isinstance(raw["tasks"], dict):
        raise PlanError("plan must contain a tasks object")
    tasks = raw["tasks"]
    graph = {}
    for task, prerequisites in sorted(tasks.items()):
        if not task.strip():
            raise PlanError("task IDs must be non-empty strings")
        if not isinstance(prerequisites, list) or any(
            not isinstance(item, str) or not item.strip() for item in prerequisites
        ):
            raise PlanError(f"dependencies for {task!r} must be an array of task IDs")
        if len(set(prerequisites)) != len(prerequisites):
            raise PlanError(f"{task!r} has a duplicate dependency")
        missing = sorted(set(prerequisites) - tasks.keys())
        if missing:
            raise PlanError(f"{task!r} depends on unknown tasks {labels(missing)}")
        graph[task] = sorted(prerequisites)
    return graph


def order_tasks(graph: dict[str, list[str]]) -> list[str]:
    try:
        return list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        cycle = " -> ".join(repr(task) for task in error.args[1])
        raise PlanError(f"dependency cycle {cycle}") from error


def plan(graph: dict[str, list[str]], done: set[str], held: set[str]) -> Schedule:
    unknown = sorted((done | held) - graph.keys())
    if unknown:
        raise PlanError(f"unknown task IDs {labels(unknown)}")
    overlap = sorted(done & held)
    if overlap:
        raise PlanError(f"tasks cannot be both done and held ({labels(overlap)})")
    order = order_tasks(graph)
    for task in sorted(done):
        pending = sorted(set(graph[task]) - done)
        if pending:
            raise PlanError(f"completed task {task!r} has unfinished dependencies {labels(pending)}")

    levels = {}
    waves = []
    blocked = {}
    for task in order:
        if task in done:
            continue
        causes = {task} if task in held else set()
        for parent in graph[task]:
            causes.update(blocked.get(parent, ()))
        if causes:
            blocked[task] = sorted(causes)
            continue

        # A task's wave follows the last unfinished prerequisite's wave.
        level = 1 + max((levels.get(parent, 0) for parent in graph[task]), default=0)
        levels[task] = level
        if level > len(waves):
            waves.append([])
        waves[level - 1].append(task)

    sorted_waves = [sorted(wave) for wave in waves]
    return Schedule(
        done=sorted(done),
        ready=sorted_waves[0] if sorted_waves else [],
        waves=sorted_waves,
        blocked=dict(sorted(blocked.items())),
    )


def text_report(schedule: Schedule) -> str:
    lines = [f"Ready now ({len(schedule.ready)})"]
    lines.extend(f"- {task!r}" for task in schedule.ready)
    if schedule.waves:
        lines.extend(["", "Execution waves"])
        lines.extend(f"{number}. {labels(wave)}" for number, wave in enumerate(schedule.waves, 1))
    if schedule.blocked:
        lines.extend(["", "Blocked by holds"])
        lines.extend(f"- {task!r} blocked by {labels(causes)}" for task, causes in schedule.blocked.items())
    if schedule.done:
        lines.extend(["", f"Completed {labels(schedule.done)}"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plan-waves", description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON file describing task dependencies")
    parser.add_argument("--done", action="append", default=[], metavar="TASK",
                        help="mark a task completed, repeat for more tasks")
    parser.add_argument("--hold", action="append", default=[], metavar="TASK",
                        help="hold a task and its dependent work")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    try:
        schedule = plan(read_graph(args.plan), set(args.done), set(args.hold))
    except (OSError, ValueError, RecursionError) as error:
        print(f"plan-waves: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(asdict(schedule), indent=2))
    else:
        print(text_report(schedule))
    return 0


if __name__ == "__main__":
    sys.exit(main())
