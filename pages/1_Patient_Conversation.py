import logging

import streamlit as st

from Home import setup
from utils.config_manager import get_config_manager
from utils.mongodb_realtime import log_audio_transcript
from utils.voice_component import voice_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

st.set_page_config(page_title="Patient Conversation - PhysioBot", page_icon="🗣️", layout="wide")

setup()

if not st.session_state.get("user_identifier", "").strip():
    st.error("Please enter your identifier on the Home page before starting the conversation.")
    st.stop()

if st.session_state.get("p_conversation_finished", False):
    st.success("✅ Patient conversation completed and saved. You can now go to the Supervisor Conversation page.")
    st.stop()


def get_patient_instructions() -> str:
    """Instructions for the AI patient: the audio prompt, or the text prompt with spoken-conversation guidance."""
    try:
        with open("./prompts/audio_patient_prompt.txt", "r", encoding="utf-8") as file:
            return file.read()
    except FileNotFoundError:
        patient_instructions = st.session_state.get("patient_prompt", "")
        return f"""{patient_instructions}

IMPORTANT AUDIO CONVERSATION GUIDELINES:
- You are having a spoken conversation, not a text chat
- Speak naturally and conversationally
- Keep responses concise and clear (2-3 sentences max)
- Use verbal acknowledgments like "mm-hmm", "I see", "okay"
- If you don't understand something, ask for clarification naturally
- Express emotions through your tone of voice appropriately
- Remember this is a learning experience for a physiotherapy student
- Be patient and encouraging while staying in character
- Stay focused on the physiotherapy consultation scenario
"""


def save_patient_conversation(result: dict) -> bool:
    segments = result.get("segments", [])
    if not segments:
        st.warning("Nothing was said yet, so there is nothing to save.")
        return False

    user_segments = [s for s in segments if s["speaker"] == "user"]
    transcript_data = {
        "transcript_segments": segments,
        "session_summary": {
            "started_at": result.get("started_at"),
            "duration_seconds": result.get("duration_seconds", 0),
            "total_exchanges": len(user_segments),
        },
        "conversation_metrics": {
            "total_exchanges": len(segments),
            "user_segments": len(user_segments),
            "assistant_segments": len(segments) - len(user_segments),
        },
        "latency": result.get("latency", {}),
    }

    session_id = log_audio_transcript(st.session_state["mongodb_uri"], "patient", transcript_data)
    if not session_id:
        st.error("❌ The conversation could not be saved to the database. Please tell your instructor.")
        return False

    st.session_state["session_id"] = session_id
    st.session_state["p_conversation_finished"] = True
    st.session_state["part_1_done"] = True
    # The supervisor page reads the patient conversation from here.
    st.session_state["p_chat_history"] = [
        {"role": s["speaker"], "content": s["text"]} for s in segments
    ]
    st.session_state["p_conversation_duration"] = result.get("duration_seconds", 0)
    logger.info(f"Patient conversation saved: {session_id}, latency p50={transcript_data['latency'].get('t1_p50_ms')} ms")
    return True


st.title("🗣️ Audio Conversation with your Patient")
st.markdown(
    "Click **Start conversation** and allow microphone access. Speak naturally; the patient replies when you pause. "
    "When you have finished the assessment, click **Finish & save**. You can't undo saving."
)

finished = voice_session(
    key="patient_voice",
    config=get_config_manager().config,
    instructions=get_patient_instructions(),
    labels={"user": "🧑‍⚕️ You", "assistant": "🤒 Patient"},
    greet_first=True,
)

if finished and save_patient_conversation(finished):
    st.rerun()
