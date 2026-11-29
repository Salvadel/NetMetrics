import argparse
import re
from datetime import datetime, timezone
import json
import platform
from pathlib import Path
from statistics import median
import subprocess
import sys
import threading

app = Path(__file__).resolve().parent
sys.path.insert(0, str(app))
from netmetrics import write_csv, VERSION
from netmetrics_gui import run_batch, trial_plan

parser = argparse.ArgumentParser(description='Run the two-condition IPv4 loopback comparison.')
parser.add_argument('--output-dir', type=Path, required=True, help='New folder for the evidence files')
evidence = parser.parse_args().output_dir.resolve()
evidence.mkdir(parents=True, exist_ok=False)
raw = evidence / 'loopback_results.csv'
log = []
summary = {
    'version': VERSION, 'scope': 'IPv4 loopback, one macOS host',
    'measured_utc': datetime.now(timezone.utc).isoformat(),
    'system': platform.platform(), 'python': platform.python_version(),
    'duration_s': 1, 'payload_bytes': 1024, 'rtt_probes_per_trial': 10,
    'trials_per_protocol_per_condition': 5, 'cooldown_s': .25, 'groups': [],
}
for rate in (0.5, 1.0):
    rows = []
    run_batch(None, trial_plan('Both', '1', str(rate), '1024', '10', '5'),
              threading.Event(), rows.append,
              lambda i, proto: print(f'{rate:.1f} Mbps | {i}/10 {proto}', flush=True), cooldown=.25)
    assert len(rows) == 10
    write_csv(raw, rows)
    log.extend(json.dumps(row) for row in rows)
    for protocol in ('TCP','UDP'):
        group = [r for r in rows if r['protocol'] == protocol]
        assert len(group) == 5
        throughput = [r['goodput_mbps'] for r in group]
        latency = [r['rtt_mean_ms'] for r in group if r['rtt_samples_received']]
        summary['groups'].append({
            'rate_mbps': rate, 'protocol': protocol, 'trials': len(group),
            'median_goodput_mbps': median(throughput), 'goodput_range_mbps': [min(throughput),max(throughput)],
            'median_trial_mean_rtt_ms': median(latency) if latency else None, 'trial_mean_rtt_range_ms': [min(latency), max(latency)] if latency else None,
            'sent': sum(r['messages_sent'] for r in group),
            'received': sum(r['messages_received'] for r in group),
            'rtt_timeouts': sum(r['rtt_timeouts'] for r in group),
            'udp_loss_percent': [r['udp_loss_percent'] for r in group] if protocol=='UDP' else None,
        })
(evidence/'cli_output.txt').write_text('Measurement runner output (JSON, one trial per line)\n'+'\n'.join(log)+'\n')
suite = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=app,
                       capture_output=True, text=True)
(evidence/'automated_tests.txt').write_text(suite.stdout + suite.stderr)
print(suite.stdout + suite.stderr)
suite.check_returncode()
summary['automated_tests'] = int(re.search(r'Ran (\d+) tests?', suite.stderr).group(1))
summary['measured_trials'] = len(log)
summary['two_computer_lan_test'] = 'Not run'
(evidence/'verification_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
