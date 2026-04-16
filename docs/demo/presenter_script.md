# Presenter Script

This is the short **browser-based** live-demo script for TransitGPT Malaysia.

Use it together with:
- [demo_use_cases.md](/home/opc/hackaton/transportai/transportAI/docs/demo/demo_use_cases.md)
- [test_demo_showcase.sh](/home/opc/hackaton/transportai/transportAI/backend/scripts/test_demo_showcase.sh)

## Opening

### What to say

`TransitGPT Malaysia lets a non-technical user ask transport questions in plain language, get text answers when visuals are not needed, get charts when they are useful, keep multiple analyses pinned during the conversation, and submit feedback when an answer needs improvement.`

### Before you start

Do this in the UI:

1. Open the app in the browser.
2. Make sure you are on a fresh chat.
3. Type each prompt into the chat input box.
4. Use the on-screen buttons like `Pin`, `Needs Fix`, `Save Feedback`, and `New Chat`.

## Demo 1: Executive Briefing

### Step 1

In the chat input, type:

`what is ridership?`

Say:

`We start with a plain-language definition. This should stay text-only because not every question needs a chart.`

Point out:

- no chart appears
- answer explains ridership as passenger trips

### Step 2

In the chat input, type:

`show monthly trend for last month`

Say:

`Now we switch from explanation into analysis. The app recognizes this is a trend question and returns a chart.`

Point out:

- chart appears inline
- scope label is shown

Action:

- click `Pin`

### Step 3

In the chat input, type:

`which mode is the busiest?`

Say:

`This is a follow-up question. I did not repeat the time period, but the app keeps the last month context automatically.`

Point out:

- answer keeps `last month`
- chart stays relevant to the query

### Step 4

In the chat input, type:

`show it weekly`

Say:

`Now I use a natural follow-up: 'show it weekly'. The app keeps the same mode and changes only the time grain.`

Point out:

- weekly chart
- same mode context carried forward

Action:

- click `Pin`

### Step 5

In the chat input, type:

`what is lrt?`

Say:

`We can switch back to a text-only clarification and the app does not force a chart unnecessarily.`

Point out:

- text-only answer
- no chart

### Step 6

In the chat input, type:

`which station is the busiest?`

Say:

`Now we move from overall mode-level data to station-level Rapid Rail analysis.`

Point out:

- answer changes to station focus
- chart/analytics stay in the same conversation

### Step 7

In the chat input, type:

`remind me what OD means`

Say:

`This is another plain-language clarification. OD means origin and destination.`

Point out:

- text-only answer

### Step 8

In the chat input, type:

`show trend for it`

Say:

`Here 'it' refers to the station from the previous analytical answer, even though we had a text-only OD explanation in between.`

Point out:

- station trend chart
- correct station is preserved

Action:

- click `Pin`

### Step 9

In the chat input, type:

`how much history do those station records go back?`

Say:

`The app can also answer data coverage questions conversationally.`

Point out:

- text-only coverage answer
- readable date range

### Step 10

In the chat input, type:

`from this period, which is the busiest station`

Say:

`Now I reuse that coverage period as the next query scope without manually typing the dates.`

Point out:

- answer uses the covered station-data period

### Step 11

In the chat input, type:

`show the daily trend for it`

Say:

`The app keeps both the station and the period from the previous turn.`

Point out:

- daily station trend
- same scoped period
- multiple pinned charts visible on the right

## Demo 2: Relationship Analysis

### Step 1

In the chat input, type:

`which station is the busiest this year?`

Say:

`Next I’ll show a deeper use case: not just top stations, but how a station behaves relative to the wider network.`

### Step 2

In the chat input, type:

`does it move in the same direction as overall rail usage?`

Say:

`The app compares the selected station against the broader rail pattern using the overlapping data window.`

Point out:

- comparison chart
- natural-language explanation

Action:

- click `Pin`

### Step 3

In the chat input, type:

`which stations explain the March increase?`

Say:

`This shifts from one station to contribution analysis, showing which stations contributed most to the month-to-month increase.`

Point out:

- contribution chart
- ranked stations

### Step 4

In the chat input, type:

`which top stations are most correlated with overall rail trend this year?`

Say:

`Now the app ranks which stations move most similarly to the overall rail pattern.`

Point out:

- correlation ranking
- trend comparison support

Action:

- click `Pin`

### Step 5

In the chat input, type:

`show the trend for AG07: Masjid Jamek`

Say:

`I reset to one known station before the final comparison.`

### Step 6

In the chat input, type:

`compare station trend and total ridership trend for this year`

Say:

`Now the app compares one station directly against the overall ridership baseline, not just overall rail usage.`

Point out:

- indexed comparison chart
- station line plus overall ridership line

## Demo 3: Feedback Loop

### Step 1

Type:

`what is the busiest route this year`

Say:

`This is a useful example because today the app is strongest on mode, line, station, and trend analysis. True route or corridor analysis is not fully supported yet.`

### Step 2

Action:

- click `Needs Fix`
- choose `Wrong answer`
- type:

`For now this should clarify that route-level analysis is not supported and mode-level was used instead.`

- click `Save Feedback`

### What to say

`This is how we create a safe improvement loop. Instead of silently accepting a weak answer, we capture structured feedback that can later become a prompt improvement, a rule fix, a regression test, or training data.`

## Demo 4: Admin Review

### Step 1

Action:

- click `Review Feedback`

Say:

`Now I switch from the end-user chat into the admin review workflow. This is where the team can triage the feedback that was just submitted.`

Point out:

- review page opens in the UI
- feedback items are grouped in one workspace

### Step 2

Action:

- keep the filter on `Open`
- open the newest feedback card

Say:

`The reviewer can see the original user question, the assistant answer, the user's comment, and the technical context that supported the answer.`

Point out:

- saved question
- saved answer
- user comment
- SQL and dashboard scope if available

### Step 3

Action:

- change status to `Accepted`
- type:

`Accepted for follow-up. Route wording should explain current line-level fallback more clearly.`

- click `Save Review`

Say:

`Instead of leaving feedback as a loose note, the team can classify it, add a reviewer decision, and turn it into an actionable follow-up.`

Point out:

- review status saved
- reviewer note saved
- item can move from `Open` to `Accepted`

### Step 4

Action:

- change the filter to `Accepted`

Say:

`That closes the loop. The product not only captures feedback from users, it also gives the team an operational view to review and manage improvements.`

## Closing

### What to say

`So in one product, we have natural chat, visual answers only when useful, strong conversational context, station and network analysis, a multi-chart workspace, built-in user feedback, and an admin review flow to manage improvements.`

## Pre-Demo Check

Before presenting, the team can run this internal validation:

```bash
bash backend/scripts/test_demo_showcase.sh
```

If that passes, the core presenter flow is in good shape.

For the admin review section, also do one quick manual UI check:

1. submit one `Needs Fix` feedback item
2. open `Review Feedback`
3. confirm the new item appears in the `Open` queue
