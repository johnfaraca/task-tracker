# Task Tracker

[![Python Unit Tests](https://github.com/johnfaraca/task-tracker/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/johnfaraca/task-tracker/actions/workflows/tests.yml)

A local desktop productivity and quality analytics tool built with Python, Tkinter,
and SQLite. Track time, estimate pay, document issues, maintain records, and analyze
quality scores over custom date ranges.

## Features

- Stopwatch with pause/resume, autosave, manual correction and saved task history.
- Configurable project, category, task type, billable time cap and hourly rate.
- Historical snapshots preserve applicable caps and rates.
- Separate issue notes, local screenshot attachments and confirmed record deletion.
- Manual, offline QA import with deduplication, date-range reports and charts.
- On-demand per-rating bonus estimates, CSV/JSON exports, and local backups.

No browser integration, network requests, browser automation, or external service
is needed while running the app. The project ships with an empty configuration.
No employer names, project identifiers, task records or real QA data are included.
Users enter their own values and keep them in their own local database.

## Application screenshots

All screenshots contain fictional demonstration data.

### Task Tracker
![Task Tracker](screenshots/01-tracker.png)

### Task History
![Task History](screenshots/02-task-history.png)

### Quality Assurance Import
![QA Import](screenshots/03-qa-import.png)

### Quality Assurance Analytics
![QA Charts](screenshots/04-qa-charts.png)

### Performance and Bonus Analytics
![Analytics and Bonus](screenshots/05-analytics-bonus.png)

### Task Configuration
![Settings](screenshots/06-settings.png)

## Quick start

Install Python 3.10 or newer with Tkinter available. Check the installation:

```bash
python3 -m tkinter
```

Run from the source directory:

```bash
python3 app.py
```

On Windows, use `py app.py` if applicable. There are no third-party application
dependencies. The optional macOS build script uses PyInstaller in an isolated
environment and requires internet access at build time.

## Setup and use

1. In **Settings**, type a project, category, and task type identifier. Enter a
   billable cap in H:MM:SS format and hourly rate if known, then save.
   Blank cap/rate means unknown. Add as many defaults as needed.
2. In **Tracker**, select a configured task type, enter a submission identifier
   if needed, and start the timer. Save without clearing the screen; Reset starts
   a new task after confirmation. A running timer continues across app closure.
3. Use **Task history** to search, reopen, export, open associated files or delete
   selected tasks. Deleted history is kept in local recovery storage, not
   permanently erased; no restore interface is currently supplied.
4. Use **QA import** to load supported review data, **QA charts** for performance
   trends, and **Analytics & bonus** to calculate estimates on demand.

## QA format

The importer recognizes structured JSON review records or HTML containing serialized
records with the following fields. This example is entirely synthetic:

```json
[{"id":"demo-001","reviewedAt":"2024-01-21T15:00:00Z","ratingScore":4,"taskId":"example-review"}]
```

It deduplicates by review ID, uses an optional update timestamp for revisions, and
retains only the necessary review fields. HTML is treated as inert text and never
executed. Import compatibility depends on the format of the file. Review dates are
not submission dates. Reports use Eastern time if the timezone database is
available, otherwise the computer's local timezone. Bonus results are per-rating
estimates, not validated payroll amounts.

## Data and privacy

Default location: `~/TaskTrackerData`. This is outside the repository. To keep a
separate demonstration database:

```bash
python3 app.py --data-dir "$HOME/TaskTrackerDemo"
```

The database, notes, exported records, screenshots and backups are personal data.
Never commit those files or raw review exports. Use only synthetic records in
portfolio screenshots. The included ignore rules are an extra safeguard; review
staged files before every push.

When upgrading from a previous version, keep the old data directory. The program
does not seed new defaults or remove existing ones.

## Tests

```bash
python3 -m unittest -v
```

The suite uses synthetic fixtures and temporary databases. It covers empty initial
configuration, existing default preservation, timing, cap calculations, task
history, QA deduplication, charts, exports and recovery. Fifteen model tests pass.
GUI behavior and macOS packaging must still be tested on their target systems.

## Source structure

- `app.py` — Tkinter desktop interface.
- `core.py` — SQLite persistence, timing, import and reporting.
- `test_core.py` — unit tests using synthetic data.
- `TaskTracker.icns` — application icon.
- `build_mac.command` — optional macOS packaging helper.
