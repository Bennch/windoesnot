"""The shutdown question must always answer, including a missing shell."""
import unittest
from unittest.mock import patch

from winmode import dialogs


class Reply:
    def __init__(self):
        self.values = []

    def done(self, value):
        self.values.append(value)


class DialogTests(unittest.TestCase):
    def make_dialog(self, ipc):
        with patch.object(dialogs.dbusutil, "Exported"):
            return dialogs.Dialogs(None, ipc=ipc)

    def test_pending_answer_and_unknown_id(self):
        ids = []
        dialog = self.make_dialog(lambda ident, action, payload: ids.append(ident) or True)
        reply = Reply()
        self.assertIs(dialog.ask(None, "shutdown", "[]", reply), reply)
        self.assertEqual(reply.values, [])
        dialog.answer(None, "wrong", "discard")
        self.assertEqual(reply.values, [])
        dialog.answer(None, ids[0], "discard")
        dialog.answer(None, ids[0], "keep")
        self.assertEqual(reply.values, ["discard"])

    def test_timeout_keeps_work(self):
        ids = []
        dialog = self.make_dialog(lambda ident, *_: ids.append(ident) or True)
        reply = Reply()
        dialog.ask(None, "signout", "[]", reply)
        dialog._timeout(ids[0])
        self.assertEqual(reply.values, ["keep"])

    def test_missing_shell_keeps_work(self):
        dialog = self.make_dialog(lambda *_: False)
        reply = Reply()
        dialog.ask(None, "restart", "[]", reply)
        self.assertEqual(reply.values, ["keep"])


if __name__ == "__main__":
    unittest.main()
