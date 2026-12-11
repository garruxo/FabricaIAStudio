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
import pairing

AUTO_IP = "AutoLink"
TOKEN_PREFIX = "GMASTER_"


class Approval(BaseModel):
    code: str = Field(pattern=r"^[0-9]{8}$")
    grant_master: bool
    challenge: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


def database():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS master_link (
        id TEXT PRIMARY KEY, digest TEXT NOT NULL, name TEXT NOT NULL,
        code TEXT NOT NULL, expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        approved INTEGER NOT NULL DEFAULT 0
    )""")
    pairing.schema(db)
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
        db.execute("DELETE FROM master_link WHERE approved=0 AND expires<=? AND id NOT IN (SELECT device FROM pairing WHERE role='master')", (now,))
        row = db.execute("SELECT * FROM master_link WHERE id=? AND digest=?", (device_id, digest)).fetchone()
        if row and row["approved"]:
            device = db.execute("SELECT token_hash,revoked_at FROM device_tokens WHERE id=?", (device_id,)).fetchone()
            token = role_token(digest)
            if not device or device["revoked_at"] is not None or not secrets.compare_digest(
                    device["token_hash"], hashlib.sha256(token.encode()).hexdigest()):
                raise HTTPException(403, "Vinculación no disponible.")
            return {"status": "connected", "token": token, "approval_proof": approval_proof(digest)}
        if body.protocol == 3:
            if db.execute("SELECT 1 FROM device_tokens WHERE id=?", (device_id,)).fetchone():
                raise HTTPException(403, "Vinculación no disponible.")
            result = pairing.request(db, "master", device_id, body, secret, request.app.state.autolink_fingerprint,
                                     now, autolink.TTL, autolink.MAX_PENDING)
            if result["status"] in {"offered", "pending"}:
                result["approval_commitment"] = hashlib.sha256(bytes.fromhex(approval_proof(digest))).hexdigest()
            return result
        if db.execute("SELECT 1 FROM pairing WHERE role='master' AND device=?", (device_id,)).fetchone():
            raise HTTPException(409, "Utiliza AutoLink 3 para esta solicitud.")
        if row and row["attempts"] >= 5:
            raise HTTPException(403, "Código bloqueado. Inicia otra vinculación.")
        if row is None:
            if db.execute("SELECT COUNT(*) FROM master_link WHERE approved=0 AND id NOT IN (SELECT device FROM pairing WHERE role='master')").fetchone()[0] >= autolink.MAX_PENDING:
                raise HTTPException(429, "Hay demasiadas solicitudes pendientes.")
            if db.execute("SELECT 1 FROM device_tokens WHERE id=?", (device_id,)).fetchone():
                raise HTTPException(403, "Inicia otra vinculación.")
            db.execute("INSERT INTO master_link(id,digest,name,code,expires) VALUES(?,?,?,?,?)",
                       (device_id, digest, body.name, confirmation_code(secret, request.app.state.autolink_fingerprint),
                        now + autolink.TTL))
    return {"status": "pending", "approval_commitment": hashlib.sha256(bytes.fromhex(approval_proof(digest))).hexdigest()}


def pending():
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        pairing.expire(db, "master", now)
        rows = db.execute("""SELECT m.id,m.name,p.nonce AS challenge,m.expires FROM master_link m
                             LEFT JOIN pairing p ON p.role='master' AND p.device=m.id
                             WHERE m.approved=0 AND m.attempts<5 AND m.expires>? ORDER BY m.expires""", (now,)).fetchall()
    return {"requests": [{"id":row["id"],"name":row["name"],"challenge":row["challenge"],
                          "remaining_ms":max(0,int((row["expires"]-now)*1000))}
                         if row["challenge"] else {"id":row["id"],"name":row["name"]} for row in rows]}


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
        attempt = db.execute("SELECT nonce FROM pairing WHERE role='master' AND device=?", (device_id,)).fetchone()
        if attempt and body.challenge != attempt["nonce"]:
            raise HTTPException(409, "Revisa el código de la solicitud vigente.")
        if not secrets.compare_digest(row["code"], body.code):
            db.execute("UPDATE master_link SET attempts=attempts+1 WHERE id=?", (device_id,))
            if attempt and row["attempts"] == 4:
                pairing.finish(db, "master", device_id, "rejected", now)
            db.commit()
            raise HTTPException(403, "El código no coincide.")
        raw = role_token(row["digest"])
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES(?,?,?,?,?,'master')""",
                   (device_id, row["name"], AUTO_IP, hashlib.sha256(raw.encode()).hexdigest(), now))
        db.execute("UPDATE master_link SET approved=1,code='' WHERE id=?", (device_id,))
        pairing.finish(db, "master", device_id, "approved", now)
    return {"ok": True}


def authorized(authorization):
    prefix = "Bearer " + TOKEN_PREFIX
    if not authorization or not authorization.startswith(prefix):
        return False
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    with closing(cluster.connect()) as db, db:
        now = time.time()
        row = db.execute("""SELECT id,last_used FROM device_tokens
            WHERE ip_address=? AND role='master' AND token_hash=? AND revoked_at IS NULL""",
                         (AUTO_IP, digest)).fetchone()
        if not row:
            return False
        if row["last_used"] is None or now - row["last_used"] >= 10:
            db.execute("UPDATE device_tokens SET last_used=? WHERE id=? AND revoked_at IS NULL",
                       (now, row["id"]))
        return True
