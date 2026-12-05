"""Walk through first-time setup and the main call paths with a pretend Telnyx.

No real calls, no real purchases, no keys needed.

    python -m tests.smoke_test
"""
import base64
import os
import shutil
import tempfile
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

tmp = tempfile.mkdtemp()
signer = Ed25519PrivateKey.generate()
public = signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
for name in ("DASHBOARD_PASSWORD", "WEBHOOK_TOKEN", "APP_NUMBER", "BUSINESS_NUMBER", "TELNYX_API_KEY",
             "TELNYX_APP_ID", "ELEVENLABS_API_KEY", "ELEVENLABS_SIP_URI", "ANTHROPIC_API_KEY", "RENDER_EXTERNAL_URL"):
    os.environ.pop(name, None)
os.environ.update(DATA_DIR=tmp, PUBLIC_URL="https://app.example.com",
                  TELNYX_PUBLIC_KEY=base64.b64encode(public).decode())

from fastapi.testclient import TestClient  # noqa: E402

from app import config, main, telnyx  # noqa: E402

c = TestClient(main.app, follow_redirects=False)      # the owner's browser
anon = TestClient(main.app, follow_redirects=False)   # a stranger with no sign-in
APP, BIZ = "+16505550190", "+16505550142"

# ---- First visit: nobody has a password yet, so the app sends you to create one.
assert c.get("/").status_code == 307 and c.get("/").headers["location"] == "/setup"
assert c.get("/setup").status_code == 200
assert c.post("/api/setup/password", json={"password": "short"}).status_code == 400
assert c.post("/api/setup/password", json={"password": "correct horse 1"}).status_code == 200
assert anon.post("/api/setup/password", json={"password": "someone else 99"}).status_code == 403, "only once"
assert anon.get("/setup").status_code == 307, "setup page closes after the password exists"
# Creating the password signs that browser in straight away. Everyone else is sent to the sign-in page.
assert c.get("/").status_code == 200 and c.get("/api/state").status_code == 200
assert anon.get("/").headers["location"] == "/login" and anon.get("/login").status_code == 200
assert anon.get("/api/state").status_code == 401 and "www-authenticate" not in anon.get("/api/state").headers
assert anon.post("/api/login", json={"password": "wrong password"}).status_code == 401
assert anon.get("/api/state", auth=("anything", "wrong password")).status_code == 401
other = TestClient(main.app, follow_redirects=False)
assert other.post("/api/login", json={"password": "correct horse 1"}).status_code == 200
assert other.get("/api/state").status_code == 200
assert other.post("/api/logout", json={}).status_code == 200 and other.get("/api/state").status_code == 401
auth = ("frontdesk", "correct horse 1")  # sending the password directly also works
assert anon.get("/api/state", auth=auth).status_code == 200
assert not c.get("/api/state").json()["connected"]["phone"]

# ---- Phone setup with a pretend Telnyx.
seen = []


def fake_telnyx(method, path, key, **kw):
    seen.append((method, path, kw.get("json") or kw.get("params")))
    if key != "KEYgood":
        raise telnyx.SetupError("Telnyx didn't accept that API key.")
    if (method, path) == ("POST", "/texml_applications"):
        return {"id": "app1"}
    if path == "/texml_applications/app1":
        return {"id": "app1", "outbound": {}}
    if path == "/available_phone_numbers":
        return [{"phone_number": APP}]
    if path == "/number_orders":
        return {"id": "order1"}
    if path == "/phone_numbers":
        return []
    if path == "/outbound_voice_profiles":
        return {"id": "ovp1"}
    return {}


telnyx._call = fake_telnyx
form = {"api_key": "KEYgood", "area_code": "650", "business_name": "Acme Security",
        "business_number": "(650) 555-0142", "cell": "650-555-0117"}
assert anon.post("/api/setup/phone", json=form).status_code == 401, "setup needs the password"
assert c.post("/api/setup/phone", json={**form, "api_key": ""}, auth=auth).status_code == 400
assert c.post("/api/setup/phone", json={**form, "area_code": "65"}, auth=auth).status_code == 400
r = c.post("/api/setup/phone", json={**form, "api_key": "KEYbad"}, auth=auth)
assert r.status_code == 400 and "API key" in r.json()["detail"]
r = c.post("/api/setup/phone", json=form, auth=auth)
assert r.status_code == 200 and r.json()["number"] == APP, r.text
created = next(body for m, p, body in seen if (m, p) == ("POST", "/texml_applications"))
T = "token=" + config.webhook_token()
assert created["voice_url"] == f"https://app.example.com/voice/incoming?{T}", created
order = next(body for m, p, body in seen if p == "/number_orders")
assert order == {"phone_numbers": [{"phone_number": APP}], "connection_id": "app1"}
assert any(p == "/outbound_voice_profiles" for m, p, b in seen), "call-backs should be switched on"
# If an earlier attempt was cut off after the purchase, the number already attached is reused.
config.set_setting("app_number", "")
real_call = telnyx._call
telnyx._call = lambda m, p, k, **kw: [{"phone_number": APP}] if p == "/phone_numbers" else real_call(m, p, k, **kw)
assert c.post("/api/setup/phone", json=form, auth=auth).json()["number"] == APP
telnyx._call = real_call
assert sum(1 for m, p, b in seen if p == "/number_orders") == 1, "no second purchase"
# Running setup again repairs the link but never buys a second number.
assert c.post("/api/setup/phone", json={**form, "api_key": ""}, auth=auth).status_code == 200
assert sum(1 for m, p, b in seen if p == "/number_orders") == 1

s = c.get("/api/state", auth=auth).json()
assert s["app_number"] == APP and s["business_number"] == BIZ and s["cell"] == "+16505550117"
assert s["connected"]["phone"] and s["connected"]["callbacks"] and "Acme Security" in s["greeting"]
assert "KEYgood" not in c.get("/api/state", auth=auth).text, "keys are never sent back to the browser"
assert c.post("/api/setup/keys", json={"anthropic_api_key": "sk-test"}, auth=auth).status_code == 200
assert c.get("/api/state", auth=auth).json()["connected"]["summaries"]
config.set_setting("anthropic_api_key", "")

# ---- Calls. Requests without the secret token are refused.
assert c.post("/voice/incoming", data={"CallSid": "X", "From": "+14155550126"}).status_code == 403
assert c.post("/voice/incoming?token=wrong", data={"CallSid": "X"}).status_code == 403

# A forwarded call that kept the customer's number: greeting, then voicemail.
r = c.post(f"/voice/incoming?{T}", data={"CallSid": "CA1", "From": "+14155550126", "To": APP})
assert "<Record" in r.text and "<Dial" not in r.text and "best phone number" in r.text, r.text
assert T in r.text and "https://app.example.com/voice/recording" in r.text
c.post(f"/voice/recording?kind=voicemail&{T}",
       data={"CallSid": "CA1", "RecordingDuration": "20", "RecordingUrl": "http://127.0.0.1:9/rec.mp3"})
c.post(f"/voice/status?{T}", data={"CallSid": "CA1", "CallStatus": "completed", "CallDuration": "31"})

# Telnyx may send the same request as a GET with values in the address.
r = c.get(f"/voice/incoming?{T}&CallSid=CA2&From=%2B16505550142&To=%2B16505550190")
assert "<Record" in r.text, r.text
# CA2 arrived showing the business number (phone menu replaced it); the caller said a number.
main.update_call("CA2", outcome="voicemail", summary="Alarm panel beeping.",
                 details='{"caller_name": "Dana", "callback_number": "(415) 555-0188"}')

# Same problem, but the caller never said a number: no call-back number is invented.
c.post(f"/voice/incoming?{T}", data={"CallSid": "CA3", "From": BIZ, "To": APP})

# Signed requests: a good signature passes, a bad one is refused.
body = b"CallSid=CA4&From=%2B14085550147&To=%2B16505550190"
ts = str(int(time.time()))
good = base64.b64encode(signer.sign(ts.encode() + b"|" + body)).decode()
head = {"content-type": "application/x-www-form-urlencoded", "telnyx-timestamp": ts}
assert c.post(f"/voice/incoming?{T}", content=body, headers={**head, "telnyx-signature-ed25519": good}).status_code == 200
bad = base64.b64encode(b"x" * 64).decode()
assert c.post(f"/voice/incoming?{T}", content=body, headers={**head, "telnyx-signature-ed25519": bad}).status_code == 403

# AI receptionist switched on but not set up: the caller still gets voicemail.
assert c.post("/api/settings", json={"assistant": True}, auth=auth).status_code == 200
r = c.post(f"/voice/incoming?{T}", data={"CallSid": "CA5", "From": "+14085550147", "To": APP})
assert "<Record" in r.text, r.text

# AI receptionist set up: the call is handed over; if that fails, voicemail takes it.
config.set_setting("elevenlabs_sip_uri", "sip:+16505550190@sip.rtc.elevenlabs.io:5060;transport=tcp")
r = c.post(f"/voice/incoming?{T}", data={"CallSid": "CA6", "From": "+16505550161", "To": APP})
assert "<Sip>sip:+16505550190@sip.rtc.elevenlabs.io" in r.text and "<Record" not in r.text, r.text
c.post(f"/voice/incoming?{T}", data={"CallSid": "CA7", "From": "+16505550162", "To": APP})
r = c.post(f"/voice/assistant-done?{T}", data={"CallSid": "CA7", "DialCallStatus": "failed"})
assert "<Record" in r.text, r.text

# The receptionist's finished conversation arrives from ElevenLabs under its own call ID.
assert c.post("/webhooks/elevenlabs?token=wrong", json={}).status_code == 403
r = c.post(f"/webhooks/elevenlabs?{T}", json={"data": {
    "conversation_id": "conv_1",
    "metadata": {"phone_call": {"call_sid": "sip-abc", "external_number": "+16505550161"}},
    "transcript": [{"role": "user", "message": "My alarm keeps beeping."}],
    "analysis": {"transcript_summary": "Caller reports a beeping alarm panel."}}})
assert r.status_code == 200

# A call-back: the owner's cell answered, now the customer is dialed with the recording notice.
r = c.post(f"/voice/callback-bridge?to=%2B14155550126&{T}", data={"CallSid": "CA8"})
assert "<Number url=" in r.text and "+14155550126" in r.text and 'callerId="+16505550190"' in r.text, r.text
r = c.post(f"/voice/outbound-notice?{T}", data={})
assert "may be recorded" in r.text and "Acme Security" in r.text

# Follow-ups, settings and guards.
assert c.post("/api/followups", json={"call_sid": "CA2"}, auth=auth).status_code == 200
assert c.post("/api/settings", json={"cell": "650-555-0199"}, auth=auth).status_code == 200
assert c.post("/api/settings", json={"cell": "12"}, auth=auth).status_code == 400
assert c.get("/healthz").status_code == 200

s = c.get("/api/state", auth=auth).json()
by = {x["sid"]: x for x in s["calls"]}
assert by["CA1"]["outcome"] == "voicemail" and by["CA1"]["duration"] == 31
assert by["CA1"]["callback"] == "+14155550126" and not by["CA1"]["has_recording"]
assert by["CA2"]["callback"] == "+14155550188", "should use the number the caller said"
assert by["CA3"]["callback"] == "" and by["CA3"]["outcome"] == "missed"
assert by["CA4"]["outcome"] == "missed" and by["CA5"]["outcome"] == "missed"
assert by["CA6"]["outcome"] == "assistant" and "beeping" in by["CA6"]["summary"], "transcript should attach to CA6"
assert "sip-abc" not in by and by["CA7"]["outcome"] == "missed"
assert by["CA8"]["direction"] == "out" and by["CA8"]["number"] == "+14155550126"
assert s["cell"] == "+16505550199" and s["callback_caller_id"] == APP
assert s["followups"][0]["number"] == "+14155550188" and s["last_forwarded_at"]

shutil.rmtree(tmp, ignore_errors=True)
print("Setup and all call paths behave as expected.")
