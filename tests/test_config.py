import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from openai.types.realtime.realtime_session_create_request import RealtimeSessionCreateRequest

from utils.config_manager import ConfigManager, REALTIME_VOICES, SPEECH_SPEED_MIN, SPEECH_SPEED_MAX
from utils.voice_component import build_session_config


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.config_manager = ConfigManager("config.yaml")
        self.config = self.config_manager.config

    def test_config_is_valid(self):
        self.assertEqual(self.config_manager.validate_config(), {})

    def test_voice_and_speed_in_range(self):
        audio = self.config_manager.get_audio_settings()
        self.assertIn(audio["voice_type"], REALTIME_VOICES)
        self.assertTrue(SPEECH_SPEED_MIN <= audio["speech_speed"] <= SPEECH_SPEED_MAX)

    def test_database_name_configured(self):
        self.assertEqual(self.config_manager.get_setting("database_settings.database_name"), "2027-physiobot")

    def test_invalid_voice_is_reported(self):
        original = self.config["audio_settings"]["voice_type"]
        try:
            self.config["audio_settings"]["voice_type"] = "nova"   # an old TTS voice the Realtime API rejects
            self.assertIn("audio_settings", self.config_manager.validate_config())
        finally:
            self.config["audio_settings"]["voice_type"] = original


class TestRealtimeSession(unittest.TestCase):
    """The session sent to OpenAI must match the GA Realtime schema in the installed SDK."""

    def setUp(self):
        self.config = ConfigManager("config.yaml").config

    def test_session_matches_schema(self):
        session = RealtimeSessionCreateRequest.model_validate(build_session_config(self.config, "test"))
        self.assertEqual(session.model, self.config["openai_realtime"]["model"])
        self.assertEqual(session.audio.output.voice, self.config["audio_settings"]["voice_type"])
        self.assertEqual(session.instructions, "test")

    def test_silence_comes_from_config(self):
        session = build_session_config(self.config, "x")
        expected = self.config["openai_realtime"]["turn_detection"]["silence_duration_ms"]
        self.assertEqual(session["audio"]["input"]["turn_detection"]["silence_duration_ms"], expected)

    def test_semantic_vad_drops_server_vad_fields(self):
        cfg = {**self.config, "openai_realtime": {**self.config["openai_realtime"],
               "turn_detection": {"type": "semantic_vad", "eagerness": "high", "silence_duration_ms": 500}}}
        td = build_session_config(cfg, "x")["audio"]["input"]["turn_detection"]
        self.assertEqual(td, {"type": "semantic_vad", "eagerness": "high"})
        RealtimeSessionCreateRequest.model_validate(build_session_config(cfg, "x"))


if __name__ == "__main__":
    unittest.main()
