# SW403 Individual Assignment — Local SWE Agent Evaluation
**Student ID:** 202202168  
**Repository:** `AhmedElrashidy11/swe-agent-eval-202202168`  
**Semester:** Fall 2026 — Zewail City

## 1. Environment & Stack
- **Host / OS:** Windows + WSL2 (Ubuntu), Docker Engine inside Linux
- **Hardware:** NVIDIA RTX 3050 (8GB VRAM) laptop
- **Agent Framework:** OpenHands (`CodeActAgent`, `RUNTIME=local`, `ENABLE_BROWSER=false`)
- **LLM Backend:** Ollama on Windows (`$WIN_IP:11434/v1`) serving `swe-qwen-16k:latest` (`qwen2.5-coder:7b` with 16K context)
- **Assigned Instances (8 total):**
  - **SWE-bench Lite (4):** `django__django-14999`, `psf__requests-1963`, `django__django-16595`, `pylint-dev__pylint-7080`
  - **Real-World PRs (`pydantic/pydantic-settings`, 4):** `pydantic__pydantic-settings-1128`, `pydantic__pydantic-settings-1109`, `pydantic__pydantic-settings-1096`, `pydantic__pydantic-settings-1093`

## 2. Harness Engineering Fixes
1. Added `git` and `tmux` to the custom OpenHands Docker image (`harness/Dockerfile`).
2. Configured `RUNTIME=local`, `SANDBOX_LOCAL_RUNTIME_URL=http://localhost`, and `ENABLE_BROWSER=false` in `harness/docker-compose.yml`.
3. Patched `openhands/llm/fn_call_converter.py` to bypass `security_risk` parameter validation errors emitted by the 7B model.
4. Discovered that `harness/run_eval.py` hardcoded `-i 30` (overriding `MAX_ITERATIONS=12` in `docker-compose.yml`) and lowered it to `-i 12` to bound runtime on laptop hardware.

## 3. Baseline Results (`0 / 8` Resolved)
| Instance | Track | Runtime (s) | Patch Size | Status | Reason |
|---|---|---:|---:|---|---|
| `django__django-14999` | SWE-bench Lite | 1421.15 | 0 bytes | Unresolved | `empty_patch` (`AgentStuckInLoopError`) |
| `psf__requests-1963` | SWE-bench Lite | 812.35 | 0 bytes | Unresolved | `empty_patch` |
| `django__django-16595` | SWE-bench Lite | 676.80 | 0 bytes | Unresolved | `empty_patch` |
| `pylint-dev__pylint-7080` | SWE-bench Lite | 85.03 | 0 bytes | Unresolved | `empty_patch` |
| `pydantic__pydantic-settings-1128` | Live PR | 958.51 | 0 bytes | Unresolved | `empty_patch` (read loop) |
| `pydantic__pydantic-settings-1109` | Live PR | 887.01 | 0 bytes | Unresolved | `empty_patch` |
| `pydantic__pydantic-settings-1096` | Live PR | — | 0 bytes | Unresolved | `empty_patch` (hit `max iteration: 12`) |
| `pydantic__pydantic-settings-1093` | Live PR | — | 0 bytes | Unresolved | `empty_patch` (stopped manually) |

### Key Failure Modes Observed
1. **Output-Clipping & Full-File Read Loops:** When `str_replace_editor` truncated large files (e.g., `pydantic_settings/main.py` and `django/db/migrations/operations/models.py`), `swe-qwen-16k` repeatedly re-read the entire file or re-ran the identical `grep -n` command.
2. **Malformed Tool Calls:** The 7B model occasionally omitted required parameters (`command` in `execute_bash`, `old_str`/`new_str` in `str_replace_editor`), producing `ErrorObservation` or triggering `AgentStuckInLoopError`.
3. **Iteration Cap Exhaustion:** Tasks that avoided immediate loop detection reached the `-i 12` cap before applying a source edit.

## 4. Intervention (Prompt Engineering) & Partial Observation
To address the baseline failure modes without changing the model, `harness/run_eval.py` was patched for `--split intervention` to enforce a strict 5-rule workflow:
1. Never read full large files with `str_replace_editor`; use `grep -rn` first.
2. View only targeted line slices with `sed -n 'START,ENDp'`.
3. Do not repeat the exact same command or file read twice.
4. Always provide exact `old_str` and `new_str` (or fall back to a short Python script via `execute_bash`).
5. Apply the minimal fix, run the relevant test once, and finish.

### Preliminary Observation on `django__django-14999`
- **Behavioral improvement:** Unlike the baseline run (which hit wrong-path reads and repeated `grep`/`str_replace` errors), the intervention agent immediately executed `grep -rn "RenameModel" .` followed by `sed -n '500,550p' ./django/db/migrations/operations/models.py`.
- **Stopping Reason (Hardware/Time Constraint):** The full 8-instance intervention run was halted early after encountering `litellm.Timeout: APITimeoutError` (30-minute retries on `RTX 3050 8GB` VRAM) during `django__django-14999`. Therefore, no full comparative pass-rate (`X/8`) is claimed for the intervention split.

## 5. Artifacts
- `harness/`: `docker-compose.yml`, `Dockerfile`, `run_eval.py` (with baseline + intervention prompts).
- `results/baseline/`: Full logs (`agent_stdout.log`), `prompt.txt`, and `eval_summary.json` for all 8 instances.
- `results/intervention/django__django-14999/`: Partial intervention log showing improved `grep` + `sed` exploration behavior.
