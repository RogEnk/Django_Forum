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
                     ├─ /forums/ws/...   → chatbox         ┘ 127.0.0.1:WEB_PORT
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

Choose an existing, non-root Linux account to run the forum; it does not have
to be named `forum`. The examples use `~/forums` for the checkout, where `~`
means that account's actual home directory. If you choose another folder,
adjust the commands and paths. Other examples using `/home/USER` also need
the account's actual home path, which may be elsewhere. This Linux account is
separate from the forum's web admin account.

## 1. Install podman and get the code (once)

As root, install podman and Python 3 (Debian/Ubuntu:
`apt install podman podman-compose uidmap python3`; Rocky/Alma:
`dnf install podman podman-compose shadow-utils python3`). Enter the
actual Linux username that will run the forum:

```sh
printf 'Linux username for the forum: '
read -r FORUM_USER
id "$FORUM_USER"
getent passwd "$FORUM_USER"
```

If `id` fails, stop and choose an existing account. Check its home directory
in the `getent` output, and check its subordinate UID and GID allocations:

```sh
awk -F: -v user="$FORUM_USER" '$1 == user {print FILENAME ":" $0}' /etc/subuid /etc/subgid
```

If either allocation is missing, configure non-overlapping subordinate ranges
for this account using your distribution's rootless podman instructions; do
not reuse a range already assigned to another user. If needed, give the
account a login shell, then enable lingering:

```sh
usermod -s /bin/bash "$FORUM_USER"   # only if this account needs a login shell
loginctl enable-linger "$FORUM_USER" # containers keep running when logged out
```

Sign in as the chosen user with a real login session. `su - USERNAME` doesn't
create one, and podman then fails with `XDG_RUNTIME_DIR` or "user bus" errors.
From the same root shell, use `machinectl shell "$FORUM_USER@"` or
`ssh "$FORUM_USER@localhost"`. The remaining `~` paths assume this user's
login session.

```sh
podman info --format '{{.Host.Security.Rootless}}'   # should print: true
```

Then get the code and fill in the settings:

```sh
git clone <this repository's URL> ~/forums
cd ~/forums
cp .env.prod.example .env
nano .env      # SECRET_KEY, POSTGRES_PASSWORD, your domain and the email settings
mkdir -p data/media data/config backups
```

Rather not edit `.env` by hand? Use the [setup wizard](#setting-up-in-the-browser)
instead: it only needs the database password in `.env`.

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

**Email:** sign-up confirmations and password resets need an SMTP mailbox
such as `noreply@example.com`. Put its login in `EMAIL_URL` in `.env`. The
host must be a name that exists in DNS and matches the mail server's
certificate. If the mail server runs on this same machine (Virtualmin does),
use the name on its certificate (check with
`openssl s_client -starttls smtp -connect 127.0.0.1:587 </dev/null | openssl x509 -noout -subject -ext subjectAltName`)
and also set `MAIL_HOST` to that name: rootless podman gives containers the
server's own IP, so without it the connection is refused. Once the forum is
running, test it:

```sh
podman compose -f compose.prod.yaml exec web python manage.py sendtestemail you@example.com
```

**After changing `.env`**, run `./scripts/update.sh`. `podman compose up -d`
alone may keep the running containers with the old settings.

## 2. Start the forum

For a new installation, select a loopback port before starting the stack. The
selector requires Python 3 on the server. It starts at 8000, skips ports
already in use and saves the choice as `WEB_PORT` in `.env`. If `WEB_PORT`
is already set there, it keeps that value instead of changing an existing
deployment. Unset any shell `WEB_PORT` override before selecting.

```sh
cd ~/forums
python3 scripts/web_port.py select
podman compose -f compose.prod.yaml up -d --build
curl "http://127.0.0.1:$(python3 scripts/web_port.py show)/healthz"  # should print: ok
podman compose -f compose.prod.yaml exec web python manage.py createsuperuser
```

The availability check cannot reserve the port until Podman starts. If
another process takes it first, check listening ports with `ss -ltn`, set an
available `WEB_PORT` in `.env`, update Apache to match and retry. The selector
does not replace an existing value; never change an existing deployment's port
automatically because Apache must continue to point at the same port.

If you will import from IPB, give the superuser **the same name as your IPB
account**. The import links the two and keeps the password you set here.

### Setting up in the browser

Instead of filling in `.env`, you can let the forum ask for its settings in
the browser, much like a WordPress installer. Put only a database password in
`.env`, start the forum, and do steps 3 and the rest from the wizard:

```sh
cd ~/forums
echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)" > .env
mkdir -p data/media data/config backups
python3 scripts/web_port.py select
podman compose -f compose.prod.yaml up -d --build
```

Add the Apache directives (step 3 below) and open `https://example.com/forums/`.
With no `SECRET_KEY` anywhere, the forum starts in **setup mode** and every
page leads to the wizard:

![The setup wizard asking for the setup code](images/setup-code.png)

1. **Setup code.** The forum writes a random code to `data/config/setup.key`
   (and to its log: `podman compose -f compose.prod.yaml logs web`). Open the
   file with SFTP or your control panel's file manager and enter the code. You
   can also upload your own `setup.key` holding a code of 12 or more
   characters. Ten wrong codes lock the wizard for 15 minutes.
2. **Server settings.** The site address, the forum's path, the database,
   Redis and the mail server. Anything the server already sets (in `.env` or
   `compose.prod.yaml`, such as the database and Redis containers) is shown as
   fixed and only tested. Each connection is tested before anything is saved;
   then the wizard writes `data/config/settings.env` with a new `SECRET_KEY`
   and the forum restarts by itself.
3. **Admin account.** The forum's name, time zone and sender address, and the
   first admin account. Use your IPB name if you'll import.
4. **Passkey.** Optionally add a passkey to the admin account straight away.

When the admin account is created the wizard **switches itself off for
good**: it writes `SETUP_COMPLETE=True` to the settings file and deletes
`setup.key`, and `/setup/` then answers "not found". From then on, server
settings change only in the files and everything else in the admin.

Notes:

- Values in `.env` always win over `data/config/settings.env`. The wizard
  never touches `.env`.
- If the mail server runs on this same machine, add `MAIL_HOST` to `.env` (see
  **Email** above) and run `./scripts/update.sh`; the wizard can't change it
  from inside the container. You can skip mail in the wizard and set
  `EMAIL_URL` later.
- If the restart doesn't happen by itself, run
  `podman compose -f compose.prod.yaml up -d` and reload the page.
- Without containers (a hosting panel's Python app, say), the wizard writes
  `.env` next to `manage.py`, or the file named by `ENV_FILE`. The folder must
  be writable by the forum; if it isn't, the wizard shows the file's text for
  you to save yourself.
- The wizard never runs on a forum that already has a `SECRET_KEY`, so
  existing sites aren't affected.

## 3. Put it on the web

Add the directives from `deploy/apache.conf` to your site's HTTPS virtual
host, replacing the example `/home/forum/forums` paths in that file with the
actual checkout path. Run `python3 scripts/web_port.py show` in the forum
directory, and replace every `127.0.0.1:8000` proxy target in the directives
with `127.0.0.1:YOUR_SELECTED_PORT`, including the WebSocket, welcome page
and reverse proxy entries. Use the same port for both HTTP and WebSocket
targets. Reload Apache, then open `https://example.com/forums/` and sign in.

In the admin (`/forums/admin/`):

- **Site pages > Pages:** create a welcome page and tick **Is home** to show it at the
  site root.
- **Site pages > Banners:** upload a banner for the top of every page.
- **Site pages > Favicons:** upload the small icon shown in browser tabs.
- **Site pages > Sidebar blocks:** boxes for the front page's right-hand column,
  such as birthdays, upcoming events or your own HTML.
- **Accounts > Member groups** and each forum's permissions: who can see and
  post where.

## 4. Backups

Run `./scripts/backup.sh` once, then test a restore with
`./scripts/restore.sh backups/db_<date>.dump backups/media_<date>.tar.gz`.
As the chosen Linux user, run `pwd` in the checkout to find its absolute
path, then add the nightly job with `crontab -e`. Replace
`/ABSOLUTE/PATH/TO/forums` with that path before saving:

```
30 3 * * * cd /ABSOLUTE/PATH/TO/forums && ./scripts/backup.sh >> backups/backup.log 2>&1
```

Also copy `backups/` off the server regularly.

If donations are configured, their encryption key needs a separate,
secure backup and restore plan; the database backup alone is not enough.
See [Donation administration](admin-guide.md#donation-administration).

Add the hourly job that emails daily and weekly digests of followed topics
and private messages (see "Following topics" below) to the same crontab,
again substituting the actual checkout path. It also tidies away old unread
markers and notifications:

```
7 * * * * cd /ABSOLUTE/PATH/TO/forums && ./scripts/send-digests.sh >> data/digests.log 2>&1
```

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
`.env` and run `./scripts/update.sh`.

## Importing from IPB

The importer reads a MySQL dump of an Invision Power Board 4 site and its
`uploads` folder. These steps assume IPB runs on the same server, with its
files in `~/public_html/forums`. Adjust the paths if yours differ.

### Rehearse on a test address first

Keep IPB live while you test. Point a sub-domain such as `new.example.com` at
the server with its own SSL certificate, add the directives from
`deploy/apache.conf` to it, and add it to `ALLOWED_HOSTS` and
`CSRF_TRUSTED_ORIGINS` in `.env`. Then run `./scripts/update.sh`.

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
   # Only if IPB has the Downloads add-on: its files are in "downloads" in the forum root
   [ -L ipb-downloads ] || rm -rf ipb-downloads
   ln -sfn ~/public_html/forums/downloads ipb-downloads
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
   The `files` step copies **only** the files the site uses: attachments,
   avatars, images and emoticons embedded in posts, and the files of the
   add-ons you import (gallery images, Downloads files and screenshots).
   Downloads can be large; to import them but leave the files behind, see
   "Optional IPB add-ons" below. Re-runs skip files already copied. It lists
   any files IPB itself is missing; those show as placeholder images.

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
avatars, bans and birthdays), forums and permissions, topics, posts, polls,
attachments, private messages, calendar events, emoticons, reactions,
members' topic follows (with their email frequency) and read markers, this
year's donations from IPB's third-party "donate" app (if installed), plus the
optional add-ons: Pages content, the Gallery and Downloads. Clubs are not
imported. Old IPB links redirect to the new pages. See the README for details.

### Re-running import steps

```sh
cd ~/forums
./scripts/import.sh                  # every step except copying files
./scripts/import.sh members events   # only some steps
./scripts/import.sh files            # copy the files the site uses
```

It uses the dump already loaded into the import database. To load a fresh
dump, repeat step 2 of the rehearsal first.

### Optional sections: Gallery and Downloads

The Gallery and Downloads are optional. Set them up in the admin under
**Optional sections > Optional sections**, each on its own:

- **Installed**: whether the section is on the site. When it's off, its pages
  return "not found", it leaves the menus and the front page, and its admin
  pages are hidden. Nothing is deleted, so it can be turned on again later.
  An installed section shows in the menu once it has a category.
- **Import from IPB**: whether the IPB import brings it over (categories,
  permissions, images or files, comments).
- **IPB files**: where its imported files live.
  - *Copy them to a new folder* copies only the files the forum uses into
    `data/media/<folder>/`. The default folder is `ipb` for the Gallery
    (next to the forum's own files) and `ipb-downloads` for Downloads; set
    **Folder name** to use another one.
  - *Leave them in IPB's existing folder* copies nothing. Fill in **IPB folder
    on the server** (for example `/home/USER/public_html/forums/uploads` for
    the Gallery, `.../forums/downloads` for Downloads), and the page shows the
    Apache lines that serve the files from there. Add them above the media
    `Alias` (see `deploy/apache.conf`) and reload Apache. IPB's folder must
    then stay where it is.

**Pages** (IPB's Pages add-on, used for the welcome page) is listed too, with
only **Import from IPB**: the Pages section itself is always installed, and
its images are copied with the forum's own files.

Changing the folder or file setting points the imported items at the new
place straight away. The files themselves aren't moved: run the import's
`files` step to copy them, or add the Apache lines for files left in place.

To import, tick the sections in the list, pick **Import the selected sections
from IPB now** and press Go. The import runs in the background; follow it
under **Optional sections > IPB imports**. The import database must be
running first:

```sh
cd ~/forums
podman compose -f compose.prod.yaml --profile import up -d ipb-db
# ...import from the admin, then when it has finished:
podman compose -f compose.prod.yaml --profile import stop ipb-db
```

Or run it on the server, which starts and stops the import database for you:

```sh
./scripts/import.sh gallery downloads files
```

`import.sh` follows the admin settings too. The two `.env` settings below
can narrow it further: a section is
only imported, or its files copied, when both allow it. Empty means all;
`none` means none.

```sh
IPB_ADDONS="gallery pages downloads"   # add-ons to import
IPB_ADDON_FILES="gallery pages"        # add-ons whose files the files step copies
```

Downloads files come from IPB's `downloads` folder in the forum root, linked
as `ipb-downloads` (see step 2 of the rehearsal); screenshots are also looked
for in `ipb-uploads`. An add-on that was never installed in IPB is skipped
automatically. On a new forum, add categories (and which groups may view,
download, submit or comment) in the admin.

## Downloads

### Who may see, download and upload

Each Downloads category has a row per member group under **Downloads >
Categories** (open a category): *can view*, *can download*, *can upload* and
*can comment*. A group with no row can't see the category at all; visitors
who aren't signed in use the guest group's row. Admins can do everything. The
IPB import brings IPB's category permissions over.

To set one group on many categories at once (for example "Members can view
and download everything"), tick the categories in the list, pick **Set a
group's permissions on the selected categories**, press Go, and choose the
group and what it may do. Subcategories are included unless you untick it.

### Approving uploads

With **New files need approval** on (the default for every category), files
that members upload wait in a queue: only moderators and the member who added
the file can see it. Moderators see "N files waiting for approval" at the top
of Downloads, and approve or reject each one there or on the file's page.
Rejecting deletes the file. Files added by moderators and admins are shown
straight away. Turn approval off per category in its settings, or for several
at once with the actions in the category list. Files that were waiting for
approval in IPB come over still waiting.

### Keeping files behind the download permission

The forum only shows the download button to groups that may download, but the
web server serves the media folder directly, so anyone who knew a file's
address could fetch it. To stop that, the download button goes through the
forum, which checks the permission and then sends the file, and the web
server refuses direct requests for Downloads files. Screenshots stay public,
so lists and pages stay fast.

1. Add these lines to the site's Apache configuration (next to the media
   `Alias`; also in `deploy/apache.conf`) and reload Apache. Change
   `/forums/` to your URL_PREFIX and `ipb-downloads` to the Downloads folder
   name if you changed it; the admin's **Optional sections > Downloads** page
   shows the exact lines.

   ```apache
   <LocationMatch "^(/forums/media/downloads/files/|/forums/media/attachments/files/|/forums/media/ipb-downloads/(?!.*\.(?i:jpe?g|png|gif|webp)$))">
       Require all denied
   </LocationMatch>
   ```

2. Choose how the files are sent in the admin under **Optional sections >
   Downloads > Download delivery**. The page shows the web server lines for
   the choice, and **Check now** asks the web server to send a test file (and
   one imported IPB file) that way, so you can see it works before members
   do.

   | Choice | Good | Not so good |
   |---|---|---|
   | The forum sends them (default) | Nothing to install. | The forum is busy for the whole of each download, and a resumed download makes it read the file again from the start. Fine for small files. |
   | Apache sends them with mod_xsendfile | Fast, and large downloads resume properly. | Needs the module: `apt install libapache2-mod-xsendfile` and `a2enmod xsendfile` on Debian/Ubuntu, `dnf install mod_xsendfile` (EPEL) on Rocky/Alma. |
   | nginx sends them with X-Accel-Redirect | Fast and resumable; built into nginx. | Only when nginx, not Apache, is in front of the forum. |
   | Link straight to the file | Nothing to set up. | No protection: anyone with the address can download. |

   With the forum sending them, it must be able to read the files. New
   uploads are in its media folder already. Files left in IPB's folder
   (*Leave them in IPB's existing folder*) are read through the
   `ipb-downloads` link, so point it at IPB's folder:

   ```sh
   cd ~/forums
   rmdir ipb-downloads   # the empty folder update.sh made, if it's there
   ln -s /home/USER/public_html/forums/downloads ipb-downloads
   ./scripts/update.sh
   ```

   With Apache or nginx sending them, fill in **Forum media folder on the
   server** (its real path, not a symlink, e.g. `/home/USER/forums/data/media`)
   and add the lines the page shows. For Apache they look like this:

   ```apache
   XSendFile On
   XSendFilePath /home/USER/forums/data/media/downloads/files/
   XSendFilePath /home/USER/public_html/forums/downloads/
   ```

   and for nginx (which needs its own version of the step 1 lines, also shown
   on the page):

   ```nginx
   location /forums/protected-files/media/ { internal; alias /home/USER/forums/data/media/; }
   location /forums/protected-files/ipb/ { internal; alias /home/USER/public_html/forums/downloads/; }
   ```

   Press **Check now**, and switch Download delivery over once it says so.

3. Test it: signed out, open a file's page and copy a download link's address;
   the forum should ask you to sign in. Then try a file's direct address under
   `/forums/media/`: Apache should answer 403 Forbidden.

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

## Spam sign-ups

New sign-ups go through these checks. Each one can be turned off in `.env`
(see `.env.prod.example`):

- **Email confirmation.** The account stays inactive until the member clicks
  the link emailed to them (valid 3 days), so outgoing mail (`EMAIL_URL`)
  must work. Test it with a sign-up of your own after setting up. The sign-in
  page has a "Resend confirmation email" link.
- **StopForumSpam.** The sign-up's IP address and a hash of its email (not
  the address itself) are looked up at stopforumspam.com, a free shared list
  of known forum spammers. Listed ones are refused when the confidence is at
  least `STOPFORUMSPAM_MIN_CONFIDENCE` (0 to 100, default 25). If the service
  can't be reached, the sign-up goes ahead.
- **Throwaway addresses.** Over 10,000 disposable mail services (mailinator
  and friends) are refused, plus any domains in `BLOCKED_EMAIL_DOMAINS`.
  Refresh the list now and then with
  `podman compose -f compose.prod.yaml exec web python manage.py update_disposable_domains`.
- **Bot traps.** A form field people never see, and a minimum time
  (`REGISTRATION_MIN_SECONDS`) to fill in the form.

Unconfirmed accounts keep their names taken. To list those older than a
week, then delete them:

```sh
podman compose -f compose.prod.yaml exec web python manage.py purge_unconfirmed
podman compose -f compose.prod.yaml exec web python manage.py purge_unconfirmed --apply
```

Only accounts that never signed in and weren't imported are deleted. Members
from the old forum and existing accounts aren't affected by any of this.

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

## Following topics

Members click **Follow** at the top of a topic to have its new replies
emailed to them, choosing **Immediately**, **Daily digest** or **Weekly
digest**. They manage everything they follow at `/forums/followed/` (linked
from their profile), and every email has a link to unfollow without signing
in, which mail apps also offer as their own "Unsubscribe" button.

- **Immediately:** sent as soon as the reply is posted. To keep a busy topic
  from flooding someone's inbox, they get one email per topic until they have
  visited it again.
- **Daily and weekly digests:** one email per member listing the new replies
  in all the topics they follow that way (up to five per topic). Daily digests
  go out at `DIGEST_HOUR` (default 7, in `TIME_ZONE`); weekly ones at the same
  hour on `DIGEST_WEEKDAY` (0 = Monday, the default, to 6 = Sunday). They need
  the hourly cron job from section 4. Each run sends only what is due, so a
  missed run is caught up by the next one, and running it by hand is harmless:
  `./scripts/send-digests.sh`.

Members never get emails about their own replies, hidden posts, or topics they
are no longer allowed to read. The `follows` import step brings over IPB's
topic follows with each member's chosen frequency; only replies posted after
the import are emailed.

New private messages are emailed the same way. Each member picks
**Immediately** (the default), **Daily digest**, **Weekly digest** or **Never**
under their inbox. Immediate emails are skipped while the member has a forum
page in view, because the message pops up there instead, and they get one per
conversation until they have read it. Digests go out with the topic digests,
from the same hourly job. The `follows` import step also turns message emails
off for members who had turned off IPB's "new private message" email.

Settings in `.env`:

- `SITE_URL`: the site's address for links in the emails, e.g.
  `https://example.com`. Defaults to the first `CSRF_TRUSTED_ORIGINS` entry.
- `TOPIC_EMAILS`: `all` (default), `staff` to email only staff accounts, or
  `off`. It covers topic and private message emails. Use `staff` while
  testing on a copy of a live forum, so imported members aren't emailed about
  test posts or messages.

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

## Quote and joke of the day

Sidebar blocks of kind *Quote of the day* and *Joke of the day* (**Site pages
> Sidebar blocks**) show one each day from the list under **Quote and joke of
the day > Quotes and jokes**. The list starts with Djangora's own collection.

- **Add your own:** *Import from text* takes one per line, `setup | punchline`
  for jokes and `quote | who said it` for quotes (or a .txt file in that
  layout). Lines already in the list are skipped.
- **More dad jokes:** *Copy dad jokes from icanhazdadjoke.com* copies the few
  hundred jokes on that free site (no key needed; each links back to it). The
  site states no licence for its jokes, so this is left to you. From the shell:
  `python manage.py daily_jokes --icanhazdadjoke`. `--bundled` adds back any
  of the bundled collection you deleted.
- **Post it to the forum:** add a rule under **Daily posts**: a new topic each
  day in a forum, or a reply each day in one topic, posted as a member you
  pick (a bot account works well) at the hour you set. It runs from the hourly
  digest job (`./scripts/send-digests.sh`, which now also runs
  `manage.py post_daily`), so set that job up if you haven't. The *Post
  today's now* action posts at once.

## Changing the banner

The picture across the top of every page is set in the admin under
**Site pages > Banners**. Add a banner, upload the image, and tick *Is active*.
Only one banner shows at a time, so activating a new one switches the old one
off. With no active banner, the header shows `SITE_LOGO` or the site name.

## Changing the favicon

The favicon is the small icon in browser tabs and bookmarks. In the admin, go
to **Site pages > Favicons**, add one, upload a `.ico`, `.png` or `.svg` file and
tick *Is active*. Only one is used at a time. With none active, pages use a
plain built-in icon. Browsers cache favicons hard, so a change can take a
reload or two to show.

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
