from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission


class CollapsedCategoryTests(TestCase):
    def setUp(self):
        members = MemberGroup.objects.create(name="Members")
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        self.category = Forum.objects.create(name="General", is_category=True)
        self.other = Forum.objects.create(name="Flying", is_category=True)
        self.secret = Forum.objects.create(name="Staff", is_category=True)
        for forum in (self.category, self.other):
            ForumPermission.objects.create(forum=forum, group=members)
            ForumPermission.objects.create(forum=forum, group=guests)
        self.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=members)

    def collapse(self, forum, collapsed=True, client=None):
        return (client or self.client).post(
            "/collapse/", {"forum": forum.pk, "collapsed": "1" if collapsed else "0"}, HTTP_X_REQUESTED_WITH="fetch"
        )

    def assertOpen(self, html, forum, is_open):
        tag = f'data-forum="{forum.pk}" open>' if is_open else f'data-forum="{forum.pk}">'
        self.assertIn(tag, html)

    def test_member_choice_is_saved_and_follows_them_to_another_device(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.collapse(self.category).status_code, 204)
        self.assertEqual(list(self.alice.collapsed_forums.all()), [self.category])

        other_device = self.client_class()
        other_device.force_login(self.alice)
        html = other_device.get("/").content.decode()
        self.assertOpen(html, self.category, False)
        self.assertOpen(html, self.other, True)

        self.collapse(self.category, False, client=other_device)
        self.assertFalse(self.alice.collapsed_forums.exists())
        self.assertOpen(self.client.get("/").content.decode(), self.category, True)

    def test_guest_choice_is_kept_in_a_cookie(self):
        self.collapse(self.category)
        self.collapse(self.other)
        self.assertEqual(self.client.cookies["collapsed"].value, f"{self.category.pk}.{self.other.pk}")
        self.collapse(self.category, False)
        self.assertEqual(self.client.cookies["collapsed"].value, str(self.other.pk))
        self.assertFalse(Forum.collapsed_by.through.objects.exists())

    def test_guest_cookie_closes_categories_on_the_index(self):
        self.client.cookies["collapsed"] = f"{self.other.pk}.junk"
        html = self.client.get("/").content.decode()
        self.assertOpen(html, self.other, False)
        self.assertOpen(html, self.category, True)

    def test_hidden_forum_and_get_are_refused(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.collapse(self.secret).status_code, 404)
        self.assertEqual(self.client.get("/collapse/").status_code, 403)
        self.assertFalse(self.alice.collapsed_forums.exists())
