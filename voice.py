"""Voice message transcription — chuyển voice thành text"""
import os
import requests
import subprocess
import tempfile
import speech_recognition as sr
from config import PAGE_ACCESS_TOKEN


def transcribe_voice(audio_url):
    """Download audio từ Messenger, convert + transcribe thành text tiếng Việt"""
    try:
        # Download audio
        resp = requests.get(audio_url, params={"access_token": PAGE_ACCESS_TOKEN}, timeout=30)
        if resp.status_code != 200:
            print(f"Voice download failed: HTTP {resp.status_code}")
            return None

        # Save to temp file
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(resp.content)
            audio_path = f.name

        wav_path = audio_path + ".wav"

        try:
            # Convert to WAV using ffmpeg
            subprocess.run(
                ["ffmpeg", "-i", audio_path, "-y", wav_path],
                capture_output=True, timeout=30
            )

            # Transcribe using Google Speech Recognition
            recognizer = sr.Recognizer()
            with sr.AudioFile(wav_path) as source:
                audio = recognizer.record(source)

            text = recognizer.recognize_google(audio, language="vi-VN")
            print(f"Voice transcribed: {text}")
            return text

        finally:
            # Cleanup temp files
            for p in [audio_path, wav_path]:
                try:
                    os.unlink(p)
                except OSError:
                    pass

    except sr.UnknownValueError:
        print("Voice: không nhận diện được giọng nói")
        return None
    except Exception as e:
        print(f"Voice transcription error: {e}")
        return None
