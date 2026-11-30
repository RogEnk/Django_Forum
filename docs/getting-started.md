# Getting started

Try Djangora on your own computer in a few minutes. For a real site, follow
[Installing on a server](DEPLOY.md) instead.

## With podman (the full stack)

This runs Django, PostgreSQL and Redis in containers, the same way the
server does.

1. Copy the example settings:

   ```sh
   cp .env.example .env
   ```

2. Build and start everything:

   ```sh
   podman compose up --build
   ```

3. In a second terminal, either fill the forum with the sample community
   from the screenshots:

   ```sh
   podman compose exec web python manage.py demo_data
   ```

   and sign in as **Kestrel** (admin), **Nightjar** (moderator) or
   **Bluebird** (member), all with the password `demo`; or start empty and
   create your own admin account:

   ```sh
   podman compose exec web python manage.py createsuperuser
   ```

4. Open http://localhost:8000. The admin is at http://localhost:8000/admin/.

On Windows, run the commands from PowerShell inside the repository folder
with Podman Desktop running. If `podman compose` isn't available, install
`podman-compose` (`pip install podman-compose`) and use `podman-compose`
instead.

## Without containers

For quick development, Djangora also runs on SQLite with an in-memory chat
layer:

```sh
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # without it, the forum starts its setup wizard
python manage.py migrate
python manage.py demo_data    # optional sample content
python manage.py runserver
```

The chatbox and pop-ups work, but only within this one process.

## The sample community

`demo_data` creates *Skyline Flyers*, an invented flight-sim club with:

- four member groups (Guests, Members, Moderators, Administrators) and eight
  members with avatars, titles and signatures;
- three categories of forums, one of them visible only to staff, with topics,
  replies and reactions, a topic with a poll, a quoted reply and an @mention;
- two open reports (a post and a chat line) in the moderators' queue;
- private conversations, chatbox messages and a few topic follows;
- a welcome page, a banner, sidebar blocks and message-of-the-day quotes;
- calendar events and birthdays (two of them today);
- gallery categories with an album, images and comments;
- generated aviation illustrations linked from a sample topic, and a few
  NASAaero YouTube links in posts and chat (their availability may change);
- downloads with screenshots, one file waiting for approval;
- the Noto Emoji smileys for the chatbox.

It refuses to run on a forum that already has content by default. Every sample
member shares one password (`--password` changes it), including a superuser.
Use it only on an isolated test copy, never on a public or production site.
Do not use `--force` on a forum with real data. YouTube thumbnails and videos
load from YouTube and its availability and content are outside the forum's
control; no video is downloaded by the demo command.

## Retaking the screenshots

The pictures in these docs come from `docs/images/capture.js`, a Playwright
script that signs in as the sample members and visits each page. With the
sample forum running on port 8000:

```sh
npm install -g playwright && npx playwright install chromium
NODE_PATH=$(npm root -g) node docs/images/capture.js docs/images
```

Pass a second argument such as `themes` or `admin,phone` to retake only some
of them (the groups are `core`, `themes`, `toast`, `member`, `mod`, `admin`,
`donations` and `phone`). Run it on a freshly loaded sample forum, since it
reacts to a post to show the pop-up.

The donation screenshots need made-up sandbox settings first, and use a
virtual passkey. Run this only on the sample forum, after the other groups so
the "Sandbox donations" link stays out of them:

```sh
python manage.py shell < docs/images/donation_preview.py
PYTHON=python NODE_PATH=$(npm root -g) node docs/images/capture.js docs/images donations
```

`ranks-reputation.png` and `reputation-crown.png` were put together by hand
from the sample members with higher post counts and reputation, and
`setup-code.png` comes from a forum started without a `.env`.

## Running the tests

```sh
python manage.py test
```
