# ElevenLabs: natural voice, transcripts and the AI receptionist

One ElevenLabs key unlocks three things. Add them in this order; each works without the next.

## 1. Transcripts (key only)

1. In ElevenLabs, open your profile, then **API Keys**, and create a key.
2. In the app, open **Line setup**, find **Summaries and natural voice**, paste the key into
   **ElevenLabs key**, and press **Save keys**.

Recorded calls and voicemails are now turned into text. With an Anthropic key saved in the same
place, each one also gets a short summary on the dashboard.

## 2. Natural voice for your greeting (key + voice)

1. In ElevenLabs, open **Voices**, pick one you like, and copy its **Voice ID**.
2. Paste it into **ElevenLabs voice ID** on the same card and press **Save keys**.

Your voicemail greeting and the recording notice are now read in that voice. The audio is made
when you save, not while a caller waits, so it adds no delay. Until the audio is ready the
built-in phone voice is used.

Change the greeting any time under **Line setup**.

## 3. AI receptionist (advanced, not yet tested on a live call)

Instead of voicemail, an ElevenLabs agent can answer the calls RingCentral forwards. It talks with
the caller, takes down what they need, and the conversation appears on the dashboard like any
other call. If the hand-off to ElevenLabs fails, the caller gets normal voicemail.

Get voicemail working first. This part needs whoever maintains the app.

1. In ElevenLabs, create an **Agent**. Give it instructions such as:

   > You answer the phone for {business name}, a security system installer. The team is
   > unavailable right now. Find out the caller's name, address, what they need (new install,
   > repair, monitoring question) and how urgent it is. Always ask for the best phone number to
   > reach them and read it back, because their number may not come through. Don't quote prices or
   > promise appointment times. Tell them someone will call back the same business day. Start by
   > saying the call may be recorded.

2. In ElevenLabs, open **Phone Numbers** and add a number **from a SIP trunk**. Enter the away
   line number in the form `+16505550190`. Assign your agent to it. ElevenLabs' SIP trunking guide
   lists the remaining fields.
3. In the host's environment settings (on Render: the service's **Environment** page), add
   `ELEVENLABS_SIP_URI` with the away line number at ElevenLabs' address:

   ```
   sip:+16505550190@sip.rtc.elevenlabs.io:5060;transport=tcp
   ```

4. In the ElevenLabs agent settings, add a **post-call webhook**. Its address is the app's address,
   then `/webhooks/elevenlabs?token=`, then the app's secret token. The token is the last part of
   the webhook address shown on the app's entry in the Telnyx portal.
5. Restart the app, then turn on **AI receptionist answers forwarded calls** under Line setup.

In Telnyx, leave the number attached to the application the app created. ElevenLabs' own Telnyx
guide has you attach the number to a SIP connection instead; that sends every call straight to the
agent and the dashboard would never see them.

### Limits to know about

- The agent can't transfer a caller to a person in this setup. It takes a message.
- No audio recording is kept for receptionist calls, only the written conversation.
- An AI answering a security company's phone will sometimes mishear addresses. Read the transcript
  before relying on the summary.
