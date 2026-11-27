from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums import permissions
from apps.forums.models import Forum, ForumPermission


class PermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.members = MemberGroup.objects.create(name="Members")
        cls.vip = MemberGroup.objects.create(name="VIP")
        cls.admins = MemberGroup.objects.create(name="Admins", is_admin=True)
        cls.public = Forum.objects.create(name="Public")
        cls.secret = Forum.objects.create(name="Secret")
        ForumPermission.objects.create(forum=cls.public, group=cls.guests)
        ForumPermission.objects.create(
            forum=cls.public, group=cls.members, can_start_topics=True, can_reply=True
        )
        ForumPermission.objects.create(forum=cls.secret, group=cls.vip, can_reply=True)
        cls.member = User.objects.create(username="m", primary_group=cls.members)
        cls.vip_member = User.objects.create(username="v", primary_group=cls.members)
        cls.vip_member.secondary_groups.add(cls.vip)
        cls.admin = User.objects.create(username="a", primary_group=cls.admins)

    def test_guest_can_read_public_but_not_post(self):
        guest = AnonymousUser()
        self.assertTrue(permissions.can(guest, "read", self.public))
        self.assertFalse(permissions.can(guest, "reply", self.public))
        self.assertFalse(permissions.can(guest, "view", self.secret))

    def test_member_rights_come_from_primary_group(self):
        self.assertTrue(permissions.can(self.member, "start_topics", self.public))
        self.assertFalse(permissions.can(self.member, "view", self.secret))

    def test_secondary_group_adds_access(self):
        self.assertTrue(permissions.can(self.vip_member, "reply", self.secret))
        self.assertEqual(
            set(permissions.forums_where(self.vip_member, "view")), {self.public, self.secret}
        )

    def test_admin_group_can_do_everything(self):
        self.assertTrue(permissions.can(self.admin, "reply", self.secret))
        self.assertEqual(permissions.forums_where(self.admin, "view").count(), 2)

    def test_unknown_action_rejected(self):
        with self.assertRaises(ValueError):
            permissions.can(self.member, "fly", self.public)
