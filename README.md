# Djangora

A self-hosted community forum built with Django. Use it for a new community,
or move an existing Invision Power Board (IPB) 4 forum over with the
included importer.

![Djangora's front page with sample data](docs/images/forum-index.png)

**Documentation:** [feature tour with screenshots](docs/features.md),
[getting started](docs/getting-started.md),
[installing on a server](docs/DEPLOY.md),
[importing from IPB](docs/importing-from-ipb.md) and the
[admin guide](docs/admin-guide.md). Start at [docs/](docs/README.md).

Features include boards and topics with per-group permissions, ranks and
reputation, @mentions, private messages, a realtime chatbox, reactions and
email topic follows. There is also a gallery, downloads, a calendar, editable
pages and sidebar blocks, a message of the day, member-selectable themes,
passkey sign-in, a browser setup wizard and spam sign-up protection. See the
[feature tour](docs/features.md) and [admin guide](docs/admin-guide.md).

**Donations** (one-time and monthly, through PayPal) start in PayPal's
sandbox; test checkout, annual targets and reconciliation there, then switch
to live. See [donation administration](docs/admin-guide.md#donation-administration),
[going live](docs/admin-guide.md#going-live-with-paypal-donations) and
[importing earlier donations](docs/admin-guide.md#importing-earlier-donations).

### Message of the day

A sidebar block that shows one funny quote from the forum each day. It's the
same quote for everyone all day, and a new one at midnight, with nothing to
schedule.

- **Where quotes come from:** the `motd` import step picks the posts with the
  most laugh reactions (reactions marked *Is laugh*, such as Haha). Without
  any, it counts replies like "lol" or "haha" towards the post they answer.
  Moderators can also click **Add to MOTD** on any post.
- **Reviewing them:** admin > *Site pages > Messages of the day*. Edit the
  text, untick *Is active* to skip one, or delete it.
- **Showing it:** add a sidebar block of kind *Message of the day*. Visitors
  only get quotes from posts they're allowed to read.
- **Refresh button:** members of a group with *Can refresh MOTD* ticked (admin
  > *Accounts > Member groups*) see a ↻ button that shows another quote. Tick
  it on the Guests group to offer it to visitors too. Admins always have it.

## Run it locally with podman

1. Copy the example settings and set a secret key:

   ```sh
   cp .env.example .env
   ```

2. Build and start the stack (Django, Postgres and Redis):

   ```sh
   podman compose up --build
   ```

3. In a second terminal, create your admin account:

   ```sh
   podman compose exec web python manage.py createsuperuser
   ```

4. Open http://localhost:8000. The admin is at http://localhost:8000/admin/.

   To look around with sample content instead of an empty forum, run
   `podman compose exec web python manage.py demo_data` and sign in as
   Kestrel, Nightjar or Bluebird with the password `demo`.
   Use this only on an isolated test forum: all sample accounts, including a
   superuser, share that password. See [the sample community](docs/getting-started.md#the-sample-community).

On Windows, run the commands from PowerShell inside the repo folder with
Podman Desktop running. If `podman compose` isn't available, install
`podman-compose` (`pip install podman-compose`) and use `podman-compose`
instead.

## Importing from IPB (optional)

Skip this section if you're starting a new forum.

1. Put your IPB MySQL dump in `ipb-dump/` (as `.sql` or `.sql.gz`) and a copy
   of IPB's `uploads` folder in `ipb-uploads/`. If IPB has the Downloads
   add-on, put a copy of its `downloads` folder (in the forum root) in
   `ipb-downloads/`. These folders are git-ignored.
   Create `ipb-uploads/` even if it's empty, or podman will refuse to start.

2. Start the stack with the `import` profile. MariaDB loads the dump on its
   first start, which can take a few minutes for a large dump:

   ```sh
   podman compose --profile import up --build
   ```

3. In a second terminal, run the import:

   ```sh
   podman compose exec web python manage.py import_ipb --uploads /ipb-uploads --downloads /ipb-downloads --old-url https://your-old-forum.example.com
   ```

   - `--prefix ibf_` if your IPB tables have a prefix (check with `SHOW TABLES`).
   - `--old-url` turns absolute links to the old forum inside posts into links
     on the new site. Give it once for each address the forum has used.
   - `--only posts recount` re-runs selected steps.
   - IPB's add-on apps (Gallery, Pages and Downloads) are optional. The
     Gallery and Downloads can be installed or not, imported or not, and
     have their files copied or left in IPB's folder, from the admin's
     Optional sections page (see docs/DEPLOY.md). They're
     imported if their tables are in the dump; `--addons gallery` imports only
     the Gallery, and `--addons` on its own skips them all. `--addon-files`
     picks whose files the `files` step copies (default: the same add-ons), so
     `--addon-files gallery pages` leaves large Downloads files behind.
   - Downloads files come from `--downloads`, a copy of IPB's `downloads`
     folder (in the forum root) placed in `ipb-downloads/`. Screenshots are
     also looked for in `--uploads`.
   - Only files the site uses are copied from `--uploads` (the `files` step).
     Without `--uploads`, missing images show as placeholders, which is handy
     for testing on your PC without the uploads folder.

   At the end it prints IPB row counts next to imported counts.

What it imports: member groups (names, admin and moderator flags), members
(with passwords, primary and secondary groups, titles, signatures, avatars,
bans and About Me), forums and categories, per-group forum permissions,
topics (pinned, locked, hidden), posts, attachments, private message conversations, IPB
Pages content (the welcome page), Downloads (categories, permissions, files,
screenshots, links, comments), the Gallery (categories, permissions,
albums, images, comments), calendar events, birthdays, emoticons, and
members' topic follows with their email frequency (and whether they wanted
new private messages emailed).
Clubs are not imported.

Notes:

- **Re-running is safe.** Every step updates existing rows by IPB id and adds
  new ones. Members' passwords and admin rights are only set when they're
  first imported, so changes made on the new site aren't overwritten.
- **Your own admin account.** If you created a superuser before importing
  with the same name as your IPB account, the import links the two and keeps
  your local password.
- **Old links keep working.** Forums, topics, posts and PM conversations keep
  their IPB ids, so `/topic/123-title/`, `/forum/5-name/`, `.../page/2/` and
  `?do=findComment&comment=456` links all land on the right content. Old
  attachment links go to `/ipb/attachment/<id>/`.
- IPB admins become Django superusers. Moved-topic placeholder links and
  deleted PM conversations are skipped.
- To reload the dump from scratch, remove the `ipbdata` volume
  (`podman volume rm forums_ipbdata`) and start again.

## Production

See [docs/DEPLOY.md](docs/DEPLOY.md) for the server setup, updates, backups
and, if you're importing, moving over from IPB.

## Run without containers

```sh
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # without it, the forum starts its setup wizard
python manage.py migrate
python manage.py runserver
```

Without `DATABASE_URL` and `REDIS_URL` it uses SQLite and an in-memory chat
layer, which is fine for development.

## Tests

```sh
python manage.py test
```

## Layout

| App | What it holds |
| --- | --- |
| `apps/accounts` | Members, member groups, passkeys, IPB password hashers |
| `apps/forums` | Forums, per-group permissions, topics, posts, attachments |
| `apps/messaging` | Private message conversations |
| `apps/chat` | Realtime chatbox (Django Channels WebSocket at `/ws/chat/`) |
| `apps/donations` | Sandbox PayPal checkout, annual targets and restricted administration |
| `apps/gallery`, `apps/downloads`, `apps/events` | Gallery, file library and calendar |
| `apps/pages` | Site pages, sidebar blocks and site settings |
| `apps/importer` | IPB data and file import |
| `apps/setup` | The first-run setup wizard (`/setup/`), off once setup is done |

The importer tracks IPB identifiers so it can be re-run and old IPB links can
redirect to the new pages.

### Imported passwords

IPB 4 password hashes are imported as `ipb_bcrypt$<hash>`, and old IPB 3
hashes as `ipb_md5$<salt>$<hash>`. Members log in with their existing
passwords, and Django upgrades each hash to its own format on first login.

## Licence

MIT. See [LICENSE](LICENSE). Bundled libraries in `static/vendor/` keep their own licences.

Invision Community and Invision Power Board are trademarks of Invision Power
Services, Inc. This project is not affiliated with or endorsed by them; it
only reads data exported from their software.
