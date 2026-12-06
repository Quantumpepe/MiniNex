import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("gate",Path(__file__).parents[1]/"wait_backend_ready.py")
gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)


class ReadinessTest(unittest.TestCase):
    def test_old_missing_or_failed_backend_cannot_publish(self):
        for health in ({"status":"ok"},{"status":"ok","build_commit":"b"*40},
                       {"status":"error","build_commit":"a"*40},None):
            calls=[]
            def reader(path):calls.append(path);return health
            self.assertFalse(gate.ready("a"*40,reader))
            self.assertEqual(calls,["/health"])

    def test_exact_revision_requires_new_route(self):
        for schema,expected in (({},False),({"paths":[]},False),
            ({"paths":{"/api/live/home-history":{"get":{}}}},True)):
            def reader(path):return {"status":"ok","build_commit":"a"*40} if path=="/health" else schema
            self.assertEqual(gate.ready("a"*40,reader),expected)

    def test_bad_revision_rejected(self):
        with self.assertRaises(ValueError):gate.ready("main",lambda _:None)
