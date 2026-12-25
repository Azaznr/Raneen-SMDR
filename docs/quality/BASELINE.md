# Desloppify Baseline — Raneen SMDR

Date: 2026-12-25 · Branch prepared locally: `quality/desloppify-baseline`
(based on main, version 0.9.1-rc.2) · Tool: desloppify 1.0
(`pip install "desloppify[full]"`, Python plugin; bandit added for
security coverage) · Skill: `desloppify update-skill claude` →
`.claude/skills/desloppify/SKILL.md` (no Muse interface exists in the
tool; claude is the closest). `.desloppify/` is gitignored local state.

Exclusions (legitimate only, no production code excluded):
`.venv`, `.pytest_cache`, `dist`, `dist-release`, `build`.

## Baseline tests (before any change)

`QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests -q`
→ **28 passed, 1 failed, 2 errors**.

- Failure: `test_version_consistency_rc` expected the literal installer
  filename in the workflow after the workflow was changed to discover
  it by glob (`RaneenSMDR-Setup-*-x64.exe`).
- Errors: `libEGL.so.1` missing in this Linux VM (Qt UI tests cannot
  import). Environment limitation, not a product failure; Windows CI
  is the authority for those two tests.

## Baseline scan (mechanical, before subjective review)

| Score | Value |
|---|---|
| Overall | 21.0 (subjective unassessed = 0) |
| Objective (mechanical only) | **84.0** |
| Strict | 21.0 (same reason) |
| Verified strict | 84.0 |

Dimensions: File health 83.5 · Code quality 82.3 · Duplication 99.5 ·
Security 87.1 · Test health 72.8.

Mechanical findings (131): smells 49, dict_keys 24, subjective_review
20 (unassessed dimensions), security 19 (B608 SQL-string ×7, B104
bind-all ×9, B110 try/except/pass ×2, B101 assert ×1), structural 7
(main_window.py 819 LOC T4; db.py 522; spool/parser/reports/tests),
test_coverage 6, orphaned 4 (entry-point files the tool cannot see:
main_window, simulator, windows_service, tools/benchmark), signature
1, boilerplate_duplication 1.

## Subjective review (blind, 20 dimensions, 82 findings)

Four context-isolated reviewers, five pre-defined batches each, blind
packet only. Scores: test_strategy 65.5, type_safety 66.5,
mid_level_elegance 67.5, contract_coherence 70.5, low_level_elegance
70.5, logic_clarity 71.5, abstraction_fitness 73.5, error_consistency
73.5, design_coherence 74.0, dependency_health 76.5,
api_surface_coherence 77.5, cross_module_architecture 77.5,
initialization_coupling 77.5, high_level_elegance 78.5,
convention_outlier 81.0, package_organization 81.5,
authorization_consistency 82.5, naming_quality 83.0,
incomplete_migration 83.0, ai_generated_debt 87.5.

**Strict score after import: 75.6.** This is the honest baseline.
The 95 target is not reachable by mechanical fixes alone: 75% of the
score is subjective design quality (MainWindow/Database concentration,
dict-bag contracts, type safety, test strategy).
