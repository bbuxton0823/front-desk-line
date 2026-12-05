# Start here

Your RingCentral stays exactly as it is. This adds an "away line": when you're away, RingCentral
sends your calls to it, it takes a message, and you get a written summary.

You'll own all of it. There are four short parts, about 30 minutes in total. Have a payment card
handy: two companies each bill a small monthly amount.

**If you get stuck anywhere:** take a screenshot and send it to the person who set this up for you. Don't guess.

## Part 1: Open a Telnyx account and copy one key

Telnyx is the phone company behind the away line. You don't buy a number or set anything up
there. The app does that for you in Part 3.

1. Go to **telnyx.com** and choose **Sign up**.
2. Use your **business email** (not Gmail or Yahoo) and make a password.
3. Open the email Telnyx sends and click the link to confirm it.
4. If Telnyx asks for your cell number or a photo of your ID, go ahead. That is normal for phone
   companies.
5. Sign in. Find **Billing** (or a banner that says to upgrade) and add your payment card. Put in
   $20.
6. In the menu, find **API Keys** and choose **Create API Key**.
7. Copy the key it shows and paste it somewhere safe for a few minutes, such as a note on your
   phone. It works like a password. Don't email or text it to anyone.

**Skip:** anything about text messaging, 10DLC, buying numbers, or porting.

## Part 2: Put the app online (one button)

Render is the company that keeps the app running day and night.

1. Open the **Deploy** link you were sent.
2. Render shows a sign-in page. Choose **Don't have an account?** and sign up with your email or
   with Google.
3. Render shows one item named **front-desk-line**. Add your payment card if it asks, then approve
   it.
4. Wait about five minutes until it says **Live**.
5. Click the web address Render shows. It ends in **.onrender.com**.
6. Save that address. It is your dashboard from now on. Do the next part right away.

## Part 3: Two screens in the app

**Screen 1: Create your password.** Type a password twice and press the button. Write it down.

**Screen 2: Connect your phone line.** Fill in five boxes:

- **Telnyx API key:** paste the key from Part 1.
- **Area code:** the area code you want, such as 650.
- **Business name:** what callers should hear.
- **Your business phone number:** your RingCentral number.
- **Your cell number.**

Press **Set up my away line** and wait a few seconds. The page shows your **away line number**.
Write it down.

Wait a minute, then call that number from any phone. You should hear the greeting.

If the page says Telnyx blocked a step, your Telnyx account probably still needs its payment card
or verification. Finish that in Telnyx, then press the button again. Pressing it again is safe.

## Part 4: Turn on forwarding in RingCentral

1. Open the RingCentral app.
2. Tap your profile picture, then find your **call rules** (it may say call handling).
3. Choose **Forward all calls**.
4. Choose to forward to a **number**, and type in the away line number from Part 3.
5. Save.
6. From a different phone, call your business number. You should hear the away line's greeting.
7. When you're back at work, turn **Forward all calls** off. RingCentral works as before.

## Using it day to day

- **Going away:** turn Forward all calls on in RingCentral.
- **Coming back:** turn it off.
- **Checking messages:** open your dashboard address, sign in with your password, and tap any call
  to hear the recording.
- **Calling back:** return the call from RingCentral as you do today, so customers see your
  business number.

## Later, if you want written summaries

The dashboard can also write a short summary of each message. That needs two more accounts
(Anthropic and ElevenLabs) and two keys pasted into the **Line setup** tab. Ask for help when you're
ready. Everything above works without it.

## Three things to know

- This is a first version. It has passed practice runs but hasn't answered a real call yet, so
  make a few test calls before you rely on it.
- Don't change or cancel anything in RingCentral other than the forwarding setting.
- Keep your password and your Telnyx key private.
