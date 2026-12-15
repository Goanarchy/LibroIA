"""Pruebas rápidas sin red ni keys: python -m unittest -v test_core."""
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

import db
import main
import providers
from config import DEFAULT_SKIN, EDGE_ES_VOICES, LLM_CHAIN, STT_CHAIN, TTS_CHAIN, VOICE_PROFILES
from engine import brief_context, clean_transcript, golden_lines, is_platform_question
from providers import _local_stt, roboflow_projects, set_privacy_mode, vault


class CoreTests(unittest.TestCase):
    def test_transcript_is_literal(self):
        # El análisis debe trabajar sobre las palabras del autor, no sobre una
        # versión "arreglada": "No no" y "eh" pueden tener significado.
        self.assertEqual(clean_transcript("eh o sea muy muy claro, sí"), "eh o sea muy muy claro, sí")
        self.assertEqual(clean_transcript("No no, era era la casa"), "No no, era era la casa")
        self.assertEqual(clean_transcript("  hola   ,  mundo "), "hola , mundo")

    def test_stt_has_no_topic_bias_prompt(self):
        class _Response:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"text": "no no, era mi tía Rosa", "segments": []}

        with patch.object(providers.vault, "get", side_effect=lambda p: "k" if p == "groq" else None), \
             patch.object(providers.httpx, "post", return_value=_Response()) as post:
            out = providers.transcribe(b"audio", "nota.webm", "Título del tema que sesga")
        self.assertEqual(out["text"], "no no, era mi tía Rosa")
        self.assertNotIn("prompt", post.call_args.kwargs["data"])

    def test_stt_confidence_is_calibrated_and_keeps_verbatim_text(self):
        class _Response:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "text": "no no, era mi tía Rosa",
                    "segments": [{"avg_logprob": -0.14, "no_speech_prob": 0.0}],
                }

        with patch.object(providers.vault, "get", side_effect=lambda p: "k" if p == "groq" else None), \
             patch.object(providers.httpx, "post", return_value=_Response()):
            out = providers.transcribe(b"audio", "nota.webm", "tema que no debe sesgar")
        self.assertEqual(out["text"], "no no, era mi tía Rosa")
        self.assertGreaterEqual(out["confidence"], 0.8)
        self.assertEqual(out["provider"], "groq:whisper-large-v3")

    def test_stt_endpoint_returns_provider_text_verbatim(self):
        text = "eh o sea no no era la casa"
        with patch.object(main, "transcribe", return_value={
            "text": text, "confidence": 0.8, "provider": "fake",
        }):
            r = TestClient(main.app).post(
                "/api/stt", data={"project_id": "prueba"},
                files={"audio": ("nota.webm", b"audio", "audio/webm")},
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["text"], text)

    def test_platform_question_does_not_capture_real_answers(self):
        self.assertFalse(is_platform_question("¿Por qué pasó eso?"))
        self.assertFalse(is_platform_question("Cuéntame más sobre el tiempo que viví allí."))
        self.assertTrue(is_platform_question("¿Cómo funciona la app?"))

    def test_privacy_has_no_third_party_stt_or_live(self):
        set_privacy_mode(True)
        try:
            self.assertIsNone(_local_stt(b"audio", "nota.webm"))
            self.assertFalse(providers.live_status()["available"])
        finally:
            set_privacy_mode(False)

    def test_cost_rule_matches_project_routes(self):
        self.assertEqual(main._cost_rule("/api/projects/abc/answer")[0], "/api/projects/*/answer")
        self.assertEqual(main._cost_rule("/api/tts")[0], "/api/tts")

    def test_default_skin_is_gta_without_overwriting_saved_skin(self):
        self.assertEqual(DEFAULT_SKIN, "gta")
        with patch.object(main.db, "get_setting", return_value=""):
            self.assertEqual(main._current_skin(), "gta")
        with patch.object(main.db, "get_setting", return_value="editorial"):
            self.assertEqual(main._current_skin(), "editorial")

    def test_chains_only_use_gemini_groq_or_local(self):
        for entry in LLM_CHAIN:
            self.assertIn(entry["provider"], {"groq", "gemini", "local"})
        for spec in STT_CHAIN + TTS_CHAIN:
            self.assertIn(spec.partition(":")[0], {"groq", "gemini", "local"})

    def test_voice_profiles_use_real_edge_voices_with_latin_accent(self):
        for key, prof in VOICE_PROFILES.items():
            for voice in prof["edge"].values():
                self.assertIn(voice, EDGE_ES_VOICES, f"{key}: {voice} no existe en Edge")
        for key in ("latino", "gemini", "radio"):
            self.assertTrue(
                all(not v.startswith("es-ES-") for v in VOICE_PROFILES[key]["edge"].values()),
                key,
            )
        self.assertEqual(len(set(VOICE_PROFILES["latino"]["edge"].values())), 6)
        self.assertIn("latinoamericano", VOICE_PROFILES["gemini"]["style"])

    def test_local_tts_rejects_unknown_edge_voice(self):
        errors = []
        set_privacy_mode(False)
        try:
            with patch.object(providers, "_note_error",
                              side_effect=lambda name, exc: errors.append((name, str(exc)))):
                providers._local_tts(
                    "hola", {"key": "clara"},
                    profile={"edge": {"clara": "es-MX-JulioNeural"},
                             "order": "edge_first", "rate": "-3%"},
                )
        finally:
            set_privacy_mode(False)
        self.assertTrue(any("no disponible" in msg for _, msg in errors), errors)

    def test_golden_lines_ignores_fillers(self):
        turns = [
            {"role": "user", "text": "Eh o sea aprendí que la casa siempre era de mi abuela y nunca la vendimos."},
            {"role": "user", "text": "Aprendí que la casa siempre era de mi abuela y nunca la vendimos."},
        ]
        found = golden_lines(turns)
        self.assertEqual(len(found), 1)
        self.assertNotIn("eh", found[0]["text"].lower())

    def test_local_day(self):
        today = time.strftime("%Y-%m-%d", time.gmtime())
        self.assertTrue(main._valid_local_day(today))
        for value in ("2020-01-01", "no-fecha"):
            with self.assertRaises(Exception):
                main._valid_local_day(value)

    def test_vault_roundtrip(self):
        blob = vault.encrypt_bytes(b"partida de prueba \xf0\x9f\x93\x96")
        self.assertNotIn(b"partida de prueba", blob)
        self.assertEqual(vault.decrypt_bytes(blob), b"partida de prueba \xf0\x9f\x93\x96")

    def test_patch_meta_merges_and_bumps_revision(self):
        pid = "t" + uuid.uuid4().hex[:10]
        now = db.now()
        db.execute(
            "INSERT INTO projects(id,kind,title,subtitle,author,status,palette,persona,"
            "question_mode,answer_mode,stage,current_topic_id,target_words,meta_json,"
            "created_at,updated_at,meta_rev) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
            (pid, "book", "Prueba", "", "", "borrador", "editorial", "clara", "audio",
             "audio", main.DISCOVERY_STAGE_ID, "", 40000, '{"brief":{"tono":"cercano"}}', now, now),
        )
        try:
            before = db.get_project(pid)
            self.assertTrue(db.patch_meta(pid, {"fase": "prueba"}))
            after = db.get_project(pid)
            self.assertEqual(after["meta"]["brief"]["tono"], "cercano")
            self.assertEqual(after["meta"]["fase"], "prueba")
            self.assertEqual(after["meta_rev"], before["meta_rev"] + 1)
        finally:
            db.execute("DELETE FROM projects WHERE id=?", (pid,))

    def test_glossary_context(self):
        old = db.get_setting("glossary", "")
        try:
            db.set_setting("glossary", "Casa Verde | maestro Ibera")
            self.assertIn("Casa Verde", brief_context({"tono": "cercano"}, []))
        finally:
            db.set_setting("glossary", old)

    def test_model_chains_use_free_heads(self):
        models = [c["model"] for c in LLM_CHAIN]
        self.assertNotIn("gemini-3.1-pro-preview", models)
        self.assertIn("gemini-4-hydrogen", models)
        self.assertIn("gemini-3.5-flash-lite", models)
        chat_heads = [c["model"] for c in LLM_CHAIN if c["role"] == "chat"]
        self.assertEqual(chat_heads[0], "gemini-3.5-flash-lite")
        self.assertIn("openai/gpt-oss-120b", chat_heads)
        self.assertEqual(STT_CHAIN[0], "groq:whisper-large-v3")
        self.assertIn("groq:whisper-large-v3-turbo", STT_CHAIN)
        self.assertIn("gemini:gemini-3.5-transcribe", STT_CHAIN)
        self.assertIn("gemini:gemini-3.8-flash-tts", TTS_CHAIN)

    def test_privacy_mode_hides_visual_integrations(self):
        set_privacy_mode(True)
        try:
            self.assertEqual(roboflow_projects(), [])
        finally:
            set_privacy_mode(False)


if __name__ == "__main__":
    unittest.main()
