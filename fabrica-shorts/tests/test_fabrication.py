import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

import agent_roles
import cluster
import maestro
import node_fabrication as nf
from test_neural_core import auth, portal  # noqa: F401


class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def ff_on(monkeypatch):
    monkeypatch.setattr(nf, "FLASHFORGE_IP", "10.0.0.42")
    monkeypatch.setattr(nf, "FLASHFORGE_SERIAL", "SNADVA5M1")
    monkeypatch.setattr(nf, "FLASHFORGE_CHECK_CODE", "3f9a0c1e")


def test_flashforge_status_reads_lan_api(monkeypatch):
    ff_on(monkeypatch)
    sent = {}

    def post(url, json=None, timeout=None, **kw):
        sent.update(url=url, body=json)
        return Reply({"code": 0, "detail": {"status": "printing", "rightTemp": 209, "platTemp": 58,
                                             "printProgress": 0.45, "printFileName": "pieza.gcode"}})
    monkeypatch.setattr(nf.requests, "post", post)
    state = nf.flashforge_status()
    assert sent["url"] == "http://10.0.0.42:8898/detail" and sent["body"]["checkCode"] == "3f9a0c1e"
    assert state["connected"] and state["idle"] is False and state["progress"] == 45.0 and state["tool_c"] == 209
    assert "printer3d" in nf.tools_for(nf.discover())


def test_flashforge_cloud_mode_is_explained(monkeypatch):
    ff_on(monkeypatch)
    monkeypatch.setattr(nf.requests, "post", lambda *a, **k: Reply({"code": -2, "message": "Lan mode error"}))
    state = nf.flashforge_status()
    assert state["reachable"] and not state["connected"] and "solo LAN" in state["state"]


def test_print_3d_uploads_gcode_and_refuses_busy_printer(monkeypatch, tmp_path):
    ff_on(monkeypatch)
    gcode = tmp_path / "pieza.gcode"
    gcode.write_text("G28\n")
    status = {"status": "ready"}
    uploads = []

    def post(url, json=None, headers=None, files=None, timeout=None):
        if url.endswith("/detail"):
            return Reply({"code": 0, "detail": dict(status)})
        uploads.append((headers, files["gcodeFile"][0]))
        return Reply({"code": 0, "message": "Success"})
    monkeypatch.setattr(nf.requests, "post", post)
    fetch = lambda *a: gcode
    out = nf.execute("print_3d", {"file_id": "x", "filename": "pieza.gcode"}, "t1", fetch, None, tmp_path)
    assert out["started"] and uploads[0][0]["printNow"] == "true" and uploads[0][1] == "pieza.gcode"
    status["status"] = "printing"
    try:
        nf.execute("print_3d", {"file_id": "x", "filename": "pieza.gcode"}, "t2", fetch, None, tmp_path)
        raise AssertionError("debía rechazar la impresora ocupada")
    except RuntimeError as exc:
        assert "ocupada" in str(exc)


def test_print_control_sends_job_command(monkeypatch):
    ff_on(monkeypatch)
    sent = {}
    monkeypatch.setattr(nf.requests, "post", lambda url, json=None, timeout=None: sent.update(url=url, body=json) or Reply({"code": 0}))
    nf.execute("print_3d_control", {"control": "cancel"}, "t", None, None, Path("."))
    assert sent["url"].endswith("/control") and sent["body"]["payload"]["args"]["action"] == "cancel"


def test_model_from_text_retries_with_compiler_error(monkeypatch, tmp_path):
    answers = iter(["cube(10", "```openscad\ncube([20,30,5]);\n```"])
    prompts = []

    def llm(system, user):
        prompts.append(user)
        return next(answers)

    def run(cmd, **kw):
        code = Path(cmd[-1]).read_text()
        if "cube(10" in code and "[" not in code:
            return subprocess.CompletedProcess(cmd, 1, "", "Parser error in line 1")
        Path(cmd[cmd.index("-o") + 1]).write_text(
            "solid m\nvertex 0 0 0\nvertex 20 30 0\nvertex 20 30 5\nendsolid m\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(nf.subprocess, "run", run)
    scad, stl, size = nf.model_from_text("caja", llm, tmp_path, "t")
    assert size == [20.0, 30.0, 5.0] and "Parser error" in prompts[1] and scad.read_text().startswith("cube([")


def test_model_from_text_rejects_file_access(monkeypatch, tmp_path):
    monkeypatch.setattr(nf.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe compilar")))
    try:
        nf.model_from_text("caja", lambda s, u: 'import("/etc/passwd");', tmp_path, "t")
        raise AssertionError("debía fallar")
    except RuntimeError as exc:
        assert "import" in str(exc)


def test_slice_uses_adventurer_profile_by_default(monkeypatch, tmp_path):
    model = tmp_path / "m.stl"
    model.write_text("solid m\nendsolid m\n")
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        Path(cmd[cmd.index("--output") + 1]).write_text("G28\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(nf, "_slicer", lambda: "prusa-slicer")
    monkeypatch.setattr(nf, "SLICER_PROFILE", "")
    monkeypatch.setattr(nf.subprocess, "run", run)
    out = nf.execute("slice_3d", {"file_id": "x", "filename": "m.stl"}, "t", lambda *a: model,
                     lambda path, task: {"file_id": "g", "filename": path.name}, tmp_path)
    profile = Path(seen["cmd"][seen["cmd"].index("--load") + 1]).read_text()
    assert out["profile"].startswith("Adventurer 5M · PLA") and "bed_shape = -110x-110" in profile


def test_model_3d_job_and_agents_endpoint(portal):
    client = TestClient(maestro.app)
    headers = auth(maestro.MASTER_API_TOKEN)
    node = cluster.register_node(cluster.NodeRegistration(
        name="Taller", role="junior", capabilities=["model_3d"],
        metadata={"benchmark": {"tools": ["openscad", "ollama"], "ollama_available": True,
                                "fabrication": {"cups": [], "openscad": True, "printer_3d": None}}}))["node_id"]
    inv = client.get("/api/studio/printers", headers=headers).json()
    assert inv["openscad"][0]["node_id"] == node
    bad = client.post("/api/studio/fabrication/jobs", headers=headers, json={"action": "model_3d", "node_id": node, "prompt": "x"})
    assert bad.status_code == 422
    ok = client.post("/api/studio/fabrication/jobs", headers=headers,
                     json={"action": "model_3d", "node_id": node, "prompt": "soporte de móvil de 80 mm"})
    assert ok.status_code == 201
    jobs = client.get("/api/studio/fabrication/jobs", headers=headers).json()["jobs"]
    assert jobs[0]["kind"] == "model_3d" and "soporte" in jobs[0]["file"]
    roles = client.get("/api/studio/agents", headers=headers).json()
    assert "fabricacion" in roles["roles"] and roles["protocol"] == agent_roles.PROTOCOL


def test_script_split_across_workers_and_master_last(portal, monkeypatch):
    monkeypatch.setattr(maestro, "_text_slots", lambda: ["node_text", "script", "script"])
    first = maestro._start_script("cajas fuertes", "ctx", "local", "")
    with cluster.connect() as db:
        parts = __import__("json").loads(db.execute("SELECT payload FROM tasks WHERE id=?", (first,)).fetchone()["payload"])["script_parts"]
        assert len(parts) == 3 and parts[0] == first
        outs = ['{"titulo":"EL SECRETO","personaje":"Leo","busqueda_video":"safe","escenas":[{"texto":"a b c"},{"texto":"d e"}]}',
                '{"escenas":[{"texto":"f g"},{"texto":"h i"}]}',
                '```json\n{"cta":"SÍGUEME YA","escenas":[{"texto":"j k"},{"texto":"l m"}]}\n```']
        for task_id, out in zip(parts, outs):
            db.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",
                       (__import__("json").dumps({"output": out}), task_id))
        db.commit()
    maestro._assemble_script(first)
    from utils import parse_script
    script = parse_script(maestro._result_text(maestro._workflow_task(first, reviewed=False)))
    assert script["titulo"] == "EL SECRETO" and script["cta"] == "SÍGUEME YA" and len(script["escenas"]) == 6
    assert cluster.is_master_node({"name": "Kali · cerebro IA"}) and not cluster.is_master_node({"name": "PS4 Render"})


def test_presets_and_library():
    import fabrication_presets as fp
    values, label = fp.slice_overrides("PETG", "fino", 30, True, 5)
    ini = fp.apply_overrides(nf.AD5M_PROFILE, values)
    assert "temperature = 240" in ini and "layer_height = 0.12" in ini and "fill_density = 30%" in ini
    assert "support_material = 1" in ini and "brim_width = 5.0" in ini and "PETG" in label
    code, args = fp.library_args("caja", {"ancho": 999, "alto": 30})
    assert "ancho=210" in args and "alto=30.0" in args and "cube" in code
    assert set(fp.catalog()["library"]) == set(fp.LIBRARY)


def test_media_library_characters_and_voices(monkeypatch, tmp_path):
    import media_library as ml
    monkeypatch.setattr(ml, "CUSTOM_CHARACTERS", tmp_path / "pj.json")
    monkeypatch.setattr(ml, "voices", lambda: [{"id": "es-ES-AlvaroNeural", "lang": "es"}, {"id": "en-US-GuyNeural", "lang": "en"},
                                               {"id": "pt-BR-AntonioNeural", "lang": "pt"}])
    assert "Max" in ml.script_persona("@max") and "inglés" in ml.script_persona("max")
    assert ml.voice_for("max") == "en-US-GuyNeural" and ml.voice_for(lang="pt") == "pt-BR-AntonioNeural"
    assert ml.voice_for(voice="xx-XX-NopeNeural") == "es-ES-AlvaroNeural"
    item = ml.add_character(ml.Character(name="Nora", voice="en-US-GuyNeural", tone="terror pausado"))
    assert ml.character("nora")["voice"] == "en-US-GuyNeural" and item["lang"] == "en"
    assert ml.delete_character("nora") == {"deleted": "nora"}


def test_marketing_drafts_need_approval(portal, monkeypatch, tmp_path):
    import json as _json
    import time as _time
    import marketing
    monkeypatch.setattr(marketing, "SALIDA", tmp_path)
    wf, script_task = "11111111-2222-3333-4444-555555555555", "s-1"
    (tmp_path / wf).mkdir()
    (tmp_path / wf / "SHORT_FINAL.mp4").write_bytes(b"mp4")
    script = {"titulo": "CAJAS FUERTES MALDITAS", "subtitulo": "Historia", "cta": "Sígueme",
              "escenas": [{"texto": "Nadie podía abrirlas.", "etiqueta": "CERRADURAS IMPOSIBLES", "busqueda": "safe"}]}
    with cluster.connect() as db:
        db.execute("INSERT INTO tasks(id,kind,payload,status,result,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (script_task, "script", "{}", "completed", _json.dumps({"output": _json.dumps(script)}), _time.time(), _time.time()))
        db.execute("""INSERT INTO shorts_workflows(id,topic,status,stage,script_task_id,created_at,updated_at)
                      VALUES(?,?,'COMPLETED','FINALIZADO',?,?,?)""", (wf, "cajas", script_task, _time.time(), _time.time()))
        db.commit()
    ids = marketing.create_drafts(marketing.DraftRequest(workflow_id=wf, platforms=["youtube", "tiktok"]))["posts"]
    yt = marketing._post(ids[0])
    assert yt["title"] == "Cajas fuertes malditas #Shorts" and "#cerraduras" in yt["hashtags"] and yt["privacy"] == "private"
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        marketing.publish(ids[0])                      # sin aprobar no se publica nunca
    marketing.approve_post(ids[1])
    with pytest.raises(HTTPException):
        marketing.publish(ids[1])                      # TikTok: solo paquete por ahora
    assert marketing.package(ids[1]).media_type == "application/zip"
