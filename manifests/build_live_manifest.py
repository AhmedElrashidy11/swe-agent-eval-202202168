import json
import subprocess

REPO = "pydantic/pydantic-settings"
PR_NUMBERS = [1128, 1109, 1096, 1093]
OUTPUT_FILE = "manifests/live_repo_manifest.json"

def run_gh(endpoint):
    cmd = ["gh", "api", endpoint]
    res = subprocess.check_output(cmd, text=True)
    return json.loads(res)

def main():
    repo_info = run_gh(f"repos/{REPO}")
    stars = repo_info.get("stargazers_count", 0)
    print(f"Repo: {REPO} | Stars: {stars}")

    instances = []
    for pr_num in PR_NUMBERS:
        pr = run_gh(f"repos/{REPO}/pulls/{pr_num}")
        files = run_gh(f"repos/{REPO}/pulls/{pr_num}/files")
        
        test_files = [f["filename"] for f in files if "test" in f["filename"].lower()]
        code_files = [f["filename"] for f in files if "test" not in f["filename"].lower()]
        
        # Base SHA of the PR (parent commit before PR changes)
        base_commit = pr["base"]["sha"]
        # Note: if PR was merged via squash/rebase, merge_commit_sha's parent is the exact pre-merge commit
        merge_sha = pr.get("merge_commit_sha")
        if merge_sha:
            commit_data = run_gh(f"repos/{REPO}/commits/{merge_sha}")
            if commit_data.get("parents"):
                base_commit = commit_data["parents"][0]["sha"]

        title = pr.get("title", "")
        body = pr.get("body") or ""
        problem_statement = f"{title}\n\n{body}".strip()

        print(f"PR #{pr_num}: base_commit={base_commit[:8]} | tests={test_files}")

        instances.append({
            "instance_id": f"pydantic__pydantic-settings-{pr_num}",
            "repo": REPO,
            "pr_number": pr_num,
            "pr_url": pr["html_url"],
            "merge_date": pr["merged_at"],
            "base_commit": base_commit,
            "problem_statement": problem_statement,
            "test_files": test_files,
            "modified_files": code_files,
            "patch_url": pr["diff_url"]
        })

    manifest = {
        "repository_url": f"https://github.com/{REPO}",
        "stars_count": stars,
        "test_framework": "pytest",
        "instances": instances
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nSuccessfully generated {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
