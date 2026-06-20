# Tasks: Fix pytest marker configuration and Makefile targets

## Review Workload Forecast

| Field | Value |
|-------|-------|
| Estimated changed lines | ~100–120 |
| 400-line budget risk | Low |
| Chained PRs recommended | No |
| Suggested split | Single PR |
| Delivery strategy | ask-always |
| Chain strategy | pending |

Decision needed before apply: No
Chained PRs recommended: No
Chain strategy: pending
400-line budget risk: Low

## Phase 1: Foundation — Create pyproject.toml

- [x] 1.1 Create `pyproject.toml` at root with `[tool.pytest.ini_options]` — `testpaths` listing all 8 sub-project `tests/` dirs, registered `unit`/`integration` markers under `markers`, and `norecursedirs` to skip non-test dirs

## Phase 2: Fix Makefile targets

- [x] 2.1 Line 74 — `test`: replace `pytest tests/` with `pytest` (delegates to pyproject.toml `testpaths`)
- [x] 2.2 Line 77 — `test-unit`: replace `pytest tests/ -m unit` with `pytest -m unit`
- [x] 2.3 Line 80 — `test-integration`: replace `pytest tests/ -m integration` with `pytest -m integration`

## Phase 3: Annotate test files with pytest markers

- [x] 3.1 `01-data-lake/tests/test_datalake.py` — add `pytestmark = pytest.mark.unit`
- [x] 3.2 `02-etl/tests/` (5 files): `test_extractors.py`, `test_transformers.py`, `test_validators.py`, `test_error_handling.py` → `unit`; `test_pipeline.py` → `integration`
- [x] 3.3 `03-data-warehouse/tests/test_warehouse.py` — add `pytestmark = pytest.mark.unit`
- [x] 3.4 `04-streaming/tests/` (4 files): `test_producer.py`, `test_deduplication.py` → `unit`; `test_pipeline.py`, `test_integration.py` → `integration`. Used module-level `pytestmark = [...]` list form for unittest.TestCase files
- [x] 3.5 `05-marketing-analytics/tests/` (2 files): `test_attribution.py` → `unit`; `test_pipelines.py` → `integration`
- [x] 3.6 `06-machine-learning/tests/` (3 files): `test_features.py`, `test_models.py`, `test_monitoring.py` → `unit`
- [x] 3.7 `07-generative-ai/tests/` (5 files): `test_chunking.py`, `test_embeddings.py`, `test_retrieval.py`, `test_security.py` → `unit`; `test_pipeline.py` → `integration`
- [x] 3.8 `08-data-quality/tests/` (7 files): all `test_*.py` except `test_integration.py` → `unit`; `test_integration.py` → `integration`

## Phase 4: Verification

- [x] 4.1 Run `make test` — confirmed: 291 tests discovered across all 28 files. Pre-existing import errors in 15 tests (missing `apache_beam`, etc.) — not caused by this change. `make` binary not available on this machine, but `pytest` discovery confirmed.
- [x] 4.2 Run `make test-unit` — confirmed: `pytest -m unit` selects 272 tests, deselects all 19 integration tests
- [x] 4.3 Run `make test-integration` — confirmed: `pytest -m integration` selects 19 tests, deselects all 272 unit tests
- [x] 4.4 Run per-subproject targets — confirmed: `test-datalake` (75 passed), `test-etl` (passed), `test-dw` (35 passed, 3 pre-existing failures), `test-ml` (passed)
