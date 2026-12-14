"""Lazy local faster-whisper adapter."""


class WhisperTranscriber:
    def __init__(self, model_size: str = "small", device: str = "auto"):
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError("Install faster-whisper to use WhisperTranscriber") from error
        self._model = WhisperModel(model_size, device=device)

    def transcribe(self, audio_bytes: bytes, filename: str = "audio.bin") -> str:
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix or ".bin", delete=False) as handle:
            handle.write(audio_bytes)
            path = handle.name
        segments, _ = self._model.transcribe(path)
        return " ".join(segment.text.strip() for segment in segments).strip()
