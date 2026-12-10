import sqlite3
import pytest
import liverpool_proposals as mailbox

@pytest.fixture
def db():
    with sqlite3.connect(":memory:") as conn:
        mailbox.schema(conn)
        yield conn

def test_delivery_and_ack(db):
    mailbox.offer(db, "node-a", "p1", "video_encode")
    assert mailbox.pending(db, "node-a") == {
        "proposal_id": "p1", "task": {"id": "p1", "kind": "video_encode"}}
    assert mailbox.pending(db, "node-b") is None
    assert not mailbox.acknowledge(db, "node-b", "p1")
    assert mailbox.acknowledge(db, "node-a", "p1")
    assert mailbox.acknowledge(db, "node-a", "p1")
    assert mailbox.pending(db, "node-a") is None

def test_duplicate(db):
    mailbox.offer(db, "node-a", "p1", "media_probe")
    mailbox.offer(db, "node-a", "p1", "media_probe")
    assert db.execute("SELECT count(*) FROM liverpool_proposals").fetchone()[0] == 1
    with pytest.raises(ValueError):
        mailbox.offer(db, "node-b", "p1", "media_probe")
    with pytest.raises(ValueError):
        mailbox.offer(db, "node-a", "p1", "render_scene")

def test_expiration(db):
    mailbox.offer(db, "node-a", "p1", "audio_mix")
    db.execute("UPDATE liverpool_proposals SET created=0")
    assert mailbox.pending(db, "node-a") is None

@pytest.mark.parametrize("identifier,kind", [("../bad","media_probe"),("p1","shell"),("", "render_scene")])
def test_invalid(db, identifier, kind):
    with pytest.raises(ValueError):
        mailbox.offer(db, "node-a", identifier, kind)
