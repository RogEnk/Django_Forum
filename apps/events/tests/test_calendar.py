import datetime
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.events import calendar_data
from apps.events.models import Event
from apps.pages.models import SidebarBlock

TODAY = datetime.date(2026, 12, 14)


def at(day, hour=0):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour)))


@mock.patch("apps.events.calendar_data.today", lambda: TODAY)
class CalendarTests(TestCase):
    def setUp(self):
        self.members = MemberGroup.objects.create(name="Members")
        self.planners = MemberGroup.objects.create(name="Planners", can_post_events=True)
        self.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=self.members,
                                              birthday_day=14, birthday_month=12, birthday_year=1970)
        self.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=self.planners,
                                            birthday_day=20, birthday_month=12)
        User.objects.create_user("carol", "c@example.com", "x", birthday_day=3, birthday_month=12)
        self.leap = User.objects.create_user("leap", "l@example.com", "x", birthday_day=29, birthday_month=2)
        Event.objects.create(title="Game night", start=at(TODAY, 20), author=self.bob)
        Event.objects.create(title="Founding day", start=at(datetime.date(2006, 12, 16)), all_day=True,
                             repeats_yearly=True)
        Event.objects.create(title="Long ago", start=at(datetime.date(2020, 12, 15)), all_day=True)

    def test_birthdays(self):
        self.assertEqual([m.username for m in calendar_data.birthdays_on(TODAY)], ["alice"])
        self.assertEqual(self.alice.age_on(TODAY), 56)
        self.assertEqual(sorted(calendar_data.birthdays_in_month(2026, 12)), [3, 14, 20])
        # 29 February birthdays show on the 28th in other years.
        self.assertIn(self.leap, calendar_data.birthdays_on(datetime.date(2027, 2, 28)))

    def test_upcoming_events_include_yearly_repeats(self):
        titles = [e.title for _, _, e in calendar_data.upcoming_events()]
        self.assertEqual(titles, ["Game night", "Founding day"])

    def test_month_page(self):
        html = self.client.get("/calendar/2026/12/").content.decode()
        self.assertIn("December 2026", html)
        self.assertIn("Game night", html)
        self.assertIn("Founding day", html)
        self.assertIn("🎂 alice", html)
        self.assertNotIn("Long ago", html)
        self.assertEqual(self.client.get("/calendar/2026/13/").status_code, 404)

    def test_only_allowed_groups_add_events(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get("/calendar/event/new/").status_code, 403)
        self.client.force_login(self.bob)
        response = self.client.post("/calendar/event/new/", {
            "title": "Meet-up", "start_date": "2026-12-28", "start_time": "19:30",
            "description": "<p>Hi</p><script>x</script>",
        })
        event = Event.objects.get(title="Meet-up")
        self.assertRedirects(response, event.get_absolute_url())
        self.assertNotIn("script", event.description)
        self.assertEqual(event.local_start().hour, 19)
        self.assertFalse(event.all_day)
        # Old IPB links without the slug redirect.
        self.assertRedirects(self.client.get(f"/calendar/event/{event.pk}/"), event.get_absolute_url(),
                             status_code=301)

    def test_sidebar_blocks(self):
        for kind in ("birthdays_today", "birthdays_month", "upcoming_events"):
            SidebarBlock.objects.create(title=kind.replace("_", " ").title(), kind=kind)
        html = self.client.get("/").content.decode()
        self.assertIn("Birthdays Today", html)
        self.assertIn('alice</a> <span class="muted">(56)</span>', html)
        self.assertIn(">bob</a>", html)  # still to come this month
        self.assertNotIn(">carol</a>", html)  # already passed
        self.assertIn("Game night", html)

    def test_profile_birthday(self):
        self.client.force_login(self.bob)
        response = self.client.post("/settings/profile/", {"email": "b@example.com", "birthday_day": "31",
                                                       "birthday_month": "2"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("doesn", response.content.decode())
