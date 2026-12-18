import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MANIFESTS_DIR = ROOT_DIR / "manifests"
WORKSPACES_DIR = ROOT_DIR / "workspaces"
RESULTS_DIR = ROOT_DIR / "results"
COMPOSE_FILE = ROOT_DIR / "harness" / "docker-compose.yml"


def load_all_instances():
    instances = []
    bench_file = MANIFESTS_DIR / "assigned_instances.json"
    if bench_file.exists():
        for item in json.loads(bench_file.read_text(encoding="utf-8")):
            item["track"] = "benchmark"
            instances.append(item)

    live_file = MANIFESTS_DIR / "live_repo_manifest.json"
    if live_file.exists():
        live_data = json.loads(live_file.read_text(encoding="utf-8"))
        for item in live_data.get("instances", []):
            item["track"] = "real_world"
            instances.append(item)

    return instances


def prepare_repo(instance, dest_dir: Path):
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    repo_url = f"https://github.com/{instance['repo']}.git"
    subprocess.run(["git", "clone", "--quiet", repo_url, str(dest_dir)], check=True)
    subprocess.run(
        ["git", "-C", str(dest_dir), "checkout", "--quiet", instance["base_commit"]],
        check=True,
    )


def run_agent_on_instance(instance, split: str, model_name: str, base_url: str):
    inst_id = instance["instance_id"]
    out_dir = RESULTS_DIR / split / inst_id
    out_dir.mkdir(parents=True, exist_ok=True)

    ws_dir = WORKSPACES_DIR / inst_id
    print(f"\n[{split.upper()}] Preparing workspace for {inst_id}...")
    prepare_repo(instance, ws_dir)

    prompt_file = out_dir / "prompt.txt"
    if split == "intervention":
        prompt_text = (
            f"You are an autonomous software engineering agent. Resolve the issue in /workspace/{inst_id}.\n"
            f"STRICT WORKFLOW RULES (to avoid loops and errors):\n"
            f"1. NEVER read a full large file with str_replace_editor. Use execute_bash with `grep -rn` to find the file and line number first.\n"
            f"2. After finding line numbers, view only the relevant section using `sed -n 'START,ENDp' <file>` via execute_bash.\n"
            f"3. Do NOT repeat the exact same command or file read twice.\n"
            f"4. When editing with str_replace_editor, ALWAYS pass exact `old_str` and `new_str` parameters. If str_replace fails once, apply the edit using a short Python script via execute_bash.\n"
            f"5. Do not modify test files unless required. Make the minimal fix, run the relevant test once, and finish immediately.\n\n"
            f"Issue Description:\n{instance['problem_statement']}"
        )
    else:
        prompt_text = (
            f"You are an autonomous software engineering agent. Resolve the following issue in the repository located at /workspace/{inst_id}.\n"
            f"Explore the codebase, reproduce the issue, implement the fix, and verify with existing tests. Do not modify test files unless required.\n\n"
            f"Issue Description:\n{instance['problem_statement']}"
        )
    prompt_file.write_text(prompt_text, encoding="utf-8")

    env = os.environ.copy()
    env["LLM_MODEL"] = model_name
    env["LLM_BASE_URL"] = base_url

    cmd = [
        "docker", "compose", "-f", str(COMPOSE_FILE),
        "run", "--rm",
        "-e", f"LLM_MODEL={model_name}",
        "-e", f"LLM_BASE_URL={base_url}",
        "-e", f"WORKSPACE_BASE=/workspace/{inst_id}",
        "-e", f"TRAJECTORY_PATH=/results/{split}/{inst_id}/trajectory.json",
        "openhands-eval",
        "-f", f"/results/{split}/{inst_id}/prompt.txt",
        "-d", f"/workspace/{inst_id}",
        "-i", "12",
        "-n", f"{split}_{inst_id}"
    ]

    start_time = time.time()
    log_path = out_dir / "agent_stdout.log"
    with open(log_path, "w", encoding="utf-8") as log_f:
        proc = subprocess.run(cmd, stdout=log_f, stderr=subprocess.STDOUT, env=env)
    wall_time = round(time.time() - start_time, 2)

    # Extract git diff produced by the agent
    diff_res = subprocess.run(
        ["git", "-C", str(ws_dir), "diff"],
        capture_output=True, text=True
    )
    patch_file = out_dir / "patch.diff"
    patch_file.write_text(diff_res.stdout, encoding="utf-8")

    meta = {
        "instance_id": inst_id,
        "track": instance["track"],
        "model": model_name,
        "exit_code": proc.returncode,
        "wall_clock_sec": wall_time,
        "patch_bytes": len(diff_res.stdout),
    }
    (out_dir / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Finished {inst_id} in {wall_time}s | Patch size: {len(diff_res.stdout)} bytes")


def evaluate_patch(instance, split: str):
    inst_id = instance["instance_id"]
    out_dir = RESULTS_DIR / split / inst_id
    patch_file = out_dir / "patch.diff"

    if not patch_file.exists() or patch_file.stat().st_size == 0:
        res = {"instance_id": inst_id, "resolved": False, "reason": "empty_patch"}
        (out_dir / "eval_result.json").write_text(json.dumps(res, indent=2))
        print(f"[EVAL] {inst_id}: FAILED (empty patch)")
        return res

    eval_ws = WORKSPACES_DIR / f"eval_{inst_id}"
    prepare_repo(instance, eval_ws)

    apply_agent = subprocess.run(
        ["git", "-C", str(eval_ws), "apply", str(patch_file)],
        capture_output=True, text=True
    )
    if apply_agent.returncode != 0:
        res = {"instance_id": inst_id, "resolved": False, "reason": "patch_apply_failed", "stderr": apply_agent.stderr}
        (out_dir / "eval_result.json").write_text(json.dumps(res, indent=2))
        print(f"[EVAL] {inst_id}: FAILED (patch apply error)")
        return res

    test_patch_path = out_dir / "hidden_test.patch"
    if instance.get("test_patch"):
        test_patch_path.write_text(instance["test_patch"], encoding="utf-8")
        subprocess.run(["git", "-C", str(eval_ws), "apply", str(test_patch_path)], check=False)
    elif instance.get("patch_url") and instance.get("test_files"):
        diff_txt = subprocess.check_output(["curl", "-sL", instance["patch_url"]], text=True)
        test_patch_path.write_text(diff_txt, encoding="utf-8")
        for tf in instance["test_files"]:
            subprocess.run(
                ["git", "-C", str(eval_ws), "apply", "--include", tf, str(test_patch_path)],
                check=False
            )

    test_targets = " ".join(instance.get("test_files", [])) if instance.get("test_files") else ""
    test_cmd = f"pip install -q -e . && pytest {test_targets}" if instance["track"] == "real_world" else "pytest"
    docker_eval_cmd = [
        "docker", "run", "--rm",
        "-v", f"{eval_ws}:/repo",
        "-w", "/repo",
        "python:3.11-slim",
        "bash", "-c", f"apt-get update -qq && apt-get install -y -qq git >/dev/null && pip install -q pytest && {test_cmd}"
    ]
    eval_proc = subprocess.run(docker_eval_cmd, capture_output=True, text=True)
    (out_dir / "test_output.log").write_text(eval_proc.stdout + "\n" + eval_proc.stderr, encoding="utf-8")

    resolved = eval_proc.returncode == 0
    res = {
        "instance_id": inst_id,
        "track": instance["track"],
        "resolved": resolved,
        "exit_code": eval_proc.returncode
    }
    (out_dir / "eval_result.json").write_text(json.dumps(res, indent=2))
    print(f"[EVAL] {inst_id}: {'RESOLVED' if resolved else 'FAILED'} (exit={eval_proc.returncode})")
    return res


def main():
    parser = argparse.ArgumentParser(description="Automated SWE-Agent Harness & Evaluator")
    parser.add_argument("--mode", choices=["run", "eval", "all"], default="all")
    parser.add_argument("--split", default="baseline", help="Result subfolder (e.g., baseline, intervention)")
    parser.add_argument("--model", default="openai/swe-qwen-16k")
    parser.add_argument("--base-url", default="http://host.docker.internal:11434/v1")
    parser.add_argument("--instance", default=None, help="Run a single specific instance_id")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of instances")
    args = parser.parse_args()

    instances = load_all_instances()
    if args.instance:
        instances = [i for i in instances if i["instance_id"] == args.instance]
    if args.limit:
        instances = instances[:args.limit]

    print(f"Loaded {len(instances)} instances for split='{args.split}' | mode='{args.mode}'")

    if args.mode in ("run", "all"):
        for inst in instances:
            run_agent_on_instance(inst, args.split, args.model, args.base_url)

    if args.mode in ("eval", "all"):
        summary = []
        for inst in instances:
            summary.append(evaluate_patch(inst, args.split))
        summary_file = RESULTS_DIR / args.split / "eval_summary.json"
        summary_file.write_text(json.dumps(summary, indent=2))
        passed = sum(1 for s in summary if s["resolved"])
        print(f"\n=== SUMMARY ({args.split}): {passed}/{len(summary)} Resolved ===")


if __name__ == "__main__":
    main()
