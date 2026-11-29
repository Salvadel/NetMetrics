import socket
import struct
import threading
import unittest
import netmetrics as nm


class MeasurementTests(unittest.TestCase):
    # Catches accepting invalid or unbounded traffic settings.
    def test_config_rejects_settings_outside_limits(self):
        for kw in ({'rate_mbps': 2.1}, {'duration': 0}, {'duration': 6},
                   {'payload_size': 0}, {'payload_size': 1201}, {'protocol': 'ICMP'},
                   {'rate_mbps': float('nan')}, {'duration': float('inf')}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                nm.TrialConfig(**kw)

    def test_duplicate_and_reordered_datagrams_do_not_hide_loss(self):
        tracker = nm.SequenceTracker(5, 100)
        for seq in [2, 0, 1, 1]:
            tracker.record(seq, 100)
        tracker.record(8, 100)
        tracker.record(4, 99)
        self.assertEqual(tracker.unique, 3)
        self.assertEqual(tracker.duplicates, 1)
        self.assertEqual(tracker.out_of_order, 2)
        self.assertEqual(tracker.invalid, 2)
        self.assertEqual(tracker.payload_bytes, 300)
        self.assertEqual(tracker.loss_percent, 40.0)

    def test_goodput_uses_payload_bits_and_decimal_megabits(self):
        self.assertEqual(nm.goodput_mbps(250000, 1), 2.0)
        self.assertEqual(nm.goodput_mbps(0, 2), 0.0)
        with self.assertRaises(ValueError):
            nm.goodput_mbps(100, 0)

    def test_default_budget_is_bounded(self):
        cfg = nm.TrialConfig()
        self.assertEqual(cfg.packets, 244)
        self.assertEqual(cfg.total_bytes, 249856)
        self.assertAlmostEqual(cfg.send_window, 1.998848)


class FramingTests(unittest.TestCase):
    def test_tcp_frames_survive_split_writes(self):
        a, b = socket.socketpair()
        data = struct.pack('!I', 6) + b'abcdef'
        def writer():
            for value in data:
                a.sendall(bytes([value]))
            a.close()
        thread = threading.Thread(target=writer)
        thread.start()
        try:
            self.assertEqual(nm.recv_frame(b), b'abcdef')
        finally:
            b.close()
            thread.join()

    def test_oversized_frame_is_rejected_before_reading_body(self):
        a, b = socket.socketpair()
        try:
            a.sendall(struct.pack('!I', 999999))
            with self.assertRaises(ValueError):
                nm.recv_frame(b)
        finally:
            a.close()
            b.close()

    def test_truncated_frame_reports_disconnect(self):
        a, b = socket.socketpair()
        a.sendall(struct.pack('!I', 6) + b'ab')
        a.close()
        try:
            with self.assertRaises(EOFError):
                nm.recv_frame(b)
        finally:
            b.close()

class TrialTests(unittest.TestCase):
    def setUp(self):
        self.server = nm.Server('127.0.0.1', 0)
        self.server.__enter__()
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.__exit__(None, None, None)
        self.assertFalse(self.thread.is_alive())

    def test_tcp_and_udp_report_receiver_verified_payload(self):
        for proto in ('TCP', 'UDP'):
            with self.subTest(protocol=proto):
                cfg = nm.TrialConfig(protocol=proto, duration=.25, rate_mbps=.1, rtt_samples=2)
                row = nm.run_trial('127.0.0.1', self.server.port, cfg)
                self.assertEqual(row['protocol'], proto)
                self.assertEqual(row['payload_bytes_received'], 3072)
                self.assertEqual(row['messages_received'], 3)
                self.assertEqual(row['rtt_samples_received'], 2)
                self.assertGreaterEqual(row['send_elapsed_s'], .24576)
                self.assertGreater(row['goodput_mbps'], 0)
                self.assertLessEqual(row['goodput_mbps'], .1001)
                self.assertEqual(row['udp_loss_percent'], 0 if proto == 'UDP' else '')

    def test_udp_missing_and_duplicate_frames_report_real_loss(self):
        cfg = nm.TrialConfig(protocol='UDP', duration=1, rate_mbps=.1, payload_size=1000, rtt_samples=1)
        with socket.create_connection(('127.0.0.1', self.server.port), timeout=2) as ctrl:
            nm.send_json(ctrl, nm.asdict(cfg))
            ready = nm.recv_json(ctrl)
            token = bytes.fromhex(ready['token'])
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.connect(('127.0.0.1', ready['udp_port']))
                nm.send_json(ctrl, {'action': 'begin'})
                self.assertEqual(nm.recv_json(ctrl)['action'], 'go')
                for seq in [0, 2, 2]:
                    udp.send(nm.packet(token, nm.DATA, seq, 1000))
                nm.send_json(ctrl, {'action': 'end', 'send_elapsed_s': .25, 'messages_sent': 3})
                report = nm.recv_json(ctrl)
                self.assertEqual(report['messages_received'], 2)
                self.assertEqual(report['duplicates'], 1)
                self.assertAlmostEqual(report['udp_loss_percent'], 33.333333333333336)
                self.assertEqual(report['goodput_mbps'], .064)

    def test_missing_server_is_reported_as_connection_error(self):
        # Reserve an unused TCP port until the attempted connection returns.
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            with self.assertRaises(OSError):
                nm.run_trial('127.0.0.1', reserved.getsockname()[1], nm.TrialConfig())

    def test_server_rejects_invalid_remote_configuration(self):
        with socket.create_connection(('127.0.0.1', self.server.port), timeout=2) as ctrl:
            nm.send_json(ctrl, {'rate_mbps': 1000})
            with self.assertRaises(ValueError):
                nm.recv_json(ctrl)


class ExportTests(unittest.TestCase):
    def test_csv_append_keeps_one_header_and_all_trials(self):
        import tempfile
        from pathlib import Path
        import csv
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'results.csv'
            nm.write_csv(target, [{'run_id': 'one', 'protocol': 'TCP'}])
            nm.write_csv(target, [{'run_id': 'two', 'protocol': 'UDP'}])
            with target.open(newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r['run_id'] for r in rows], ['one', 'two'])

    def test_export_rejects_an_incompatible_existing_header(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'results.csv'
            target.write_text('unrelated,column\n')
            with self.assertRaises(ValueError):
                nm.write_csv(target, [{'run_id': 'one'}])
            self.assertEqual(target.read_text(), 'unrelated,column\n')

class DeadlineTests(unittest.TestCase):
    def test_slow_scheduling_stops_bulk_and_reports_actual_sent_count(self):
        class Clock:
            now = 0.0
            def clock(self):
                return self.now
            def sleep(self, delay):
                self.now += max(delay, .1)
        class Sender:
            def __init__(self):
                self.messages = []
            def send(self, data):
                self.messages.append(data)
            def settimeout(self, value):
                pass
        clock, sender = Clock(), Sender()
        cfg = nm.TrialConfig(protocol='UDP', duration=.25, rate_mbps=.1, payload_size=64)
        sent, elapsed = nm.send_bulk(sender, cfg, b'x' * 16, udp=True,
                                     clock=clock.clock, sleep=clock.sleep)
        self.assertEqual(sent, 3)
        self.assertEqual(len(sender.messages), 3)
        self.assertAlmostEqual(elapsed, .3)
        self.assertLess(sent, cfg.packets)


if __name__ == '__main__':
    unittest.main()
