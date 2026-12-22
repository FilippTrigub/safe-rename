# 04 · Prove the refusals

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 01, 03

## What to build

Rattle confirms that the planner never refuses without cause and never lets a bad request through.

This covers the checks that run before any ordering: the folder list, the classification of a single request, and the choice of a free temporary name. Start only when the owner has approved issue 01.

## Acceptance criteria

- [x] Rattle proves that every refusal the checks return is true, with positions that are in range
- [x] Rattle proves that classifying a request returns a problem exactly when the request has one
- [x] Rattle proves that the refusal concerns the first bad request in the order given
- [x] Rattle proves that the chosen temporary name is valid, is not in the folder and is nobody's target, and that refusing over it means none of the candidates was free
- [x] The proved parts always finish and never panic
- [x] No axioms are used, and the contract from issue 01 is unchanged, or the owner has approved the difference

## Comments

### 2026-12-22: The checks are proved

Rattle proves every goal of the functions that check a batch, and four parts of `plan`: its `justified` and `no_reason_to_refuse`, and the two `requires` of `order`. The contract of `plan`, `specs/Lib.antt`, `model.rt`, `order.rt` and every function body are unchanged. No axioms are used.

**Where each criterion is stated** (all in `src/planner.rt`)

| Criterion | Clause |
|---|---|
| Every refusal is true, with positions in range | `justified` of `folder_problem`, `first_problem`, `classify` and `plan`; `none_free` of `free_candidate` |
| A problem exactly when the request has one | `justified`, `this_request` and `complete` of `classify` |
| The first bad request | `first` of `first_problem` |
| The temporary name | `free`, `first` and `none_free` of `free_candidate` |
| Always finish, never panic | `#[total]` on all twelve functions |

A trial copy with just these twelve functions got Rattle's full verdict, with exit code 0. The whole program can't get one before 06.

**What is still open:** 30 goals, in `order-walk`, `order-emit_backwards`, `planner-order`, `planner-mark`, and the five clauses of `plan` about its steps. `checks/refusals.sh` holds that list. It fails on any other open goal, on an axiom, on any other error, and on a line of the list that is no longer needed. It also plants five bugs in copies, and Rattle rejects each. 05 and 06 take lines off the list.

**Not stated in a contract:** that folder problems come before request problems, and those before the temporary name. Only the body of `plan` shows that. The contract from issue 01 leaves it out on purpose.

**For 05 and 06**

- Clauses can't use definitions from a new file. Rattle wants a `pub mod` line in `specs/Lib.antt`, and refuses imports from `proofs/`. So the five problems of a request are written out in the clauses. Loop invariants can import from `proofs/`, and `NoProblem` in `proofs/Requests.antt` is the same text under a name.
- In a clause, a variant's fields must have their own names: `types.SourceTwice at other`, not `at j`.
- Invariants go in `proofs/Invariants.antt`, answers to single goals in any public module of `proofs/`. Those of `plan` are in `proofs/Plan.antt`.
- The default tactic in `proofs/Lib.antt` has a few of our lemmas. With them it closes all of the search loops. Add a lemma there before writing an answer.
- `a[i]` on a `Vec` goes through `known.deref`, whose result only equals the name. Bridge it with `let name : known.deref.result.now ≡ .. = grind_qf` and `subst`.
- `let (a, b) = (x, y)` needs a type. Use two `let`s.
- Hand-written answers cite steps by name. If the code changes, they fail with a type error and not with an open goal.
- `blockers` and `emit` have no open goals, but no `ensures` either.
- `mark` needs only the invariant that the length stays the same.
- For valid names in steps, 06 can use `complete` of `first_problem` with `InvalidRequest`, and `free` of `free_candidate`.
- A proved run peaks at about 2 GB. Run one at a time, with `RATTLE_MEMORY=4g`.
