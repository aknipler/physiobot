import streamlit as st
import json
from datetime import datetime, timedelta
from typing import Dict, Any
import logging

from Home import setup
from utils.config_manager import get_config_manager
from utils.mongodb_realtime import log_audio_transcript
from utils.audio_analysis import AudioConversationAnalyzer, create_conversation_analysis_report
from utils.voice_component import voice_session

logger = logging.getLogger(__name__)

# Page configuration
st.set_page_config(
    page_title="Supervisor Conversation - PhysioBot",
    page_icon="👨‍🏫",
    layout="wide"
)

# Custom CSS for enhanced UI
st.markdown("""
<style>
.supervisor-header {
    background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
    color: white;
    padding: 20px;
    border-radius: 10px;
    margin-bottom: 20px;
}

.audio-analysis-card {
    background: #f8f9fa;
    padding: 15px;
    border-radius: 8px;
    border-left: 4px solid #007bff;
    margin: 10px 0;
}

.feedback-section {
    background: #e8f4fd;
    padding: 20px;
    border-radius: 10px;
    border: 1px solid #bee5eb;
    margin: 15px 0;
}

.patient-context-card {
    background: #fff3cd;
    padding: 15px;
    border-radius: 8px;
    border-left: 4px solid #ffc107;
    margin: 10px 0;
}

.quality-metric {
    display: inline-block;
    background: #f1f3f4;
    padding: 8px 12px;
    border-radius: 20px;
    margin: 5px;
    border: 1px solid #dadce0;
}

.conversation-stats {
    background: #f8f9fa;
    padding: 15px;
    border-radius: 8px;
    margin: 10px 0;
}
</style>
""", unsafe_allow_html=True)

def get_patient_conversation_analysis() -> Dict[str, Any]:
    """Analyze the patient conversation for supervisor feedback using advanced audio analysis."""
    if not st.session_state.get("p_chat_history"):
        return {}
    
    try:
        # Convert chat history to transcript segments format
        messages = st.session_state["p_chat_history"]
        transcript_segments = []
        
        for i, message in enumerate(messages):
            segment = {
                'timestamp': datetime.now() - timedelta(minutes=(len(messages) - i)),
                'speaker': 'user' if message['role'] == 'user' else 'assistant',
                'text': message['content'],
                'input_type': 'audio'
            }
            transcript_segments.append(segment)
        
        # Get conversation duration
        duration_seconds = st.session_state.get("p_conversation_duration", 0)
        if duration_seconds == 0:
            # Estimate duration based on content (rough approximation)
            total_words = sum(len(m["content"].split()) for m in messages)
            duration_seconds = (total_words / 150) * 60  # ~150 words per minute
        
        # Initialize analyzer and perform analysis
        analyzer = AudioConversationAnalyzer()
        analysis = analyzer.analyze_conversation(
            transcript_segments,
            duration_seconds
        )
        
        # Convert to legacy format for backward compatibility
        basic_metrics = analysis.get('basic_metrics', {})
        question_analysis = analysis.get('question_analysis', {})
        
        legacy_format = {
            "total_exchanges": basic_metrics.get('total_exchanges', 0),
            "student_words": basic_metrics.get('student_words', 0),
            "patient_words": basic_metrics.get('patient_words', 0),
            "word_ratio": basic_metrics.get('word_ratio', 0),
            "open_ended_questions": question_analysis.get('open_ended_questions', 0),
            "closed_questions": question_analysis.get('closed_ended_questions', 0),
            "question_ratio": question_analysis.get('question_ratio', 0),
            "duration_minutes": duration_seconds / 60,
            "exchanges_per_minute": basic_metrics.get('exchanges_per_minute', 0),
            "avg_student_response_length": basic_metrics.get('avg_student_response_length', 0),
            "conversation_balance": analysis.get('communication_patterns', {}).get('conversation_balance', 'unknown'),
            # Add advanced analysis data
            "advanced_analysis": analysis
        }
        
        return legacy_format
        
    except Exception as e:
        logger.error(f"Error in patient conversation analysis: {e}")
        # Fallback to basic analysis
        return get_basic_conversation_analysis()

def get_basic_conversation_analysis() -> Dict[str, Any]:
    """Fallback basic analysis when advanced analysis fails."""
    if not st.session_state.get("p_chat_history"):
        return {}
    
    messages = st.session_state["p_chat_history"]
    
    # Count exchanges
    student_messages = [m for m in messages if m["role"] == "user"]
    patient_messages = [m for m in messages if m["role"] == "assistant"]
    
    # Calculate word counts
    student_words = sum(len(m["content"].split()) for m in student_messages)
    patient_words = sum(len(m["content"].split()) for m in patient_messages)
    
    # Calculate conversation pace (assuming audio duration from session state)
    duration_minutes = st.session_state.get("p_conversation_duration", 0) / 60
    exchanges_per_minute = len(student_messages) / max(duration_minutes, 1)
    
    return {
        "total_exchanges": len(student_messages),
        "student_words": student_words,
        "patient_words": patient_words,
        "word_ratio": student_words / max(patient_words, 1),
        "open_ended_questions": 0,
        "closed_questions": 0,
        "question_ratio": 0,
        "duration_minutes": duration_minutes,
        "exchanges_per_minute": exchanges_per_minute,
        "avg_student_response_length": student_words / max(len(student_messages), 1),
        "conversation_balance": "balanced" if 0.3 <= (student_words / max(patient_words, 1)) <= 0.8 else "unbalanced"
    }

def format_patient_conversation_context() -> str:
    """Format patient conversation for supervisor context."""
    if not st.session_state.get("p_chat_history"):
        return "No patient conversation available."
    
    messages = st.session_state["p_chat_history"]
    formatted_messages = []
    
    for i, message in enumerate(messages, 1):
        role = "Student" if message["role"] == "user" else "Patient"
        formatted_messages.append(f"{i}. {role}: {message['content']}")
    
    return "\n".join(formatted_messages)

def create_enhanced_supervisor_prompt(patient_context: str, audio_analysis: Dict[str, Any]) -> str:
    """Create enhanced supervisor prompt with comprehensive audio analysis context."""
    
    # Load the audio-specific supervisor prompt
    try:
        with open('prompts/audio_supervisor_prompt.txt', 'r', encoding='utf-8') as f:
            base_prompt = f.read()
    except FileNotFoundError:
        # Fallback to session state supervisor prompt
        base_prompt = st.session_state.get('supervisor_prompt', '')
    
    # Get advanced analysis data if available
    advanced_analysis = audio_analysis.get('advanced_analysis', {})
    
    if advanced_analysis:
        # Use comprehensive analysis data
        basic_metrics = advanced_analysis.get('basic_metrics', {})
        question_analysis = advanced_analysis.get('question_analysis', {})
        pace_analysis = advanced_analysis.get('pace_analysis', {})
        language_quality = advanced_analysis.get('language_quality', {})
        empathy_analysis = advanced_analysis.get('empathy_analysis', {})
        professional_analysis = advanced_analysis.get('professional_analysis', {})
        overall_assessment = advanced_analysis.get('overall_assessment', {})
        
        # Create detailed analysis report
        analysis_report = create_conversation_analysis_report(advanced_analysis)
        
        audio_context = f"""

## Comprehensive Audio Conversation Analysis

{analysis_report}

## Detailed Performance Metrics

**Communication Quality Scores:**
- Overall Communication Score: {overall_assessment.get('overall_score', 0):.1f}/100
- Assessment Level: {overall_assessment.get('assessment_level', 'Unknown')}

**Component Breakdown:**
- Question Quality: {overall_assessment.get('component_scores', {}).get('question_quality', 0):.1f}/100
- Pace & Timing: {overall_assessment.get('component_scores', {}).get('pace_quality', 0):.1f}/100
- Language Fluency: {overall_assessment.get('component_scores', {}).get('language_quality', 0):.1f}/100
- Empathy & Rapport: {overall_assessment.get('component_scores', {}).get('empathy_quality', 0):.1f}/100
- Professionalism: {overall_assessment.get('component_scores', {}).get('professional_quality', 0):.1f}/100

**Specific Audio Analysis Findings:**
- Average response time: {pace_analysis.get('average_response_time', 0):.1f} seconds
- Pace assessment: {pace_analysis.get('pace_assessment', 'Unknown')}
- Filler word usage: {language_quality.get('filler_percentage', 0):.1f}% of speech
- Language clarity: {language_quality.get('language_clarity', 'Unknown')}
- Active listening indicators: {empathy_analysis.get('active_listening_indicators', 0)}
- Empathy indicators: {empathy_analysis.get('empathy_indicators', 0)}
- Rapport assessment: {empathy_analysis.get('rapport_assessment', 'Unknown')}

**Key Strengths Identified:**
""" + "\n".join(f"- {strength}" for strength in overall_assessment.get('key_strengths', []))

        audio_context += f"""

**Priority Improvement Areas:**
""" + "\n".join(f"- {area}" for area in overall_assessment.get('improvement_areas', []))

    else:
        # Fallback to basic analysis
        audio_context = f"""

## Basic Audio Conversation Analysis

**Conversation Metrics:**
- Total exchanges: {audio_analysis.get('total_exchanges', 0)}
- Duration: {audio_analysis.get('duration_minutes', 0):.1f} minutes
- Exchanges per minute: {audio_analysis.get('exchanges_per_minute', 0):.1f}
- Student word count: {audio_analysis.get('student_words', 0)}
- Patient word count: {audio_analysis.get('patient_words', 0)}
- Average student response length: {audio_analysis.get('avg_student_response_length', 0):.1f} words

**Communication Patterns:**
- Open-ended questions: {audio_analysis.get('open_ended_questions', 0)}
- Closed questions: {audio_analysis.get('closed_questions', 0)}
- Question balance: {"Good balance of open-ended questions" if audio_analysis.get('question_ratio', 0) > 1 else "Consider using more open-ended questions"}
- Conversation balance: {audio_analysis.get('conversation_balance', 'unknown')}
"""
    
    audio_context += f"""

## Patient Conversation Transcript

{patient_context}

## Additional Context for Feedback

Please use the above detailed analysis to provide comprehensive feedback that addresses both clinical assessment skills and audio communication excellence. Focus on specific examples from the conversation and provide actionable recommendations for improvement.
"""
    
    return base_prompt + audio_context

def display_patient_conversation_summary():
    """Display summary of patient conversation with analysis."""
    st.markdown('<div class="patient-context-card">', unsafe_allow_html=True)
    st.markdown("### 📋 Patient Conversation Summary")
    
    if not st.session_state.get("p_chat_history"):
        st.warning("No patient conversation found. Please complete the patient conversation first.")
        return
    
    analysis = get_patient_conversation_analysis()
    
    # Display key metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Exchanges", analysis.get('total_exchanges', 0))
    with col2:
        st.metric("Duration", f"{analysis.get('duration_minutes', 0):.1f} min")
    with col3:
        st.metric("Open Questions", analysis.get('open_ended_questions', 0))
    with col4:
        st.metric("Conversation Balance", analysis.get('conversation_balance', 'unknown').title())
    
    # Advanced analysis metrics (if available)
    advanced_analysis = analysis.get('advanced_analysis', {})
    if advanced_analysis and 'overall_assessment' in advanced_analysis:
        st.markdown("---")
        st.markdown("### 🎯 Advanced Communication Analysis")
        
        overall = advanced_analysis.get('overall_assessment', {})
        
        # Overall score
        col1, col2 = st.columns(2)
        with col1:
            overall_score = overall.get('overall_score', 0)
            st.metric(
                "Overall Communication Score", 
                f"{overall_score:.1f}/100",
                help="Composite score based on question quality, pace, fluency, empathy, and professionalism"
            )
        with col2:
            assessment_level = overall.get('assessment_level', 'Unknown')
            level_color = {
                'Excellent': '🟢',
                'Good': '🟡', 
                'Satisfactory': '🟠',
                'Needs Improvement': '🔴'
            }.get(assessment_level, '⚪')
            st.metric("Assessment Level", f"{level_color} {assessment_level}")
        
        # Component scores
        component_scores = overall.get('component_scores', {})
        if component_scores:
            st.markdown("**Communication Component Scores:**")
            score_cols = st.columns(5)
            
            components = [
                ('Question Quality', 'question_quality', '❓'),
                ('Pace & Timing', 'pace_quality', '⏱️'),
                ('Language Fluency', 'language_quality', '🗣️'),
                ('Empathy & Rapport', 'empathy_quality', '❤️'),
                ('Professionalism', 'professional_quality', '👔')
            ]
            
            for i, (name, key, emoji) in enumerate(components):
                with score_cols[i]:
                    score = component_scores.get(key, 0)
                    st.metric(f"{emoji} {name}", f"{score:.0f}/100")
        
        # Key insights
        strengths = overall.get('key_strengths', [])
        improvements = overall.get('improvement_areas', [])
        
        if strengths or improvements:
            insight_col1, insight_col2 = st.columns(2)
            
            with insight_col1:
                if strengths:
                    st.markdown("**🌟 Key Strengths:**")
                    for strength in strengths:
                        st.markdown(f"• {strength}")
            
            with insight_col2:
                if improvements:
                    st.markdown("**📈 Improvement Areas:**")
                    for improvement in improvements:
                        st.markdown(f"• {improvement}")
    
    # Expandable detailed analysis report
    if advanced_analysis:
        with st.expander("📊 Detailed Audio Analysis Report", expanded=False):
            analysis_report = create_conversation_analysis_report(advanced_analysis)
            st.markdown(analysis_report)
    
    # Expandable patient conversation transcript
    with st.expander("📝 View Patient Conversation Transcript", expanded=False):
        messages = st.session_state["p_chat_history"]
        for i, message in enumerate(messages):
            role_emoji = "🎓" if message["role"] == "user" else "🤒"
            role_name = "Student" if message["role"] == "user" else "Patient"
            st.markdown(f"**{role_emoji} {role_name}:** {message['content']}")
            if i < len(messages) - 1:
                st.markdown("---")
    
    st.markdown('</div>', unsafe_allow_html=True)

# Main application
def save_supervisor_conversation(result: Dict[str, Any]) -> bool:
    segments = result.get("segments", [])
    if not segments:
        st.warning("Nothing was said yet, so there is nothing to save.")
        return False
    supervisor_data = {
        "audio_duration": result.get("duration_seconds", 0),
        "transcript_segments": segments,
        "conversation_metrics": {
            "total_exchanges": sum(1 for s in segments if s["speaker"] == "user"),
            "student_segments": sum(1 for s in segments if s["speaker"] == "user"),
            "supervisor_segments": sum(1 for s in segments if s["speaker"] == "assistant"),
        },
        "latency": result.get("latency", {}),
    }
    if not log_audio_transcript(st.session_state["mongodb_uri"], "supervisor", supervisor_data):
        st.error("❌ The supervisor session could not be saved to the database. Please tell your instructor.")
        return False
    st.session_state["s_conversation_finished"] = True
    st.session_state["s_transcript_segments"] = segments
    st.session_state["s_duration_seconds"] = result.get("duration_seconds", 0)
    return True


def main():
    st.markdown("# 👨‍🏫 Supervisor Conversation")
    st.markdown("### Audio feedback session")

    setup()

    if not st.session_state.get("user_identifier"):
        st.error("❌ Please enter your identifier on the Home page first.")
        st.stop()

    if not st.session_state.get("p_conversation_finished", False):
        st.error("❌ Please complete the Patient conversation first.")
        st.stop()

    if st.session_state.get("s_conversation_finished", False):
        show_completion()
        st.stop()

    display_patient_conversation_summary()

    # Build the supervisor's instructions once, so the session (and its client secret) stays stable across reruns.
    if "s_prompt" not in st.session_state:
        st.session_state["s_prompt"] = create_enhanced_supervisor_prompt(
            format_patient_conversation_context(), get_patient_conversation_analysis()
        )

    st.markdown("### 💬 Talk with your supervisor")
    st.caption(
        "Click **Start conversation** and ask about your performance. The supervisor opens with feedback. "
        "You can also type. Click **Finish & save** when you are done; this can't be undone."
    )
    finished = voice_session(
        key="supervisor_voice",
        config=get_config_manager().config,
        instructions=st.session_state["s_prompt"],
        labels={"user": "🎓 You", "assistant": "👨‍🏫 Supervisor"},
        greet_first=True,
    )
    if finished and save_supervisor_conversation(finished):
        st.rerun()


def show_completion():
    st.markdown("## 🎉 Supervisor Session Complete!")
    segments = st.session_state.get("s_transcript_segments", [])
    col1, col2 = st.columns(2)
    with col1:
        st.metric("Total Duration", f"{st.session_state.get('s_duration_seconds', 0) // 60:.0f} minutes")
    with col2:
        st.metric("Feedback Exchanges", sum(1 for s in segments if s["speaker"] == "user"))

    session_data = {
        "patient_conversation": st.session_state.get("p_chat_history", []),
        "supervisor_feedback": segments,
        "analysis": get_patient_conversation_analysis(),
        "timestamp": datetime.now().isoformat(),
    }
    st.download_button(
        label="💾 Download Session Data (JSON)",
        data=json.dumps(session_data, indent=2, default=str),
        file_name=f"physiobot_session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
        mime="application/json",
        use_container_width=True,
    )
    st.success("🎓 **Well done!** You have completed both the patient conversation and supervisor feedback session.")
    st.info("💡 **Next Steps:** Review the feedback you received and consider practicing the suggested improvements in future sessions.")


if __name__ == "__main__":
    main()
