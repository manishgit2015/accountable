# Spec: Copilot

Part of the Accountable spec: [`docs/spec.md`](../spec.md) has the summary and the index of every area file. The copilot: a panel, opened from the top bar, that answers questions about the team's data in plain words and makes changes to it once the person confirms each one. Section numbers and IDs are the same as in the whole spec, so a reference such as "section 3.9" or "R21" means the same thing in every file.

### 3.14 Copilot

#### Opening it

- **R130 Copilot button:** the top bar has a "Copilot" button on every page, between the search box (R120) and "Add deal". It opens the copilot panel, and pressing it again, or Escape inside the panel, closes it. When the panel opens, focus goes to its question box.
- **R131 Beside the page:** the panel sits on the right of the page, below the top bar, and the page stays usable beside it: it isn't modal, and moving to another section or record page keeps it open with the conversation in it. The look is in section 3.9 (Components, Copilot panel).
- **R132 The conversation:** the panel shows the conversation, oldest at the top, with the question box at the bottom ("Ask about your organizations, contacts and deals"). Enter sends the question, and Shift+Enter starts a new line. A question is 1 to 2,000 characters, after trimming. The conversation is kept in the browser for the visit: closing and reopening the panel keeps it, and "New conversation" at the top of the panel clears it. While a confirmed change is being sent, "New conversation" is disabled, so the card still shows its result and the copilot is told (R143). A reload, signing out or the session ending (R108) clears it too. Nothing in it is stored in the database (ADR-031).
- **R133 Empty panel:** before the first question, the panel says "Ask a question about your data, or ask for a change." with three example questions as buttons: "What's in the pipeline this month?", "Which follow-ups are overdue?" and "Which deals are late?". Pressing one asks it.

#### Answering

- **R134 Answers come from the data:** the copilot answers from what Accountable's own API returns, called as the signed-in person (R137). Every name, count, amount and date in an answer is one the API returned, or worked out from those, such as a total of the values it was given. It never makes up a record, a figure or a date, and it doesn't use what it might know from elsewhere about a company or a person.
- **R135 Saying it doesn't know:** when the API's data doesn't answer the question, or the copilot isn't sure it has understood it, it says so, for example "I can't find that in Accountable's data.", and says what it can answer instead. It doesn't guess. A question about something Accountable doesn't hold (the weather, a company's share price, an email inbox) gets the same kind of answer.
- **R136 How an answer looks:** plain text in the brand's tone (section 3.9 Writing), with money in US dollars as on the screens (`$12,500`, `$1.2M`) and dates as `12 Nov 2026`. A record it names is a link to that record's page, when the name appears as whole words: a contact called "Ann" isn't linked inside "Annual support plan". While it's working, the panel shows "Working on it…", and the question box stays disabled until the answer comes. Answers are shown as text, never as HTML (SEC-6).

#### Reading through the API

- **R137 Only through the API:** the copilot reads data only by calling Accountable's own API endpoints (section 5), with the signed-in person's own token, so each call passes the same sign-in check, validation and logging as a call from the screens. It has no database access of its own: the copilot code (`app/copilot/`) imports nothing from the data layer or the services (ADR-029). The calls it can make are the `GET` endpoints of sections 5.3 and 5.5: the four lists, a record, a timeline, a delete impact, the dashboard and the top-bar search. It never calls `/api/copilot` itself or the test sign-in endpoint.
- **R138 Limits on one question:** answering one question takes at most 8 API calls *[Assumption]*. When that isn't enough, the copilot says "That needs more than I can look up in one go. Try a narrower question." A list too long for the model is cut to the records the question needs, never made up to fill the gap *[Assumption: the plan says how lists are narrowed for the model]*.

#### Making changes

- **R139 What it can change:** asked to, the copilot can make any change a person can make on the screens, through the same `POST`, `PATCH` and `DELETE` endpoints and the move endpoint (sections 5.3 and 5.4): add, edit or delete an organization, contact, deal or activity, move a deal to another stage (including Won or Lost), and mark a follow-up done or not done. The same rules apply as on the screens, for example R15–R18 when a deal's stage changes and R31–R33 when a record is deleted. The person who confirms is recorded as who added or changed the record (R110).
- **R140 Confirm first:** before any change, the copilot shows a change card in the conversation saying what it's about to do, and nothing changes until the person confirms it. The card names the record and lists each field that changes, with its value now and after, for example "Move Acme fleet from Negotiation to Lost. Close date becomes 2 Dec 2026, probability 0%." It has two buttons: "Confirm" (primary) and "Cancel" (secondary). "Cancel", Escape on the card, a new question or "New conversation" changes nothing, and the card then says "Cancelled. Nothing was changed."
- **R141 One change at a time:** each card holds one change, and each is confirmed on its own. A request that needs several changes ("mark all three Acme deals as Lost") gets one card for the first, and the next card only after that one is confirmed or cancelled. There's no "confirm all".
- **R142 Deletes:** a delete's card is the delete dialog's message (R30), with the counts from the delete impact endpoint, for example "Delete Acme Ltd? Its 4 contacts and 3 deals will be kept, with no organization." Its confirm button is the destructive one, "Delete" (section 3.9 Components). Deleting is permanent (R36).
- **R143 The browser makes the change:** once the person confirms, the browser sends the change itself, through `src/api/` like any screen, with the person's token. The copilot's backend never sends a change (ADR-030). The card then says "Done." with a link to the record, or the API's error ("Couldn't save the deal. Check the highlighted fields." with the field messages, R48), and the copilot is told the result so its next answer reflects it. The pages showing that data refetch, as after any save (section 7.2).
- **R144 A card that's out of date:** if the record changed or was deleted after the card was shown, the confirmed change still follows the last-write-wins rule (ADR-003), and a record that's gone shows R56's message in the card ("This deal no longer exists").

#### When it can't answer

- **R145 Not set up:** without `OPENROUTER_API_KEY`, the app still starts and works, and the panel says "The copilot isn't set up. Ask whoever runs Accountable to add the OpenRouter key." with the question box disabled.
- **R146 The model fails:** if OpenRouter can't be reached, is busy, refuses the request, or takes longer than 55 seconds, the panel says "The copilot couldn't answer just now. Try again in a minute." with "Reference: 9f2c" (OBS-3), and the question stays in the box so it can be sent again. Nothing has changed, because changes only happen on a confirm (R143).
- **R147 The model is a setting:** the model is set for the whole team by `ACCOUNTABLE_COPILOT_MODEL`, in `.env` or Render's settings, and defaults to `openrouter/free`, OpenRouter's router across its free models (DEP-2). There's no choice of model in the app.

### What the copilot sends to OpenRouter

Each question sends OpenRouter the conversation so far, the copilot's instructions, and the API results it looked up, which include the team's records (names, emails, phones, notes and amounts). OpenRouter passes them to whichever provider runs the model. The person's token and the settings in `.env` never go to OpenRouter, and the OpenRouter key goes only in the request's own `Authorization` header (SEC-19, SEC-20). This is the one place the team's data leaves Accountable and Supabase (section 6.6, A-12).
