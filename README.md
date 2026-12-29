# Nocturne

[![CI](https://github.com/mjbeefrags-web/SocialMediaClone--Fullstack/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mjbeefrags-web/SocialMediaClone--Fullstack/actions/workflows/ci.yml)

Nocturne is a social app for photos, short videos, stories and conversations. The FastAPI backend serves the API, live updates and the built web app from one address.

## Screenshots

| Sign in | Home |
| --- | --- |
| ![Sign-in page](docs/screenshots/sign-in.png) | ![Home feed](docs/screenshots/community-feed.png) |

| Messages | Flickers |
| --- | --- |
| ![Messages](docs/screenshots/messages.png) | ![Short videos](docs/screenshots/flickers.png) |

| Story | Profile in dark mode |
| --- | --- |
| ![Story viewer](docs/screenshots/story.png) | ![Profile in dark mode](docs/screenshots/dark-mode.png) |

The screenshots show the sample data: 7 people, 12 posts and 12 Flickers with sound. All of its pictures, videos and sounds were generated for this project.

## What you can do

- **Post** up to 10 photos or videos, with shapes, looks, tags, mentions, a location and descriptions for people who can't see them. Posts with only words work too.
- **Stories** last 24 hours. See who viewed them, reply to them, and keep the best as highlights.
- **Flickers** are short upright videos in a swipeable feed.
- **Message** one person or a group: photos, videos, shared posts, replies, reactions, unsend, typing and seen, all live.
- **Follow** people, or make your account private and choose who gets in.
- **Like, comment, reply, save, share**, and get notified as it happens.
- **Discover** people, tags and posts with Explore and search.
- **Stay in control**: hide like counts, turn comments off, archive posts, block, report, change your password or delete your account.

## Set it up

You need Python 3.13 or newer, Node 22.22 or newer, and PostgreSQL. Run these from the repository root.

1. Install everything and build the web app:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   npm --prefix frontend ci
   npm --prefix frontend run build
   ```

2. Copy `.env.example` to `.env`. Fill in your database details and a `SECRET_KEY` (the file says how to make one). Create the database it names if it doesn't exist.

3. Create or update the tables. Data from earlier versions of this app is kept. Back up first if you care about it.

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade head
   ```

4. Optional: add sample accounts, posts, stories and chats. Don't do this on a site other people can reach, because the sample accounts share a known password.

   ```powershell
   .\.venv\Scripts\python.exe -m app.seed
   ```

5. Start it and open **http://127.0.0.1:8000**. API docs are at **/docs**.

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   ```

### Working on the web app

Keep the server running and start `npm --prefix frontend run dev` in a second terminal. Open **http://localhost:5173** and changes appear as you save.

### Tests

Tests use a separate database named after yours with `_test` on the end. Create it first, then run:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

### Docker

The image builds the web app and updates the tables when it starts. Give it your `.env` and somewhere to keep uploads. `DATABASE_HOSTNAME` must be reachable from inside the container.

```powershell
docker build -t nocturne .
docker run --env-file .env -p 8000:8000 -v nocturne-media:/usr/src/app/media nocturne
```

## Hosting and automatic deploys

Every push runs [the checks](.github/workflows/ci.yml): the API tests against PostgreSQL, the web app build, and a start-up test of the Docker image. When they pass on `main`, the commit moves on to the `deploy` branch, which the host watches, so the site only ever gets code that passed. Back4app runs the Docker image, and Neon holds the database and uploads. Both have free plans that don't ask for a card.

To set it up:

1. Create a [Neon](https://neon.com) project in AWS Europe (Frankfurt). Its **Connect** dialog has the database address, and the **Storage** tab there has the upload settings.
2. On [Back4app Containers](https://containers.back4app.com), create an app from this repository with the branch `deploy` and automatic deployments on.
3. Add these environment variables: `DATABASE_URL`, `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_REGION` from Neon, `MEDIA_BUCKET=nocturne-uploads`, `MAX_IMAGE_MEGAPIXELS=12`, and a `SECRET_KEY` of at least 32 random characters.

The tables and the upload bucket are created on the first start. The free plan has 256 MB of memory, which the checks test with large photos.

Any host that runs Docker images works too. See [.env.example](.env.example) for the settings.

## Good to know

- Run one server process. Live updates are passed along in memory, so a second process wouldn't hear about them.
- Uploads are stored on disk in `MEDIA_DIR`, or in S3-compatible storage if you set `MEDIA_BUCKET`. Their addresses can't be guessed, but anyone given a file's address can open it, even if the account is private.
- Videos are stored as uploaded (MP4, WebM or MOV, up to 100 MB). Some MOV files won't play in every browser. HEIC photos aren't supported.
- Reports are saved in the `reports` table. There is no moderation screen yet.
- There is no password reset by email.

## Project structure

```text
app/
  main.py        App, uploads and web app hosting
  models.py      Tables
  access.py      Who can see what
  realtime.py    Live updates
  storage.py     Photo and video checks and saving
  seed.py        Sample data
  routers/       API endpoints by area
alembic/         Table changes over time
frontend/src/
  pages/         Screens
  components/    Shared pieces
  lib/           API client, live updates, photo editing
  styles/        Light and dark themes
tests/           API tests
```

## Tech

FastAPI, PostgreSQL, SQLAlchemy, Alembic, Pydantic, Pillow, WebSockets, React, TypeScript, Vite and TanStack Query.
