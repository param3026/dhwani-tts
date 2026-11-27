import argparse
import threading
import uuid
import wave
from pathlib import Path
import logging

from flask import Flask, jsonify, render_template, request, send_file

import tts

APP_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = APP_ROOT / "audio"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = APP_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__, template_folder="templates", static_folder="static")
jobs = {}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
LOGGER = logging.getLogger("offline-tts-web")


def get_voices():
    voices = []
    for key, voice in tts.VOICE_CATALOG.items():
        folder = tts.PIPER_ROOT / voice["folder"]
        model = next(folder.glob("*.onnx"), None)
        if not model:
            continue
        config = Path(str(model) + ".json")
        if not config.exists():
            continue
        voices.append({
            "id": key,
            "language": voice["name"],
            "gender": voice["gender"],
            "artist": voice["artist"],
        })
    return voices


def clean_text(text: str) -> str:
    return tts.clean_story_text(text)


def build_args(payload, filename):
    args = argparse.Namespace(
        language=payload.get("language", "marathi"),
        gender=payload.get("gender", "any"),
        artist=payload.get("artist", ""),
        speaker=payload.get("speaker"),
        speed=float(payload.get("speed", 1.0)),
        length_scale=None,
        noise_scale=float(payload.get("noiseScale", 0.5)),
        noise_w=float(payload.get("noiseW", 0.333)),
        volume=float(payload.get("volume", 1.0)),
        normalize=bool(payload.get("normalize", True)),
        pause_seconds=float(payload.get("pause", 0.25)),
        duration_minutes=float(payload.get("duration", 3.0)),
        max_chars=int(payload.get("maxChars", 180)),
        mp3_bitrate=payload.get("mp3Bitrate", "192k"),
        output=str(filename),
    )
    if args.speaker is None:
        args.speaker = payload.get("speaker")
    if args.length_scale is None:
        args.length_scale = 1.0 / args.speed
    return args


def run_generation(job_id, text, payload):
    job = jobs[job_id]
    try:
        job.update(status="cleaning", progress=8, message="Cleaning narration text...")
        text = clean_text(text)
        if not text:
            raise RuntimeError("No usable text was found")

        cleaned_path = tts.save_cleaned_text(text, f"job-{job_id}")
        LOGGER.info("Saved cleaned job text: %s", cleaned_path)

        job.update(status="loading", progress=15, message="Loading local Piper model...")
        args = build_args(payload, OUTPUT_DIR / f"{job_id}.{payload.get('format', 'wav')}")
        voice, model, config = tts.find_voice(args)

        if args.speaker is None:
            if voice["folder"] == "mr_IN-google-medium":
                args.speaker = 2 if args.gender == "female" else 1
            else:
                args.speaker = 0

        job.update(status="synthesizing", progress=22, message="Synthesizing speech locally...")

        job_output = OUTPUT_DIR / f"{job_id}.wav"
        args.output = str(job_output)
        model_voice = tts.PiperVoice.load(str(model), str(config))
        synth_config = tts.SynthesisConfig(
            speaker_id=args.speaker,
            length_scale=args.length_scale,
            noise_scale=args.noise_scale,
            noise_w_scale=args.noise_w,
            volume=args.volume,
            normalize_audio=args.normalize,
        )

        chunks = tts.split_for_speech(text, args.max_chars)
        if not chunks:
            raise RuntimeError("No speech chunks could be created")

        target_samples = int(model_voice.config.sample_rate * args.duration_minutes * 60)
        produced_samples = 0

        with wave.open(str(job_output), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(model_voice.config.sample_rate)

            for index, chunk in enumerate(chunks, 1):
                if produced_samples >= target_samples:
                    break

                chunk_path = OUTPUT_DIR / f".{job_id}_{index}.wav"
                with wave.open(str(chunk_path), "wb") as chunk_output:
                    model_voice.synthesize_wav(chunk, chunk_output, syn_config=synth_config)

                with wave.open(str(chunk_path), "rb") as chunk_input:
                    frames = chunk_input.readframes(chunk_input.getnframes())
                chunk_path.unlink(missing_ok=True)

                output.writeframes(frames)
                produced_samples += len(frames) // 2

                if produced_samples < target_samples:
                    pause_frames = int(model_voice.config.sample_rate * args.pause_seconds)
                    if pause_frames:
                        output.writeframes(b"\0\0" * pause_frames)
                        produced_samples += pause_frames

                progress = 22 + int((produced_samples / max(target_samples, 1)) * 68)
                progress = min(progress, 90)
                job.update(
                    progress=progress,
                    message=f"Synthesizing chunk {index} of {len(chunks)}",
                )

        with wave.open(str(job_output), "rb") as result:
            duration = result.getnframes() / result.getframerate()

        final_path = job_output
        if payload.get("format", "wav") == "mp3":
            job.update(status="encoding", progress=92, message="Encoding MP3 locally...")
            final_path = OUTPUT_DIR / f"{job_id}.mp3"
            tts.wav_to_mp3(job_output, final_path, args.mp3_bitrate)
            job_output.unlink(missing_ok=True)

        LOGGER.info("Job %s complete: %s (%.1f seconds)", job_id, final_path, duration)
        job.update(
            status="complete",
            progress=100,
            message="Audio ready",
            cleanedText=text,
            cleanedFile=str(cleaned_path),
            duration=round(duration, 1),
            downloadUrl=f"/api/download/{job_id}",
            filename=final_path.name,
        )
    except Exception as exc:
        LOGGER.exception("Job %s failed", job_id)
        job.update(status="error", progress=100, message=str(exc))


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/voices")
def api_voices():
    return jsonify({"voices": get_voices(), "englishIndian": False})


@app.route("/api/clean", methods=["POST"])
def api_clean():
    payload = request.get_json(silent=True) or {}
    text = payload.get("text", "")
    cleaned = clean_text(text)
    input_path = None
    if text.strip():
        input_path = tts.save_input_text(text, "web-pasted")
    return jsonify({
        "cleanedText": cleaned,
        "wordCount": len(cleaned.split()),
        "inputFile": str(input_path) if input_path else None,
    })


@app.route("/api/upload", methods=["POST"])
def api_upload():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Choose a text file"}), 400

    if not upload.filename.lower().endswith((".txt", ".md")):
        return jsonify({"error": "Only .txt or .md text files are supported"}), 400

    try:
        text = upload.read().decode("utf-8")
    except UnicodeDecodeError:
        return jsonify({"error": "The text file must use UTF-8 encoding"}), 400

    cleaned = clean_text(text)
    input_path = tts.save_input_text(text, f"upload-{Path(upload.filename).stem}")
    return jsonify({
        "text": text,
        "cleanedText": cleaned,
        "wordCount": len(cleaned.split()),
        "inputFile": str(input_path),
    })


@app.route("/api/generate", methods=["POST"])
def api_generate():
    payload = request.get_json(silent=True) or {}
    text = payload.get("text", "")
    if not text.strip():
        return jsonify({"error": "Enter or upload text before generating audio"}), 400

    input_path = tts.save_input_text(text, "web-generation")
    LOGGER.info("Saved generation input: %s", input_path)

    job_id = uuid.uuid4().hex
    jobs[job_id] = {
        "status": "queued",
        "progress": 2,
        "message": "Preparing local synthesis...",
        "inputFile": str(input_path),
    }
    thread = threading.Thread(target=run_generation, args=(job_id, text, payload), daemon=True)
    thread.start()
    return jsonify({"jobId": job_id})


@app.route("/api/progress/<job_id>")
def api_progress(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/download/<job_id>")
def api_download(job_id):
    job = jobs.get(job_id)
    if not job or job.get("status") != "complete":
        return jsonify({"error": "Audio is not ready"}), 404

    path = OUTPUT_DIR / job["filename"]
    if not path.exists():
        return jsonify({"error": "Generated file was removed"}), 404

    return send_file(path, as_attachment=True, download_name=job["filename"])


@app.route("/api/audio/<job_id>")
def api_audio(job_id):
    job = jobs.get(job_id)
    if not job or job.get("status") != "complete":
        return jsonify({"error": "Audio is not ready"}), 404

    path = OUTPUT_DIR / job["filename"]
    if not path.exists():
        return jsonify({"error": "Generated file was removed"}), 404

    mimetype = "audio/mpeg" if path.suffix.lower() == ".mp3" else "audio/wav"
    return send_file(path, mimetype=mimetype, as_attachment=False)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
