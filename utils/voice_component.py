"""Browser voice session for the OpenAI Realtime API (GA interface).

The browser connects straight to OpenAI over WebRTC, so audio never passes
through the Streamlit server. Python's only jobs are to mint a short-lived
client secret with the whole session config baked in, and to receive the
finished transcript (plus per-turn latency measurements) when the student
clicks "Finish & save".

Used by both the patient and supervisor pages through ``voice_session()``.
"""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any, Dict, Optional

import streamlit as st
from openai import OpenAI

logger = logging.getLogger(__name__)

# Seconds a minted client secret stays valid for *starting* a call.
# The call itself can run for the API's full session length once started.
SECRET_TTL_SECONDS = 600
# Re-mint if fewer than this many seconds are left, so a click never races expiry.
SECRET_REFRESH_MARGIN = 90

_HTML = """
<div class="pv">
  <div class="pv-bar">
    <div class="pv-status" data-el="status"><span class="pv-dot"></span><span data-el="status-text">Ready</span></div>
    <div class="pv-latency" data-el="latency" hidden></div>
  </div>
  <div class="pv-controls">
    <button type="button" class="pv-btn pv-primary" data-el="start">Start conversation</button>
    <button type="button" class="pv-btn" data-el="mute" hidden>Mute mic</button>
    <button type="button" class="pv-btn pv-finish" data-el="finish" hidden>Finish &amp; save</button>
  </div>
  <div class="pv-error" data-el="error" hidden></div>
  <div class="pv-chat" data-el="chat" aria-live="polite">
    <div class="pv-empty" data-el="empty">The conversation transcript will appear here.</div>
  </div>
  <form class="pv-text" data-el="text-form" hidden>
    <input type="text" data-el="text-input" placeholder="Type instead of speaking" aria-label="Type a message">
    <button type="submit" class="pv-btn">Send</button>
  </form>
</div>
"""

_CSS = """
.pv { display: flex; flex-direction: column; gap: 12px; font-family: var(--st-font, inherit); color: var(--st-text-color, inherit); }
.pv-bar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.pv-status { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; }
.pv-dot { width: 10px; height: 10px; border-radius: 50%; background: #9aa5a3; }
.pv[data-state="connecting"] .pv-dot { background: #d29a1f; }
.pv[data-state="listening"] .pv-dot { background: #2f8f5b; }
.pv[data-state="user"] .pv-dot { background: #d64545; animation: pv-pulse 1s infinite; }
.pv[data-state="thinking"] .pv-dot { background: #d29a1f; animation: pv-pulse .6s infinite; }
.pv[data-state="speaking"] .pv-dot { background: #2b6cb0; animation: pv-pulse 1s infinite; }
@keyframes pv-pulse { 50% { opacity: .35; } }
@media (prefers-reduced-motion: reduce) { .pv-dot { animation: none !important; } }
.pv-latency { font-family: ui-monospace, Consolas, monospace; font-size: 13px; opacity: .75; }
.pv-controls { display: flex; flex-wrap: wrap; gap: 8px; }
.pv-btn { font: inherit; font-weight: 600; padding: 8px 16px; border-radius: 8px; cursor: pointer;
  border: 1px solid rgba(128,128,128,.4); background: var(--st-secondary-background-color, #f0f2f6); color: inherit; }
.pv-btn:disabled { opacity: .5; cursor: not-allowed; }
.pv-btn:focus-visible, .pv-text input:focus-visible { outline: 2px solid var(--st-primary-color, #2b6cb0); outline-offset: 2px; }
.pv-primary { background: var(--st-primary-color, #2b6cb0); border-color: transparent; color: #fff; }
.pv-finish[data-confirm="1"] { background: #b42318; border-color: transparent; color: #fff; }
.pv-error { padding: 10px 12px; border-radius: 8px; background: rgba(214,69,69,.12); color: #b42318; }
.pv-chat { border: 1px solid rgba(128,128,128,.35); border-radius: 10px; padding: 12px; height: 420px;
  overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
.pv-empty { margin: auto; opacity: .6; font-style: italic; }
.pv-msg { max-width: 85%; padding: 8px 12px; border-radius: 10px; line-height: 1.45; overflow-wrap: anywhere; }
.pv-msg b { display: block; font-size: 12px; opacity: .7; margin-bottom: 2px; }
.pv-user { align-self: flex-end; background: rgba(43,108,176,.12); }
.pv-assistant { align-self: flex-start; background: rgba(128,128,128,.12); }
.pv-pending { opacity: .6; font-style: italic; }
.pv-text { display: flex; gap: 8px; }
.pv-text input { flex: 1; min-width: 0; font: inherit; padding: 8px 10px; border-radius: 8px;
  border: 1px solid rgba(128,128,128,.4); background: transparent; color: inherit; }
"""

_JS = r"""
const REG = (window.__physiobotVoice = window.__physiobotVoice || {});
const STATUS = {
  idle: "Ready", connecting: "Connecting…", listening: "Listening — go ahead",
  user: "Hearing you…", thinking: "Thinking…", speaking: "Speaking…",
  ended: "Conversation ended", error: "Something went wrong",
};

function now() { return performance.now(); }

function makeState(id) {
  return {
    id, status: "idle", segments: [], byItem: {}, error: "",
    pc: null, dc: null, mic: null, audioEl: null, muted: false, finished: false,
    pendingStart: false, usedSecret: null, confirmFinish: false, startedAt: null,
    lat: { setup: {}, turns: [], cutoffs: 0, stats: null },
    tStop: null, tResp: null, armed: false, meter: null,
  };
}

function el(s, name) { return s.root.querySelector(`[data-el="${name}"]`); }

function setStatus(s, status) { s.status = status; render(s); }

function showError(s, msg) { s.error = msg; s.status = "error"; render(s); }

function segFor(s, itemId, speaker) {
  let seg = itemId ? s.byItem[itemId] : null;
  if (!seg) {
    seg = { speaker, text: "", final: false, timestamp: new Date().toISOString() };
    s.segments.push(seg);
    if (itemId) s.byItem[itemId] = seg;
  }
  return seg;
}

function render(s) {
  const d = s.data || {};
  const root = el(s, "status") && s.root.querySelector(".pv");
  if (!root) return;
  root.dataset.state = s.status;
  el(s, "status-text").textContent = s.finished ? "Saved" : (STATUS[s.status] || s.status);
  const live = !!s.pc && !s.finished;
  const start = el(s, "start");
  start.hidden = live || s.finished;
  start.disabled = s.status === "connecting" || !d.ready;
  start.textContent = s.status === "ended" || s.status === "error" ? "Reconnect" : "Start conversation";
  const mute = el(s, "mute");
  mute.hidden = !live || !s.mic;
  mute.textContent = s.muted ? "Unmute mic" : "Mute mic";
  const fin = el(s, "finish");
  fin.hidden = s.finished || (!live && s.segments.length === 0);
  fin.dataset.confirm = s.confirmFinish ? "1" : "0";
  fin.textContent = s.confirmFinish ? "Click again to save — this can't be undone" : "Finish & save";
  el(s, "text-form").hidden = !(live && d.allow_text);
  const err = el(s, "error");
  const msg = s.error || (!d.ready && d.unavailable_reason) || "";
  err.hidden = !msg;
  err.textContent = msg;
  const latEl = el(s, "latency");
  const last = s.lat.turns[s.lat.turns.length - 1];
  latEl.hidden = !last;
  if (last) latEl.textContent = `last reply ${(last.t1_ms / 1000).toFixed(2)} s`;
  renderChat(s);
}

function renderChat(s) {
  const chat = el(s, "chat");
  const labels = (s.data && s.data.labels) || { user: "You", assistant: "Assistant" };
  const atBottom = chat.scrollHeight - chat.scrollTop <= chat.clientHeight + 40;
  el(s, "empty").hidden = s.segments.length > 0;
  chat.querySelectorAll(".pv-msg").forEach((n) => n.remove());
  for (const seg of s.segments) {
    const div = document.createElement("div");
    div.className = `pv-msg pv-${seg.speaker}`;
    const b = document.createElement("b");
    b.textContent = labels[seg.speaker] || seg.speaker;
    const span = document.createElement("span");
    span.textContent = seg.text || "…";
    if (!seg.text) span.className = "pv-pending";
    div.append(b, span);
    chat.appendChild(div);
  }
  if (atBottom) chat.scrollTop = chat.scrollHeight;
}

function send(s, msg) {
  if (s.dc && s.dc.readyState === "open") s.dc.send(JSON.stringify(msg));
}

// Detect the first audible sample of each reply: this is when the student actually hears it.
function watchRemote(s, stream) {
  try {
    const ctx = new AudioContext();
    const an = ctx.createAnalyser();
    an.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(an);
    const buf = new Float32Array(an.fftSize);
    s.meter = { ctx, timer: setInterval(() => {
      if (!s.armed) return;
      an.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      if (Math.sqrt(sum / buf.length) > 0.01) recordHeard(s, now());
    }, 15) };
  } catch (e) { console.warn("Latency meter unavailable", e); }
}

function recordHeard(s, t) {
  if (!s.armed || s.tStop == null) return;
  s.armed = false;
  const serverMs = t - s.tStop;
  const vad = (s.data && s.data.silence_ms) || 0;
  s.lat.turns.push({ t1_ms: Math.round(vad + serverMs), after_speech_stopped_ms: Math.round(serverMs), vad_ms: vad });
  render(s);
}

function onEvent(s, ev) {
  switch (ev.type) {
    case "session.created":
      s.lat.setup.session_ms = Math.round(now() - s.lat.setup.click);
      break;
    case "input_audio_buffer.speech_started":
      if (s.tResp != null && now() - s.tResp < 1500) s.lat.cutoffs += 1;
      segFor(s, ev.item_id, "user");
      setStatus(s, "user");
      break;
    case "input_audio_buffer.speech_stopped":
      s.tStop = now(); s.armed = true;
      setStatus(s, "thinking");
      break;
    case "conversation.item.input_audio_transcription.delta": {
      const seg = segFor(s, ev.item_id, "user");
      if (!seg.final) { seg.text += ev.delta || ""; renderChat(s); }
      break;
    }
    case "conversation.item.input_audio_transcription.completed": {
      const seg = segFor(s, ev.item_id, "user");
      seg.text = (ev.transcript || "").trim(); seg.final = true;
      renderChat(s);
      break;
    }
    case "response.created":
      s.tResp = now();
      break;
    case "response.output_audio_transcript.delta":
    case "response.output_text.delta": {
      const seg = segFor(s, ev.item_id, "assistant");
      seg.text += ev.delta || "";
      renderChat(s);
      break;
    }
    case "response.output_audio_transcript.done":
    case "response.output_text.done": {
      const seg = segFor(s, ev.item_id, "assistant");
      seg.text = ev.transcript ?? ev.text ?? seg.text; seg.final = true;
      renderChat(s);
      break;
    }
    case "output_audio_buffer.started":
      if (!s.meter) recordHeard(s, now());   // fallback when the WebAudio meter is unavailable
      setStatus(s, "speaking");
      break;
    case "output_audio_buffer.stopped":
    case "output_audio_buffer.cleared":
      if (s.pc) setStatus(s, "listening");
      break;
    case "response.done":
      if (ev.response && ev.response.status === "failed") {
        const d = ev.response.status_details && ev.response.status_details.error;
        showError(s, "The reply failed: " + ((d && d.message) || "unknown error"));
      }
      break;
    case "error":
      showError(s, (ev.error && ev.error.message) || "Realtime API error");
      break;
  }
}

async function connect(s) {
  const d = s.data;
  s.error = ""; s.confirmFinish = false;
  s.usedSecret = d.client_secret;
  s.lat.setup = { click: s.lat.setup.click || now() };
  setStatus(s, "connecting");
  try {
    const pc = new RTCPeerConnection();
    s.pc = pc;
    const audio = document.createElement("audio");
    audio.autoplay = true; audio.hidden = true;
    s.root.appendChild(audio);
    s.audioEl = audio;
    pc.ontrack = (e) => { audio.srcObject = e.streams[0]; watchRemote(s, e.streams[0]); };
    pc.onconnectionstatechange = () => {
      if (["failed", "disconnected"].includes(pc.connectionState) && s.pc === pc && !s.finished) {
        showError(s, "The connection dropped. Click Reconnect to continue.");
        teardown(s, false);
      }
    };
    try {
      s.mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      s.mic.getTracks().forEach((t) => pc.addTrack(t, s.mic));
    } catch (e) {
      s.mic = null;
      pc.addTransceiver("audio", { direction: "recvonly" });
      s.error = "Microphone unavailable (" + e.name + "). You can type your messages instead.";
    }
    const dc = pc.createDataChannel("oai-events");
    s.dc = dc;
    dc.onopen = () => {
      s.lat.setup.ready_ms = Math.round(now() - s.lat.setup.click);
      if (!s.startedAt) s.startedAt = Date.now();
      if (d.greet_first && s.segments.length === 0) send(s, { type: "response.create" });
      setStatus(s, "listening");
    };
    dc.onmessage = (e) => { try { onEvent(s, JSON.parse(e.data)); } catch (err) { console.error(err); } };
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    const r = await fetch("https://api.openai.com/v1/realtime/calls", {
      method: "POST",
      body: offer.sdp,
      headers: { Authorization: `Bearer ${d.client_secret}`, "Content-Type": "application/sdp" },
    });
    if (!r.ok) {
      let detail = "";
      try { detail = (await r.json()).error.message; } catch (_) {}
      throw new Error(`OpenAI refused the call (${r.status})${detail ? ": " + detail : ""}`);
    }
    await pc.setRemoteDescription({ type: "answer", sdp: await r.text() });
  } catch (e) {
    console.error("Voice session failed", e);
    teardown(s, false);
    showError(s, e.message || String(e));
  }
}

async function snapshotStats(s) {
  if (!s.pc) return;
  try {
    const out = {};
    (await s.pc.getStats()).forEach((r) => {
      if (r.type === "candidate-pair" && r.nominated && r.currentRoundTripTime != null)
        out.rtt_ms = Math.round(r.currentRoundTripTime * 1000);
      if (r.type === "inbound-rtp" && r.kind === "audio") {
        out.jitter_ms = Math.round((r.jitter || 0) * 1000);
        if (r.jitterBufferEmittedCount)
          out.jitter_buffer_ms = Math.round((r.jitterBufferDelay / r.jitterBufferEmittedCount) * 1000);
      }
    });
    s.lat.stats = out;
  } catch (_) {}
}

function teardown(s, ended = true) {
  if (s.meter) { clearInterval(s.meter.timer); s.meter.ctx.close().catch(() => {}); s.meter = null; }
  if (s.dc) { try { s.dc.close(); } catch (_) {} s.dc = null; }
  if (s.pc) { try { s.pc.close(); } catch (_) {} s.pc = null; }
  if (s.mic) { s.mic.getTracks().forEach((t) => t.stop()); s.mic = null; }
  if (s.audioEl) { s.audioEl.remove(); s.audioEl = null; }
  s.armed = false;
  if (ended && s.status !== "error") s.status = "ended";
}

function percentile(xs, p) {
  if (!xs.length) return null;
  const a = [...xs].sort((x, y) => x - y);
  return a[Math.min(a.length - 1, Math.floor((p / 100) * a.length))];
}

async function finish(s) {
  if (!s.confirmFinish) { s.confirmFinish = true; render(s); return; }
  await snapshotStats(s);
  teardown(s);
  s.finished = true;
  const t1 = s.lat.turns.map((t) => t.t1_ms);
  const segments = s.segments
    .filter((g) => g.text && g.text.trim())
    .map((g) => ({ timestamp: g.timestamp, speaker: g.speaker, text: g.text.trim() }));
  render(s);
  s.setTriggerValue("finished", {
    segments,
    duration_seconds: s.startedAt ? Math.round((Date.now() - s.startedAt) / 1000) : 0,
    started_at: s.startedAt ? new Date(s.startedAt).toISOString() : null,
    latency: {
      turns: s.lat.turns, setup: s.lat.setup, student_cutoffs: s.lat.cutoffs, network: s.lat.stats,
      t1_p50_ms: percentile(t1, 50), t1_p95_ms: percentile(t1, 95),
      model: s.data.model, turn_detection: s.data.turn_detection_type, silence_ms: s.data.silence_ms,
    },
  });
}

function bind(s) {
  el(s, "start").onclick = () => {
    s.lat.setup = { click: now() };
    const d = s.data;
    const fresh = d.client_secret && d.client_secret !== s.usedSecret && d.expires_at * 1000 - Date.now() > 15000;
    if (fresh) { connect(s); return; }
    // Key missing, used, or about to expire: ask Python for a new one, then connect on the rerun.
    s.pendingStart = true;
    setStatus(s, "connecting");
    s.setTriggerValue("need_key", Date.now());
  };
  el(s, "mute").onclick = () => {
    if (!s.mic) return;
    s.muted = !s.muted;
    s.mic.getTracks().forEach((t) => (t.enabled = !s.muted));
    render(s);
  };
  el(s, "finish").onclick = () => finish(s);
  el(s, "text-form").onsubmit = (e) => {
    e.preventDefault();
    const input = el(s, "text-input");
    const text = input.value.trim();
    if (!text || !s.dc) return;
    const seg = segFor(s, null, "user");
    seg.text = text; seg.final = true;
    send(s, { type: "conversation.item.create", item: { type: "message", role: "user", content: [{ type: "input_text", text }] } });
    send(s, { type: "response.create" });
    s.tStop = now(); s.armed = true;
    input.value = "";
    setStatus(s, "thinking");
  };
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const id = (data && data.instance_id) || "default";
  // One state object per conversation, kept across Streamlit reruns so a rerun never drops the call.
  const s = REG[id] || (REG[id] = makeState(id));
  s.data = data || {};
  s.root = parentElement;
  s.setTriggerValue = setTriggerValue;
  s.render = () => render(s);  // handy from DevTools: __physiobotVoice[id].render()
  bind(s);
  render(s);
  if (s.pendingStart && s.data.client_secret && s.data.client_secret !== s.usedSecret) {
    s.pendingStart = false;
    connect(s);
  } else if (s.pendingStart && !s.data.ready) {
    s.pendingStart = false;
    setStatus(s, "idle");
  }
  return () => {
    // Streamlit may remount the element on a rerun. Only hang up if nothing re-attached within a second.
    const root = s.root;
    setTimeout(() => {
      const host = root.host || root;
      if (s.root === root && !host.isConnected) { teardown(s); delete REG[id]; }
    }, 1000);
  };
}
"""

_component = st.components.v2.component(
    "physiobot.voice_session", html=_HTML, css=_CSS, js=_JS
)


@st.cache_resource
def _openai_client() -> OpenAI:
    return OpenAI(api_key=st.secrets["OPENAI_API_KEY"])


def build_session_config(config: Dict[str, Any], instructions: str) -> Dict[str, Any]:
    """Build the GA Realtime session object from config.yaml."""
    rt = config.get("openai_realtime", {})
    audio_settings = config.get("audio_settings", {})
    td = dict(rt.get("turn_detection") or {"type": "server_vad"})
    if td.get("type") == "semantic_vad":
        td = {k: v for k, v in td.items() if k in ("type", "eagerness", "create_response", "interrupt_response")}
    else:
        td = {k: v for k, v in td.items() if k in (
            "type", "threshold", "prefix_padding_ms", "silence_duration_ms",
            "idle_timeout_ms", "create_response", "interrupt_response")}

    audio_input: Dict[str, Any] = {"turn_detection": td}
    transcription_model = (rt.get("transcription") or {}).get("model")
    if transcription_model:
        audio_input["transcription"] = {"model": transcription_model}
    noise = rt.get("noise_reduction")
    if noise:
        audio_input["noise_reduction"] = {"type": noise}

    session: Dict[str, Any] = {
        "type": "realtime",
        "model": rt.get("model", "gpt-realtime-2.1"),
        "instructions": instructions,
        "output_modalities": ["audio"],
        "audio": {
            "input": audio_input,
            "output": {
                "voice": audio_settings.get("voice_type") or rt.get("voice", "marin"),
                "speed": float(audio_settings.get("speech_speed", 1.0)),
            },
        },
    }
    effort = rt.get("reasoning_effort")
    if effort:
        session["reasoning"] = {"effort": effort}
    if rt.get("max_output_tokens"):
        session["max_output_tokens"] = rt["max_output_tokens"]
    return session


def _mint(session: Dict[str, Any]) -> Dict[str, Any]:
    resp = _openai_client().realtime.client_secrets.create(
        session=session,
        expires_after={"anchor": "created_at", "seconds": SECRET_TTL_SECONDS},
    )
    return {"value": resp.value, "expires_at": int(resp.expires_at)}


def voice_session(
    *,
    key: str,
    config: Dict[str, Any],
    instructions: str,
    labels: Dict[str, str],
    greet_first: bool = True,
    allow_text: bool = True,
) -> Optional[Dict[str, Any]]:
    """Render the voice session. Returns the finished-conversation payload once, else None.

    The payload has ``segments`` ([{timestamp, speaker, text}]), ``duration_seconds``,
    ``started_at`` and ``latency`` (per-turn response times, setup time, network stats).
    """
    session = build_session_config(config, instructions)
    fingerprint = hashlib.sha256(repr(sorted(session.items())).encode()).hexdigest()[:16]
    secret_key = f"_{key}_secret"
    force_key = f"_{key}_force_new_secret"

    forced = st.session_state.pop(force_key, False)
    cached = st.session_state.get(secret_key)
    needs_new = (
        forced
        or cached is None
        or cached.get("fingerprint") != fingerprint
        or cached["expires_at"] - time.time() < SECRET_REFRESH_MARGIN
    )
    unavailable_reason = ""
    if needs_new:
        try:
            cached = {**_mint(session), "fingerprint": fingerprint}
            st.session_state[secret_key] = cached
        except Exception as e:  # network, bad key, invalid session config
            logger.error(f"Could not create a Realtime client secret: {e}")
            st.session_state.pop(secret_key, None)
            cached = None
            # Details (which may include a masked key) go to the server log, not the student's screen.
            unavailable_reason = "Voice sessions are unavailable right now. Please try again shortly or tell your instructor."

    td = session["audio"]["input"]["turn_detection"]
    data = {
        "instance_id": key,
        "ready": cached is not None,
        "unavailable_reason": unavailable_reason,
        "client_secret": cached["value"] if cached else None,
        "expires_at": cached["expires_at"] if cached else 0,
        "model": session["model"],
        "turn_detection_type": td.get("type"),
        "silence_ms": td.get("silence_duration_ms") if td.get("type") == "server_vad" else None,
        "greet_first": greet_first,
        "allow_text": allow_text,
        "labels": labels,
    }

    def _on_need_key():
        st.session_state[force_key] = True

    result = _component(
        key=key,
        data=data,
        on_need_key_change=_on_need_key,
        on_finished_change=lambda: None,
    )
    return getattr(result, "finished", None) or None
