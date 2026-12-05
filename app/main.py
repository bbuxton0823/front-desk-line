"""Front Desk Line: the away line for a business that keeps RingCentral.

What happens on a call:
  1. The business number stays at RingCentral. When the owner is away,
     RingCentral forwards calls to this app's own number, which lives at Telnyx.
  2. Telnyx asks this app what to do. The app answers every forwarded call:
     the voicemail greeting, or the optional ElevenLabs AI receptionist.
  3. Recordings are saved, turned into text, and summarized for the dashboard.
  4. Forwarding through a RingCentral phone menu can hide the customer's
     number, so the greeting asks for it and the summary picks it out.

Setup happens in the browser: the first visitor creates the dashboard
password, then the setup screen connects Telnyx automatically.
"""
import base64
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

from dotenv import load_dotenv

load_dotenv()

import httpx  # noqa: E402
from cryptography.exceptions import InvalidSignature  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey  # noqa: E402
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse, Response  # noqa: E402
from fastapi.security import HTTPBasic, HTTPBasicCredentials  # noqa: E402

from . import services, telnyx  # noqa: E402
from .config import (DATA_DIR, SESSION_DAYS, check_password, conf, db, end_session,  # noqa: E402
                     has_password, new_session, set_password, set_setting, setting, valid_session,
                     webhook_token)

TELNYX_API = "https://api.telnyx.com/v2"
REC_DIR = DATA_DIR / "recordings"
REC_DIR.mkdir(parents=True, exist_ok=True)
STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Front Desk Line", docs_url=None, redoc_url=None)
basic = HTTPBasic(auto_error=False)

RECORDING_NOTICE = "This call may be recorded."
# Placeholder numbers the phone network sends when a caller's number is withheld.
NO_CALLER = {"+266696687", "+7378742833", "+2562533", "+8656696", "+86282452253"}
ENDED = ("completed", "busy", "no-answer", "failed", "canceled")


# ---------------------------------------------------------------- settings ---
def business_name() -> str:
    return conf("BUSINESS_NAME") or "our office"


def app_number() -> str:
    return conf("APP_NUMBER")


def greeting() -> str:
    return setting("greeting") or (
        f"Thanks for calling {business_name()}. We can't take your call right now. "
        "After the beep, please say your name, the best phone number to reach you, your address "
        "and what you need. We'll call you back as soon as we can.")


def public_url() -> str:
    """The app's own web address. Hosts such as Render provide it; otherwise it is learned from the browser."""
    return (os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or setting("public_url")
            or "http://localhost:8000").rstrip("/")


def remember_address(request: Request) -> None:
    if os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL"):
        return
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    if host:
        set_setting("public_url", f"{proto}://{host}")


def callbacks_ready() -> bool:
    return bool(conf("TELNYX_API_KEY") and conf("TELNYX_APP_ID") and app_number())


# ---------------------------------------------------------------- storage ---
def update_call(sid: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with db() as c:
        c.execute(f"UPDATE calls SET {cols} WHERE sid=?", (*fields.values(), sid))


def get_call(sid: str):
    with db() as c:
        return c.execute("SELECT * FROM calls WHERE sid=?", (sid,)).fetchone()


def new_call(sid: str, direction: str, number: str, outcome: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with db() as c:
        c.execute("INSERT OR IGNORE INTO calls(sid, direction, number, started_at, outcome) VALUES(?,?,?,?,?)",
                  (sid, direction, number, now, outcome))


# ---------------------------------------------------------- phone numbers ---
def try_e164(raw: str) -> str:
    """Turn '(650) 555-0142' into '+16505550142'. Returns '' if it isn't a usable number."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        digits = "1" + digits
    return "+" + digits if 11 <= len(digits) <= 15 else ""


def e164(raw: str) -> str:
    number = try_e164(raw)
    if not number:
        raise HTTPException(400, "That doesn't look like a complete phone number.")
    return number


def callback_number(number: str, details: dict) -> str:
    """The number to call a customer back on.

    Calls forwarded through a RingCentral phone menu can arrive showing the
    business's own number instead of the customer's. When that happens, fall
    back to the number the caller said in their message.
    """
    ours = {n for n in (conf("BUSINESS_NUMBER"), app_number()) if n}
    if re.fullmatch(r"\+\d{10,15}", number or "") and number not in ours and number not in NO_CALLER:
        return number
    spoken = try_e164(details.get("callback_number", ""))
    return spoken if spoken and spoken not in ours else ""


# ------------------------------------------------------------------ guards ---
COOKIE = "fd_session"
failed_sign_ins: list[float] = []


def signed_in(request: Request, cred: HTTPBasicCredentials | None) -> bool:
    """Signed in through the sign-in page (a cookie), or by sending the password directly."""
    if valid_session(request.cookies.get(COOKIE, "")):
        return True
    return bool(cred) and check_password(cred.password)


def dashboard_user(request: Request, cred: HTTPBasicCredentials | None = Depends(basic)) -> None:
    if not signed_in(request, cred):
        raise HTTPException(401, "Please sign in.")


def start_session(request: Request, response: Response) -> None:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    response.set_cookie(COOKIE, new_session(), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=proto == "https", path="/")


def signature_ok(raw: bytes, signature: str, timestamp: str, public_key: str) -> bool:
    """Check a Telnyx signature: Ed25519 over '<timestamp>|<raw body>'."""
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key))
        key.verify(base64.b64decode(signature), timestamp.encode() + b"|" + raw)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


async def from_carrier(request: Request) -> dict:
    """Accept call events only from the phone company.

    Every address given to Telnyx ends in a secret token. Telnyx may send
    events as GET (values in the address) or POST (values in the body), so
    both are read. When Telnyx also signs a request and TELNYX_PUBLIC_KEY is
    set, the signature must match too.
    """
    token = request.query_params.get("token", "")
    if not secrets.compare_digest(token.encode(), webhook_token().encode()):
        raise HTTPException(403, "Not from the phone company.")
    raw = await request.body()
    signature = request.headers.get("telnyx-signature-ed25519", "")
    public_key = conf("TELNYX_PUBLIC_KEY")
    if public_key and signature:
        if not signature_ok(raw, signature, request.headers.get("telnyx-timestamp", ""), public_key):
            raise HTTPException(403, "Signature does not match.")
    params = {k: v for k, v in request.query_params.items() if k != "token"}
    if raw:
        if "json" in request.headers.get("content-type", ""):
            try:
                body = json.loads(raw)
                if isinstance(body, dict):
                    params.update({k: v for k, v in body.items() if isinstance(v, (str, int, float))})
            except ValueError:
                pass
        else:
            params.update({k: v for k, v in (await request.form()).items() if isinstance(v, str)})
    return {k: str(v) for k, v in params.items()}


def pick(params: dict, *names: str) -> str:
    """First non-empty value among several possible spellings of a field name."""
    for name in names:
        if params.get(name):
            return params[name]
    return ""


def call_id(params: dict) -> str:
    return pick(params, "CallSid", "call_sid", "CallSidLegacy")


# ------------------------------------------------------------- call script ---
def url(path: str) -> str:
    """A full address for the phone company to call back, with the secret token on the end."""
    return f"{public_url()}{path}{'&' if '?' in path else '?'}token={quote(webhook_token())}"


def xml(*parts: str) -> Response:
    body = '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>"
    return Response(body, media_type="application/xml")


def speak(text: str, bg: BackgroundTasks | None = None) -> str:
    """The natural ElevenLabs voice if the audio is ready, else the built-in voice."""
    name = services.cached_speech(text)
    if name:
        return f"<Play>{escape(public_url() + '/audio/' + name)}</Play>"
    if bg:
        bg.add_task(services.make_speech, text)
    return f"<Say>{escape(text)}</Say>"


def voicemail(bg: BackgroundTasks) -> Response:
    record = (f"<Record maxLength=\"180\" playBeep=\"true\" action={quoteattr(url('/voice/voicemail-done'))} "
              f"recordingStatusCallback={quoteattr(url('/voice/recording?kind=voicemail'))} "
              "recordingStatusCallbackEvent=\"completed\"/>")
    return xml(speak(greeting(), bg), record, "<Hangup/>")


def note_recording(params: dict, kind: str, bg: BackgroundTasks) -> None:
    """Remember that a recording exists and fetch it right away.

    Telnyx recording links stop working about ten minutes after the call, so
    the audio is copied onto this server as soon as we hear about it.
    """
    sid = call_id(params)
    rec = pick(params, "RecordingUrl", "RecordingURL", "recording_url")
    call = get_call(sid)
    if not rec or not call or call["recording"]:
        return
    seconds = pick(params, "RecordingDuration", "recording_duration")
    seconds = int(float(seconds)) if re.fullmatch(r"\d+(\.\d+)?", seconds) else None
    if kind == "voicemail":
        if seconds is not None and seconds < 2:  # caller hung up at the beep
            return
        update_call(sid, outcome="voicemail")
    fields = {"recording": "pending"}
    if seconds and not call["duration"]:
        fields["duration"] = seconds
    update_call(sid, **fields)
    bg.add_task(process_recording, sid, rec)


VOICE = {"methods": ["GET", "POST"]}


@app.api_route("/voice/incoming", **VOICE)
def incoming(bg: BackgroundTasks, p: dict = Depends(from_carrier)):
    """A call forwarded from RingCentral. The owner is away, so the app answers."""
    sid = call_id(p)
    new_call(sid, "in", p.get("From", ""), "missed")

    sip = services.assistant_sip_uri()
    if setting("assistant") == "1" and sip:
        update_call(sid, outcome="assistant")
        return xml(f"<Dial timeout=\"20\" action={quoteattr(url('/voice/assistant-done'))}>"
                   f"<Sip>{escape(sip)}</Sip></Dial>")
    return voicemail(bg)


@app.api_route("/voice/assistant-done", **VOICE)
def assistant_done(bg: BackgroundTasks, p: dict = Depends(from_carrier)):
    """If the AI receptionist could not be reached, fall back to voicemail."""
    status = pick(p, "DialCallStatus", "dial_call_status")
    if status and status not in ("completed", "answered"):
        update_call(call_id(p), outcome="missed")
        return voicemail(bg)
    return xml("<Hangup/>")


@app.api_route("/voice/voicemail-done", **VOICE)
def voicemail_done(bg: BackgroundTasks, p: dict = Depends(from_carrier)):
    note_recording(p, "voicemail", bg)
    return xml("<Hangup/>")


@app.api_route("/voice/recording", **VOICE)
def recording(bg: BackgroundTasks, kind: str = "call", p: dict = Depends(from_carrier)):
    note_recording(p, kind, bg)
    return Response(status_code=204)


@app.api_route("/voice/status", **VOICE)
def status(p: dict = Depends(from_carrier)):
    """Telnyx tells us when a call has fully ended."""
    sid = call_id(p)
    if get_call(sid) and pick(p, "CallStatus", "call_status") in ENDED:
        fields = {"ended": 1}
        seconds = pick(p, "CallDuration", "call_duration")
        if seconds.isdigit():
            fields["duration"] = int(seconds)
        update_call(sid, **fields)
    return Response(status_code=204)


def fetch_recording(rec_url: str) -> bytes:
    r = httpx.get(rec_url, follow_redirects=True, timeout=60)
    key = conf("TELNYX_API_KEY")
    if r.status_code in (401, 403) and key:
        r = httpx.get(rec_url, headers={"Authorization": f"Bearer {key}"}, follow_redirects=True, timeout=60)
    r.raise_for_status()
    return r.content


def process_recording(sid: str, rec_url: str) -> None:
    try:
        audio = fetch_recording(rec_url)
    except Exception as e:  # noqa: BLE001
        print(f"[recording] could not fetch: {e}")
        update_call(sid, recording="")
        return
    name = re.sub(r"[^A-Za-z0-9_-]", "_", sid)[:80] + ".mp3"
    (REC_DIR / name).write_bytes(audio)
    update_call(sid, recording=name)
    transcript = services.transcribe(audio)
    if not transcript:
        return
    info = services.summarize(transcript)
    update_call(sid, transcript=transcript, summary=info.pop("summary", ""), details=json.dumps(info))


@app.api_route("/voice/callback-bridge", **VOICE)
def callback_bridge(to: str, p: dict = Depends(from_carrier)):
    """The owner picked up their cell; now ring the customer."""
    number = e164(to)
    new_call(call_id(p), "out", number, "outgoing")
    announce = setting("announce") == "1"
    attrs = f"callerId={quoteattr(conf('CALLBACK_CALLER_ID') or app_number())}"
    whisper = ""
    if announce:
        attrs += (" record=\"record-from-answer-dual\""
                  f" recordingStatusCallback={quoteattr(url('/voice/recording?kind=call'))}")
        whisper = f" url={quoteattr(url('/voice/outbound-notice'))}"
    return xml("<Say>Connecting your call.</Say>",
               f"<Dial {attrs}><Number{whisper}>{escape(number)}</Number></Dial>")


@app.api_route("/voice/outbound-notice", **VOICE)
def outbound_notice(bg: BackgroundTasks, p: dict = Depends(from_carrier)):
    """Played to the customer before they are connected on a recorded call-back."""
    notice = speak(f"This is a call from {business_name()}. {RECORDING_NOTICE}", bg)
    return xml(f"<Gather numDigits=\"1\" timeout=\"1\">{notice}</Gather>")


@app.get("/audio/{name}")
def audio(name: str):
    if not re.fullmatch(r"[0-9a-f]{32}\.mp3", name) or not (services.AUDIO_DIR / name).exists():
        raise HTTPException(404)
    return FileResponse(services.AUDIO_DIR / name, media_type="audio/mpeg")


@app.post("/webhooks/elevenlabs")
async def elevenlabs_done(request: Request, token: str = ""):
    """ElevenLabs sends the AI receptionist's conversation here when a call ends."""
    if not secrets.compare_digest(token.encode(), webhook_token().encode()):
        raise HTTPException(403)
    data = (await request.json()).get("data") or {}
    phone = ((data.get("metadata") or {}).get("phone_call")) or {}
    lines = [f"{'Caller' if t.get('role') == 'user' else 'Assistant'}: {t.get('message') or ''}"
             for t in data.get("transcript") or []]
    if not lines:
        return {"ok": True}

    # ElevenLabs uses its own call ID, so match on the newest receptionist call still waiting for a transcript.
    recent = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    with db() as c:
        row = c.execute("SELECT sid FROM calls WHERE direction='in' AND outcome='assistant' AND transcript='' "
                        "AND started_at > ? ORDER BY started_at DESC LIMIT 1", (recent,)).fetchone()
    sid = row["sid"] if row else (phone.get("call_sid") or data.get("conversation_id") or secrets.token_hex(8))
    if not row:
        new_call(sid, "in", phone.get("external_number", ""), "assistant")

    transcript = "\n".join(lines)
    info = services.summarize(transcript)
    summary = ((data.get("analysis") or {}).get("transcript_summary")) or info.get("summary", "")
    info.pop("summary", None)
    update_call(sid, ended=1, transcript=transcript, summary=summary, details=json.dumps(info))
    return {"ok": True}


# ------------------------------------------------------------------- setup ---
@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/setup")
def setup_page():
    """First visit: create the dashboard password. After that this page is closed."""
    if has_password():
        return RedirectResponse("/")
    return FileResponse(STATIC / "setup.html")


@app.post("/api/setup/password")
async def create_password(request: Request, response: Response):
    if has_password():
        raise HTTPException(403, "A password has already been created. Sign in with it.")
    password = str((await request.json()).get("password") or "")
    if len(password) < 10:
        raise HTTPException(400, "Use at least 10 characters.")
    set_password(password)
    remember_address(request)
    start_session(request, response)  # no second sign-in needed right after creating it
    return {"ok": True}


@app.get("/login")
def login_page(request: Request, cred: HTTPBasicCredentials | None = Depends(basic)):
    if not has_password():
        return RedirectResponse("/setup")
    if signed_in(request, cred):
        return RedirectResponse("/")
    return FileResponse(STATIC / "login.html")


@app.post("/api/login")
async def login(request: Request, response: Response):
    now = time.time()
    failed_sign_ins[:] = [t for t in failed_sign_ins if now - t < 600]
    if len(failed_sign_ins) >= 10:
        raise HTTPException(429, "Too many wrong passwords. Wait ten minutes and try again.")
    if not check_password(str((await request.json()).get("password") or "")):
        failed_sign_ins.append(now)
        raise HTTPException(401, "That password isn't right. Try again.")
    start_session(request, response)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    end_session(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.post("/api/setup/phone", dependencies=[Depends(dashboard_user)])
async def setup_phone(request: Request):
    """Connect Telnyx: create the application, get a number, and wire them to this app."""
    body = await request.json()
    remember_address(request)
    if not public_url().startswith("https://"):
        raise HTTPException(400, "Open this page at the app's real web address (it starts with https) and try again.")
    key = str(body.get("api_key") or "").strip() or conf("TELNYX_API_KEY")
    if not key:
        raise HTTPException(400, "Paste your Telnyx API key first.")
    area = re.sub(r"\D", "", str(body.get("area_code") or ""))
    existing = str(body.get("existing_number") or "").strip()
    existing = e164(existing) if existing else ""
    number = app_number()
    if not number and not existing and len(area) != 3:
        raise HTTPException(400, "Enter the 3-digit area code you want for the away line, such as 650.")

    if str(body.get("business_name") or "").strip():
        set_setting("business_name", str(body["business_name"]).strip()[:80])
    if str(body.get("business_number") or "").strip():
        set_setting("business_number", e164(body["business_number"]))
    if str(body.get("cell") or "").strip():
        set_setting("cell", e164(body["cell"]))

    voice_url, status_url = url("/voice/incoming"), url("/voice/status")
    try:
        app_id = telnyx.ensure_app(key, conf("TELNYX_APP_ID"), voice_url, status_url)
        set_setting("telnyx_api_key", key)
        set_setting("telnyx_app_id", app_id)
        if existing:
            telnyx.attach_number(key, existing, app_id)
            number = existing
        elif not number:
            # Reuse a number left attached by an earlier, interrupted attempt before buying a new one.
            number = telnyx.attached_number(key, app_id) or telnyx.buy_number(key, area, app_id)
        set_setting("app_number", number)
        note = telnyx.enable_outbound(key, app_id, voice_url, status_url)
    except telnyx.SetupError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        print(f"[setup] unexpected problem: {e!r}")
        raise HTTPException(502, "Setup hit an unexpected problem talking to Telnyx. Nothing is broken. "
                                 "Wait a minute and press the button again.")
    return {"ok": True, "number": number, "note": note}


@app.post("/api/setup/keys", dependencies=[Depends(dashboard_user)])
async def setup_keys(request: Request, bg: BackgroundTasks):
    """Optional keys for written summaries and the natural voice."""
    body = await request.json()
    for field in ("anthropic_api_key", "elevenlabs_api_key", "elevenlabs_voice_id"):
        value = str(body.get(field) or "").strip()
        if value:
            set_setting(field, value[:300])
    bg.add_task(services.make_speech, greeting())
    return {"ok": True}


# ----------------------------------------------------------- dashboard API ---
@app.get("/")
def home(request: Request, cred: HTTPBasicCredentials | None = Depends(basic)):
    if not has_password():
        return RedirectResponse("/setup")
    if not signed_in(request, cred):
        return RedirectResponse("/login")
    return FileResponse(STATIC / "index.html")


@app.get("/api/state", dependencies=[Depends(dashboard_user)])
def state():
    with db() as c:
        calls = [dict(r) for r in c.execute("SELECT * FROM calls ORDER BY started_at DESC LIMIT 100")]
        follow = [dict(r) for r in c.execute("SELECT * FROM followups WHERE done=0 ORDER BY id")]
    for call in calls:
        call["details"] = json.loads(call["details"] or "{}")
        rec = call.pop("recording")
        call["has_recording"] = bool(rec) and rec != "pending"
        call["processing"] = rec == "pending"
        call["callback"] = callback_number(call["number"], call["details"])
    last_in = next((c["started_at"] for c in calls if c["direction"] == "in"), None)
    return {
        "app_number": app_number(),
        "business_number": conf("BUSINESS_NUMBER"),
        "business_name": conf("BUSINESS_NAME"),
        "callback_caller_id": conf("CALLBACK_CALLER_ID") or app_number(),
        "cell": setting("cell"),
        "announce": setting("announce") == "1",
        "assistant": setting("assistant") == "1",
        "greeting": greeting(),
        "calls": calls,
        "followups": follow,
        "last_forwarded_at": last_in,
        "connected": {
            "phone": bool(app_number()),
            "callbacks": callbacks_ready(),
            "voice": services.voice_ready(),
            "transcripts": bool(conf("ELEVENLABS_API_KEY")),
            "summaries": bool(conf("ANTHROPIC_API_KEY")),
            "assistant": bool(services.assistant_sip_uri()),
        },
    }


@app.post("/api/settings", dependencies=[Depends(dashboard_user)])
async def save_settings(request: Request, bg: BackgroundTasks):
    body = await request.json()
    if "cell" in body:
        set_setting("cell", e164(body["cell"]))
    for key in ("announce", "assistant"):
        if key in body:
            set_setting(key, "1" if body[key] else "0")
    if "greeting" in body:
        text = str(body["greeting"]).strip()[:900]
        set_setting("greeting", text)
        bg.add_task(services.make_speech, text or greeting())
    return {"ok": True}


@app.post("/api/callback", dependencies=[Depends(dashboard_user)])
async def callback(request: Request):
    """Ring the owner's cell, then connect them to the customer."""
    to = e164((await request.json()).get("number", ""))
    if not callbacks_ready():
        raise HTTPException(503, "Call-backs aren't connected yet. Finish the phone line setup first.")
    cell = setting("cell")
    if not cell:
        raise HTTPException(400, "Add your cell number in Line setup first.")
    try:
        r = httpx.post(f"{TELNYX_API}/texml/calls/{conf('TELNYX_APP_ID')}",
                       headers={"Authorization": f"Bearer {conf('TELNYX_API_KEY')}"},
                       data={"To": cell, "From": app_number(),
                             "Url": url(f"/voice/callback-bridge?to={quote(to)}"),
                             "StatusCallback": url("/voice/status")},
                       timeout=15)
        r.raise_for_status()
    except httpx.HTTPError as e:
        print(f"[callback] Telnyx refused the call: {e}")
        raise HTTPException(502, "The phone company couldn't place that call. Check the Telnyx account and try again.")
    return {"ok": True}


@app.get("/api/calls/{sid:path}/recording", dependencies=[Depends(dashboard_user)])
def play_recording(sid: str):
    call = get_call(sid)
    name = call["recording"] if call else ""
    if not name or name == "pending" or not (REC_DIR / name).exists():
        raise HTTPException(404, "No recording for this call.")
    return FileResponse(REC_DIR / name, media_type="audio/mpeg")


@app.post("/api/followups", dependencies=[Depends(dashboard_user)])
async def add_followup(request: Request):
    body = await request.json()
    call = get_call(body.get("call_sid", ""))
    if not call:
        raise HTTPException(404, "Call not found.")
    number = callback_number(call["number"], json.loads(call["details"] or "{}"))
    with db() as c:
        c.execute("INSERT INTO followups(call_sid, number, note, created_at) VALUES(?,?,?,?)",
                  (call["sid"], number, str(body.get("note") or call["summary"])[:500],
                   datetime.now(timezone.utc).isoformat()))
    return {"ok": True}


@app.post("/api/followups/{fid}/done", dependencies=[Depends(dashboard_user)])
def finish_followup(fid: int):
    with db() as c:
        c.execute("UPDATE followups SET done=1 WHERE id=?", (fid,))
    return {"ok": True}


@app.on_event("startup")
def warm_up() -> None:
    """Make the secret token and the greeting audio ahead of time so no caller ever waits."""
    webhook_token()
    for text in (greeting(), RECORDING_NOTICE, f"This is a call from {business_name()}. {RECORDING_NOTICE}"):
        services.make_speech(text)
