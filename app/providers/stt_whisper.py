"""Lazy local faster-whisper adapter."""

from pathlib import Path
import tempfile


class WhisperTranscriber:
    def __init__(self, model_size: str = "small", device: str = "auto"):
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError("Install faster-whisper to use WhisperTranscriber") from error
        self._model = WhisperModel(model_size, device=device)

    def transcribe_with_metadata(self, audio_bytes: bytes, filename: str = "audio.bin") -> dict[str, str]:
        if not audio_bytes:
            raise ValueError("Audio file is empty")
        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix or ".bin", delete=False) as handle:
            handle.write(audio_bytes)
            temp_path = Path(handle.name)
        try:
            segments, info = self._model.transcribe(str(temp_path))
            transcript = " ".join(segment.text.strip() for segment in segments).strip()
            detected_language = getattr(info, "language", None) or "unknown"
            return {"transcript": transcript, "detected_language": str(detected_language)}
        finally:
            temp_path.unlink(missing_ok=True)

    def transcribe(self, audio_bytes: bytes, filename: str = "audio.bin") -> str:
        return self.transcribe_with_metadata(audio_bytes, filename)["transcript"]
