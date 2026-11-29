from unittest import mock

from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.chat.models import ChatMessage
from apps.forums import services as forum_services
from apps.forums.models import Forum, ForumPermission, Post, Topic
from apps.messaging.models import Conversation, Message, Participant
from apps.reports import services
from apps.reports.models import Report, ReportEntry

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        members = MemberGroup.objects.create(name="Members")
        mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.forum = Forum.objects.create(name="General")
        cls.secret = Forum.objects.create(name="Staff room")
        ForumPermission.objects.create(forum=cls.forum, group=guests)
        ForumPermission.objects.create(forum=cls.forum, group=members, can_reply=True, can_start_topics=True)
        ForumPermission.objects.create(forum=cls.secret, group=mods, can_reply=True)
        cls.alice = User.objects.create_user("alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@x.com", "x", primary_group=members)
        cls.carol = User.objects.create_user("carol", "c@x.com", "x", primary_group=members)
        cls.mod = User.objects.create_user("mod", "m@x.com", "x", primary_group=mods)
        cls.boss = User.objects.create_user("boss", "s@x.com", "x", primary_group=members)
        cls.boss.secondary_groups.add(mods)

    def setUp(self):
        self.topic = forum_services.create_topic(self.forum, self.alice, "Hello", "<p>First</p>")
        self.reply = forum_services.create_reply(self.topic, self.bob, "<p>Buy cheap watches</p>")

    def report(self, user, kind, pk, reason="spam", text="", fetch=True):
        self.client.force_login(user)
        return self.client.post(f"/reports/new/{kind}/{pk}/", {"reason": reason, "text": text}, **(FETCH if fetch else {}))

    # Members reporting --------------------------------------------------------

    def test_report_post_and_second_reporter_joins_same_report(self):
        response = self.report(self.alice, "post", self.reply.pk, text="Spam bot")
        self.assertEqual(response.json()["ok"], True)
        report = Report.objects.get()
        self.assertEqual((report.kind, report.post, report.content_author, report.where),
                         ("post", self.reply, self.bob, "Hello"))
        self.assertIn("cheap watches", report.snapshot)
        self.report(self.carol, "post", self.reply.pk, reason="abuse")
        self.assertEqual(Report.objects.count(), 1)
        self.assertEqual(report.entries.filter(kind="report").count(), 2)

    def test_same_member_twice_is_not_duplicated(self):
        self.report(self.alice, "post", self.reply.pk)
        response = self.report(self.alice, "post", self.reply.pk)
        self.assertIn("already reported", response.json()["message"])
        self.assertEqual(ReportEntry.objects.count(), 1)

    def test_cannot_report_own_post_or_unreadable_ones(self):
        self.assertEqual(self.report(self.bob, "post", self.reply.pk).status_code, 400)
        hidden = forum_services.create_topic(self.secret, self.mod, "Mods only", "<p>x</p>").posts.get()
        self.assertEqual(self.report(self.alice, "post", hidden.pk).status_code, 404)
        self.assertEqual(self.report(self.alice, "nonsense", 1).status_code, 404)
        self.client.logout()
        response = self.client.post(f"/reports/new/post/{self.reply.pk}/", {"reason": "spam"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Report.objects.exists())

    def test_form_page_without_javascript(self):
        self.client.force_login(self.alice)
        page = self.client.get(f"/reports/new/post/{self.reply.pk}/")
        self.assertContains(page, "Spam or advertising")
        self.assertContains(page, "cheap watches")
        response = self.report(self.alice, "post", self.reply.pk, fetch=False)
        self.assertRedirects(response, self.reply.get_absolute_url(), fetch_redirect_response=False)
        self.assertTrue(Report.objects.exists())

    def test_fetch_gets_just_the_form(self):
        self.client.force_login(self.alice)
        response = self.client.get(f"/reports/new/post/{self.reply.pk}/", **FETCH)
        self.assertContains(response, "data-report-form")
        self.assertNotContains(response, "<html")

    def test_report_link_on_posts(self):
        self.client.force_login(self.alice)
        page = self.client.get(self.topic.get_absolute_url()).content.decode()
        self.assertIn(f"/reports/new/post/{self.reply.pk}/", page)
        self.assertNotIn(f"/reports/new/post/{self.topic.posts.first().pk}/", page)  # her own

    def test_report_private_message_only_by_participants(self):
        convo = Conversation.objects.create(title="Deal", starter=self.bob)
        Participant.objects.create(conversation=convo, user=self.bob)
        Participant.objects.create(conversation=convo, user=self.alice)
        message = Message.objects.create(conversation=convo, author=self.bob, content="<p>Send money</p>")
        self.assertEqual(self.report(self.carol, "message", message.pk).status_code, 404)
        self.assertTrue(self.report(self.alice, "message", message.pk).json()["ok"])
        report = Report.objects.get()
        self.assertEqual((report.kind, report.where), ("message", "Deal"))
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(f"/messages/{convo.pk}/"), f"/reports/new/message/{message.pk}/")

    def test_report_chat_line(self):
        line = ChatMessage.objects.create(user=self.bob, username="bob", content="rude words")
        self.assertTrue(self.report(self.alice, "chat", line.pk).json()["ok"])
        self.assertEqual(Report.objects.get().where, "the chatbox")
        ChatMessage.objects.filter(pk=line.pk).update(is_deleted=True)
        self.assertEqual(self.report(self.carol, "chat", line.pk).status_code, 404)

    # Alerting moderators --------------------------------------------------------

    def test_moderators_list(self):
        self.assertEqual(set(services.moderators()), {self.mod, self.boss})

    def test_moderators_get_pop_up_and_header_count(self):
        with mock.patch.object(services, "get_channel_layer") as layer, \
                self.captureOnCommitCallbacks(execute=True):
            layer.return_value.group_send = mock.AsyncMock()
            self.report(self.alice, "post", self.reply.pk)
        sent = layer.return_value.group_send.call_args_list
        self.assertEqual({c.args[0] for c in sent}, {f"user-{self.mod.pk}", f"user-{self.boss.pk}"})
        note = sent[0].args[1]["notification"]
        self.assertEqual((note["type"], note["username"], note["what"]), ("report", "alice", "post"))
        self.client.force_login(self.mod)
        self.assertContains(self.client.get("/"), 'Reports <span class="count">1</span>', html=False)
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get("/"), "/reports/\"")

    def test_moderators_get_a_bell_line_that_more_reports_add_to(self):
        from apps.notifications.models import Notification

        with self.captureOnCommitCallbacks(execute=True):
            self.report(self.alice, "post", self.reply.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.report(self.carol, "post", self.reply.pk, reason="abuse")
        note = Notification.objects.get(user=self.mod)
        self.assertEqual((note.kind, note.actor, note.text, note.where, note.count),
                         ("report", self.carol, "reported a post in", "Hello", 2))
        self.assertEqual(note.url, Report.objects.get().get_absolute_url())
        self.assertFalse(Notification.objects.filter(user__in=[self.alice, self.carol]).exists())

    # The queue ------------------------------------------------------------------------

    def test_queue_is_for_moderators(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get("/reports/").status_code, 403)
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(report.get_absolute_url()).status_code, 403)
        self.assertEqual(self.client.post(report.get_absolute_url(), {"action": "delete"}).status_code, 403)
        self.client.force_login(self.mod)
        self.assertContains(self.client.get("/reports/"), "cheap watches")
        self.assertContains(self.client.get(report.get_absolute_url()), "Spam or advertising")

    def mod_act(self, report, action, text=""):
        self.client.force_login(self.mod)
        return self.client.post(report.get_absolute_url(), {"action": action, "text": text})

    def test_dismiss_and_reopen(self):
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.mod_act(report, "dismiss", "Just a joke")
        report.refresh_from_db()
        self.assertEqual((report.status, report.closed_by), ("closed", self.mod))
        self.assertFalse(Post.objects.get(pk=self.reply.pk).is_hidden)
        self.assertIn("Just a joke", report.entries.last().text)
        self.client.force_login(self.mod)
        self.assertContains(self.client.get("/reports/?status=closed"), "cheap watches")
        self.mod_act(report, "reopen")
        report.refresh_from_db()
        self.assertTrue(report.is_open)
        # A new report on a closed item opens a fresh report.
        self.mod_act(report, "dismiss")
        self.report(self.carol, "post", self.reply.pk)
        self.assertEqual(Report.objects.filter(status="open").count(), 1)
        self.assertEqual(Report.objects.count(), 2)

    def test_comment(self):
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.mod_act(report, "comment", "Watching this one")
        self.assertTrue(report.entries.filter(kind="comment", text="Watching this one").exists())
        self.assertTrue(Report.objects.get().is_open)
        self.mod_act(report, "comment", "")
        self.assertEqual(report.entries.filter(kind="comment").count(), 1)

    def test_hide_post(self):
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.mod_act(report, "hide")
        self.assertTrue(Post.objects.get(pk=self.reply.pk).is_hidden)
        self.assertFalse(Report.objects.get().is_open)

    def test_delete_post_keeps_report_and_copy(self):
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.mod_act(report, "delete")
        self.assertFalse(Post.objects.filter(pk=self.reply.pk).exists())
        report.refresh_from_db()
        self.assertFalse(report.is_open)
        self.assertIsNone(report.post)
        self.client.force_login(self.mod)
        page = self.client.get(report.get_absolute_url())
        self.assertContains(page, "cheap watches")
        self.assertContains(page, "Deleted the post")

    def test_first_post_takes_topic_and_closes_its_other_reports(self):
        first = self.topic.posts.get(is_first_post=True)
        self.report(self.bob, "post", first.pk)
        self.report(self.alice, "post", self.reply.pk)
        first_report = Report.objects.get(post=first)
        self.mod_act(first_report, "delete")
        self.assertFalse(Topic.objects.filter(pk=self.topic.pk).exists())
        self.assertFalse(Report.objects.filter(status="open").exists())

    def test_hide_first_post_hides_topic(self):
        first = self.topic.posts.get(is_first_post=True)
        self.report(self.bob, "post", first.pk)
        self.mod_act(Report.objects.get(), "hide")
        self.assertTrue(Topic.objects.get(pk=self.topic.pk).is_hidden)

    def test_delete_chat_line_and_private_message(self):
        line = ChatMessage.objects.create(user=self.bob, username="bob", content="rude words")
        self.report(self.alice, "chat", line.pk)
        with mock.patch.object(services, "get_channel_layer") as layer, \
                self.captureOnCommitCallbacks(execute=True):
            layer.return_value.group_send = mock.AsyncMock()
            self.mod_act(Report.objects.get(kind="chat"), "delete")
        self.assertTrue(ChatMessage.objects.get(pk=line.pk).is_deleted)
        layer.return_value.group_send.assert_called_with("chatbox", {"type": "chat.deleted", "id": line.pk})

        convo = Conversation.objects.create(title="Deal", starter=self.bob)
        Participant.objects.create(conversation=convo, user=self.alice)
        message = Message.objects.create(conversation=convo, author=self.bob, content="<p>Send money</p>")
        self.report(self.alice, "message", message.pk)
        self.mod_act(Report.objects.get(kind="message"), "delete")
        self.assertFalse(Message.objects.filter(pk=message.pk).exists())

    def test_no_hide_for_closed_or_missing_items(self):
        self.report(self.alice, "post", self.reply.pk)
        report = Report.objects.get()
        self.assertIn("hide", services.available_actions(report))
        self.mod_act(report, "dismiss")
        response = self.mod_act(report, "hide")
        self.assertFalse(Post.objects.get(pk=self.reply.pk).is_hidden)
        self.assertEqual(response.status_code, 302)
