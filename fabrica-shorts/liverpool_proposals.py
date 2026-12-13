"""Diagnostic mailbox; callers must authenticate and authorize the node."""
import json
import re
import time

KINDS = {"media_probe", "video_encode", "audio_mix", "render_scene"}

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS liverpool_proposals (
        id TEXT PRIMARY KEY, node TEXT NOT NULL, task TEXT NOT NULL,
        created REAL NOT NULL, response TEXT
    )""")

def offer(db, node, identifier, kind):
    if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identifier):
        raise ValueError("Invalid proposal ID")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("Unsupported kind")
    schema(db)
    task = json.dumps({"id": identifier, "kind": kind}, sort_keys=True)
    db.execute("INSERT OR IGNORE INTO liverpool_proposals(id,node,task,created) VALUES(?,?,?,?)",
               (identifier,node,task,time.time()))
    row = db.execute("SELECT node,task FROM liverpool_proposals WHERE id=?", (identifier,)).fetchone()
    if tuple(row) != (node,task):
        raise ValueError("Conflicting proposal ID")

def pending(db, node):
    schema(db)
    row = db.execute("SELECT id,task FROM liverpool_proposals WHERE node=? AND response IS NULL AND created>? ORDER BY created,id LIMIT 1",
                     (node,time.time()-300)).fetchone()
    return {"proposal_id":row[0],"task":json.loads(row[1])} if row else None

def acknowledge(db, node, identifier):
    schema(db)
    result = json.dumps({"accepted":False,"executed":False,"reason":"NODE_PROTECTED"},sort_keys=True)
    return bool(db.execute("UPDATE liverpool_proposals SET response=? WHERE id=? AND node=? AND (response IS NULL OR response=?)",
                           (result,identifier,node,result)).rowcount)
