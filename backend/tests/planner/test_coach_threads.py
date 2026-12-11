"""Coach conversations: each chat is a thread; the page lists past ones and can start a new one."""

from app.coach import service
from tests.resume.conftest import auth


def ask(client, content, thread_id=None, user="user-a"):
    body = {"content": content, **({"thread_id": thread_id} if thread_id else {})}
    resp = client.post("/api/v2/coach/messages", json=body, headers=auth(user))
    assert resp.status_code == 200, resp.json()
    return resp.json()


def test_new_chat_continue_and_history(client):
    first = ask(client, "How do I start preparing for placements?")
    ask(client, "And how many hours a day?", first["thread_id"])
    second = ask(client, "What should my resume show?")                      # no thread_id: a new chat
    assert second["thread_id"] != first["thread_id"]

    threads = client.get("/api/v2/coach/threads", headers=auth()).json()
    assert [t["id"] for t in threads] == [second["thread_id"], first["thread_id"]]   # newest first
    assert threads[1]["title"] == "How do I start preparing for placements?" and threads[1]["messages"] == 4

    latest = client.get("/api/v2/coach/messages", headers=auth()).json()        # default: the latest chat
    assert [m["content"] for m in latest if m["role"] == "user"] == ["What should my resume show?"]
    older = client.get(f"/api/v2/coach/messages?thread_id={first['thread_id']}", headers=auth()).json()
    assert len(older) == 4 and all(m["thread_id"] == first["thread_id"] for m in older)


def test_history_sent_to_the_coach_is_only_this_conversation(client, monkeypatch):
    seen = []
    real = service.get_llm

    def spy(db, user_id):
        llm = real(db, user_id)
        original = llm.structured
        llm.structured = lambda name, schema, variables, **k: (seen.append(variables["history"]),
                                                                original(name, schema, variables, **k))[1]
        return llm
    monkeypatch.setattr(service, "get_llm", spy)
    first = ask(client, "Question about DSA")
    ask(client, "Unrelated question about HR rounds")
    ask(client, "Follow-up on DSA", first["thread_id"])
    assert "DSA" in seen[-1] and "HR rounds" not in seen[-1]


def test_delete_one_conversation_and_other_users_never_see_them(client):
    keep = ask(client, "Keep this")
    drop = ask(client, "Drop this")
    assert client.get("/api/v2/coach/threads", headers=auth("user-b")).json() == []
    assert client.delete(f"/api/v2/coach/threads/{drop['thread_id']}", headers=auth()).status_code == 204
    assert [t["id"] for t in client.get("/api/v2/coach/threads", headers=auth()).json()] == [keep["thread_id"]]


def test_messages_from_before_conversations_form_one_chat(client, db):
    db.insert("coach_messages", "user-a", {"role": "user", "content": "Old question", "actions": []})
    db.insert("coach_messages", "user-a", {"role": "assistant", "content": "Old answer", "actions": []})
    threads = client.get("/api/v2/coach/threads", headers=auth()).json()
    assert threads == [{"id": "main", "title": "Old question", "updated_at": threads[0]["updated_at"], "messages": 2}]
    reply = ask(client, "Continue the old chat", "main")
    assert reply["thread_id"] == "main"
    assert len(client.get("/api/v2/coach/messages?thread_id=main", headers=auth()).json()) == 4


def test_without_the_migration_there_is_one_conversation(client, monkeypatch):
    monkeypatch.setattr(service, "threads_supported", lambda db, user_id: False)
    first = ask(client, "One")
    second = ask(client, "Two")
    assert first["thread_id"] == second["thread_id"] == "main"
