"""Approval and heartbeat for Android NODE, using the existing central database."""
import json
import hashlib
import secrets
import re
import time
from contextlib import closing

from fastapi import Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

import cluster
import sentinel
import pairing
import liverpool_proposals
from telemetry import measured_fields

TTL = 300
MAX_PENDING = 64
SECRET = re.compile(r"[0-9a-f]{64}")


class Enrollment(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    enroll: bool = True
    protocol: int = Field(default=2, ge=2, le=3)
    activate: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    renew: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    platform: str = Field(default="Android", pattern=r"^(Android|Linux)$")
    device_model: str | None = Field(default=None, max_length=80)
    proposal_ack: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$")
    telemetry: dict[str, float | int | None] = Field(default_factory=dict, max_length=12)


def database():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS autolink (
        id TEXT PRIMARY KEY, digest TEXT NOT NULL, name TEXT NOT NULL,
        code TEXT NOT NULL, expires REAL NOT NULL, approved INTEGER NOT NULL DEFAULT 0
    )""")
    pairing.schema(db)
    return db


def credential(authorization):
    secret = authorization.removeprefix("Bearer ") if authorization else ""
    if not SECRET.fullmatch(secret):
        raise HTTPException(401, "Credencial AutoLink no válida.")
    return secret


def digest_for(secret):
    return hashlib.sha256(bytes.fromhex(secret)).hexdigest()


def confirmation_code(secret, fingerprint):
    digest = hashlib.sha256(bytes.fromhex(secret + fingerprint)).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 100_000_000:08d}"


def connect_node(body: Enrollment, request: Request, response: Response,
                 authorization: str | None = Header(default=None)):
    if request.url.scheme != "https":
        raise HTTPException(400, "AutoLink requiere HTTPS.")
    response.headers["Cache-Control"] = "no-store"
    secret = credential(authorization)
    digest = digest_for(secret)
    node_id = "android-" + digest[:32]
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM autolink WHERE approved=0 AND expires<=? AND id NOT IN (SELECT device FROM pairing WHERE role='node')", (now,))
        row = db.execute("SELECT * FROM autolink WHERE id=? AND digest=?", (node_id, digest)).fetchone()
        if row and row["approved"] < 0:
            raise HTTPException(403, "Vinculación revocada.")
        if row and row["approved"] == 1:
            if sentinel.enabled() and not sentinel.active(db, node_id):
                return {"status": "maintenance", "node_id": node_id}
            if body.telemetry:
                metadata = json.dumps({"platform":body.platform, "device_model":body.device_model, "autolink": True,
                                       "telemetry": measured_fields(body.telemetry)})
                db.execute("UPDATE nodes SET last_seen=?,status='online',metadata=? WHERE id=?",
                           (now, metadata, node_id))
            else:
                db.execute("UPDATE nodes SET last_seen=?,status='online' WHERE id=?", (now, node_id))
            if body.platform == "Linux" and body.device_model == "PS4 Liverpool":
                acknowledged = None
                if body.proposal_ack:
                    acknowledged = liverpool_proposals.acknowledge(db, node_id, body.proposal_ack)
                return {"status": "connected", "node_id": node_id,
                        "liverpool_protocol": 1, "production_enabled": False,
                        "task": None, "proposal": liverpool_proposals.pending(db, node_id),
                        "proposal_acknowledged": acknowledged}
            return {"status": "connected", "node_id": node_id}
        if not body.enroll:
            raise HTTPException(403, "Vinculación desconocida.")
        if body.protocol == 3:
            return pairing.request(db, "node", node_id, body, secret, request.app.state.autolink_fingerprint,
                                   now, TTL, MAX_PENDING)
        if db.execute("SELECT 1 FROM pairing WHERE role='node' AND device=?", (node_id,)).fetchone():
            raise HTTPException(409, "Utiliza AutoLink 3 para esta solicitud.")
        if row is None:
            if db.execute("SELECT COUNT(*) FROM autolink WHERE approved=0 AND id NOT IN (SELECT device FROM pairing WHERE role='node')").fetchone()[0] >= MAX_PENDING:
                raise HTTPException(429, "Hay demasiadas solicitudes pendientes.")
            code = confirmation_code(secret, request.app.state.autolink_fingerprint)
            db.execute("INSERT INTO autolink(id,digest,name,code,expires) VALUES(?,?,?,?,?)",
                       (node_id, digest, body.name, code, now + TTL))
    return {"status": "pending"}


def pending_nodes():
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        pairing.expire(db, "node", now)
        rows = db.execute("""SELECT a.id,a.name,a.code,p.nonce AS challenge,a.expires
                             FROM autolink a LEFT JOIN pairing p ON p.role='node' AND p.device=a.id
                             WHERE a.approved=0 AND a.expires>? ORDER BY a.expires""", (now,)).fetchall()
    return {"requests": [{"id":row["id"], "name":row["name"], "challenge":row["challenge"],
                          "remaining_ms":max(0,int((row["expires"]-now)*1000))}
                         if row["challenge"] else {"id":row["id"],"name":row["name"],"code":row["code"]}
                         for row in rows]}


def approve_node(node_id: str, *, code=None, challenge=None):
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM autolink WHERE id=? AND approved>=0 AND expires>?", (node_id, now)).fetchone()
        if not row:
            raise HTTPException(404, "La solicitud ha caducado.")
        if not row["approved"]:
            attempt = db.execute("SELECT nonce FROM pairing WHERE role='node' AND device=?", (node_id,)).fetchone()
            if attempt and (code is None or challenge != attempt["nonce"]):
                raise HTTPException(409, "Revisa el código de la solicitud vigente.")
            if code is not None and not secrets.compare_digest(row["code"], code):
                if attempt:
                    pairing.failed_node_code(db, node_id, challenge, now)
                    db.commit()
                raise HTTPException(403, "El código no coincide.")
            db.execute("UPDATE autolink SET approved=1,code='' WHERE id=?", (node_id,))
            pairing.finish(db, "node", node_id, "approved", now)
            db.execute("""INSERT INTO nodes(id,name,role,capabilities,last_seen,status,metadata)
                          VALUES(?,?,'junior','[]',?,'offline','{"platform":"Android","autolink":true}')""",
                       (node_id, row["name"], now))
    return {"ok": True}


def revoke_node(node_id: str):
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("UPDATE autolink SET approved=-1,code='' WHERE id=? AND approved=1", (node_id,))
        if not row.rowcount:
            raise HTTPException(404, "Vinculación desconocida.")
        if sentinel.enabled() and db.execute("SELECT 1 FROM sentinel_identities WHERE node=?", (node_id,)).fetchone():
            sentinel.isolate(db, node_id, "revoked", "autolink_operator")
        else:
            db.execute("UPDATE nodes SET status='offline' WHERE id=?", (node_id,))
    return {"ok": True}
