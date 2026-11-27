# Deploying the forum

This guide runs the forum on a Linux server with rootless podman behind
Apache, at `https://example.com/forums/`. Replace `example.com` with your
domain throughout. The forum can also live at the site root: see `URL_PREFIX`
in `.env.prod.example` and the notes at the top of `deploy/apache.conf`.

Moving from Invision Power Board? Set the forum up as below, then follow
[Importing from IPB](#importing-from-ipb). Starting fresh? Skip that section.

## How it fits together

```
Browser ──HTTPS──> Apache (your SSL certificate)
                     ├─ /                → welcome page   ┐
                     ├─ /pages/...       → other pages     │ proxied to the
                     ├─ /forums/...      → the forum       │ web container on
                     ├─ /forums/ws/...   → chatbox         ┘ 127.0.0.1:8000
                     ├─ /forums/media/   → files on disk (data/media)
                     └─ anything else    → the rest of your site, unchanged
```

`compose.prod.yaml` runs, with podman:

| Container | Job |
| --- | --- |
| `web` | Django and the chatbox (Daphne), only reachable from the server itself |
| `db` | PostgreSQL 17 for the forum |
| `redis` | Delivers chatbox messages between connections |
| `ipb-db` | A MariaDB copy of an IPB database, only started for imports |

Apache keeps handling HTTPS and certificates. Any panel that lets you add
Apache directives to a site works too (on Virtualmin: Web Configuration >
Edit Directives).

The examples use a Linux user named `forum` with the code in
`/home/forum/forums`. Use whichever user and folder you like.

## 1. Install podman and get the code (once)

As root, install podman (Debian/Ubuntu: `apt install podman podman-compose uidmap`;
Rocky/Alma: `dnf install podman podman-compose shadow-utils`) and let the
user run it rootless:

```sh
grep forum /etc/subuid /etc/subgid || usermod --add-subuids 100000-165535 --add-subgids 100000-165535 forum
usermod -s /bin/bash forum      # hosting panels often create users with no shell
loginctl enable-linger forum    # containers keep running when logged out
```

Sign in as `forum` with a real login session. `su - forum` doesn't create
one, and podman then fails with `XDG_RUNTIME_DIR` or "user bus" errors. Use
`machinectl shell forum@` from root, or `ssh forum@localhost`.

```sh
podman info --format '{{.Host.Security.Rootless}}'   # should print: true
```

Then get the code and fill in the settings:

```sh
git clone <this repository's URL> ~/forums
cd ~/forums
cp .env.prod.example .env
nano .env      # SECRET_KEY, POSTGRES_PASSWORD, your domain and the email settings
mkdir -p data/media backups
```

If the repository is private, add a read-only deploy key first:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/forums_deploy -N "" -C "forums server"
cat ~/.ssh/forums_deploy.pub   # paste into the repo's Settings > Deploy keys
printf 'Host github.com\n  IdentityFile ~/.ssh/forums_deploy\n' >> ~/.ssh/config
chmod 600 ~/.ssh/config
```

So the containers come back after a reboot:

```sh
systemctl --user enable --now podman-restart.service
```

**Email:** password resets need an SMTP mailbox such as `noreply@example.com`.
Put its login in `EMAIL_URL` in `.env`.

## 2. Start the forum

```sh
cd ~/forums
podman compose -f compose.prod.yaml up -d --build
curl http://127.0.0.1:8000/healthz      # should print: ok
podman compose -f compose.prod.yaml exec web python manage.py createsuperuser
```

If you will import from IPB, give the superuser **the same name as your IPB
account**. The import links the two and keeps the password you set here.

## 3. Put it on the web

Add the directives from `deploy/apache.conf` to your site's HTTPS virtual
host, changing `/home/forum/forums` to your folder, and reload Apache. Then
open `https://example.com/forums/` and sign in.

In the admin (`/forums/admin/`):

- **Site pages > Pages:** create a welcome page and tick **Is home** to show it at the
  site root.
- **Site pages > Banners:** upload a banner for the top of every page.
- **Site pages > Sidebar blocks:** boxes for the front page's right-hand column,
  such as birthdays, upcoming events or your own HTML.
- **Accounts > Member groups** and each forum's permissions: who can see and
  post where.

## 4. Backups

Run `./scripts/backup.sh` once, then test a restore with
`./scripts/restore.sh backups/db_<date>.dump backups/media_<date>.tar.gz`.
Add the nightly job with `crontab -e`:

```
30 3 * * * cd /home/forum/forums && ./scripts/backup.sh >> backups/backup.log 2>&1
```

Also copy `backups/` off the server regularly.

## Updating the forum later

Run the update script as the forum's user:

```sh
cd ~/forums
./scripts/update.sh
```

It pulls the latest code, builds the new version while the old one keeps
running, restarts the forum (about a minute of downtime), and waits until the
forum answers again. Migrations and static files run automatically when `web`
starts. If anything fails it stops with a message saying what to do, and code
edited on the server is never overwritten.

The same steps by hand:

```sh
cd ~/forums
git pull
podman compose -f compose.prod.yaml build web
podman compose -f compose.prod.yaml --profile import down
podman compose -f compose.prod.yaml up -d
```

Once everything works over HTTPS, set `SECURE_HSTS_SECONDS=31536000` in
`.env` and run `podman compose -f compose.prod.yaml up -d`.

## Importing from IPB

The importer reads a MySQL dump of an Invision Power Board 4 site and its
`uploads` folder. These steps assume IPB runs on the same server, with its
files in `~/public_html/forums`. Adjust the paths if yours differ.

### Rehearse on a test address first

Keep IPB live while you test. Point a sub-domain such as `new.example.com` at
the server with its own SSL certificate, add the directives from
`deploy/apache.conf` to it, and add it to `ALLOWED_HOSTS` and
`CSRF_TRUSTED_ORIGINS` in `.env`. Then run
`podman compose -f compose.prod.yaml up -d`.

1. **Settings.** In `.env`, set `IPB_PREFIX` to IPB's table prefix and
   `OLD_URLS` to the addresses the old forum used, so links inside posts point
   at the new forum. Both are in `~/public_html/forums/conf_global.php`
   (`sql_tbl_prefix` and `board_url`):

   ```
   IPB_PREFIX=ipb_
   OLD_URLS="https://example.com/forums http://example.com/forums"
   ```

2. **Copy the IPB data.** IPB's database login is in `conf_global.php`
   (`sql_user`, `sql_pass`, `sql_database`).

   ```sh
   cd ~/forums
   mkdir -p ipb-dump
   rm -f ipb-dump/*
   mysqldump --single-transaction --no-tablespaces --quick --max-allowed-packet=512M \
       --default-character-set=utf8mb4 -u SQL_USER -p SQL_DATABASE > ipb-dump/ipb.sql
   tail -1 ipb-dump/ipb.sql      # must say "-- Dump completed on ..."
   # podman creates ipb-uploads as an empty folder on first start; replace it with a link
   [ -L ipb-uploads ] || rm -rf ipb-uploads
   ln -sfn ~/public_html/forums/uploads ipb-uploads
   ls ipb-uploads/ | head -3     # should show monthly_... folders
   ```

3. **Load it and import.**

   ```sh
   podman compose -f compose.prod.yaml --profile import down
   podman volume rm forums_ipbdata 2>/dev/null
   ./scripts/import.sh
   ./scripts/import.sh files
   ```

   `import.sh` starts the import database, waits until the dump has loaded
   (several minutes for a large one), imports, and stops the database again.
   The `files` step copies **only** the files the forum and gallery use:
   attachments, avatars, gallery images, and images and emoticons embedded in
   posts. IPB Downloads stay behind. Re-runs skip files already copied. It
   lists any files IPB itself is missing; those show as placeholder images.

4. **Check it** at `https://new.example.com/forums/`: the counts printed by
   the import, a few old topics, images and attachments in posts, a PM
   conversation, the gallery (old `/gallery/image/...` links too), an old
   topic link such as `/forums/topic/123-some-title/`, and the chatbox. Ask
   two or three members to sign in with their old passwords.

5. **Welcome page.** The import copies IPB's Pages content where it can.
   Open the admin > Site pages > Pages, check the welcome page, tick **Is home**, and edit
   as needed.

6. Note how long steps 2 and 3 took. That's roughly the cutover downtime.

### Cutover day

Post an announcement on IPB a few days ahead with the date and time.

1. In the IPB AdminCP, turn on **offline mode** so nothing new is posted.
2. Repeat steps 2 and 3 of the rehearsal. The import updates everything from
   the rehearsal and adds what's new since. Files already copied are skipped,
   so only uploads added since the rehearsal are copied.
3. Add the directives from `deploy/apache.conf` to the main site, so
   `/forums/` now goes to the new forum, and reload Apache. IPB's files stay
   on disk but are no longer reachable.
4. Check `https://example.com/` (welcome page), `/forums/`, sign-in,
   posting, the chatbox and a PM.
5. Take a manual backup: `./scripts/backup.sh`.
6. Stop the import database: `podman compose -f compose.prod.yaml --profile import down`.

**Rolling back** on the day is quick: remove the directives, reload Apache,
and turn off IPB's offline mode.

**Afterwards:** keep a final IPB database dump and a copy of IPB's folder
somewhere safe, and remove the test sub-domain.

### What the import covers

Member groups, members (with passwords, groups, titles, signatures,
avatars, bans and birthdays), forums and permissions, topics, posts,
attachments, private messages, Pages content, the Gallery, calendar events
and emoticons. Downloads and Clubs are not imported. Old IPB links redirect
to the new pages. See the README for details.

### Re-running import steps

```sh
cd ~/forums
./scripts/import.sh                  # every step except copying files
./scripts/import.sh members events   # only some steps
./scripts/import.sh files            # copy the files the site uses
```

It uses the dump already loaded into the import database. To load a fresh
dump, repeat step 2 of the rehearsal first.

### Emoticons

The chatbox's smiley picker uses IPB's emoticons, imported by the `emoticons`
step. You can add or reorder them in the admin under **Chat > Emoticons**. If
the forum was imported before this step existed, run it on its own and copy
the images:

```sh
./scripts/import.sh emoticons
cp -rn ~/public_html/forums/uploads/emoticons ~/forums/data/media/ipb/
```

### Archiving IPB's uploads folder

The import copies only the files the site uses. To list both sets, one path
per line relative to the uploads folder:

```sh
cd ~/forums
podman compose -f compose.prod.yaml exec -T web python manage.py ipb_file_lists --uploads /ipb-uploads --used > ~/ipb-used.txt
podman compose -f compose.prod.yaml exec -T web python manage.py ipb_file_lists --uploads /ipb-uploads --unused > ~/ipb-unused.txt
wc -l ~/ipb-used.txt ~/ipb-unused.txt
```

Then archive the unused files, for example:

```sh
cd ~/public_html/forums/uploads/
tar -czf ~/ipb-uploads-unused.tar.gz -T ~/ipb-unused.txt
```

### Swapping IPB's smileys for Noto Emoji

IPB's stock emoticons are Invision's artwork, licensed only while the IPB
licence runs. The forum includes Google's free Noto Emoji (Apache 2.0) to
replace them. First see what would change:

```sh
podman compose -f compose.prod.yaml exec web python manage.py swap_emoticons
```

It lists the emoticons it will swap (by their code, such as `:)` or `:lol:`)
and any it has no match for. Then make the change:

```sh
podman compose -f compose.prod.yaml exec web python manage.py swap_emoticons --apply
```

The chatbox picker and smileys inside old posts both show the new pictures.
The old files are kept in `data/media/emoticons-replaced/`. For the ones with
no match, open the admin under **Chat > Emoticons**: keep the ones your
members made, and delete or upload a new picture for any that came with IPB.
After a swap, `scripts/import.sh` swaps again whenever it re-imports.

`--add-missing` also adds the standard set (`:)`, `:(`, `:D`, `;)` and so on)
for codes the forum doesn't have, which gives a new forum a ready-made picker.

## Reactions

Members react to posts (Like, Haha, Thanks, Confused, Sad), one reaction per
post, and click it again to take it back. Hovering a count shows who gave it.
The kinds are set in the admin under **Forums > Reactions**: rename them,
reorder them, switch them off, or pick another Noto Emoji picture by its code
point (the files are in `apps/chat/emoticons/noto/`).

The `reactions` import step brings over IPB's reactions on posts. Each IPB
reaction kind joins the forum's kind of the same name, or gets a new one with
the closest Noto Emoji (IPB's own pictures aren't copied). Old "+1" reputation
from before IPB 4.2 becomes Like. Run it on its own with
`./scripts/import.sh reactions`; re-running only adds what's new.

## Message of the day

A sidebar block that shows one funny quote from the forum each day: the same
quote for everyone all day, a new one at midnight. Nothing needs scheduling.

1. **Fill it.** The `motd` import step (part of `./scripts/import.sh`, or run
   `./scripts/import.sh motd` on its own) picks the posts members laughed at
   most, counting reactions marked *Is laugh* (see Reactions below). If there
   are none, it counts replies such as "lol" or "haha" instead. Re-running
   keeps your edits, only adds new quotes, and picks up new reactions too.
2. **Review it** in the admin under **Site pages > Messages of the day**: trim
   the text, untick *Is active* to skip one, or delete it. Moderators can also
   use **Add to MOTD** on any post.
3. **Show it:** add a sidebar block (**Site pages > Sidebar blocks**) of kind
   *Message of the day*.

Each visitor only gets quotes from posts they're allowed to read, and the
block is hidden when there's none for them.

To let a group show another quote with the block's ↻ button, tick *Can
refresh MOTD* on the group (**Accounts > Member groups**). Admins always see it.

## Changing the banner

The picture across the top of every page is set in the admin under
**Pages > Banners**. Add a banner, upload the image, and tick *Is active*.
Only one banner shows at a time, so activating a new one switches the old one
off. With no active banner, the header shows `SITE_LOGO` or the site name.

## Notes

- Files in `data/media` are served by Apache without a permission check.
  Imported attachment links in posts go through
  `/forums/ipb/attachment/<id>/`, which does check.
- If Apache can't read `data/media` (403 errors on images), check that the
  Apache user can enter the home folder and `~/forums/data`.
- `data/media` can be a link to another disk (`ln -s /srv/forum-media data/media`).
  Use the real path in the Apache `Alias` and `<Directory>` lines.
- `python manage.py check --deploy` warns about `SECURE_SSL_REDIRECT` and HSTS
  preload. Apache already redirects HTTP to HTTPS, and preload is optional.
