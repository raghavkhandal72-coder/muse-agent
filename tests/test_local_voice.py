import unittest
from unittest.mock import patch

import muse_local


class LocalVoiceTests(unittest.TestCase):
    def setUp(self):
        self.request = {"model": "local", "messages": [{"role": "user", "content": "hi"}]}

    @patch("muse_local.ollama")
    def test_no_cloud_models(self, api):
        api.return_value = {"models": [{"name": "local"}, {"name": "x:cloud"},
                                       {"name": "remote", "remote_host": "example.org"}]}
        self.assertEqual(muse_local.local_models(), ["local"])

    @patch("muse_local.ollama")
    def test_remote_alias_rejected_before_chat(self, api):
        api.side_effect = [{"models": [{"name": "local"}]}, {"remote_model": "external"}]
        with self.assertRaises(ValueError):
            muse_local.respond(self.request)
        self.assertEqual(api.call_count, 2)

    @patch("muse_local.ollama")
    def test_tool_free_turn(self, api):
        api.side_effect = [{"models": [{"name": "local"}]}, {}, {"message": {"content": "hello"}}]
        self.assertEqual(muse_local.respond(self.request), {"reply": "hello"})
        route, body = api.call_args.args
        self.assertEqual(route, "chat")
        self.assertNotIn("tools", body)
        self.assertEqual(body["messages"], self.request["messages"])

    @patch("muse_local.ollama")
    def test_bad_messages_rejected_before_inference(self, api):
        for item in ({"role": "system", "content": "bad"}, {"role": "user", "content": "x"*8001},
                     {"role": "user", "content": "hi", "tools": []}):
            with self.assertRaises(ValueError):
                muse_local.respond(dict(self.request, messages=[item]))
        api.assert_not_called()

    @patch("muse_local.ollama", side_effect=OSError)
    def test_offline_failure_stays_local(self, api):
        with self.assertRaises(OSError):
            muse_local.respond(self.request)
        api.assert_called_once_with("tags")
