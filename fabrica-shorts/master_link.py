"""Privileged AutoLink enrollment, with explicit approval by the Kali operator."""
import hashlib
import hmac
import secrets
import time
from contextlib import closing

from fastapi import Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

import autolink
import cluster

AUTO_IP = "AutoLink"
TOKEN_PREFIX = "GMASTER_"


class Approval(BaseModel):
    code: str = Field(pattern=r"^[0-9]{8}$")
    grant_master: bool


def database():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS master_link (
        id TEXT PRIMARY KEY, digest TEXT NOT NULL, name TEXT NOT NULL,
        code TEXT NOT NULL, expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        approved INTEGER NOT NULL DEFAULT 0
    )""")
    return db


def role_token(digest):
    return TOKEN_PREFIX + hmac.digest(cluster.TOKEN.encode(), b"master-autolink:" + bytes.fromhex(digest),
                                     "sha256").hex()


def approval_proof(digest):
    return hmac.digest(cluster.TOKEN.encode(), b"master-approval:" + bytes.fromhex(digest),
                       "sha256").hex()


def confirmation_code(secret, fingerprint):
    digest = hashlib.sha256(b"MASTER:" + bytes.fromhex(secret + fingerprint)).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 100_000_000:08d}"


def enroll(body: autolink.Enrollment, request: Request, response: Response,
           authorization: str | None = Header(default=None)):
    if request.url.scheme != "https":
        raise HTTPException(400, "AutoLink requiere HTTPS.")
    response.headers["Cache-Control"] = "no-store"
    secret = autolink.credential(authorization)
    digest = autolink.digest_for(secret)
    device_id = "master-" + digest[:32]
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM master_link WHERE expires<=?", (now,))
        row = db.execute("SELECT * FROM master_link WHERE id=? AND digest=?", (device_id, digest)).fetchone()
        if row and row["approved"]:
            device = db.execute("SELECT token_hash,revoked_at FROM device_tokens WHERE id=?", (device_id,)).fetchone()
            token = role_token(digest)
            if not device or device["revoked_at"] is not None or not secrets.compare_digest(
                    device["token_hash"], hashlib.sha256(token.encode()).hexdigest()):
                raise HTTPException(403, "Vinculación no disponible.")
            return {"status": "connected", "token": token, "approval_proof": approval_proof(digest)}
        if row and row["attempts"] >= 5:
            raise HTTPException(403, "Código bloqueado. Inicia otra vinculación.")
        if row is None:
            if db.execute("SELECT COUNT(*) FROM master_link WHERE approved=0").fetchone()[0] >= autolink.MAX_PENDING:
                raise HTTPException(429, "Hay demasiadas solicitudes pendientes.")
            if db.execute("SELECT 1 FROM device_tokens WHERE id=?", (device_id,)).fetchone():
                raise HTTPException(403, "Inicia otra vinculación.")
            db.execute("INSERT INTO master_link(id,digest,name,code,expires) VALUES(?,?,?,?,?)",
                       (device_id, digest, body.name, confirmation_code(secret, request.app.state.autolink_fingerprint),
                        now + autolink.TTL))
    return {"status": "pending", "approval_commitment": hashlib.sha256(bytes.fromhex(approval_proof(digest))).hexdigest()}


def pending():
    with closing(database()) as db:
        rows = db.execute("""SELECT id,name FROM master_link
                            WHERE approved=0 AND attempts<5 AND expires>? ORDER BY expires""",
                          (time.time(),)).fetchall()
    return {"requests": [dict(row) for row in rows]}


def approve(device_id: str, body: Approval):
    if not body.grant_master:
        raise HTTPException(422, "Debes autorizar explícitamente el rol MASTER.")
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM master_link WHERE id=? AND expires>? AND attempts<5",
                         (device_id, now)).fetchone()
        if not row:
            raise HTTPException(404, "La solicitud no está disponible.")
        if row["approved"]:
            raise HTTPException(409, "La solicitud ya fue aprobada.")
        if not secrets.compare_digest(row["code"], body.code):
            db.execute("UPDATE master_link SET attempts=attempts+1 WHERE id=?", (device_id,))
            db.commit()
            raise HTTPException(403, "El código no coincide.")
        raw = role_token(row["digest"])
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES(?,?,?,?,?,'master')""",
                   (device_id, row["name"], AUTO_IP, hashlib.sha256(raw.encode()).hexdigest(), now))
        db.execute("UPDATE master_link SET approved=1,code='' WHERE id=?", (device_id,))
    return {"ok": True}


def authorized(authorization):
    prefix = "Bearer " + TOKEN_PREFIX
    if not authorization or not authorization.startswith(prefix):
        return False
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    with closing(cluster.connect()) as db:
        return bool(db.execute("""SELECT 1 FROM device_tokens
            WHERE ip_address=? AND role='master' AND token_hash=? AND revoked_at IS NULL""",
                               (AUTO_IP, digest)).fetchone())
