from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, PostReaction, Reaction, Topic


class MemberListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guests = MemberGroup.objects.create(name="Guests", is_guest_group=True, can_view_members=False)
        cls.members = MemberGroup.objects.create(name="Members", is_default=True)
        cls.mods = MemberGroup.objects.create(name="Moderators", is_moderator=True)
        now = timezone.now()
        cls.ann = User.objects.create_user(
            "Ann", primary_group=cls.members, post_count=5,
            date_joined=now - timedelta(days=900), last_activity=now - timedelta(hours=2),
        )
        cls.bob = User.objects.create_user(
            "bob", primary_group=cls.members, post_count=250,
            date_joined=now - timedelta(days=3), last_activity=now - timedelta(days=400),
        )
        cls.cy = User.objects.create_user(
            "Cy", primary_group=cls.members, post_count=40, date_joined=now - timedelta(days=60),
        )
        cls.cy.secondary_groups.add(cls.mods)
        User.objects.create_user("Gone", primary_group=cls.members, is_active=False)
        forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=forum, group=cls.members)
        like = Reaction.objects.get(name="Like")
        topic = Topic.objects.create(forum=forum, title="Hi", author=cls.ann)
        post = Post.objects.create(topic=topic, author=cls.ann, is_first_post=True, content="<p>hi</p>")
        for voter in (cls.bob, cls.cy):
            PostReaction.objects.create(post=post, user=voter, reaction=like)
        PostReaction.objects.create(post=post, user=cls.ann, reaction=like)  # own post: doesn't count

    def names(self, query=""):
        self.client.force_login(self.ann)
        response = self.client.get(f"/members/{query}")
        self.assertEqual(response.status_code, 200)
        return [m.username for m in response.context["page"]]

    def test_guests_are_sent_to_sign_in_unless_their_group_allows(self):
        response = self.client.get("/members/")
        self.assertRedirects(response, "/login/?next=/members/", fetch_redirect_response=False)
        self.assertNotContains(self.client.get("/register/"), 'href="/members/"')
        self.guests.can_view_members = True
        self.guests.save()
        response = self.client.get("/members/")
        self.assertContains(response, "Ann")
        self.assertContains(response, 'href="/members/"')

    def test_groups_without_permission_get_forbidden(self):
        self.members.can_view_members = False
        self.members.save()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get("/members/").status_code, 403)
        self.client.force_login(self.cy)  # a secondary group still allows it
        self.assertEqual(self.client.get("/members/").status_code, 200)

    def test_default_lists_active_members_by_name_with_rank_and_bar(self):
        self.assertEqual(self.names(), ["Ann", "bob", "Cy"])
        response = self.client.get("/members/")
        self.assertContains(response, self.ann.get_absolute_url())
        self.assertContains(response, "Cadet")
        self.assertContains(response, 'class="rep')
        self.assertContains(response, 'class="active">Members</a>')

    def test_search_and_filters(self):
        self.assertEqual(self.names("?q=B"), ["bob"])
        self.assertEqual(self.names(f"?group={self.mods.pk}"), ["Cy"])
        self.assertEqual(self.names(f"?group={self.members.pk}"), ["Ann", "bob", "Cy"])
        self.assertEqual(self.names("?joined=7"), ["bob"])
        self.assertEqual(self.names("?active=1"), ["Ann"])
        self.assertEqual(self.names("?active=over365"), ["bob", "Cy"])
        self.assertEqual(self.names("?posts=100"), ["bob"])
        self.assertEqual(self.names(f"?group={self.guests.pk}&joined=bad&sort=nonsense"), ["Ann", "bob", "Cy"])

    def test_sorting(self):
        self.assertEqual(self.names("?sort=-name"), ["Cy", "bob", "Ann"])
        self.assertEqual(self.names("?sort=-posts"), ["bob", "Cy", "Ann"])
        self.assertEqual(self.names("?sort=-joined"), ["bob", "Cy", "Ann"])
        self.assertEqual(self.names("?sort=joined"), ["Ann", "Cy", "bob"])
        self.assertEqual(self.names("?sort=-active"), ["Ann", "bob", "Cy"])
        self.assertEqual(self.names("?sort=-reputation"), ["Ann", "bob", "Cy"])
        self.assertEqual(self.names("?sort=reputation"), ["bob", "Cy", "Ann"])

    def test_pages_keep_the_filters(self):
        for i in range(35):
            User.objects.create_user(f"zed{i:02d}", primary_group=self.members, post_count=1)
        self.client.force_login(self.ann)
        response = self.client.get("/members/?q=zed&sort=-name")
        self.assertEqual(response.context["page"].paginator.count, 35)
        self.assertContains(response, "?q=zed&amp;sort=-name&amp;page=2")
