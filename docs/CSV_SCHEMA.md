# Results CSV fields

One row represents one completed protocol trial. Decimal numbers use a period. A blank RTT value means no measured echo returned. TCP UDP-loss values are blank because application delivery cannot reveal TCP segment loss. `duration` and `rtt_samples` are requested configuration; `messages_sent` and `rtt_samples_received` are actual observations.

| Field | Meaning and units |
| --- | --- |
| run_id | Random 128-bit trial token as 32 hexadecimal characters |
| timestamp_utc | UTC ISO timestamp at completed result collection |
| version | Prototype version |
| host | Client supplied IPv4 destination or hostname |
| port | Server TCP control port |
| protocol | TCP or UDP data path |
| duration | Requested maximum time to schedule bulk sends, seconds |
| rate_mbps | Configured payload pacing ceiling, decimal Mbps |
| payload_size | Payload bytes per bulk message excluding application headers |
| rtt_samples | Requested measured echo probes, excluding two warmups |
| messages_sent | Actual bulk messages successfully submitted by the client |
| messages_received | Unique valid bulk messages observed by server before finalization |
| payload_bytes_sent | messages_sent multiplied by payload_size |
| payload_bytes_received | messages_received multiplied by payload_size |
| send_elapsed_s | Monotonic elapsed bulk sending interval including pacing and final wait |
| goodput_mbps | payload_bytes_received times 8 divided by send_elapsed_s and 1000000 |
| udp_loss_percent | Missing unique messages as percent of actual messages_sent; blank for TCP |
| duplicates | Repeated valid sequence identifiers; counted once in received messages |
| out_of_order | First receipt of a unique sequence below the highest sequence already seen |
| invalid_data_frames | Data frames with a valid token but wrong payload size or sequence range |
| rtt_samples_sent | Measured RTT probes attempted, excluding warmups |
| rtt_samples_received | Measured matching echoes received before timeout |
| rtt_timeouts | rtt_samples_sent minus rtt_samples_received |
| rtt_mean_ms | Arithmetic mean of successful measured RTTs, milliseconds |
| rtt_min_ms | Minimum successful measured RTT, milliseconds |
| rtt_max_ms | Maximum successful measured RTT, milliseconds |

Control messages and probe traffic are excluded from bulk byte counters. Frames with unrelated tokens or source addresses are ignored and not included in invalid_data_frames. A failed trial prints an error and does not add a successful row. The tool is a serial writer: do not have multiple processes append to one CSV concurrently.
