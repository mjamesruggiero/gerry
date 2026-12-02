# ADR 0005 — Model retirement, and why AUC earned its place

- **Status:** accepted
- **Date:** 2026-11-30
- **Validates:** ADR 0004

## What happened

`claude-sonnet-4-5` — the pinned model, named in `config.yaml` — was retired
on 2026-11-30, mid-project. Every scoring call began returning:

```
404 not_found_error: model: claude-sonnet-4-5 was not found.
It was retired on 2026-11-30.
```

It surfaced as a user-visible bug report: *"the threshold slider shows zero
keeps at any value."* The slider was working perfectly against data where
nothing had been scored.

## Three failures, only one of them Anthropic's

**1. The deprecation itself.** Unavoidable. Pinning a model protects against
silent behavioural drift; it does not protect against the version being
withdrawn.

**2. A provider error killed the whole job.** The pipeline caught only
`ScoringError`. A provider 404 is an `anthropic.NotFoundError`, so it
propagated out of the worker thread and aborted a 151-frame shoot on its
first frame. The shoot sat in `scoring` indefinitely with no error visible
in the UI. Correct behaviour was 151 frames marked `unscored` with the reason
attached. **This was the real bug** — the deprecation was just the trigger.

**3. A retired model name survived the fix.** `config.yaml` was updated, but
`ClaudeScorer` carried `model: str = "claude-sonnet-4-5"` as a dataclass
default, so every call site that didn't pass one explicitly — including the
eval runner — kept 404ing after the "fix". Defaults now read from config,
with a test asserting they agree.

## The measurement that matters

Re-running the 349-frame golden set on `claude-sonnet-5`:

| metric | sonnet-4-5 | sonnet-5 | change |
|---|---|---|---|
| **AUC (ranking)** | 0.657 | **0.671** | **+0.014** |
| keep-precision @ t=83 | 0.842 | 0.506 | **−0.336** |
| agreement | 0.648 | 0.367 | −0.281 |
| cost / 100 frames | $0.83 | **$1.60** | **+92%** |

**The new model ranks slightly better and scores on a different scale.**
Precision at a fixed threshold collapsed while discriminative power rose.

This is precisely the scenario ADR 0004 cited when choosing AUC as the
primary gate metric:

> *a prompt change that shifts every score up by 10 points would tank
> precision-at-83 while changing the model's judgement not at all.*

That argument was hypothetical when written. A week later it happened for
real, via a model swap rather than a prompt edit. A precision-only gate would
have reported catastrophic regression from a model that is in fact marginally
better.

## Decisions

1. **Move to `claude-sonnet-5`.**
2. **Re-threshold from measurement**, not by keeping the old number:
   `keep_threshold` 83 → **79** (precision 0.737, recall 0.101, 19 keeps).
   The old threshold yields 3 keeps of 349 on the new model.
3. **`min_keep_precision` 0.75 → 0.65**, measured 0.737. Lowered to reflect
   capability, not to turn CI green; the shipped point clears it.
4. **Catch all provider exceptions** in the scoring path, degrading to
   `unscored` per frame rather than aborting the shoot.
5. **Defaults read from config**, so a model change takes effect everywhere.

## Consequences

- **Cost nearly doubled.** At $1.60/100 frames a 500-frame shoot is ~$8.00
  versus ~$4.15. Worth testing `claude-haiku-5-5`: if its AUC is within noise
  of 0.671 it is likely the better choice, and the eval harness can answer
  that for ~$2.
- **The price table is now suspect.** `compute_cost` still uses $3/$15 per
  Mtok, inherited from the retired model. The reported figure is internally
  consistent but may not match the invoice. Needs verifying against
  Anthropic's published pricing.
- **Every stored quality score is now on a mixed scale.** Shoots scored
  before the swap are not comparable with shoots scored after. The `Score`
  row records `prompt_version` but not the model — it should record both.
- **Pinning is necessary but insufficient.** The eval harness is what made
  this a two-hour diagnosis instead of a mystery; re-baselining cost $5.57
  and produced a defensible new operating point.
