import argparse
import datetime
import logging
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_ROOT / "piper" / "runtime"))

PIPER_ROOT = APP_ROOT / "piper" / "models"

from piper.config import SynthesisConfig
from piper.voice import PiperVoice

VOICE_CATALOG = {
    "bn": {"name": "Bengali", "gender": "female", "artist": "Google", "folder": "bn_BD-google-medium"},
    "hi_pratham": {"name": "Hindi", "gender": "male", "artist": "Pratham", "folder": "hi_IN-pratham-medium"},
    "hi_priyamvada": {"name": "Hindi", "gender": "female", "artist": "Priyamvada", "folder": "hi_IN-priyamvada-medium"},
    "hi_rohan": {"name": "Hindi", "gender": "male", "artist": "Rohan", "folder": "hi_IN-rohan-medium"},
    "ml_arjun": {"name": "Malayalam", "gender": "male", "artist": "Arjun", "folder": "ml_IN-arjun-medium"},
    "ml_meera": {"name": "Malayalam", "gender": "female", "artist": "Meera", "folder": "ml_IN-meera-medium"},
    "mr_google": {"name": "Marathi", "gender": "any", "artist": "Google", "folder": "mr_IN-google-medium"},
    "te_maya": {"name": "Telugu", "gender": "female", "artist": "Maya", "folder": "te_IN-maya-medium"},
    "te_padma": {"name": "Telugu", "gender": "female", "artist": "Padmavathi", "folder": "te_IN-padmavathi-medium"},
    "te_venkatesh": {"name": "Telugu", "gender": "male", "artist": "Venkatesh", "folder": "te_IN-venkatesh-medium"},
    "ur_aegis": {"name": "Urdu", "gender": "female", "artist": "Aegis", "folder": "ur_PK-aegis_female-medium"},
    "ur_fasih": {"name": "Urdu", "gender": "male", "artist": "Fasih", "folder": "ur_PK-fasih-medium"},
}

AUDIO_ROOT = APP_ROOT / "audio"
LOG_ROOT = APP_ROOT / "logs"
INPUT_ROOT = APP_ROOT / "input"
AUDIO_ROOT.mkdir(parents=True, exist_ok=True)
LOG_ROOT.mkdir(parents=True, exist_ok=True)
INPUT_ROOT.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_ROOT / "tts.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
LOGGER = logging.getLogger("offline-tts")


def clean_story_text(text: str) -> str:
    # Remove invisible/embedded Unicode formatting characters
    text = re.sub(r"[​-‏­⁠﻿  ‪-‮]", "", text)
    text = text.replace(" ", " ")  # non-breaking space → regular space

    replacements = {
        "giant wheel": "भव्य चाक",
        "guilty": "दु:खाने",
        "TV": "दूरचित्रवाणी",
        "match": "सामना",
        "फ*!!": "अरे!",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)

    text = re.sub(r"https?://\S+", "", text)   # remove URLs
    text = re.sub(r"\S+@\S+\.\S+", "", text)   # remove emails
    text = re.sub(r"[*_~`]", "", text)          # remove markdown symbols
    text = re.sub(r"<[^>]+>", "", text)         # remove HTML tags
    text = re.sub(r"\.\.\.", "…", text)

    # Normalize line endings then collapse 3+ consecutive newlines to max 2
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Clean whitespace within each line without touching blank-line separators
    lines = text.split("\n")
    lines = [re.sub(r"[ \t]+", " ", line).rstrip() for line in lines]
    text = "\n".join(lines)

    text = re.sub(r" ([,.;!?।])", r"\1", text)
    return text.strip()


def split_for_speech(text: str, max_chars: int = 180) -> list[str]:
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)  # strip heading markers before synthesis
    text = re.sub(r"\s+", " ", text).strip()
    chunks: list[str] = []

    for sentence in re.split(r"(?<=[।.!?])\s*", text):
        sentence = sentence.strip()
        if not sentence:
            continue

        while len(sentence) > max_chars:
            split_at = sentence.rfind(" ", 0, max_chars)
            if split_at <= 0:
                split_at = max_chars
            chunks.append(sentence[:split_at].strip())
            sentence = sentence[split_at:].strip()

        if sentence:
            chunks.append(sentence)

    return chunks


def find_voice(args: argparse.Namespace) -> tuple[dict, Path, Path]:
    matches = []
    requested_language = args.language.lower()

    for key, voice in VOICE_CATALOG.items():
        language_name = voice["name"].lower()
        if requested_language not in ("any", "auto"):
            if requested_language not in language_name and requested_language not in key:
                continue

        if args.gender != "any" and voice["gender"] not in ("any", args.gender):
            continue

        if args.artist and args.artist.lower() not in voice["artist"].lower():
            continue

        folder = PIPER_ROOT / voice["folder"]
        model = next(folder.glob("*.onnx"), None)
        if model:
            config = Path(str(model) + ".json")
            if config.exists():
                matches.append((voice, model, config))

    if not matches:
        available = ", ".join(sorted({v["name"] for v in VOICE_CATALOG.values()}))
        raise RuntimeError(f"No downloaded matching voice. Available languages: {available}")

    return matches[0]


def wav_to_mp3(wav_path: Path, mp3_path: Path, bitrate: str) -> None:
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError("MP3 conversion needs imageio-ffmpeg") from exc

    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error",
        "-i", str(wav_path),
        "-ar", "44100",          # upsample to 44100 Hz → MPEG-1 encoding (max 320 kbps)
        "-codec:a", "libmp3lame",
        "-b:a", bitrate,
        str(mp3_path),
    ]
    subprocess.run(command, check=True)


def synthesize(text: str, voice_info: dict, model_path: Path, config_path: Path, args: argparse.Namespace) -> tuple[Path, float]:
    voice = PiperVoice.load(str(model_path), str(config_path))
    synth_config = SynthesisConfig(
        speaker_id=args.speaker,
        length_scale=args.length_scale,
        noise_scale=args.noise_scale,
        noise_w_scale=args.noise_w,
        volume=args.volume,
        normalize_audio=args.normalize,
    )

    chunks = split_for_speech(text, args.max_chars)
    temporary_wav = Path(args.output)
    if temporary_wav.suffix.lower() == ".mp3":
        temporary_wav = temporary_wav.with_suffix(".piper_temp.wav")

    temporary_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(temporary_wav), "wb") as output_wav:
        output_wav.setnchannels(1)
        output_wav.setsampwidth(2)
        output_wav.setframerate(voice.config.sample_rate)

        target_samples = int(voice.config.sample_rate * args.duration_minutes * 60)
        produced_samples = 0

        for index, chunk in enumerate(chunks, start=1):
            if produced_samples >= target_samples:
                break

            print(f"Synthesizing offline chunk {index}/{len(chunks)}", end="\r")
            chunk_wav = temporary_wav.parent / f".piper_chunk_{index}.wav"

            with wave.open(str(chunk_wav), "wb") as chunk_output:
                voice.synthesize_wav(chunk, chunk_output, syn_config=synth_config)

            with wave.open(str(chunk_wav), "rb") as chunk_input:
                frames = chunk_input.readframes(chunk_input.getnframes())

            chunk_wav.unlink(missing_ok=True)
            output_wav.writeframes(frames)
            produced_samples += len(frames) // 2

            if produced_samples < target_samples:
                pause_samples = int(voice.config.sample_rate * args.pause_seconds)
                if pause_samples:
                    output_wav.writeframes(b"\0\0" * pause_samples)
                    produced_samples += pause_samples

    with wave.open(str(temporary_wav), "rb") as result:
        duration = result.getnframes() / result.getframerate()

    final_output = Path(args.output)
    if final_output.suffix.lower() == ".mp3":
        wav_to_mp3(temporary_wav, final_output, args.mp3_bitrate)
        temporary_wav.unlink(missing_ok=True)

    return final_output, duration


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fully offline Piper TTS")
    parser.add_argument("--text", help="Text to synthesize")
    parser.add_argument("--story", default="input/story.txt", help="Story text file")
    parser.add_argument("--clean-output", default="", help="Optional cleaned text file; defaults to a unique input/ file")
    parser.add_argument("--language", default="marathi", help="Marathi, Hindi, Bengali, Malayalam, Telugu, or any")
    parser.add_argument("--gender", choices=("any", "male", "female"), default="any")
    parser.add_argument("--artist", default="", help="Voice/model artist name, e.g. Google, Priyamvada, Maya")
    parser.add_argument("--speaker", type=int, default=None, help="Speaker ID inside a multi-speaker model")
    parser.add_argument("--speed", type=float, default=1.0, help="Speed multiplier; 1.0 is normal")
    parser.add_argument("--length-scale", type=float, default=None, help="Piper length scale; lower is faster")
    parser.add_argument("--noise-scale", type=float, default=0.5)
    parser.add_argument("--noise-w", type=float, default=0.333)
    parser.add_argument("--volume", type=float, default=1.0)
    parser.add_argument("--normalize", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--pause", type=float, default=0.25, dest="pause_seconds", help="Pause between chunks")
    parser.add_argument("--duration", type=float, default=3.0, dest="duration_minutes", help="Approximate output duration in minutes")
    parser.add_argument("--max-chars", type=int, default=180)
    parser.add_argument("--output", default="audio/story_marathi_female_offline.wav", help="Output .wav or .mp3 path")
    parser.add_argument("--format", choices=("wav", "mp3"), default="wav", help="Audio format")
    parser.add_argument("--mp3-bitrate", default="192k")
    parser.add_argument("--list-voices", action="store_true")
    return parser


def list_voices() -> None:
    print("Downloaded offline voices:")
    found = False
    for key, voice in VOICE_CATALOG.items():
        folder = PIPER_ROOT / voice["folder"]
        model = next(folder.glob("*.onnx"), None)
        if model:
            found = True
            print(f"  {key:16} | {voice['name']:10} | {voice['gender']:6} | {voice['artist']} | {model}")
    if not found:
        print("  No .onnx models found in D:/piper_models")


def save_input_text(text: str, prefix: str = "text") -> Path:
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe_prefix = re.sub(r"[^A-Za-z0-9_-]+", "-", prefix).strip("-") or "text"
    input_path = INPUT_ROOT / f"{timestamp}-{safe_prefix}.txt"
    input_path.write_text(text.strip(), encoding="utf-8")
    LOGGER.info("Saved source input: %s", input_path)
    return input_path


def save_cleaned_text(text: str, prefix: str = "cleaned") -> Path:
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe_prefix = re.sub(r"[^A-Za-z0-9_-]+", "-", prefix).strip("-") or "cleaned"
    cleaned_path = INPUT_ROOT / f"{timestamp}-{safe_prefix}-cleaned.txt"
    cleaned_path.write_text(text.strip(), encoding="utf-8")
    LOGGER.info("Saved cleaned input: %s", cleaned_path)
    return cleaned_path


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    LOGGER.info("Arguments: %s", args)

    if args.list_voices:
        list_voices()
        return

    if args.length_scale is None:
        args.length_scale = 1.0 / args.speed

    if args.format == "mp3" and not args.output.lower().endswith(".mp3"):
        args.output = str(Path(args.output).with_suffix(".mp3"))
    if args.format == "wav" and not args.output.lower().endswith(".wav"):
        args.output = str(Path(args.output).with_suffix(".wav"))

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = AUDIO_ROOT / output_path.name
    args.output = str(output_path)

    voice_info, model_path, config_path = find_voice(args)

    if args.speaker is None:
        if voice_info["folder"] == "mr_IN-google-medium":
            args.speaker = 2 if args.gender == "female" else 1
        else:
            args.speaker = 0

    if args.text:
        text = args.text
        input_name = "pasted-text"
    else:
        story_path = Path(args.story)
        if not story_path.exists():
            raise RuntimeError(f"Story file not found: {story_path.resolve()}")
        text = story_path.read_text(encoding="utf-8")
        input_name = story_path.stem

    raw_input_path = save_input_text(text, input_name)
    text = clean_story_text(text)
    if not text:
        raise RuntimeError("No usable text found")

    cleaned_path = save_cleaned_text(text, input_name)
    if args.clean_output:
        custom_cleaned_path = Path(args.clean_output)
        if not custom_cleaned_path.is_absolute():
            custom_cleaned_path = APP_ROOT / custom_cleaned_path
        custom_cleaned_path.parent.mkdir(parents=True, exist_ok=True)
        custom_cleaned_path.write_text(text, encoding="utf-8")
        cleaned_path = custom_cleaned_path

    print(f"Raw input saved: {raw_input_path.resolve()}")
    print(f"Cleaned input saved: {cleaned_path.resolve()}")

    LOGGER.info("Starting synthesis")
    LOGGER.info("Language: %s", voice_info['name'])
    LOGGER.info("Gender: %s | Artist/model: %s", voice_info['gender'], voice_info['artist'])
    LOGGER.info("Voice: %s", model_path)
    LOGGER.info("Speed: %.2fx | Format: %s", args.speed, args.format.upper())

    output_path, duration = synthesize(text, voice_info, model_path, config_path, args)
    LOGGER.info("Saved: %s", output_path.resolve())
    LOGGER.info("Duration: %.1f seconds (%.2f minutes)", duration, duration / 60)
    LOGGER.info("Fully offline synthesis completed")

    LOGGER.info("Language=%s gender=%s artist=%s format=%s speed=%.2f output=%s", voice_info['name'], voice_info['gender'], voice_info['artist'], args.format.upper(), args.speed, output_path.resolve())
    print(f"Saved: {output_path.resolve()}")
    print(f"Duration: {duration:.1f} seconds ({duration / 60:.2f} minutes)")
    LOGGER.info("Synthesis complete duration=%.2fs file=%s", duration, output_path.resolve())


if __name__ == "__main__":
    main()
