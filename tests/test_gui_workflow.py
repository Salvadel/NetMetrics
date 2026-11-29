import csv
import tempfile
import threading
import unittest
from pathlib import Path

from netmetrics_gui import trial_plan, run_batch
from netmetrics import write_csv


class WorkflowTests(unittest.TestCase):
    def test_alternating_pairs_share_settings(self):
        plan = trial_plan('Both', '2', '.5', '512', '4', '2')
        self.assertEqual([cfg.protocol for cfg in plan], ['TCP', 'UDP', 'UDP', 'TCP'])
        self.assertTrue(all(cfg.rate_mbps == .5 and cfg.payload_size == 512 for cfg in plan))

    def test_inputs_are_validated_before_start(self):
        for protocol, rate, repeats in [('SCTP', '.5', '1'), ('TCP', 'nan', '1'), ('UDP', '2.1', '1'), ('Both', '.5', '0')]:
            with self.subTest(protocol=protocol, rate=rate, repeats=repeats), self.assertRaises(ValueError):
                trial_plan(protocol, '1', rate, '512', '4', repeats)

    def test_local_run_delivers_both_protocols_and_exports(self):
        rows = []
        plan = trial_plan('Both', '.26', '.5', '512', '4', '1')
        run_batch(None, plan, threading.Event(), rows.append, lambda *_: None, cooldown=0)
        self.assertEqual([row['protocol'] for row in rows], ['TCP', 'UDP'])
        for row in rows:
            self.assertGreater(row['messages_received'], 0)
            self.assertEqual(row['messages_received'], row['messages_sent'])
        self.assertEqual(rows[1]['udp_loss_percent'], 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'result.csv'
            write_csv(path, rows)
            with path.open(newline='') as csv_file:
                self.assertEqual(list(csv.DictReader(csv_file))[1]['protocol'], 'UDP')

    def test_stop_after_current_trial_keeps_completed_result(self):
        rows = []
        stop = threading.Event()
        def capture(row):
            rows.append(row)
            stop.set()
        run_batch(None, trial_plan('Both', '.26', '.5', '512', '4', '2'), stop,
                  capture, lambda *_: None, cooldown=0)
        self.assertEqual([row['protocol'] for row in rows], ['TCP'])
