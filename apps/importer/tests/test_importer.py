import bcrypt
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User
from apps.forums import permissions
from apps.forums.models import Attachment, Forum, Post, PostReaction, Reaction, Topic
from apps.importer.content import rewrite_html
from apps.importer.importer import Importer
from apps.messaging.models import Conversation, Message
from apps.pages.models import MotdQuote

from . import ipb_fixture


class ImporterTests(TestCase):
    def setUp(self):
        php_hash = "$2y$" + bcrypt.hashpw(b"adapass1", bcrypt.gensalt(rounds=4)).decode()[4:]
        self.source = ipb_fixture.build(php_hash)
        # An admin account made by hand before the import, with the same name.
        self.existing = User.objects.create_superuser("ada", "me@example.com", "local-pass")
        self.importer = Importer(
            self.source, log=lambda *_: None, batch_size=2, old_urls=["https://old.example.com"]
        )
        self.importer.run()

    def test_reactions(self):
        kinds = {r.ipb_id: r for r in Reaction.objects.filter(ipb_id__isnull=False)}
        # IPB's Like and Haha join the forum's own defaults instead of duplicating them.
        self.assertEqual(Reaction.objects.filter(name__in=["Like", "Haha"]).count(), 2)
        self.assertEqual(kinds[2].name, "Haha")
        self.assertTrue(kinds[2].is_laugh)
        self.assertEqual((kinds[3].name, kinds[3].is_active), ("Salute", False))
        given = sorted(PostReaction.objects.values_list("post_id", "user__ipb_id", "reaction__name"))
        self.assertEqual(given, [
            (100, 2, "Haha"), (100, 3, "Like"), (101, 1, "Haha"), (101, 3, "Haha"), (104, 1, "Haha"), (104, 3, "Haha"),
        ])
        self.importer.run(["reactions"])
        self.assertEqual(PostReaction.objects.count(), 6)

    def test_motd_quotes_from_laugh_reactions(self):
        quotes = {q.post_id: q for q in MotdQuote.objects.all()}
        # 101 and 104 have two "Haha" each; 100 has only one.
        self.assertEqual(sorted(quotes), [101, 104])
        self.assertEqual(quotes[101].laughs, 2)
        self.assertEqual(quotes[101].author_name, "Alice")
        self.assertTrue(quotes[101].text.startswith("file.zip and"))
        # Re-running keeps edits and doesn't duplicate.
        MotdQuote.objects.filter(post_id=101).update(text="Trimmed")
        self.importer.run(["motd"])
        self.assertEqual(MotdQuote.objects.count(), 2)
        self.assertEqual(MotdQuote.objects.get(post_id=101).text, "Trimmed")

    def test_groups(self):
        self.assertEqual(MemberGroup.objects.count(), 5)
        self.assertEqual(MemberGroup.objects.get(ipb_id=3).name, "Members")
        self.assertTrue(MemberGroup.objects.get(ipb_id=2).is_guest_group)
        self.assertTrue(MemberGroup.objects.get(ipb_id=4).is_admin)
        self.assertTrue(MemberGroup.objects.get(ipb_id=6).is_moderator)

    def test_members_and_passwords(self):
        self.assertEqual(User.objects.count(), 3)
        alice = User.objects.get(ipb_id=2)
        self.assertEqual(alice.primary_group.ipb_id, 3)
        self.assertEqual([g.ipb_id for g in alice.secondary_groups.all()], [7])
        self.assertEqual(alice.avatar.name, "ipb/monthly_2020_01/av.png")
        # Alice still has an IPB 3 style salted MD5 hash.
        self.assertTrue(alice.password.startswith("ipb_md5$s@lt$"))
        bob = User.objects.get(ipb_id=3)
        self.assertFalse(bob.is_active)
        self.assertFalse(bob.has_usable_password())

    def test_existing_account_is_linked_not_duplicated(self):
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.ipb_id, 1)
        self.assertEqual(self.existing.username, "Ada")
        # The local password survives, because passwords are only set on create.
        self.assertTrue(self.existing.check_password("local-pass"))

    def test_new_admin_member_gets_ipb_password(self):
        User.objects.all().delete()
        Importer(self.source, log=lambda *_: None).run(["members"])
        ada = User.objects.get(ipb_id=1)
        self.assertTrue(ada.is_superuser)
        self.assertTrue(ada.check_password("adapass1"))

    def test_forums_keep_ids_and_permissions(self):
        general, chat, vip = Forum.objects.get(pk=1), Forum.objects.get(pk=2), Forum.objects.get(pk=3)
        self.assertTrue(general.is_category)
        self.assertEqual(chat.parent, general)
        self.assertEqual(chat.name, "Chit Chat")
        self.assertEqual(chat.get_absolute_url(), "/forum/2-chit-chat/")
        self.assertEqual(chat.icon.name, "ipb/monthly_2021_03/chat-icon.png")
        guest = AnonymousUser()
        self.assertTrue(permissions.can(guest, "read", chat))
        self.assertFalse(permissions.can(guest, "view", vip))
        alice = User.objects.get(ipb_id=2)
        self.assertTrue(permissions.can(alice, "reply", vip))  # via secondary VIP group
        self.assertTrue(permissions.can(alice, "start_topics", chat))

    def test_topics(self):
        self.assertEqual(set(Topic.objects.values_list("pk", flat=True)), {10, 11, 13, 14})
        self.assertTrue(Topic.objects.get(pk=10).is_pinned)
        self.assertTrue(Topic.objects.get(pk=11).is_locked)
        self.assertTrue(Topic.objects.get(pk=14).is_hidden)

    def test_posts_and_content_rewriting(self):
        self.assertFalse(Post.objects.filter(pk=105).exists())  # orphan post skipped
        self.assertTrue(Post.objects.get(pk=102).is_hidden)
        first = Post.objects.get(pk=100)
        self.assertIn('href="/topic/11-locked-topic/"', first.content)
        self.assertIn('src="/media/ipb/monthly_2020_01/pic.jpg"', first.content)
        self.assertNotIn("spacer.png", first.content)
        second = Post.objects.get(pk=101)
        self.assertIn('href="/ipb/attachment/500/"', second.content)
        self.assertIn(" /forum/2-chit-chat/", second.content)
        self.assertIsNone(second.ip_address)
        self.assertEqual(second.author.username, "Alice")

    def test_attachments(self):
        attachment = Attachment.objects.get(ipb_id=500)
        self.assertEqual(attachment.post_id, 101)
        self.assertEqual(attachment.file.name, "ipb/monthly_2020_01/file.zip")
        response = self.client.get("/ipb/attachment/500/")
        self.assertRedirects(response, "/media/ipb/monthly_2020_01/file.zip", fetch_redirect_response=False)

    def test_private_messages(self):
        convo = Conversation.objects.get()
        self.assertEqual(convo.pk, 7)
        self.assertEqual(convo.participants.count(), 2)
        self.assertTrue(convo.has_unread_for(User.objects.get(ipb_id=2)))
        self.assertEqual(Message.objects.get().content, "<p>Hey</p>")

    def test_counters(self):
        chat = Forum.objects.get(pk=2)
        self.assertEqual(chat.topic_count, 2)  # Welcome and Locked; hidden one excluded
        self.assertEqual(chat.post_count, 3)
        self.assertEqual(chat.last_post_id, 103)
        self.assertEqual(Topic.objects.get(pk=10).reply_count, 1)

    def test_rerun_is_idempotent(self):
        Post.objects.filter(pk=100).update(content="changed")
        self.importer.run()
        self.assertEqual(Post.objects.count(), 5)
        self.assertEqual(User.objects.count(), 3)
        self.assertIn("Hello", Post.objects.get(pk=100).content)

    def test_pages(self):
        from apps.pages.models import Page

        page = Page.objects.get(ipb_id=1)
        self.assertTrue(page.is_home)
        self.assertEqual(page.content, "<h2>Welcome to the Home!</h2><p>Since 2006.</p>")
        page.content = "<p>edited here</p>"
        page.save()
        self.importer.run(["pages"])
        page.refresh_from_db()
        self.assertEqual(page.content, "<p>edited here</p>")

    def test_birthdays_and_events(self):
        from apps.events.models import Event

        alice = User.objects.get(ipb_id=2)
        self.assertEqual((alice.birthday_day, alice.birthday_month, alice.birthday_year), (14, 7, 1970))
        self.assertIsNone(User.objects.get(ipb_id=1).birthday_month)
        night = Event.objects.get(ipb_id=7)
        self.assertEqual((night.title, night.author, night.all_day), ("Game night", alice, False))
        self.assertEqual(night.start.isoformat(), "2021-03-05T20:00:00+00:00")
        self.assertTrue(Event.objects.get(ipb_id=8).repeats_yearly)
        self.assertFalse(Event.objects.filter(ipb_id=9).exists())
        self.importer.run(["events"])
        self.assertEqual(Event.objects.count(), 2)

    def test_emoticons(self):
        from apps.chat.models import Emoticon

        smile, lol = Emoticon.objects.order_by("position")
        self.assertEqual((smile.code, smile.image.name, smile.in_picker), (":)", "ipb/emoticons/smile.png", True))
        # A bare file name lives in the emoticons folder; unclickable ones stay out of the picker.
        self.assertEqual((lol.code, lol.image.name, lol.in_picker), (":lol:", "ipb/emoticons/laugh.gif", False))
        self.assertEqual(Emoticon.objects.count(), 2)  # the second ":)" set is skipped
        self.importer.run(["emoticons"])
        self.assertEqual(Emoticon.objects.count(), 2)

    def test_gallery(self):
        from apps.gallery import permissions as gperms
        from apps.gallery.models import Album, Category, Comment, Image

        screenshots = Category.objects.get(pk=1)
        self.assertEqual(screenshots.name, "Screenshots")
        self.assertEqual(Album.objects.get(pk=6).visibility, Album.PRIVATE)
        spitfire = Image.objects.get(pk=40)
        self.assertEqual(spitfire.file.name, "ipb/monthly_2020_01/orig.40.jpg")
        self.assertEqual(spitfire.thumbnail.name, "ipb/monthly_2020_01/small.40.jpg")
        self.assertEqual(spitfire.uploader_name, "Alice")
        self.assertIsNone(Image.objects.get(pk=42).album)
        self.assertEqual(Comment.objects.get(ipb_id=900).image, spitfire)
        guest, alice = AnonymousUser(), User.objects.get(ipb_id=2)
        self.assertTrue(gperms.can(guest, "view", screenshots))
        self.assertFalse(gperms.can(guest, "upload", screenshots))
        self.assertTrue(gperms.can(alice, "upload", screenshots))
        self.assertFalse(gperms.can(alice, "view", Category.objects.get(pk=2)))
        self.assertEqual(set(gperms.visible_images(guest).values_list("pk", flat=True)), {40, 42})
        self.assertEqual(set(gperms.visible_images(alice).values_list("pk", flat=True)), {40, 41, 42})
        self.assertEqual(self.client.get("/gallery/image/40-spitfire/").status_code, 200)
        self.assertEqual(self.client.get("/gallery/image/41-hidden-one/").status_code, 404)

    def test_files_copies_only_referenced_files(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as uploads, tempfile.TemporaryDirectory() as media:
            uploads = Path(uploads)
            wanted = ["monthly_2020_01/orig.40.jpg", "monthly_2020_01/small.40.jpg",
                      "monthly_2020_01/file.zip", "monthly_2020_01/pic.jpg", "monthly_2020_01/av.png",
                      "monthly_2021_03/chat-icon.png", "emoticons/smile.png", "emoticons/laugh.gif"]
            for rel in wanted + ["monthly_2020_01/some-download.zip"]:
                (uploads / rel).parent.mkdir(parents=True, exist_ok=True)
                (uploads / rel).write_bytes(b"x")
            logs = []
            with self.settings(MEDIA_ROOT=media):
                Importer(self.source, log=logs.append, uploads_dir=uploads).run(["files"])
                copied = {str(p.relative_to(Path(media) / "ipb")) for p in Path(media).rglob("*") if p.is_file()}
                self.assertEqual(copied, set(wanted))  # the download was left behind
                # Images 41 and 42 have no files in this uploads folder.
                self.assertIn("  files missing in IPB uploads: 4", logs)
                logs.clear()
                Importer(self.source, log=logs.append, uploads_dir=uploads).run(["files"])
                self.assertIn("  files copied: 0", logs)

    def test_file_lists(self):
        import tempfile
        from io import StringIO
        from pathlib import Path

        from django.core.management import call_command

        with tempfile.TemporaryDirectory() as uploads:
            for rel in ["monthly_2020_01/pic.jpg", "monthly_2020_01/some-download.zip"]:
                (Path(uploads) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(uploads) / rel).write_bytes(b"x")
            used, unused = StringIO(), StringIO()
            call_command("ipb_file_lists", uploads=uploads, used=True, stdout=used)
            call_command("ipb_file_lists", uploads=uploads, unused=True, stdout=unused)
        self.assertEqual(used.getvalue().split(), ["monthly_2020_01/pic.jpg"])
        self.assertEqual(unused.getvalue().split(), ["monthly_2020_01/some-download.zip"])

    def test_verify(self):
        results = {name: (expected, actual) for name, expected, actual in self.importer.verify()}
        self.assertEqual(results["members"], (3, 3))
        self.assertEqual(results["topics"], (4, 4))
        # Messages in deleted or missing conversations aren't expected.
        self.assertEqual(results["private messages"], (1, 1))

    def test_old_urls_work(self):
        self.assertEqual(self.client.get("/topic/10-welcome/").status_code, 200)
        self.assertEqual(self.client.get("/forum/2-chit-chat/page/1/").status_code, 200)
        response = self.client.get("/topic/10-welcome/?do=findComment&comment=101")
        self.assertRedirects(response, "/topic/10-welcome/?page=1#post-101", fetch_redirect_response=False)


class RewriteTests(TestCase):
    def test_empty(self):
        self.assertEqual(rewrite_html(None), "")

    def test_emoticon_filestore(self):
        html = '<img src="<fileStore.core_Emoticons>/emoticons/smile.png">'
        self.assertEqual(rewrite_html(html), '<img src="/media/ipb/emoticons/smile.png">')


class PrefixRewriteTests(TestCase):
    @override_settings(URL_PREFIX="forums/", MEDIA_URL="/forums/media/")
    def test_old_uploads_and_www_variants(self):
        html = (
            '<p>http://www.old-forum.example.com/forums/uploads/gallery/album_79/g.png</p>'
            '<a href="http://old-forum.example.com/forums/topic/5-x/">t</a>'
        )
        out = rewrite_html(html, old_urls=["https://old-forum.example.com/forums"])
        self.assertIn("<p>/forums/media/ipb/gallery/album_79/g.png</p>", out)
        self.assertIn('href="/forums/topic/5-x/"', out)

    @override_settings(URL_PREFIX="forums/", MEDIA_URL="/forums/media/")
    def test_links_follow_url_prefix(self):
        html = (
            '<a href="<___base_url___>/topic/5-x/">t</a>'
            '<a href="https://old-forum.example.com/forums/forum/2-y/">f</a>'
            '<img src="<fileStore.core_Attachment>/a.png">'
            '<a href="<___base_url___>/applications/core/interface/file/attachment.php?id=9">z</a>'
        )
        out = rewrite_html(html, old_urls=["https://old-forum.example.com/forums"])
        self.assertIn('href="/forums/topic/5-x/"', out)
        self.assertIn('href="/forums/forum/2-y/"', out)
        self.assertIn('src="/forums/media/ipb/a.png"', out)
        self.assertIn('href="/forums/ipb/attachment/9/"', out)
