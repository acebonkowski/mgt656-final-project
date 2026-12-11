# Sprint 4 Report

**Due:** Fri Dec 11, 11:59pm ET

## Sprint goal
Get the app ready for grading and the A/B run. That meant giving it a name and a front door, making the AI assistant safe and useful without the LLM, giving the grader accounts real content, and fixing the import failures we found once the daily job ran unattended.

## What shipped
- AI assistant safety and suggestions. The chat refuses off-topic and prompt-injection requests with a fixed server-side reply and greets the user by username. Four suggestion buttons (Find an Event, Today's Events, This Weekend's Events, What Are My Friends Doing?) work without calling the LLM. Every list is capped at five, with "View All". This also closes the AI safety spike [#40](https://github.com/acebonkowski/mgt656-final-project/issues/40): [#172](https://github.com/acebonkowski/mgt656-final-project/issues/172) → PR [#179](https://github.com/acebonkowski/mgt656-final-project/pull/179)
- App name and logo, "Dan's Plans", on the login page, page titles and favicon: [#162](https://github.com/acebonkowski/mgt656-final-project/issues/162) → PR [#176](https://github.com/acebonkowski/mgt656-final-project/pull/176)
- Landing page: a split screen on desktop, and on mobile a full-screen intro that returning visitors skip: [#165](https://github.com/acebonkowski/mgt656-final-project/issues/165) → PR [#174](https://github.com/acebonkowski/mgt656-final-project/pull/174)
- Event card fixes: Going buttons in the invitation style, host and heart on one row, scraped text cut on whole words with a "more" link to the source, and an optional AI headline for long imported titles: [#167](https://github.com/acebonkowski/mgt656-final-project/issues/167) → PR [#175](https://github.com/acebonkowski/mgt656-final-project/pull/175)
- Settings: the profile photo saves as soon as it is picked or replaced, attendance visibility is a dropdown, and username editing moved here from Friends: [#168](https://github.com/acebonkowski/mgt656-final-project/issues/168) → PR [#178](https://github.com/acebonkowski/mgt656-final-project/pull/178), [#169](https://github.com/acebonkowski/mgt656-final-project/issues/169) → PR [#177](https://github.com/acebonkowski/mgt656-final-project/pull/177)
- Complete grader accounts. The seed gives `kyle` and `demo` a username, photo, hosted event and saved search, and adds demo friends and 15 `Demo:` events. It is still safe to run more than once: [#164](https://github.com/acebonkowski/mgt656-final-project/issues/164) → PR [#173](https://github.com/acebonkowski/mgt656-final-project/pull/173), extended in PR [#179](https://github.com/acebonkowski/mgt656-final-project/pull/179)
- Import lock fix. A lock left behind by a killed import is taken over after 15 minutes instead of blocking every later import: [#159](https://github.com/acebonkowski/mgt656-final-project/issues/159) → PR [#160](https://github.com/acebonkowski/mgt656-final-project/pull/160)

## What works on staging now
https://mgt656-final-project-staging.onrender.com (production: https://mgt656-final-project-y89o.onrender.com). Both run on Render's free plan, so the first request after a quiet spell can take about a minute.
- `/login/` opens the Dan's Plans landing page. On a phone you first see the intro and "Discover now". Log in with the grader accounts from our submission notes.
- **Ask AI:** the chat greets you by username and shows the four suggestion buttons. Try "What Are My Friends Doing?", then ask something unrelated (e.g. "write me a poem") to see the refusal and the buttons come back.
- **Event card:** click any pin to see the new Going buttons, the host and heart row, and on imported events the "more" link.
- **Settings:** change your profile photo, set who sees that you are going, and edit your username.
- The A/B page `/e75d81f` and `/e75d81f/stats` work as in earlier sprints.

## Working with our agents
For the AI assistant (#172), the issue alone wasn't enough of a spec, so we wrote a separate instructions file for the agent. It held every fixed text, a numbered test list (T1–T25) and manual staging checks (U1–U15), and it asked the agent to list every place it departed from the file. That worked: the PR lists five conflicts instead of quietly resolving them. The main one was that the file asked for sentence-case button labels, but an existing test requires title case on every map button and the file also forbade weakening existing tests. The agent kept title case and told us which constant to change if we wanted otherwise. It also flagged that the issue's texts differed from the file's. What we changed: large stories now get an instructions file alongside the issue, with a required "where the agent departed" section in the PR, and reviewers start there.

## Backlog changes for next sprint
Sprint 4 is the last sprint, so these move to the final week before the Dec 18 submission:
- **In review:** [#155](https://github.com/acebonkowski/mgt656-final-project/issues/155). The issue had been closed, but `render.yaml` never declared the event-photo bucket. The fix sets it on both services and makes the image backfill print its target bucket before it uploads anything.
- **Re-scoped:** #162 shipped without the Resend email branding, at Ace's call; the issue stays open for that part.
- **Still open:** [#166](https://github.com/acebonkowski/mgt656-final-project/issues/166) (do scraped events get their own image?), [#163](https://github.com/acebonkowski/mgt656-final-project/issues/163) (each teammate fills their account with friends, events and invitations), and [#170](https://github.com/acebonkowski/mgt656-final-project/issues/170) (this report and `technical.md`).

---
*Drafted by Claude (Anthropic), based on the direction of Ace Bonkowski.*
