# Front Desk Line

An away line for a business that keeps RingCentral.

- The business number stays at RingCentral. Nothing about that account changes.
- When the owner is away, RingCentral forwards calls to this app's own number.
- The app answers with a voicemail greeting, or an optional ElevenLabs AI receptionist.
- Every forwarded call shows up on a dashboard with a recording, a transcript and a short
  summary of what the customer wanted.
- Follow-up list and one-tap call-backs.

> Status: setup and the call logic pass a simulated test (`python -m tests.smoke_test`) and a
> click-through in a real browser against a pretend Telnyx. The app has not yet been deployed on
> Render, connected to a real Telnyx account, or answered a real phone call. Do one full run
> yourself, including the test call in step 4, before handing it to anyone.

**Business owner: your steps are in [docs/START-HERE.md](docs/START-HERE.md).**

## Set it up

No settings file, no command line. Three screens.

### 1. Put the app online (one click)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/bbuxton0823/front-desk-line)

1. Click the button and sign in to Render (a hosting company).
2. Approve the plan it shows. It is a small paid plan, because the app has to stay awake all day
   and keep its recordings.
3. Wait until Render says the app is **Live**, then open the app's address.

Open it straight away. The first person to open a new app creates its password.

### 2. Create your password

The app asks you to make a password and takes you straight to the next screen. On later visits it
asks for that password to sign in.

### 3. Connect the phone line

You need a Telnyx account with a payment card on it, and an API key from it (in the Telnyx portal,
open **API Keys** and create one). Then, on the app's **Line setup** tab:

1. Paste the Telnyx API key.
2. Type the area code you want for the away line.
3. Fill in the business name, the business phone number, and your cell.
4. Press **Set up my away line**.

The app creates what it needs inside Telnyx, buys one local number, connects it, and shows you the
number. Nothing has to be clicked in the Telnyx portal.

### 4. Test it

- [ ] Call the away line number from another phone. You hear the greeting and can leave a message.
- [ ] The call appears on the dashboard with a recording.
- [ ] Turn on forwarding in RingCentral ([docs/RINGCENTRAL.md](docs/RINGCENTRAL.md)) and call the
      business number. It should reach the same greeting.

### Optional: written summaries and a natural voice

On the **Line setup** tab, paste an Anthropic key and an ElevenLabs key. Summaries need both.
[docs/ELEVENLABS.md](docs/ELEVENLABS.md) covers the voice and the AI receptionist.

## If something goes wrong

- **Setup says Telnyx blocked a step:** the Telnyx account usually still needs a payment card or
  its verification finished. Fix that in Telnyx, then press the button again. Pressing it twice
  never buys a second number.
- **The greeting doesn't play:** open Line setup, open **Phone line settings**, and press
  **Reconnect the phone line**.
- **Forgot the password:** in the host's settings, add `DASHBOARD_PASSWORD` with a new password
  and restart the app.

## How a call flows

```
Customer dials the business number (RingCentral)
        |
  Owner available?  --yes-->  RingCentral handles the call as it does today
        |
        no (forwarding is on)
        |
  RingCentral forwards to the app's Telnyx number
        |
  App answers: greeting + voicemail, or the AI receptionist
        |
  Recording saved -> ElevenLabs transcript -> Claude summary -> dashboard
```

## The caller ID catch

When RingCentral forwards a call that came in through a phone menu, the app may see the business's
own number instead of the customer's. The app is built for that:

- The greeting asks callers to say their phone number.
- The summary picks out the number they said and uses it for Call back.
- If no number came through at all, the dashboard says so instead of guessing.

## For whoever maintains this

| Path | What it is |
| --- | --- |
| `app/main.py` | Call handling, setup screens and the dashboard's data |
| `app/telnyx.py` | Automatic Telnyx setup (application, number, call-backs) |
| `app/config.py` | Saved settings and the dashboard password |
| `app/services.py` | ElevenLabs and Claude connections |
| `static/` | The dashboard, the first-visit password page and the sign-in page |
| `render.yaml` | One-click hosting on Render |
| `tests/smoke_test.py` | Simulated setup and calls, no keys needed |

Run it locally:

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000
python -m tests.smoke_test
```

The phone line can only be connected from a public https address, so local runs are for looking at
the dashboard. Any other host works if it runs the `Dockerfile`, keeps one copy awake, and gives
the `data/` folder a disk that survives restarts. Every setting can also be given as an
environment variable; see `.env.example`.

The Deploy button points at `github.com/bbuxton0823/front-desk-line`. Change that address if the
code lives somewhere else. The repository must be public for the button to work for someone who
has no GitHub account. Nothing secret is in the code; every key is typed into the running app.

## Safety notes

- California requires everyone on a call to know it's recorded. Voicemail is plainly a recording;
  call-backs play a notice to the customer; the AI receptionist must say so in its opening line.
- Keys pasted into the setup screen are stored on the app's disk and are never sent back to the
  browser. The Telnyx key can buy numbers and place calls, so treat it like a password.
- The phone side of the app only answers requests that carry a secret token the app makes for
  itself, and the dashboard needs the password.
- Call data and recordings live in the `data/` folder. Back it up.

## Not built yet

- Switching RingCentral's forwarding from this dashboard (today it's switched in RingCentral)
- Calls the owner answers in RingCentral do not appear here
- Text messages
- More than one person using the dashboard
