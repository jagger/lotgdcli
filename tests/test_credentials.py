"""Credentials file: servers saved per character (run: python -m unittest)."""
import importlib
import os
import tempfile
import unittest


class Creds(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["LOTGD_CREDENTIALS"] = os.path.join(self.dir, "credentials")
        os.environ["LOTGD_HOME"] = self.dir
        for k in ("LOTGD_USER", "LOTGD_PASSWORD"):
            os.environ.pop(k, None)
        import lotgd.paths, lotgd.credentials
        importlib.reload(lotgd.paths)
        self.c = importlib.reload(lotgd.credentials)

    def test_server_saved_and_found(self):
        c = self.c
        c.save_credentials("Main", "pw1", "Example.COM/")
        self.assertEqual(c.load_credentials(), ("Main", "pw1", "https://example.com/"))
        self.assertEqual(c.default_server(), "https://example.com/")

    def test_same_name_two_servers(self):
        c = self.c
        c.save_credentials("Hero", "a", "https://one.test/")
        c.save_credentials("Hero", "b", "https://two.test/")
        self.assertEqual(c.load_credentials("Hero")[1:], ("a", "https://one.test/"))
        self.assertEqual(c.load_credentials("hero", server="https://two.test")[1:], ("b", "https://two.test/"))
        self.assertEqual(len(c.saved_characters()), 2)

    def test_update_keeps_others_and_default(self):
        c = self.c
        c.save_credentials("Main", "x", "https://one.test/")
        c.save_credentials("Alt", "y", "https://two.test/")
        c.save_credentials("Main", "z", "https://one.test/")
        self.assertEqual(c.load_credentials()[:2], ("Main", "z"))
        self.assertEqual(c.load_credentials("Alt")[1], "y")

    def test_old_file_without_server(self):
        open(self.c.CRED_FILE, "w").write("user=Old\npassword=pw\n\n[Other]\npassword=p2\n")
        self.assertEqual(self.c.load_credentials(), ("Old", "pw", None))
        self.assertEqual(self.c.load_credentials("Other", server="https://x.test/"), ("Other", "p2", "https://x.test/"))

    def test_password_not_sent_for_other_character(self):
        self.c.save_credentials("Main", "pw", "https://one.test/")
        self.assertEqual(self.c.load_credentials("Someone")[1], None)


if __name__ == "__main__":
    unittest.main()
