from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Topic
from apps.polls.models import Choice, Poll, Vote, Voter


class PollTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.members = MemberGroup.objects.create(name="Members")
        cls.mods = MemberGroup.objects.create(name="Mods", is_moderator=True)
        cls.forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=cls.forum, group=cls.members, can_start_topics=True, can_reply=True)
        ForumPermission.objects.create(forum=cls.forum, group=cls.mods, can_start_topics=True, can_reply=True)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=cls.members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=cls.members)
        cls.mod = User.objects.create_user("mod", "m@example.com", "x", primary_group=cls.mods)

    def start_topic_with_poll(self, **extra):
        self.client.force_login(self.alice)
        data = {
            "title": "Planes", "content": "<p>Vote!</p>",
            "poll-title": "", "poll-q0-text": "Favourite?", "poll-q0-choices": "Spitfire\nMustang\n\n",
            "poll-q1-text": "Eras", "poll-q1-choices": "WW1\nWW2", "poll-q1-multiple": "on",
        }
        data.update(extra)
        return self.client.post(f"/forum/{self.forum.pk}/new-topic/", data)

    def vote(self, user, poll, picks):
        self.client.force_login(user)
        return self.client.post(f"/topic/{poll.topic_id}/poll/vote/", picks)

    def test_start_topic_with_poll(self):
        response = self.start_topic_with_poll()
        topic = Topic.objects.get()
        self.assertRedirects(response, topic.get_absolute_url())
        poll = topic.poll
        self.assertEqual(poll.title, "Planes")  # empty title uses the topic's
        q1, q2 = poll.questions.all()
        self.assertEqual([c.text for c in q1.choices.all()], ["Spitfire", "Mustang"])
        self.assertFalse(q1.multiple)
        self.assertTrue(q2.multiple)
        page = self.client.get(topic.get_absolute_url())
        self.assertContains(page, 'id="poll"')
        self.assertContains(page, 'type="radio" name="q%d"' % q1.pk)
        self.assertContains(self.client.get(self.forum.get_absolute_url()), "badge poll")

    def test_topic_without_poll(self):
        self.client.force_login(self.alice)
        self.client.post(f"/forum/{self.forum.pk}/new-topic/", {"title": "Plain", "content": "<p>Hi</p>"})
        self.assertFalse(Poll.objects.exists())
        self.assertEqual(Topic.objects.count(), 1)

    def test_bad_poll_keeps_the_form(self):
        response = self.start_topic_with_poll(**{"poll-q0-choices": "Only one"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Give at least two choices")
        self.assertFalse(Topic.objects.exists())

    def test_vote_results_and_withdraw(self):
        self.start_topic_with_poll()
        poll = Poll.objects.get()
        q1, q2 = poll.questions.all()
        spitfire, mustang = q1.choices.all()
        ww1, ww2 = q2.choices.all()
        self.vote(self.bob, poll, {f"q{q1.pk}": [spitfire.pk], f"q{q2.pk}": [ww1.pk, ww2.pk]})
        self.assertEqual(Vote.objects.filter(voter__user=self.bob).count(), 3)
        page = self.client.get(poll.topic.get_absolute_url())
        self.assertContains(page, "your vote")
        self.assertContains(page, "1 member voted")
        # Voting twice is refused.
        self.vote(self.bob, poll, {f"q{q1.pk}": [mustang.pk], f"q{q2.pk}": [ww1.pk]})
        self.assertEqual(Voter.objects.count(), 1)
        # Take it back and vote again.
        self.client.post(f"/topic/{poll.topic_id}/poll/manage/", {"action": "withdraw"})
        self.assertFalse(Voter.objects.exists())
        self.vote(self.bob, poll, {f"q{q1.pk}": [mustang.pk], f"q{q2.pk}": [ww2.pk]})
        self.assertEqual(set(Vote.objects.values_list("choice", flat=True)), {mustang.pk, ww2.pk})

    def test_vote_needs_every_answer_and_one_for_single_choice(self):
        self.start_topic_with_poll()
        poll = Poll.objects.get()
        q1, q2 = poll.questions.all()
        spitfire, mustang = q1.choices.all()
        ww1 = q2.choices.first()
        self.vote(self.bob, poll, {f"q{q1.pk}": [spitfire.pk]})
        self.vote(self.bob, poll, {f"q{q1.pk}": [spitfire.pk, mustang.pk], f"q{q2.pk}": [ww1.pk]})
        # A choice from another question doesn't count as an answer.
        self.vote(self.bob, poll, {f"q{q1.pk}": [ww1.pk], f"q{q2.pk}": [ww1.pk]})
        self.assertFalse(Voter.objects.exists())

    def test_closed_poll_and_locked_topic_refuse_votes(self):
        self.start_topic_with_poll()
        poll = Poll.objects.get()
        q1, q2 = poll.questions.all()
        picks = {f"q{q1.pk}": [q1.choices.first().pk], f"q{q2.pk}": [q2.choices.first().pk]}
        poll.close_at = timezone.now() - timedelta(minutes=1)
        poll.save()
        self.vote(self.bob, poll, picks)
        poll.close_at = None
        poll.save()
        Topic.objects.update(is_locked=True)
        self.vote(self.bob, poll, picks)
        self.assertFalse(Voter.objects.exists())
        page = self.client.get(poll.topic.get_absolute_url())
        self.assertContains(page, "poll-results")
        self.assertNotContains(page, "poll-vote")

    def test_public_voters(self):
        self.start_topic_with_poll(**{"poll-public_votes": "on"})
        poll = Poll.objects.get()
        q1, q2 = poll.questions.all()
        self.vote(self.bob, poll, {f"q{q1.pk}": [q1.choices.first().pk], f"q{q2.pk}": [q2.choices.first().pk]})
        page = self.client.get(poll.topic.get_absolute_url())
        self.assertContains(page, "Who voted (1)")
        self.assertContains(page, ">bob</a>")

    def test_edit_keeps_votes_and_removes_dropped_choices(self):
        self.start_topic_with_poll()
        poll = Poll.objects.get()
        q1, q2 = poll.questions.all()
        spitfire = q1.choices.first()
        self.vote(self.bob, poll, {f"q{q1.pk}": [spitfire.pk], f"q{q2.pk}": [q2.choices.last().pk]})
        self.client.force_login(self.alice)
        response = self.client.post(f"/topic/{poll.topic_id}/poll/", {
            "poll-title": "Planes!", "poll-q0-text": "Favourite fighter?", "poll-q0-choices": "Spitfire Mk IX\nMustang\nZero",
        })
        self.assertRedirects(response, f"{poll.topic.get_absolute_url()}#poll", fetch_redirect_response=False)
        poll.refresh_from_db()
        self.assertEqual(poll.title, "Planes!")
        question = poll.questions.get()
        self.assertEqual([c.text for c in question.choices.all()], ["Spitfire Mk IX", "Mustang", "Zero"])
        self.assertEqual(Choice.objects.get(pk=spitfire.pk).votes.count(), 1)  # renamed, vote kept
        self.assertEqual(Vote.objects.count(), 1)  # the vote on the removed question is gone

    def test_who_may_manage(self):
        self.start_topic_with_poll()
        poll = Poll.objects.get()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(f"/topic/{poll.topic_id}/poll/").status_code, 403)
        self.assertEqual(self.client.post(f"/topic/{poll.topic_id}/poll/manage/", {"action": "close"}).status_code, 403)
        self.client.force_login(self.mod)
        self.client.post(f"/topic/{poll.topic_id}/poll/manage/", {"action": "close"})
        poll.refresh_from_db()
        self.assertTrue(poll.is_closed)
        self.client.post(f"/topic/{poll.topic_id}/poll/manage/", {"action": "reopen"})
        poll.refresh_from_db()
        self.assertFalse(poll.is_closed)
        self.client.post(f"/topic/{poll.topic_id}/poll/manage/", {"action": "delete"})
        self.assertFalse(Poll.objects.exists())

    def test_starter_adds_poll_to_existing_topic(self):
        self.client.force_login(self.alice)
        self.client.post(f"/forum/{self.forum.pk}/new-topic/", {"title": "Later", "content": "<p>Hi</p>"})
        topic = Topic.objects.get()
        self.assertContains(self.client.get(topic.get_absolute_url()), "Add a poll to this topic")
        self.client.post(f"/topic/{topic.pk}/poll/", {"poll-q0-text": "Yes?", "poll-q0-choices": "Yes\nNo"})
        self.assertEqual(Poll.objects.get().topic, topic)
        # A poll form with no questions is refused.
        Poll.objects.all().delete()
        response = self.client.post(f"/topic/{topic.pk}/poll/", {"poll-title": "Empty"})
        self.assertContains(response, "Add at least one question")
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get(topic.get_absolute_url()), "Add a poll to this topic")

    def test_merging_topics_keeps_the_poll(self):
        from apps.forums import merging

        self.start_topic_with_poll()
        source = Topic.objects.get()
        self.client.post(f"/forum/{self.forum.pk}/new-topic/", {"title": "Other", "content": "<p>Hi</p>"})
        target = Topic.objects.exclude(pk=source.pk).get()
        merging.merge_topics(source, target)
        self.assertEqual(Poll.objects.get().topic_id, target.pk)
