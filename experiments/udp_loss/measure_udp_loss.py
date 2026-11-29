"""Sender-side UDP DATA omission, not kernel/link impairment."""
import csv, json, os, platform, random, socket, statistics, sys, threading
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

# Ensure Application directory is in sys.path
app_path = Path(__file__).resolve().parents[2] / 'Application' / 'CPSC 462 Application'
if app_path.exists() and str(app_path) not in sys.path:
    sys.path.insert(0, str(app_path))

import netmetrics as nm

OUT = Path(__file__).resolve().parent
rows = []; omissions = []; log_lines = []

class LossSocket(socket.socket):
    def send(self, data, *args, **kwargs):
        if self.type == socket.SOCK_DGRAM and len(data) >= nm.HEADER.size:
            _, kind, seq = nm.HEADER.unpack_from(data)
            if kind == nm.DATA and rng.random() < probability:
                dropped.append(seq)
                return len(data)
        return super().send(data, *args, **kwargs)

with nm.Server('127.0.0.1', 0) as server:
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        for percent in (0, 1, 5, 10):
            for rep in range(1, 6):
                for protocol in (('TCP', 'UDP') if rep % 2 else ('UDP', 'TCP')) if percent == 0 else ('UDP',):
                    probability = percent / 100
                    seed = 462000 + 100 * percent + rep
                    rng = random.Random(seed)
                    dropped = []
                    with patch.object(nm.socket, 'socket', LossSocket):
                        row = nm.run_trial('127.0.0.1', server.port, nm.TrialConfig(protocol, 1, 2, 1024, 10))
                    assert row['messages_sent'] - row['messages_received'] == len(dropped)
                    rows.append(dict(configured_data_omission_pct=percent, replicate=rep, seed=seed, injected_omissions=len(dropped), **row))
                    omissions.append(dict(run_id=row['run_id'], omitted_sequences=dropped))
                    line = f"{protocol} {percent} {rep} {row['messages_sent']} {row['messages_received']} {len(dropped)}"
                    log_lines.append(line)
                    print(line, flush=True)
    finally:
        server.shutdown()
        worker.join(2)

with (OUT / 'udp_loss_trials.csv').open('w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)

(OUT / 'omitted_sequences.json').write_text(json.dumps(omissions, indent=2) + '\n')
(OUT / 'measurement_log.txt').write_text('\n'.join(log_lines) + '\n')

groups = []
for proto, pct in [('TCP', 0), *[('UDP', x) for x in (0, 1, 5, 10)]]:
    g = [r for r in rows if r['protocol'] == proto and r['configured_data_omission_pct'] == pct]
    sent = sum(r['messages_sent'] for r in g)
    recv = sum(r['messages_received'] for r in g)
    groups.append(dict(
        protocol=proto, configured_pct=pct, trials=len(g), sent=sent, received=recv,
        omissions=sum(r['injected_omissions'] for r in g),
        observed_udp_loss_pct=100 * (sent - recv) / sent if proto == 'UDP' else None,
        median_goodput_mbps=statistics.median(r['goodput_mbps'] for r in g),
        median_trial_mean_rtt_ms=statistics.median(r['rtt_mean_ms'] for r in g),
        rtt_replies=sum(r['rtt_samples_received'] for r in g),
        rtt_timeouts=sum(r['rtt_timeouts'] for r in g)
    ))

(OUT / 'udp_loss_summary.json').write_text(json.dumps(dict(
    measured_utc=datetime.now(timezone.utc).isoformat(),
    system=platform.platform(),
    python=platform.python_version(),
    method='Seeded sender-side omission of UDP DATA only; actual loopback sockets; no TCP, RTT or control impairment',
    groups=groups
), indent=2) + '\n')
