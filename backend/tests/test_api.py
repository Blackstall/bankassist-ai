import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import make_service


@pytest.fixture
def client(settings):
    svc = make_service(settings)
    with TestClient(create_app(service=svc, settings=settings)) as c:
        yield c


def test_health_and_config(client):
    assert client.get("/api/health").json()["status"] == "ok"
    cfg = client.get("/api/config").json()
    assert cfg["mode"] == "extractive" and len(cfg["sample_questions"]) >= 5


def test_seed_documents_listed(client):
    docs = client.get("/api/documents").json()
    names = {d["filename"] for d in docs}
    assert "fraud-escalation-procedure.md" in names
    assert "business-email-compromise-advisory.pdf" in names
    assert all(d["origin"] == "seed" for d in docs)


def test_chat_conversation_history_and_feedback(client):
    r = client.post("/api/chat", json={"question": "What is the minimum amount for a bank guarantee?"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "answered" and body["citations"]
    assert body["total_ms"] >= body["retrieval_ms"] >= 0

    r2 = client.post("/api/chat", json={"question": "Can it be cancelled early?", "conversation_id": body["conversation_id"]})
    assert r2.json()["conversation_id"] == body["conversation_id"]

    conv = client.get(f"/api/conversations/{body['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]

    assert client.post("/api/feedback", json={"message_id": body["message_id"], "rating": 1}).status_code == 200
    assert client.post("/api/feedback", json={"message_id": body["message_id"], "rating": 0}).status_code == 422
    assert client.post("/api/feedback", json={"message_id": "msg_missing", "rating": 1}).status_code == 404
    m = client.get("/api/metrics").json()
    assert m["questions"] == 2 and m["feedback"]["positive"] == 1
    assert m["latency_ms"]["total_p50"] is not None


def test_input_validation(client):
    assert client.post("/api/chat", json={"question": ""}).status_code == 422
    assert client.post("/api/chat", json={"question": "x" * 1500}).status_code == 422
    assert client.post("/api/chat", json={"question": "hi", "conversation_id": "conv_nope"}).status_code == 404


def test_upload_query_delete_and_reset(client):
    doc = b"# Treasury Desk Guide\n\n## Dealing limits\nThe overnight FX dealing limit for junior dealers is RM 2,000,000.\n"
    r = client.post("/api/documents", files={"file": ("treasury.md", doc, "text/markdown")})
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    # duplicate content is rejected
    assert client.post("/api/documents", files={"file": ("copy.md", doc, "text/markdown")}).status_code == 422
    # unsupported type is rejected
    assert client.post("/api/documents", files={"file": ("a.exe", b"MZ", "application/octet-stream")}).status_code == 422

    ans = client.post("/api/chat", json={"question": "What is the overnight FX dealing limit for junior dealers?"}).json()
    assert ans["citations"][0]["filename"] == "treasury.md"

    seed_id = next(d["id"] for d in client.get("/api/documents").json() if d["origin"] == "seed")
    assert client.delete(f"/api/documents/{seed_id}").status_code == 403
    assert client.delete(f"/api/documents/{doc_id}").status_code == 200

    client.post("/api/documents", files={"file": ("treasury.md", doc, "text/markdown")})
    reset = client.post("/api/reset").json()
    assert reset["removed_uploads"] == 1 and reset["removed_conversations"] >= 1
    assert all(d["origin"] == "seed" for d in client.get("/api/documents").json())


def test_audit_log_records_events_and_is_append_only(client, settings):
    client.post("/api/chat", json={"question": "What is tipping-off?"}, headers={"X-Demo-User": "analyst.01"})
    events = client.get("/api/audit").json()
    chat = next(e for e in events if e["event"] == "chat.answered")
    assert chat["actor"] == "analyst.01" and chat["details"]["question"] == "What is tipping-off?"
    conn = sqlite3.connect(settings.db_path)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM audit_log")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE audit_log SET actor = 'x'")


def test_rate_limit(client):
    codes = [client.post("/api/chat", json={"question": "What is tipping-off?"}).status_code for _ in range(22)]
    assert codes.count(429) >= 1
