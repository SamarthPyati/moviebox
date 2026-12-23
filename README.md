# Samarth Pyati's MovieBox

Mood-first film and series discovery that learns from your ratings. Single user, runs on your own machine.

A hobby project, made to explore what Claude Opus 5.6 can do by building better personalised movie
recommendations with it.

- **Frontend:** Next.js, TypeScript, Tailwind CSS
- **Backend:** FastAPI, SQLAlchemy, PostgreSQL with pgvector
- **Recommendations:** a local embedding model (`bge-small-en-v1.5`); no AI service or per-request cost
- **Film data:** TMDB, with streaming availability from JustWatch via TMDB

## Setup

Needs Node, Python 3.12, and PostgreSQL with pgvector ([Postgres.app](https://postgresapp.com) includes it).

```bash
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
cd ../frontend
npm install
cp .env.example .env.local
```

## Run

```bash
./start.sh
```

Open http://localhost:3000 (API docs: http://localhost:3000/docs). Ctrl+C stops it. One process serves
both the pages and the API; the pages are rebuilt only when their code has changed. The database keeps
running on port 5433; stop it with `backend/scripts/db.sh stop`.

### Open it from any terminal

```bash
ln -s "$PWD/moviebox" ~/.local/bin/moviebox   # once, from the project folder; any folder on your PATH works
moviebox          # starts MovieBox in the background if needed, and opens it in your browser
moviebox stop
moviebox status
```

It quits by itself, database included, half an hour after the last MovieBox tab is closed. Set
`MOVIEBOX_QUIT_AFTER` to another number of minutes, or 0 to keep it running, and `MOVIEBOX_PORT` if 3000 is taken.
Its log is `~/Library/Logs/MovieBox.log`. If you move the project folder, make the link again.

To change the code, use `./dev.sh` instead. It reloads on every edit, but needs several times the memory.

## Import films

The app starts with 15 built-in films. For the full catalogue, get a free key at
https://www.themoviedb.org/settings/api, set `TMDB_API_KEY` in `backend/.env`, then:

```bash
cd backend && .venv/bin/python -m app.ingest --limit 3000
```

To import series:

```bash
cd backend && .venv/bin/python -m app.ingest --series --limit 2000
```

Films and series are ranked separately with the same logic, but share your ratings: loving a film also
shapes the series you are shown.

To add more films in particular languages, for example Hindi and Kannada:

```bash
cd backend && .venv/bin/python -m app.ingest --languages hi kn --per-language 250
```

`--limit` is the size to reach, so once the catalogue is that big a larger number is needed to add more.

Recent releases are added by themselves: once a week, while the app is running, it looks for the most noticed films
and series of the past year. To do it now:

```bash
cd backend && .venv/bin/python -m app.ingest --new
```

Re-running is safe: imported films are skipped, and your ratings are kept. Restart the app after
changing `.env`.

## Streaming services

Choose the ones you have under "Your streaming services" on the Discover page, then tick "On my services" to see only
what they show at no extra cost. Availability is for the country chosen on any film's page, and is checked again
weekly while the app is running.

## Backups

Your ratings, lists and preferences are saved to `backend/.backups/` whenever the app starts or stops, if anything
changed. The newest 10 are kept. Copy that folder elsewhere to be safe if the disk fails. With the app running:

```bash
cd backend
.venv/bin/python -m app.backup                  # save one now
.venv/bin/python -m app.backup restore          # put back the newest, or name a file
```

Restoring only changes the titles in the backup, and fetches any that are missing from the catalogue.

## IMDb ratings

Ratings come from IMDb's daily file, which allows personal, non-commercial use only. While the app is
running it checks for a new file once a day; the switch and a "Refresh IMDb ratings" button are on the
Discover page. IMDb only sends the file (about 9 MB) if it changed since the last copy, and a failed
refresh keeps the current ratings and is retried after an hour.

## How ranking works

Each film gets a weighted average of the signals available (`backend/app/recommender.py`):

| Signal | Weight | Source |
| --- | --- | --- |
| Your history | up to 0.5, growing with each reaction | likeness to titles you rated 4-5, saved or watched, minus likeness to ones you rated 1-2 or skipped |
| Mood | 0.35 | similarity to a description of the mood, plus matching tags (`taxonomy.py`) |
| Tastes | 0.20 | best match among the tastes you picked |
| Quality | 0.15 | TMDB rating, adjusted for the number of votes |

A chosen mood also acts as a filter: titles that do not fit it lose up to 60% of their score, so your history picks among
fitting titles rather than replacing them.

Likeness between two titles combines what they are about (0.45), whether the same people enjoy them (0.45, from
TMDB's audience recommendations, see `backend/app/graph.py`) and a shared director or lead (0.10). Audiences are
only known within films or within series, so between the two it rests on the other parts.

The list is then chosen one title at a time (`_choose`), marking down:

- near-duplicates, and second entries from one film series;
- later films in a series you have not started, unless they are far better than the first;
- titles that all rest on the same favourite, so that each one you liked gets a fair share.

Genre, industry, lowest IMDb rating, length, "hidden gems", "on my services" and "from my watchlist" are strict filters, applied before the list is chosen.

"Show more" continues from what is listed, and takes into account anything you reacted to since.

New titles arrive with their audience data. To fill it in where it is missing, run
`cd backend && .venv/bin/python -m app.ingest --audience`, then restart the app.

## Design

Each mood sets the page colour and lettering, with a dark and a light version (`frontend/app/globals.css`).
Industries such as Bollywood are matched by original language (`backend/app/taxonomy.py`). Motion is documented in
[TRANSITIONS.md](TRANSITIONS.md).

"Surprise me" draws at random from the best matches for the current mood and your history, with better
matches likelier, plus about one in seven wild cards. With "From my watchlist" ticked, it picks among the titles you saved. Choosing a mood on its own shows the top matches.

## Tests

```bash
backend/scripts/db.sh start
cd backend && .venv/bin/python -m pytest -q tests   # uses a separate moviebox_test database
cd frontend && npm run lint
```

GitHub runs these, and builds the pages, on every push and pull request (`.github/workflows/tests.yml`).

## Before making it public

There is no login, and the local database trusts local connections. Public use needs accounts, rate
limiting, database migrations, a secured database, and a check of TMDB's terms for your use.
