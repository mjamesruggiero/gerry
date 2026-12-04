# ADR 0006 — Judge the negative, not the print

- **Status:** accepted
- **Date:** 2026-12-03
- **Credit:** domain insight from the photographer, not from analysis

## Context

Rubrics v1–v4 all asked a variant of *"would a competent professional include
this frame in a client delivery?"* and listed **exposure** among the criteria:

> *Exposure — detail retained where it matters?*

The pipeline is shown **straight RAW→JPEG conversions**: no exposure
correction, no white balance, no contrast curve, no crop. The photographer
edits whatever survives the cull.

So the rubric was grading a finished print while looking at a negative.

The consequence is a systematic bias: a frame that is dark, flat, or has
shadow falling across the face gets marked down — when the photographer would
lift it in thirty seconds and deliver it happily. Meanwhile the criterion that
actually decides a portrait — **are the eyes sharp, and is there a catchlight
in them?** — appeared only obliquely, and catchlights not at all.

This was raised by the photographer, not discovered by analysis. Worth noting:
five ADRs of measurement had not surfaced it, because the metrics could show
*that* the model disagreed, never *that the question was wrong*.

## Decision

Reframe the rubric around **recoverable vs unrecoverable defects**.

> Is there anything wrong with this frame that **editing cannot fix**?

**Recoverable — must NOT lower the score:**
underexposure, shadow on the face, flat or wrong colour, low contrast, high-ISO
noise, loose framing, tilted horizon, dust, vignetting.

**Unrecoverable — must lower the score:**
1. focus missed on **the eyes** specifically
2. **no catchlight** in the eyes (new; cannot be convincingly added later)
3. eyes closed or mid-blink
4. unusable expression
5. motion blur where sharpness was intended
6. subject obscured or unreadable
7. irrecoverably clipped highlights **on the subject**
8. caught between moments

The rubric states it plainly: *"A dark frame with sharp eyes is a good frame."*

## Measurement

Same 349-frame golden set, same model (`claude-sonnet-5`):

| metric | cull_v4 | cull_v5 | change |
|---|---|---|---|
| **AUC** | 0.671 | **0.720** | **+0.049** |
| keep/reject separation | 8.4 pts | 9.2 pts | +0.8 |
| precision @ t=79 | 0.737 | **0.760** | +0.023 |
| recall @ t=79 | 0.101 | **0.138** | +37% |

For comparison, v1→v2→v3 moved AUC by roughly 0.01 in total. This change moved
it five times as far.

### An instructive wrinkle

Per-shoot AUC mostly went *down* slightly, while overall AUC rose sharply:

| shoot | v4 | v5 |
|---|---|---|
| dunstan headshots | 0.632 | **0.685** |
| back roads bash | 0.811 | 0.815 |
| ride for a reason | 0.793 | 0.722 |
| bmx | 0.821 | 0.782 |
| les misérables | 0.627 | 0.611 |
| linkedin headshots | 0.442 | 0.403 |

The gain is **cross-shoot calibration**, not within-shoot ranking. Previously
the exposure penalty fired according to each shoot's ambient lighting, so a
score of 72 meant different things in a dim theatre and a bright studio.
Removing it made scores comparable across shoots, which is what a single
global threshold needs in order to work at all.

That also predicts where per-shoot thresholds would still help — and
`linkedin_headshots` remains below chance (0.403) under both rubrics, which no
amount of rubric wording has touched.

## Consequences

- `prompt_version` → `cull_v5`; baseline re-measured; threshold stays at 79
  (precision 0.760, recall 0.138, 25 keeps of 349).
- **The pipeline's input assumption is now explicit.** If it is ever fed
  *edited* JPEGs, this rubric is wrong in the other direction — it would
  forgive exposure problems that are, by then, deliberate choices. Worth a
  guard if an "already edited" path is added.
- Reinforces ADR 0003's split: the model judges technical recoverability;
  the human judges taste.

## Lesson

Five ADRs of measurement found a refuted hypothesis, a sampling bug, a flat
prompt frontier, a threshold-scale shift, and a model retirement. None of them
found this. **Metrics tell you the model disagrees with you; they don't tell
you that you asked it the wrong question.** That needed someone who knows what
culling actually is.
