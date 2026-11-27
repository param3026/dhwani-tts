# Dhwani — ध्वनि

**Dhwani** (ध्वनि) means *resonance* or *sound* in Sanskrit — a fitting name for an offline Indian-language text-to-speech studio.

Dhwani converts written Indian-language text into natural-sounding speech, entirely on your machine. No internet connection, no cloud API, no data leaves your device.

---

## Features

- **100% offline** — synthesis runs locally using [Piper TTS](https://github.com/rhasspy/piper) and downloaded ONNX voice models
- **6 Indian languages** — Bengali, Hindi, Marathi, Malayalam, Telugu, Urdu
- **12 voices** — multiple speakers per language with male/female options
- **WAV and MP3 output** — MP3 conversion via local FFmpeg (all bitrate options: 128–320 kbps)
- **Text cleaning** — removes markdown symbols, invisible Unicode chars, URLs, HTML tags, normalises blank lines
- **Editable cleaned preview** — review and edit cleaned text before generating audio
- **Built-in audio player** — play, pause, stop, rewind 10 s, seek, download
- **Concurrent jobs** — multiple users can generate audio simultaneously
- **Dark-theme UI** — responsive Bootstrap 5 interface, works on mobile

---

## Supported Voices

| Language   | Gender | Speaker     |
|------------|--------|-------------|
| Bengali    | Female | Google      |
| Hindi      | Male   | Pratham     |
| Hindi      | Female | Priyamvada  |
| Hindi      | Male   | Rohan       |
| Malayalam  | Male   | Arjun       |
| Malayalam  | Female | Meera       |
| Marathi    | —      | Google      |
| Telugu     | Female | Maya        |
| Telugu     | Female | Padmavathi  |
| Telugu     | Male   | Venkatesh   |
| Urdu       | Female | Aegis       |
| Urdu       | Male   | Fasih       |

---

## Tech Stack

| Layer        | Technology |
|--------------|------------|
| TTS engine   | [Piper TTS](https://github.com/rhasspy/piper) + ONNX Runtime |
| Backend      | Python 3.11 · Flask |
| Audio        | WAV (wave stdlib) · MP3 (FFmpeg via imageio-ffmpeg) |
| Frontend     | Bootstrap 5 · Vanilla JS · Font Awesome |
| All assets   | Served locally — zero CDN dependencies |

---

## Project Structure

```
dhwani-tts/
├── app.py                  # Flask server, routes, job queue
├── tts.py                  # Piper synthesis, voice catalog, text cleaning
├── llm.py                  # Optional Ollama LLM text cleaning (falls back to regex)
├── requirements.txt
├── templates/
│   └── index.html          # Single-page UI
├── static/
│   ├── app.js              # Browser logic
│   ├── style.css           # Dark theme
│   └── vendor/             # Bootstrap 5 + Font Awesome (offline)
├── piper/
│   ├── models/             # Downloaded .onnx voice models  ← not in git
│   └── runtime/            # Piper + ONNX Python packages   ← not in git
├── audio/                  # Generated WAV/MP3 files        ← not in git
├── input/                  # Saved input text files         ← not in git
└── logs/                   # App and synthesis logs         ← not in git
```

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/param3026/dhwani-tts.git
cd dhwani-tts
```

### 2. Install Python dependencies

```bash
pip install Flask imageio-ffmpeg
```

### 3. Install Piper runtime

Download and extract the Piper runtime packages into `piper/runtime/` so the directory contains a `piper/` Python package. See the [Piper releases](https://github.com/rhasspy/piper/releases) for the appropriate wheel for your OS.

### 4. Download voice models

Models go in `piper/models/<model-folder>/` as a `.onnx` + `.onnx.json` pair.  
Download from the [Piper Voices repository](https://huggingface.co/rhasspy/piper-voices).

Example for Hindi – Pratham:
```bash
mkdir -p piper/models/hi_IN-pratham-medium
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main
curl -L "$BASE/hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx" \
     -o piper/models/hi_IN-pratham-medium/hi_IN-pratham-medium.onnx
curl -L "$BASE/hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx.json" \
     -o piper/models/hi_IN-pratham-medium/hi_IN-pratham-medium.onnx.json
```

Add each voice you want to `tts.VOICE_CATALOG` in `tts.py`.

### 5. Run the app

```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser.

---

## Optional: LLM Text Cleaning

Dhwani can use a locally-running [Ollama](https://ollama.com) model to intelligently clean text before synthesis (removes markdown, HTML, expands abbreviations).

```bash
ollama pull qwen2.5:0.5b   # fast, good Indian-language support
```

The app auto-detects Ollama on startup and falls back to regex cleaning if it is unavailable.

---

## CLI Usage

```bash
# List downloaded voices
python tts.py --list-voices

# Synthesise from text
python tts.py --text "नमस्कार" --language hindi --gender male --artist Pratham \
              --speed 1.0 --format mp3 --output audio/hello.mp3
```

---

## About

Dhwani was built to make Indian-language audio production accessible offline — useful for educators, storytellers, accessibility tools, and content creators who work with regional languages.

The name **Dhwani** (ध्वनि) is used across Hindi, Marathi, Gujarati, and other Indian languages to mean *sound* or *resonance* — the fundamental quality of spoken language.

---

## License

MIT
