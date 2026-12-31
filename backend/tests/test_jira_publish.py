import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.services.jira_publish import JiraPublishError, publish_closure

ENV = {"JIRA_DOMAIN": "https://jira.test", "JIRA_EMAIL": "dev@jira.test", "JIRA_TOKEN": "secret-token",
       "JIRA_AUTH_MODE": "basic"}


def reply(code, data=None):
    return SimpleNamespace(status_code=code, json=lambda: data or {})


class FakeSession:
    def __init__(self, status="In Progress", comments=(), moves=("Done", "Fixed"), comment_code=201, fail=None):
        self.status, self.moves = status, list(moves)
        self.comments = [{"id": str(i), "body": body} for i, body in enumerate(comments)]
        self.comment_properties = {}
        self.comment_property_code = 201
        self.comment_code, self.fail = comment_code, fail
        self.comment_posts, self.posted_transition_id = 0, None
        self.urls, self.comment_updates, self.not_json = [], [], False

    def put(self, url, json=None, **kwargs):
        self.urls.append(url)
        if "/properties/" in url:
            comment_id = url.split("/comment/", 1)[1].split("/", 1)[0]
            if self.comment_property_code in (200, 201):
                self.comment_properties[comment_id] = json["value"]
            return reply(self.comment_property_code)
        comment_id = url.rsplit("/", 1)[-1]
        self.comment_updates.append((comment_id, json["body"]))
        for item in self.comments:
            if item["id"] == comment_id:
                item["body"] = json["body"]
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
            return reply(200, {"comments": self.comments})
        if "/properties/" in url:
            comment_id = url.split("/comment/", 1)[1].split("/", 1)[0]
            if comment_id in self.comment_properties:
                return reply(200, {"value": self.comment_properties[comment_id]})
            return reply(404)
        if url.endswith("/transitions"):
            return reply(200, {"transitions": [{"id": str(40 + i), "name": f"Move to {name}", "to": {"name": name}}
                                               for i, name in enumerate(self.moves)]})
        return reply(200, {"fields": {"status": {"name": self.status}}})

    def post(self, url, json=None, **kwargs):
        self.urls.append(url)
        if url.endswith("/comment"):
            if self.comment_code == 201:
                self.comment_posts += 1
                comment_id = str(len(self.comments))
                self.comments.append({"id": comment_id, "body": json["body"]})
                return reply(201, {"id": comment_id, "body": json["body"]})
            return reply(self.comment_code)
        self.posted_transition_id = json["transition"]["id"]
        return reply(204)


@patch.dict("os.environ", ENV)
class PublishClosureTests(unittest.TestCase):
    def publish(self, fake, target="Fixed", comment="Problem: P", run_ref="abc12345"):
        return publish_closure("T-1", comment, run_ref, target, session=fake)

    def test_posts_comment_without_visible_run_reference_and_saves_metadata(self):
        fake = FakeSession()
        result = self.publish(fake)
        self.assertEqual(result, {"comment": "Problem: P", "status": "Fixed"})
        self.assertEqual(fake.comments[0]["body"], "Problem: P")
        self.assertNotIn("Run:", fake.comments[0]["body"])
        self.assertEqual(fake.comment_properties["0"], {"run_ref": "abc12345"})
        self.assertIn("https://jira.test/rest/api/2/comment/0/properties/ai-in-sdlc.run-ref", fake.urls)
        self.assertEqual(fake.posted_transition_id, "41")

    def test_retry_uses_comment_metadata_instead_of_posting_twice(self):
        fake = FakeSession()
        self.publish(fake)
        self.publish(fake)
        self.assertEqual(fake.comment_posts, 1)

    def test_retry_with_new_notes_updates_the_comment_found_by_metadata(self):
        fake = FakeSession(comments=["Problem: old"])
        fake.comment_properties["0"] = {"run_ref": "abc12345"}
        result = self.publish(fake)
        self.assertEqual(fake.comment_posts, 0)
        self.assertEqual(fake.comment_updates, [("0", "Problem: P")])
        self.assertEqual(result["comment"], "Problem: P")

    def test_retry_recovers_an_untracked_exact_comment_and_saves_metadata(self):
        fake = FakeSession(comments=["Problem: P"])
        self.publish(fake)
        self.assertEqual(fake.comment_posts, 0)
        self.assertEqual(fake.comment_properties["0"], {"run_ref": "abc12345"})

    def test_metadata_failure_is_reported_and_retry_recovers_without_duplicate(self):
        fake = FakeSession()
        fake.comment_property_code = 403
        with self.assertRaisesRegex(JiraPublishError, "saving comment retry metadata"):
            self.publish(fake)
        self.assertEqual(fake.comment_posts, 1)
        self.assertIsNone(fake.posted_transition_id)

        fake.comment_property_code = 201
        self.publish(fake)
        self.assertEqual(fake.comment_posts, 1)
        self.assertEqual(fake.comment_properties["0"], {"run_ref": "abc12345"})

    def test_legacy_run_footer_is_removed_on_retry(self):
        fake = FakeSession(comments=["Problem: old\nRun: abc12345"])
        result = self.publish(fake)
        self.assertEqual(fake.comment_posts, 0)
        self.assertEqual(fake.comment_updates, [("0", "Problem: P")])
        self.assertEqual(result["comment"], "Problem: P")

    def test_different_runs_do_not_share_metadata(self):
        fake = FakeSession()
        self.publish(fake, run_ref="first-run")
        self.publish(fake, run_ref="second-run")
        self.assertEqual(fake.comment_posts, 2)

    def test_web_page_instead_of_json_is_a_publish_error(self):
        fake = FakeSession()
        fake.not_json = True
        with self.assertRaisesRegex(JiraPublishError, "unreadable"):
            self.publish(fake)

    def test_ticket_id_cannot_change_the_jira_path(self):
        fake = FakeSession()
        publish_closure("T-1/../x?y", "Problem: P", "abc12345", None, session=fake)
        issue_urls = [url for url in fake.urls if "/issue/" in url]
        self.assertTrue(issue_urls)
        self.assertTrue(all("/issue/T-1%2F..%2Fx%3Fy" in url for url in issue_urls))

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
