# Proposal: Fix pytest marker configuration and Makefile targets

## Intent

Three global Makefile targets (`test`, `test-unit`, `test-integration`) are broken because they hardcode a path to an empty root `tests/` directory. Actual tests live in `*/tests/` across 8 sub-projects with zero `@pytest.mark.*` annotations, making `-m unit` and `-m integration` filters unusable. Fixing both restores the expected developer workflow for a professional portfolio project.

## Scope

### In Scope
- Create root `pyproject.toml` with `testpaths` pointing to all 8 sub-project test directories
- Register `unit` and `integration` markers in `[tool.pytest.ini_options]`
- Add `@pytest.mark.unit` or `@pytest.mark.integration` to each of the 28 test files
- Apply module-level `pytestmark` for `04-streaming/tests/test_integration.py` (unittest.TestCase)
- Fix `test`, `test-unit`, `test-integration` Makefile targets to delegate to pyproject.toml testpaths

### Out of Scope
- Rewriting or restructuring existing tests
- Adding new test coverage or test files
- Setting up pytest coverage configuration (already in Makefile)
- Adding e2e markers (no e2e tests exist)

## Capabilities

### New Capabilities
None — this is a pure configuration refactor. No new specification-level behavior is introduced.

### Modified Capabilities
None — existing capabilities have no spec files and no behavioral requirements change.

## Approach

1. Create `pyproject.toml` at root with `[tool.pytest.ini_options]` containing `testpaths` listing all 8 sub-project `tests/` dirs and registered markers for `unit` and `integration`.
2. Annotate each test file based on sub-project convention: `unit` for isolated/unit tests, `integration` for pipeline or external-service tests.
3. Fix three broken Makefile targets — remove explicit `tests/` path; `test` runs all, `test-unit` and `test-integration` keep their `-m` filters.
4. Keep all per-subproject targets unchanged (`test-datalake`, `test-etl`, etc.).

## Affected Areas

| Area | Impact | Description |
|------|--------|-------------|
| `pyproject.toml` | New | Root pytest config with testpaths + marker registration |
| `Makefile` (lines 73-80) | Modified | 3 global test targets — remove hardcoded `tests/` path |
| `*/tests/*.py` (28 files) | Modified | Add `@pytest.mark.unit` or `@pytest.mark.integration` |

## Risks

| Risk | Likelihood | Mitigation |
|------|------------|------------|
| `unittest.TestCase` class rejects per-method markers | Low | Use module-level `pytestmark = [pytest.mark.integration]` |
| New `pyproject.toml` conflicts with existing config | Low | No existing config — clean slate |
| Broken per-subproject targets | Low | They `cd subproject && pytest tests/` — unaffected by root config |

## Rollback Plan

1. `git checkout -- pyproject.toml Makefile` — revert config changes
2. `git checkout -- */tests/*.py` — remove all markers (no behavioral change)
3. Run `make test` to confirm original (broken) state is restored

## Dependencies

- pytest must be installed (listed in `requirements-dev.txt`)

## Success Criteria

- [ ] `make test` discovers and runs all 28 test files from root
- [ ] `make test-unit` runs only `@pytest.mark.unit`-annotated files
- [ ] `make test-integration` runs only `@pytest.mark.integration`-annotated files
- [ ] All per-subproject targets (`make test-datalake`, etc.) continue to pass
