"""End-to-end test of the runner against a fake mailbox (no network)."""
import json
import os
import unittest
from unittest import mock

from spam_filter import run

FRIEND = b'From: "Pat" <pat.friend@gmail.com>\r\nSubject: Fishing?\r\n\r\nYou in for Saturday? Congratulations on the new job, apply now!'
SPAM_NEW = b'From: "GEIC0" <postmail@zyeagency.com>\r\nSubject: Action Required\r\n\r\nYou may qualify.'
SPAM_LEARNED = b'From: "Daily Deals" <hi@oldjunk.com>\r\nSubject: hi\r\n\r\nhello'
OLD_LEGIT = b'From: "Daily Deals" <hi@shop.example.com>\r\nSubject: deals\r\n\r\nhello'
JUNKED = b'From: "x" <a@oldjunk.com>\r\n\r\n'
SENT = b'To: "Pat" <pat.friend@gmail.com>\r\n\r\n'


class FakeIMAP:
    capabilities = ("MOVE",)
    folders = {
        "INBOX": {b"1": FRIEND, b"2": SPAM_NEW, b"3": SPAM_LEARNED, b"4": OLD_LEGIT},
        "Bulk": {b"9": JUNKED},
        "Sent": {b"7": SENT},
    }
    moved: list = []
    move_targets: list = []

    def __init__(self, host):
        self.cur = None

    def login(self, u, p):
        pass

    def logout(self):
        pass

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\Junk) "/" "Bulk"', b'(\\Sent) "/" "Sent"']

    def select(self, folder, readonly=False):
        self.cur = folder.strip('"')
        return "OK", [b"1"]

    def uid(self, cmd, *a):
        box = self.folders[self.cur]
        if cmd == "SEARCH":
            if self.cur == "INBOX" and "BEFORE" in a:  # "old" inbox mail = the legit shop
                return "OK", [b"4" if b"4" in box else b""]
            return "OK", [b" ".join(box)]
        if cmd == "FETCH":
            ids, items = [i for i in a[0].split(b",") if i in box], a[1]
            if "SIZE" in items:
                return "OK", [b"%d (UID %s RFC822.SIZE %d)" % (i, u, len(box[u])) for i, u in enumerate(ids)]
            out = []
            for i, u in enumerate(ids):
                out += [(b"%d (UID %s BODY[] {%d}" % (i, u, len(box[u])), box[u]), b")"]
            return "OK", out
        if cmd == "MOVE":
            FakeIMAP.moved.append(a[0])
            FakeIMAP.move_targets.append(a[1])
            return "OK", []


ORIGINAL_FOLDERS = dict(FakeIMAP.folders)


class RescueTest(unittest.TestCase):
    """If you drag an email back out of Junk, the filter must never move it (or that sender) again."""

    def test_rescued_email_and_sender_are_left_alone(self):
        import tempfile
        spam = b'From: "GEIC0" <postmail@zyeagency.com>\r\nMessage-ID: <abc@zyeagency.com>\r\nSubject: Action Required\r\n\r\nYou may qualify.'
        later = b'From: "GEIC0" <postmail@zyeagency.com>\r\nMessage-ID: <def@zyeagency.com>\r\nSubject: Action Required\r\n\r\nYou may qualify.'
        env = {"IMAP_USER": "me@aol.com", "IMAP_PASSWORD": "abcdefghijklmnop", "DRY_RUN": "0"}
        with tempfile.TemporaryDirectory() as tmp:
            env["STATE_FILE"] = os.path.join(tmp, "state.json")
            with mock.patch.object(run, "STATE_FILE", env["STATE_FILE"]):
                FakeIMAP.folders = {"INBOX": {b"1": spam}, "Bulk": {}, "Sent": {}}
                FakeIMAP.moved = []
                with mock.patch.object(run.imaplib, "IMAP4_SSL", FakeIMAP), mock.patch.dict(os.environ, env):
                    run.main()
                self.assertEqual(FakeIMAP.moved, [b"1"])          # first time: junked
                # You drag it back to the inbox (new UID), and the same sender writes again.
                FakeIMAP.folders = {"INBOX": {b"5": spam, b"6": later}, "Bulk": {}, "Sent": {}}
                FakeIMAP.moved = []
                with mock.patch.object(run.imaplib, "IMAP4_SSL", FakeIMAP), mock.patch.dict(os.environ, env):
                    run.main()
                self.assertEqual(FakeIMAP.moved, [])              # rescued email left alone; sender's 2nd email (score 13) now 5
        FakeIMAP.folders = dict(ORIGINAL_FOLDERS)


class RestoreTest(unittest.TestCase):
    def test_moves_only_the_named_domain_out_of_junk(self):
        real = b'From: "Amazon.com" <return@amazon.com>\r\n\r\nReturn started'
        spam = b'From: "x" <a@spamdomain.info>\r\n\r\n'
        FakeIMAP.folders = {"INBOX": {}, "Bulk": {b"1": real, b"2": spam, b"3": real}, "Sent": {}}
        FakeIMAP.moved, FakeIMAP.move_targets = [], []
        env = {"IMAP_USER": "me@aol.com", "IMAP_PASSWORD": "abcdefghijklmnop", "DRY_RUN": "0",
               "RESTORE_DOMAINS": "amazon.com", "LOOKBACK_DAYS": "30"}
        with mock.patch.object(run.imaplib, "IMAP4_SSL", FakeIMAP), mock.patch.dict(os.environ, env):
            self.assertEqual(run.main(), 0)
        self.assertEqual(FakeIMAP.moved, [b"1,3"])
        self.assertEqual(FakeIMAP.move_targets, ['"INBOX"'])
        FakeIMAP.folders = dict(ORIGINAL_FOLDERS)


class BlocklistBeatsRescueTest(unittest.TestCase):
    def test_blocklisted_domain_is_moved_even_after_a_rescue(self):
        import tempfile
        spam = b'From: "FORTIVA" <Roof@roofoutdoororigins.com>\r\nMessage-ID: <f1@x>\r\nSubject: hi\r\n\r\nhello'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with open(path, "w") as fh:
                json.dump({"moved": [run.fingerprint("<f1@x>")],
                           "rescued": [run.fingerprint("roof@roofoutdoororigins.com")]}, fh)
            env = {"IMAP_USER": "me@aol.com", "IMAP_PASSWORD": "abcdefghijklmnop", "DRY_RUN": "0"}
            FakeIMAP.folders = {"INBOX": {b"8": spam}, "Bulk": {}, "Sent": {}}
            FakeIMAP.moved, FakeIMAP.move_targets = [], []
            with mock.patch.object(run, "STATE_FILE", path), \
                    mock.patch.object(run.imaplib, "IMAP4_SSL", FakeIMAP), mock.patch.dict(os.environ, env):
                run.main()
        self.assertEqual(FakeIMAP.moved, [b"8"])
        FakeIMAP.folders = dict(ORIGINAL_FOLDERS)


class RunnerTest(unittest.TestCase):
    def test_learns_and_moves_only_spam(self):
        FakeIMAP.moved = []
        FakeIMAP.folders = dict(ORIGINAL_FOLDERS)
        env = {"IMAP_USER": "me@aol.com", "IMAP_PASSWORD": "abcdefghijklmnop", "DRY_RUN": "0",
               "STATE_FILE": "/nonexistent-dir-for-tests/state.json"}
        with mock.patch.object(run, "save_state", lambda s: None), mock.patch.object(run.imaplib, "IMAP4_SSL", FakeIMAP), mock.patch.dict(os.environ, env):
            self.assertEqual(run.main(), 0)
        moved = b",".join(FakeIMAP.moved).split(b",")
        self.assertIn(b"2", moved)       # GEIC0 lookalike from a brand-new domain
        self.assertIn(b"3", moved)       # domain already in the Junk folder
        self.assertNotIn(b"1", moved)    # friend you've emailed: never touched
        self.assertNotIn(b"4", moved)    # familiar sender


if __name__ == "__main__":
    unittest.main()
