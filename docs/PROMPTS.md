# docaudit prompt examples

日本語版: [PROMPTS.ja.md](PROMPTS.ja.md)

Copy-paste prompts for running docaudit inside Claude Code. Each one names the outcome you should expect, so you can tell a normal result from a problem. The skill is `/docaudit:audit`; its options are `--full`, `--accept-baseline` (only together with `--full`), `--profile focused|standard|extended`, `--backend agy|codex|claude`, `--fast` (only together with `--backend codex`), and `--no-precheck` (skip only the initial built-in checks). The audit is report-only. Before an audit, `/docaudit:preflight` runs the built-in checks, shows the findings, and uses the conversation model to propose document fixes. It also lets you select locations listed in `ignoredNotTolerated` to tolerate. When Git ignores only a location's contents and not the location itself, preflight pairs the location with a rule in the root `.gitignore`. It applies only approved edits and reruns the checks. Add `--deep` to also review the impacted documents against the audit verifier's criteria before approving fixes.

The skill also accepts a positional profile: `/docaudit:audit standard` is equivalent to `/docaudit:audit --profile standard`; `focused` and `extended` work the same way. If both forms are given, their values must match or parsing exits with status 2. With neither form, the profile is selected automatically.

Engine commands below use the skills-dir path `~/.claude/skills/docaudit/skills/audit/engine`; with a marketplace install, substitute the engine path from the README's install section.

## 1. First audit of a repository

Use after the configuration exists (see [ADOPTION.md](ADOPTION.md), section 4).

```
Run /docaudit:audit --full in this repository. When it finishes, open the published report and list every document it marked as failing with its summary; then, for each of them, show the evidence strings of its judgement from the run's evidence ledger under .claude/state/docaudit/runs/<runId>/ (for runs verified through Claude Code agents they are also in requests/<seq>/judgements/). Do not edit any document.
```

Expected: `NEEDS_FIX` or `CONSISTENT`. On the first run of a corpus `NEEDS_FIX` is normal. The evidence ledger remains original, while history judgements are redacted. Starting with 2.2.0, `audit` can stop with status 3 and reason `backend-unavailable` before opening a run. See [CLI result and exit status](CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. If the backend becomes unavailable after the initial checks or is found unavailable inside a resumed run, the outcome is still `undecided backend-unavailable`. An `undecided` run that ends before verification starts publishes no report. For example, there is no report to open after `undecided backend-unavailable`. If the run stays `NEEDS_FIX` only because of document judgements, `/docaudit:audit --full --accept-baseline` writes the anchor from that run; fix any other blocking finding first.

## 2. Fix what the first audit found, then repeat

Use this prompt to follow up on a published audit report. To check documents and approve fixes before opening an audit, run `/docaudit:preflight --full`. Add `--deep` to check the documents against the audit verifier's criteria as well. After preflight, start the audit separately.

```
Open the last docaudit report at the `reportPath` printed in the audit's JSON result line (it follows `report.path` in this repository's configuration). For each failing document, show me the mismatch and the code it contradicts, then propose the smallest documentation edit that makes the document correct. Apply the edits I approve, and nothing else. Then run /docaudit:audit --full again.
```

Expected: `CONSISTENT` once every document passes and no blocking finding remains. If the built-in checks find a broken local link, `audit` exits with status 3 and reason `precheck-blocking` before opening a run. `/docaudit:audit` shows `checks` and asks whether to fix the link or continue with `--no-precheck`. The run ends at `NEEDS_FIX` if you continue with `--no-precheck` and the audit completes, or if a project check fails. The `CONSISTENT` run writes the profile's anchor, and later runs can be incremental.

## 3. Regular incremental audit after a change

```
I changed the files in the last commit. Run /docaudit:audit and tell me which documents were impacted, the verdict, and the report path.
```

Expected: `CONSISTENT` when the documents still match, `NEEDS_FIX` with the failing documents otherwise. Status 3 with `anchor-missing` means the audit was refused before opening a run. See [CLI result and exit status](CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. A missing anchor inside a run still gives `undecided anchor-missing`. In either case, run prompt 1 with `--full` (or `--full --accept-baseline`) first, specifying the same profile if that run selected one (positionally or with `--profile`). `undecided impact-limit` means the total of changed documents and documents added through `impact.map`, `impact.ssotSources`, `impact.heuristics`, and `changes.regressionRecheck` exceeds `impact.maxImpactedDocs`: run with `--full`, raise `impact.maxImpactedDocs`, or narrow the routes that add documents (`impact.map`, `impact.ssotSources`, `impact.heuristics`, and `changes.regressionRecheck`); changed documents themselves always count unless they were deleted.

## 4. Quick check with the focused profile

```
Run /docaudit:audit --profile focused --full and summarize only the document verification results. Skip the project checks for now.
```

Expected: the `focused` profile runs scope and document verification only. It keeps its own anchor, so its first run must also be `--full`.

## 5. Pre-release sweep with the extended profile

Requires the Codex CLI to pass the availability check and `enabledLayers` to list all seven layers.

```
Run /docaudit:audit --profile extended --full. Report the verdict, then list the adversarial and security findings by severity, and for each confirmed claim show the evidence file and line.
```

Expected: `CONSISTENT` or `NEEDS_FIX` with the confirmed claims marked as blocking. If `backend-failed` is the first incomplete result the gate finds, the run ends `undecided backend-failed`. This reason is recorded when a document verified through Codex or agy fails every attempt, or a Codex assessment in `L-ADVERSARIAL`, `L-SECURITY`, or `L-CLAIM` fails every attempt or cannot create a private temporary directory before its first attempt. A document verified through Claude Code agents that remains unresolved after the third request instead ends `undecided external-incomplete`. If the engine refuses with `capability-missing:<layer>`, it reports only the first missing layer by name, one at a time; add all layers required by the chosen profile to `enabledLayers` (`extended` requires all seven). Without an explicit profile (positional or `--profile`), the default `standard` layers are required before a run opens; if `L-PROJECT` is disabled, specify `--profile focused`. If the run ends `undecided codex-unavailable` or `undecided workflow-adapter-unavailable`, the Codex CLI did not pass the availability check, and `L-SECURITY`, `L-ADVERSARIAL`, and `L-CLAIM` run only on Codex (`workflow-adapter-unavailable` when the documents were verified through Claude Code agents, `codex-unavailable` when through agy).

## 6. Migrate a legacy configuration

```
This repository has a legacy .claude/doc-audit.json. Run the docaudit migrate subcommand with --dry-run (python3 -B ~/.claude/skills/docaudit/skills/audit/engine migrate --dry-run --repo-root .), show me the converted configuration, the counts, and the dropped keys, and stop. Do not write anything yet.
```

Then, after reviewing:

```
Run the same migrate command without --dry-run, show me the resulting .claude/docaudit.json, and then run /docaudit:audit --full.
```

Expected: the dry run writes nothing and exits 0 with `convertible` (the target is absent or byte-identical to the conversion) or `unchanged` (the same legacy inputs already completed a migration); exit 1 means `not-convertible` and the result's `reason` says why, including an existing target whose bytes differ. A full migration records the completion and writes `.claude/docaudit.json` only when it is absent (an existing byte-identical target is kept as is); with the same legacy inputs after a completed migration it reports `unchanged` and writes nothing, even while a run is open; otherwise it refuses while a run is open (`migration-run-open`), when an existing target's bytes differ from the conversion (`migration-target-exists`), or when the legacy inputs differ from a completed migration or change between preflight and the reread under the state mutex (`migration-input-changed`).

## 7. Understand an undecided or REFUSED result

```
The last /docaudit:audit ended with outcome <null|undecided|REFUSED> and reason <reason>. Explain what that reason means for the installed version of docaudit using docs/CONFIG-1.0.0.md from the plugin directory, tell me whether the anchor moved, and tell me what to run next. Do not change any file.
```

Expected: an explanation and a next step. Starting with 2.2.0, `audit` can stop with status 3 and reason `anchor-missing` or `worktree-too-large` before opening a run. See [CLI result and exit status](CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. The same reasons can still appear as `undecided` inside a run. For `precheck-blocking`, show `checks` and ask whether to fix the findings or continue with `--no-precheck`. For `report-unwritable`, explain how to restore access or select a writable location. If `ignoredNotTolerated` is present, show the list of Git-ignored locations outside `worktree.tolerateChangesIn` and say that `/docaudit:preflight` lets you select and configure locations to tolerate. Common cases: `anchor-missing` (run `--full` with the same profile if that run selected one (positionally or with `--profile`)), `worktree-modified` (read `worktreeDiff`; stop the writer and rerun, or, when the report gives `worktreeDiffIgnoredOnly` guidance, use `/docaudit:preflight` to select and configure an eligible location to tolerate or move the output outside the working tree), `worktree-too-large` (reduce the number of tree entries, including Git-ignored entries, or reduce the bytes in files whose contents are hashed if the size limit is the cause, then rerun), `config-drift` (the configuration changed during the run; run again), `run-awaiting-external` or `run-interrupted-resume-required` (an earlier run is still open; see prompt 8).

## 8. Resume or abandon a run left open

The skill does not recover a run left over from an earlier session, so do it explicitly.

```
docaudit refused to start because an earlier run is still open; its result line gave the reason <run-in-progress|run-awaiting-external|run-interrupted-resume-required>. Read .claude/state/docaudit/run-open.json and tell me the run ID. Decide by the reason, not by the state in that file: if the reason is run-in-progress, tell me to wait, because another process holds the run. If it is run-awaiting-external or run-interrupted-resume-required, resume it with: python3 -B ~/.claude/skills/docaudit/skills/audit/engine resume <runId> --repo-root . If the result says nextAction invoke-workflow, run the docaudit verification workflow for that request and resume again. If resuming returns `resume-in-progress`, wait for the other process and retry; for `run-not-found` or `run-closed`, stop and report that no run with that ID is open; if resuming keeps failing for another reason, including `history-corrupt`, do not repair history yourself; try the same command with --abandon once, then stop and report both results, whether abandon succeeds or fails.
```

Expected: the run reaches `closed`, and the next audit can start. A successful abandonment always displays `undecided abandoned` in the result line, even if an outcome was already recorded. In `history.jsonl`, when no outcome has been recorded, abandoning records the run as closed without a verdict (`undecided abandoned`). If an outcome was already recorded before interruption, that outcome is retained without adding an abandoned outcome. Abandonment does not move the anchor. If `history.jsonl` itself is corrupt, abandonment fails with `history-corrupt` (exit status 4), leaving the run open; repair history first. OS errors also cause exit status 4 (for example `PermissionError` or `OSError`); the result line has `runId: null` for these history failures, including `history-corrupt`. See the `history-corrupt` entry in [ADOPTION.md](ADOPTION.md), section 11, for repair guidance. A corrupt anchor file alone does not prevent abandonment.

## 9. Scheduled or non-interactive runs

Outside Claude Code the engine needs the Codex backend or a set-up agy (see [ADOPTION.md](ADOPTION.md), section 7). Name the backend so that the choice does not depend on what is installed: without `--backend` the engine takes the first usable of Codex and agy. From a shell or a scheduler:

```sh
python3 -B ~/.claude/skills/docaudit/skills/audit/engine audit --profile standard --backend codex --repo-root /path/to/repo
```

The engine's `audit` command also accepts the positional profile, for example `audit standard --backend codex --repo-root /path/to/repo`, with the same matching and automatic-selection rules as the skill.

For engine results, read the last line of the output as JSON and inspect `outcome`; `reportPath` appears only when a report was published (for example, `undecided backend-unavailable` has no report or `reportPath`). For status 0, use `outcome` to distinguish `CONSISTENT`, `NEEDS_FIX`, `undecided`, and `REFUSED`. Exit status 2 means command-line parsing rejected an unknown option, command or profile name, an ambiguous option abbreviation (such as `--f`), a missing option value, a missing required positional argument (such as the `resume` run ID), an extra argument, conflicting positional and `--profile` values, or a missing command (unless `--version` was given); it prints `usage:` to standard error instead of a JSON result line. Exit status 3 means the engine refused to open a run and `reason` says why, including `backend-invalid` for an invalid `--backend` value handled by the engine. A missing `fcntl.F_GETPATH` gives `io-unsupported-platform` with `runId: null`: status 3 for `audit` and `resume` without `--abandon`, but 4 for `migrate` that reaches writes (macOS simulation; Linux itself was not tested). With `--ask-backend`, no `--backend`, and at least two usable backends, `audit` returns the `choose-backend` question with status 0 after the initial checks pass. Starting with 2.2.0, `audit` can stop with status 3 before opening a run, with one of these reasons: `anchor-missing`, `backend-unavailable`, `history-corrupt`, `not-directory`, `not-regular`, `OSError`, `outside-repo`, `path-exhausted`, `PermissionError`, `precheck-blocking`, `report-unwritable`, `snapshot-too-large`, `symlink-component`, `too-large`, or `worktree-too-large`. See [CLI result and exit status](CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. Read `reason` for the refusal. There is no history entry or report for it. `impact-limit` does not make `audit` exit 3; [CLI result and exit status](CONFIG-1.0.0.md#cli-result-and-exit-status) gives its result.

To run the skill itself non-interactively, use Claude Code in print mode from the repository:

```sh
claude -p '/docaudit:audit --backend codex' --permission-mode acceptEdits --allowedTools 'Bash,Read,Grep,Glob,Write,Workflow,Skill,Agent'
```

Expected: the same outcomes as an interactive run. The session must be allowed to run the workflow and its agents, which is what the tool list above grants. Keep `--backend codex` (or name another backend) in print mode: nobody can answer the backend question there, and depending on how the question ends the skill takes either the engine's default order or the first choice, which is Codex when Codex is usable.

## 10. Preview the audit scope

```text
Run python3 -B ~/.claude/skills/docaudit/skills/audit/engine scope --repo-root . and show the JSON's changed and impacted documents and each document's provenance, including self and regression. Stop after the preview.
```

`scope` accepts `--full`, `--profile focused|standard|extended`, and `--repo-root` with the same defaults as `audit`, and uses the same configuration, anchor, history, and profile selection. For profiles, `scope` accepts only `--profile`, not a positional argument. It prints one JSON object in the `scope.json` structure. It opens no run, takes no lease or mutex, creates or changes no repository, state, or report files or directories, invokes no model or external backend CLI, and performs no worktree integrity check. Exit status 0 means the preview was calculated; 3 means refusal with the pre-run refusal JSON and `reason`. No run records or report are created.
