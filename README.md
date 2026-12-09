# leadpipe

**A client delivery pipeline you can audit. CSV in, a qualified-lead report out, and a tamper-evident record of everything that happened.**

[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)
[![Stdlib](https://img.shields.io/badge/runtime-stdlib%20only-4B8BBE.svg)](https://docs.python.org/3/library/)

---

## Why this exists

Most lead tooling optimises for *volume*. It finds more leads, makes more
lists, and hands the client a spreadsheet of several hundred names that
looks like pipeline and is mostly noise.

That is a trap for both sides. The client pays for qualified opportunities,
gets a list of several hundred, and cannot tell which ten to call. They
call all of them. Nothing converts, and the agency looks like it delivered
volume and missed the point.

`leadpipe` optimises for the opposite: **it will not call a lead qualified
when the evidence does not support it**, and **it will not lose a lead
between one tool and the next.**

- **Deduplication** - the same business arrives by Maps, by form and by
  referral. It is merged once, and the report says what was merged and why.
- **Explainable scoring** - every score keeps its components, so a client
  can be told exactly why a lead landed where it did. A score with no
  explanation is not usable in a sales meeting.
- **Disqualification as a first-class outcome** - a lead that opted out, or
  has no way to be contacted, is *excluded*, not scored low and averaged in.
- **Follow-up sequences that respect the data** - a rule never fires on a
  channel the lead has no way to receive.
- **A CRM sync *plan*, not a CRM write** - the client reviews what would be
  written before anything is written.
- **A tamper-evident audit log** - every step is hash-chained, so "what
  actually happened, and can you prove it?" has an answer.

**The rule underneath all of it: a lead that cannot be worked is reported as
excluded, with the reason. Never as a low score averaged into a high
average.**

---

## Install

```bash
git clone https://github.com/sajjad-rabby/leadpipe.git
cd leadpipe
```

That is the whole installation. There are no runtime dependencies.

To get the `leadpipe` command:

```bash
pip install -e .
```

---

## Use

```bash
# One-off summary from a lead list
leadpipe examples/sample_leads.csv

# Write the client report (Markdown + a shareable HTML dashboard)
leadpipe examples/sample_leads.csv --out report/ --title "January pipeline review"

# Produce a CRM sync plan to review before anything is written
leadpipe examples/sample_leads.csv --format plan

# Keep a hash-chained record of the run
leadpipe examples/sample_leads.csv --audit audit.jsonl

# Move the qualification line for a different offer
leadpipe leads.csv --qualified-threshold 65
```

Formats: `summary` (default), `markdown`, `html`, `json`, `plan`.

---

## The input format

A CSV with a header row. Columns are matched by name, and anything missing
is simply absent:

| Column | Type | Notes |
|---|---|---|
| `name` | text | Contact name |
| `business_name` | text | The company |
| `email` | text | Normalised to lowercase for matching |
| `phone` | text | Digits-only matching, country codes tolerated |
| `website` | text | Used to confirm a business is real |
| `city`, `country` | text | Geography |
| `source` | enum | `google_maps`, `website_form`, `referral`, `linkedin`, `cold_outreach`, `event`, `paid_ad`, `other` |
| `stage` | enum | `new`, `contacted`, `engaged`, `qualified`, `customer`, `disqualified` |
| `tags` | list | Comma or semicolon separated |
| `notes` | text | Free text |
| `employee_count` | int | Optional |
| `last_activity_days` | int | Days since the last interaction |
| `opted_out` | bool | `yes`, `true` or `1` |

---

## What it measures

### Lead score

A weighted sum of five signals, normalised to 100:

| Component | Weight | What it looks at |
|---|---:|---|
| **Completeness** | 30 | How much of the record is filled in - email and phone are worth more than a city |
| **Contactability** | 25 | Email, phone, website. A business-domain email beats a free-mail address |
| **Business fit** | 20 | A website, a company name and a city - evidence the business is real |
| **Source quality** | 15 | A referral beats a cold list |
| **Engagement** | 10 | Recency. Unknown activity is scored *below* neutral, because "we do not know" is not evidence of interest |

The default qualification line is **75**. A score of 75 means the record is
complete, the lead is reachable, the business is identifiable and there is
recent evidence of interest. Below that, a lead is still worth contacting -
it is just not qualified, and it is not reported to a client as such.

Every threshold is an argument. What counts as qualified changes with the
offer, so `--qualified-threshold` and `ScoreWeights` are yours to set.

### Deduplication

Two records are the same lead when they share a normalised email, a
normalised phone, or a business domain that is not a free-mail provider.

Matching is deliberately conservative. Fuzzy name matching is not used: it
merges distinct businesses far more often than it catches duplicates, and a
false merge loses a real opportunity. Nothing is deleted - the duplicate is
merged into the kept record, gaps are filled, and the report shows what was
merged and on what evidence.

### Follow-up sequences

Four rules by default: an email on day 0, an email on day 3, a call on day
7, and a closing email on day 14. A rule whose channel the lead cannot
receive is recorded as *skipped with a reason*, not silently dropped.

### CRM sync plan

The tool produces a **plan**: a list of concrete creates and updates, each
with a payload and a reason, plus a list of what was skipped and why. It
does not talk to HubSpot or Zoho. A tool that writes straight into a CRM
cannot be reviewed before it runs, and a client who does not trust the tool
will not let it near their pipeline.

### Audit log

Every step is written to an append-only JSONL log where each entry carries
the hash of the previous one. Change any entry and every hash after it
breaks, and `verify()` says exactly where.

```python
from leadpipe import AuditLog

log = AuditLog.load("audit.jsonl")
log.verify()
# {'valid': False, 'position': 42, 'reason': 'entry 42 (crm_create) has been altered...'}
```

---

## Architecture

```mermaid
flowchart TB
    subgraph Inputs["Input"]
        CSV["Lead list CSV"]
    end

    subgraph Pipeline["leadpipe"]
        CLI["cli.py<br/>load, threshold, output format"]
        DED["dedupe.py<br/>email / phone / domain matching,<br/>conservative merges"]
        SCO["scoring.py<br/>five weighted signals,<br/>disqualifiers"]
        FUP["followup.py<br/>rule resolution,<br/>channel availability"]
        SYN["sync.py<br/>payload mapping,<br/>create / update / skip plan"]
        AUD["audit.py<br/>hash-chained JSONL log"]
        PIPE["pipeline.py<br/>the whole flow in one call"]
        REP["report.py<br/>Markdown + HTML"]
    end

    CSV --> CLI
    CLI --> PIPE
    PIPE --> DED
    DED --> SCO
    SCO --> FUP
    SCO --> SYN
    PIPE --> AUD
    DED -.-> AUD
    SCO -.-> AUD
    SYN -.-> AUD
    PIPE --> REP
    CLI --> REP
```

The order is deliberate: deduplicate first so nothing is scored or synced
twice, then score, then sequence follow-ups, then plan the CRM writes.

---

## The report

### Markdown

For a client email or a Slack message. It leads with the funnel - how many
rows in, how many unique, how many qualified - then the qualified list
with the reason for each, then what was excluded and why, then the sync
plan, then the audit state.

### HTML

A single file with no external requests - no CDN, no font download, no
analytics, no tracking. It opens offline, works on a phone, and can be
attached to an email as-is.

<p align="center">
  <img src="docs/dashboard-screenshot.png" alt="The leadpipe HTML dashboard showing the funnel headline, pipeline by stage, lead sources, qualified leads and the CRM sync plan" width="820">
</p>

---

## Try it

```bash
python examples/demo_end_to_end.py
```

Runs the full pipeline against the bundled sample lead list and prints the
report. No network, no API keys, no install.

The sample data is synthetic, but the *shape* of a real lead list is
preserved: the same businesses arrive through different channels, some
records are half-filled, some are stale, and two have opted out and must
never be contacted.

The generator is in the repo, so the sample data is reproducible rather than
a mystery file:

```bash
python examples/generate_sample_data.py
```

A typical run on the bundled data:

```
rows in         : 33
unique leads    : 26
duplicates      : 7 merged
open leads      : 26
average score   : 80.7 / 100
qualified rate  : 50.0%
complete record : 78%
stale           : 4
opted out       : 2

CRM sync plan
  create       18
  skipped      8
    - 8b245568fe82b7e4: missing required field(s): email

Audit log: 53 entries, chain valid
  53 entries verified, chain intact
```

---

## Tests

```bash
pip install -e ".[dev]"
pytest
```

124 tests, no network, no credentials, no fixtures on disk. The suite covers
deduplication (email, phone in two formats, business domain, free-mail
non-matches, merge semantics), scoring (every component, every
disqualifier, the calibration that keeps weak records below the bar),
follow-up sequencing (channel availability, opt-out, custom rules), sync
planning (create vs update, required fields, opt-out), the audit chain
(tampering, broken links, deletion, disk round-trip), the pipeline end to
end, and the report writers including HTML escaping and the
no-external-requests guarantee.

CI runs the tests and the demo on Python 3.9 through 3.13.

---

## Engineering principles

**No mandatory dependencies.** The standard library only. A tool that needs
`pip install` before it can say hello is a tool that fails on the machines
where you need it most.

**Offline by default.** The whole test suite runs with no network and no
credentials. Fast, deterministic, and safe in a locked-down environment.

**Purity where it counts.** Every metric is a pure function over records.
No file reads, no clock, no network inside `scoring.py` or `dedupe.py`.
That keeps the logic testable and lets the same function serve the CLI, the
report writer and the dashboard.

**Fail loudly, fail usefully.** A record with no way to be contacted is
excluded with a reason, not scored as a zero that quietly drags the average
down. A skipped CRM write says which field was missing.

**Review before you write.** The tool produces a plan. A human approves it.
Then it runs. That is the difference between a tool a client trusts and one
they work around.

**Explain the numbers.** A pipeline report is only useful if a human can
read it and know what to do next. Reports are Markdown first, JSON second.

---

## A note on what a score is not

A score is **evidence-weighted, not predictive**. A qualified lead is a lead
worth a conversation, not a lead that will close. Nothing here knows your
market, your pricing or your capacity. It knows how good the evidence in a
record is, and it is honest about the difference.

---

## License

MIT. See [LICENSE](LICENSE).

*Built by [Sajjad Rabby](https://github.com/sajjad-rabby) - AI Operations Architect and full-stack digital marketer.*
