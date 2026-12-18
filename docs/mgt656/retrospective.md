# Retrospective

## What went well
We built a focused app with a clear use case: finding and sharing events in New Haven. It has a small set of features that solve that problem well, instead of many half-finished ones. For the first-timers on our team, it was a low-stakes chance to work on a real software project end to end, from user stories to a deployed app.

GitHub was our single source of truth. Issues with a fixed structure and labels, the project board with one iteration per sprint, pull requests with reviews, and GitHub Actions for CI and the daily import kept everyone working from the same picture. Building the AI features was the most interesting part. Writing the rules for the assistant and testing edge cases, such as off-topic and prompt-injection requests, failed LLM calls and usage limits, taught us what a production AI feature needs beyond a good prompt.

## What we would do differently
At times the workload was spread unevenly, and that caused tension in the team. We let it build up instead of naming it early. Next time we would check the balance at the start of every sprint and rebalance the work then, not at the end.

We would also test in the real environment sooner. Several stories passed all their automated tests and still failed on staging (see below). End-to-end browser tests from Sprint 1 would have caught most of those failures before a person had to.

## How our way of working with AI agents changed
Our basic workflow stayed the same throughout the project:

1. Discuss a feature idea and the value it adds.
2. Sketch it out.
3. Describe it in depth to an LLM in voice mode and have it file the issues, with a user story and Given/When/Then acceptance criteria.
4. Split the issues among the team.
5. Each person builds their issues with a coding agent.
6. Review the agent's report of its tests and changes, then iterate.

What changed was how much we trusted the agent's "all tests pass.":

**Sprint 1:** The map passed every test but was 0px tall in the browser, because the tests only checked the HTML. From then on, every UI pull request needed a manual browser check before approval.

vs. 

**Sprint 2:** The create-event form passed its tests, but no event ever saved on staging. The agent's tests posted the form differently from a real browser. Regression tests now post what the browser actually sends, and every UI story is clicked through on staging before we close it.

vs. 

**Sprint 3:** The AI image backfill reported success but wrote to the wrong storage bucket, because the agent ran it with a local configuration. One-off commands against staging or production now get a read-only dry run first, and a person reviews it.

vs. 

**Sprint 4:** For large stories, the issue alone was no longer enough of a spec. We wrote a separate instructions file with every fixed text and a numbered test list. The agent had to list every place it departed from the file, so conflicts came to us instead of being quietly resolved.

By the end, the agent wrote most of the code and we spent our time on the spec before the work and on verification after it. That meant precise acceptance criteria, a "what the agent produced vs. what we changed" section in every PR, and checks on staging and production.
