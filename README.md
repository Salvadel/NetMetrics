# NetMetrics

**TCP and UDP network performance analyzer**

NetMetrics is a Python client-server application for measuring and comparing TCP and UDP performance under matched traffic settings. It provides a desktop GUI and command-line interface for measuring payload goodput, round-trip time (RTT), and UDP message loss over local or remote IPv4 connections.

Developed for CPSC 462: Computer Networks at Embry-Riddle Aeronautical University.

![NetMetrics desktop interface](assets/desktop_demo.png)

## Features

- TCP and UDP trials with configurable payload sizes, offered rates, durations, and repetitions.
- Application-level RTT, payload goodput, UDP loss, duplicate and out-of-order message counts.
- Local testing with an automatically managed server, or remote client-server testing.
- Tkinter desktop interface, CLI, and CSV export.
- Automated tests and recorded experiments involving loopback, controlled UDP omission, and virtual network packet loss.

## Getting started

Requires Python 3.10 or later and Tkinter for the desktop interface. No third-party Python packages are required. On Windows, substitute `py -3` for `python3` in the examples. On Linux, Tkinter may need to be installed through the system package manager.

Clone or download this repository and open a terminal at its root. Check Tkinter and launch the GUI:

```sh
python3 -m tkinter
python3 src/netmetrics_gui.py
```

1. Select **This computer** for local testing and **Both** to compare TCP and UDP.
2. Configure the trial settings and click **Run trials**.
3. Review the displayed results and click **Export CSV** to save them.
4. Use **Stop after trial** to prevent the next trial from starting while retaining completed results. The current trial may continue until its socket timeout. **Clear results** resets the displayed table.

### Command-line testing

Open two terminals at the repository root. Start the server in the first terminal:

```sh
python3 src/netmetrics.py server
```

Run the client in the second terminal:

```sh
python3 src/netmetrics.py client --protocol both --duration 1 --rate-mbps 1 --payload-size 1024 --rtt-samples 10 --repeats 5 --output local_results.csv
```

Use `python3 src/netmetrics.py client --help` for all client options. The CLI appends completed trials to a compatible CSV; the GUI exports a snapshot of its results table. Avoid concurrent writers to the same CSV.

### Remote testing

On an authorized lab server, replace `SERVER_IPV4` with its actual IPv4 address:

```sh
python3 src/netmetrics.py server --bind SERVER_IPV4 --port 46200
```

On the client computer, select **Remote lab server** in the GUI or run:

```sh
python3 src/netmetrics.py client --host SERVER_IPV4 --port 46200 --output lan_results.csv
```

Run one client at a time. The client must be able to reach the TCP control port and the ephemeral UDP port announced by the server during UDP trials. The application has no authentication or encryption; use it only on authorized, controlled networks and stop the server when finished.

## Metrics and configuration

| Metric | Definition |
| --- | --- |
| RTT (ms) | Elapsed time for a matching application echo; two warm-up probes are excluded. Only successful replies contribute to the mean. |
| Goodput (Mbps) | Unique received payload bytes × 8 / sender bulk-send elapsed seconds / 1,000,000. Excludes protocol overhead. |
| UDP loss (%) | 100 × (sent messages − unique received messages) / sent messages. Includes a 250 ms grace period for late deliveries. |
| TCP loss | Not reported by the application; TCP may recover lost segments through retransmission. |

| Setting | Supported range |
| --- | --- |
| Offered payload rate | 0.1–2.0 Mbps |
| Bulk-send duration | 0.25–5 seconds |
| Payload size | 64–1,200 bytes |
| RTT probes | 1–20 per trial |
| Repetitions | 1–10 per protocol |

Each trial schedules at most 1.25 MB of bulk payload. Headers, echoes, and TCP retransmissions add network traffic. See the [CSV schema](docs/CSV_SCHEMA.md) for all output fields.

## Experimental results

The repository contains **105 recorded experimental trials** (excluding desktop demonstrations) and evidence of 18 passing automated tests. The datasets are kept separate because their environments and methodologies differ.

| Experiment | Trials | Evidence |
| --- | ---: | --- |
| macOS IPv4 loopback | 20 | [CSV](results/loopback/macos/loopback_results.csv) · [Summary](results/loopback/macos/verification_summary.json) |
| Windows IPv4 loopback | 20 | [CSV](results/loopback/loopback_results.csv) · [Summary](results/loopback/verification_summary.json) |
| Controlled UDP sender-side omission | 25 | [CSV](results/udp_loss/udp_loss_trials.csv) · [Summary](results/udp_loss/udp_loss_summary.json) |
| Isolated Linux two-host virtual network | 40 | [CSV](results/virtual_network/virtual_trials.csv) · [Summary](results/virtual_network/virtual_summary.json) |

The loopback comparisons used 0.5 and 1.0 Mbps offered rates and recorded no UDP message loss. This is consistent with a healthy local connection and does not imply that UDP guarantees delivery. The controlled omission experiment verified UDP loss accounting separately from actual network impairment.

### Virtual network packet-loss experiment

Two isolated Linux network namespaces ran the original application at separate IPv4 addresses. A third namespace forwarded Ethernet frames between virtual interfaces and selectively dropped forward TCP/UDP IPv4 packets carrying more than 500 bytes of transport payload. The Linux TCP stack handled retransmissions normally.

Settings: 2 Mbps offered payload rate, 0.5-second bulk-send window, 1,024-byte payloads, 10 timed echoes, and five repetitions per protocol per condition.

| Target packet loss | TCP received / sent | TCP retransmitted segments | UDP received / sent | Observed UDP loss |
| ---: | ---: | ---: | ---: | ---: |
| 0% | 595 / 595 | 0 | 595 / 595 | 0.00% |
| 1% | 596 / 596 | 3 | 590 / 593 | 0.51% |
| 5% | 577 / 577 | 37 | 559 / 593 | 5.73% |
| 10% | 567 / 567 | 63 | 536 / 597 | 10.22% |

Across these 40 trials, TCP delivered all 2,335 application messages while the kernel recorded 103 retransmitted segments. UDP lost 98 of 2,378 messages. Retransmissions were measured using Linux kernel counters, independently of the application CSV.

### Limitations

- Virtual hosts are a substitute for physical lab computers; physical two-computer LAN performance was not measured.
- Only eligible forward bulk-data packets were intentionally impaired. Reverse traffic, small packets, RTT probes, and control messages were not intentionally dropped.
- RTT probes precede bulk transmission; the results do not measure latency under sustained load.
- Goodput uses sender elapsed bulk time, not receiver completion time or physical link capacity.
- Observed loss varies around configured probabilities due to finite samples and randomized packet drops.

## Testing and reproducibility

From the repository root, set the source directory on the Python import path before discovering the tests.

**Windows PowerShell:**

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
py -3 -m unittest discover -s tests -v
```

**Linux / macOS:**

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Recorded test output: [Windows](results/loopback/automated_tests.txt) and [macOS](results/loopback/macos/automated_tests.txt).

### Experiment scripts

- [Loopback runner](experiments/measure_loopback.py): currently assumes the original flat application layout (source files and `tests/` beside the runner). It needs path updates for direct execution from this repository. It also hard-codes a macOS scope label; update that label for other platforms before recording new results.
- [UDP omission runner](experiments/udp_loss/measure_udp_loss.py): uses the old application import path. Setting `PYTHONPATH` to the absolute `src/` directory allows the application import. It writes output beside the script; run a copy to preserve existing files.
- [Virtual network runner](experiments/virtual_network/experiment.py): requires Linux with user/network namespace support, virtual Ethernet, raw AF_PACKET sockets, `ip`, `nsenter`, and `unshare`. It accepts the application source directory as an argument. See the [experiment notes](experiments/virtual_network/README.txt) for details (some paths refer to the original project layout).

For the virtual experiment, run from the repository root on a compatible Linux host:

```sh
unshare -Urn python3 experiments/virtual_network/experiment.py "$PWD/src"
```

The virtual runner writes new results beside itself and overwrites its prior outputs there. Preserve the archived datasets in `results/` and use a fresh working copy for repeat experiments. The namespace configuration must be supported by the host; restricted containers may reject it.

## Repository structure

```text
NetMetrics/
├── src/                         # Application
│   ├── netmetrics.py             # Shared engine, CLI and server
│   └── netmetrics_gui.py         # Desktop interface
├── tests/                       # Automated tests
├── experiments/
│   ├── measure_loopback.py
│   ├── udp_loss/
│   └── virtual_network/
├── results/
│   ├── loopback/                 # Windows results and macos/ dataset
│   ├── udp_loss/
│   └── virtual_network/
├── docs/                        # Final report and CSV schema
├── assets/                      # Desktop screenshot
├── LICENSE
└── README.md
```

## Documentation and references

- [Final project report](docs/CPSC%20462%20Final%20Project%20Report.docx)
- [CSV field definitions](docs/CSV_SCHEMA.md)
- [RFC 9293 — TCP](https://www.rfc-editor.org/rfc/rfc9293.html)
- [RFC 768 — UDP](https://www.rfc-editor.org/rfc/rfc768.html)
- [RFC 8085 — UDP usage guidelines](https://www.rfc-editor.org/rfc/rfc8085.html)

## Contributors

Salvatore DeLuca, Atticus Usseglio, and Ryan Miller.

## License

Distributed under the [MIT License](LICENSE).
