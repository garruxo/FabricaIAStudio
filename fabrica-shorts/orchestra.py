"""Persistent editorial plans over the existing authenticated production queue."""
import json
import time
import uuid
from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import cluster

router = APIRouter(prefix="/api/orchestra", dependencies=[Depends(cluster.auth_master)])
STAGES = (
    ("organization", "Director", "Define el plan editorial y los criterios de aceptación."),
    ("rnd", "Investigación", "Identifica qué debe verificarse y distingue hechos de hipótesis."),
    ("script", "Guionista", "Redacta el guion a partir del objetivo y la investigación."),
    ("organization", "Audiovisual", "Diseña un desglose de escenas, imagen y animación compatible con el guion."),
    ("organization", "Audio", "Prepara una hoja de sonido, voces, sincronización y licencias que debe verificar el usuario."),
    ("organization", "Montaje", "Prepara la lista de edición, subtítulos y especificaciones de exportación."),
    ("marketing", "Marketing", "Propón títulos, descripciones y conceptos de miniatura para revisión humana."),
    ("quality", "Analista", "Evalúa el guion y los planes anteriores frente al objetivo. Señala errores y evidencias."),
)


class Brief(BaseModel):
    objective: str = Field(min_length=8, max_length=4000)


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS orchestra_plans (
        id TEXT PRIMARY KEY, objective TEXT NOT NULL, created REAL NOT NULL, state TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS orchestra_steps (
        plan TEXT NOT NULL, position INTEGER NOT NULL, task TEXT NOT NULL UNIQUE,
        PRIMARY KEY(plan, position))""")


@router.post("/plans", status_code=202)
def create(body: Brief):
    objective = body.objective.strip()
    if len(objective) < 8:
        raise HTTPException(422, "Describe el objetivo de producción.")
    plan = str(uuid.uuid4())
    with closing(cluster.connect()) as db, db:
        schema(db)
        db.execute("INSERT INTO orchestra_plans VALUES (?,?,?,'running')", (plan, objective, time.time()))
        advance(db, plan, objective, [])
    return {"id": plan, "state": "running"}


def advance(db, plan, objective, rows):
    index = len(rows)
    if index == len(STAGES):
        db.execute("UPDATE orchestra_plans SET state='review' WHERE id=?", (plan,))
        return
    kind, agent, instruction = STAGES[index]
    messages = [{"agent": STAGES[row["position"]][1],
                 "output": str(json.loads(row["result"] or "{}").get("output", ""))[:2400]} for row in rows]
    payload = {"instructions": f"{instruction}\n\nObjetivo del usuario:\n{objective}",
               "context": json.dumps(messages, ensure_ascii=False), "ai_provider": "local",
               "department": kind, "_priority": 5, "orchestra_plan": plan}
    # The existing Ollama agent consumes the payload as editorial text, never as commands.
    task, now = str(uuid.uuid4()), time.time()
    db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                  VALUES(?,?,?,'queued',?,?)""", (task, kind, json.dumps(payload), now, now))
    db.execute("INSERT INTO orchestra_steps VALUES(?,?,?)", (plan, index, task))


def reconcile(db):
    for plan in db.execute("SELECT id,objective FROM orchestra_plans WHERE state='running'").fetchall():
        rows = steps(db, plan["id"])
        last = rows[-1]
        if last["status"] in {"failed", "cancelled"}:
            db.execute("UPDATE orchestra_plans SET state='failed' WHERE id=?", (plan["id"],))
        elif last["status"] == "completed":
            if not json.loads(last["result"] or "{}").get("output"):
                db.execute("UPDATE orchestra_plans SET state='failed' WHERE id=?", (plan["id"],))
            else:
                advance(db, plan["id"], plan["objective"], rows)


def steps(db, plan):
    return db.execute("""SELECT s.position,t.id,t.status,t.assigned_node,t.result,t.error
                         FROM orchestra_steps s JOIN tasks t ON t.id=s.task
                         WHERE s.plan=? ORDER BY s.position""", (plan,)).fetchall()


@router.get("/plans")
def overview():
    with closing(cluster.connect()) as db:
        schema(db)
        plans = db.execute("SELECT * FROM orchestra_plans ORDER BY created DESC LIMIT 20").fetchall()
        return {"plans": [{**dict(plan), "steps": [
            {**dict(row), "agent": STAGES[row["position"]][1],
             "result": json.loads(row["result"]) if row["result"] else None}
            for row in steps(db, plan["id"])]} for plan in plans]}


@router.post("/plans/{plan}/approve")
def approve(plan: str):
    with closing(cluster.connect()) as db, db:
        schema(db)
        result = db.execute("UPDATE orchestra_plans SET state='approved' WHERE id=? AND state='review'", (plan,))
        if not result.rowcount:
            raise HTTPException(409, "El plan debe estar completo y pendiente de revisión.")
    return {"id": plan, "state": "approved"}
