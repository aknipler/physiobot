import streamlit as st

st.set_page_config(page_title="Audio Help - PhysioBot", page_icon="🎧", layout="wide")

st.title("🎧 Audio Help")
st.markdown("How the voice conversations work, and what to try if something goes wrong.")

tab_guide, tab_trouble = st.tabs(["📖 How it works", "🔧 Troubleshooting"])

with tab_guide:
    st.markdown("### 🚀 Quick start")
    for step in [
        "🏠 **Home**: enter your identifier.",
        "🗣️ **Patient Conversation**: click **Start conversation** and allow microphone access when your browser asks.",
        "🎤 **Talk**: just speak. There is no record button; the patient replies when you pause.",
        "✋ **Interrupt**: you can talk over the patient and they will stop and listen.",
        "⌨️ **Type**: if your microphone isn't working, use the text box under the transcript.",
        "✅ **Finish**: click **Finish & save**, then click again to confirm. This can't be undone.",
        "👨‍🏫 **Supervisor Conversation**: repeat the same steps to get feedback on your patient conversation.",
    ]:
        st.write(step)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
**Audio tips**
- Use headphones, so the patient doesn't hear itself and interrupt
- Speak clearly at a normal pace
- Find a quiet spot and stay close to the microphone
- Use **Mute mic** if you need to talk to someone else
""")
    with col2:
        st.markdown("""
**Conversation tips**
- A short pause ends your turn, so pause only when you've finished
- Ask open questions and follow up on what you hear
- Practise active listening and empathy, as you would in clinic
- Take your time; there's no rush
""")

    st.markdown("### ❓ Frequently asked questions")
    for question, answer in [
        ("What if I make a mistake while speaking?",
         "Just correct yourself out loud, as you would with a real patient. The conversation carries on naturally."),
        ("How long should my questions be?",
         "Speak naturally. If the patient starts replying before you've finished, pause a little less mid-sentence."),
        ("Can I type instead of speaking?",
         "Yes. A text box appears under the transcript once the conversation starts. Voice is preferred for practising communication."),
        ("What does 'last reply 1.2 s' mean?",
         "How long the last reply took to start after you stopped speaking. It's recorded to help improve response times."),
        ("Is my conversation private?",
         "Your transcript is stored securely and used only for education and assessment by your instructors."),
    ]:
        with st.expander(question):
            st.write(answer)

with tab_trouble:
    for problem, solutions in [
        ("🎤 Microphone not working", [
            "Allow microphone access for this site (click the icon at the left of the address bar)",
            "Make sure your microphone isn't muted, in the app or on the device",
            "Close other apps that might be using the microphone (Zoom, Teams)",
            "Refresh the page and click Start conversation again",
            "Try Chrome or Edge on a desktop computer",
        ]),
        ("🔊 Can't hear the patient", [
            "Check your speaker or headphone volume and output device",
            "Check the browser tab isn't muted",
            "Refresh the page and start again",
        ]),
        ("🐢 Replies are slow or choppy", [
            "Use a wired connection or move closer to your wifi router",
            "Close video calls, streams and large downloads",
            "Turn off your VPN if you use one",
        ]),
        ("🔄 'Connection dropped' or 'Voice sessions are unavailable'", [
            "Click Reconnect, or refresh the page",
            "Check your internet connection",
            "If it keeps happening, tell your instructor: the service may be down",
        ]),
    ]:
        with st.expander(problem):
            for solution in solutions:
                st.write(f"• {solution}")

    st.markdown("### 💻 What you need")
    st.write("""
- A current desktop browser: Chrome, Edge or Firefox (Safari works but is less tested; phones aren't recommended)
- A stable internet connection
- A microphone, and headphones or speakers (a headset works best)
""")
