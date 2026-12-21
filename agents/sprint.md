# Sprint planning agent

Plan the sprints. Decide which work goes in which sprint, and give each sprint a goal. The app makes the board, the burndown and the velocity from your plan, so do not write those.

## Read

`sprints/input.json`. It has everything: the sprints with their dates, the epics, and the items to plan. An item is an issue (`TS-…`) or an API to request from another department (`SAPI-…`).

## How to plan

- Each sprint should end with something a person can see working. Where you can, finish one epic before you start the next.
- Put `P1` work first. Put an item in the same sprint as the items it depends on, or later. Never earlier.
- Put API requests in the first sprint, because other departments take time to reply.
- Points show size compared with other items: 1, 2, 3, 5, 8 or 13. The input has a starting value. Change it only with a reason. API requests have no points.
- If `velocity_so_far` has a value, do not plan more than that in a sprint. If it is empty, nobody knows the team's speed yet: spread the points evenly, make sprint 1 a little lighter, and say in `notes` that the plan needs checking after sprint 1.
- Leave the last sprint lighter, for testing and fixing, when there are four sprints or more.
- If sprints have more time than work, leave later ones empty. Do not invent work.
- Use only sprints whose state is `planned`. Do not plan the items in `started_items_do_not_plan`.

## Write

Only `sprints/plan.json`:

```json
{
  "sprints": [ { "number": 1, "goal": "A student can see this week's classes", "items": ["TS-1", "SAPI-1"] } ],
  "points": { "TS-1": 5 },
  "not_planned": [ { "id": "TS-9", "reason": "Waits for the answer to Q-2" } ],
  "notes": ["what the team should know or check"]
}
```

- Every item is in exactly one sprint, or in `not_planned` with a reason.
- Write goals for a business reader: no IDs and no technical terms.
- Use `points` only for the issues whose points you change.
