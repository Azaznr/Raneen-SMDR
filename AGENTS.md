# AGENTS.md — Raneen SMDR

- Independent product: never add runtime dependencies on Raneen Hub,
  TarmizCore, activation, telemetry, or cloud services.
- One row = one SMDR record/leg. Never label counts as unique calls.
  Connected time never proves a human answered.
- Call ID is never unique. Never delete a possibly-valid leg.
  Byte-identical repeats are kept and flagged, not dropped.
- Unknown metrics show Unknown/Not Available, never invented values.
- GUI never opens SQLite directly; service core owns data via local IPC.
- No raw JSON, no stacked unrelated sections: Call Logs + Settings only.
- Astryx design language (semantic tokens, 4px spacing) in Qt styles;
  Arabic RTL / English LTR; Western tabular numerals.
- Version honesty: no public-ready 1.0.0 claim without Windows build,
  signing, clean-install, and live Avaya evidence.
- No customer records, secrets, or real numbers in Git or fixtures.
- Code quality: desloppify 1.0 baseline in docs/quality/ (strict
  75.6, objective 84→88.4). Run `desloppify scan --path .` +
  `desloppify next` on quality branches; never exclude production
  code or suppress findings to raise scores; .desloppify/ is local
  state (gitignored). Manual CI template:
  docs/quality/code-quality-workflow.yml.

## GitHub Actions and cost

Full policy: `docs/CI_CD_POLICY.md`. It applies in every phase of the work.

- Test here first: `python tools/ci_local.py quick`, and `full` before you
  ask for a merge or a cloud run.
- Never start, re-run or trigger GitHub Actions without the owner's approval
  for that run. To ask: say why the cloud is needed, which one operation,
  and roughly what it costs.
- Never add an automatic trigger (`push`, `pull_request`, `schedule`,
  `workflow_run`, ...). `tools/ci_policy_check.py` refuses it. Exceptions are
  the owner's decision, recorded in `.github/ci-policy.json`.
- Never re-run a failed workflow before finding out why it failed. Then
  re-run only the failed jobs.
- Never push an empty commit, or a trivial one, to start CI.
- Never touch billing, budgets, spending limits or runner settings.
- Skipped, cancelled, not started, no credit, no runner: report as NOT RUN or
  BLOCKED, never as passed. Linux results say nothing about Windows.
- Never weaken a test or bypass a release gate to save money.
- Never install or register a self-hosted runner without approval.
