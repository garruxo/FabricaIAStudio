import character_kit as ckit
import character_wizard as w


def test_bare_requests_are_guided_and_detailed_ones_are_not():
    for phrase in ("crea un personaje", "arma dos personajes", "hazme 3 personajes 3d", "oye créame un personaje nuevo"):
        assert w.wants_guide(phrase), phrase
    for phrase in ("crea un personaje hombre cojeando", "crea un personaje perro que se cae", "un personaje pirata rojo"):
        assert not w.wants_guide(phrase), phrase


def test_count_of_characters_is_bounded():
    assert w.count("crea un personaje") == 1
    assert w.count("arma dos personajes") == 2 and w.count("hazme 3 personajes") == 3
    assert w.count("crea 40 personajes") == w.MAX_CHARACTERS


def test_answers_build_the_same_phrase_the_written_path_understands():
    base, phrase = w.compose({"tipo": "hombre", "aspecto": "casual-hombre", "animo": "triste", "cuerpo": "gordo",
                              "movimiento": "cojo andando", "color": "ropa roja", "fondo": "fondo de noche"})
    p = ckit.variation(phrase, {"animaciones": ["Idle", "Walk", "Run"]}, seed=1)
    assert base == "casual-hombre"
    assert p["estilo"] == "cojera" and p["ancho"] == 1.25 and p["colores"] == {"ropa": ckit.COLORS["roja"]}


def test_unknown_or_foreign_answers_are_ignored():
    base, phrase = w.compose({"tipo": "hombre", "aspecto": "<script>", "movimiento": "rm -rf /", "color": "ropa roja"})
    assert base == "casual-hombre" and "rm" not in phrase and "script" not in phrase
    _, phrase = w.compose({"tipo": "animal", "aspecto": "perro", "cuerpo": "gordo", "color": "ropa roja"})
    assert phrase == "personaje"          # a un animal no se le pregunta ni cuerpo ni ropa


def test_old_people_walk_like_old_people_and_base_names_do_not_leak():
    _, phrase = w.compose({"tipo": "mayor", "aspecto": "medico-mayor", "movimiento": "quieto"})
    assert "mayor" not in phrase           # «Médico mayor» de pie no se convierte en andar de mayor
    _, phrase = w.compose({"tipo": "mayor", "aspecto": "abuela", "movimiento": "andando"})
    assert "persona mayor" in phrase


def test_steps_offer_every_type_with_its_aspects():
    steps = w.steps()
    assert [s["id"] for s in steps][:2] == ["tipo", "aspecto"]
    assert all(steps[1]["segun_tipo"][o["valor"]] for o in steps[0]["opciones"])
