# Demo Use Cases

This guide gives you a simple **UI-based live-demo story** that covers the major product features without overselling unsupported behavior.

## Demo Format

Use the **web UI in the browser**, not terminal commands, for the live presentation.

Live-demo flow:
- open the app in the browser
- type each prompt into the chat input
- click the UI actions like `Pin`, `Needs Fix`, and `Save Feedback`
- use `New Chat` between use cases when you want a clean reset

The shell script at the end is only for **internal rehearsal and validation before the demo**, not for the actual presentation.

## Best Demo Theme

Use this framing:

**TransitGPT Malaysia helps a transport stakeholder move from plain-language questions to trustworthy answers, visuals only when useful, and a feedback loop for continuous improvement.**

## Use Case 1: Executive Demand Briefing

### Goal

Show that the app can handle:
- natural chat
- text-only definitions
- trend charts
- follow-up context
- station drill-down
- multiple pinned charts

### UI Walkthrough

In the chat UI, type these in one chat session:

1. `what is ridership?`
2. `show monthly trend for last month`
3. `which mode is the busiest?`
4. `show it weekly`
5. `what is lrt?`
6. `which station is the busiest?`
7. `remind me what OD means`
8. `show trend for it`
9. `how much history do those station records go back?`
10. `from this period, which is the busiest station`
11. `show the daily trend for it`

### UI Actions

Do these during the same flow:

1. After step 2, click `Pin`.
2. After step 4, click `Pin`.
3. After step 8, click `Pin`.
4. Point out that the right panel now keeps multiple charts instead of replacing the previous one.

### What This Proves

- definitions stay chat-only
- chart questions render visuals
- `show it weekly` keeps the previous mode and date scope
- station questions switch to the Rapid Rail station dataset
- `show trend for it` keeps the previous station context
- station coverage text can still drive the next scoped question

## Use Case 2: Station-to-Network Relationship Analysis

### Goal

Show that the app can go beyond simple top/bottom queries and explain movement similarity using the data that overlaps.

### UI Walkthrough

Click `New Chat`, then in the chat UI type these in one chat session:

1. `which station is the busiest this year?`
2. `does it move in the same direction as overall rail usage?`
3. `which stations explain the March increase?`
4. `which top stations are most correlated with overall rail trend this year?`
5. `show the trend for AG07: Masjid Jamek`
6. `compare station trend and total ridership trend for this year`

### UI Actions

1. After step 2, click `Pin`.
2. After step 4, click `Pin`.

### What This Proves

- station context carries across analytical follow-ups
- the app can compare one station against the broader network
- it can rank contribution and movement similarity
- comparison outputs return charts, not just text

## Use Case 3: Human-in-the-Loop Improvement

### Goal

Show that the app is not a black box: if an answer is off, the team can capture structured feedback for improvement.

### UI Walkthrough

Click `New Chat`, then use this intentionally challenging phrasing in the chat UI:

1. `what is the busiest route this year`

Then say:

`Today the app answers this using the mode or line level, not a true route corridor. If we want to improve how it handles that phrasing, we can save feedback directly from the chat.`

### UI Actions

1. On the assistant answer, click `Needs Fix`.
2. Choose `Wrong answer`.
3. Add this comment:
   `For now this should clarify that route-level analysis is not supported and mode-level was used instead.`
4. Click `Save Feedback`.

### What This Proves

- the app supports reviewable answer feedback
- feedback is structured, not just free-form
- your team can improve prompts, rules, tests, and future model tuning using real user corrections

## Use Case 4: Admin Review And Triage

### Goal

Show that saved feedback does not disappear into a black box. The team can review it in one place, inspect the supporting context, and assign a clear disposition.

### UI Walkthrough

Continue from Use Case 3 in the same browser session:

1. Click `Review Feedback` in the chat header.
2. Keep the filter on `Open`.
3. Open the newest feedback card.
4. Read the saved question, answer, user comment, SQL, and dashboard scope.
5. Change the review status to `Accepted`.
6. Add this reviewer note:
   `Accepted for follow-up. Route wording should explain current line-level fallback more clearly.`
7. Click `Save Review`.
8. Optionally change the filter to `Accepted` to show that the record moved out of the open queue.

### What This Proves

- chat feedback flows into an admin review queue
- reviewers can see both user-facing and system context together
- the team can triage issues instead of treating feedback as an unstructured comment pile
- review status creates a simple operational workflow: open, accepted, or dismissed

## Recommended Live Demo Order

Use this order:

1. Use Case 1
2. Use Case 2
3. Use Case 3
4. Use Case 4

This gives you a clean narrative:

1. basic trust and usability
2. analytical depth
3. governance and improvement loop
4. operational review and follow-through

## Honesty Notes

Keep these statements consistent during the demo:

- `Ridership` means passenger trips, not unique people.
- Station-level Rapid Rail data currently covers only the loaded 2026 period.
- Headline ridership data goes back to 2020.
- `Route` is not true corridor analysis yet; today the app is strongest on mode, line, station, trend, and station-to-network behavior.

## Internal Validation

To validate the main demo flows **before presenting**, run:

```bash
bash backend/scripts/test_demo_showcase.sh
```

This smoke test is for the team, not the live audience. It checks:

- mixed text-only and chart conversation flow
- relationship-analysis flow
- feedback endpoint response

For the admin review part, do one manual browser check before the demo:

- submit one `Needs Fix` feedback item
- open `Review Feedback`
- confirm the item appears under `Open`
