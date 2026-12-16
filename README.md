# LibroIA

![Version](https://img.shields.io/badge/version-1.10.4-2456a6)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Platform](https://img.shields.io/badge/platform-Android%20%7C%20iOS%20PWA-555555)

An **audio-first conversational interview** that turns your spoken memories, criteria, and ideas into a professional manuscript — ready to export as PDF, print-ready PDF, and EPUB for Amazon KDP.

You talk. LibroIA interviews you one question at a time, builds the book structure in the background, drafts your chapters, designs a cover, and prepares publish-ready files. Your computer stays in control: the manuscript, audio, and API keys live locally in `app/data/`, excluded from this repository.

> LibroIA **does not publish to KDP**. It prepares the files (interior PDF, KDP interior PDF, print cover PDF, EPUB, and cover art). You upload them yourself and declare AI assistance where required.

## 📸 Preview

| Main Project Hub | Live Voice Interview with Clara |
| :---: | :---: |
| ![LibroIA Home Screen](docs/screenshots/mobile-home.png) | ![LibroIA Voice Interview](docs/screenshots/mobile-interview.png) |

*Audio-first PWA home hub (resume active manuscripts or start new book sessions) and conversational voice interview view with real-time chapter progress.*

## Contents

- [Screenshots](#screenshots)
- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Using it on your phone](#using-it-on-your-phone)
- [Interviewers and voices](#interviewers-and-voices)
- [Features](#features)
- [Architecture and structure](#architecture-and-structure)
- [Configuration and security](#configuration-and-security)
- [Development verification](#development-verification)
- [Troubleshooting](#troubleshooting)
- [License and disclaimer](#license-and-disclaimer)

## Screenshots

| Home: resume exactly where you left off | Interview: talk, the book builds itself |
|---|---|
| <img src="docs/screenshots/mobile-home.png" alt="LibroIA home with resume card and project types" width="100%"> | <img src="docs/screenshots/mobile-interview.png" alt="LibroIA voice interview with Clara, follow-up questions and microphone composer" width="100%"> |

| First-run guide in 3 steps | Settings: 13 skins with live previews |
|---|---|
| <img src="docs/screenshots/mobile-guide.png" alt="LibroIA quick guide: speak or type, the AI listens" width="100%"> | <img src="docs/screenshots/mobile-settings.png" alt="LibroIA appearance settings with 13 skin previews" width="100%"> |

*Screenshots captured from a demo project on a local sandbox — no personal data.*

## Highlights

- **Audio-first interview:** answer by voice (browser dictation with live interim text, or full recording transcribed with Whisper) or by typing. Hands-free mode talks and listens in turns, with voice commands to pause, resume, correct, and catch up.
- **Real editorial flow:** discovery → editable book plan → topic-by-topic interview → live chapter drafts. Nothing is invented: follow-ups start from something you actually said.
- **Background editorial worker:** while you keep talking, specialists digest your answers, score topic coverage, draft chapters, extract golden lines, and generate a visual per chapter — without blocking the conversation.
- **Publish-ready exports:** interior PDF, KDP interior PDF, print-cover PDF, and EPUB, plus generated cover art with a preflight checklist (empty chapters, pending cover, AI-disclosure declaration).
- **Resume exactly where you left off:** same tab, same project, same chapter after a reload.
- **Offline-safe answers:** interview replies are queued in IndexedDB and synced idempotently; the manuscript is never lost when the connection drops.
- **Works with or without API keys:** with no keys, a built-in local editorial bank keeps the whole flow usable. Add your own Gemini/Groq keys locally to enable real AI, neural voices, and transcription.
- **Privacy mode:** one switch blocks cloud speech engines (browser Web Speech, Edge TTS, Gemini Live) and warns instead of leaking audio or text.
- **Motivation built in:** streaks, sparks, shields, achievements, and session stats keep the daily writing habit alive.
- **13 skins, 5 type styles:** every appearance is a full token set (background, surfaces, bubbles, states) with a light/dark pair and mini-chat previews.

## How it works

```text
You speak or type
      │
      ▼
 Interviewer (Clara · Mateo · Vega · Sol · Nora · Enzo)
      │  one short question at a time, reacting to your last answer
      ▼
 Background worker ── digests · coverage · golden lines · drafts · visuals
      │
      ▼
 Manuscript ── plan, chapters, focus mode, beta read
      │
      ▼
 Cover + exports ── PDF · print PDF · EPUB ──► you upload to KDP
```

1. **Create a project** — a book, an article, or (soon) a research piece. Choose how you sign (real name or pen name) and your interviewer.
2. **Discovery** — short answers define audience, promise, tone, and structure. The plan is editable before the deep interview starts.
3. **Interview** — talk naturally. The interviewer reacts to a concrete detail, then asks one question. Mark a topic complete with ✓, «listo», or «siguiente».
4. **Manuscript** — chapters draft themselves in the background from your own words. Edit, correct answers, and re-run analysis at any point.
5. **Cover and export** — pick a cover direction, run the KDP preflight, and download print/digital files.

## Quick start

### Requirements

- Windows 10/11.
- Python 3.11 or later.
- Node.js 18 or later.
- Optional: `cloudflared`, only to open the app on your phone through an HTTPS tunnel.

### Recommended option: one-click launcher (Windows)

1. Clone or download the repository.
2. Double-click `iniciar.bat`.
3. It starts the backend (port 8000), the frontend (port 5173), and — if `cloudflared` is installed — a temporary HTTPS tunnel for your phone, saving the current URL and QR code locally.

### Manual start

```powershell
# Terminal 1 — backend (FastAPI + SQLite + editorial worker)
cd app\backend
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

```powershell
# Terminal 2 — frontend (Vite PWA)
cd app\frontend
npm install
npm run dev
```

> Do **not** use `--reload` on the backend: the editorial worker starts once at boot.

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Expected response:

```json
{"ok": true, "version": "1.10.4", "...": "..."}
```

Then open `http://127.0.0.1:5173/` locally, or the tunnel URL on your phone.

### Optional: phone access via Cloudflare Tunnel

```powershell
& 'C:\Program Files (x86)\cloudflared\cloudflared.exe' tunnel --url http://127.0.0.1:5173
```

Quick-tunnel URLs change on every restart. `iniciar.bat` regenerates the current URL into `ACCESO-MOVIL.txt` and the QR image `acceso-movil-qr.png` (both local-only and excluded from Git). On the phone, open the URL in Chrome and use **Add to Home screen** to install it as a PWA. The microphone is requested only when you tap record.

## Interviewers and voices

Six editorial personas, each with its own style, prompt, and neural voice profile:

| Persona | Role | Style |
|---|---|---|
| **Clara** | The calm producer | Listens between the lines, finds the exact phrase. |
| **Mateo** | The pushing presenter | Asks for the moment, the number, the proof. |
| **Vega** | The evidence journalist | Elegant contrast, surgical questions. |
| **Sol** | The storyteller | Finds the emotion and the detail that stays. |
| **Nora** | The ordering editor | Turns disorder into a structure that reads. |
| **Enzo** | The character narrator | Adds voice and tension to what you tell. |

Four voice profiles (Latino, Gemini, Radio, Neutral) are selectable in Settings, with instant voice samples. Dictation uses the recognition engine built into your phone/browser when available and falls back to Whisper transcription of the recorded audio.

## Features

| Area | Contents |
|---|---|
| **Home** | Resume card with manuscript progress, project types (book / article / research-soon), and the 3-step quick guide. |
| **Interview** | WhatsApp-style chat with voice notes (1×/1.5×/2×), live waveform while recording, hands-free turns, voice commands, catch-up, correct-and-reanalyse, attach sheet (visuals, summary, map, book). |
| **Manuscript (“Libro”)** | Editable plan with structure templates, live drafts per chapter, focus mode, beta-read notes, cover studio with templates, and KDP export preflight. |
| **Progress & Achievements** | Streaks, sparks, shields, levels, and achievements that reward showing up daily. |
| **Library** | Your finished and in-progress manuscripts with cover thumbnails. |
| **Settings** | 13 skins with previews, typography and bubble styles, voice profiles, API keys (masked, local-only), privacy mode, daily reminder and night-dark routine. |

### AI providers (configurable chains)

Provider chains are defined in `app/backend/config.py` and consumed by `providers.py`, so documentation, diagnostics, and runtime behaviour share one source of truth:

- **Chat / dialogue:** fast Gemini and Groq models for live conversation.
- **Synthesis (index, topics, drafts):** heavier Groq/Gemini models in the background worker.
- **Transcription:** Whisper large-v3 first, faster variants as fallback.
- **Speech:** Gemini TTS with local Edge TTS fallback, plus in-memory caching for repeats.
- **Images:** generated cover art and per-chapter visuals.

With no keys configured, LibroIA falls back to a local editorial bank so the complete flow still works for structure, planning, and export skeletons.

## Architecture and structure

```text
Phone / browser (PWA, React + Vite)
              │  dictation · chat · voice notes · offline outbox
              ▼
┌────────────────────────────┐        ┌─────────────────────────────┐
│  FastAPI backend (main.py) │◄──────►│ Editorial worker (pipeline) │
│  Projects · answers · TTS  │        │ Digests · drafts · visuals  │
│  stream · exports · sync   │        │ jobs recover after restart  │
└──────────┬─────────────────┘        └─────────────────────────────┘
           │
   ┌───────▼────────┐   ┌──────────────────┐   ┌────────────────────┐
   │ SQLite (local) │   │ AI providers     │   │ Files (local)      │
   │ projects, turns│   │ Gemini · Groq    │   │ audio, covers,     │
   │ jobs, usage    │   │ local fallbacks  │   │ EPUB/PDF exports   │
   └────────────────┘   └──────────────────┘   └────────────────────┘
```

```text
.
├── app/
│   ├── backend/
│   │   ├── main.py            API, interview flow, TTS streaming, sync
│   │   ├── engine.py          Editorial engine and project logic
│   │   ├── pipeline.py        Background worker (digests, drafts, visuals)
│   │   ├── providers.py       LLM / STT / TTS chains and local fallbacks
│   │   ├── config.py          Personas, skins, provider chains, voices
│   │   ├── db.py              SQLite schema and persistence
│   │   ├── export.py          PDF / print PDF / EPUB generation
│   │   ├── visuals.py         Chapter visuals and cover art helpers
│   │   ├── game.py            Streaks, sparks, achievements
│   │   ├── smoke_test.py      End-to-end smoke test (see below)
│   │   ├── test_core.py       Unit tests
│   │   └── requirements.txt   Python dependencies
│   ├── frontend/
│   │   ├── src/App.jsx        PWA interface (all screens and flows)
│   │   ├── src/api.js         API client
│   │   ├── src/offline.js     IndexedDB outbox and sync
│   │   ├── src/voicePreview.js Voice samples and prefetch
│   │   ├── public/            Icons, manifest, service worker
│   │   └── vite.config.js     Dev server and build config
│   └── fonts/                 Bundled fonts for PDF/EPUB export
├── docs/screenshots/          Screenshots used in this documentation
├── iniciar.bat                One-click launcher (backend + frontend + tunnel)
├── actualizar_acceso.py       Regenerates the local phone URL and QR code
├── DEVLOG.md                  Development history
├── 00-vision-y-flujo.md       Product vision and flow (Spanish)
└── app/data/                  Local database, audio, covers, exports (not versioned)
```

## Configuration and security

- **Your keys stay on your machine.** API keys are stored in the local vault under `app/data/` (with its secret key file), shown masked in Settings, and never sent anywhere except the provider you configured.
- **`app/data/` is excluded from Git** via `.gitignore`: database, recorded audio, covers, exports, usage ledger, and the vault key are never committed.
- **Privacy mode** blocks cloud speech engines. If no approved local/Groq engine is available, LibroIA warns instead of sending your words out.
- **The tunnel URL is temporary and private.** Anyone with the `trycloudflare.com` link can reach the app while your PC is on. Share it only with yourself; stop `cloudflared` to close access.
- **LAN exposure:** the backend binds to all interfaces so your phone can connect through the tunnel/on your network. Run it on a trusted network, and prefer the tunnel for phone access.
- **No publishing:** LibroIA prepares KDP files only. Before uploading, review the manuscript and complete the AI-content disclosure Amazon requires.

## Development verification

### Python

```powershell
cd app\backend
python -m py_compile main.py engine.py providers.py config.py db.py pipeline.py export.py game.py visuals.py
python -m unittest test_core -v
```

### Frontend

```powershell
cd app\frontend
npm install
npm run build
```

### End-to-end smoke test

With the backend running locally and the frontend built (`app/frontend/dist/` present):

```powershell
cd app\backend
python smoke_test.py
```

It covers the full flow — author identity on create, audio-first interview, discovery → plan → interview, background jobs with specialists, catch-up per chapter, voice switch, progress/streaks/badges, chapter visuals, skins and voice profiles, live drafts, cover, all export formats, save import/export, privacy mode — and cleans up its test projects afterwards.

## Troubleshooting

| Problem | Recommended action |
|---|---|
| Port 8000 or 5173 already in use | Close the previous LibroIA windows, then run `iniciar.bat` again. |
| The phone shows `DNS_PROBE_FINISHED_NXDOMAIN` | You opened an old tunnel URL. Quick-tunnel URLs change on restart: run `iniciar.bat`, open the new URL printed in `ACCESO-MOVIL.txt`, and re-add the Home-screen shortcut. |
| Recording stops by itself | Dictation is continuous now: it reopens after silences without losing text. Tap the square to send. In full-recording mode, use pause/resume. |
| The interviewer voice takes a few seconds | First-time neural voices are generated on demand and cached. Replays are near-instant. |
| No AI responses | You are in no-keys mode (local editorial bank). Add Gemini and/or Groq keys in Settings → keys; `health.keys` reports readiness without exposing them. |
| Black screen after installing an update | The PWA service worker caches the shell. Close and reopen the installed app; it fetches the new bundle automatically. |

## License and disclaimer

Distributed under the [MIT](LICENSE) license.

LibroIA helps you turn your own memories and ideas into a manuscript. Always review generated text before publishing, keep your original recordings and notes, and follow Amazon KDP's current policies (including AI-content disclosure) for your market.
