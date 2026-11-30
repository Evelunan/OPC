"""Run a real PRD task through the HTTP API in separate checkpointed steps."""

import argparse
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402


def wait_for(client: TestClient, task_id: str, targets: set[str], seconds: int) -> dict:
    deadline = time.monotonic() + seconds
    last = ""
    while time.monotonic() < deadline:
        response = client.get(f"/api/tasks/{task_id}")
        response.raise_for_status()
        task = response.json()
        if task["status"] != last:
            last = task["status"]
            print(f"Status: {last}", flush=True)
        if last in targets or last == "failed":
            return task
        time.sleep(2)
    raise TimeoutError(f"Task did not reach {targets} within {seconds}s")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["create", "scope", "architecture", "status"])
    parser.add_argument("--file", type=Path)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--task-id")
    parser.add_argument("--features", nargs="*", default=[])
    parser.add_argument("--wait", type=int, default=900)
    args = parser.parse_args()
    with TestClient(app) as client:
        if args.action == "create":
            if not args.file:
                parser.error("--file is required for create")
            with args.file.open("rb") as input_file:
                response = client.post(
                    "/api/tasks",
                    data={"selected_model": args.model},
                    files={"file": (args.file.name, input_file)},
                )
            response.raise_for_status()
            task_id = response.json()["task_id"]
            print(f"Task ID: {task_id}", flush=True)
            task = wait_for(client, task_id, {"waiting_scope_approval"}, args.wait)
        else:
            if not args.task_id:
                parser.error("--task-id is required")
            task_id = args.task_id
            if args.action == "scope":
                response = client.post(
                    f"/api/tasks/{task_id}/approve-scope",
                    json={"selected_feature_ids": args.features, "notes": ""},
                )
                response.raise_for_status()
                task = wait_for(client, task_id, {"waiting_architecture_approval"}, args.wait)
            elif args.action == "architecture":
                current = client.get(f"/api/tasks/{task_id}").json()
                response = client.post(
                    f"/api/tasks/{task_id}/approve-architecture",
                    json={"architecture_ir": current["snapshot"]["architecture_ir"]},
                )
                response.raise_for_status()
                task = wait_for(client, task_id, {"completed"}, args.wait)
            else:
                task = client.get(f"/api/tasks/{task_id}").json()
        print(f"Final status: {task['status']}")
        snapshot = task["snapshot"]
        if task["status"] == "waiting_scope_approval":
            for module in snapshot["analyzed"]["modules"]:
                print(f"{module['id']}: {module['name']}")
                for feature in module["features"]:
                    print(f"  {feature['id']}: {feature['name']}")
        elif task["status"] == "waiting_architecture_approval":
            print(f"Stack: {snapshot['architecture_ir']['chosen_stack']['name']}")
            print(f"Placeholders: {[item['name'] for item in snapshot['stub_entities']]}")
        else:
            print(f"Verification: {snapshot.get('verification_summary', {}).get('passed')}")
            print(f"Deliverable: {snapshot.get('deliverable_zip_path')}")


if __name__ == "__main__":
    main()
