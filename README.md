# iLearner

> *"One project. One shared context. Multiple academic workflows."*

**iLearner v2.0.0** is a local-first desktop academic workspace built with **Next.js**, **FastAPI**, **SQLite**, and **Tauri v2** (Windows + macOS) in a refined **Frutiger Aero / Windows Vista Aero / Mac OS X Aqua** UI.

AI runs through your local **Antigravity Cloud** account (`agy acp` in an isolated no-tools sandbox) — **zero LLM API keys required**.

---

## Download Desktop Installer

Download the latest signed release for Windows or macOS from GitHub Releases:

**[Download Latest Release (`v2.0.0`) →](https://github.com/jurast17/iLearner/releases/latest)**

| Platform | Installer | Notes |
| --- | --- | --- |
| **Windows (x64)** | `iLearner_2.0.0_x64-setup.exe` | Branded NSIS installer (`currentUser`, no admin rights needed) |
| **macOS (Apple Silicon)** | `iLearner_2.0.0_aarch64.dmg` | For M1 / M2 / M3 / M4 Macs (`macOS 11.0+`) |
| **macOS (Intel)** | `iLearner_2.0.0_x64.dmg` | For Intel x86_64 Macs (`macOS 11.0+`) |

Every release ships signed **in-app auto-updates** (`latest.json` + `.sig` artifacts). Use **Check for Updates** in the desktop header bar to update & restart directly inside iLearner.

### First-Launch Security Notes (Unsigned Community Builds)

Because open-source releases do not yet carry paid Apple Developer / Windows Authenticode certificates:

- **Windows (SmartScreen):** If Windows Defender SmartScreen warns *"Windows protected your PC"*, click **More info** → **Run anyway**.
- **macOS (Gatekeeper):** If macOS says the app cannot be opened because the developer cannot be verified, open **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** (or right-click `iLearner.app` → **Open**).

---

## Quick Start (Desktop)

1. Install and launch **iLearner**.
2. Open **Settings → AI & Research** and verify **Antigravity Cloud Wrapper** status.
   - If not signed in yet, click **Sign In with Antigravity** (runs `agy login` — zero API keys stored).
   - Pick your preferred Gemini or Claude model for each academic role (`General`, `Research`, `Writing`, `Evaluation`, `Creative`) and check live quota meters.
3. *(Optional)* Under **Settings → AI & Research → Research APIs**, add a free **OpenAlex** API key and/or **Crossref** polite email for academic search and DOI verification.

---

## Highlights

- **Antigravity Cloud Wrapper (Zero LLM API Keys)**: Warm `agy acp` stdio JSON-RPC 2.0 client with ambient API-key env stripping, isolated no-tools sandbox (`.agents/agents/ilearner-brain.md` + `settings.strict.json`), permission/tool-call blocking, streaming `<think>` tag stripping, live `agy models`, and real-time `agy usage` quota meters.
- **University Requirements Parser & Deterministic Rule Engine**: Drop a `.pdf`/`.docx`/`.txt` guideline to auto-extract rules with `Explicit` / `Inferred` / `Uncertain` certainty tags, save reusable university profiles, and deterministically filter sources by language, domain blocklists, and publication year.
- **Research & Verified Citations (`citeproc-py`)**: Concurrent OpenAlex + Crossref search, authoritative DOI verification, and dynamic **DSTU 8302:2015** (Cyrillic-first), **APA 7**, **MLA 9**, **Chicago**, and **Harvard** formatting.
- **Three-Pane Writing Studio & DOCX Export**: Multi-agent **Performer → (Evaluator + Maverick) → Revise** loop bounded at `<= 2` cycles, immutable section version history, citation integrity checks, and profile-driven `.docx` export.
- **4-Layer Verification & Presentation Studio**: N-gram similarity, citation/profile compliance, claim & terminology audits, AI paper-to-presentation synthesis (with long-paper condensation), and editable 16:9 `.pptx` export.
- **Frutiger Aero / Clean Light & Dark Themes + Bilingual UI (`UA | EN`)**: 6 accent colors, reduced-motion toggle, local SQLite student profile, hot-backup ZIP restore, portable `.ilearner.zip` project sharing, and signed Tauri v2 auto-updates.

---

## Releasing a New Version

1. Bump the version in:
   - `frontend/package.json` (`npm version X.Y.Z --no-git-tag-version` inside `frontend/`)
   - `frontend/src-tauri/tauri.conf.json`
   - `frontend/src-tauri/Cargo.toml`
   - `backend/app/config.py`
2. Commit your release bump:
   ```bash
   git add -A && git commit -m "chore: release vX.Y.Z"
   ```
3. Tag and push to trigger the automated signed Windows + macOS GitHub Actions release build:
   ```bash
   git tag vX.Y.Z && git push origin main --tags
   ```

---

## Local Development

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and npm
- **Rust stable** (for Tauri desktop builds)
- **Antigravity CLI (`agy`)** signed in via `agy login`

### Backend & Tests
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend & Desktop Build
```powershell
cd frontend
npm.cmd install
npm.cmd run dev          # web dev server at http://localhost:3000
npm.cmd run build        # static export to frontend/out/
# Build Python sidecar first, then Tauri desktop installer:
..\backend\.venv\Scripts\python.exe ..\backend\scripts\build_sidecar.py
npm.cmd run tauri:build -- --bundles nsis
```
