# SW403 Individual Assignment — Local SWE Agent Evaluation

**Student:** Ahmed Elrashidy  
**University ID:** `202202168`  
**Course:** SW403 — Fall 2026, Zewail City of Science and Technology  
**Repository:** `AhmedElrashidy11/swe-agent-eval-202202168`

This repository benchmarks and evaluates a locally hosted autonomous software engineering agent (**OpenHands `CodeActAgent`** + **Ollama `swe-qwen-16k:latest`**) on consumer laptop hardware across 4 SWE-bench Lite issues and 4 real-world pull requests from `pydantic/pydantic-settings`.

---

## Architecture & Environment

- **Host / OS:** Windows with WSL2 (Ubuntu), Docker Engine running inside Linux
- **Hardware:** NVIDIA GeForce RTX 3050 Laptop GPU (8 GB VRAM)
- **LLM Backend:** Ollama on Windows (`http://$WIN_IP:11434/v1`) serving `swe-qwen-16k:latest` (`qwen2.5-coder:7b` with 16K context)
- **Agent Framework:** OpenHands (`CodeActAgent`, `RUNTIME=local`, `ENABLE_BROWSER=false`)
- **Iteration Cap:** `-i 12` (configured in `harness/run_eval.py`)

### Key Harness Fixes
1. Added `git` and `tmux` to the custom OpenHands Docker image (`harness/Dockerfile`).
2. Configured `RUNTIME=local`, `SANDBOX_LOCAL_RUNTIME_URL=http://localhost`, `ENABLE_BROWSER=false`, and dynamic `$WIN_IP` resolution in `harness/docker-compose.yml`.
3. Patched `openhands/llm/fn_call_converter.py` to bypass strict `security_risk` validation errors emitted by the 7B model.
4. Lowered the hardcoded `-i 30` flag in `harness/run_eval.py` to `-i 12` to bound runtime on laptop hardware.

---

## Assigned Instances (8 Total)

| Track | Instance ID | Baseline Time (s) | Baseline Result | Intervention Status |
|---|---|---:|---|---|
| SWE-bench Lite | `django__django-14999` | 1421.15 | `empty_patch` (loop error) | Partial: `grep` + `sed` ok; halted (timeout) |
| SWE-bench Lite | `psf__requests-1963` | 812.35 | `empty_patch` | Not completed (run halted) |
| SWE-bench Lite | `django__django-16595` | 676.80 | `empty_patch` | Not completed (run halted) |
| SWE-bench Lite | `pylint-dev__pylint-7080` | 85.03 | `empty_patch` | Not completed (run halted) |
| Live PR | `pydantic__pydantic-settings-1128` | 958.51 | `empty_patch` (read loop) | Not completed (run halted) |
| Live PR | `pydantic__pydantic-settings-1109` | 887.01 | `empty_patch` | Not completed (run halted) |
| Live PR | `pydantic__pydantic-settings-1096` | — | `empty_patch` (hit cap 12) | Not completed (run halted) |
| Live PR | `pydantic__pydantic-settings-1093` | — | `empty_patch` (stopped) | Not completed (run halted) |

---

## Summary of Findings

### Baseline (`0 / 8` Resolved)
All 8 baseline instances produced `0 bytes` patches (`empty_patch`). Inspecting `agent_stdout.log` revealed three recurring failure modes:
1. **Output-clipping & read loops:** When `str_replace_editor` truncated large files (e.g., `pydantic_settings/main.py`, `django/db/migrations/operations/models.py`), the 7B model repeatedly re-read the entire file or repeated the same `grep -n` command.
2. **Malformed tool calls:** Occasional omission of required parameters (`command` in `execute_bash`, `old_str`/`new_str` in `str_replace_editor`), triggering `ErrorObservation` and `AgentStuckInLoopError`.
3. **Iteration-cap exhaustion:** Runs that avoided immediate loop detection reached `-i 12` before applying a source edit.

### Intervention (Prompt Engineering)
A 5-rule workflow prompt was added to `harness/run_eval.py` for `--split intervention` (never read full large files, use `grep -rn` then `sed -n 'START,ENDp'`, no repeated commands, exact `old_str`/`new_str` or Python fallback, minimal fix and verify once).

- On `django__django-14999`, the agent immediately executed `grep -rn "RenameModel" .` followed by `sed -n '500,550p' ./django/db/migrations/operations/models.py`, avoiding the baseline read loop.
- The full 8-instance intervention batch was halted early after encountering 30-minute `litellm.Timeout: APITimeoutError` retries on the RTX 3050 (8 GB VRAM). No full comparative pass rate is claimed.

---

## Repository Structure

```text
swe-agent-eval-202202168/
├── harness/
│   ├── Dockerfile              # Custom OpenHands image (git, tmux, fn_call_converter patch)
│   ├── docker-compose.yml      # RUNTIME=local, dynamic $WIN_IP Ollama setup
│   └── run_eval.py             # Evaluation runner (baseline + intervention prompts, -i 12)
├── results/
│   ├── baseline/               # Logs, prompt.txt, and eval_summary.json for all 8 instances
│   └── intervention/           # Partial intervention log (django__django-14999)
├── report/
│   └── report.md               # Detailed evaluation report & failure mode analysis
└── README.md
```

---

## How to Run (WSL2)

```bash
source .venv/bin/activate
WIN_IP=$(ip route show | grep -i default | awk '{ print $3}')

# Baseline run
python harness/run_eval.py --mode all --split baseline --base-url "http://$WIN_IP:11434/v1"

# Intervention run
python harness/run_eval.py --mode all --split intervention --base-url "http://$WIN_IP:11434/v1"
```

Monitor the active log in a second terminal:
```bash
tail -f "$(ls -t results/baseline/*/agent_stdout.log | head -n 1)"
```
