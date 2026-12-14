import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.jira_publish import JiraPublishError, publish_closure

ENV = {"JIRA_DOMAIN": "https://jira.test", "JIRA_EMAIL": "dev@jira.test", "JIRA_TOKEN": "secret-token",
       "JIRA_AUTH_MODE": "basic"}


def reply(code, data=None):
    return SimpleNamespace(status_code=code, json=lambda: data or {})


class FakeSession:
    def __init__(self, status="In Progress", comments=(), moves=("Done", "Fixed"), comment_code=201, fail=None):
        self.status, self.comments, self.moves = status, list(comments), list(moves)
        self.comment_code, self.fail = comment_code, fail
        self.comment_posts, self.posted_transition_id = 0, None
        self.urls, self.comment_updates, self.not_json = [], [], False

    def put(self, url, json=None, **kwargs):
        self.comment_updates.append((url.rsplit("/", 1)[-1], json["body"]))
        return reply(200)

    def get(self, url, **kwargs):
        self.urls.append(url)
        if self.fail:
            raise self.fail
        if self.not_json:
            def broken():
                raise ValueError("Expecting value")
            return SimpleNamespace(status_code=200, json=broken)
        if url.endswith("/comment"):
            return reply(200, {"comments": [{"id": str(i), "body": body} for i, body in enumerate(self.comments)]})
        if url.endswith("/transitions"):
            return reply(200, {"transitions": [{"id": str(40 + i), "name": f"Move to {name}", "to": {"name": name}}
                                               for i, name in enumerate(self.moves)]})
        return reply(200, {"fields": {"status": {"name": self.status}}})

    def post(self, url, json=None, **kwargs):
        if url.endswith("/comment"):
            if self.comment_code == 201:
                self.comment_posts += 1
                self.comments.append(json["body"])
            return reply(self.comment_code)
        self.posted_transition_id = json["transition"]["id"]
        return reply(204)


@patch.dict("os.environ", ENV)
class PublishClosureTests(unittest.TestCase):
    def publish(self, fake, target="Fixed"):
        return publish_closure("T-1", "Problem: P", "abc12345", target, session=fake)

    def test_posts_comment_then_moves_to_fixed(self):
        fake = FakeSession()
        result = self.publish(fake)
        self.assertEqual(result, {"comment": "Problem: P\nRun: abc12345", "status": "Fixed"})
        self.assertEqual(fake.posted_transition_id, "41")

    def test_retry_does_not_post_twice(self):
        fake = FakeSession(comments=["Problem: P\nRun: abc12345"])
        self.publish(fake)
        self.assertEqual(fake.comment_posts, 0)

    def test_retry_with_new_notes_updates_the_posted_comment(self):
        fake = FakeSession(comments=["Problem: old\nRun: abc12345"])
        result = self.publish(fake)
        self.assertEqual(fake.comment_posts, 0)
        self.assertEqual(fake.comment_updates, [("0", "Problem: P\nRun: abc12345")])
        self.assertEqual(result["comment"], "Problem: P\nRun: abc12345")

    def test_web_page_instead_of_json_is_a_publish_error(self):
        fake = FakeSession()
        fake.not_json = True
        with self.assertRaisesRegex(JiraPublishError, "unreadable"):
            self.publish(fake)

    def test_ticket_id_cannot_change_the_jira_path(self):
        fake = FakeSession()
        publish_closure("T-1/../x?y", "Problem: P", "abc12345", None, session=fake)
        self.assertTrue(all("/issue/T-1%2F..%2Fx%3Fy" in url for url in fake.urls))

    def test_already_fixed_skips_transition(self):
        fake = FakeSession(status="fixed")
        self.publish(fake)
        self.assertEqual(fake.comment_posts, 1)
        self.assertIsNone(fake.posted_transition_id)

    def test_no_target_status_only_comments(self):
        fake = FakeSession()
        self.assertEqual(self.publish(fake, target=None)["status"], "In Progress")
        self.assertIsNone(fake.posted_transition_id)

    def test_missing_transition_names_what_is_available(self):
        with self.assertRaisesRegex(JiraPublishError, "from 'In Progress'. Available: Done"):
            self.publish(FakeSession(moves=("Done",)))

    def test_permission_error_and_timeout_raise_publish_error(self):
        with self.assertRaisesRegex(JiraPublishError, "403"):
            self.publish(FakeSession(comment_code=403))
        with self.assertRaises(JiraPublishError) as ctx:
            self.publish(FakeSession(fail=requests.Timeout("slow")))
        self.assertNotIn("secret-token", str(ctx.exception))

    def test_missing_domain_is_a_publish_error(self):
        with patch.dict("os.environ", {"JIRA_DOMAIN": ""}):
            with self.assertRaises(JiraPublishError):
                self.publish(FakeSession())


if __name__ == "__main__":
    unittest.main()
