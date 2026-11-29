from tests.base import ApiDBTestCase
from zou.app.models.news import News
from zou.app.models.notification import Notification
from zou.app.models.person import Person
from zou.app.services import (
    comments_service,
    projects_service,
    tasks_service,
)


class CommentDraftsTestCase(ApiDBTestCase):
    """
    A task with an artist assigned to it and in the team, plus a client.
    The default user of the tests is an admin, who holds the manager
    permissions the drafts ask for.
    """

    def setUp(self):
        super().setUp()
        self.generate_fixture_project()
        self.generate_fixture_asset()
        self.generate_fixture_task_type()
        self.generate_fixture_task_status()
        self.generate_fixture_task_status_wip()
        self.generate_fixture_person()
        self.generate_fixture_assigner()
        self.generate_fixture_task()
        self.generate_fixture_user_cg_artist()
        self.generate_fixture_user_client()
        self.generate_fixture_user_supervisor()
        self.artist = Person.get(self.user_cg_artist["id"])
        self.project.team.append(self.artist)
        self.project.save()
        self.task.assignees.append(self.artist)
        self.task.save()

    def post_draft(self, text="draft note", task_status_id=None, code=201):
        if task_status_id is None:
            task_status_id = self.task_status.id
        return self.post(
            f"/actions/tasks/{self.task.id}/comment",
            {
                "task_status_id": str(task_status_id),
                "comment": text,
                "is_draft": True,
            },
            code,
        )

    def test_a_draft_posts_without_a_notification_or_a_news(self):
        comment = self.post_draft()
        self.assertTrue(comment["is_draft"])
        self.assertEqual(
            Notification.get_all_by(comment_id=comment["id"]), []
        )
        self.assertEqual(News.get_all_by(comment_id=comment["id"]), [])

    def test_a_normal_comment_notifies_as_before(self):
        comment = self.post(
            f"/actions/tasks/{self.task.id}/comment",
            {
                "task_status_id": str(self.task_status.id),
                "comment": "normal note",
            },
        )
        self.assertFalse(comment["is_draft"])
        self.assertTrue(
            len(Notification.get_all_by(comment_id=comment["id"])) > 0
        )

    def test_a_draft_cannot_change_the_task_status(self):
        self.post_draft(task_status_id=self.task_status_wip.id, code=400)

    def test_a_non_manager_posts_no_draft(self):
        self.log_in_cg_artist()
        comment = self.post(
            f"/actions/tasks/{self.task.id}/comment",
            {
                "task_status_id": str(self.task_status.id),
                "comment": "artist note",
                "is_draft": True,
            },
        )
        self.assertFalse(comment["is_draft"])

    def test_the_task_comments_hide_the_drafts_of_the_team(self):
        draft = self.post_draft()
        comments = comments_service.get_comments(
            str(self.task.id), is_manager=False
        )
        self.assertNotIn(draft["id"], [c["id"] for c in comments])
        comments = comments_service.get_comments(
            str(self.task.id), is_manager=True
        )
        self.assertIn(draft["id"], [c["id"] for c in comments])

    def test_the_task_comments_route_hides_the_draft_of_an_artist(self):
        self.post_draft()
        self.log_in_cg_artist()
        comments = self.get(f"/data/tasks/{self.task.id}/comments")
        self.assertEqual(comments, [])

    def test_the_task_comments_route_shows_the_draft_of_a_manager(self):
        self.post_draft()
        comments = self.get(f"/data/tasks/{self.task.id}/comments")
        self.assertEqual(len(comments), 1)

    def test_a_client_reads_no_draft_even_flagged_for_client(self):
        draft = self.post(
            f"/actions/tasks/{self.task.id}/comment",
            {
                "task_status_id": str(self.task_status.id),
                "comment": "draft for the client",
                "is_draft": True,
                "for_client": True,
            },
        )
        comments = comments_service.get_comments(
            str(self.task.id), is_client=True
        )
        self.assertNotIn(draft["id"], [c["id"] for c in comments])

    def test_an_artist_cannot_read_the_draft_on_the_single_route(self):
        draft = self.post_draft()
        self.log_in_cg_artist()
        self.get(f"/data/comments/{draft['id']}", 403)

    def test_a_supervisor_reads_the_draft_on_the_single_route(self):
        draft = self.post_draft()
        supervisor = Person.get(self.user_supervisor["id"])
        self.project.team.append(supervisor)
        self.project.save()
        projects_service.clear_project_cache(str(self.project.id))
        self.log_in_supervisor()
        result = self.get(f"/data/comments/{draft['id']}")
        self.assertEqual(result["id"], draft["id"])

    def test_publishing_notifies_and_adds_the_news(self):
        draft = self.post_draft()
        self.assertEqual(Notification.get_all_by(comment_id=draft["id"]), [])
        result = self.put(
            f"/data/comments/{draft['id']}", {"is_draft": False}
        )
        self.assertFalse(result["is_draft"])
        self.assertTrue(
            len(Notification.get_all_by(comment_id=draft["id"])) > 0
        )
        self.assertTrue(len(News.get_all_by(comment_id=draft["id"])) > 0)

    def test_a_supervisor_cannot_publish(self):
        draft = self.post_draft()
        supervisor = Person.get(self.user_supervisor["id"])
        self.project.team.append(supervisor)
        self.project.save()
        projects_service.clear_project_cache(str(self.project.id))
        self.log_in_supervisor()
        # The supervisor reads the draft but holds no manager permissions:
        # the refusal comes from the is_draft toggle guard.
        self.get(f"/data/comments/{draft['id']}")
        self.put(f"/data/comments/{draft['id']}", {"is_draft": False}, 403)

    def test_a_draft_carries_no_preview(self):
        draft = self.post_draft()
        self.post(
            f"/actions/tasks/{self.task.id}"
            f"/comments/{draft['id']}/add-preview",
            {"revision": 1},
            400,
        )

    def test_the_last_comment_map_ignores_the_drafts(self):
        self.post(
            f"/actions/tasks/{self.task.id}/comment",
            {
                "task_status_id": str(self.task_status.id),
                "comment": "the visible note",
            },
        )
        self.post_draft()
        last_map = tasks_service.get_last_comment_map([str(self.task.id)])
        self.assertEqual(
            last_map[str(self.task.id)]["text"], "the visible note"
        )

    def test_the_project_comments_hide_the_drafts_of_the_team(self):
        draft = self.post_draft()
        comments = comments_service.get_comments_for_project(
            str(self.project.id), is_manager=False
        )
        self.assertNotIn(draft["id"], [c["id"] for c in comments])
        comments = comments_service.get_comments_for_project(
            str(self.project.id), is_manager=True
        )
        self.assertIn(draft["id"], [c["id"] for c in comments])

    def test_moving_a_draft_recreates_no_notification(self):
        sibling = self._make_sibling_task()
        draft = self.post_draft()
        comments_service.move_comment_to_task(draft["id"], str(sibling.id))
        self.assertEqual(
            Notification.get_all_by(comment_id=draft["id"]), []
        )

    def _make_sibling_task(self):
        from zou.app.models.task import Task

        return Task.create(
            name="Sibling task",
            project_id=self.project.id,
            task_type_id=self.task_type.id,
            task_status_id=self.task_status.id,
            entity_id=self.asset.id,
        )
