# 0단계 저장소 뼈대 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 1~7단계가 바로 시험을 먼저 쓰며 시작할 수 있도록, 계층이 강제되는 Python 패키지 뼈대와 개발 도구를 갖춘다.

**Architecture:** `src/openit/` 아래 `domain`, `application`, `adapters`, `interfaces` 네 계층 패키지를 둔다. 의존 방향은 import-linter 계약으로 강제한다. 시험은 pytest이며, 저장소 밖 학습 데이터는 환경 변수로만 받고 없으면 건너뛴다.

**Tech Stack:** Python 3.12, uv(패키징·잠금), pytest, Ruff(린트·포맷), mypy(strict), import-linter

**Spec:** `docs/superpowers/specs/2026-11-28-architecture-design.md`(6장 계층, 12장 시험, 13장 저장소 구조). 요구사항 정본은 `NoneCommit/requirements.md`.

## Global Constraints

- Python `>=3.12`. 패키지 이름 `openit`, src 레이아웃(`src/openit/`).
- 의존성은 `uv add`(런타임)와 `uv add --dev`(개발)로만 넣고 `uv.lock`을 커밋한다. 판은 uv가 고른 최신 판을 잠금 파일로 고정한다.
- 저장소 밖 경로(학습 데이터, 모델 가중치)는 코드와 시험에 적지 않는다. 환경 변수로만 받는다(요구사항 §14).
- 학습 데이터 환경 변수 이름: `OPENIT_DATASET_DIR`(`lora_{a,b}_{train,val,test}.jsonl`이 든 디렉터리).
- 의존 방향: `interfaces` → (`application`, `adapters`) → `domain`. `application`과 `adapters`는 서로 import하지 않는다. `domain`은 다른 계층을 import하지 않는다(설계 6장).
- 이후 단계에서 바깥 라이브러리(fastapi, sqlalchemy, openai, httpx, authlib, jinja2 등)를 추가하면, 같은 커밋에서 import-linter의 "domain은 바깥 I/O 라이브러리를 모른다" 계약에 그 이름을 넣는다. 이 계약은 첫 바깥 라이브러리가 들어오는 단계에서 만든다(지금은 금지할 대상이 설치되어 있지 않다).
- 작업은 `main`이 아닌 작업 브랜치에서 한다(`superpowers:using-git-worktrees`). 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 서명은 기존 git 설정을 따른다.

## Review Focus

1. **학습 데이터 경로가 비어 있거나 없는 디렉터리를 가리킴:** 학습 데이터를 쓰는 시험은 실패가 아니라 건너뜀(skip)이 되어야 하고, 건너뛴 이유에 환경 변수 이름이 보여야 한다. → Task 3의 시험이 고정한다.
2. **경로는 있지만 필요한 파일이 빠짐:** 예를 들어 `lora_a_train.jsonl`이 없는 경우다. 건너뛰지 않고 어떤 파일이 없는지 알리며 실패해야 한다. 조용히 건너뛰면 재현 시험이 안 돈 것을 놓친다. → Task 3의 시험이 고정한다.
3. **계층 위반 import가 들어옴:** `lint-imports`가 실패해야 한다. 계약이 실제로 위반을 잡는지 한 번 확인한다. → Task 2의 검증 단계가 고정한다.
4. **등록하지 않은 pytest 마커 오타(`@pytest.mark.datset`):** 조용히 무시되지 않고 오류가 나야 한다. → Task 1의 `--strict-markers` 설정과 Task 3의 마커 시험이 고정한다.
5. **mypy가 시험 코드를 빼먹음:** `src`와 `tests`를 모두 strict로 검사해야 한다. → Task 1의 검증 명령이 고정한다.

---

### Task 1: Python 패키지와 개발 도구

**Files:**
- Create: `pyproject.toml`, `uv.lock`(생성됨), `.python-version`(`3.12`)
- Create: `src/openit/__init__.py`, `src/openit/py.typed`
- Create: `src/openit/domain/__init__.py`, `src/openit/application/__init__.py`, `src/openit/adapters/__init__.py`, `src/openit/interfaces/__init__.py`. 각 파일에는 그 계층이 맡는 일과 모르는 것을 한두 줄 docstring으로 적는다(설계 6장 표).
- Create: `tests/__init__.py`, `tests/test_package.py`
- Modify: `.gitignore`(`.venv/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/` 추가)
- Modify: `CLAUDE.md`의 "Repository state" 절을 명령 목록으로 바꾼다(Step 6).

**Interfaces:**
- Produces: import 가능한 패키지 `openit`과 네 계층 하위 패키지. `openit.__version__: str`.

- [ ] **Step 1: 시험을 먼저 쓴다** — `tests/test_package.py`

```python
import importlib

import openit


def test_version_is_exposed() -> None:
    assert isinstance(openit.__version__, str)
    assert openit.__version__ != ""


def test_layer_packages_are_importable() -> None:
    for layer in ("domain", "application", "adapters", "interfaces"):
        importlib.import_module(f"openit.{layer}")
```

- [ ] **Step 2: `pyproject.toml`을 만든다**

`uv init --package --name openit --python 3.12 --build-backend uv`로 만든 뒤 아래 설정을 맞춘다. 개발 도구는 `uv add --dev pytest ruff mypy import-linter`로 넣는다.
- `[project]`: `name = "openit"`, `requires-python = ">=3.12"`, `version = "0.1.0"`
- `[tool.pytest.ini_options]`: `testpaths = ["tests"]`, `addopts = ["--strict-markers", "--strict-config", "-ra"]`
- `[tool.ruff]`: `line-length = 100`, `target-version = "py312"`, `src = ["src", "tests"]`. `[tool.ruff.lint]`: `select = ["E", "F", "W", "I", "UP", "B", "SIM", "RUF"]`
- `[tool.mypy]`: `strict = true`, `python_version = "3.12"`, `files = ["src", "tests"]`, `mypy_path = "src"`

- [ ] **Step 3: 시험이 실패하는지 확인한다**

Run: `uv run pytest tests/test_package.py -v`
Expected: FAIL. `openit.__version__`이 없거나(AttributeError) 계층 패키지가 없다(ModuleNotFoundError).

- [ ] **Step 4: 패키지를 만든다**

`src/openit/__init__.py`에 `__version__ = importlib.metadata.version("openit")`을 둔다. 네 계층의 `__init__.py`에는 docstring을 둔다.

- [ ] **Step 5: 모든 검사가 통과하는지 확인한다**

Run: `uv run pytest -v && uv run ruff check . && uv run ruff format --check . && uv run mypy`
Expected: 시험 2개 PASS. ruff는 `All checks passed!`, format은 이미 맞음, mypy는 `Success: no issues found`(src와 tests를 모두 검사).

- [ ] **Step 6: `CLAUDE.md`에 명령을 적는다**

"## Repository state" 절을 "## Commands"로 바꾸고 아래만 적는다(이후 단계에서 늘린다).

```
uv sync                                  # 의존성 설치
uv run pytest                            # 모든 시험
uv run pytest tests/path/test_x.py::test_name   # 시험 하나
uv run ruff check . && uv run ruff format --check .
uv run mypy                              # src와 tests, strict
uv run lint-imports                      # 계층 의존 방향 검사
```

- [ ] **Step 7: 커밋한다**

```bash
git add pyproject.toml uv.lock .python-version .gitignore src tests CLAUDE.md
git commit -m "Set up openit package skeleton and dev toolchain"
```

---

### Task 2: 계층 의존 방향 강제

**Files:**
- Modify: `pyproject.toml`(`[tool.importlinter]` 추가)

**Interfaces:**
- Consumes: Task 1의 네 계층 패키지
- Produces: `uv run lint-imports`가 계층 규칙을 검사한다. 이후 모든 단계의 완료 조건에 들어간다.

- [ ] **Step 1: 계약을 적는다**

```toml
[tool.importlinter]
root_package = "openit"

[[tool.importlinter.contracts]]
name = "Layers: interfaces -> (application | adapters) -> domain"
type = "layers"
layers = [
    "openit.interfaces",
    "openit.application | openit.adapters",
    "openit.domain",
]
```

`|`는 서로 import하지 않는 형제 계층이다. 설치된 import-linter 판이 이 문법을 지원하는지 그 판의 문서로 확인한다. 지원하지 않으면 `layers`(interfaces → application → domain)와 `independence`(application, adapters) 계약 두 개로 같은 규칙을 적는다.

- [ ] **Step 2: 계약이 통과하는지 확인한다**

Run: `uv run lint-imports`
Expected: 계약 1개 KEPT, `Contracts: 1 kept, 0 broken.`

- [ ] **Step 3: 계약이 위반을 잡는지 확인하고 되돌린다**

`src/openit/domain/__init__.py`에 임시로 `import openit.adapters  # noqa: F401`을 넣고 `uv run lint-imports`를 돌린다.
Expected: BROKEN, 종료 코드 1. 메시지에 `openit.domain -> openit.adapters`가 나온다.
그다음 임시 줄을 지우고 `uv run lint-imports`가 다시 KEPT인지 확인한다. 임시 줄은 커밋하지 않는다.

- [ ] **Step 4: 커밋한다**

```bash
git add pyproject.toml
git commit -m "Enforce layer dependency direction with import-linter"
```

---

### Task 3: 학습 데이터 시험 지원과 시험 마커

**Files:**
- Create: `tests/support/__init__.py`, `tests/support/dataset.py`
- Create: `tests/conftest.py`
- Test: `tests/support/test_dataset.py`
- Modify: `pyproject.toml`(`[tool.pytest.ini_options]`에 `markers` 추가)

**Interfaces:**
- Produces:
  - `tests.support.dataset.DATASET_ENV: Final = "OPENIT_DATASET_DIR"`
  - `tests.support.dataset.DATASET_FILES: Final[tuple[str, ...]]`: `lora_a_train.jsonl`, `lora_a_val.jsonl`, `lora_a_test.jsonl`, `lora_b_train.jsonl`, `lora_b_val.jsonl`, `lora_b_test.jsonl`
  - `tests.support.dataset.resolve_dataset_dir(environ: Mapping[str, str]) -> Path | None`: 환경 변수가 없거나 빈 값이거나 디렉터리가 아니면 `None`. 디렉터리인데 `DATASET_FILES` 중 빠진 것이 있으면 빠진 파일 이름을 모두 담은 `MissingDatasetFilesError`(같은 모듈, `FileNotFoundError` 하위)를 낸다.
  - pytest 픽스처 `dataset_dir: Path`(`tests/conftest.py`, scope `session`): `resolve_dataset_dir(os.environ)`가 `None`이면 `pytest.skip(f"{DATASET_ENV} is not set to a dataset directory")`.
  - pytest 마커 세 개: `dataset`(학습 데이터 필요), `integration`(컨테이너 등 무거운 바깥 의존), `e2e`(전체 흐름). 등록만 하고 기본 실행에서 빼지는 않는다. 무거운 시험은 `-m`으로 골라 하나씩 돌린다(요구사항 §12).

- [ ] **Step 1: 시험을 먼저 쓴다** — `tests/support/test_dataset.py`

```python
from pathlib import Path

import pytest

from tests.support.dataset import (
    DATASET_ENV,
    DATASET_FILES,
    MissingDatasetFilesError,
    resolve_dataset_dir,
)


def _make_dataset(tmp_path: Path, files: tuple[str, ...] = DATASET_FILES) -> Path:
    for name in files:
        (tmp_path / name).write_text("", encoding="utf-8")
    return tmp_path


def test_env_var_name_is_fixed() -> None:
    assert DATASET_ENV == "OPENIT_DATASET_DIR"


def test_unset_env_returns_none() -> None:
    assert resolve_dataset_dir({}) is None


def test_empty_env_returns_none() -> None:
    assert resolve_dataset_dir({DATASET_ENV: ""}) is None


def test_nonexistent_dir_returns_none(tmp_path: Path) -> None:
    assert resolve_dataset_dir({DATASET_ENV: str(tmp_path / "nope")}) is None


def test_complete_dir_is_returned(tmp_path: Path) -> None:
    root = _make_dataset(tmp_path)
    assert resolve_dataset_dir({DATASET_ENV: str(root)}) == root


def test_missing_files_are_all_named(tmp_path: Path) -> None:
    root = _make_dataset(tmp_path, files=DATASET_FILES[1:-1])
    with pytest.raises(MissingDatasetFilesError) as excinfo:
        resolve_dataset_dir({DATASET_ENV: str(root)})
    message = str(excinfo.value)
    assert "lora_a_train.jsonl" in message
    assert "lora_b_test.jsonl" in message


@pytest.mark.dataset
def test_dataset_marker_is_registered() -> None:
    # --strict-markers 아래에서 마커가 등록되지 않았으면 수집 단계에서 실패한다.
    assert True
```

- [ ] **Step 2: 시험이 실패하는지 확인한다**

Run: `uv run pytest tests/support/test_dataset.py -v`
Expected: FAIL. 수집 오류 `ModuleNotFoundError: No module named 'tests.support.dataset'`. 또는 마커를 등록하지 않았으면 `'dataset' not found in markers`.

- [ ] **Step 3: `tests/support/dataset.py`, `tests/conftest.py`, 마커 등록을 구현한다**

마커는 `pyproject.toml`의 `markers = ["dataset: needs OPENIT_DATASET_DIR training data", "integration: needs containers or other heavy external services", "e2e: full-flow tests"]`로 등록한다.

- [ ] **Step 4: 실제 학습 데이터로 픽스처를 확인한다**

`tests/support/test_dataset.py`에 아래 시험을 더한다.

```python
@pytest.mark.dataset
def test_dataset_dir_fixture_points_at_complete_dataset(dataset_dir: Path) -> None:
    for name in DATASET_FILES:
        assert (dataset_dir / name).is_file()
```

Run: `uv run pytest tests/support/test_dataset.py -v -rs`
Expected: 환경 변수 없이 돌리면 이 시험은 SKIPPED이고 사유에 `OPENIT_DATASET_DIR`가 보인다. 나머지는 PASS.
Run: `OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118 uv run pytest tests/support/test_dataset.py -v`
Expected: 모두 PASS. 이 명령의 경로는 셸에서만 쓰고 코드에 적지 않는다.

- [ ] **Step 5: 전체 검사를 확인한다**

Run: `uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports`
Expected: 모두 통과.

- [ ] **Step 6: `CLAUDE.md`의 Testing 절에 한 줄 더한다**

`Dataset-backed tests read OPENIT_DATASET_DIR and skip when it is unset; select heavy tests with -m dataset|integration|e2e and run them one at a time.`

- [ ] **Step 7: 커밋한다**

```bash
git add tests pyproject.toml CLAUDE.md
git commit -m "Add dataset test support and pytest markers"
```
