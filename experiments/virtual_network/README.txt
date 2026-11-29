Virtual two-host network experiment (NetMetrics 1.0)

The unchanged NetMetrics application was run as separate client/server processes in two Linux network namespaces. A third namespace forwarded Ethernet frames through two virtual Ethernet pairs. The two hosts had different IPv4 addresses and independent kernel network stacks. The relay selectively dropped actual forward IPv4 packets containing >500 bytes of TCP/UDP payload; the actual Linux TCP stack performed retransmissions. Reverse traffic, small packets, RTT probes and control messages were not intentionally impaired. Both transports experienced the same target drop probabilities, but individual packets and retry counts need not match.

Final settings: 2 Mbps offered payload; 0.5-second bulk window; 1,024-byte payloads; 10 timed echoes; five repetitions for each protocol at 0%, 1%, 5%, and 10% loss. Order alternates. TSO, GSO and GRO were disabled on all four virtual interfaces after the initial pilot exposed oversized offloaded frames. The failed pilot log and partial CSV are retained in Pilot and excluded from all final aggregate results. An earlier application-frame relay pilot was superseded by this real network-stack approach and is not part of the final dataset.

Reproduce on a Linux system supporting unprivileged user/network namespaces, virtual Ethernet interfaces, AF_PACKET, ip, nsenter and unshare. Python 3.10+ is required. Run from the extracted evidence directory:
  unshare -Urn python3 experiment.py /path/to/extracted/CPSC\ 462\ Application
The experiment creates temporary namespaces and interfaces, runs the original CLI, and writes results beside the script. The source application is not modified. Copy the evidence directory before rerunning to preserve the original outputs.

Files:
- experiment.py: runner and Ethernet forwarding/drop harness.
- offload.py: interface offload configuration helper.
- native.csv: original application's unmodified CSV fields for all trials.
- virtual_trials.csv: application rows plus target condition, repetition, eligible/dropped packet counters, repeated TCP sequence-start counts, process wall time, and per-trial Linux Tcp:RetransSegs delta.
- virtual_summary.json: pooled counts and per-condition medians.
- topology.txt: captured IP and interface configuration.
- virtual_log.txt: actual execution output.
- environment.txt: environment details and hashes.
- Pilot/: incomplete initial run, preserved for transparency, not included in final results.

The relay counts eligible packet attempts, including retransmissions; repeated starting sequence numbers are a supplemental observation, not a complete retransmission estimator. The Linux kernel counter is measured independently in the client namespace. UDP loss is application-level missing messages. Native goodput divides delivered payload by sender elapsed bulk time, not receiver completion time; wall time includes process startup, probe/control phases, and the UDP grace period. This is an isolated virtual network, not a measured physical LAN.
