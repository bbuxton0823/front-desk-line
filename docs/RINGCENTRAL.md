# Forwarding RingCentral to the away line

RingCentral stays exactly as it is. You only add a forwarding rule that sends calls to the app's
number when you're away, and remove or pause it when you're back.

Menu names in RingCentral change from time to time. If a step doesn't match what you see, search
RingCentral's help for "forward calls to an external number".

## 1. Run the caller ID test first

Your business number goes to a phone menu before it reaches a person. Calls forwarded straight
from a phone menu to an outside number can arrive showing your business number instead of the
customer's. Find out which you get before choosing a setup:

1. Finish the setup screen so the away line number answers.
2. Set up forwarding using **Option A** below.
3. From a phone that is **not** on the RingCentral account, call the business number.
4. Leave a short message and open the dashboard.

- The call shows the phone you called from: the customer's number survives forwarding.
- The call shows "Number not passed along": RingCentral is replacing it. The app copes with
  this (see the end of this guide), so you can carry on.

Do not point a phone-menu key straight at the app's number. RingCentral users report that this
route shows the business number in place of the caller's, while forwarding from a person's own
extension keeps it. Whether that holds for a call that passed through your menu first is exactly
what this test tells you.

## 2. Choose how forwarding is switched

### Option A: forward from your own extension (recommended)

Leave the phone menu alone. It keeps sending callers to your extension as it does now. Put the
forwarding on **your extension**, so the app is one step behind you, not behind the menu.

1. In the RingCentral app, open your profile, then the call rules (also called call handling).
2. Choose **Forward all calls**.
3. Choose to forward the call to a **number** and enter the app's number.
4. Save.

To stop forwarding, turn **Forward all calls** off again. You can also give it a start and end
date, which suits holidays and trips.

### Option B: forward on a schedule

If "away" mostly means evenings and weekends:

1. In your call rules, set your **work hours**.
2. Open the **after hours** rule.
3. Set after-hours calls to forward to the app's number.

RingCentral then switches by the clock, and Option A still works for one-off days away.

### Option C: only forward calls you miss

Keep ringing your phones as normal, and send **unanswered** calls to the app's number instead of
RingCentral voicemail. Nothing to switch on or off. The cost: callers wait through the rings first.

## 3. Check before you rely on it

- [ ] With forwarding on, a call to the business number reaches the app's greeting.
- [ ] With forwarding off, RingCentral behaves exactly as before.
- [ ] The dashboard shows the test call and, once keys are in, a summary.
- [ ] RingCentral's own voicemail does not pick up before the forward happens.

## 4. Showing the business number on call-backs

Call back from the dashboard rings your cell, then the customer. By default the customer sees the
**app's number**, which they won't recognize. Two ways to handle that:

- **Simplest:** return calls from RingCentral, as you do today. Customers see the business number.
- **From the dashboard:** a phone company only lets a call show a number it has confirmed you
  control. Ask Telnyx support how to verify your RingCentral business number as an outbound caller
  ID on your account. Once they confirm it, add `CALLBACK_CALLER_ID` with the business number
  in the host's environment settings and restart the app. Until then, leave it empty.

## If the customer's number never comes through

The app is built for this:

- The greeting asks callers to say the best number to reach them.
- The summary picks that number out and uses it for the Call back button.
- When a caller says no number, the dashboard shows "Number not passed along". Listen to the
  recording; nothing is guessed.

The AI receptionist handles this better than voicemail, because it can ask for the number and
repeat it back.

## What this setup does not do

- Calls you answer in RingCentral never reach the app, so they get no summary here.
- The dashboard cannot switch forwarding for you yet. That is possible later, but it needs
  permission to manage your RingCentral account.
- Text messages stay in RingCentral.
