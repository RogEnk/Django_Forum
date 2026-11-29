from asgiref.sync import sync_to_async
from django.test import Client, TestCase, TransactionTestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.mentions import mentioned_ids
from apps.forums.models import Forum, ForumPermission, Mention, Post, Topic

from .test_notifications import communicator


def link(user, text=None):
    return f'<a href="{user.get_absolute_url()}">{text or "@" + user.username}</a>'


class MentionSetup:
    def make(self):
        members = MemberGroup.objects.create(name="Members")
        outsiders = MemberGroup.objects.create(name="Outsiders")
        self.forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=self.forum, group=members, can_reply=True)
        self.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=members)
        self.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=members)
        self.carol = User.objects.create_user("carol", "c@example.com", "pw", primary_group=outsiders)
        self.topic = Topic.objects.create(forum=self.forum, title="Jokes", author=self.alice)
        Post.objects.create(topic=self.topic, author=self.alice, is_first_post=True, content="<p>joke</p>")

    def reply(self, user, html):
        client = Client()
        client.force_login(user)
        return client.post(f"/topic/{self.topic.pk}/reply/", {"content": html})


class PostMentionTests(MentionSetup, TestCase):
    def setUp(self):
        self.make()

    def test_finds_profile_links_starting_with_at(self):
        html = f"<p>{link(self.bob)} {link(self.bob)} {link(self.carol, 'carol')} {link(self.alice)}</p>"
        self.assertEqual(mentioned_ids(html), [self.bob.pk, self.alice.pk])

    def test_reply_mentions_members_who_can_read_it_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.reply(self.alice, f"<p>hi {link(self.bob)} {link(self.carol)} {link(self.alice)}</p>")
        mention = Mention.objects.get()  # not carol (can't read it), not alice herself
        self.assertEqual((mention.user, mention.by_name, mention.where), (self.bob, "alice", "Jokes"))
        post = Post.objects.latest("pk")
        self.assertEqual(mention.url, post.get_absolute_url())
        # Editing the post only tells members newly added.
        client = Client()
        client.force_login(self.alice)
        dave = User.objects.create_user("dave", "d@example.com", "pw", primary_group=self.bob.primary_group)
        with self.captureOnCommitCallbacks(execute=True):
            client.post(f"/post/{post.pk}/edit/", {"content": f"<p>{link(self.bob)} {link(dave)}</p>"})
        self.assertEqual(sorted(Mention.objects.values_list("user__username", flat=True)), ["bob", "dave"])

    def test_missed_mentions_pop_up_on_next_visit(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.reply(self.alice, f"<p>{link(self.bob)}</p>")
        self.client.force_login(self.bob)
        page = self.client.get("/").content.decode()
        self.assertIn('"type": "mention"', page)
        self.assertFalse(Mention.objects.filter(seen=False).exists())
        self.assertNotIn('"type": "mention"', self.client.get("/").content.decode())


class LiveMentionTests(MentionSetup, TransactionTestCase):
    def setUp(self):
        self.make()

    async def test_mentioned_member_gets_pop_up(self):
        bob = communicator(self.bob)
        self.assertTrue((await bob.connect())[0])
        await sync_to_async(self.reply)(self.alice, f"<p>{link(self.bob)}</p>")
        note = await bob.receive_json_from()
        self.assertEqual((note["type"], note["username"], note["where"]), ("mention", "alice", "Jokes"))
        self.assertFalse(await sync_to_async(Mention.objects.filter(seen=False).exists)())
        await bob.disconnect()
