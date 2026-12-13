"""Local operator interface for SENTINEL identity and audit administration."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import sentinel


def register_linux(name, department):
    import cluster

    spec = cluster.DEPARTMENTS.get(department)
    if not spec:
        raise ValueError("Departamento desconocido.")
    node = cluster.register_node(cluster.NodeRegistration(
        name=name, role=spec["tier"], capabilities=sorted(spec["tasks"])))["node_id"]
    cluster.assign_departments(node, cluster.DepartmentAssignment(departments=[department]))
    return node


def grant_file(task, file):
    with closing(sentinel.database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM tasks WHERE id=? AND status='queued'", (task,)).fetchone()
        available = db.execute("SELECT 1 FROM files WHERE id=?", (file,)).fetchone()
        payload = json.loads(row["payload"]) if row else {}
        if not available or file not in {payload.get("audio_file_id"), payload.get("video_file_id")}:
            raise ValueError("El archivo debe ser entrada explícita de una tarea en cola.")
        db.execute("INSERT OR IGNORE INTO sentinel_grants VALUES(?,?)", (task, file))
        sentinel.audit(db, "operator", "file_granted", task + ":" + file)


def snapshot(destination):
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sentinel.database()) as source, closing(sqlite3.connect(destination)) as output:
            source.backup(output)
        return verify(destination)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def verify(path):
    if not path.is_file():
        raise ValueError("Copia no encontrada.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("La copia SQLite no verifica.")
        return sentinel.verified(db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    register = sub.add_parser("register-linux")
    register.add_argument("name")
    register.add_argument("--department", required=True)
    enroll = sub.add_parser("enroll")
    enroll.add_argument("node")
    enroll.add_argument("--days", type=int, default=30)
    enroll.add_argument("--serial")
    enroll.add_argument("--department")
    enroll.add_argument("--credential-file", type=Path)
    revoke = sub.add_parser("revoke")
    revoke.add_argument("node")
    grant = sub.add_parser("grant-file")
    grant.add_argument("task")
    grant.add_argument("file")
    for action in ("snapshot", "verify"):
        sub.add_parser(action).add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "register-linux":
        print(register_linux(args.name, args.department))
    elif args.command == "enroll":
        if args.node.startswith("android-"):
            sentinel.enroll(args.node, args.days, args.serial, args.department)
        else:
            if not args.credential_file:
                parser.error("Linux requiere --credential-file fuera del repositorio.")
            fd = os.open(args.credential_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, "w") as stream:
                    stream.write(sentinel.enroll(args.node, args.days, args.serial, args.department) + "\n")
            except BaseException:
                args.credential_file.unlink(missing_ok=True)
                raise
    elif args.command == "revoke":
        sentinel.revoke(args.node)
    elif args.command == "grant-file":
        grant_file(args.task, args.file)
    else:
        print(json.dumps(snapshot(args.path) if args.command == "snapshot" else verify(args.path)))


if __name__ == "__main__":
    main()
