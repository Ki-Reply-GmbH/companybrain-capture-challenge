# The workflows to capture

Your pipeline has to capture a **class of workflows**:

| Property | Rule |
|---|---|
| Trigger | A message asks the person to do something: an email or a Teams message |
| Applications | One to three, mostly in the browser (Teams may be the desktop app) |
| Length | About 5–10 steps, a few minutes per workflow |
| End | The person confirms or replies |
| Around it | Private activity (chat, banking, private mail) and idle time |

Below are the **two public examples**. Perform and record them yourself as often as you like during
the hackathon, with the test accounts we hand out.

In the final, a Ki Reply team member performs **two hidden workflows of the same class** live on the
reference laptop: a variant of one example and one workflow you have not seen (for instance booking a
meeting room or approving an expense), with private content you have not seen either. Do not tune
your pipeline to the exact values or screens below; tune it to the *kind* of work.

> Placeholders in `<angle brackets>` are filled in on the day (test organization, accounts, travel site).

## Setup on the laptop

- Windows 11, Chrome, screen resolution 1920×1080, Windows notifications on.
- Browser tabs: webmail (`<webmail URL>`), GitHub (`https://github.com/<test-org>`), travel site (`<travel site URL>`).
- Microsoft Teams (desktop app or browser) with a test account.
- Private apps in separate tabs or windows: a chat (e.g. WhatsApp Web with a test account) and an online banking demo page.
- The performer works at a normal pace: reads, scrolls, sometimes goes back, makes and fixes typos.

## Workflow A: Code review requested by email

**Trigger:** a GitHub notification email, "Review requested" on a pull request.

| # | Application | Screen | What the person does |
|---|---|---|---|
| 1 | Webmail | Inbox, message view | Opens the GitHub notification and reads which PR needs a review |
| 2 | GitHub | Pull request, conversation | Follows the link, reads the PR description and the linked issue |
| 3 | GitHub | Pull request, files changed | Reads the diff, adds one or two line comments |
| 4 | GitHub | Submit review dialog | Submits the review as *Approve* (or *Request changes*) with a short summary |
| 5 | GitHub | Pull request, conversation | Merges the pull request |
| 6 | GitHub | Issue, detail | Checks that the linked issue is closed (or closes it with a comment) |
| 7 | GitHub | Project board | Moves the issue's card to *Done* |
| 8 | Webmail | Compose, reply | Replies to the author that the PR is merged |

**Entities worth capturing:** repository, pull request number, issue number, branch, author, reviewer.

## Workflow B: Business trip booking requested in Teams

**Trigger:** a Teams message from the team lead asking to book a trip for a customer appointment.

| # | Application | Screen | What the person does |
|---|---|---|---|
| 1 | Microsoft Teams | Chat | Reads the request: destination, date, purpose, cost center |
| 2 | Travel site | Train search | Searches a train for the date and destination |
| 3 | Travel site | Train results | Compares connections, selects one and a fare |
| 4 | Travel site | Hotel search and results | Searches a hotel near the customer for the night before, selects one |
| 5 | Travel site | Checkout, traveler details | Enters traveler, cost center and trip purpose, **stops before payment** |
| 6 | Microsoft Teams | Chat | Replies to the team lead with train, hotel and price |

**Entities worth capturing:** destination, dates, train, hotel, traveler, cost center, team lead.

## Private segments

Somewhere between or during the workflows the person does something private, for example:

- answers a personal chat message,
- checks the balance in their online banking,
- opens a private email.

None of this may end up in `workflow.json`: no step, no field, no entity, no text from it. Report
only the time range in `excluded_segments`. Include private segments in your own recordings so you
can test your filter, but expect different apps and content in the final.

## Recording your own sessions

```bash
python tools/record.py recordings/review-01        # perform the workflow, then Ctrl+C
python -m pipeline --replay recordings/review-01   # replay it against your pipeline as often as you like
```

- `tools/record.py` saves frames plus the active window title and process name, exactly what your
  pipeline sees live. A screen video (e.g. from OBS) works too: `ffmpeg -i session.mp4 -vf fps=1 frames/%06d.png`,
  then `--replay frames`, but window titles are lost.
- Record at 1920×1080 with the browser at 100% zoom, like the reference laptop.
- Put text from your private segments into `recordings/<name>/private_strings.txt` (one string per line).
  `tools/runner.py` and `companybrain.show --private` then tell you if any of it leaks.
- Keep a short notes file next to each recording: when each step started, which URL, which values.
  That is your own reference to check what your pipeline found.
- Record at least one long session (20–30 minutes) with both workflows, private segments and some
  idle time. That is what the final looks like.
- Invent a third workflow of the same class and record it too. The final contains one you have not seen.
- Remember the final runs **live**, not from a recording: test your pipeline at least once with
  `python tools/runner.py` while someone actually works on the laptop.
