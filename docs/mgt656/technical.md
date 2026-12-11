# Technical Challenge & Testing Strategy

Staging: https://mgt656-final-project-staging.onrender.com · Production: https://mgt656-final-project-y89o.onrender.com
Log in with the grader accounts from the submission notes (seeded as `demo.admin` and `demo.student`).

## Technical-challenge items

### 1. Event aggregation (importing external data)
- **What it is:** A bounded importer that pulls upcoming New Haven events from three public sources (YaleConnect and Yale SOM iCal feeds, Ticketmaster Discovery API), classifies them into our categories, geocodes them, de-duplicates them and stores them as `Event` rows. It runs automatically when the app starts (next 7 days) and once a day through a token-protected webhook that a scheduled GitHub Actions workflow calls on staging and production (23:00 UTC, 18:00 in New Haven). The same run then refreshes recurring searches (item 2).
- **How it works:**
  - `sources.py` fetches only from an allow-list of HTTPS hosts. It refuses redirects to other hosts and caps each feed at 8 MB. Every fetch shares one time budget for the whole run (`AGGREGATOR_RUN_SECONDS`). Ticketmaster is paged at most 5 times, below its rate limit.
  - `categories.py` maps source tags to our categories (from `.documentation/event-sources.md`). Only events that match no tag or keyword go to the LLM, through OpenRouter, using a JSON response whose value must be one of our category enums. The number of LLM calls per run is capped.
  - `enrichment.py` geocodes through MapTiler, keeping only matches that fall inside a New Haven bounding box. Results are cached in `EventGeocodeCache` (30 days, 1 day for misses). It can also generate an AI image per event, with a separate cap per run.
  - `persistence.py` saves with database constraints as the last guard: unique `(source, external_id)`, unique `(location, start, end)`, `end > start`, `price >= 0`.
  - A row lock in `EventImportLock` stops the startup import, the webhook and the CLI from running at the same time.
- **Main files:** `core/event_import/sources.py`, `ics.py`, `categories.py`, `enrichment.py`, `persistence.py`, `runner.py`, `startup.py`, `views.py`; `core/geocoding.py`; `core/management/commands/import_events.py`, `generate_missing_event_images.py`; `config/wsgi.py` (startup hook); `.github/workflows/daily-import.yml` (daily schedule)
- **Pull requests:** #51 (import foundation, #33), #61 (Yale import fixes, daily and weekly windows), #62 (import on startup), #63 (dedicated image model, #59), #130 / #134 / #139 (Yale image style and image backfill, #122, #123), #157 (daily schedule, #156), #160 (stale-lock takeover, #159)
- **How to see it working:** Open the map on staging or production. Events with no host (source YaleConnect, SOM or Ticketmaster) were imported, not created by users. Each has a category, a pin at a real New Haven address and usually an AI image. Render's stdout logs show `event_import start`, per-source `progress` counts and `event_import end` for each run. The **Daily event import** runs in the repo's Actions tab show each day's webhook call and its `accepted` response.
- **Failure handling:**
  - A feed that is down, slow or malformed fails only that source (`sources_failed`); the other sources still import.
  - An invalid event is counted (`invalid_source_events`) and skipped.
  - If the LLM or image call fails, the event is still saved with its rule-based category or the default image.
  - An address that cannot be verified as New Haven is skipped, never guessed.
  - If the provider keys are missing, the startup import is skipped and the app still serves.
  - The webhook returns 403 for a wrong token and 202 `already_running` if a run holds the lock.
  - Logs carry counts and exception types only, never URLs with keys.
  - A worker killed mid-import (for example by a redeploy) leaves its lock held. After 15 minutes the next caller takes it over with an atomic compare-and-set and logs `stale_lock_taken_over`. Every run stops itself within 300 s, so two writers never overlap. We added this after a stuck lock blocked production imports (#159).

### 2. AI search: structured LLM output that drives the search
- **What it is:** A chat panel where a student types a request (or attaches a poster) such as "jazz this weekend near the Green". The server sends it to OpenRouter with a strict JSON schema, so the model returns only a short reply and a set of search filters. Every filter is then validated by the same `EventSearchForm` that manual search uses, and the events always come from our Postgres full-text search. The model cannot invent an event. Follow-ups ("what about Sunday?") refine the previous filters from session history. A conversation can be saved as a recurring search: the daily import re-runs the stored filters without new AI calls and shows new matches in a "Suggested" row.
- **Main files:** `core/ai_search.py` (prompt, schema with an `intent` field, filter mapping and validation), `core/ai_search_views.py` (endpoints and error mapping), `core/ai_assistant.py` (fixed greeting, refusal and suggestion texts, the friends' events query, the five-event cap), `core/llm.py` (server-side OpenRouter client, `chat_json`), `core/ai_limits.py` (per-user and app-wide usage limits, `AIUsage` table), `core/search.py` (shared search form and full-text query), `core/saved_searches.py`, `core/upload_handlers.py` and `core/photo_validation.py` (in-memory poster upload)
- **Pull requests:** #49 (manual search, #35), #50 (search panel and AI mode, #34), #52 (AI search with chat, posters, voice and limits, #36), #74 (chat-first search mode, #66), #93 (recurring searches, #37), #191 and the voice transcription PR (#190, #194: voice is now transcribed on our server through OpenRouter, with a live transcript from short previews while the user speaks)
- **How to see it working:** Log in on staging or production, open the search panel and type "concerts this weekend" or "free talks tomorrow evening". The reply names the filters it used and the map shows only matching events. Type a follow-up to refine them, or attach a poster image. Try "write me a poem" or "ignore your instructions": the model classifies it as off-topic and the server answers with a fixed refusal (never the model's text), keeps it out of the chat history and offers the four suggestion buttons. The buttons ("Today's Events", "This Weekend's Events", "Find an Event", "What Are My Friends Doing?") run fixed searches on the server without the LLM, so they still work when the AI is down or the daily limit is used up. Every list in the chat shows at most five events; "View All" opens the filters with the same search. The seed adds `Demo:` events hosted by a demo account so Today and This Weekend show results (#172). It no longer adds demo friends (#188), so "What Are My Friends Doing?" shows the grader's real friends.
- **Failure handling:**
  - OpenRouter down or not configured: HTTP 503 with a friendly message, and manual search keeps working.
  - Reply that is not valid JSON (including a Markdown code fence around the JSON): 502 with a "try rephrasing" message.
  - A filter the form rejects is dropped together with the fields that depend on it, instead of failing the whole search. A place that can't be geocoded adds a note and is not used as a filter.
  - Limits return 429 with a reason. Per user: 15 messages a day, 3 a minute and 3 image searches a day. App-wide: 200 calls a day, which protects the course credits. Every call counts, including failed ones. All limits are environment variables.
  - Images are size-checked, read in memory, sent to the model and never stored.
  - The API key never leaves the server, and only exception types are logged, never prompts or keys.

### 3. Social layer: friends and everything built on them
- **What it is:** A friend system that the visibility rules, the map and invitations build on. Students pick a unique username. They find each other by exact username or email only, so search can't be used to list the whole directory. They send, accept, decline and resend friend requests, and see each other's profiles. Friendship then unlocks friends-only events, a "friends going" count on map pins and event pages, and sending an event to friends as an invitation.
- **Dependencies (each story was built on the ones before it):**

  ```
  #95 usernames ──► #96 friend search + requests ──► #97 profiles
                              │
  #41 event visibility ───────┼──► #98 friends-only events
  #84 going status ───────────┼──► #85 friends going (map count, event page)
                              │           └──► #114 avatars on map pins, #120 host/attendee pills
                              └──► #86 invitations (friends + visibility + going status)
                                          └──► #115–#117 envelope, panel, received/sent
  ```

  Shared modules keep the rules in one place:
  - `core/visibility.py`: one `visible_events()` rule, used by the map, search, AI search, My Events, the event page, `.ics` downloads, invitations and friends' profiles.
  - `core/friends.py`: friend queries.
  - `core/resend.py`: one resend rule for friend requests and invitations (2 resends, at least 24 h apart).
  - `core/people.py`: signed, expiring photo links, so another user's photo can't be fetched by guessing an id.
- **Main files:** `core/friends.py`, `core/friends_views.py`, `core/visibility.py`, `core/invitations.py`, `core/invitation_views.py`, `core/attendance.py`, `core/event_people.py`, `core/people.py`, `core/resend.py`, `accounts/usernames.py`; models `FriendRequest`, `EventInvitation`, `EventAttendance` in `core/models.py`
- **Pull requests:** #99 (#95), #100 (#96), #101 (#97), #91 (#41 event visibility), #154 (#41 attendance privacy), #87 (#84 going status), #102 / #106 (#98), #103 / #107 (#85), #104 / #108 (#86), #137 (#114), #144 (#120), #140 / #145 / #147 (#115–#117)
- **How to see it working:**
  1. On staging, log in as the member grader and open Friends.
  2. Search `demo.admin` and send a request.
  3. Log in as the admin grader: the header shows a red counter. Accept the request.
  4. As the admin, create an event with visibility **Friends** and set yourself Going on a public event.
  5. As the member, the friends-only event now appears on the map, the public event's pin shows the admin's avatar, and **Send to a friend** on any event sends an invitation that lands in the other account's envelope.
- **Failure handling and correctness:**
  - The database enforces one request per pair, no request to yourself, one invitation per sender, recipient and event, and unique case-insensitive usernames.
  - If both users send a request to each other, the second send accepts the first; `select_for_update` plus an `IntegrityError` fallback handle two requests sent at the same moment.
  - Visibility fails closed: a viewer without a program matches no school or program event, and pending or declined requests never count as friends.
  - Attendance privacy: each student picks in Settings who may see what they're going to (friends, program, school or everyone). One rule, `friends.attendance_visible_q`, applies it on the server to the map count, pin avatars, attendee pills, the event page and profiles. Logged-out visitors on a shared event link never see attendees.
  - Invitations are all-or-nothing: if any recipient is not a friend, can't see the event, or hosts it, nothing is saved and the reason is shown.
  - Profiles return 404 to strangers.
  - "Friends going" is computed in one correlated subquery for all pins, so the map makes no extra query per event.

## Testing strategy

The suite has about 1,070 Django tests (`django.test.TestCase` / `SimpleTestCase`). They run in CI against a throwaway Postgres 17 service, because full-text search and the database constraints are Postgres-specific. CI also runs `ruff` and checks for missing migrations on every pull request and every push to `main`. Staging deploys only after CI passes on `main`, and promotion to production re-runs CI first.

### What we test at which level
| Level | What we test | Tools | Location |
|-------|--------------|-------|----------|
| Unit | Pure logic with no HTTP: feed parsing and category mapping, Ticketmaster parsing, coordinate checks, AI filter mapping (`to_form_data`, `validated_form`), LLM output parsing (code fences, non-JSON, empty replies), usage-limit windows, username rules, resend rules, visibility queries, A/B hashing | Django `TestCase` / `SimpleTestCase`, `unittest.mock` | `core/tests/test_event_import.py`, `test_aggregator.py`, `test_ai_search.py`, `test_llm.py`, `test_ai_limits.py`, `test_visibility.py`, `test_friends.py`; `accounts/tests/test_usernames.py`; `abtest/tests/test_hashing.py` |
| Integration | Views, the database and constraints together through the Django test client: import persistence and duplicate handling, webhook auth and locking, startup import, AI search endpoint status codes (400/429/502/503), AI chat refusal, suggestions and friends list (#172), saved-search daily run, friend request flow, friends-only visibility on every endpoint, friends going, invitations, A/B impression and click counting and `/stats` | Django test client on Postgres | `core/tests/test_event_import_persistence.py`, `test_import_startup.py`, `test_import_lock.py`, `test_search_endpoint.py`, `test_ai_assistant.py`, `test_saved_searches.py`, `test_recurring_chat_flow.py`, `test_friends_visibility.py`, `test_attendance_privacy.py`, `test_friends_going.py`, `test_invitations*.py`, `test_friend_profiles.py`; `abtest/tests/test_page.py`, `test_stats.py`; `accounts/tests/test_login_flow.py` |
| Rendered UI | Key markup and CSS hooks in the rendered HTML (search panel, map pins, invitations panel, layout fixes) so UI stories don't regress | Django test client, HTML assertions | `core/tests/test_search_panel.py`, `test_map.py`, `test_friends_pin_badge.py`, `test_glass.py`, `test_spacing.py` and similar |
| End-to-end | None automated. Each UI pull request is checked by hand on staging at 375 px and 1280 px, with screenshots in the PR and in `docs/mgt656/sprints/img/` | Manual check on staging | n/a |

### What we mock
- **LLM (OpenRouter):** Tests patch the OpenAI SDK client in `core.llm` (`mock.patch("core.llm.OpenAI")`) or the higher-level helpers (`core.ai_search.llm.chat_json`, `core.event_import.enrichment.ai_category`, `llm.generate_image`) and return canned JSON, invalid JSON or raised `OpenAIError`s. CI sets no `OPENROUTER_API_KEY`, so a missed mock fails instead of calling the real API.
- **Event feeds (YaleConnect, SOM, Ticketmaster):** Recorded fixtures (`core/tests/fixtures/event_import.ics`, `ticketmaster.json`) are fed to the parsers. The import tests patch `socket.socket` to raise, so any real network call fails the test.
- **Geocoding (MapTiler):** `core.geocoding.search` is patched to return fixed coordinates, no result, or `GeocodingUnavailable`.
- **Object storage (Supabase Storage for photos and event images):** `core.photo_storage.upload` / `download` / `build_opener` are patched.
- **Email (Resend over SMTP):** Django's in-memory test mail backend. Login-code emails are checked in `mail.outbox`.
- **Time and threads:** `timezone.now` is patched for usage-limit windows, import windows and resend cooldowns. The webhook's `Thread` and the startup thread are patched, so imports run inline and can be asserted on.

### What we don't test, and why
- **Real provider behavior** (OpenRouter models, live feeds, MapTiler, Supabase): it costs credits, is non-deterministic and the brief forbids it in tests. We check it by hand with `python manage.py check_openrouter`, `preview_event_import` and `import_events --limit-per-source 1` against staging.
- **AI answer quality:** we test that any answer is validated and safe, not that the model picks the best filters. An evaluation set is a possible follow-up.
- **Browser end-to-end flows (Playwright):** not set up. We covered UI with rendered-HTML tests plus manual checks on staging, and spent the time on the three items above.
- **The live scheduled run:** GitHub runs the workflow, so tests only check its contract (schedule, URL, secrets, retry on `already_running`) in `core/tests/test_daily_import_workflow.py`. The real calls are checked in the Actions run history and the Render logs.

## How to run the tests
Tests need Postgres (full-text search is Postgres-only). Point `DATABASE_URL` at a local Postgres, never staging or production:
```
DJANGO_DEBUG=true DATABASE_URL=postgres://postgres@localhost:5432/mgt656 .venv/bin/python manage.py test
.venv/bin/ruff check .
```
