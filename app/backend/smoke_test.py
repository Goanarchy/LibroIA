"""Prueba end-to-end v1.7: audio-first, progreso, visuales, skins y partidas portables."""
import io
import re
import time
import zipfile
from pathlib import Path

import httpx
from PIL import Image

BASE = "http://127.0.0.1:8000"
MEDIA = re.compile(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)")


def wait_build(client: httpx.Client, pid: str, timeout: float = 300.0) -> dict:
    """Espera a que la cola editorial termine; devuelve el último tablero visto."""
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        last = client.get(f"/api/projects/{pid}/build").json()
        jobs = last.get("jobs") or []
        if last.get("status") in ("idle", "error") and all(
            j["status"] in ("done", "error") for j in jobs
        ):
            return last
        time.sleep(0.5)
    return last


# Cada respuesta puede consultar hasta 3 modelos en la cadena de fallback.
with httpx.Client(base_url=BASE, timeout=300) as c:
    c.post("/api/settings/privacy", json={"enabled": False})
    h = c.get("/api/health").json()
    print("health:", h["ok"], "v" + h["version"], "keys:", h["keys"])
    assert h["version"] == "1.10.4"
    assert h["privacy_mode"] is False
    assert {
        "discovery", "memory", "chapter_budget", "resume", "catchup", "voice_switch",
        "wizard", "decisions", "embeddings", "observability", "live", "audio_first",
        "background_book", "specialists", "multi_project", "author_identity", "autosave",
        "save_import_export", "privacy_selector", "chapter_catchup", "golden_lines",
        "session_stats", "web_share",
    } <= set(h["capabilities"])
    assert {
        "chapter_visuals", "achievements", "voice_profiles", "full_skins", "fast_audio_queue",
    } <= set(h["capabilities"])
    assert h["personaDetails"]["clara"]["name"] == "Clara"
    assert h["paletteDetails"]["editorial"]["primary"] == "#A4643C"
    assert set(h["voiceProfiles"]) == {"latino", "gemini", "radio", "neutro"}
    assert h["voice_profile"] == "latino"
    assert set(h["paletteDetails"]) >= {"editorial", "duo", "gta", "sober", "noche", "atelier"}
    for name, p in h["paletteDetails"].items():
        for token in ("bg", "surface", "ink", "primary", "accent", "bubbleA", "bubbleU"):
            assert token in p, (name, token)

    m = c.get("/api/metrics").json()
    print("métricas:", m["ok"], "v" + m["version"], "live:", m["live"]["model"], m["live"]["available"])
    assert m["ok"] and isinstance(m["calls"], dict) and isinstance(m["last_ms"], dict)
    assert "privacy_mode" in m

    live = c.get("/api/live/status").json()
    assert live["model"] == "gemini-3.8-live"

    # El rediseño v1.5 debe estar compilado: wizard, identidad y burbujas legibles.
    assets_dir = Path(__file__).resolve().parents[1] / "frontend" / "dist" / "assets"
    bundles = list(assets_dir.glob("*.js"))
    styles = list(assets_dir.glob("*.css"))
    assert bundles and styles
    js = "".join(b.read_text(encoding="utf-8") for b in bundles)
    css = "".join(s.read_text(encoding="utf-8") for s in styles)
    assert "libroia-wizard-seen" in js, "falta el wizard inicial compilado"
    assert "Reanalizar" in js and "Ponerme al día" in js, "faltan las áreas v1.5"
    assert "--bubble-a-ink" in css and "--bubble-u-ink" in css, "burbujas sin contraste fijo"
    assert "Tu constancia" in js and "Pedir un visual" in js, "falta progreso o visuales v1.6"
    assert "Apariencia" in js and "Voz con personalidad" in js, "faltan skins o voces"
    assert "--on-primary" in css and "--bubble-a-bg" in css, "tokens de skin incompletos"

    options = c.get("/api/formats").json()
    print("formatos:", len(options["trims"]), "tamaños ·", sorted(options["trims"]),
          "· letras", options["font_sizes"])
    assert len(options["trims"]) >= 5 and len(options["font_sizes"]) >= 5
    assert len(options["paragraph_styles"]) >= 3
    assert options["default"]["trim"] == "6x9"

    pid = iid = None
    try:
        p = c.post("/api/projects", json={
            "kind": "book", "title": "El método de la idea clara",
            "hint": "Cómo convertir ideas dispersas en un libro que otros quieran leer",
            "palette": "editorial", "persona": "clara",
            "author_mode": "seudonimo", "author_name": "Luna Vega",
            "voice_first": True, "express": True,
            "format": {"trim": "5x8", "font_size": 13, "paragraph_style": "ample", "font_family": "sans"},
        }).json()
        pid = p["project"]["id"]
        print("project:", pid, "fase:", p["phase"], "autor:", p["author"],
              "modo:", p["project"]["question_mode"], "exprés:", p["project"]["meta"]["express"])
        assert p["phase"] == "discovery"
        assert p["phase_progress"]["percent"] == 0
        assert len(p["topics"]) == 9
        assert all(t["stage"] == "descubrimiento" for t in p["topics"])
        assert p["author"] == "Luna Vega" and p["author_mode"] == "seudonimo"
        assert p["voice_first"] is True
        assert p["project"]["question_mode"] == p["project"]["answer_mode"] == "audio"
        assert p["project"]["meta"]["express"] is True
        assert p["format"]["trim"] == "5x8" and p["format"]["font_size"] == 13
        assert "Antes de dibujar un solo capítulo" in p["turns"][0]["text"]

        # La primera respuesta analiza en segundo plano sin bloquear la charla.
        first = p["current"]
        a1 = c.post(f"/api/projects/{pid}/answer", json={
            "topic_id": first["id"],
            "text": "Es un libro de no ficción práctico para personas con ideas dispersas. "
                    "Quiero que suene cercano y con humor suave, como una charla de podcast con café. "
                    "Mi lector es alguien que tiene muchas notas y no sabe por dónde empezar.",
        }).json()
        print("descubrimiento 1:", a1["phase"], "cobertura:", a1["analysis"]["coverage"],
              "memoria:", len(a1["memory_added"]))
        assert a1["phase"] == "discovery"
        assert a1["mode"] == "full" and a1["tts_text"] and a1["tts_turn_id"]
        assert 0 <= a1["analysis"]["coverage"] <= 100
        build1 = wait_build(c, pid)
        print("motor:", build1["status"], build1["percent"], "%", "jobs:", len(build1["jobs"]),
              "pasos:", [j["kind"] for j in build1["jobs"]])
        assert build1["status"] == "idle" and build1["jobs"][-1]["status"] == "done"
        assert build1["percent"] >= 0
        assert a1["checkpoint"]["at"], "autoguardado tras responder"
        gp = c.get("/api/progress").json()
        print("autor:", gp["name"], "nivel", gp["level"], "racha", gp["streak"],
              "XP", gp["xp"], "insignias", len(gp["badges"]))
        assert gp["level"] >= 1 and gp["xp"] > 0
        assert {b["code"] for b in a1["progress_delta"]["badges"]} == {"first_answer"}
        assert any(t["role"] == "assistant" for t in a1["turns"])

        guard = 0
        while a1["phase"] == "discovery" and guard < 15:
            cur = a1["current"]
            a1 = c.post(f"/api/projects/{pid}/check", json={"topic_id": cur["id"]}).json()
            guard += 1
        print("descubrimiento completo:", a1["phase"], "capítulos:", len(a1["plan"]["chapters"]))
        assert a1["phase"] == "plan_ready", "el descubrimiento debe terminar en plan"
        assert len(a1["plan"]["chapters"]) >= 4
        assert a1["checkpoint"]["phase"] == "plan_ready"
        assert a1["turns"][-1]["meta_json"]["type"] == "plan"
        assert a1["stats"]["answers"] >= 1 and a1["stats"]["topics_total"] >= 9

        saved_cp = c.post(f"/api/projects/{pid}/checkpoint").json()
        print("checkpoint:", saved_cp["checkpoint"]["label"], saved_cp["checkpoint"]["percent"], "%")
        assert saved_cp["checkpoint"]["phase"] == "plan_ready"

        up = c.post(f"/api/projects/{pid}/catchup", json={}).json()
        print("catchup:", up["persona"], up["percent"], "%", "ideas:", len(up["ideas"]),
              "siguiente:", up["next"]["title"])
        assert up["ok"] and up["summary"]
        assert up["next"]["title"] and up["persona"] == "Clara"
        if not up["ideas"]:
            print("  catchup sin ideas aún: el modelo no extrajo memorias en esta pasada")
        after_up = c.get(f"/api/projects/{pid}").json()
        assert any((t.get("meta_json") or {}).get("type") == "catchup" for t in after_up["turns"])

        final_format = {
            "trim": "5.5x8.5", "font_size": 12, "paragraph_style": "normal", "font_family": "sans",
        }
        chapters = [dict(x) for x in a1["plan"]["chapters"]]
        chapters[0]["title"] = "El primer capítulo, editado"
        plan = c.post(f"/api/projects/{pid}/plan/confirm", json={
            "chapters": chapters,
            "extra_topics": [{"id": "custom-smoke", "stage": "promesa",
                              "title": "Promesa al lector", "question": "¿Qué cambiará para quien lo lea?"}],
            "target_words": 38000,
            "format": final_format,
        }).json()
        print("plan confirmado:", plan["plan"]["chapters"][0]["title"],
              "tema extra:", any(t["title"] == "Promesa al lector" for t in plan["topics"]),
              "objetivo:", plan["project"]["target_words"])
        assert plan["phase"] == "interview"
        assert plan["author"] == "Luna Vega"
        assert plan["format"]["trim"] == "5.5x8.5"
        assert "5,5" in plan["turns"][-2]["text"]
        assert plan["current_budget"]["trim"] == "5,5 × 8,5 in"
        assert plan["current_budget"]["target_words"] >= 1000

        # Catch-up por capítulo: el resumen se acota y la continuación sigue exacta.
        chapter_no = int(chapters[0]["no"])
        up_ch = c.post(f"/api/projects/{pid}/catchup", json={"chapter_no": chapter_no}).json()
        print("catchup capítulo:", up_ch["chapter"], up_ch["summary"][:70])
        assert up_ch["chapter"] == chapter_no and up_ch["summary"] and up_ch["next"]["title"]

        voiced = c.post(f"/api/projects/{pid}/settings", json={
            "question_mode": "audio", "answer_mode": "audio",
        }).json()
        assert voiced["project"]["question_mode"] == voiced["project"]["answer_mode"] == "audio"
        typed = c.post(f"/api/projects/{pid}/settings", json={
            "question_mode": "text", "answer_mode": "text",
        }).json()
        assert typed["project"]["question_mode"] == typed["project"]["answer_mode"] == "text"
        print("switch audio/texto OK")

        voice = c.post("/api/tts", json={"text": "Hola, soy Clara. ¿Qué momento lo cambió todo?", "persona": "clara"})
        print("voz:", voice.status_code, len(voice.content), "bytes", voice.headers.get("x-provider"))
        assert voice.status_code == 200 and len(voice.content) > 1000
        provider = voice.headers.get("x-provider") or ""
        assert "DaliaNeural" in provider or provider.startswith("gemini:"), \
            "voz latina (Neural local o Gemini con estilo latino)"

        before = len(plan["turns"])
        ask = c.post(f"/api/projects/{pid}/ask", json={"question": "¿Qué sigue y cómo exporto el libro?"}).json()
        print("ask:", len(ask["turns"]) - before, "turnos ·", ask["turns"][-1]["text"][:90])
        assert len(ask["turns"][-1]["text"]) > 20

        topic = ask["current"]
        a = c.post(f"/api/projects/{pid}/answer", json={
            "topic_id": topic["id"],
            "text": "La idea nació en 2019, cuando un cliente me preguntó por qué sus notas nunca se convertían en decisiones. "
                    "Montamos un plan de 90 días y en 2021 ayudó a 40 personas a publicar su primer libro.",
            "mode": "chat", "hands_free": True,
        }).json()
        print("answer score:", a["analysis"]["score"], "cobertura:", a["analysis"]["coverage"],
              "followup:", bool(a.get("followup")))
        assert a["mode"] == "chat" and a["tts_text"] and a["tts_turn_id"]
        assert a["analysis"]["score"] >= 0
        assert a["stats"]["answers"] >= 2

        thin = next(t for t in a["topics"] if t["stage"] == "autor" and t["id"] != topic["id"])
        gap = c.post(f"/api/projects/{pid}/answer", json={"topic_id": thin["id"], "text": "Sí, mucho."}).json()
        print("brecha cerrada:", bool(gap.get("followup")))

        content = next(t for t in gap["topics"] if t["stage"] == "contenido")
        c.post(f"/api/projects/{pid}/answer", json={
            "topic_id": content["id"],
            "text": "En 2021 una clienta llegó con 200 notas y en seis semanas publicó su primer ebook; vendió 600 copias.",
        })
        ck = c.post(f"/api/projects/{pid}/check", json={"topic_id": content["id"]}).json()
        print("progress:", ck["progress"], "drafts:", len(ck["drafts"]),
              "capítulos con barra:", len(ck["chapter_progress"]))
        assert ck["drafts"] and ck["chapter_progress"]
        assert all(0 <= ch["percent"] <= 100 for ch in ck["chapter_progress"])
        build2 = wait_build(c, pid)
        print("motor tras capítulo:", build2["status"], build2["percent"], "%")
        assert build2["status"] == "idle" and build2["percent"] > 0
        assert ck["golden_lines"] or build2["percent"] > 0

        # Visual pedido tras un audio: se guarda en el capítulo y se puede servir.
        vis = c.post(f"/api/projects/{pid}/visual", json={
            "kind": "chart", "instruction": "gráfico de los 90 días y 40 personas",
            "chapter_no": 1,
        }).json()
        print("visual:", vis["asset"]["kind"], vis["asset"]["source"],
              "insignia:", vis["badge"]["code"])
        assert vis["ok"] and vis["asset"]["path"] and vis["badge"]["code"] == "visual"
        vr = c.get(vis["asset"]["url"])
        assert vr.status_code == 200 and len(vr.content) > 500
        assert len(c.get(f"/api/projects/{pid}/visuals").json()["assets"]) == 1

        # Una corrección vuelve a analizar, reordenar y unir todo en background.
        rev = c.post(f"/api/projects/{pid}/revise", json={
            "text": "Corrijo: el año fue 2022. Añade que se vendió en 12 países y que quiero un capítulo sobre errores.",
        }).json()
        print("revisión:", rev["revision"]["type"], "ideas:", len(rev["organized"]["ideas"]))
        assert rev["ok"] and rev["revision"]["text"]
        build3 = wait_build(c, pid)
        print("reanálisis:", build3["status"], "jobs:", [j["kind"] for j in build3["jobs"]])
        assert build3["status"] == "idle"
        assert any(j["kind"] == "rebuild" and j["status"] == "done" for j in build3["jobs"])
        assert rev["stats"]["answers"] >= 2
        turns_before_settings = len(rev["turns"])

        cv = c.post(f"/api/projects/{pid}/cover", json={
            "palette": "cool", "style": "minimal", "subtitle": "De la idea dispersa al libro terminado",
        }).json()
        print("cover:", cv["url"], "fallback:", cv["fallback"])
        assert cv["ok"] and cv["url"]

        ex = c.post(f"/api/projects/{pid}/export", json={
            "formats": ["pdf", "pdf_kdp", "epub", "cover_print"],
        }).json()
        print("export:", sorted(ex["files"]))
        for name, url in ex["files"].items():
            r = c.get(url)
            assert r.status_code == 200 and len(r.content) > 1000
            box = MEDIA.search(r.content)
            if name in ("pdf", "pdf_kdp") and box:
                w, ht = float(box.group(1)), float(box.group(2))
                print("  MediaBox:", round(w, 1), "×", round(ht, 1), "pt")
                assert abs(w - 5.5 * 72) < 1 and abs(ht - 8.5 * 72) < 1
            if name == "cover_print" and box:
                ht = float(box.group(2))
                assert abs(ht - (8.5 + 0.25) * 72) < 1
            if name == "cover_png":
                im = Image.open(io.BytesIO(r.content))
                print("  PNG:", im.size)
                assert abs(im.width / im.height - 5.5 / 8.5) < 0.02
            if name == "epub":
                with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                    css = b"".join(z.read(n) for n in z.namelist() if n.endswith(".css"))
                    xhtml = b"".join(z.read(n) for n in z.namelist() if "cap" in n and n.endswith(".xhtml"))
                assert b"font-size: 12pt" in css and b"font-family: Arial" in css
                assert b"style.css" in xhtml
                assert any("images/visual" in n for n in z.namelist()), "el visual debe viajar en el EPUB"
                print("  EPUB: tipografía, cuerpo y visual del capítulo aplicados")
        print("archivos verificados")

        changed = c.post(f"/api/projects/{pid}/settings", json={
            "format": {"trim": "7x10", "font_size": 10, "paragraph_style": "compact", "font_family": "serif"},
        }).json()
        print("formato reajustado:", changed["format"]["label"], changed["format"]["font_size"], "pt")
        assert changed["format"]["trim"] == "7x10"
        assert len(changed["turns"]) == turns_before_settings

        # Partida portable: nada de lo conversado se olvida al restore.
        save = c.get(f"/api/projects/{pid}/save").json()
        print("save:", save["format"], "v" + save["version"],
              "temas:", len(save["topics"]), "turnos:", len(save["turns"]))
        assert save["format"] == "libroia-save-v1.7"
        assert "chapter_assets" in save
        assert save["project"]["author"] == "Luna Vega"
        imported = c.post("/api/projects/import", json={"data": save}).json()
        iid = imported["project"]["id"]
        print("import:", iid, "autor:", imported["author"], "turnos:", len(imported["turns"]))
        assert iid != pid and imported["author"] == "Luna Vega"
        assert len(imported["turns"]) == len(save["turns"])
        assert len(imported["topics"]) == len(save["topics"])
        build4 = wait_build(c, iid)
        assert build4["status"] in ("idle", "error"), build4

        # Perfil de voz y skin: se guardan en ajustes globales y se reflejan en health.
        vs = c.post("/api/settings/voice", json={"profile": "neutro"}).json()
        print("voz:", vs["profile"], "perfiles:", len(vs["profiles"]))
        assert vs["ok"] and vs["profile"] == "neutro"
        assert c.post("/api/settings/voice", json={"profile": "latino"}).json()["profile"] == "latino"
        sk = c.post("/api/settings/skin", json={"skin": "gta"}).json()
        print("skin:", sk["skin"], "tokens:", len(sk["palette"]))
        assert sk["ok"] and sk["skin"] == "gta" and "bubbleA" in sk["palette"]
        assert c.post("/api/settings/skin", json={"skin": "editorial"}).json()["skin"] == "editorial"
        # La instalación limpia arranca en GTA: el smoke deja el estado final ahí.
        assert c.post("/api/settings/skin", json={"skin": "gta"}).json()["skin"] == "gta"
        assert c.get("/api/health").json()["skin"] == "gta"

        # Selector de privacidad: cambia la cadena, no silencia la app.
        assert c.get("/api/settings/privacy").json()["enabled"] is False
        on = c.post("/api/settings/privacy", json={"enabled": True}).json()
        print("privacidad:", on["enabled"], on["note"][:60])
        assert on["enabled"] is True and "Groq" in on["note"]
        assert c.get("/api/health").json()["privacy_mode"] is True
        off = c.post("/api/settings/privacy", json={"enabled": False}).json()
        assert off["enabled"] is False
    finally:
        for candidate in (iid, pid):
            if candidate:
                c.delete(f"/api/projects/{candidate}")
        c.post("/api/settings/privacy", json={"enabled": False})
        # Los proyectos creados por la verificación manual en el teléfono no
        # pertenecen al smoke test: solo deben desaparecer los suyos.
        remaining = {p["id"] for p in c.get("/api/projects").json()}
        leaked = remaining & {pid, iid}
        print("proyectos de prueba restantes:", sorted(leaked))
        assert leaked == set(), "no deben quedar proyectos del smoke test"
