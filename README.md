# PhysioBot

A voice role-play for physiotherapy students. Students hold a spoken subjective assessment with an AI patient, then talk it through with an AI supervisor who gives feedback. Both conversations run on the OpenAI Realtime API, and every transcript is saved to MongoDB against the student's anonymous identifier.

## How it works

1. A student enters their identifier on the **Home** page.
2. On **Patient Conversation** they interview an AI patient (lower back pain after moving furniture) by voice, then click **Finish & save**.
3. On **Supervisor Conversation** the AI supervisor, given the transcript and an automatic analysis of it, gives spoken feedback and answers questions.
4. Both transcripts, with per-turn response times, are saved to MongoDB.

The supervisor assesses communication (open questions, paraphrasing, emotional reflection, clarification, professional tone) and coverage of the WOCCSNOR assessment domains, as defined in `prompts/audio_supervisor_prompt.txt`.

**Architecture.** The student's browser connects straight to OpenAI over WebRTC, so audio never passes through the Streamlit server. When a page loads, the server creates a short-lived OpenAI key with the whole session (model, voice, prompt, turn detection) built in. The real API key never reaches the browser. See `utils/voice_component.py`.

## Setup

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), a MongoDB database (Atlas free tier works) and an OpenAI API key with Realtime access.

1. Install dependencies:
   ```bash
   uv sync
   ```
2. Create `.streamlit/secrets.toml` (it's gitignored; never commit it):
   ```toml
   OPENAI_API_KEY = "sk-..."
   MONGODB_CONNECTION_STRING = "mongodb+srv://..."
   MONGODB_DATABASE_NAME = "your-existing-database-name"
   ADMIN_ACCESS_KEY = "choose-a-long-random-string"
   ```
   Use your existing database name for `MONGODB_DATABASE_NAME` (the previous
   default was `2027-physiobot`). For the optional
   legacy migration, also set `MONGODB_LEGACY_DATABASE_NAME` to the source
   database name; it must differ from the target.
3. Run the app from the project root:
   ```bash
   uv run streamlit run Home.py
   ```
   It opens at http://localhost:8501. Use a desktop browser and allow microphone access.

`requirements.txt` mirrors `pyproject.toml` for hosts that only read requirements files, such as Streamlit Community Cloud and the devcontainer.

## Configuration

`config.yaml` holds the voice and Realtime session settings. The **Admin Configuration** page (protected by `ADMIN_ACCESS_KEY`) edits the voice, speed, model, reasoning effort and end-of-turn silence. Changes apply to conversations started after saving.

The end-of-turn silence (`silence_duration_ms`) adds directly to every reply's wait. Lower is faster, but students get cut off more often. `docs/latency-study.html` explains the trade-offs and how to measure them.

All data lives in the database named by the `MONGODB_DATABASE_NAME` secret, in these collections: `valid_identifiers`, `cohorts`, `audio_transcripts`.

## Managing students

Run scripts from the project root so they find `.streamlit/secrets.toml`.

| Task | Command |
|---|---|
| Generate anonymous identifiers from a student CSV (`student_id,email,name`) and load them | `uv run python scripts/generate_and_load_identifiers.py` |
| Load identifiers from a CSV with an `identifier` column | `uv run python scripts/load_identifiers.py` |
| Create test login codes (add `--load-mongodb` to load them) | `uv run python scripts/create_test_login_codes.py --num-codes 5` |
| Load, export, summarise or transfer a cohort's students | `uv run python scripts/bulk_student_management.py load --csv students.csv --cohort PHYSIO2027_SEM1` |
| One-off: copy data from the configured legacy database | `uv run python scripts/migrate_to_realtime.py` |

`generate_and_load_identifiers.py` writes a CSV mapping students to identifiers. Keep it secure: it is the only link between a transcript and a real student, and MongoDB stores identifiers only.

Test login codes are marked `test_code: true` in `valid_identifiers`, so you can find and delete them before real use.

## Project structure

```
Home.py                           Login and shared session setup
pages/
  1_Patient_Conversation.py       Voice conversation with the AI patient
  2_Supervisor_Conversation.py    Voice feedback session with the AI supervisor
  Admin_Configuration.py          Voice settings and cohorts (admin key required)
  Audio_Help.py                   Student guide and troubleshooting
utils/
  voice_component.py              Browser WebRTC voice session (shared by both conversations)
  audio_analysis.py               Transcript analysis given to the supervisor
  config_manager.py               config.yaml loading and validation
  mongodb_realtime.py             Identifiers and transcript storage
  cohort_config_manager.py        Cohort records
  realtime_client.py              Server-side Realtime WebSocket client (scripts and tests)
prompts/                          Patient and supervisor instructions
scripts/                          Student management, plus latency_lab.py (latency experiments)
tests/                            Config and session tests
docs/latency-study.html           Voice latency study
```

## Tests

```bash
uv run python -m unittest discover tests
```

## Troubleshooting

- **"Invalid identifier":** check that the identifier is in `valid_identifiers` in the database named by `MONGODB_DATABASE_NAME`, and isn't marked `is_active: false`.
- **"Voice sessions are unavailable":** the server couldn't create an OpenAI session. The server log has OpenAI's reason, which is usually a bad API key, no Realtime access, or a setting the model rejects.
- **Conversation not saved:** the student must click **Finish & save** twice (the second click confirms).
- Student-facing audio help is on the **Audio Help** page.

## Security

- Never commit `.streamlit/secrets.toml`.
- Keep the student-to-identifier CSV secure.
- Set a strong `ADMIN_ACCESS_KEY`. Without one, the admin page is disabled.
