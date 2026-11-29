"""Bounded TCP and UDP measurement application for CPSC 462.

Python 3.10+. Standard library only. See README.md for scope and metric definitions.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import secrets
import socket
import statistics
import struct
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

VERSION = '1.0'
MAX_FRAME = 8192
HEADER = struct.Struct('!16sBI')
PING, DATA, END = 1, 2, 3
GRACE_SECONDS = 0.25
RTT_TIMEOUT = 0.25
WARMUPS = 2


@dataclass(frozen=True)
class TrialConfig:
    protocol: str = 'TCP'
    duration: float = 2.0
    rate_mbps: float = 1.0
    payload_size: int = 1024
    rtt_samples: int = 10

    def __post_init__(self):
        if self.protocol not in ('TCP', 'UDP'):
            raise ValueError('Protocol must be TCP or UDP')
        for name, lo, hi in [('duration', 0.25, 5.0), ('rate_mbps', 0.1, 2.0)]:
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'{name} must be between {lo} and {hi}')
        for name, lo, hi in [('payload_size', 64, 1200), ('rtt_samples', 1, 20)]:
            value = getattr(self, name)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(f'{name} must be an integer between {lo} and {hi}')

    @property
    def packets(self):
        return max(1, int(self.duration * self.rate_mbps * 1_000_000 / (8 * self.payload_size)))

    @property
    def total_bytes(self):
        return self.packets * self.payload_size

    @property
    def interval(self):
        return self.payload_size * 8 / (self.rate_mbps * 1_000_000)

    @property
    def send_window(self):
        return self.packets * self.interval


class SequenceTracker:
    def __init__(self, expected: int, payload_size: int):
        self.expected = expected
        self.payload_size = payload_size
        self.seen = set()
        self.duplicates = self.out_of_order = self.invalid = 0
        self.highest = -1

    def record(self, seq: int, size: int):
        if not 0 <= seq < self.expected or size != self.payload_size:
            self.invalid += 1
            return False
        if seq in self.seen:
            self.duplicates += 1
            return False
        if seq < self.highest:
            self.out_of_order += 1
        self.highest = max(self.highest, seq)
        self.seen.add(seq)
        return True

    @property
    def unique(self):
        return len(self.seen)

    @property
    def payload_bytes(self):
        return self.unique * self.payload_size

    @property
    def loss_percent(self):
        return 100 * (self.expected - self.unique) / self.expected


def goodput_mbps(payload_bytes: int, elapsed: float):
    if not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError('Elapsed seconds must be positive and finite')
    return payload_bytes * 8 / elapsed / 1_000_000


def recv_exact(sock: socket.socket, size: int):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise EOFError('Peer disconnected before the message was complete')
        data.extend(part)
    return bytes(data)


def send_frame(sock, data):
    if not 0 < len(data) <= MAX_FRAME:
        raise ValueError('Invalid frame length')
    sock.sendall(struct.pack('!I', len(data)) + data)


def recv_frame(sock):
    size = struct.unpack('!I', recv_exact(sock, 4))[0]
    if not 0 < size <= MAX_FRAME:
        raise ValueError('Invalid frame length')
    return recv_exact(sock, size)


def send_json(sock, data):
    send_frame(sock, json.dumps(data, allow_nan=False).encode('utf-8'))


def recv_json(sock):
    result = json.loads(recv_frame(sock))
    if not isinstance(result, dict):
        raise ValueError('Expected a JSON object')
    if 'error' in result:
        raise ValueError(result['error'])
    return result


def packet(token, kind, seq, size):
    return HEADER.pack(token, kind, seq) + b'x' * size


def unpack_packet(data, token):
    if len(data) < HEADER.size:
        raise ValueError('Truncated data header')
    got_token, kind, seq = HEADER.unpack_from(data)
    if got_token != token or kind not in (PING, DATA, END):
        raise ValueError('Wrong trial or message type')
    return kind, seq, len(data) - HEADER.size

class UDPReceiver:
    def __init__(self, host, peer_ip, token, config):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, 0))
        self.sock.settimeout(.05)
        self.port = self.sock.getsockname()[1]
        self.peer_ip, self.peer = peer_ip, None
        self.token = token
        self.tracker = SequenceTracker(config.packets, config.payload_size)
        self.begin = threading.Event()
        self.done = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self.receive, daemon=True)

    def receive(self):
        try:
            while not self.done.is_set():
                try:
                    data, addr = self.sock.recvfrom(MAX_FRAME)
                except socket.timeout:
                    continue
                if addr[0] != self.peer_ip or (self.peer is not None and addr != self.peer):
                    continue
                try:
                    kind, seq, size = unpack_packet(data, self.token)
                except ValueError:
                    continue
                self.peer = addr
                if kind == PING and size == 32:
                    self.sock.sendto(data, addr)
                elif kind == DATA and self.begin.is_set():
                    self.tracker.record(seq, size)
        except OSError as exc:
            self.error = str(exc)

    def close(self):
        self.done.set()
        self.thread.join(timeout=1)
        self.sock.close()
        if self.thread.is_alive():
            raise RuntimeError('UDP receiver did not stop')


class Server:
    """Single active trial server. Use as a context manager to own sockets."""
    def __init__(self, host='127.0.0.1', port=46200):
        self.host, self.port = host, port
        self.stopping = threading.Event()
        self.listener = None

    def __enter__(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.listener.bind((self.host, self.port))
            self.listener.listen(4)
            self.listener.settimeout(.2)
            self.port = self.listener.getsockname()[1]
            return self
        except BaseException:
            self.listener.close()
            raise

    def shutdown(self):
        self.stopping.set()

    def __exit__(self, *args):
        self.shutdown()
        if self.listener:
            self.listener.close()

    def serve_forever(self):
        while not self.stopping.is_set():
            try:
                conn, addr = self.listener.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(15)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                try:
                    self.handle_trial(conn, addr)
                except (OSError, EOFError, ValueError, TypeError, KeyError, RuntimeError) as exc:
                    try:
                        send_json(conn, {'error': str(exc)})
                    except OSError:
                        pass

    def handle_trial(self, ctrl, addr):
        cfg = TrialConfig(**recv_json(ctrl))
        token = secrets.token_bytes(16)
        udp = None
        tracker = SequenceTracker(cfg.packets, cfg.payload_size)
        try:
            if cfg.protocol == 'UDP':
                udp = UDPReceiver(self.host, addr[0], token, cfg)
                tracker = udp.tracker
                udp.thread.start()
            send_json(ctrl, {'token': token.hex(), 'udp_port': udp.port if udp else None,
                             'version': VERSION})
            if cfg.protocol == 'TCP':
                for expected in range(cfg.rtt_samples + WARMUPS):
                    data = recv_frame(ctrl)
                    kind, seq, size = unpack_packet(data, token)
                    if (kind, seq, size) != (PING, expected, 32):
                        raise ValueError('Invalid TCP RTT probe')
                    send_frame(ctrl, data)
            if recv_json(ctrl).get('action') != 'begin':
                raise ValueError('Expected begin command')
            if udp:
                udp.begin.set()
            send_json(ctrl, {'action': 'go'})
            if cfg.protocol == 'TCP':
                while True:
                    kind, seq, size = unpack_packet(recv_frame(ctrl), token)
                    if kind == END and size == 0:
                        tcp_sent = seq
                        break
                    if kind != DATA or not tracker.record(seq, size):
                        raise ValueError('Invalid or duplicate TCP data frame')
            end = recv_json(ctrl)
            elapsed = end.get('send_elapsed_s')
            sent = end.get('messages_sent')
            if end.get('action') != 'end' or type(elapsed) not in (int, float):
                raise ValueError('Invalid end command')
            if type(sent) is not int or not 1 <= sent <= cfg.packets:
                raise ValueError('Invalid actual message count')
            if not udp and (tcp_sent != sent or tracker.unique != sent):
                raise ValueError('TCP sent and received counts differ')
            if not math.isfinite(elapsed) or not 0 < elapsed <= 30:
                raise ValueError('Invalid send interval')
            if udp:
                time.sleep(GRACE_SECONDS)
                udp.close()
                if udp.error:
                    raise RuntimeError(udp.error)
            if any(seq >= sent for seq in tracker.seen):
                raise ValueError('Received sequence exceeds actual sent count')
            tracker.expected = sent
            send_json(ctrl, {'messages_received': tracker.unique,
                             'payload_bytes_received': tracker.payload_bytes,
                             'duplicates': tracker.duplicates,
                             'out_of_order': tracker.out_of_order,
                             'invalid_data_frames': tracker.invalid,
                             'goodput_mbps': goodput_mbps(tracker.payload_bytes, elapsed),
                             'udp_loss_percent': tracker.loss_percent if udp else ''})
        finally:
            if udp and udp.sock.fileno() != -1:
                udp.close()


def sleep_until(deadline):
    remaining = deadline - time.perf_counter()
    if remaining > 0:
        time.sleep(remaining)


def send_bulk(sock, cfg, token, udp=False, *, clock=time.perf_counter, sleep=time.sleep):
    """Stop scheduling sends at the duration deadline; return actual sent count."""
    started = clock()
    deadline = started + cfg.duration
    next_send = started
    sent = 0
    while sent < cfg.packets:
        remaining = min(next_send, deadline) - clock()
        if remaining > 0:
            sleep(remaining)
        now = clock()
        if now >= deadline:
            break
        data = packet(token, DATA, sent, cfg.payload_size)
        if udp:
            sock.settimeout(max(.001, deadline - now))
            sock.send(data)
        else:
            sock.settimeout(max(.001, deadline - now))
            send_frame(sock, data)
        sent += 1
        next_send = clock() + cfg.interval
    remaining = min(next_send, deadline) - clock()
    if remaining > 0:
        sleep(remaining)
    return sent, clock() - started


def run_trial(host: str, port: int, config: TrialConfig):
    cfg = config
    # Connection setup is excluded from RTT and bulk measurements.
    with socket.create_connection((host, port), timeout=3) as ctrl:
        ctrl.settimeout(15)
        ctrl.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        send_json(ctrl, asdict(cfg))
        ready = recv_json(ctrl)
        token = bytes.fromhex(ready['token'])
        udp = None
        try:
            if cfg.protocol == 'UDP':
                udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                udp.connect((host, ready['udp_port']))
            samples = []
            for seq in range(cfg.rtt_samples + WARMUPS):
                data = packet(token, PING, seq, 32)
                start = time.perf_counter()
                if udp:
                    udp.send(data)
                    deadline = start + RTT_TIMEOUT
                    reply = None
                    while time.perf_counter() < deadline:
                        udp.settimeout(max(.001, deadline - time.perf_counter()))
                        try:
                            candidate = udp.recv(MAX_FRAME)
                        except socket.timeout:
                            break
                        if candidate == data:
                            reply = candidate
                            break
                    if reply is None:
                        continue
                else:
                    ctrl.settimeout(3)
                    send_frame(ctrl, data)
                    if recv_frame(ctrl) != data:
                        raise ValueError('TCP RTT echo did not match')
                if seq >= WARMUPS:
                    samples.append((time.perf_counter() - start) * 1000)
                time.sleep(.005)
            ctrl.settimeout(15)
            send_json(ctrl, {'action': 'begin'})
            if recv_json(ctrl).get('action') != 'go':
                raise ValueError('Server did not begin the trial')
            sent, elapsed = send_bulk(udp if udp else ctrl, cfg, token, udp=bool(udp))
            ctrl.settimeout(15)
            if not udp:
                send_frame(ctrl, packet(token, END, sent, 0))
            send_json(ctrl, {'action': 'end', 'send_elapsed_s': elapsed, 'messages_sent': sent})
            report = recv_json(ctrl)
            row = {'run_id': token.hex(), 'timestamp_utc': datetime.now(timezone.utc).isoformat(),
                   'version': VERSION, 'host': host, 'port': port, **asdict(cfg),
                   'messages_sent': sent, 'payload_bytes_sent': sent * cfg.payload_size,
                   'send_elapsed_s': elapsed, 'rtt_samples_sent': cfg.rtt_samples,
                   'rtt_samples_received': len(samples),
                   'rtt_timeouts': cfg.rtt_samples - len(samples),
                   'rtt_mean_ms': statistics.mean(samples) if samples else '',
                   'rtt_min_ms': min(samples) if samples else '',
                   'rtt_max_ms': max(samples) if samples else '', **report}
            return row
        finally:
            if udp:
                udp.close()


CSV_FIELDS = ['run_id', 'timestamp_utc', 'version', 'host', 'port', 'protocol',
              'duration', 'rate_mbps', 'payload_size', 'rtt_samples',
              'messages_sent', 'messages_received', 'payload_bytes_sent',
              'payload_bytes_received', 'send_elapsed_s', 'goodput_mbps',
              'udp_loss_percent', 'duplicates', 'out_of_order', 'invalid_data_frames',
              'rtt_samples_sent', 'rtt_samples_received', 'rtt_timeouts',
              'rtt_mean_ms', 'rtt_min_ms', 'rtt_max_ms']


def write_csv(path, rows):
    if not rows:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.exists() and path.stat().st_size > 0
    if existing:
        with path.open(newline='', encoding='utf-8') as f:
            if next(csv.reader(f), None) != CSV_FIELDS:
                raise ValueError('CSV header differs; choose a new output file')
    with path.open('a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not existing:
            writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    server = sub.add_parser('server', help='Run one server for sequential trials')
    server.add_argument('--bind', default='127.0.0.1')
    server.add_argument('--port', type=int, default=46200)
    client = sub.add_parser('client', help='Run paced trials and append CSV results')
    client.add_argument('--host', default='127.0.0.1')
    client.add_argument('--port', type=int, default=46200)
    client.add_argument('--protocol', choices=['TCP', 'UDP', 'both'], default='both')
    client.add_argument('--duration', type=float, default=2)
    client.add_argument('--rate-mbps', type=float, default=1)
    client.add_argument('--payload-size', type=int, default=1024)
    client.add_argument('--rtt-samples', type=int, default=10)
    client.add_argument('--repeats', type=int, default=3)
    client.add_argument('--cooldown', type=float, default=1)
    client.add_argument('--output', default='results.csv')
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.port <= 65535:
            raise ValueError('Port must be between 1 and 65535')
        if args.command == 'server':
            with Server(args.bind, args.port) as srv:
                print(f'NetMetrics {VERSION} listening on {args.bind}:{srv.port}', flush=True)
                print('One active trial at a time. Press Ctrl+C to stop.', flush=True)
                srv.serve_forever()
            return 0
        if not 1 <= args.repeats <= 10:
            raise ValueError('Repeats must be between 1 and 10')
        if not math.isfinite(args.cooldown) or not 0 <= args.cooldown <= 10:
            raise ValueError('Cooldown must be between 0 and 10 seconds')
        protocols = ['TCP', 'UDP'] if args.protocol == 'both' else [args.protocol]
        configs = {p: TrialConfig(p, args.duration, args.rate_mbps, args.payload_size,
                                 args.rtt_samples) for p in protocols}
        for repetition in range(args.repeats):
            # Counterbalance the order to reduce a fixed first-protocol bias.
            order = protocols if repetition % 2 == 0 else list(reversed(protocols))
            for proto in order:
                row = run_trial(args.host, args.port, configs[proto])
                write_csv(args.output, [row])
                print(json.dumps(row, allow_nan=False), flush=True)
                time.sleep(args.cooldown)
        print(f'Results saved to {args.output}', flush=True)
        return 0
    except KeyboardInterrupt:
        print('\nStopped.', file=sys.stderr)
        return 130
    except (OSError, ValueError, EOFError, TypeError, KeyError, RuntimeError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
