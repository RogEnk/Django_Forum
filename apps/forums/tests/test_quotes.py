from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums import quotes
from apps.forums.forms import PostForm
from apps.forums.models import Forum, ForumPermission, Post, Topic
from apps.forums.templatetags.forum_tags import clean_html

IPB_QUOTE = (
    '<blockquote class="ipsQuote" data-ipsquote="" data-ipsquote-contentapp="forums" '
    'data-ipsquote-contentclass="forums_Topic" data-ipsquote-contentcommentid="{pid}" '
    'data-ipsquote-contentid="7" data-ipsquote-contenttype="forums" data-ipsquote-timestamp="1500000000" '
    'data-ipsquote-userid="3" data-ipsquote-username="Bob">\n\t<div class="ipsQuote_citation">\n\t\tBob said:\n\t</div>\n\n'
    '\t<div class="ipsQuote_contents">\n\t\t<p>Wheels up</p>\n\t</div>\n</blockquote><p>Agreed</p>'
)


class QuoteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members")
        cls.forum = Forum.objects.create(name="Chat")
        cls.staff = Forum.objects.create(name="Staff")
        ForumPermission.objects.create(forum=cls.forum, group=cls.members, can_start_topics=True, can_reply=True)
        readers = MemberGroup.objects.create(name="Readers")
        ForumPermission.objects.create(forum=cls.forum, group=readers)
        cls.reader = User.objects.create_user("reader", "r@example.com", "x", primary_group=readers)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=cls.members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=cls.members)
        cls.topic = Topic.objects.create(forum=cls.forum, title="Hangar", author=cls.bob)
        cls.post = Post.objects.create(
            topic=cls.topic, author=cls.bob, is_first_post=True,
            content='<blockquote><p>older</p></blockquote><p>Bob\'s <b>words</b></p>',
        )
        secret = Topic.objects.create(forum=cls.staff, title="Staff only", author=cls.bob)
        cls.secret = Post.objects.create(topic=secret, author=cls.bob, is_first_post=True, content="<p>s</p>")

    def test_imported_quote_gets_citation_with_date_and_link(self):
        html = clean_html(IPB_QUOTE.format(pid=self.post.pk))
        self.assertIn(f'<a href="/post/{self.post.pk}/" title="Go to the quoted post">On Jul 14, 2017, Bob said:</a>', html)
        self.assertNotIn("ipsQuote_citation", html)
        self.assertIn("<p>Wheels up</p>", html)
        self.assertEqual(html.count("said:"), 1)

    def test_quote_without_post_id_or_from_messages_has_no_link(self):
        html = clean_html('<blockquote data-ipsquote-username="Carol"><p>hi</p></blockquote>')
        self.assertIn('<div class="quote-citation">Carol said:</div>', html)
        message = IPB_QUOTE.format(pid=5).replace('contentapp="forums"', 'contentapp="core"')
        self.assertNotIn("<a href", clean_html(message).split("</div>")[0])

    def test_plain_blockquote_left_alone(self):
        self.assertNotIn("quote-citation", clean_html("<blockquote><p>just a quote</p></blockquote>"))

    def test_quote_attributes_survive_saving(self):
        form = PostForm({"content": IPB_QUOTE.format(pid=self.post.pk)})
        self.assertTrue(form.is_valid())
        saved = form.cleaned_data["content"]
        self.assertIn(f'data-ipsquote-contentcommentid="{self.post.pk}"', saved)
        self.assertIn('data-ipsquote-username="Bob"', saved)
        self.assertIn('data-ipsquote-userid="3"', saved)

    def test_quote_endpoint_drops_nested_quotes(self):
        self.client.force_login(self.alice)
        data = self.client.get(f"/post/{self.post.pk}/quote/").json()
        self.assertEqual(data["username"], "bob")
        self.assertEqual(data["contentcommentid"], self.post.pk)
        self.assertEqual(data["userid"], self.bob.pk)
        self.assertEqual(data["html"], "<p>Bob's <b>words</b></p>")

    def test_quote_endpoint_and_link_respect_permissions(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(f"/post/{self.secret.pk}/quote/").status_code, 404)
        self.assertEqual(self.client.get(f"/post/{self.secret.pk}/").status_code, 404)
        Post.objects.filter(pk=self.post.pk).update(is_hidden=True)
        self.assertEqual(self.client.get(f"/post/{self.post.pk}/quote/").status_code, 404)

    def test_post_link_goes_to_the_post(self):
        self.client.force_login(self.reader)
        response = self.client.get(f"/post/{self.post.pk}/")
        self.assertRedirects(response, self.post.get_absolute_url(), fetch_redirect_response=False)

    def test_topic_shows_quote_buttons_to_repliers_only(self):
        url = self.topic.get_absolute_url()
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(url), "data-multiquote=")
        self.client.force_login(self.alice)
        response = self.client.get(url)
        self.assertContains(response, f'data-quote="{self.post.pk}"')
        self.assertContains(response, f'data-multiquote="{self.post.pk}"')
        self.assertContains(response, "js/quotes.js")

    def test_without_quotes_strips_nested(self):
        html = "<blockquote><blockquote><p>a</p></blockquote><p>b</p></blockquote><p>mine</p>"
        self.assertEqual(quotes.without_quotes(html), "<p>mine</p>")
