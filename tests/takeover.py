"""Regression checks: use a fake guard, never switch the Windows input desktop."""
import os, sys, tempfile
import threading
from pathlib import Path
from unittest.mock import patch, Mock
import unittest

sys.path.insert(0, "src")
Path("work").mkdir(exist_ok=True)
os.environ["DP_DATA"] = tempfile.mkdtemp(dir="work")
import main as m


class Takeover(unittest.TestCase):
    def setUp(self):
        m.spaces.clear()
        m.sessions.clear()
        self.s = m.Space("dp000000000001", dict(name="test", browser="chrome"))
        self.other = m.Space("dp000000000002", dict(name="other", browser="chrome"))
        for x in [self.s, self.other]:
            m.spaces[x.id] = x
            x.online = True
            x.change("manual")
            x.call = Mock(return_value=({"windows":[{"title":"Test"}]}, None))
        self.s.allowed = True
        self.s.owner = "agent"
        self.popen = patch.object(m.subprocess,"Popen").start()
        self.recover = patch.object(m,"recover_native").start()
        self.addCleanup(patch.stopall)

    def call(self, **kw):
        return m.api(dict({"cmd":"native_take","id":self.s.id,"rev":self.s.rev,"confirmed":True}, **kw))

    def test_rejection(self):
        with self.assertRaises(ValueError):
            self.call(confirmed=False)
        with self.assertRaises(ValueError):
            self.call(rev=-1)
        with self.assertRaises(ValueError):
            m.api(dict(cmd="native_take",id=self.s.id,confirmed=True), "agent")
        with patch.object(sys,"argv",["DeskPilot.exe","--test"]):
            with self.assertRaises(ValueError):
                self.call()
        self.s.call.return_value=({"windows":[]},None)
        with self.assertRaises(ValueError):
            self.call()
        self.assertIsNone(self.s.transition)
        self.popen.assert_not_called()

    def test_exclusive(self):
        def during():
            self.assertEqual(self.s.transition,"native")
            for cmd in ("ai","stop","manual","run","unbind"):
                with self.assertRaises(ValueError):
                    self.call(cmd=cmd)
            with self.assertRaises(ValueError):
                self.call(id=self.other.id,rev=self.other.rev)
            m.api(dict(cmd="paused",id=self.other.id))
            self.assertEqual(self.other.mode,"paused")
            with self.assertRaises(ValueError):
                self.s.access("agent")
            return 0
        self.popen.return_value.wait.side_effect=during
        self.call()
        self.assertEqual(self.s.mode,"manual")
        self.assertIsNone(self.s.transition)
        self.recover.assert_not_called()

    def test_guard_failure(self):
        for code in (3,4,5,6,7,9):
            self.popen.return_value.wait.return_value=code
            with self.assertRaises(ValueError):
                self.call()
            self.assertIsNone(self.s.transition)
            self.assertEqual(self.s.mode,"manual")
        self.recover.assert_called_once_with(self.s.id)

if __name__ == "__main__":
    unittest.main()
