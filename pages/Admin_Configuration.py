import streamlit as st

from utils.config_manager import (
    ConfigManager, get_config_manager, REALTIME_VOICES, SPEECH_SPEED_MIN, SPEECH_SPEED_MAX,
)
from utils.cohort_config_manager import CohortConfigManager

st.set_page_config(page_title="Admin Configuration - PhysioBot", page_icon="⚙️", layout="wide")

REALTIME_MODELS = ["gpt-realtime-2.1", "gpt-realtime-2.1-mini"]
REASONING_EFFORTS = ["minimal", "low", "medium", "high", "xhigh"]


def check_admin_auth():
    """Stop the page unless the admin access key from secrets.toml has been entered."""
    if st.session_state.get("admin_authenticated"):
        return

    st.title("🔐 Administrator Access")
    expected = st.secrets.get("ADMIN_ACCESS_KEY")
    if not expected:
        st.error("Admin access is disabled: set ADMIN_ACCESS_KEY in .streamlit/secrets.toml.")
        st.stop()

    admin_key = st.text_input("Enter admin access key:", type="password")
    if st.button("Login"):
        if admin_key == expected:
            st.session_state["admin_authenticated"] = True
            st.rerun()
        else:
            st.error("Invalid access key")
    st.info("Contact your system administrator for access credentials.")
    st.stop()


def voice_settings_interface(config_manager: ConfigManager):
    """Settings that are sent to OpenAI for every new conversation."""
    st.subheader("🎵 Voice Settings")
    st.caption("Changes apply to conversations started after you save. Conversations in progress keep their settings.")

    audio = config_manager.get_audio_settings()
    rt = config_manager.get_openai_realtime_settings()
    td = rt.get("turn_detection", {})

    col1, col2 = st.columns(2)
    with col1:
        current_voice = audio.get("voice_type", "marin")
        voice_type = st.selectbox(
            "Voice", REALTIME_VOICES,
            index=REALTIME_VOICES.index(current_voice) if current_voice in REALTIME_VOICES else REALTIME_VOICES.index("marin"),
            help="The voice used by both the patient and the supervisor",
        )
        speech_speed = st.slider(
            "Speech speed", SPEECH_SPEED_MIN, SPEECH_SPEED_MAX,
            value=min(float(audio.get("speech_speed", 1.0)), SPEECH_SPEED_MAX), step=0.05,
            help="1.0 is normal speed",
        )
    with col2:
        current_model = rt.get("model", REALTIME_MODELS[0])
        models = REALTIME_MODELS if current_model in REALTIME_MODELS else [current_model, *REALTIME_MODELS]
        model = st.selectbox(
            "Model", models, index=models.index(current_model),
            help="The mini model is cheaper and may reply faster; compare reply times before switching",
        )
        current_effort = rt.get("reasoning_effort", "minimal")
        reasoning_effort = st.selectbox(
            "Reasoning effort", REASONING_EFFORTS,
            index=REASONING_EFFORTS.index(current_effort) if current_effort in REASONING_EFFORTS else 0,
            help="Lower effort starts replies sooner",
        )
        silence_ms = st.slider(
            "End-of-turn silence (ms)", 200, 1500,
            value=int(td.get("silence_duration_ms", 500)), step=50,
            help="How long a student must pause before the reply starts. Every reply waits at least this long; "
                 "too short and students get cut off mid-sentence.",
            disabled=td.get("type") == "semantic_vad",
        )

    if st.button("💾 Save voice settings", type="primary"):
        config_manager.config.setdefault("audio_settings", {}).update(
            {"voice_type": voice_type, "speech_speed": speech_speed}
        )
        rt_cfg = config_manager.config.setdefault("openai_realtime", {})
        rt_cfg.update({"model": model, "reasoning_effort": reasoning_effort})
        if td.get("type", "server_vad") == "server_vad":
            rt_cfg.setdefault("turn_detection", {"type": "server_vad"})["silence_duration_ms"] = silence_ms
        if config_manager.save_config():
            st.success("✅ Voice settings saved.")
        else:
            st.error("❌ Could not save config.yaml. Check the server log.")


def cohort_management_interface(cohort_manager: CohortConfigManager):
    """Create and archive cohorts."""
    st.subheader("👥 Cohort Management")
    cohorts = cohort_manager.get_active_cohorts()

    col1, col2 = st.columns([1, 2])
    with col1:
        st.markdown("### Create New Cohort")
        with st.form("new_cohort_form"):
            cohort_id = st.text_input("Cohort ID", help="Unique identifier (e.g., PHYSIO2027_SEM1)")
            cohort_name = st.text_input("Cohort Name", help="Display name for the cohort")
            academic_year = st.text_input("Academic Year", value="2027")
            semester = st.selectbox("Semester", ["Semester 1", "Semester 2", "Summer", "Other"])
            instructor_emails = st.text_area(
                "Instructor Emails", help="One email per line",
                placeholder="instructor1@university.edu\ninstructor2@university.edu",
            )
            if st.form_submit_button("Create Cohort") and cohort_id and cohort_name:
                created = cohort_manager.create_cohort({
                    "cohort_id": cohort_id,
                    "cohort_name": cohort_name,
                    "academic_year": academic_year,
                    "semester": semester,
                    "instructor_emails": [e.strip() for e in instructor_emails.split("\n") if e.strip()],
                })
                if created:
                    st.success("✅ Cohort created successfully!")
                    st.rerun()
                else:
                    st.error("❌ Failed to create the cohort. Check the server log.")

    with col2:
        st.markdown("### Active Cohorts")
        if not cohorts:
            st.info("No cohorts found. Create your first cohort on the left.")
        for cohort in cohorts:
            with st.expander(f"{cohort['cohort_name']} ({cohort['cohort_id']})"):
                col_a, col_b = st.columns(2)
                with col_a:
                    st.write(f"**Academic Year:** {cohort.get('academic_year', 'N/A')}")
                    st.write(f"**Semester:** {cohort.get('semester', 'N/A')}")
                    st.write(f"**Created:** {cohort.get('created_at', 'N/A')}")
                with col_b:
                    st.write("**Instructors:**")
                    for instructor in cohort.get("instructor_emails", []):
                        st.write(f"- {instructor}")
                if st.button("🗑️ Archive", key=f"archive_{cohort['cohort_id']}"):
                    cohort_manager.deactivate_cohort(cohort["cohort_id"])
                    st.success("Cohort archived")
                    st.rerun()


def main():
    check_admin_auth()
    st.title("⚙️ Admin Configuration")
    tab_voice, tab_cohorts = st.tabs(["🎵 Voice Settings", "👥 Cohort Management"])
    with tab_voice:
        voice_settings_interface(get_config_manager())
    with tab_cohorts:
        cohort_management_interface(CohortConfigManager(st.secrets["MONGODB_CONNECTION_STRING"]))


if __name__ == "__main__":
    main()
