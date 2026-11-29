from django.test import TestCase

from apps.accounts import ranks
from apps.accounts.models import MemberGroup, Rank, RankSet, ReputationLevel, User
from apps.forums.models import Forum, ForumPermission, Post, PostReaction, Reaction, Topic


class RankTests(TestCase):
    def test_rank_by_post_count_and_override(self):
        member = User.objects.create_user("ann", post_count=0)
        ranks.annotate([member])
        self.assertEqual(member.rank.title, "Cadet")
        member.post_count = 520
        ranks.annotate([member])
        self.assertEqual(member.rank.title, "Captain")
        self.assertTrue(member.rank.icon_url.endswith("img/ranks/bars-2.svg"))
        member.rank_override = Rank.objects.get(title="General")
        ranks.annotate([member])
        self.assertEqual(member.rank.title, "General")

    def test_rank_theme_in_use(self):
        self.assertEqual(RankSet.objects.get(is_active=True).name, "Military")
        self.assertEqual(RankSet.objects.count(), 6)
        kings = RankSet.objects.get(name="Peasant to Monarch")
        kings.is_active = True
        kings.save()
        self.assertEqual(list(RankSet.objects.filter(is_active=True)), [kings])
        member = User.objects.create_user("ann", post_count=120)
        ranks.annotate([member])
        self.assertEqual(member.rank.title, "Knight")
        self.assertTrue(member.rank.icon_url.endswith("noto/2694-fe0f.png"))
        member.post_count = 10000
        for gender, title in (("", "Monarch"), ("female", "Queen"), ("male", "King")):
            member.gender = gender
            ranks.annotate([member])
            self.assertEqual(member.rank_title, title)
        member.rank_override = Rank.objects.get(title="General")  # from another theme
        ranks.annotate([member])
        self.assertEqual(member.rank.title, "General")

    def test_every_rank_icon_exists(self):
        from django.contrib.staticfiles import finders

        for rank in Rank.objects.all():
            path = f"img/ranks/{rank.insignia}.svg" if rank.insignia else f"noto/{rank.emoji}.png"
            self.assertTrue(finders.find(path), f"{rank}: {path}")


class ReputationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.levels = list(ReputationLevel.objects.all())

    def rep(self, points):
        return ranks.reputation_for(points, self.levels)

    def test_neutral(self):
        rep = self.rep(0)
        self.assertEqual((rep.name, rep.sign, rep.level, rep.is_top), ("Neutral", "", 0, False))
        self.assertEqual(rep.cells, [False] * 5)
        self.assertEqual(self.rep(9).name, "Neutral")
        self.assertEqual(self.rep(-4).sign, "")

    def test_positive_levels_and_crown(self):
        rep = self.rep(160)
        self.assertEqual((rep.name, rep.sign, rep.level, rep.is_top), ("Respected", "plus", 3, False))
        self.assertEqual(rep.cells, [True, True, True, False, False])
        top = self.rep(2500)
        self.assertEqual((top.name, top.is_top, top.level), ("Ace of Aces", True, 5))

    def test_negative_levels_and_evil_bar(self):
        rep = self.rep(-20)
        self.assertEqual((rep.name, rep.sign, rep.level), ("Disliked", "minus", 2))
        bottom = self.rep(-1000)
        self.assertEqual((bottom.name, bottom.sign, bottom.is_top), ("Nemesis", "minus", True))


class ReputationOnPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        forum = Forum.objects.create(name="Chat")
        for group in (members, guests):
            ForumPermission.objects.create(forum=forum, group=group)
        cls.alice = User.objects.create_user("alice", primary_group=members, post_count=60)
        voters = [User.objects.create_user(f"v{i}", primary_group=members) for i in range(14)]
        cls.topic = Topic.objects.create(forum=forum, title="Hi", author=cls.alice)
        post = Post.objects.create(topic=cls.topic, author=cls.alice, is_first_post=True, content="<p>hi</p>")
        like, sad, dislike = (Reaction.objects.get(name=n) for n in ("Like", "Sad", "Dislike"))
        for voter in voters[:12]:
            PostReaction.objects.create(post=post, user=voter, reaction=like)
        PostReaction.objects.create(post=post, user=voters[12], reaction=sad)
        PostReaction.objects.create(post=post, user=voters[13], reaction=dislike)

    def test_points_are_net_values(self):
        self.assertEqual(ranks.reputation_points([self.alice.pk]), {self.alice.pk: 11})

    def test_topic_and_profile_show_rank_and_bar(self):
        for url in (self.topic.get_absolute_url(), self.alice.get_absolute_url()):
            response = self.client.get(url)
            self.assertContains(response, "Sergeant")
            self.assertContains(response, 'class="rep rep-plus"')
            self.assertContains(response, "Noticed <b>+11</b>")


class ForumReputationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.chat = Forum.objects.create(name="Chat")
        cls.roast = Forum.objects.create(name="Roast Zone", allow_negative_reactions=True, separate_reputation=True)
        for forum in (cls.chat, cls.roast):
            for group in (members, guests):
                ForumPermission.objects.create(forum=forum, group=group)
        cls.alice = User.objects.create_user("alice", primary_group=members)
        cls.bob = User.objects.create_user("bob", primary_group=members)
        cls.voters = [User.objects.create_user(f"v{i}", primary_group=members) for i in range(20)]
        cls.chat_topic = Topic.objects.create(forum=cls.chat, title="Hi", author=cls.alice)
        cls.chat_post = Post.objects.create(topic=cls.chat_topic, author=cls.alice, is_first_post=True, content="<p>hi</p>")
        cls.roast_topic = Topic.objects.create(forum=cls.roast, title="Roast", author=cls.alice)
        cls.roast_post = Post.objects.create(topic=cls.roast_topic, author=cls.alice, is_first_post=True, content="<p>r</p>")
        cls.like, cls.dislike = Reaction.objects.get(name="Like"), Reaction.objects.get(name="Dislike")
        for voter in cls.voters[:12]:
            PostReaction.objects.create(post=cls.chat_post, user=voter, reaction=cls.like)
        for voter in cls.voters:
            PostReaction.objects.create(post=cls.roast_post, user=voter, reaction=cls.dislike)

    def test_separate_forum_reputation_stays_there(self):
        self.assertEqual(ranks.reputation_points([self.alice.pk]), {self.alice.pk: 12})
        self.assertEqual(ranks.reputation_points([self.alice.pk], self.roast), {self.alice.pk: -20})
        self.assertEqual(ranks.reputation_points([self.alice.pk], self.chat), {self.alice.pk: 12})

    def test_pages_show_the_right_bar(self):
        response = self.client.get(self.roast_topic.get_absolute_url())
        self.assertContains(response, "In Roast Zone")
        self.assertContains(response, "Disliked <b>-20</b>")
        response = self.client.get(self.chat_topic.get_absolute_url())
        self.assertContains(response, "Noticed <b>+12</b>")
        self.assertNotContains(response, "In Chat")

    def test_toggle_makes_it_count_site_wide(self):
        Forum.objects.filter(pk=self.roast.pk).update(separate_reputation=False)
        self.assertEqual(ranks.reputation_points([self.alice.pk]), {self.alice.pk: -8})

    def test_negative_reactions_only_where_allowed(self):
        self.client.force_login(self.bob)
        url = f"/post/{self.chat_post.pk}/react/"
        self.assertEqual(self.client.post(url, {"reaction": self.dislike.pk}).status_code, 403)
        page = self.client.get(self.chat_topic.get_absolute_url())
        self.assertNotContains(page, 'title="Dislike"')
        url = f"/post/{self.roast_post.pk}/react/"
        self.assertEqual(self.client.post(url, {"reaction": self.dislike.pk}).status_code, 302)
