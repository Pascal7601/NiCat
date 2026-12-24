"""Run only against the disposable local stack from the Compose CI check."""
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from .synthetic_documents import make_image_only_pdf, make_text_pdf

origin = "http://localhost:" + os.getenv("NICAT_WEB_PORT", "3000")
student = {"email": "student@example.test", "password": os.environ["NICAT_SMOKE_PASSWORD"]}


def request(client, method, path, **kwargs):
    response = client.request(method, "/api/" + path, **kwargs)
    response.raise_for_status()
    return response.json()


def history(client):
    return request(client, "GET", "nicat/document-intake")["items"]


def upload(client, name, content):
    programme = request(client, "GET", "nicat/document-intake/programmes")["items"][0]["id"]
    unit = request(client, "GET", f"nicat/document-intake/programmes/{programme}/units")["items"][0]["id"]
    request(client, "POST", "nicat/document-upload", files={"file": (name, content)}, data={
        "programme_id": programme, "unit_id": unit, "title": "Synthetic study notes " + name,
        "document_type": "original_notes", "rights_basis": "own_work", "author_or_owner": "Test student",
        "permit_question_generation": "true", "ai_consent_provider": "mock",
    })


def wait_for_uploads(client, count, state):
    for _ in range(90):
        items = history(client)
        if len(items) == count and all(item["question_status"] == state for item in items):
            assert all(item["scan_state"] == "clean" and item["extraction_state"] == "done"
                       and item["question_counts"]["pending"] == 5 for item in items)
            return
        time.sleep(2)
    raise RuntimeError("Uploads did not reach review. Check worker and scanner logs.")


def check(client, phase):
    if phase == "start":
        request(client, "POST", "auth/register", json=student)
    request(client, "POST", "auth/login", json=student)
    request(client, "GET", "nicat/me")
    if phase == "start":
        units = request(client, "GET", "nicat/practice/catalogue")["units"]
        assert len(units) == 1 and units[0]["count"] == 2
        attempt = request(client, "POST", "nicat/practice/sessions", json={"unit_id": units[0]["id"], "count": 2})
        question = attempt["questions"][0]
        request(client, "PUT", f"nicat/attempts/{attempt['id']}/responses/{question['id']}",
                json={"selected_option_id": question["options"][0]["id"]})
        upload(client, "notes.txt", b"Describe the role of queues and stacks in computer science. " * 4)
        upload(client, "notes.pdf", make_text_pdf())
        wait_for_uploads(client, 2, "review")
    elif phase == "outage":
        with TemporaryDirectory() as tmp:
            upload(client, "scan.pdf", make_image_only_pdf(Path(tmp) / "scan.pdf").read_bytes())
        for _ in range(40):
            if any(item["scan_state"] == "error" and not item["question_counts"] for item in history(client)):
                return
            time.sleep(2)
        raise RuntimeError("Expected scanning to fail closed")
    elif phase == "recover":
        wait_for_uploads(client, 3, "review")
        attempts = request(client, "GET", "nicat/me/attempts")
        assert len(attempts) == 1
        detail = request(client, "GET", "nicat/attempts/" + attempts[0]["id"])
        assert detail["questions"][0]["response"]["selected_option_id"]
    else:
        raise ValueError("Unknown smoke check")


if __name__ == "__main__":
    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=90, trust_env=False) as session:
        check(session, sys.argv[1])
    print(f"Compose smoke check passed ({sys.argv[1]})")
