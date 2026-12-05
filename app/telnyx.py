"""Sets up the Telnyx side automatically, so nobody has to click through the Telnyx portal.

Given an API key it will:
  1. create (or update) the Telnyx application that points calls at this app,
  2. buy one local number in the chosen area code, or reuse one already owned,
  3. attach the number to the application,
  4. switch on outbound calling so the Call back button works.
"""
import os

import httpx

# TELNYX_API_URL exists only so tests can point at a pretend Telnyx.
API = os.getenv("TELNYX_API_URL", "https://api.telnyx.com/v2")
NAME = "Front Desk Line"


class SetupError(Exception):
    """Something Telnyx refused, worded for a person to read."""


def _explain(r: httpx.Response) -> str:
    if r.status_code == 401:
        return "Telnyx didn't accept that API key. Copy it again from the Telnyx portal and paste the whole thing."
    detail = ""
    try:
        err = (r.json().get("errors") or [{}])[0]
        detail = err.get("detail") or err.get("title") or ""
    except ValueError:
        pass
    if r.status_code in (402, 403):
        return ("Telnyx blocked this step. That usually means the account still needs a payment card "
                f"or finished verification. Telnyx said: {detail or 'not allowed'}")
    return f"Telnyx couldn't finish this step. Telnyx said: {detail or 'error ' + str(r.status_code)}"


def _call(method: str, path: str, key: str, **kw):
    try:
        r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {key}"}, timeout=25, **kw)
    except httpx.HTTPError:
        raise SetupError("Couldn't reach Telnyx. Check the internet connection and try again.")
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise SetupError(_explain(r))
    try:
        return r.json().get("data")
    except ValueError:
        return {}


def ensure_app(key: str, app_id: str, voice_url: str, status_url: str) -> str:
    """Create the Telnyx application, or point an existing one at this app's current address."""
    body = {"friendly_name": NAME, "active": True, "voice_url": voice_url, "voice_method": "post",
            "status_callback": status_url, "status_callback_method": "post"}
    if app_id:
        updated = _call("PATCH", f"/texml_applications/{app_id}", key, json=body)
        if updated:
            return str(updated.get("id") or app_id)
    created = _call("POST", "/texml_applications", key, json=body)
    if not created or not created.get("id"):
        raise SetupError("Telnyx didn't confirm the new application. Try again in a minute.")
    return str(created["id"])


def buy_number(key: str, area_code: str, app_id: str) -> str:
    """Buy one local number in the area code and attach it to the application."""
    found = _call("GET", "/available_phone_numbers", key, params={
        "filter[country_code]": "US", "filter[phone_number_type]": "local",
        "filter[national_destination_code]": area_code, "filter[limit]": 5})
    found = found if isinstance(found, list) else []
    numbers = [n["phone_number"] for n in found if isinstance(n, dict) and n.get("phone_number")]
    if not numbers:
        raise SetupError(f"Telnyx has no numbers in area code {area_code} right now. Try a nearby area code.")
    order = _call("POST", "/number_orders", key,
                  json={"phone_numbers": [{"phone_number": numbers[0]}], "connection_id": app_id})
    if order is None:
        raise SetupError("Telnyx didn't accept the number order. Try again in a minute.")
    return numbers[0]


def attached_number(key: str, app_id: str) -> str:
    """A number already attached to the application, if any. Stops a retry from buying a second one."""
    found = _call("GET", "/phone_numbers", key, params={"filter[connection_id]": app_id})
    found = found if isinstance(found, list) else []
    return next((n["phone_number"] for n in found if isinstance(n, dict) and n.get("phone_number")), "")


def attach_number(key: str, number: str, app_id: str) -> None:
    """Point a number the account already owns at the application."""
    found = _call("GET", "/phone_numbers", key, params={"filter[phone_number]": number})
    found = [n for n in found if isinstance(n, dict) and n.get("id")] if isinstance(found, list) else []
    if not found:
        raise SetupError(f"{number} isn't in this Telnyx account. Check the number, or leave that box "
                         "empty and the app will buy one for you.")
    if _call("PATCH", f"/phone_numbers/{found[0]['id']}", key, json={"connection_id": app_id}) is None:
        raise SetupError("Telnyx couldn't attach that number. Try again in a minute.")


def enable_outbound(key: str, app_id: str, voice_url: str, status_url: str) -> str:
    """Let the application place calls (needed for Call back). Returns a note if it couldn't."""
    try:
        app = _call("GET", f"/texml_applications/{app_id}", key) or {}
        if (app.get("outbound") or {}).get("outbound_voice_profile_id"):
            return ""
        profile = _call("POST", "/outbound_voice_profiles", key, json={"name": NAME})
        if not profile or not profile.get("id"):
            raise SetupError("no profile")
        body = {"friendly_name": NAME, "voice_url": voice_url, "voice_method": "post",
                "status_callback": status_url, "status_callback_method": "post",
                "outbound": {"outbound_voice_profile_id": str(profile["id"])}}
        _call("PATCH", f"/texml_applications/{app_id}", key, json=body)
        return ""
    except SetupError:
        return ("Incoming calls are ready. The Call back button may not work until an outbound voice "
                "profile is added to the application in Telnyx.")
