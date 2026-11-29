from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.donations.models import Campaign, DonationSettings, Payment, PaymentAdjustment
from apps.forums.models import Forum, ForumPermission, Post, Topic


class SupporterBadgeTests(TestCase):
    def setUp(self):
        DonationSettings.objects.create(pk=1, sandbox_checkout_enabled=True)
        guest = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        forum = Forum.objects.create(name="Forum")
        ForumPermission.objects.create(forum=forum, group=guest)
        self.user = User.objects.create_user("donor", password="password")
        self.topic = Topic.objects.create(forum=forum, title="Example", author=self.user)
        Post.objects.create(topic=self.topic, author=self.user, content="First", is_first_post=True)
        campaign = Campaign.objects.create(year=timezone.localdate().year, target_usd=Decimal("100"))
        self.payment = Payment.objects.create(
            campaign=campaign, user=self.user, paypal_id="capture", gross_usd=Decimal("10.00"),
            net_usd=Decimal("9.00"), status=Payment.COMPLETED,
        )

    def test_badge_requires_opt_in_and_verified_unrefunded_proceeds(self):
        self.assertNotContains(self.client.get(self.user.get_absolute_url()), "Sandbox supporter")
        self.user.show_supporter_badge = True
        self.user.save(update_fields=["show_supporter_badge"])
        self.assertContains(self.client.get(self.user.get_absolute_url()), "Sandbox supporter")
        self.assertContains(self.client.get(self.topic.get_absolute_url()), "Sandbox supporter")
        PaymentAdjustment.objects.create(payment=self.payment, paypal_id="refund", occurred_at=timezone.now())
        self.assertNotContains(self.client.get(self.user.get_absolute_url()), "Sandbox supporter")
        self.assertNotContains(self.client.get(self.topic.get_absolute_url()), "Sandbox supporter")

    def test_fully_refunded_or_unlinked_donations_are_not_badged(self):
        self.user.show_supporter_badge = True
        self.user.save(update_fields=["show_supporter_badge"])
        PaymentAdjustment.objects.create(
            payment=self.payment, paypal_id="refund", amount_usd=Decimal("-9.00"), occurred_at=timezone.now(),
        )
        self.assertNotContains(self.client.get(self.user.get_absolute_url()), "Sandbox supporter")
        PaymentAdjustment.objects.all().delete()
        self.payment.user = None
        self.payment.save(update_fields=["user"])
        self.assertNotContains(self.client.get(self.user.get_absolute_url()), "Sandbox supporter")

    def test_profile_preference_is_saved_by_member(self):
        self.client.force_login(self.user)
        response = self.client.post("/settings/profile/", {
            "email": "", "title": "", "signature": "", "about_me": "Test biography",
            "gender": "female", "theme": "", "show_supporter_badge": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.show_supporter_badge)
        self.assertEqual(self.user.gender, "female")
        profile = self.client.get(self.user.get_absolute_url())
        self.assertContains(profile, "Sandbox supporter")
        self.assertContains(profile, "Test biography")
        self.assertContains(profile, "Cadet")
        self.client.logout()
        self.assertContains(self.client.get(self.topic.get_absolute_url()), "Cadet")

    def test_topic_badge_queries_do_not_grow_per_post(self):
        self.user.show_supporter_badge = True
        self.user.save(update_fields=["show_supporter_badge"])
        with CaptureQueriesContext(connection) as first:
            self.client.get(self.topic.get_absolute_url())
        for index in range(5):
            Post.objects.create(topic=self.topic, author=self.user, content=str(index))
        with CaptureQueriesContext(connection) as many:
            response = self.client.get(self.topic.get_absolute_url())
        self.assertContains(response, "Sandbox supporter", count=6)
        count = lambda queries: sum("donations_payment" in query["sql"] for query in queries)
        self.assertEqual(count(first.captured_queries), count(many.captured_queries))
