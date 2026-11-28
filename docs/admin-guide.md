# Admin guide

Everything about running a Djangora site is in the admin at `/forums/admin/`
(or `/admin/` when the forum is at the site root). Members with *Staff
status* ticked on their account can sign in to it (imported IPB admins get it
automatically), and superusers can change everything. It follows the signed-in
member's theme; there's a theme picker in its header too.

![The admin, Classic theme](images/admin-optional-sections.png)

A few server-wide settings live in the `.env` file instead. They're listed at
the [end of this page](#settings-in-env).

- [Member groups and permissions](#member-groups-and-permissions)
- [Members](#members)
- [Forums](#forums)
- [Reactions and topic follows](#reactions-and-topic-follows)
- [Chat](#chat)
- [Site pages](#site-pages)
- [Calendar](#calendar)
- [Gallery](#gallery)
- [Downloads](#downloads)
- [Optional sections](#optional-sections)
- [Download delivery](#download-delivery)
- [Settings in .env](#settings-in-env)

## Member groups and permissions

**Accounts > Member groups.** Every member has a primary group and any
number of secondary groups, and gets the rights of all of them.

![Editing a member group](images/admin-member-group.png)

| Setting | What it does |
| --- | --- |
| Name prefix / suffix | HTML around the member's name, such as a colour |
| Is guest group | Used for visitors who aren't signed in (one group) |
| Is default | New sign-ups join this group (one group) |
| Is moderator | Moderate topics, posts, chat, gallery and downloads |
| Is admin | Everything on the site (the admin also needs *Staff status* on the account) |
| Can use messages | Send and receive private messages |
| Can use chat | Post in the chatbox |
| Can post events | Add events to the calendar |
| Can refresh MOTD | See the ↻ button on the message of the day |

What a group may do in each forum is set on the forum (see below). The
Gallery and Downloads have their own per-category permissions.

## Members

**Accounts > Users.** Search and edit members: their groups, titles,
signatures and avatars, *Staff status* and *Superuser status*, or untick
*Active* to stop someone signing in. Members imported from
IPB keep their IPB id.

## Forums

**Forums > Forums.** Create categories (tick *Is category*) and the forums
inside them, set their order, description and icon. The **Forum permissions**
table at the bottom has a row per member group:

![A forum's permissions](images/admin-forum.png)

| Column | Allows |
| --- | --- |
| Can view | Seeing the forum in lists |
| Can read | Opening and reading its topics |
| Can start topics | Starting new topics |
| Can reply | Replying |
| Can upload | Attaching files |
| Can download | Opening attachments |

A group with no row has no access, so a staff-only forum simply has rows for
the staff groups only. **Topics**, **Posts** and **Attachments** can also be
searched and edited here, though moderators usually work from the forum
itself.

## Reactions and topic follows

**Forums > Reactions.** Rename, reorder or switch off reaction kinds, and
choose each one's picture by its Noto Emoji code point (the files are in
`apps/chat/emoticons/noto/`). *Is laugh* marks the kinds that count towards
the message of the day. Switching a kind off hides it from the picker but
keeps past reactions.

**Forums > Topic subscriptions** lists who follows what, and how often they're
emailed.

## Chat

**Chat > Chat messages:** the chatbox history, where messages can be removed.
**Chat > Emoticons:** the smiley set, with the code members type (such as
`:)` or `:lol:`), the picture, the order and whether it's in the picker.
`manage.py swap_emoticons` swaps IPB's stock smileys for the bundled Noto
Emoji, and `--add-missing` adds a standard set to a new forum (see
[DEPLOY.md](DEPLOY.md#swapping-ipbs-smileys-for-noto-emoji)).

## Site pages

| Admin page | What it's for |
| --- | --- |
| **Pages** | Pages written in a rich-text editor. Tick *Is home* on one to make it the welcome page at the site root, and *Show in nav* to link a page from the header. |
| **Banners** | The picture across the top of every page. Only one is active at a time; with none, the header shows `SITE_LOGO` or the site name. |
| **Favicons** | The browser-tab icon (`.ico`, `.png` or `.svg`). Only one is active at a time; with none, a plain built-in icon is used. |
| **Sidebar blocks** | Boxes in the front page's right-hand column. Kinds: *Your own HTML* (widgets, iframes), *Birthdays today*, *Birthdays this month*, *Upcoming events* and *Message of the day*. Each has a position, an optional height, and can be limited to some member groups. |
| **Messages of the day** | The quotes the message of the day picks from. Edit the text, untick *Is active* to skip one, or delete it. |

"Your own HTML" is shown exactly as written, so only paste code you trust.

## Calendar

**Calendar > Events.** Events have a start, an optional end, can be all-day,
and can repeat every year. Members of groups with *Can post events* add them
from the calendar itself.

## Gallery

**Gallery > Categories, Albums, Images, Comments.** Each category has a row
per member group: *can view*, *can upload* and *can comment*. Images and
comments can be hidden or deleted here or by moderators on the site.

## Downloads

**Downloads > Categories.** Each category has a row per member group: *can
view*, *can download*, *can upload* and *can comment*, plus **New files need
approval**. The category list has bulk actions:

- **Set a group's permissions on the selected categories**, for example
  "Members can view and download everything", including subcategories.
- **New files need a moderator's approval** / **New files are shown straight
  away**.

**Downloads > Files** has an **Approve the selected files** action for files waiting in the
queue; moderators can also approve or reject from the site.
See [Downloads](DEPLOY.md#downloads) in the server guide for details.

## Optional sections

**Optional sections > Optional sections** turns the Gallery and Downloads on
or off and decides how they're imported from IPB.

| Setting | What it does |
| --- | --- |
| Installed | Off: the section's pages return "not found" and it leaves the menus, the front page and the admin. Nothing is deleted. |
| Import from IPB | Whether the IPB import brings the section over. |
| IPB files | *Copy them to a new folder* (only the files the forum uses), or *Leave them in IPB's existing folder* and serve them from there. |
| Folder name / IPB folder on the server | Where the files live. The page then shows the exact Apache lines to add. |

**Pages** (IPB's Pages add-on, for the welcome page) is listed with only the
import switch. To import, tick sections in the list, choose **Import the
selected sections from IPB now** and press Go; follow the progress under
**Optional sections > IPB imports**. The full procedure is in
[DEPLOY.md](DEPLOY.md#optional-sections-gallery-and-downloads).

## Download delivery

On the **Downloads** optional section, **Download delivery** chooses how a
permitted download reaches the member:

![Download delivery and Check now](images/admin-downloads-delivery.png)

| Choice | Good for |
| --- | --- |
| The forum sends them (default) | Nothing to install; fine for small files |
| Apache sends them with mod_xsendfile | Fast, resumable large downloads |
| nginx sends them with X-Accel-Redirect | The same, when nginx is in front |
| Link straight to the file | No setup, but no protection |

The page shows the web server lines for the choice, including the rule that
stops direct access to the files. **Check now** asks the web server to send a
test file (and one imported IPB file) the chosen way and reports whether it
worked and whether downloads can resume, so you can switch over safely.
Step by step: [Keeping files behind the download permission](DEPLOY.md#keeping-files-behind-the-download-permission).

## Settings in .env

Server-wide settings are read from `.env` next to `compose.prod.yaml` (see
`.env.prod.example`). After changing it, run `./scripts/update.sh`.

| Setting | What it does |
| --- | --- |
| `SITE_NAME` | The site's name, shown when there's no banner or logo |
| `SITE_LOGO` | A header logo under `data/media/`, used when there's no banner |
| `SHOW_POWERED_BY` | `false` hides the "Powered by Djangora" credit and Docs link in the footer (shown by default) |
| `APP_VERSION` | The version in that credit and next to the admin header. Normally left unset: `scripts/update.sh` reads it from the latest git tag |
| `URL_PREFIX` | The path the forum lives under (`forums`), or empty for the site root |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | The site's addresses |
| `TIME_ZONE` | Times shown on the site and when digests go out |
| `EMAIL_URL`, `DEFAULT_FROM_EMAIL`, `MAIL_HOST` | Outgoing mail for sign-ups, password resets, topic and message emails |
| `SITE_URL` | The address used in links inside emails |
| `TOPIC_EMAILS` | Topic and private message emails: `all`, `staff` (only staff are emailed, for testing) or `off` |
| `DIGEST_HOUR`, `DIGEST_WEEKDAY` | When daily and weekly digests are sent |
| `REGISTRATION_EMAIL_CONFIRM`, `STOPFORUMSPAM`, `STOPFORUMSPAM_MIN_CONFIDENCE`, `BLOCK_DISPOSABLE_EMAIL`, `BLOCKED_EMAIL_DOMAINS`, `REGISTRATION_MIN_SECONDS` | Sign-up spam checks |
| `SECURE_HSTS_SECONDS` | HSTS, once everything works over HTTPS |
| `IPB_PREFIX`, `OLD_URLS`, `IPB_ADDONS`, `IPB_ADDON_FILES` | The IPB import |
