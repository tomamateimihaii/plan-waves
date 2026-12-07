# Plan Waves

See which tasks an agent can start in a dependency plan. Plan Waves shows ready tasks, groups later work by dependency, and traces blocked tasks back to the holds that caused them.

## Try it

Run the bundled example from a checkout with Python 3.11 or later.

```sh
python src/plan_waves.py examples/handoff.json --done inventory --hold review
```

The summary, fixture refresh, and result validation can start now. The report shows that publishing is waiting on the review hold. Install the `plan-waves` command with `python -m pip install .`. Add `--format json` for scriptable results.

## Write a plan

Use a JSON `tasks` object. Each key is a task ID and its value is the list of tasks that need to finish first.

```json
{
  "tasks": {
    "collect": [],
    "draft": ["collect"],
    "verify": ["collect"],
    "review": ["draft", "verify"]
  }
}
```

- Repeat `--done TASK` to supply completed tasks. Their prerequisites must also be completed.
- Repeat `--hold TASK` to mark work that is waiting on a decision or resource. The report lists each held task and all tasks that depend on it.
- The `ready` list contains work available now. Each later wave assumes the earlier unblocked work finishes. Tasks within a wave are sorted by ID.

The command reads the plan and prints a report. A valid plan exits `0`, including a plan with holds. Invalid input exits `2` and reports the problem, such as an unknown prerequisite or a dependency cycle. The ordering uses Python's `TopologicalSorter`. [Python graphlib documentation](https://docs.python.org/3.11/library/graphlib.html)

## Develop

```sh
python -m unittest discover -s tests -v
```
