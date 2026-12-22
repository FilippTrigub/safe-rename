# 07 · Planted bugs make the proof fail

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 06

## What to build

The owner can see that the contract has teeth: breaking the planner on purpose makes Rattle refuse it.

One command plants each bug in a copy of the program, never in the working files, and confirms that the proof fails. It runs on demand, not on every build. This completes phase 1.

## Acceptance criteria

- [x] Each of these is refused: skipping the temporary name in a cycle, always refusing, emitting a chain in the wrong order, a walk that ignores requests that are already done, leaving the temporary name behind, and giving a false reason
- [x] The script checks that each failure is an unproved goal and not a syntax or build error
- [x] The script confirms that the unbroken copy proves
- [x] The script reports each bug as caught or missed, and exits with an error if one is missed
- [x] The working files are the same before and after a run

## Comments

### 2026-12-22: One planted bug replaced

The list had "treating a walk that re-enters the middle of its path as a cycle". Issue 02 showed that this cannot happen: it needs two requests with the same target, which the planner refuses first. A planner with that bug keeps every promise, so a failing proof would say nothing about the contract. "A walk that ignores requests that are already done" gives wrong plans, and replaces it. The owner left this decision to the agent.

### 2026-12-22: Every bug is caught

`renamer/checks/planted_bugs.py` plants 16 bugs, one at a time, and Rattle refuses each: the six of this issue, and the ten others that `proofs.sh` had. `proofs.sh` now gives only the plain verdict. The specification, the contracts, the code and the proofs are unchanged. The script takes about 100 seconds, because Rattle runs one at a time.

**What "caught" means.** The copy builds and runs, and both of these hold:

1. A goal of the changed function stays open, and nothing else fails. Answers in `proofs/` that no longer fit are left out of the copy first, until Rattle reports only goals that it can't close.
2. The copy gives a wrong answer to one of the examples.

An open goal alone proves little, because leaving out an answer opens its goal in the unbroken program too. The wrong answer settles it: it shows that a contract is false. All goals together would prove the contract, and Rattle closed all but the open ones. So one of those can't be proved by any answer.

| Bug | Goal that stays open | Wrong answer |
|---|---|---|
| `emit` skips the temporary name | `order-emit` `returns-then-clause-cycle` | A swap overwrites a file |
| `plan` always refuses | `planner-plan` `returns-clause-justified` | `NoFreeTemporary`, though `t` is free |
| `emit_backwards` emits in the wrong order | `order-emit_backwards` `loop-left-preserved` | A chain overwrites a file |
| `walk` ignores done requests | `order-walk` `follow-preserved`, `follow-smaller` | A step's source is missing |
| `emit` leaves the temporary name behind | `order-emit` `returns-clause-cycle` | A swap leaves a file under `t` |
| `classify` gives a false reason | `planner-classify` `returns-then-is_none-2-clause-justified` | `SourceMissing` for a file that exists |

All six break a promise. The script prints the same for the others.

**One of the older bugs breaks no promise.** If `walk` reports a chain as a cycle, the first file only takes a detour through the temporary name, and every plan stays good. The script keeps it apart. For it, "caught" means that a goal is open which Rattle closes in the unbroken program with the same answers left out.

**One breaks only the order rule.** If `classify` swaps the positions of `TargetTwice`, the reason is still true, but the refusal is no longer about the first bad request. `GOAL.md` promises that. The contract of `plan` does not state it, but that of `first_problem` does.

**Missed bugs.** Two harmless changes, two swapped statements and a renamed variable, must be missed in every run. In a trial, they stood in the list of bugs: the script reported both as missed and exited with 1. The renamed variable breaks two answers and leaves two goals open, so without the second part it would have counted as caught.

**Interruption.** After SIGINT, SIGTERM and SIGHUP the copies were gone, and the working files unchanged.

**For 08**

- `true_reasons` and `problems_of` in `planted_bugs.py` judge a refusal in Python, which `check_plan.py` does not do.
- If the code of the planner changes, the script says which text it no longer finds.
