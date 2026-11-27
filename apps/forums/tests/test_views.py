from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, Topic
from apps.forums.templatetags.forum_tags import sanitize


class ViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.category = Forum.objects.create(name="General", is_category=True)
        cls.forum = Forum.objects.create(name="Chat", parent=cls.category)
        cls.hidden = Forum.objects.create(name="Staff", parent=cls.category)
        ForumPermission.objects.create(forum=cls.category, group=guests)
        ForumPermission.objects.create(forum=cls.forum, group=guests)
        author = User.objects.create(username="alice")
        cls.topic = Topic.objects.create(forum=cls.forum, title="Hello world", author=author)
        Post.objects.create(
            topic=cls.topic, author=author, is_first_post=True,
            content='<p>Hi <script>alert(1)</script><b>there</b></p>',
        )
        cls.staff_topic = Topic.objects.create(forum=cls.hidden, title="Secret plans")

    def test_index_lists_visible_forums_only(self):
        response = self.client.get("/")
        self.assertContains(response, "Chat")
        self.assertNotContains(response, "Staff")
        self.assertContains(response, 'id="chatbox"')

    def test_topic_renders_sanitised_html(self):
        response = self.client.get(self.topic.get_absolute_url())
        self.assertContains(response, "<b>there</b>", html=False)
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertEqual(self.topic.author_name, "alice")

    def test_hidden_forum_and_topic_are_404(self):
        self.assertEqual(self.client.get(self.hidden.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(self.staff_topic.get_absolute_url()).status_code, 404)

    def test_sanitize_filters_iframes(self):
        self.assertIn("youtube.com/embed", sanitize('<iframe src="https://www.youtube.com/embed/x"></iframe>'))
        self.assertNotIn("evil", sanitize('<iframe src="https://evil.example/x"></iframe>'))
        self.assertNotIn("javascript", sanitize('<a href="javascript:alert(1)">x</a>'))


class LiteYouTubeTests(TestCase):
    def render(self, html):
        from apps.forums.templatetags.forum_tags import clean_html

        return str(clean_html(html))

    def test_ipb_embed_becomes_light_player(self):
        html = self.render(
            '<div class="ipsEmbeddedVideo"><div><iframe allowfullscreen="true" height="270" width="480" '
            'src="https://www.youtube.com/embed/dQw4w9WgXcQ?feature=oembed&start=42"></iframe></div></div>'
        )
        self.assertIn('data-yt="dQw4w9WgXcQ" data-start="42"', html)
        self.assertIn("i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg", html)
        self.assertNotIn("<iframe", html)

    def test_lazy_loaded_embed(self):
        html = self.render('<iframe src="about:blank" data-embed-src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>')
        self.assertIn('data-yt="dQw4w9WgXcQ"', html)

    def test_lone_link_becomes_player_but_inline_link_stays(self):
        lone = self.render('<p><a href="https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30">https://www.youtube.com/watch?v=dQw4w9WgXcQ</a></p>')
        self.assertIn('data-start="30"', lone)
        inline = self.render('<p>see <a href="https://youtu.be/dQw4w9WgXcQ">this</a> ok</p>')
        self.assertNotIn("yt-lite", inline)

    def test_other_iframes_and_bad_ids_are_dropped(self):
        self.assertNotIn("evil", self.render('<iframe data-embed-src="https://evil.example/x"></iframe>'))
        self.assertNotIn("yt-lite", self.render('<iframe src="https://www.youtube.com/embed/x&quot;onload"></iframe>'))


class SignatureImageTests(TestCase):
    def render(self, html):
        from apps.forums.templatetags.forum_tags import clean_signature

        return str(clean_signature(html))

    def test_image_addresses_become_pictures(self):
        html = self.render(
            "<p>/media/ipb/gallery/g.png</p>"
            '<p><a href="https://old-forum.example.com/sigs/steam.gif">https://old-forum.example.com/sigs/steam.gif</a></p>'
        )
        self.assertIn('<img src="/media/ipb/gallery/g.png"', html)
        self.assertIn('<img src="https://old-forum.example.com/sigs/steam.gif"', html)
        self.assertNotIn("<a ", html)

    def test_other_links_and_text_stay(self):
        html = self.render('<p><a href="http://www.7-zip.org/">Get 7-Zip</a> see http://x.com/page</p>')
        self.assertIn('<a href="http://www.7-zip.org/"', html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<img", self.render('<p>javascript:alert(1).png "onerror=x.png</p>'))

    def test_http_images_are_upgraded(self):
        html = self.render('<p><img src="http://img.photobucket.com/a.gif"> http://x.com/b.png</p>')
        self.assertIn('src="https://img.photobucket.com/a.gif"', html)
        self.assertIn('src="https://x.com/b.png"', html)


class HealthCheckTests(TestCase):
    def test_healthz(self):
        response = self.client.get("/healthz", HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(response.content, b"ok")
