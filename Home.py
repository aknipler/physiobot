import streamlit as st
from utils.mongodb_realtime import check_identifier


def _read_prompt(path: str) -> str:
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def setup():
    """Initialise the session state shared by every page."""
    # Text prompts are fallbacks for when the audio-specific prompts are missing.
    if "patient_prompt" not in st.session_state:
        st.session_state["patient_prompt"] = _read_prompt("./prompts/prompt.txt")
    if "supervisor_prompt" not in st.session_state:
        st.session_state["supervisor_prompt"] = _read_prompt("./prompts/supervisorprompt.txt")
    if "mongodb_uri" not in st.session_state:
        st.session_state["mongodb_uri"] = st.secrets["MONGODB_CONNECTION_STRING"]

    for key, default in {
        "user_identifier": "",
        "p_chat_history": [],
        "p_conversation_finished": False,
        "s_conversation_finished": False,
        "session_id": None,
    }.items():
        st.session_state.setdefault(key, default)

def init_page():
    setup()
    st.title("Homepage")
    st.markdown(
        "Welcome! For this activity, you will interact with a chatbot roleplaying as a patient. " \
        "The aim is to practice the subjective assessment framework and the communication skills required to establish therapeutic rapport and support patients." \
    )
    st.markdown(
        "## Instructions\n"
        "1. Enter your unique identifier below. This will be used to associate your conversation records with you.\n"
        "2. In the Patient Conversation tab, converse with your AI patient and apply the subjective assessment framework. Only when you are finished the conversation click the `finish` button. You will not be able to undo this submission.\n"
        "3. Converse with the AI Supervisor to receive feedback and assessment on your conversation with the AI patient. Again, only when you are finished the conversation click the `finish` button. You will not be able to undo this submission.\n"
        "\nNote: Please ensure you have a stable internet connection to prevent any issues from occurring."
    )

    # Add identifier input after welcome message
    identifier = st.text_input(
        "Please enter your unique identifier:",
        key="identifier_input",
        value=st.session_state.get("user_identifier", ""),
        help="This identifier will be stored with your conversation records"
    )

    if identifier:
        if check_identifier(st.session_state["mongodb_uri"], identifier):
            st.session_state["user_identifier"] = identifier
            st.success("✅ Identifier validated successfully. You can now proceed to the conversation pages.")
        else:
            st.error("❌ Invalid identifier. Please enter a valid identifier.")
            st.session_state["user_identifier"] = ""
    else:
        st.warning("⚠️ Please enter your identifier before starting any conversations.")

if __name__ == "__main__":
    init_page()


