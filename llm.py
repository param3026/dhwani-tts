"""
Local Ollama integration for LLM-assisted TTS text cleaning.

Setup:
  1. Install Ollama from https://ollama.com
  2. Pull the recommended model:  ollama pull gemma3:4b
  3. Ollama runs as a local server on http://localhost:11434

Change OLLAMA_MODEL below to use a different installed model.
Recommended CPU-friendly models (in order of preference):
  - gemma3:4b     ~2.5 GB RAM  — good Indian language coverage
  - qwen2.5:3b    ~2.0 GB RAM  — strong multilingual support
  - llama3.2:3b   ~2.0 GB RAM  — solid general purpose
"""

import json
import urllib.error
import urllib.request

OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "qwen2.5:0.5b"  # fast, low-RAM, good Indian-language support
                                # pull with: ollama pull qwen2.5:0.5b
TIMEOUT_SECONDS = 120
MAX_CHUNK_CHARS = 2500

# Fallback priority list when OLLAMA_MODEL is not installed.
# Small models (0.5B-1B) are preferred for fast multi-user CPU use.
# qwen/gemma families have strong Indian-language coverage.
_MODEL_PRIORITY = [
    "qwen2.5:0.5b",                              # recommended: fast, multilingual
    "gemma3:1b", "qwen2.5:1.5b", "llama3.2:1b", # other small options
    "gemma3:4b", "gemma3:7b", "gemma3:12b",      # medium quality
    "qwen2.5:3b", "qwen2.5:7b",
    "qwen3:3b", "qwen3:8b",
    "llama3.2:3b", "llama3.1:8b",
    "phi4-mini", "phi3.5-mini",
]

_SYSTEM_PROMPT = """Clean the given text for Indian-language text-to-speech (TTS). Follow these rules exactly:

REMOVE (strip these, keep surrounding text):
- Markdown: **text** -> text, *text* -> text, ~~text~~ -> text, `text` -> text
- Code blocks: ```...``` -> remove entirely
- HTML tags: <br> <b> <div> etc -> remove tag, keep inner text
- URLs: http://... https://... -> remove
- Emails: user@example.com -> remove
- Footnotes: [1] [^1] -> remove

KEEP UNCHANGED:
- All non-ASCII Indian script text (Devanagari, Bengali, Malayalam, Telugu, Arabic/Urdu) - never modify, translate, or transliterate these characters
- Lines starting with # ## ### (headings for display)
- Blank lines between paragraphs
- All punctuation: । , . ! ?

RETURN: Only the cleaned text. No explanation. No "Here is the cleaned text:" prefix."""


def check_ollama(url: str = OLLAMA_URL) -> bool:
    """Return True if Ollama is running and reachable."""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def list_models(url: str = OLLAMA_URL) -> list[str]:
    """Return names of all installed Ollama models."""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=5) as resp:
            data = json.loads(resp.read())
            return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []


def model_is_ready(model: str = OLLAMA_MODEL, url: str = OLLAMA_URL) -> bool:
    """Return True if the exact model (or same tag family) is installed."""
    installed = list_models(url)
    return model in installed


def select_model(url: str = OLLAMA_URL) -> str:
    """
    Return the best available model for text cleaning.
    Uses OLLAMA_MODEL if installed; otherwise falls back through _MODEL_PRIORITY.
    Returns empty string if no suitable model is found.
    """
    installed = list_models(url)
    if not installed:
        return ""
    # Exact match for preferred model first
    if OLLAMA_MODEL in installed:
        return OLLAMA_MODEL
    # Walk priority list
    for candidate in _MODEL_PRIORITY:
        if candidate in installed:
            return candidate
    # Last resort: any non-embedding model that's installed
    for m in installed:
        if "embed" not in m.lower():
            return m
    return ""


_LANGUAGE_SCRIPTS = {
    "Hindi": "Hindi (Devanagari script — देवनागरी)",
    "Marathi": "Marathi (Devanagari script — देवनागरी)",
    "Bengali": "Bengali (Bengali script — বাংলা)",
    "Malayalam": "Malayalam (Malayalam script — മലയാളം)",
    "Telugu": "Telugu (Telugu script — తెలుగు)",
    "Urdu": "Urdu (Nastaliq/Arabic script — اردو)",
}


def _call_ollama(text: str, model: str, url: str, language_hint: str) -> str:
    """Send a single clean request to Ollama. Raises RuntimeError on failure."""
    full_hint = _LANGUAGE_SCRIPTS.get(language_hint, language_hint)
    system = _SYSTEM_PROMPT
    if full_hint:
        system += f"\n\nLanguage context: {full_hint}."
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ]
    body = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 4096},
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{url}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            result = json.loads(resp.read())
            content = result["message"]["content"].strip()
            return _strip_llm_preamble(content)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Ollama unavailable: {exc}") from exc
    except (KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unexpected Ollama response: {exc}") from exc


def _strip_llm_preamble(text: str) -> str:
    """Remove common LLM response prefixes that slipped through."""
    prefixes = (
        "here is the cleaned text:",
        "here is the cleaned version:",
        "here's the cleaned text:",
        "cleaned text:",
        "sure,",
        "certainly,",
    )
    lower = text.lower()
    for prefix in prefixes:
        if lower.startswith(prefix):
            text = text[len(prefix):].lstrip()
            break
    return text


def llm_clean_text(
    text: str,
    model: str = "",
    url: str = OLLAMA_URL,
    language_hint: str = "",
) -> str:
    """
    Clean text for TTS using a local Ollama model.
    Auto-selects the best available model if none is specified.
    Long texts are split into paragraph-sized chunks automatically.
    Raises RuntimeError if Ollama is unavailable or no suitable model is found.
    """
    active_model = model or select_model(url)
    if not active_model:
        raise RuntimeError("No suitable Ollama model is installed")
    if len(text) <= MAX_CHUNK_CHARS:
        return _call_ollama(text, active_model, url, language_hint)

    paragraphs = text.split("\n\n")
    groups: list[str] = []
    current: list[str] = []
    current_len = 0

    for para in paragraphs:
        cost = len(para) + 2
        if current_len + cost > MAX_CHUNK_CHARS and current:
            groups.append("\n\n".join(current))
            current = [para]
            current_len = cost
        else:
            current.append(para)
            current_len += cost

    if current:
        groups.append("\n\n".join(current))

    return "\n\n".join(
        _call_ollama(g, active_model, url, language_hint) for g in groups
    )
