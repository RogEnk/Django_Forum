from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.chat.mentions import find_mentions
from apps.forums.templatetags.forum_tags import clean_html


class MentionLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        group = MemberGroup.objects.create(name="Members")
        cls.alice = User.objects.create(username="Alice", primary_group=group)
        cls.albert = User.objects.create(username="Albert Ross")
        User.objects.create(username="Alvin", is_active=False)
        User.objects.create(username="Bob")

    def names(self, typed):
        self.client.force_login(self.alice)
        response = self.client.get("/members/lookup/", {"q": typed})
        self.assertEqual(response.status_code, 200)
        return response.json()["members"]

    def test_suggests_active_members_but_not_yourself(self):
        found = self.names("al")
        self.assertEqual([m["name"] for m in found], ["Albert Ross"])
        self.assertEqual(found[0]["url"], self.albert.get_absolute_url())
        self.assertEqual([m["name"] for m in self.names("")], [])

    def test_needs_sign_in(self):
        self.assertEqual(self.client.get("/members/lookup/", {"q": "al"}).status_code, 302)

    def test_editor_and_chatbox_load_mentions(self):
        self.client.force_login(self.alice)
        page = self.client.get("/")
        self.assertContains(page, 'data-lookup="/members/lookup/"')
        self.assertContains(page, "data-mentions")


class ChatMentionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bob = User.objects.create(username="Bob")
        cls.bob_smith = User.objects.create(username="Bob Smith")
        User.objects.create(username="Gone", is_active=False)

    def test_longest_name_wins_and_case_is_ignored(self):
        found = find_mentions("hi @bob smith and @Bob, and @Bobby, @Gone, mail@Bob.com")
        self.assertEqual([m["name"] for m in found], ["Bob Smith", "Bob"])
        self.assertEqual(found[1]["url"], self.bob.get_absolute_url())

    def test_no_at_no_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(find_mentions("hello all"), [])


class MentionRenderTests(TestCase):
    def test_profile_links_starting_with_at_are_marked(self):
        html = str(clean_html(
            '<p><a href="/members/5-bob/">@Bob</a> <a href="https://x.test/forums/profile/3-sam/">@Sam</a> '
            '<a href="/members/5-bob/">Bob</a> <a href="/topic/5-x/">@x</a></p>'
        ))
        self.assertEqual(html.count('class="mention"'), 2)
        self.assertIn('<a href="/members/5-bob/" rel="noopener noreferrer nofollow">Bob</a>', html)


class AboutMeTests(TestCase):
    def test_profile_shows_about_me_and_member_can_edit_it(self):
        user = User.objects.create_user("pat", "p@example.com", "pw")
        self.client.force_login(user)
        self.assertNotContains(self.client.get(user.get_absolute_url()), 'id="about"')
        self.client.post("/settings/profile/", {
            "email": "p@example.com", "about_me": "<p>Hi <script>x</script>there</p>", "theme": "",
        })
        user.refresh_from_db()
        self.assertEqual(user.about_me, "<p>Hi there</p>")
        page = self.client.get(user.get_absolute_url())
        self.assertContains(page, 'id="about"')
        self.assertContains(page, "Hi there")

    def test_chat_avatar_goes_to_about_me_when_there_is_one(self):
        from apps.chat.models import ChatMessage

        user = User.objects.create(username="pat")
        message = ChatMessage.objects.create(user=user, username="pat", content="hi")
        self.assertEqual(message.as_dict()["profile"], user.get_absolute_url())
        user.about_me = "<p>me</p>"
        user.save()
        self.assertEqual(ChatMessage.objects.get().as_dict()["profile"], user.get_absolute_url() + "#about")
