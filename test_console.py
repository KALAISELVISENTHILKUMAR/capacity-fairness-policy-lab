"""Feed multiple requests to a running console before EOF."""
import json
from pathlib import Path
import selectors
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent


class ConsoleIntegration(unittest.TestCase):
    def test_fresh_queries_and_recovery_after_invalid_input(self):
        with subprocess.Popen([sys.executable, ROOT / 'admission_console.py', ROOT / 'workload.json'],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process, selectors.DefaultSelector() as readable:
            readable.register(process.stdout, selectors.EVENT_READ)
            try:
                def send(raw):
                    process.stdin.write(raw + "\n")
                    process.stdin.flush()
                    self.assertTrue(readable.select(timeout=4), "no response while stdin is still open")
                    return json.loads(process.stdout.readline())

                first = send(json.dumps({'workload': 'new', 'team': 'tools', 'priority': 9, 'units': 2}))
                self.assertIn("error", send("{invalid"))
                self.assertIn("error", send("x" * 8200))
                second = send(json.dumps({'workload': 'second', 'team': 'science', 'priority': 0, 'units': 6}))
                self.assertEqual(first, send(json.dumps({'workload': 'new', 'team': 'tools', 'priority': 9, 'units': 2})))
                self.assertTrue(process.poll() is None)
                self.assertEqual(first["verdict"], "modeled-admit")
                self.assertEqual(first["displaced_vs_reference"], ["science-b"])
                self.assertEqual(second["verdict"], "modeled-wait")
                self.assertEqual(first["reference_receipt"], second["reference_receipt"])
                process.stdin.close()
                self.assertEqual(process.wait(timeout=4), 0)
            finally:
                if process.poll() is None:
                    process.kill()
