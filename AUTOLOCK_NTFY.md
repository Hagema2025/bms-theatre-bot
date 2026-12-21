# AutoLock NTFY

The scanner can publish seat-layout messages to an existing AutoLock listener.
This feature is off by default for every rule and theatre.

## Setup

1. In the `bms-theatre-bot` GitHub repository, open Settings → Secrets and
   variables → Actions.
2. Set `NTFY_AUTOLOCK_TOPIC` to the same topic your AutoLock listener subscribes
   to. Use a private, hard-to-guess topic or an authenticated server.
3. Optionally set `NTFY_URL` to your server URL. The default is
   `https://ntfy.sh`. For a bearer-authenticated server, set `NTFY_TOKEN`.
4. Deploy the updated rules API validator on the bot server and the updated
   website and scanner on `main`.
5. Edit a rule, enable AutoLock messages, enable the desired theatres and set
   the seat count for each. Save the rule and then save the rules to GitHub.

The scanner sends the format, seat-layout URL, category list, seat count and
adjacent-seat preference in the format used by the linked final-bms watcher.
The external listener determines what happens after receiving the message.

Only categories observed as available in a successful scan qualify. A
successful send is recorded on the show category in state. Failed sends retry
on a later successful scan. If multiple rules match the same category, the
first enabled AutoLock rule supplies the seat count and only one message is
sent. Existing sent marks remain after rule edits.
