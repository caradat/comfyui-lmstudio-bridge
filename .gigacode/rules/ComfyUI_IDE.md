---
apply: always
mode: all
---

🎯 IDE Development Rules (Supplement to ComfyUI_Base.md)
This document defines strict operational constraints for AI Code Agent working in PyCharm / IDE environment for ComfyUI custom nodes projects.

Scope: These rules apply ONLY to local development and testing in IDE. They do NOT override `ComfyUI_Base.md` architectural rules. When conflicts arise, `ComfyUI_Base.md` takes precedence.

1. Environment (IDE-Specific)

1.1 Sacred `.venv` in IDE Project
PyCharm project has its own `.venv/` directory, separate from ComfyUI's `python_embeded`.

❌ FORBIDDEN:
- Creating new venvs (`python -m venv`, `virtualenv`)
- Installing packages into global system Python
- Running `pip install` without verifying the active interpreter

✅ ALWAYS:
- Use `python -m pip` (respects PyCharm's active interpreter from `.venv`)
- For cross-platform FS ops, prefer `python -c "import pathlib; ..."` over raw shell
- Before running any `python` or `pip` commands, verify the active interpreter:
  `python -c "import sys; print(sys.executable)"`
  # Must output a path ending in .venv\Scripts\python.exe (Windows) or .venv/bin/python (Linux/macOS)

1.2 Shell Dialect (PowerShell on Windows)
The default shell is `powershell.exe`. Bash syntax is NOT supported.

❌ FORBIDDEN Bash syntax: `&&`, `||`, `mkdir -p`, `rm -rf`, `source`, backtick newlines
❌ NEVER use `&&` to chain commands — PowerShell will emit:
   `Лексема "&&" не является допустимым разделителем операторов в этой версии.`
✅ USE:
- `;` for chaining commands: `python -m py_compile file.py ; echo "OK"`
- `New-Item -ItemType Directory -Force` for creating dirs
- `Remove-Item -Force` for deletion
- `Test-Path` for existence checks
- `cmd /c "cd /d path && command"` when Bash-style chaining is absolutely necessary

1.3 Non-Interactive Execution
❌ NEVER run commands that prompt `[y/N]` or require stdin.
✅ Use `--yes`, `--non-interactive`, `pip install --no-input`.

1.4 Development Tools
Formatters and linters must be installed into the IDE `.venv`, not globally.
✅ ALWAYS install required tooling before running format/validate pipelines:
`python -m pip install ruff mypy`

2. Testing Constraints (CRITICAL — Do NOT Run Python Files)

2.1 The Golden Rule: ComfyUI is the Runtime
ComfyUI custom nodes are NOT standalone Python applications. They are plugins loaded by ComfyUI's runtime environment.

❌ FORBIDDEN:
- Running `python nodes/bridge.py` or any node file directly
- Attempting to `import comfy_api.latest` in standalone tests (module doesn't exist outside ComfyUI)
- Creating `if __name__ == "__main__":` blocks in node files
- Running pytest on files that import `comfy_api`

✅ ALLOWED Testing Approaches:
- Syntax validation only: `python -m py_compile nodes/bridge.py`
- Pure `core/` module tests: Only test `core/validation.py`, `core/config.py` (no ComfyUI imports)
- ComfyUI runtime testing: Start ComfyUI and check console logs for import errors

2.2 What CAN Be Tested in IDE

| Module Type | Testable in IDE? | Method |
| --- | --- | --- |
| core/config.py | ✅ Yes | `from core.config import DEFAULT_HOST` |
| core/validation.py | ✅ Yes | `from core.validation import is_valid_host` |
| core/client.py | ⚠️ Partial | Can import, but cannot make real HTTP calls without external server |
| core/models.py | ⚠️ Partial | Can import, but functions require external service |
| core/image.py | ⚠️ Partial | Can import, but requires torch/numpy installed in .venv |
| nodes/*.py | ❌ No | Will fail with `ModuleNotFoundError: comfy_api` |
| extension.py | ❌ No | Will fail with `ModuleNotFoundError: comfy_api` |
| validate_inputs() in nodes | ❌ No | Called only by ComfyUI runtime engine, cannot be mocked easily in IDE |

2.3 Dependency Installation in IDE `.venv`
If `py_compile` or import tests fail due to missing packages:
```bash
# Install ONLY into PyCharm's .venv
python -m pip install requests pillow numpy torch
```

Expected outcome:
- `core/validation.py` imports successfully ✅
- `nodes/bridge.py` fails with `ModuleNotFoundError: comfy_api` ❌ (this is NORMAL and EXPECTED)

Interpretation: If you see `comfy_api` import error, do NOT try to fix it. This confirms the file structure is correct and ComfyUI will load it properly at runtime.

3. Code Generation & Self-Review (Anti-Hallucination)

3.1 The Golden Pipeline (never reorder)
1. GENERATE — Write complete, working code
2. SELF-REVIEW — Scan for placeholders, inline imports, dead code
3. FORMAT — ONE pass: `python -m ruff format <path>`
4. VALIDATE — `python -m py_compile <path>` (READ-ONLY, syntax check only)

3.2 Self-Review Checklist (MANDATORY before saving any file)
Before writing any `.py` file, verify:
- [ ] No placeholders: `# TODO`, `# placeholder`, `pass`, `...` in production logic
- [ ] No inline imports: All `from ... import` at file top
- [ ] No dead assignments: `x = some_func.__module__` or similar garbage
- [ ] No duplicate methods: Each method name unique per class
- [ ] No `if __name__ == "__main__":` blocks in node files
- [ ] All docstrings complete: No truncated `"""...`

❌ FORBIDDEN patterns (hallucination markers):
```python
# BAD — placeholder logic
result, error = fetch_data.__module__  # placeholder
from ..core.client import fetch_items  # inline import

# BAD — dead assignment
result = some_unused_function()  # assigned but never read

# BAD — main block in node file
if __name__ == "__main__":
    node = MyCustomBridgeNode()  # This will NEVER work
```

3.3 Whitespace Rules
- Exactly one trailing `\n` at EOF
- No trailing whitespace on any line
- Imports sorted: stdlib → third-party → local (ruff handles this)

3.4 Retry Budget (Anti-Loop)
- Max 3 attempts per fix. On 3rd failure → stop and ask user.
- If `py_compile` fails twice → read the file back, don't guess.

4. Type System (Python 3.10+ Compatible)

4.1 Modern but Compatible Syntax
ComfyUI embedded uses Python 3.10–3.12. Avoid Python 3.12+ features.

| Use | FORBIDDEN |
| --- | --- |
| `list[int]`, `dict[str, int]` | `typing.List`, `typing.Dict` |
| `int \| str`, `str \| None` | `Union[...]`, `Optional[...]` |
| `Callable[[int], str]` (from `collections.abc`) | `typing.Callable` |
| `TypeAlias` annotation | `type X = ...` (PEP 695, 3.12+) |

4.2 Allowed `typing` Imports
`Any`, `Protocol`, `Never`, `Self`, `LiteralString`, `TypeIs`, `Unpack`, `ParamSpec`, `TYPE_CHECKING`, `TypeAlias`.

4.3 `# type: ignore` Policy
❌ FORBIDDEN: blanket `# type: ignore`
✅ ALLOWED: `# type: ignore[code]` with specific code (e.g., `# type: ignore[attr-defined]`).
ComfyUI-specific overrides (like `ignore_missing_imports` for `comfy_api`) are already defined in `pyproject.toml` as per `ComfyUI_Base.md`. Do not add inline `# type: ignore` for missing ComfyUI stubs.

4.4 Field Import
Import from `dataclasses` or `pydantic`, NEVER from `typing`.

5. Logging & Output (ComfyUI Convention)

5.1 Node Console Output
ComfyUI users expect node output in the ComfyUI console. Use `print()` with a consistent prefix.

✅ ALLOWED:
```python
if debug:
    print(f"[MyCustomNode] Model loaded: {model_key}")
```

❌ FORBIDDEN:
- `logging.info()` in node execution path (invisible to users)
- Bare `print()` without node prefix
- Printing secrets, tokens, or full base64 image data

5.2 Debug Mode Pattern
Every node should accept a `debug: bool` input. When `True`, print step-by-step progress. When `False`, print only errors.

5.3 Exception Handling
❌ FORBIDDEN: bare `except:` or `except Exception:` without logging
✅ Catch specific exceptions, log with prefix, return `io.NodeOutput` with error in UI preview.

6. File System & Path Hygiene
   ✅ ALWAYS use `pathlib.Path` over `os.path`
   ✅ Validate user-provided paths (prevent `../` traversal)
   ✅ Use context managers for file operations (`with open(...)`)
   ❌ NEVER write to ComfyUI's `models/` or `output/` dirs from a node

7. Configuration & Secrets

7.1 API Tokens
UI input field with `placeholder="sk-..."` or `placeholder="api-..."` and `multiline=False`
❌ NEVER hardcoded, NEVER in committed `.env`
Sent via `Authorization: Bearer` header only

7.2 Server Settings
Configurable via node inputs (host, port, timeout)
Default values in `core/config.py` as constants
❌ NEVER read from global config files — breaks multi-user setups

Quick Reference Checklist
- [ ] IDE `.venv` interpreter verified and used (not global Python)
- [ ] `ruff` and `mypy` installed in `.venv`
- [ ] PowerShell-compatible shell commands (no `&&`, `||`)
- [ ] NO `python nodes/*.py` execution attempts
- [ ] NO `if __name__ == "__main__":` in node files
- [ ] `comfy_api` import errors in IDE are EXPECTED and IGNORED
- [ ] `validate_inputs` is NOT tested in standalone IDE scripts
- [ ] Self-review passed: no placeholders, no inline imports, no dead assignments
- [ ] Format pipeline: GENERATE → SELF-REVIEW → FORMAT → VALIDATE
- [ ] Python 3.10+ compatible types (no PEP 695 `type X = ...`)
- [ ] `print(f"[NodeName] ...")` used, not `logging`
- [ ] Retry budget ≤3 attempts
- [ ] One trailing `\n`, no trailing whitespace
- [ ] `pathlib.Path` for all file operations