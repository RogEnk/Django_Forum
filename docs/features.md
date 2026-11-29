# Feature tour

A walk through Djangora from a member's, a moderator's and an admin's point
of view. The screenshots come from the sample community that
`python manage.py demo_data` creates.

- [Front page](#front-page)
- [Topics and posts](#topics-and-posts)
- [Reactions and pop-ups](#reactions-and-pop-ups)
- [Mentions](#mentions)
- [Ranks and reputation](#ranks-and-reputation)
- [Unread content](#unread-content)
- [Following topics by email](#following-topics-by-email)
- [Private messages](#private-messages)
- [Realtime chatbox](#realtime-chatbox)
- [Gallery](#gallery)
- [Downloads](#downloads)
- [Calendar and birthdays](#calendar-and-birthdays)
- [Message of the day](#message-of-the-day)
- [Themes](#themes)
- [Member profiles and accounts](#member-profiles-and-accounts)
- [Sandbox donations](#sandbox-donations)
- [Welcome page and site pages](#welcome-page-and-site-pages)
- [On a phone](#on-a-phone)
- [Administration](#administration)

## Front page

The front page puts the community first: the chatbox across the top, the
newest gallery images, then the forums with their post counts and latest
replies. The right-hand column holds sidebar blocks that admins set up
(message of the day, birthdays, upcoming events, or any HTML such as a voice
server or Discord widget), followed by who's online and forum statistics.

![Front page](images/forum-index.png)

Sections that aren't installed (see [Optional sections](admin-guide.md#optional-sections))
simply don't appear.

## Topics and posts

![A topic](images/topic.png)

- Categories and sub-forums, each with an optional icon and description.
- Categories on the forum index can be folded away. Members' choices follow
  them on every device; guests' are kept in their browser.
- Pinned, locked and hidden topics, view and reply counts, and paging.
- A rich-text editor (bold, lists, quotes, code, links, images) for posts,
  with file attachments where the member's group may upload.
- Members' avatars, group names (with colours from the group's name prefix
  and suffix), titles, post counts and signatures.
- Members edit their own posts; an "edited" note records who and when.
- YouTube links in posts become a light player that only loads the video
  when clicked, so long topics stay fast.
- **Search** across post text and topic titles (PostgreSQL full-text search,
  with a simple fallback on SQLite), limited to what the member may read.
- **Moderation:** moderators pin, lock, hide, move or delete topics, and hide
  or delete single posts, right from the topic page. They can also merge two
  topics, split ticked posts off into a new topic, or move them into another
  topic. Old links to merged topics and moved posts still lead to them.

Who may see, read, start topics, reply, upload and download is set per forum
and per member group. See [Member groups and permissions](admin-guide.md#member-groups-and-permissions).

## Reactions and pop-ups

Members react to posts with one of the reaction kinds (Like, Haha, Thanks,
Confused, Sad and Dislike out of the box), one per post. Clicking it again takes it
back, and hovering a count shows who reacted.

![Picking a reaction](images/reaction-picker.png)

When someone reacts to your post, a pop-up appears straight away on every
page you have open. If you weren't online, the reactions you missed pop up
on your next visit.

![A reaction pop-up](images/reaction-toast.png)

Admins rename, reorder or switch off reaction kinds, and pick each one's
picture from the bundled Noto Emoji set.

## Mentions

Type `@` and the start of a member's name in the post editor or chatbox to
choose a matching member. Mentions link to profiles and give recipients a
pop-up, immediately or on a later visit; they do not send email. Post
notifications are limited to members who can read the forum.

## Ranks and reputation

Next to each post, under the member's picture, is a **reputation bar**. Each
reaction to a member's posts adds its value to their reputation: +1 for Like,
Haha and Thanks, nothing for Confused and Sad, and -1 for Dislike. Reaching a
level lights another green segment, or a red one when reputation is below zero.
The highest level turns the bar into a gold crown, and the lowest into a
blood-red bar with horns.

Negative reactions such as Dislike are only offered in forums an admin opens
to them. A forum can also keep its reputation to itself: reactions there build
a separate bar, shown only in that forum and marked with its name, and never
change members' site-wide reputation. That suits a "roast zone" where
thumbs-down are part of the fun.

Below the member's group is their **rank**, with an icon. Ranks go up with
post count, and the site uses one **rank theme** at a time:

- **Military** (the default): Cadet, Airman, Corporal, Sergeant, Staff
  Sergeant, Second and First Lieutenant, Captain, Major, Lieutenant Colonel,
  Colonel, then Brigadier, Major, Lieutenant and full General, with insignia.
- **Peasant to Monarch**: Peasant, Villager, Squire, Guard, Knight, Noble,
  Peer of the Realm, Magnate, Grand Noble, Heir to the Throne, Monarch.
- **Aviation Career**: Passenger up to Airline Captain, Test Pilot and Astronaut.
- **Ages of Life**: Newborn, Toddler, Kid, Teenager ... Old Timer, Elder,
  Ancient, Fossil.
- **Corporate Ladder**: Intern up to CEO and Chairman of the Board.
- **Gamer**: Noob, Rookie, Player ... Grandmaster, Legend, Godlike.

Members can set their gender on **Edit profile** (Female, Male or Prefer not
to say). Ranks with gendered titles then follow it: Dame or Knight, Baroness or
Baron, Princess or Prince, Queen or King, Girl or Boy. Members who don't say get
the gender-neutral title shown above. Gender isn't shown anywhere else.

The first rank needs 0 posts, the second 10, then 25, 50, 100 and on up to
10,000 for the top rank. Both show on profiles too, and admins can change every name and number.

## Unread content

Signed-in members see what's new since they last read it. Forums with unread
topics have a coloured icon (read ones are grey), unread topics are bold with a
dot that jumps straight to the first unread post, and **Unread content** (under
Forums, and on the forum index) lists every unread topic across the forums the
member can read.

- **Mark forum read** (on a forum, including its subforums) and **Mark all
  read** clear the markers in one click.
- Posts older than the unread window (admin > *Site settings*, 30 days by
  default) and from before a member joined always count as read.
- Old IPB links ending in `?do=getNewComment` or `?do=getLastComment` still
  work, and the IPB import brings each member's read markers across.
- It stores one marker per member and forum or topic read, not one per post,
  and the hourly digest job prunes markers older than the window.

## Following topics by email

**Follow** at the top of a topic emails its new replies to the member,
**Immediately** or as a **Daily digest** or **Weekly digest**. Everything a
member follows is listed on one page, where they change the frequency or
unfollow.

![Followed topics](images/followed-topics.png)

- Immediate emails are limited to one per topic until the member visits it
  again, so a busy topic can't flood an inbox.
- Digests list the new replies in every topic followed that way, up to five
  per topic.
- Every email carries an unsubscribe link that works without signing in, and
  mail apps show their own "Unsubscribe" button for it.
- Nobody is emailed about their own replies, hidden posts, or topics they can
  no longer read.

## Private messages

Conversations between two or more members, with an unread count in the
header. Members can leave a conversation; a new reply brings them back.

When writing a new message or adding members, member names are suggested
as you type; pick several, separated by commas. Only members who can receive
messages are suggested.

Members manage their own inbox: tick conversations to **Mark read**,
**Mark unread** or **Delete** them, or **Delete all** after confirming in a
pop-up. Deleting only removes a conversation from that member's inbox; the
others keep it. If someone replies, it comes back showing only the new
messages. Once nobody has a conversation in their inbox any more it is
deleted for good. Marking a conversation unread sends no email or pop-up.

The member who started a conversation can **Add members** to it later, and
chooses whether the new members can read the earlier messages or only those
from when they joined. A short note in the conversation tells everyone who
was added and whether they can see the history.

![Inbox](images/messages-inbox.png)

![A conversation](images/messages-conversation.png)

Which groups may use private messages is a setting on each member group.

A new message pops up on every page the recipient has open, and stays until
they dismiss it; messages that arrived while they were away pop up on their
next visit. Under the inbox each member picks how new messages are emailed:
**Immediately**, **Daily digest**, **Weekly digest** or **Never**.
"Immediately" is skipped while the member has a page of the forum in view,
since the pop-up already reached them, and after one email they get no more
about that conversation until they have read it. Every email has a link to
stop message emails without signing in.

## Realtime chatbox

The chatbox at the top of the front page updates live over a WebSocket, with
no page reloads. It has a smiley picker (the bundled Noto Emoji, or your own
images), YouTube links that play in place, and a short delay between
messages to stop flooding. Moderators delete messages for everyone with one
click. Which groups may post in it is a setting on each member group, and visitors
who aren't signed in can read along.

## Gallery

Categories of images, optional albums inside them (public, or visible only to
their owner), comments, and view counts. The newest images also show on the
front page.

![Gallery](images/gallery.png)

![An image page](images/gallery-image.png)

Clicking an image opens a full-screen viewer: click again to switch between
fit-to-screen and actual size, use the arrow keys or swipe for the next one,
and close it with Esc or Back.

![Full-screen viewer](images/gallery-viewer.png)

Per category and member group, admins choose who may view, upload and
comment.

## Downloads

A file library with categories, versions, screenshots, links, download and
view counts, and comments.

![Downloads](images/downloads.png)

![A file's page](images/downloads-file.png)

- **Permissions** per category and member group: view, download, submit and
  comment. A bulk action sets one group's rights on many categories at once.
- **Approval queue:** files that members submit can wait for a moderator.
  Moderators see the waiting count at the top of Downloads, and approve or
  reject each file there or on its page.

  ![Approval queue](images/downloads-queue.png)

- **Permission-checked downloads:** the download button goes through the
  forum, which checks the member's rights before the file is sent. The web
  server can do the sending (Apache with mod_xsendfile, or nginx with
  X-Accel-Redirect) so large downloads are fast and resumable. The admin
  shows the exact web server lines and has a **Check now** button that tests
  the chosen method before members rely on it.
  See [Download delivery](admin-guide.md#download-delivery).

## Calendar and birthdays

A month view with events (one-off or yearly, all-day or timed) and members'
birthdays. Groups with *Can post events* add their own events; sidebar
blocks show today's or this month's birthdays and the upcoming events.

![Calendar](images/calendar.png)

## Message of the day

A sidebar block that shows one funny quote from the forum each day: the same
quote for everyone all day, and a new one at midnight. The quotes are picked
from the posts members laughed at most, moderators add more with **Add to
MOTD** on any post, and admins edit or retire them. Visitors only ever see
quotes from posts they're allowed to read. Groups with *Can refresh MOTD*
get a ↻ button to see another quote.

## Themes

Members choose a theme from the footer, and it follows them on every device
they sign in on. Visitors' choices are kept in a cookie.

| | |
| --- | --- |
| **Classic** ![Classic](images/theme-classic.png) | **Warbird** ![Warbird](images/theme-warbird.png) |
| **Barnstormer** ![Barnstormer](images/theme-barnstormer.png) | **Cold War** ![Cold War](images/theme-coldwar.png) |
| **Flight Ops** ![Flight Ops](images/theme-flightops.png) | |

The admin pages follow the signed-in member's theme too (see
[Administration](#administration)).

## Member profiles and accounts

![A profile](images/profile.png)

- Profiles with avatar, title, rank, reputation, group, join date, post count,
  last visit, About me, signature and recent posts.
- Members edit their avatar, title, rich-text About me, signature, email and
  birthday, and change their password or reset it by email. Chatbox avatars
  link to their authors' profiles.
- Sign in with the member name or the email address, or with a **passkey**
  (fingerprint, face or device PIN). Members add passkeys on their profile's
  Passkeys page; the sign-in page then offers "Sign in with a passkey".
- Sign-up is protected against spam: an emailed confirmation link,
  StopForumSpam lookups, a list of over 10,000 throwaway mail services, a
  hidden trap field and a minimum time to fill in the form. Each check can be
  switched off. See [Spam sign-ups](DEPLOY.md#spam-sign-ups).

## Sandbox donations

The experimental donation feature supports PayPal **sandbox testing only**,
not real payments. Testers can try one-time and monthly checkout; named
donation administrators manage settings and annual targets after passkey
verification. While sandbox checkout is enabled, staff can preview all
annual targets on the sandbox donation page and the current year in the
forum sidebar. These are test amounts, not community donations. Members may
opt in to a clearly labeled sandbox supporter badge.

See [Donation administration](admin-guide.md#donation-administration) for
setup, reconciliation and the limitations before any live launch.

## Welcome page and site pages

Admins write pages in the admin with a rich-text editor. One of them can be
the welcome page at the site root, with the forum at `/forums/` (or the forum
can live at the root itself). Pages can also be linked from the header.

![Welcome page](images/welcome-page.png)

The banner across the top of every page and the browser-tab favicon are
uploaded in the admin too.

## On a phone

Every page adapts to small screens: the sidebar moves below the content, and
posts put the author above the text.

| | |
| --- | --- |
| ![Front page on a phone](images/phone-index.png) | ![A topic on a phone](images/phone-topic.png) |

## Administration

Most settings are managed in the "Djangora administration" site, which follows
the signed-in member's theme. Donation administration uses a separate
passkey-protected panel. Here is the main admin in Flight Ops:

![Admin in the Flight Ops theme](images/admin-index.png)

The [Admin guide](admin-guide.md) goes through each section.
