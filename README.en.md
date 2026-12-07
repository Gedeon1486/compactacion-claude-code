# Compacting on time: how much a checkpointed compaction workflow saved in Claude Code

*And why the app's new auto-compaction selector ended up in the same range as our data.*

**Eduin Carrillo Navarro** · analysis and writing assisted by Claude Code (Opus 5.5) · December 7, 2026

[Leer en español](README.md)

---

## Summary

I use Claude Code every day for engineering work that demands rigor and numerical precision. The sessions are long, 100 to 350 calls, and the context grows to hundreds of thousands of tokens. Every call **re-reads that whole context from the cache**, so the cost is driven not by what gets written but by what gets carried along.

On November 11, 2026, I adopted a workflow to compact **earlier**, and under control. It has three parts: a *hook* that warns when the context passes 250 K tokens, a command that saves a verifiable *checkpoint* of the work state before compacting, and another *hook* that, after `/compact`, injects back what must not be lost.

Measured on Claude Code's local logs (134 sessions, Oct 9 – Dec 7, 2026):

| | Before the workflow<br>(Oct 9 – Nov 10) | With the workflow<br>(Nov 11 – Dec 7) | Change |
|---|---:|---:|---:|
| Long sessions (≥ 60 calls) | 33 | 20 | |
| Mean context re-read per call | **414 K** | **271 K** | **−35%** |
| Peak context (median across sessions) | 573 K | 344 K | −40% |
| Weight per call (USD at API rates) | 0.135 | 0.101 | −25% |
| Mean size at compaction | 805 K (almost all automatic, at ≈ 967 K) | 369 K (manual) | |

The **14 manual compactions** done with the workflow avoided re-reading **≈ 347 million cached tokens**: ≈ USD 64 at API rates, or ≈ USD 59 net of what compacting costs. Without them, cache reads for the period would have been **31% higher**.

Then, on December 7, a new auto-compaction selector appeared in the desktop app. Its recommended setting (400 K, which auto-compacts at ≈ 367 K) falls right in the range where our workflow had been compacting. Below I discuss what can and cannot be concluded from that coincidence.

![Context size at each compaction](figuras/compactaciones_en.png)

---

## 1. The problem: cache is cheap per token, but it is re-read on every call

In a Claude Code session, every call to the model sends the whole conversation again. Thanks to the cache, that context is billed at a fraction of the input price (for Opus, USD 0.20 per million instead of USD 4), but **it is billed on every call**. If a task takes 120 calls with a mean context of 400 K, 48 million tokens get re-read.

The first measurement (Nov 10, 2026) was clear:

- By volume, **≈ 98% of tokens were cache reads**.
- Weighted with the official prices, cache reads were **≈ 55% of usage**; cache writes, ≈ 26%; output, ≈ 19%.
- Two Opus sessions, with a mean context of ≈ 440 K and calls of up to ≈ 970 K, took most of the weekly quota in two days.

Auto-compaction at the time fired at **97% of a 1 M window (≈ 967 K)**. In other words, it saved nothing: it arrived when almost all of the carrying cost had already been paid. The figure shows it: before Nov 11, the red dots sit against the ceiling.

### Why "just compact more often" was not enough

In engineering work, accuracy comes first. A technical conclusion depends on specific values and on their exact source. An automatic summary can degrade them **without warning**. That is why I ruled out blindly lowering the threshold: compaction had to come with a way to **lose nothing important, and to know whether anything was lost**.

## 2. The checkpointed compaction workflow

It is implemented as a custom Claude Code *skill*: Python scripts plus two *hooks* in `~/.claude/settings.json`.

1. **Warning** (`aviso_contexto.py`, `UserPromptSubmit` and `PostToolUse` hooks). It reads the session's real usage from the transcript. Past **250 K**, and then every +50 K, it shows the size, a table of the estimated savings from compacting now (depending on how many calls remain: 10, 25, 50 or 100) and the current phase of the work. Claude estimates how much is left and asks: "Compact?"
2. **Decision rule** (agreed on using data from 20 work sessions). With **≥ 25 calls** left, compact. Between 10 and 25, only if the weekly quota is tight. **Fewer than 10, don't**, because compacting costs as much as 3–5 calls. Compacting remains the user's decision: if I say no, Claude respects it and only leaves a one-line size note at each warning.
3. **Checkpoint** (`compactar-ok`). Before compacting, it checks that the state files (notes, results and `puntos_criticos.md`, the critical-points file) are up to date, free of template text and sourced. It requires non-empty "Exact next step" and "Starting data" sections and copies everything to `checkpoints\compactar_<date>\` with SHA-256 hashes. **Only then** does it print the `/compact` command to paste, with instructions on what to keep and a "TO RE-READ" list.
4. **Re-injection** (`post_compact.py`, `SessionStart` hook with the `compact` matcher). After compacting, it verifies the checkpoint and injects `puntos_criticos.md` into the new conversation.
5. **Resume** (`reanudar`). The first step after compacting: it compares the files against the checkpoint and answers INTACT or MISSING, with an option to restore.
6. **Provenance rule.** The summary is never a source. Any value headed for a calculation or a conclusion that is not in the files is re-read from the original document. The final check flags as MISSING any result produced after the first compaction that has no source.

The underlying idea: **the work state lives in files, not in the chat**. That way compacting stops being a risk and becomes a cheap, verifiable operation.

## 3. Measurement method

- **Data.** Claude Code's local transcripts (`~/.claude/projects/*/*.jsonl`, plus those of their subagents): each call's `usage` and the `compact_boundary` events, which record the trigger (`auto` or `manual`) and the token count before and after. Only work done on this PC is counted.
- **Savings from one compaction.** (context before − context after) × the number of following calls, up to the next compaction or the end of the session. The count **stops** at the call where the uncompacted session would have hit the ≈ 967 K auto-compaction anyway. This is a conservative counterfactual: it ignores the fact that an uncompacted session would also have written more cache.
- **Cost.** API prices per million tokens: Opus 4 / 20 / 0.20 and Sonnet 2 / 10 / 0.10 for input / output / cache read, with cache write = 1.25 × input. A subscription does not charge per token, but the weekly quota behaves in proportion to this weight; I calibrated it against the percentage the plan shows, with ≈ 3% scatter.
- **Periods.** *Before*: Oct 9 (when I adopted "one session per task") to Nov 10. *After*: Nov 11 to Dec 7. Sessions with 60 or more calls.
- Everything is reproducible with `python scripts/analizar.py`; the results are in `datos/`.

## 4. Results

### 4.1 Compactions

| Period | Trigger | Count | Mean context at compaction | Cached tokens avoided | USD (API) |
|---|---|---:|---:|---:|---:|
| Before | automatic | 33 | 805 K | 124 M* | 22.9* |
| Before | manual | 5 | 789 K | 2 M | 0.2 |
| After | automatic | 3 | 332 K | 39 M | 7.8 |
| **After** | **manual (workflow)** | **14** | **369 K** | **347 M** | **64.3** |

\* Nearly all of it comes from a few auto-compactions below the ceiling (Sonnet sessions with a 200 K window, or model switches within a session). Those that fired at ≈ 967 K save **zero** by construction: they arrive when there is nothing left to save.

Each workflow compaction costs on the order of USD 0.3–0.4: re-reading the context once more, writing the summary and repopulating the cache. The 14 add up to ≈ USD 5, so the net saving is **≈ USD 59**. With my November calibration (1% of the weekly quota ≈ USD 3.9), that is **≈ 15 points of weekly quota** recovered in almost four weeks.

### 4.2 Long sessions, before and after

![Mean context per call](figuras/contexto_medio_en.png)

| | Before | After |
|---|---:|---:|
| Sessions / calls | 33 / 7,541 | 20 / 2,911 |
| Mean context per call | 414 K | 271 K |
| Peak context (median) | 573 K | 344 K |
| Cache reads | 3,069 M | 775 M |
| Weight per call (USD, API) | 0.135 | 0.101 |
| Sessions with at least one compaction | 10 of 33 | 9 of 20 |

### 4.3 A full case

The first complete real cycle was a design job (Opus, November 11 and 12). Over two days there were **four checkpointed compactions**: 621 K → 25 K, 422 K → 27 K, 408 K → 25 K and 575 K → 29 K. In all four, the *hook* re-injected the state and `reanudar` answered **INTACT**. The saving was ≈ 100 M cached tokens, about **50% of those days' cache reads**. The compaction that mattered most was the one done right **before** reading a 22 MB HTML file, with the context at 612 K.

## 5. What these numbers do not prove

- **This is not a controlled experiment.** Other things changed between the two periods: shorter sessions, more discipline about "one session per task" and a different model mix. The drop in mean context (−35%) is the combined effect. The figure directly attributable to compaction is the counterfactual one (347 M tokens, −31% of cache reads), which does not depend on that comparison.
- **Simple counterfactual.** It assumes that, without compacting, every following call would have carried the same context difference, up to the old auto-compaction ceiling.
- **One PC, one user.** Usage from the phone or the web does not appear in these logs.
- **Accuracy was not measured in tokens.** It was controlled through the checkpoint and `reanudar`: in the documented case (section 4.3), all four resumes came back INTACT. I did not keep a systematic count of the others.

## 6. The app changed: the auto-compaction selector

On December 7, 2026, during a work session, the **Context** panel of the Claude desktop app showed a setting that did not exist when I designed the workflow:

- **An auto-compaction selector** (in the Spanish interface, «Compactar automáticamente»), with the options **Automatic (400 k, "Recommended")**, 1 M, 500 k, 400 k and 300 k. It came set to Automatic.
- With Automatic, the window was shown as "290.4 k / 400 k", with a 33 K auto-compaction buffer: **auto-compaction fires at ≈ 367 K**, not at ≈ 967 K.
- The setting is stored per model in `~/.claude/settings.json`, for example `"modelSettings": { "claude-opus-5-5": { "autoCompactWindow": 1000000 } }`.

The logs show earlier signs. Starting November 17 there were **three Opus auto-compactions well below the old ceiling** (328 K, 419 K and 250 K), in Claude Code versions 2.1.321 to 2.1.335. Before Nov 11, Opus auto-compactions always fired at ≈ 967 K. Everything suggests the threshold was moving down before the selector appeared in the interface.

### Coincidence or signal?

Our workflow, designed from data rather than intuition, ended up compacting in a range of **250–620 K, with a mean of 369 K**. The app's new recommended setting auto-compacts at **≈ 367 K**. That is hard to miss.

The honest way to put it: **I have no way of knowing whether this workflow influenced Anthropic's decision**, and I do not claim that it did. What the data do suggest is that **cache economics are the same for everyone**. With 1 M windows, letting the context grow to 97% is expensive, and the point where compacting starts to pay off lies between 250 K and 450 K in real work sessions. That the app arrived at the same place independently validates the reasoning, wherever the decision came from. If Anthropic uses aggregated user telemetry, every user who compacts early and keeps working well adds evidence in that direction. This workflow is one more case, documented and measured.

A note on transparency: that same day, before seeing the screenshot, Claude assured me that auto-compaction had not changed. It was wrong. The data in this article come from the logs, not from what the model believed.

### What the app's auto-compaction still doesn't do

Automatic compaction saves tokens, but **it skips the checkpoint**. It does not check that the state is in files, keeps no hashed copy and does not tell the next session what to re-read. In work where a badly summarized number can end up in a technical deliverable, that matters. My setup is:

- **Selector at 1 M** for Opus. Compaction stays in my hands, with a checkpoint.
- **Warning at 250 K** and the 25-call rule.
- For anyone who prefers to leave it on Automatic: the 250 K warning is **the last chance to compact with a checkpoint** before the app does it on its own, at about 367 K.

## 7. Conclusions

1. **It did save.** Compacting on time, with a checkpoint, avoided re-reading ≈ 347 M cached tokens in four weeks (−31% against the counterfactual; ≈ USD 59 net; ≈ 15 points of weekly quota), and the mean context per call fell by 35%.
2. **What matters is not compacting more, but compacting while there is still work ahead.** A compaction at 250–450 K with 25 or more calls ahead pays off. One at 967 K, or with fewer than 10 calls ahead, does not.
3. **Accuracy is protected by files, not by summaries.** The checkpoint and the verified resume make compaction auditable.
4. **The app arrived at the same range.** The new recommended setting (≈ 367 K) matches what these data pointed to. I do not claim causation, but I do claim the criterion was right.

## Reproduce

```powershell
python scripts/analizar.py --flujo 2026-11-11 --desde 2026-10-09
```

It reads `~/.claude/projects` on the PC where it runs and regenerates `datos/compactaciones.csv`, `datos/periodos.csv` and the figures, in Spanish and in English (`_en` suffix). `--solo-figuras` redraws the figures from the CSVs without re-reading the logs. The CSVs in this repository contain no conversation text, only dates, models and token counts.

---

*License: CC BY 4.0 for the text and figures; MIT for the script.*
