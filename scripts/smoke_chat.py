"""Quick smoke: login, conversations validation, short chat stream."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key] = value
    return out


def main() -> int:
    env = load_env()
    login = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                "http://127.0.0.1:3100/api/auth/login",
                data=json.dumps(
                    {"username": env["ADMIN_USERNAME"], "password": env["ADMIN_PASSWORD"]}
                ).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=30,
        ).read()
    )
    token = login["accessToken"]
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    req = urllib.request.Request("http://127.0.0.1:3100/api/conversations", headers=auth)
    try:
        urllib.request.urlopen(req, timeout=15)
        print("list_no_kb: unexpected 200")
        return 1
    except urllib.error.HTTPError as error:
        body = error.read()[:200].decode("utf-8", "replace")
        print(f"list_no_kb: {error.code} {body}")
        if error.code != 400:
            return 1

    kbs = json.loads(
        urllib.request.urlopen(
            urllib.request.Request("http://127.0.0.1:3100/api/knowledge-bases", headers=auth),
            timeout=15,
        ).read()
    )
    kb = kbs[0]["id"]
    listed = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                f"http://127.0.0.1:3100/api/conversations?knowledgeBaseId={kb}",
                headers=auth,
            ),
            timeout=15,
        ).read()
    )
    print(f"list_ok: {len(listed)}")

    created = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                "http://127.0.0.1:3100/api/conversations",
                data=json.dumps({"knowledgeBaseId": kb}).encode(),
                headers=auth,
                method="POST",
            ),
            timeout=15,
        ).read()
    )
    cid = created["id"]
    print(f"created: {cid}")

    req = urllib.request.Request(
        f"http://127.0.0.1:3100/api/conversations/{cid}/messages",
        data=json.dumps({"content": "用一句话概括这个知识库。"}).encode(),
        headers={**auth, "Accept": "application/x-ndjson"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        text = resp.read().decode("utf-8", "replace")
    events = [json.loads(line) for line in text.splitlines() if line.strip()]
    types = [item.get("type") for item in events]
    print(f"chat_events: {len(events)} types={types}")
    errors = [item for item in events if item.get("type") == "error"]
    done = [item for item in events if item.get("type") == "done"]
    if errors:
        print("error:", errors[0])
        return 1
    if not done:
        print("missing done event")
        return 1
    answer = ((done[0].get("message") or {}).get("content") or "")[:200]
    print("answer:", answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
