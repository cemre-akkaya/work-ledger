# How Work Runs (Lead + AI Agent + Team)

Goal: the lead touches work in **one place** at fixed times. The AI assistant handles remembering,
chasing prep, and bounded execution. Nothing reaches the team or an external partner without an
explicit `send`.

## 1. Every item has exactly one lane (the owner decides the lane)

| Lane | Owner | What happens | Lead's effort |
|---|---|---|---|
| **Team** | Functional leads & agencies | Batched into **one message per person per week**. Agent findings go as *"we saw X, can you check?"* so the owner validates. Never treated as fact. | Approve the Monday batch |
| **Agent** | Coding / ops agent | Does the bounded work (drafts, analysis, preview-branch changes). Output lands on the Desk as `review`. | Review when it lands |
| **Lead** | Executive / founder | Only decisions, approvals, and replies owed to someone. The agent drafts the reply first. | Daily 20 min |

## 2. The Desk (`desk.yaml`): the only list the lead works from

Four item types, **capped at 8 shown per day**, oldest and due first:

- **`send`** — a drafted message to someone. Reply `send 3`, `edit 3: ...`, or `drop 3`.
- **`review`** — the agent finished something. Preview link + what to check. Reply `ok 4` (ship) or `fix 4: ...`.
- **`decide`** — a yes/no with the agent's recommendation. Reply `yes 5` / `no 5`.
- **`reply`** — someone is waiting on the lead. The agent drafts it so it becomes a `send`.

## 3. Weekly Rhythm (example schedule)

| When | Job | Lead's effort |
|---|---|---|
| Mon-Fri 08:45 | **Morning Desk** in a private DM: today's Desk items (max 8) + overdue/due across the team (one line each). Mondays also carry the **weekly team batch** (one drafted check-in per person). | 20 min slot at 09:00. Reply in thread. |
| Mon-Fri 11:00, 15:00 | **Sweep**: reads thread replies, sends approved drafts, ships `ok`'d work, files decisions, and captures new asks from chat/email into `inbox/pending.yaml`. | None |
| Fri 13:00 | **Weekly updates check**: reminds anyone who has not posted weekly bullets yet. | None once standing-approved |
| Fri 16:00 | **Weekly wrap**: closed / slipped / next week per person, synced to your 1:1 notes doc. | Read 3 min |
| Monthly (25th & 6th) | **Target & results check**: checks whether monthly plans and actuals were posted. | None once standing-approved |

Off-cycle chasing is reserved for items marked `urgent: true` (overdue **and** blocking something).
Everything else waits for the Monday batch, Friday updates, or the 1:1.

## 4. Where things live

- **Ledger (`<company>/<pillar>.yaml`)**: master record of every project, task, owner, KPI, and date.
- **`desk.yaml` & `desk.d/*.yaml`**: what needs the lead today.
- **`inbox/pending.yaml`**: raw asks captured from Slack/email before they are filed.
- **`log/YYYY-MM-DD.md`**: append-only daily change log (Git tracks every edit).
- **`BOARD.md`**: generated overview (`work-ledger render`), never edited by hand.

## 5. Operating rules

- Team items are phrased as validation asks with evidence, never instructions based on an agent's reading.
- Customer-visible changes stay `awaiting-approval` and ship only after `ok` on the Desk (preview link first).
- No outbound message leaves the private DM without explicit `send` (except standing-approved reminders).
- Tasks use `due:` for real deadlines and `check:` when there is no hard deadline. Nothing open is undated.
