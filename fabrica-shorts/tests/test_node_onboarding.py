import node_onboarding as ob

CATALOG = [
    {"name": "qwen3:0.6b", "ram_mb": 1100, "disk_gb": 0.7, "min_cores": 1},
    {"name": "qwen3:1.7b", "ram_mb": 2300, "disk_gb": 1.4, "min_cores": 2},
    {"name": "qwen3:4b", "ram_mb": 4600, "disk_gb": 2.8, "min_cores": 4},
    {"name": "qwen3:8b", "ram_mb": 8500, "disk_gb": 5.2, "min_cores": 6},
]
LINUX = dict(system="linux", android=False, enabled=True, can_install=False)


def profile(**kw):
    base = {"ollama_available": True, "installed_models": [], "selected_model": "", "ram_total_mb": 8000,
            "ram_available_mb": 6000, "disk_free_gb": 50.0, "cpu_cores": 4}
    return {**base, **kw}


def test_old_pc_gets_a_conservative_model():
    # 8 GB total: presupuesto = min(3200, 3600) → 1.7b, aunque cabría un 4b "a tope"
    step = ob.plan(profile(), CATALOG, node_type="standard", capabilities=["script"], **LINUX)
    assert step == {"action": "pull", "model": "qwen3:1.7b", "reason": step["reason"]}


def test_render_node_stays_one_size_below():
    step = ob.plan(profile(ram_total_mb=16000, ram_available_mb=14000, cpu_cores=8), CATALOG,
                   node_type="ps4", capabilities=["render"], **LINUX)
    assert step["model"] == "qwen3:1.7b" and "render" in step["reason"]


def test_disk_reserve_and_tiny_machines_are_respected():
    assert ob.plan(profile(disk_free_gb=5.5), CATALOG, node_type="standard", capabilities=[], **LINUX)["action"] == "skip"
    step = ob.plan(profile(ram_total_mb=2000, ram_available_mb=1200, cpu_cores=1), CATALOG,
                   node_type="standard", capabilities=[], **LINUX)
    assert step["action"] == "skip" and "no cabe" in step["reason"]


def test_existing_model_is_used_not_downloaded():
    step = ob.plan(profile(installed_models=["llama3.1:8b"], selected_model="llama3.1:8b"), CATALOG,
                   node_type="standard", capabilities=[], **LINUX)
    assert step["action"] == "use" and step["model"] == "llama3.1:8b"
    step = ob.plan(profile(installed_models=["qwen3:0.6b", "qwen3:1.7b"]), CATALOG,
                   node_type="standard", capabilities=[], **LINUX)
    assert step == {"action": "use", "model": "qwen3:1.7b", "select": True, "reason": step["reason"]}


def test_android_other_os_and_opt_out_are_never_touched():
    assert ob.plan(profile(), CATALOG, node_type="android", capabilities=[], **{**LINUX, "android": True})["action"] == "skip"
    assert ob.plan(profile(), CATALOG, node_type="standard", capabilities=[], **{**LINUX, "system": "windows"})["action"] == "skip"
    assert ob.plan(profile(), CATALOG, node_type="standard", capabilities=[], **{**LINUX, "enabled": False})["action"] == "skip"


def test_missing_ollama_installs_only_without_password(monkeypatch):
    monkeypatch.setattr(ob.shutil, "which", lambda name: None)
    no = ob.plan(profile(ollama_available=False), CATALOG, node_type="standard", capabilities=[], **LINUX)
    assert no["action"] == "skip" and "administrador" in no["reason"]
    yes = ob.plan(profile(ollama_available=False), CATALOG, node_type="standard", capabilities=[],
                  **{**LINUX, "can_install": True})
    assert yes["action"] == "install"


def test_run_waits_while_busy_or_hot_then_pulls(monkeypatch):
    monkeypatch.setattr(ob.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ob, "is_android", lambda: False)
    monkeypatch.setattr(ob, "can_install_system", lambda: False)
    busy, temps, calls, state = iter([True, False, False]), iter([90.0, 50.0]), [], {"models": []}

    def setup(payload):
        calls.append(payload)
        state["models"] = [payload["model"]]

    result = ob.run(profile_fn=lambda: profile(installed_models=state["models"]), setup_fn=setup,
                    busy_fn=lambda: next(busy, False), temp_fn=lambda: next(temps, 50.0), catalog=CATALOG,
                    node_type="standard", capabilities=[], log=lambda m: None, sleep=lambda s: None, max_rounds=6)
    assert calls[0] == {"action": "install_model", "model": "qwen3:1.7b"}
    assert result["action"] == "use"


def test_llm_always_leaves_a_core_free():
    assert ob.llm_options(4) == {"num_thread": 3} and ob.llm_options(1) == {"num_thread": 1}
