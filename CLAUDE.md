# CLAUDE.md

## Project Overview

This is a local-first offline text-to-speech project for generating Indian-language audio from pasted text or uploaded text files. Text cleaning is optionally accelerated by a local Ollama LLM.

Primary components:

- `tts.py`: Piper TTS CLI, regex text cleaning, voice selection, WAV synthesis, and WAV-to-MP3 conversion.
- `llm.py`: Optional local Ollama integration for LLM-assisted text cleaning; falls back to regex if Ollama is unavailable.
- `app.py`: Flask web server, concurrent synthesis jobs, progress API, download API, and local audio streaming.
- `templates/index.html`: Bootstrap 5 dark-theme responsive interface.
- `static/app.js`: Browser interactions, synthesis progress polling, markdown renderer for cleaned text.
- `static/style.css`: Dark-theme application styling.
- `piper/runtime/`: Project-local Piper and ONNX runtime packages.
- `piper/models/`: Downloaded Piper `.onnx` voice models and `.onnx.json` configurations.
- `input/`: Raw and cleaned input text files.
- `audio/`: Generated WAV and MP3 files.
- `logs/`: CLI and Flask log files.
- `backup/`: Retired scripts and old generated artifacts.

## Running the Project

Run the Flask UI locally:

```powershell
C:/Python/python.exe d:/Projects/Ai-Study/app.py
```

Open:

```text
http://127.0.0.1:5000
```

List downloaded voices with the CLI:

```powershell
C:/Python/python.exe d:/Projects/Ai-Study/tts.py --list-voices
```

Generate CLI audio:

```powershell
C:/Python/python.exe d:/Projects/Ai-Study/tts.py --text "नमस्कार" --language hindi --gender male --artist Pratham --speed 1.0 --format wav --output consolidated-test.wav
```

## Offline Requirement

Do not introduce network-dependent TTS or UI dependencies.

- Piper synthesis must use `piper/runtime/` and `piper/models/` under the project folder.
- Bootstrap and Font Awesome assets must remain in `static/vendor/`.
- MP3 conversion must use the local FFmpeg executable from `imageio_ffmpeg`; no external conversion service may be used.
- Do not add remote CDN links to HTML or CSS.
- Do not delete downloaded models during normal UI operation.
- Indian-English is not currently a dedicated Piper voice option. Do not label an English voice as Indian-English unless a dedicated model is added and verified.
- Ollama runs on `localhost:11434` — it is a local server, not a remote network dependency. Text cleaning falls back to regex if Ollama is unavailable.

## Ollama LLM Text Cleaning

`llm.py` integrates with a locally-running Ollama server for intelligent text cleaning before TTS synthesis.

### How it works

1. `app.py` `/api/clean` calls `llm.llm_clean_text()` if Ollama is available.
2. If Ollama is unavailable or the call fails, it falls back to `tts.clean_story_text()` (regex-based).
3. After LLM cleaning, `tts.clean_story_text()` runs as a post-processing pass in both paths.
4. The cleaned text is displayed in the UI with markdown rendering (headers, paragraphs).
5. `tts.split_for_speech()` strips `# ## ###` heading markers before passing text to Piper.

### Model configuration

`llm.OLLAMA_MODEL` is the preferred model (default: `gemma3:4b`).  
`llm.select_model()` auto-detects the best available installed model from `llm._MODEL_PRIORITY`.

Recommended models (preferred → fallback):
- `qwen2.5:0.5b` — **default**; ~400 MB, fast on CPU, good Indian-language support; pull with `ollama pull qwen2.5:0.5b`
- `gemma3:1b` / `qwen2.5:1.5b` — slightly better quality, still small
- `gemma3:4b` / `qwen2.5:3b` — higher quality when resources allow
- `qwen3:8b` / `llama3.2:3b` — large models; best quality but slower

### Ollama status endpoint

`GET /api/ollama-status` returns:
```json
{ "available": true, "ollamaRunning": true, "modelReady": true,
  "model": "qwen3:8b", "installedModels": [...] }
```

## Supported Local Languages and Voices

Downloaded voice entries are cataloged in `tts.VOICE_CATALOG` in `tts.py`.

Current categories include:

- Bengali (1 voice)
- Hindi (3 voices)
- Malayalam (2 voices)
- Marathi (1 voice — only 1 exists in the entire Piper ecosystem)
- Telugu (3 voices)
- Urdu (2 voices)

A voice entry must include:

- Display language name
- Gender metadata
- Artist/model name
- Project-relative model folder
- A matching `.onnx` and `.onnx.json` pair

Add new models by extending `VOICE_CATALOG`, not by hardcoding model paths into routes or templates.

## Text and File Rules

All user-provided text must be preserved as a UTF-8 `.txt` file under `input/`.

- Pasted text: timestamped unique file.
- Uploaded `.txt` or `.md`: timestamped unique file; retain the original text content.
- Cleaned text: timestamped unique file; never use shared `story.txt` or `story_clean.txt` paths for concurrent web users.
- Generated audio: write under `audio/` using a unique job ID.
- Runtime errors and synthesis events: write under `logs/`.
- Do not expose absolute filesystem paths in browser responses unless explicitly required.

## Concurrency Rules

Flask jobs are tracked by a unique UUID in memory.

- Never overwrite a source, cleaned, temporary WAV, or final WAV between concurrent users.
- Temporary chunk files must contain the job ID.
- The `/api/progress/<job_id>`, `/api/download/<job_id>`, and `/api/audio/<job_id>` routes must resolve only that user's job.
- Treat `jobs` as in-memory state; restarting Flask clears progress history.
- A production multi-process deployment requires a persistent job store and shared audio storage.

## Audio Rules

- Piper synthesis defaults to mono WAV chunks.
- Preserve the selected language, speed, volume, pause, and Piper synthesis settings.
- Remove temporary chunk and temporary WAV files after use.
- WAV output is written directly under `audio/`.
- MP3 output is converted locally and the temporary WAV should be deleted after successful conversion.
- UI generation uses the full cleaned text unless a future duration limit is explicitly requested.

## UI Rules

- Use Bootstrap 5 locally from `static/vendor/bootstrap/`.
- Use Font Awesome locally from `static/vendor/fontawesome/` and `static/vendor/webfonts/`.
- Do not use Bootstrap or Font Awesome CDN links at runtime.
- Keep controls keyboard accessible and use visible labels.
- Mobile layout must remain usable at 320px width.
- Source text and voice settings are collapsible cards.
- Cleaned text is a separate non-collapsible card.
- Generated audio player is a separate non-collapsible card.
- Cleaning text minimizes only the Source text body.
- Generated audio should minimize only Voice settings.
- A progress bar is required during synthesis.
- The player must provide play, pause, stop, seek, and download controls.

## Coding Conventions for llm.py

- `llm.py` uses only Python stdlib (`urllib`, `json`) — no third-party HTTP library.
- `OLLAMA_URL` and `OLLAMA_MODEL` are the only user-configurable values.
- `llm_clean_text()` must never raise on Ollama unavailability — callers in `app.py` wrap it in try/except.
- Do not cache the model selection result; re-query at each request so hot-swapped models are picked up.

## Validation

Compile Python before changes are considered complete:

```powershell
C:/Python/python.exe -m py_compile d:/Projects/Ai-Study/app.py d:/Projects/Ai-Study/tts.py
```

Validate the CLI voice list:

```powershell
C:/Python/python.exe d:/Projects/Ai-Study/tts.py --list-voices
```

Perform a short local synthesis test:

```powershell
C:/Python/python.exe d:/Projects/Ai-Study/tts.py --text "नमस्कार" --language hindi --gender male --artist Pratham --duration 0.05 --format wav --output D:/Projects/Ai-Study/audio/validation.wav
```

Verify with no external network access:

- Piper model loading succeeds.
- Bootstrap loads from local static assets.
- Font Awesome loads from local static assets.
- MP3 conversion succeeds with local FFmpeg.
- Files are written under `input/`, `audio/`, and `logs/`.

## Coding Conventions

- Use Python type hints for new helper functions where practical.
- Use `pathlib.Path` for filesystem operations.
- Keep Flask routes in `app.py`.
- Keep reusable TTS and voice logic in `tts.py`.
- Keep browser behavior in `static/app.js`.
- Keep server-rendered structure in `templates/index.html`.
- Keep UI styling in `static/style.css`.
- Prefer small, explicit functions over duplicated synthesis logic.
- Log failures with the Flask or CLI logger, not only to the browser.
- Never start the Flask server automatically unless explicitly requested.
