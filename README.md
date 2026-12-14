# docaudit

docaudit audits a repository's Markdown documentation against the code and configuration it describes, and tells you which documents no longer match. Run a report-only audit with `/docaudit:audit` or the Python engine. The Claude Code plugin also offers `/docaudit:preflight` for approved document fixes and worktree tolerance changes before an audit, and `/docaudit:update` for managing plugin versions.

New to docaudit? Read [docs/ADOPTION.md](docs/ADOPTION.md) (日本語: [docs/ADOPTION.ja.md](docs/ADOPTION.ja.md)) for the full adoption guide, and [docs/PROMPTS.md](docs/PROMPTS.md) (日本語: [docs/PROMPTS.ja.md](docs/PROMPTS.ja.md)) for copy-paste prompts.

A run ends in one outcome: the verdicts `CONSISTENT` or `NEEDS_FIX`, or, when it cannot reach one, `undecided` or `REFUSED`. See [docs/ADOPTION.md](docs/ADOPTION.md) for what each outcome means and how to act on it. A run that ends `CONSISTENT` or `NEEDS_FIX` publishes a Markdown report into your repository, with the evidence kept in the run's records. In a run that ends `CONSISTENT` or `NEEDS_FIX`, every impacted document has a judgement; when none are impacted, there are no document judgements. Runs are change-driven: after a full audit writes an anchor for the profile, later runs judge impacted documents and, when `changes.regressionRecheck` is enabled, documents whose latest judgement for the profile was `FAIL` (where enabled, built-in `L-PROJECT` checks inspect corpus documents without limiting themselves to the impacted set). A `CONSISTENT` run writes an anchor for its profile; a `NEEDS_FIX` run also does so when accepted with `--full --accept-baseline` and all blocking findings are L-DOC judgements. An incremental audit can stop with status 3 and reason `anchor-missing` before opening a run. See [CLI result and exit status](docs/CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. If the missing anchor is detected inside a run, the result is still `undecided anchor-missing`.

## Requirements

- macOS for the write guard used by `audit`, `resume` without `--abandon`, and `migrate` when it writes the converted configuration: it requires `fcntl.F_GETPATH`; without it, these paths stop with `io-unsupported-platform` (status 3 for `audit` and `resume`, 4 for `migrate` that reaches writes, all with `runId: null`). Linux is expected to stop for this reason on these paths; `scope`, `precheck`, `migrate --dry-run`, and `resume --abandon` do not use the write guard and do not stop for this reason (simulated on macOS by removing `fcntl.F_GETPATH`; not run on a Linux machine). With `--ask-backend`, no `--backend`, and at least two usable backends, `audit` returns the `choose-backend` question with status 0 after the initial checks pass. `update` has its own staging, verification, and replacement checks.
- git. Claude Code is needed to run the plugin's three skills or to verify documents through Claude Code agents. Outside Claude Code, an audit uses the Codex CLI or the agy CLI (see below).
- Python 3.12 or newer. The engine uses only the standard library.
- Optional for manual document searches: mdrg (repository coming soon). It searches Markdown without building an index. The audit engine uses targeted text searches and Read and does not invoke mdrg.
- Optional: the Codex CLI. When the engine's availability check passes (`codex` on `PATH`, a working `codex --version` and `codex exec --help`, and an `auth.json` in the Codex home that is a readable regular file, not a symlink or other non-regular file) it can send document verification to Codex, which runs the model `gpt-6.1-sol` at reasoning effort `medium`. If the account cannot use that model and documents are impacted, model calls fail without document judgements and the run ends `undecided backend-failed`; when no documents are impacted, no model call is made.
- Optional: the agy CLI. It is used only with a dedicated, signed-in home directory named by `AGY_HOME` and a tool-guard hook file that [docs/ADOPTION.md](docs/ADOPTION.md) (section 7) gives verbatim. That section also lists every condition under which agy is not used.
- Backends: document verification runs on Codex, agy, or Claude Code agents (only inside Claude Code). When `/docaudit:audit` starts an audit and two or more are usable it asks which to use. Without a choice (a plain command, or a question that cannot be asked) the engine takes the first usable one in the order Codex, agy, Claude Code agents, so an environment with agy but without Codex uses agy where it used Claude Code agents before; `--backend claude` keeps Claude Code agents. `--backend agy|codex|claude` sets the choice explicitly.
- Node.js is needed only to run the repository's own test suite.

## Install

Before upgrading to 2.0.0, use the earlier engine to finish every open run (a `.claude/state/docaudit/run-open.json` with `state` other than `closed`) or close it with `resume <runId> --abandon`. The worktree snapshot now records Git-ignored regular files differently and includes the top-level `.mdq/`. Resuming an older run after upgrading can give `REFUSED worktree-modified`. Codex and agy runs with an empty `worktree.tolerateChangesIn` save no `tree.before.json`, so `worktreeDiff` can be empty. A Claude Workflow run opened in 1.x and resumed in 2.0.0 can end `REFUSED request-drift` or `undecided external-incomplete` without advancing its anchor. The default verifier models are the same as in 1.9.0. Review any leftover `.mdq/` files before starting a new audit. To allow writes there during an audit, add `.mdq/` to Git's ignore rules and set `worktree.tolerateChangesIn: [".mdq/"]` if the directory meets the [configuration rules](docs/CONFIG-1.0.0.md#worktree-changes-made-by-other-tools).

The plugin is installed as a "skills-dir" plugin: the tracked files of the release tag are placed under `~/.claude/skills/docaudit/`. If that directory already exists it is moved aside first, to `~/.claude/docaudit.before-2.4.2`, so that no files from another version remain. The backup must not stay under `~/.claude/skills/`: Claude Code loads every directory there as a plugin, and the backup carries the same plugin name, so it would be loaded instead of the new install. For the same reason the chain starts by checking that no `docaudit.*` entry exists under `~/.claude/skills/` (for example a backup made by the install procedure of an earlier release) and stops, before creating or changing anything, if one does or if that check cannot be completed; move every such entry out of `~/.claude/skills/` and run the chain again.

```sh
( unset -v SRC TAR || exit 1; { [ ! -e ~/.claude/skills ] || [ "$(find ~/.claude/skills/ -maxdepth 1 -name 'docaudit.*' -print -quit && echo ok)" = ok ]; } \
  && SRC=$(mktemp -d) && TAR=$(mktemp) \
  && git clone https://github.com/akira993/docaudit "$SRC" \
  && { [ ! -e ~/.claude/skills/docaudit ] \
       || { [ ! -e ~/.claude/docaudit.before-2.4.2 ] && mv ~/.claude/skills/docaudit ~/.claude/docaudit.before-2.4.2; }; } \
  && [ ! -e ~/.claude/skills/docaudit ] \
  && git -C "$SRC" archive --format=tar -o "$TAR" v2.4.2 \
  && mkdir -p ~/.claude/skills/docaudit \
  && tar -x -f "$TAR" -C ~/.claude/skills/docaudit \
  && python3 -B ~/.claude/skills/docaudit/skills/audit/engine --version
set -- "$?"; [ -z "${SRC:-}${TAR:-}" ] || rm -rf -- ${SRC:+"$SRC"} ${TAR:+"$TAR"} || exit 1; exit "$1" )
```

The `--version` step at the end of the chain prints `2.4.2`. The chain stops at the first step that fails, and an existing install is never overwritten in place. If it stops after the backup was made, `~/.claude/skills/docaudit` is either absent or holds an unverified copy: if it exists, rename it to a name that does not exist yet (for example `~/.claude/docaudit.unverified-2.4.2`) or delete it; then move `~/.claude/docaudit.before-2.4.2` back to `~/.claude/skills/docaudit`. If the backup name already exists from an earlier attempt, rename that older backup first. The block runs in a subshell. The first line unsets `SRC` and `TAR` and stops with status 1 before creating anything if either variable cannot be unset. The last line removes only the temporary clone and archive created by the chain, even if the chain stops early. The block returns the chain's exit status unless cleanup fails, in which case it returns 1.

Start a new Claude Code session (or run `/reload-plugins`); `claude plugin list` then shows `docaudit@skills-dir` at version 2.4.2, and `/docaudit:audit`, `/docaudit:preflight`, and `/docaudit:update` are available.

Alternatively, install through the plugin marketplace that this repository declares. Use one install method, not both: two enabled plugins with the same name have not been verified, so if `~/.claude/skills/docaudit` already exists, move it out of `~/.claude/skills/` first.

```sh
claude plugin marketplace add akira993/docaudit@v2.4.2 \
  && claude plugin install docaudit@akira-plugins \
  && python3 -B ~/.claude/plugins/cache/akira-plugins/docaudit/2.4.2/skills/audit/engine --version
```

The last command prints `2.4.2`. Start a new Claude Code session (or run `/reload-plugins`); `claude plugin list` then shows `docaudit@akira-plugins` at version 2.4.2. If you installed this way, use that engine path wherever the commands below say `~/.claude/skills/docaudit/skills/audit/engine`. The path assumes the default configuration directory; if the last command fails, locate `skills/audit/engine` under your plugin cache and use that path instead.

## Updates and notifications

Use `/docaudit:update` to review the target tag, release notes, commits, and diff summary. Use `/docaudit:update rollback` to review the previous version. Approve either operation in the Claude Code permission prompt. The engine replaces skills-dir installs. For a marketplace install, follow the marketplace commands it reports. The preparation and verification for `apply` and `rollback` can take several minutes.

The `PreToolUse` hook also loads from `~/.claude/skills/docaudit/`. It asks for permission when a Bash command contains the docaudit engine path (`skills/audit/engine`) and the text `update`. Detection ignores quoting, case, and equivalent path components written with `//`, `/./`, or `..`. This pauses unrequested updates and rollbacks at the permission prompt. A search for `update` inside the engine directory or a commit message quoting a full update command also triggers the prompt.

The hook skips the prompt only when the entire command matches this form. Start with `python3`, `python`, or an absolute path whose final component is `python` or `python3`, such as `/usr/bin/python3`. A versioned name such as `/usr/bin/python3.12` triggers the permission prompt. The only Python flags allowed are the separate single-letter flags `-B`, `-I`, `-E`, `-s`, `-S`, and `-u`. Next comes the engine path and `update`, with optional `--source <value>` and `--install-dir <value>`. Finish with `plan`, `plan --to <version>`, `check`, `check --hook`, `notify on`, `notify off`, or `rollback --dry-run`. For example, adding `-W ignore` or appending `2>&1`, `| tail`, or `; echo` triggers a single permission prompt. A non-interactive `claude -p` run blocks commands that trigger the prompt because no user can answer it.

The hook checks the literal command text, so a model can bypass it. For example, it cannot recognize `python3 "$E" update apply` when `E` is set by an earlier command or in the environment, a bare relative engine path after changing to `skills/audit`, `python3 -m skills.audit.engine`, or an engine path or `update` assembled at runtime. You can still run the engine directly from a terminal.

Run `/docaudit:update notify on` to opt in to the session-start check for newer releases. It skips fetching tags if the last fetch attempt by the SessionStart hook or `update check` used the same source less than 24 hours ago, even if that attempt failed. The check records only the most recent attempt, so changing sources triggers a fetch. Use `/docaudit:update notify off` to turn it off. See [the adoption guide](docs/ADOPTION.md#updates-and-notifications) for commands and recovery.

## Configure the repository

Create `.claude/docaudit.json` in the repository you want to audit. This minimal configuration audits everything under `docs/` and marks the mapped corpus documents as impacted when a changed path matches `src/**`:

```json
{
  "docauditSchema": "1.0",
  "enabledLayers": ["L-SCOPE", "L-DOC", "L-PROJECT"],
  "corpus": {"docGlobs": ["docs/**"], "excludeDocGlobs": [], "respectGitignore": true, "auditReportsInCorpus": false},
  "changes": {"diffGlobs": ["src/**"], "regressionRecheck": false},
  "impact": {"map": [{"source": "src/**", "docs": ["docs/a.md", "docs/b.md", "docs/c.md"]}], "maxImpactedDocs": 20, "ssotSources": []},
  "report": {"path": "reports/audit_<YYYY-MM-DD>[_NN].md"},
  "documentChecks": {"frontMatterFields": [], "indexFiles": []},
  "projectChecks": []
}
```

- `corpus.docGlobs` selects the documents to audit; `changes.diffGlobs` selects the files whose changes trigger an audit.
- `impact.map` links changed sources to the documents that describe them; `impact.maxImpactedDocs` caps one incremental run.
- `report.path` is where each run publishes its report; `<YYYY-MM-DD>` and the optional `[_NN]` placeholder keep reports unique.
- The built-in link, existence and orphan checks belong to `L-PROJECT`, so they run under the `standard` and `extended` profiles and not under `focused`; the orphan check is skipped when the corpus has one document. `documentChecks.frontMatterFields` checks required front-matter fields; `documentChecks.indexFiles` lists link sources for the orphan check, which need not exist (unreadable files count as empty); the orphan check needs a direct, one-hop link from another corpus document or an index file, does not follow links transitively, and exempts documents listed in indexFiles themselves. Documents that link to each other are therefore not reported as orphans even when no index file reaches them. Enable `documentChecks.frontMatterFields` once your documents follow the convention, otherwise the first run reports the gaps.
- `projectChecks` runs your own commands as part of the audit, inside the macOS `sandbox-exec` sandbox. The `standard` and `extended` profiles run `projectChecks`; `focused` does not run them. Leaving the list empty does not bypass the platform requirement above.
- `enabledLayers` declares the layers the repository allows. Without an explicit profile (positional or `--profile`), a run checks the default `standard` layers (`L-SCOPE`, `L-DOC`, `L-PROJECT`) against `enabledLayers` before opening; a missing layer refuses with status 3 and `capability-missing:<layer>`. If `L-PROJECT` is disabled, specify `--profile focused`. The `extended` profile can only be selected when all seven layers are listed (see the profile table below).

Every key, its default and its validation rule is documented in [docs/CONFIG-1.0.0.md](docs/CONFIG-1.0.0.md). If the repository still has a legacy .claude/doc-audit.json, `python3 -B ~/.claude/skills/docaudit/skills/audit/engine migrate --dry-run --repo-root .` shows how it would be converted (exit status 1 means it cannot be converted), and the same command without `--dry-run` writes the new `.claude/docaudit.json` next to the legacy file, but only when that file does not already exist there.

## Run an audit

In Claude Code, inside the repository:

```
/docaudit:audit --full            # first run of a profile: audit the whole corpus
/docaudit:audit --full --accept-baseline # accept a document-only NEEDS_FIX baseline
/docaudit:audit                   # later runs: judge documents impacted by changes since the last accepted run (where enabled, built-in project checks can inspect corpus documents beyond the impacted set)
/docaudit:audit --profile focused # choose a profile (focused, standard, extended); each profile starts with its own --full run
/docaudit:audit --backend codex   # choose who verifies the documents (agy, codex or claude); --fast is allowed only with codex
```

`/docaudit:audit standard` is equivalent to `/docaudit:audit --profile standard` (the same positional form accepts `focused` and `extended`). If both forms are given, their values must match; otherwise parsing exits with status 2. With neither form, the profile is selected automatically.

When two or more backends are usable and you gave no `--backend`, the skill asks which to use (the first choice, Codex when it is usable, is the recommendation; a question closed without an answer takes it). If the question cannot be asked, the engine's default order applies. `--fast` asks Codex for its priority service tier and is refused with `fast-requires-codex` unless `--backend codex` is also given; an unknown `--backend` value is refused with `backend-invalid`. The choice is sealed into the run, so a resumed run uses the same backend.

Anchors are kept per profile. The first anchor is written after `CONSISTENT`, or after `--full --accept-baseline` ends `NEEDS_FIX` with only L-DOC blocking judgements. Later `CONSISTENT` runs also advance the anchor, and incremental runs measure from it. A known FAIL document is not rechecked after acceptance only when the document itself has not changed, is not impacted by `impact.map`, `ssotSources`, or heuristics, and `changes.regressionRecheck` is disabled. `changes.regressionRecheck: true` rechecks current failed documents; they count toward `impact.maxImpactedDocs`, stop with `impact-limit` when exceeded, and leave that set when their latest judgement is PASS or WARN. Non-document blocking findings are not accepted; find and fix their causes in the report findings first. This path is available in 1.1.0 and later.

Profiles decide which layers run:

| profile | layers | use |
|---|---|---|
| `focused` | scope, document verification | quick check of the impacted documents |
| `standard` (default, unless automatically selected as `focused`) | focused + project checks | the everyday audit. Without an explicit profile (positional or `--profile`), an incremental run proposes `focused` only when there are at most 10 changed files (corpus documents and files matching `changes.diffGlobs`), at most 15 impacted documents, a total current size of at most 65536 bytes for those changed files that were not deleted (not the diff size), the latest `standard` outcome has verdict `CONSISTENT`, and no changed path contains a case-insensitive sensitive substring (`auth`, `security`, `permission`, `access-control`, `iam`, `crypto`, `billing`, `session`, `token`, `oauth`, `acl`, `rbac`, `secret`, `.env`). It uses `focused` only if that profile has an anchor; otherwise it uses `standard` (`profileSelectionSource` in the plan and manifest is `classifier-demoted`). Automatically selected `focused` does not run `L-PROJECT` |
| `extended` | standard + enrichment, security, adversarial and claim review | release sweeps. Requires all seven layers in `enabledLayers` and the Codex CLI: `L-SECURITY`, `L-ADVERSARIAL`, and `L-CLAIM` use Codex for model calls, whichever backend verifies the documents, while `L-ENRICH` makes no model calls. Without a usable Codex, `L-CLAIM` is incomplete (`codex-unavailable`, or `workflow-adapter-unavailable` when the documents are verified through Claude Code agents) and the run ends `undecided` without a verdict; with impacted documents `L-SECURITY` and `L-ADVERSARIAL` are incomplete for the same reason, and with no impacted documents they complete without calls |

Outside Claude Code, with the Codex CLI or a set-up agy available, the same audit runs as a command (add `--backend agy` or `--backend codex` to choose; without it the first usable of Codex and agy is taken):

```sh
python3 -B ~/.claude/skills/docaudit/skills/audit/engine audit --full --profile standard --repo-root /path/to/repo
```

The engine's `audit` command also accepts the positional profile, for example `audit standard --full --repo-root /path/to/repo`, with the same matching and automatic-selection rules as the skill.

To preview the documents before auditing, run `python3 -B ~/.claude/skills/docaudit/skills/audit/engine scope --repo-root /path/to/repo`. `scope` accepts `--full`, `--profile focused|standard|extended`, and `--repo-root` with the same defaults as `audit`; for profiles it accepts only `--profile`, not a positional argument; it uses the same configuration, anchor, history, and profile selection. It prints one JSON object with the `scope.json` structure, including `changed`, `impacted`, and each document's `provenance` (`self` and `regression` included). It opens no run, takes no lease or mutex, writes no repository, state, or report files or directories, invokes no model or external backend CLI, and performs no worktree integrity check. Success exits 0; a calculation or configuration refusal exits 3 with the pre-run refusal JSON and `reason`.

For the same scope plus built-in project findings, run `python3 -B ~/.claude/skills/docaudit/skills/audit/engine precheck --repo-root /path/to/repo`. It takes the same flags as `scope` and also runs without opening a run, writing files, or calling a model. When the selected profile enables `L-PROJECT`, it runs the built-in checks across the corpus and counts configured `projectChecks` as skipped. In Claude Code, `/docaudit:preflight` runs `precheck`, shows its findings, and uses the conversation model to propose document fixes. It also lets you select locations listed in `ignoredNotTolerated` to tolerate. When Git ignores only a location's contents and not the location itself, preflight pairs the location with a rule in the root `.gitignore`. It applies only the edits you approve and reruns `precheck`. Use `/docaudit:preflight --deep` to add a review against the audit verifier's criteria before approving fixes.

`precheck` can list these reasons in `entry`: `not-directory`, `not-regular`, `outside-repo`, `path-exhausted`, `report-unwritable`, `run-open`, `symlink-component`, `too-large`, or `worktree-too-large`. See [CLI result and exit status](docs/CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions. `ignoredNotTolerated` lists existing Git-ignored paths eligible for `worktree.tolerateChangesIn` that are outside its configured locations. The list is informational in `precheck` and `audit`. `/docaudit:preflight` uses it to propose tolerance settings when no run is open. `audit` includes it in the final JSON when it is nonempty. If you add a location, the worktree snapshot reads all bytes of its regular files and counts them toward the 4 GiB limit.

## What you get

- The result, printed as the last line of output as one JSON object: `nextAction` (`done`, `abort`, `invoke-workflow` while the skill hands verification to Claude Code agents, or `choose-backend` when a backend question is needed before a run is opened), `outcome`, `reason` when there is one, `reportPath` when a report was published, and `choices` (the usable backends) with `choose-backend`.
- The report at `report.path`: the verdict, the audited documents, and an entry per finding: each document with its verdict and a summary of the mismatch, and each other finding with its severity and summary, including project checks, links, and claims. Line breaks within summaries are preserved. `- redacted: N` counts replacements in unsafe summary text, previous-judgement lines, and skipped paths. History judgement lines are also redacted. The evidence ledger and agent judgement files under `runs/<runId>/` retain the original text. Under `## 判定`, after the verdict, any reason, and any refused checks, every report includes `- 文書の判定の数: PASS n、WARN n、FAIL n、判定なし n` and `- 文書以外の所見の数: n`. When the plan records how the profile was selected, the Run section includes `- profileSelection:` with `explicit`, `classifier`, or `classifier-demoted`. Most of the report's headings and fixed phrases are Japanese. Runs that end `undecided` before verification starts publish no report.
- After `done` or `abort`, `/docaudit:audit` follows `skills/audit/present.md`: it gives the conclusion first, shows the report's counts when available, puts FAIL and WARN documents in a table, and gives next steps.
- Run state under `.claude/state/docaudit/`: `history.jsonl` (one `judgement` line per report-safe `L-DOC` PASS, WARN, or FAIL judgement (only for runs that are not `REFUSED`, whose ledger verifies, and whose judgement checks all pass); `flip` lines when the verdict changes for the same identity, one `outcome` line per run, and an `anchor` line when eligible; migration also adds `legacy` and `migration` lines), and one directory per run. The engine writes the manifest at sealing, appends to the evidence ledger during verification, and writes the final verdict when the gate completes. Individual judgement files are written when Claude Code agents submit their judgements. A run ending `undecided backend-unavailable` has no manifest, evidence ledger, final verdict, or judgement files. Omitted `L-DOC` PASS, WARN, and FAIL judgements are counted in the outcome's `judgementsSkipped` when nonzero. Add the state directory to version control or ignore it as you prefer. Inside the repository the audit writes only there and to the report path; scratch files go to a private temporary directory outside the repository, and `migrate` writes the converted configuration.
- Exit status 0 when the engine finished normally (a verdict, an `undecided` or `REFUSED` outcome, a hand-off to Claude Code agents, or the `choose-backend` question), 2 when command-line parsing rejects an unknown option, command or profile name, an ambiguous option abbreviation (such as `--f`), a missing option value, a missing required positional argument (such as the `resume` run ID), an extra argument, conflicting positional and `--profile` values, or a missing command (unless `--version` was given), and prints `usage:` to standard error instead of a JSON result line, 3 when it refused to open a run or start a resume (including `backend-invalid` for a rejected `--backend` value; the JSON `reason` says why), 4 when an opened run could not proceed or a resumed run could not proceed after resume started. For engine-handled interruptions of an opened or resumed run with status 4, the result includes that run's `runId`; resume or abandon that run. For reason `history-corrupt`, or `PermissionError` or `OSError` when `history.jsonl` cannot be read, first repair the state as described in the `history-corrupt` entry of `docs/ADOPTION.md`. Resume and abandon both stop when their required read of `history.jsonl` fails or finds corrupt history. Abandonment failing for these history reasons also exits 4, with `runId: null`. Full `migrate` rejections use status 3 for `migration-source-missing` and `migration-run-open`, and 4 for all other reasons; migration creates no run, and its handled results omit `runId`. Its `runOpen` reports whether an existing open run was detected, not a migration run to resume or abandon. A missing `fcntl.F_GETPATH` gives `io-unsupported-platform` with `runId: null`: status 3 for `audit` and `resume`, but 4 for `migrate` that reaches writes (macOS simulation; Linux itself was not tested). With `--ask-backend`, no `--backend`, and at least two usable backends, `audit` returns the `choose-backend` question with status 0 after the initial checks pass.

  Starting with 2.2.0, `audit` can stop with status 3 before opening a run, with one of these reasons: `anchor-missing`, `backend-unavailable`, `history-corrupt`, `not-directory`, `not-regular`, `OSError`, `outside-repo`, `path-exhausted`, `PermissionError`, `precheck-blocking`, `report-unwritable`, `snapshot-too-large`, `symlink-component`, `too-large`, or `worktree-too-large`. See [CLI result and exit status](docs/CONFIG-1.0.0.md#cli-result-and-exit-status) for the conditions and their order. A `precheck-blocking` refusal includes `checks`. These refusals add no history entry or report. The same conditions could previously produce status 0 (`undecided`), status 4, or a `NEEDS_FIX` verdict. `audit --no-precheck` skips the initial built-in checks. Checks inside the run still apply, including on `resume`. `impact-limit` does not make `audit` exit 3; [CLI result and exit status](docs/CONFIG-1.0.0.md#cli-result-and-exit-status) gives its result.

- `scope` prints the scope JSON directly to stdout and creates no run records, report, or state directory; exit status 0 means the preview was calculated, and 3 means refusal with `reason`.

- `precheck` prints its preview JSON and exits 0, or exits 3 with a pre-run refusal and `reason`. Invalid arguments exit 2 with usage on standard error.
- `update` prints a separate JSON result and exits 0 for success, 2 for invalid arguments (usage on standard error), 3 when a prerequisite fails or the plugin-name or filesystem check rejects the candidate, or 4 for other failures, including retrieval, verification, moving or restoring the install, writing history, unavailable temporary storage, and unexpected errors. A valid `update check --hook` invocation always exits 0 with either a single hook JSON line or no output.

## Layout

- `skills/audit/` — the audit skill and the engine (`skills/audit/engine`); the Japanese instructions are in `SKILL.md` and the result-presentation rules are in `present.md`
- `skills/preflight/`, `skills/update/` — the pre-audit and update skills
- `hooks/` — the `SessionStart` hook for opt-in update notifications and the `PreToolUse` hook (`hooks/update_gate.py`) that requests permission for updates and rollbacks
- `agents/`, `workflows/` — the Claude Code agent and workflow used when the documents are verified through Claude Code agents
- `docs/` — the configuration reference, and the adoption guide and prompt examples in English and Japanese
- `tests/` — unit and acceptance tests

Run the tests from a checkout (Node.js required for the workflow-script tests) with:

```sh
python3 -m unittest discover -s tests -t . -q
python3 tests/run_acceptance.py --expect all
```

## License

MIT. See [LICENSE](LICENSE).
