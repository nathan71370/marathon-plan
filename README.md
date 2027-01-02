<div align="center">

<img src="frontend/static/icons/icon-192.png" width="96" alt="" />

# Marathon Plan

**Your race plan, on your watch and checked against every run.**

A self-hosted training app for runners with a Garmin watch: it builds the plan for your race, sends the sessions to the watch, and compares each run with what was planned.

[![Docker image](https://github.com/nathan71370/marathon-plan/actions/workflows/docker.yml/badge.svg)](https://github.com/nathan71370/marathon-plan/actions/workflows/docker.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-black)](LICENSE)

<a href="https://buymeacoffee.com/AzRoDoRzA"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="40"></a>

</div>

![The plan: the race, the kilometres run so far and the weeks with their phase and volume](docs/screenshots/plan.png)

## What it does

- **Builds your plan**: a race from 5 km to an ultra, a date, a goal time or "just finish", the days you can run. The app lays out the weeks, the phases and every session, and shows the whole plan before saving anything.
- **Today**: the session of the day with its steps (warm-up, repeats, targets), the week so far and the days left before the race.
- **On your watch**: sessions are sent to Garmin Connect as structured workouts, on their date. Also a calendar feed (ICS) and a FIT file per session.
- **Every run reviewed**: runs are pulled from Garmin every 15 minutes and matched with the plan. Pace against the target, time in heart-rate zones, cardiac drift, cadence, and a verdict from plain rules.
- **Race-day split times**: for the goal of the race, the time at every kilometre or every 5 km, shown full screen or printed as a wristband to cut out. Add a fuelling rhythm ("every 40 min" or "every 7 km") and the points show on the table, the board and the wristband.
- **Estimated race time**: on the plan screen, the time your recent threshold and race-pace sessions point to (pace held against heart rate), next to the goal, and how it moves week after week.
- **Tune-up races**: add a 10 km or a half on a day of the plan. The days around it get lighter (nothing hard before, a short jog the day before, rest or recovery after), and the time you run, typed or read from the matched run, re-anchors the estimated race time.
- **Recalculated by an AI coach**: with your own API key, the coach reads the sessions you really ran and proposes changes to the sessions to come. Nothing changes until you review and apply the proposal, and an applied proposal can be undone.
- **Installable**: a web app you add to the home screen, with a morning notification of the day's session. French and English, light and dark, built with [Inkrr](https://github.com/nathan71370/inkrr).

| | |
| --- | --- |
| ![Today: the session of the day and the week](docs/screenshots/today.png) | ![Creating a plan: the preview of the weeks before saving](docs/screenshots/new-plan.png) |
| ![A week of the plan, in dark mode](docs/screenshots/week-dark.png) | ![The review of a run against its session](docs/screenshots/review.png) |

<p align="center">
<img src="docs/screenshots/phone-today.png" width="260" alt="Today, on a phone" />
<img src="docs/screenshots/phone-new-plan.png" width="260" alt="Creating a plan, on a phone" />
<img src="docs/screenshots/phone-plan-dark.png" width="260" alt="The plan on a phone, in dark mode" />
</p>

## Install

All you need is Docker. The image is prebuilt for `linux/amd64` and `linux/arm64`.

```bash
docker run -d --name marathon -p 8000:8000 -v marathon-data:/data ghcr.io/nathan71370/marathon:latest
```

Then open http://localhost:8000 and create your plan. With Docker Compose, grab [`compose.yaml`](compose.yaml) and [`.env.example`](.env.example) (copy it to `.env`), then run:

```bash
docker compose up -d
```

Behind Traefik, [`compose.traefik.yaml`](compose.traefik.yaml) does the same without publishing a port. To build the image from source instead of pulling it, add [`compose.build.yaml`](compose.build.yaml).

> [!IMPORTANT]
> Marathon Plan is made for one runner. Without `MARATHON_AUTH_TOKEN`, anyone who can reach the address gets in: set it as soon as the app leaves your own machine, and serve it over **https** behind a reverse proxy (the sign-in cookie is only sent over https, `localhost` aside).

All the data lives in the `/data` volume (the database, the Garmin session, the generated secrets): backing it up is enough.

| Variable | Purpose | Default |
| --- | --- | --- |
| `MARATHON_AUTH_TOKEN` | token typed once per device to open the app | empty: no sign-in |
| `MARATHON_ENCRYPTION_KEY` | Fernet key that encrypts the Garmin login and the AI key at rest; never change it | created on first start, kept in `/data` |
| `MARATHON_ICS_TOKEN` | token of the calendar feed address | created on first start, kept in `/data` |
| `MARATHON_VAPID_SUBJECT` | contact given to the push services for notifications (`mailto:` or `https:` address) | `mailto:admin@example.com` |
| `TZ` | the runner's time zone: decides which day a run belongs to | `Europe/Paris` |
| `HOME_URL` | http(s) address of a start page: adds a home button to the header that leads there | empty: no button |
| `MARATHON_PORT` | port published by `compose.yaml` | `8000` |
| `MARATHON_HOST` | host name served by `compose.traefik.yaml` | required there |

## Garmin

Settings → Garmin: sign in with your Garmin Connect account (two-step codes are asked when Garmin wants one). The login is stored encrypted and only used to talk to Garmin Connect, through the community library [`garminconnect`](https://github.com/cyberjunky/python-garminconnect): this is not an official Garmin integration and it can break when Garmin changes its service.

## Creating a plan

A new installation opens on the creation steps; later, Settings → Plan starts a new one (it replaces the current
plan; the runs already imported are kept and matched again). You give the race (5 km to ultra, any date at least
8 weeks away), a goal time or "just finish", your level (VMA, or a recent race result it is estimated from), your
maximum heart rate, what you run per week today, and the days you can run with the day of the long run. The plan
is shown before anything is saved.

The generator is plain arithmetic, no AI: heart-rate zones from the maximum heart rate, paces from the VMA, weeks
from Monday to Sunday ending with the race (30 at most), base → build → peak → taper (three weeks for a marathon,
two for a half, the race week otherwise), a volume that climbs 10 % a week at most with a lighter week every fourth,
a long run that grows towards the distance, one or two hard sessions a week kept away from the long run and from
each other. Every session comes with its steps, ready to be sent to the watch. The code is in
`backend/app/engine/generator.py`.

A plan kept in a spreadsheet of the original layout can still be loaded with
`docker exec marathon python scripts/seed_from_xlsx.py /path/in/container.xlsx` (see the test fixture for the layout).

## Recalculating the plan with AI

Settings → AI: paste the key of your own AI service. An Anthropic key (`sk-ant-…`) uses Claude through the official
SDK (default model `claude-opus-5-5`); any other key is used with an OpenAI-compatible service (address and model
under "advanced"). The key is stored encrypted and never sent back to the browser.

Plan → Recalculate: the coach receives the plan, the last eight weeks session by session (planned and run), older
weeks as totals, and the sessions to come. Only sessions from today on, still planned and without a run, can change;
the race never does. Its answer is checked (valid sessions only) and shown as a proposal: each change with its reason,
to tick or untick before applying. Sessions already sent to Garmin are sent again by the usual sync.

## Matching runs with sessions

- The day of a run is its day in the runner's time zone, not the UTC day.
- Same day: the run is that day's session unless the distance is far off (under 40 % or over 160 % of the plan). A run
  shorter than 80 % of the plan marks the session *partial*.
- Day before or after: only when the distance is within 20 %.
- One run per session: runs and sessions are paired together, best fit first.
- A link made or removed by hand is never changed by the automatic matching. Unlinking gives the session back its
  *planned* status.
- Each pull matches again the runs still without a session, so a session moved later finds its run.
- The pull goes back page by page until it meets a run it already has, skips runs Garmin has not finished
  processing (they are taken on the next pull), and reuses one Garmin session instead of logging in each time.

## Development

- **API**: Python 3.15, FastAPI, SQLite, `garminconnect`, the official `anthropic` SDK (`backend/`).
- **Web app**: SvelteKit (static build) + TypeScript, Inkrr design system (`frontend/`).
- **One Docker image**: the API serves the built web app.

```bash
cd backend && ./dev.sh        # creates .env, runs the tests, starts the API on :8000
cd frontend && ./dev.sh       # installs, checks, starts Vite on :5173 (proxies /api to :8000)
```

Tests: `cd backend && uv run pytest`, `cd frontend && npm run check && npm test`.

## Support

Marathon Plan is free and stays that way. If it is useful to you, you can buy me a coffee.

<a href="https://buymeacoffee.com/AzRoDoRzA"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="48"></a>

## Trademarks

Garmin and Garmin Connect are trademarks of Garmin Ltd. Marathon Plan is not affiliated with or endorsed by Garmin. The race, plan and runs shown in the screenshots are demo data.

## License

[MIT](LICENSE), nathan71370 and Marathon Plan contributors.
