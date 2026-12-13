"""AutoLink 3 request lifecycle. Device identity remains the enrollment-secret hash."""
import hashlib
import secrets

from fastapi import HTTPException


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pairing (
        role TEXT NOT NULL, device TEXT NOT NULL, nonce TEXT NOT NULL, state TEXT NOT NULL,
        expires REAL NOT NULL, PRIMARY KEY(role,device)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS pairing_failures (
        nonce TEXT PRIMARY KEY, attempts INTEGER NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS pairing_audit (
        id INTEGER PRIMARY KEY, role TEXT NOT NULL, device TEXT NOT NULL, nonce TEXT NOT NULL,
        state TEXT NOT NULL, at REAL NOT NULL
    )""")


def event(db, role, device, nonce, state, now):
    db.execute("INSERT INTO pairing_audit(role,device,nonce,state,at) VALUES(?,?,?,?,?)",
               (role, device, nonce, state, now))


def expire(db, role, now):
    rows = db.execute("""SELECT device,nonce FROM pairing WHERE role=? AND expires<=?
                        AND state IN ('offered','pending')""", (role, now)).fetchall()
    for row in rows:
        finish(db, role, row["device"], "expired", now)


def finish(db, role, device, state, now):
    row = db.execute("SELECT nonce FROM pairing WHERE role=? AND device=?", (role, device)).fetchone()
    if row:
        db.execute("UPDATE pairing SET state=? WHERE role=? AND device=?", (state, role, device))
        event(db, role, device, row["nonce"], state, now)


def code(secret, fingerprint, nonce, role):
    prefix = b"MASTER:" if role == "master" else b""
    value = hashlib.sha256(prefix + bytes.fromhex(secret + fingerprint + nonce)).digest()
    return f"{int.from_bytes(value[:4], 'big') % 100_000_000:08d}"


def request(db, role, device, body, secret, pin, now, ttl, max_pending):
    expire(db, role, now)
    row = db.execute("SELECT * FROM pairing WHERE role=? AND device=?", (role, device)).fetchone()
    table = "master_link" if role == "master" else "autolink"
    if row is None or (row["state"] in {"expired", "rejected"} and body.renew == row["nonce"]):
        count = db.execute("""SELECT COUNT(*) FROM pairing WHERE role=? AND
                            state IN ('offered','pending') AND expires>?""", (role, now)).fetchone()[0]
        if count >= max_pending:
            raise HTTPException(429, "Hay demasiadas solicitudes pendientes.")
        nonce = secrets.token_hex(16)
        db.execute("""INSERT INTO pairing VALUES(?,?,?,?,?) ON CONFLICT(role,device)
                   DO UPDATE SET nonce=excluded.nonce,state=excluded.state,expires=excluded.expires""",
                   (role, device, nonce, "offered", now + ttl))
        # Offered challenges are not yet visible to operators.
        db.execute(f"""INSERT INTO {table}(id,digest,name,code,expires) VALUES(?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name,code=excluded.code,expires=0""",
                   (device, hashlib.sha256(bytes.fromhex(secret)).hexdigest(), body.name,
                    code(secret, pin, nonce, role), 0))
        if role == "master":
            db.execute("UPDATE master_link SET attempts=0 WHERE id=?", (device,))
        event(db, role, device, nonce, "offered", now)
        return {"status":"offered", "challenge":nonce}
    if row["state"] == "offered" and body.activate == row["nonce"]:
        db.execute("UPDATE pairing SET state='pending',expires=? WHERE role=? AND device=?",
                   (now + ttl, role, device))
        db.execute(f"UPDATE {table} SET expires=? WHERE id=?", (now + ttl, device))
        event(db, role, device, row["nonce"], "pending", now)
        return {"status":"pending", "challenge":row["nonce"], "remaining_ms":int(ttl * 1000)}
    return {"status":row["state"], "challenge":row["nonce"],
            "remaining_ms":max(0, int((row["expires"] - now) * 1000)) if row["state"] == "pending" else 0}


def reject(db, role, device, nonce, now):
    expire(db, role, now)
    row = db.execute("SELECT nonce,state FROM pairing WHERE role=? AND device=?", (role, device)).fetchone()
    if not row or row["state"] != "pending" or row["nonce"] != nonce:
        raise HTTPException(409, "La solicitud ya cambió o caducó.")
    finish(db, role, device, "rejected", now)
    table = "master_link" if role == "master" else "autolink"
    db.execute(f"UPDATE {table} SET expires=0,code='' WHERE id=?", (device,))


def failed_node_code(db, device, nonce, now):
    attempts = db.execute("""INSERT INTO pairing_failures VALUES(?,1)
                          ON CONFLICT(nonce) DO UPDATE SET attempts=attempts+1
                          RETURNING attempts""", (nonce,)).fetchone()[0]
    if attempts >= 5:
        reject(db, "node", device, nonce, now)
