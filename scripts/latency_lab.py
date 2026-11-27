"""Local latency experiments for physiobot's supervisor (Python WebSocket) path.

Runs a mock OpenAI Realtime server on localhost so no API key or network is needed.
Usage (from project root):  uv run python <this file>
"""
import asyncio, json, sys, time, threading, statistics, os
sys.path.insert(0, os.getcwd())

import websockets
from websockets.asyncio.server import serve

from utils.realtime_client import RealtimeClient
from utils.config_manager import ConfigManager

PORT = 8765
MODEL_THINK_MS = 0  # the mock answers instantly so we only see client-side overhead


async def mock_handler(ws):
    await ws.send(json.dumps({"type": "session.created", "session": {"id": "sess_mock"}}))
    async for raw in ws:
        msg = json.loads(raw)
        if msg["type"] == "session.update":
            await ws.send(json.dumps({"type": "session.updated"}))
        elif msg["type"] == "response.create":
            await asyncio.sleep(MODEL_THINK_MS / 1000)
            for w in ["Good ", "question. ", "Let's ", "review."]:
                await ws.send(json.dumps({"type": "response.audio_transcript.delta", "delta": w}))
            await ws.send(json.dumps({"type": "response.audio_transcript.done", "transcript": "Good question. Let's review."}))
            await ws.send(json.dumps({"type": "response.done", "response": {"id": "resp_mock"}}))


def start_server_thread():
    loop = asyncio.new_event_loop()
    ready = threading.Event()

    async def main():
        async with serve(mock_handler, "127.0.0.1", PORT):
            ready.set()
            await asyncio.Future()

    t = threading.Thread(target=lambda: loop.run_until_complete(main()), daemon=True)
    t.start()
    ready.wait()


def make_client(patched: bool):
    cfg = ConfigManager().config
    c = RealtimeClient("sk-dummy", cfg)
    c.url = f"ws://127.0.0.1:{PORT}"
    if patched:
        async def connect():  # same as RealtimeClient.connect but with websockets>=14 kwarg, no ssl for ws://
            c.websocket = await websockets.connect(f"{c.url}?model={c.model}",
                                                   additional_headers={"Authorization": "Bearer x"})
            c.is_connected = True
            asyncio.create_task(c._listen_for_messages())
            await c._configure_session()
            return True
        c.connect = connect
    return c


def exp_a_extra_headers():
    """Does the unmodified RealtimeClient.connect() work with the installed websockets?"""
    c = RealtimeClient("sk-dummy", ConfigManager().config)
    c.url = f"ws://127.0.0.1:{PORT}"
    import ssl
    try:
        async def go():
            ws = await websockets.connect(f"{c.url}?model=x", extra_headers={"a": "b"})
            await ws.close()
        asyncio.run(go())
        return "connected"
    except TypeError as e:
        return f"TypeError: {e}"


def exp_b_persistent_loop(n=30):
    """Text turn latency when the client lives in ONE long-running event loop."""
    async def run():
        c = make_client(True)
        first = asyncio.Event(); done = asyncio.Event(); t = {}
        def on_tr(text, final):
            if not final and "first" not in t:
                t["first"] = time.perf_counter(); first.set()
        def on_done(resp):
            t["done"] = time.perf_counter(); done.set()
        c.set_callbacks(on_transcript=on_tr, on_response_done=on_done)
        t0 = time.perf_counter(); await c.connect(); connect_ms = (time.perf_counter() - t0) * 1000
        firsts, dones = [], []
        for _ in range(n):
            first.clear(); done.clear(); t.clear()
            s = time.perf_counter()
            await c.send_text("How did I do on rapport?")
            await asyncio.wait_for(done.wait(), 2)
            firsts.append((t["first"] - s) * 1000); dones.append((t["done"] - s) * 1000)
        await c.disconnect()
        return connect_ms, statistics.median(firsts), statistics.median(dones)
    return asyncio.run(run())


def exp_c_streamlit_pattern():
    """Reproduce the page: asyncio.run(start) on one rerun, asyncio.run(send_text) on the next."""
    c = make_client(True)
    got = []
    c.set_callbacks(on_transcript=lambda tx, f: got.append(tx), on_response_done=lambda r: got.append("DONE"))
    asyncio.run(c.connect())                        # rerun 1: Start button
    err = None
    async def send_and_wait():                      # rerun 2: Send button
        await c.send_text("How did I do?")
        await asyncio.sleep(2)
    try:
        asyncio.run(send_and_wait())
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    return got, err


def exp_d_prompt_and_analysis():
    """How big is the supervisor prompt and how long does the pre-connect analysis take?"""
    from utils.audio_analysis import AudioConversationAnalyzer
    from datetime import datetime, timedelta
    base = open("prompts/audio_supervisor_prompt.txt", encoding="utf-8").read()
    patient = open("prompts/audio_patient_prompt.txt", encoding="utf-8").read()
    segs = []
    t = datetime(2026, 1, 1, 9, 0)
    for i in range(40):  # ~20 exchanges, a typical 10-15 minute consult
        segs.append({"timestamp": t.isoformat(), "speaker": "user" if i % 2 == 0 else "assistant",
                     "text": "Can you tell me more about when the pain started and what makes it worse?" if i % 2 == 0
                     else "It started about three weeks ago after gardening, and bending forward makes it much worse."})
        t += timedelta(seconds=20)
    a = AudioConversationAnalyzer()
    import inspect
    sig = inspect.signature(a.analyze_conversation)
    times = []
    for _ in range(5):
        s = time.perf_counter()
        try:
            a.analyze_conversation(segs) if len(sig.parameters) == 1 else a.analyze_conversation(segs, {})
        except Exception as e:
            return len(base), len(patient), f"analysis error: {e}", str(sig)
        times.append((time.perf_counter() - s) * 1000)
    transcript_chars = sum(len(s["text"]) + 20 for s in segs)
    return len(base), len(patient), statistics.median(times), transcript_chars


if __name__ == "__main__":
    start_server_thread()
    print("A  unmodified connect() with websockets", websockets.__version__, "->", exp_a_extra_headers())
    cm, fm, dm = exp_b_persistent_loop()
    print(f"B  persistent loop: connect+session.update {cm:.1f} ms | send_text->first delta {fm:.2f} ms | ->response.done {dm:.2f} ms (median of 30)")
    got, err = exp_c_streamlit_pattern()
    print(f"C  Streamlit asyncio.run-per-rerun pattern: events received={got} error={err}")
    print("D  supervisor prompt chars / patient prompt chars / analysis median ms / 20-exchange transcript chars:", exp_d_prompt_and_analysis())
