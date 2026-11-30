"""Checks for the restricted-runtime file-bundle fallback."""

import json

from app.agent.coding_adapter import CodexCliAdapter


def test_extract_file_bundle_from_codex_event() -> None:
    bundle = {"files": [{"path": "app/main.py", "content": "print('ok')\n"}]}
    output = "\n".join(
        [
            json.dumps({"type": "thread.started"}),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": json.dumps(bundle)},
                }
            ),
            json.dumps({"type": "turn.completed"}),
        ]
    )
    assert CodexCliAdapter._extract_bundle(output) == {"app/main.py": "print('ok')\n"}


def test_reject_duplicate_file_bundle_paths() -> None:
    bundle = {"files": [{"path": "a", "content": "one"}, {"path": "a", "content": "two"}]}
    output = json.dumps(
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(bundle)}}
    )
    assert CodexCliAdapter._extract_bundle(output) == {}
