# Phase 0: run the Ontario 511 collector

The collector asks Ontario 511 for Highway 401 information on a fixed schedule, saves each answer,
and rebuilds a SQLite database every 30 minutes. It only reads public data.

## 1. Where your key goes

Your key goes in **one place only**: a file named `.env` in the main project folder, beside `README.md`.

1. Open the project folder in File Explorer. Turn on View > Show > File name extensions, so you can see `.txt` endings.
2. Copy `.env.example` and rename the copy to `.env`. Windows may warn about the name change: click Yes.
3. Open `.env` in Notepad. Change the line to this, with your real key in place of the example text:

   `ONTARIO_511_API_KEY=paste-your-key-here`

   No quotes and no spaces. Save it. If Notepad saved it as `.env.txt`, rename it to `.env`. The program checks for this.

`.env` is listed in `.gitignore`, so Git will not upload it. Never paste the key in a chat, an email, a screenshot,
the report, or a code file. If it is ever exposed, ask 511 for a new one.

## 2. Install (once)

Open PowerShell in the project folder: in File Explorer, type `powershell` in the address bar and press Enter.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest
```

All tests should pass. One is skipped if LibreOffice is not installed, which is fine.

## 3. First live test

```powershell
.\.venv\Scripts\python.exe -m src.ingestion.collector check
```

This calls each endpoint once and saves nothing except a report, `outputs\api_check.txt`. The report holds counts and
field names only, never the key or any record values, so it is safe to send to me. It is the project's first real test of the API.

| You see | It means | Do this |
|---|---|---|
| Every line says OK | The key and endpoints work | Go to step 4 |
| `HTTP 401` or `HTTP 403 (check your API key)` | The key was refused | Check `.env` for spaces, quotes or a missing character |
| `ONTARIO_511_API_KEY is not set` | The program cannot find `.env` | Check its name and that it sits beside `README.md` |
| `ConnectionError` or `Timeout` | No connection to 511 | Check your internet, then try again |
| `documented but not returned` | A field is missing today | Normal for optional fields. Send me the report |
| `returned but not documented` | 511 added a field | Send me the report |

Then check that the key is not in any project file:

```powershell
.\.venv\Scripts\python.exe -m src.ingestion.collector secrets
```

## 4. Start

Double-click `start_collector.bat` and leave the window open. You should see a line for each endpoint within a
minute, such as `events  saved  1200 received,  45 kept`. The numbers will differ. These are real counts.

- **received** is everything 511 sent for Ontario. **kept** is the Highway 401 part, which is what is saved.
- Events are checked every 5 minutes, construction every hour, road conditions and alerts every 30 minutes, and cameras daily.
- If the program crashes, the window restarts it after 60 seconds.
- A second copy refuses to start, so double-clicking twice is harmless.

**To start it automatically when you log in (optional):** press Windows+R, type `shell:startup`, press Enter, and put a
shortcut to `start_collector.bat` in the folder that opens.

## 5. Stop

Click in the collector window, press **Ctrl+C**, and answer **Y** if asked. Closing the window also stops it.
Nothing is lost: every saved poll is already on disk, and the next start carries on.

## 6. Check it is working (once a day)

Open a second PowerShell window in the project folder while the collector keeps running:

```powershell
.\.venv\Scripts\python.exe -m src.ingestion.collector status
```

| Line | Healthy |
|---|---|
| `events: N good polls out of M` | N close to M. About 288 a day |
| `gaps:` | 0, or short gaps you can explain, such as a restart |
| `Failed polls among the last 288` | 0 or a few. Many in a row means a key or network problem |
| `Database ... placed in the corridor` | Grows over the days |

**A spot check by hand.** Open https://511on.ca, find a current Highway 401 event between Highway 400 and Highway 404,
and note its description. Open `database\highway401.db` in DB Browser for SQLite, go to Browse Data, choose `corridor_events`,
and find the same event. Close DB Browser afterwards, because an open database stops the 30-minute update.
The collector keeps running if that happens and logs `Database update skipped`.

Where to look if something seems wrong:

- `collector.log`: every poll and error, with times. The key is never written to it.
- `data\raw\poll_log.csv`: one line per poll. **Do not open it in Excel while the collector runs**, because Excel locks it.
  Copy it first and open the copy.

## 7. What is stored, and why

| Data | Kept | Basis |
|---|---|---|
| Events: closures, incidents, roadwork | Every change, Highway 401 only | 511 confirmed by email that storing closure information is permitted. Incidents and roadwork rely on the Open Government Licence |
| Construction projects | Every change, Highway 401 only | Same |
| Road conditions, cameras | Latest copy only, Highway 401 only | Not needed as history. No storage permission asked |
| Alerts | Latest copy only | Same |
| Poll log | Every poll | Project record, not 511 data |

To change what is kept, edit `retention` and `roadway` in `config\settings.toml`, then restart the collector.

## 8. How the database follows each event

| Column | Meaning |
|---|---|
| `reported_utc`, `start_utc` | When 511 says the event was reported and started |
| `first_seen_utc` | The first poll that showed it |
| `last_seen_utc` | The last poll that showed it |
| `first_missing_utc` | The first poll it was missing from. The event ended between this and last seen |
| `event_status` | `active`, or `ended` after it is missing from two good polls in a row |

`event_snapshots` records every step: `new`, `changed` (with the fields that changed), `ended` and `reopened`.
Failed polls never end an event, because a 511 outage is not a cleared road. All times are UTC. Toronto is 5 hours behind in winter.

Events are placed in a corridor section using the interchange names in their description. An event that names no
interchange is kept with no section. Map coordinates (the Routes and Base points files) would let those be placed too.

## 9. Limits

- An event that starts and ends between two 5-minute polls is never seen.
- Historical records from before the collector started are not available from 511. 511 says they can be requested
  through a Freedom of Information request. That is optional and unlikely to arrive before your application.
- Data collected over a few weeks of winter shows a few weeks of winter, not a yearly pattern.
