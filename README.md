# CPSC 462 TCP and UDP Metric Application

Version 1.0 · Salvatore DeLuca, Atticus Usseglio, & Ryan Miller

NetMetrics compares TCP and UDP with matched settings. The desktop interface starts its own localhost server, shows trial results as they arrive, and exports a CSV. The command line client and server can also be used from separate lab computers.

## Run the desktop interface

Use Python 3.10 or later with Tkinter. Run `python3 -m tkinter` to check that Tk is available. No third-party Python packages are used. On Windows, use `py -3` where the examples use `python3`.

1. Unzip the package and open a terminal in **CPSC 462 Application**.
2. Run `python3 netmetrics_gui.py`.
3. Leave **This computer** and **Both** selected. Click **Run trials**.
4. Inspect RTT, goodput, UDP loss and sent/received counts. Click **Export CSV** and choose an output location. Export saves all displayed trials. **Clear results** resets the current table.
5. **Stop after trial** retains completed rows and prevents the next trial from starting. If a remote peer stalls, the current trial may wait for its socket timeout.

## Command line and lab mode

On the same computer, open two terminals:

```sh
python3 netmetrics.py server
python3 netmetrics.py client --output local_results.csv
```

For a two-computer run, start the server on an authorized lab machine using `python3 netmetrics.py server --bind SERVER_IPV4 --port 46200`. Replace `SERVER_IPV4` with that computer's lab IPv4 address. On the client, select **Remote lab server** in the GUI or run `python3 netmetrics.py client --host SERVER_IPV4 --port 46200 --output lan_results.csv`. Run one client at a time. The client needs to reach TCP port 46200 (or the specified TCP port) and the ephemeral UDP port announced by the server for each UDP trial. Use a controlled lab network and close the server after use. The application does not provide authentication or encryption.

A transport failure can leave prior rows available. The CLI appends completed records after checking any existing CSV header. The GUI exports a snapshot of the displayed rows. See `CSV_SCHEMA.md` for units and fields.

## Measurements and limits

- **RTT (ms)** is elapsed time for a matching application echo. Two warm-ups are excluded. UDP echo timeouts are tracked separately, and only replies contribute to the mean.
- **Goodput (Mbps)** is unique payload bytes received × 8 ÷ measured bulk-send seconds ÷ 1,000,000. Setup, echoes, headers and the UDP grace interval are excluded from the timing denominator.
- **UDP loss (%)** is 100 × (actual sent − unique received) ÷ actual sent. A 250 ms grace period allows late bulk deliveries. Duplicate IDs count once. TCP loss is blank because TCP retransmissions are not exposed by this application.
- **Bounds.** A trial accepts 0.1–2.0 Mbps offered payload, a 0.25–5 s send window, 64–1,200 byte payloads, and 1–20 RTT probes. A batch allows 1–10 trials per protocol. Each trial schedules up to 1.25 MB of bulk payload. Headers, echoes and TCP retransmissions add wire traffic.

## Reproduce the checks

```sh
python3 -m unittest discover -s tests -v
python3 measure_loopback.py --output-dir my_evidence
```

The packaged evidence records 20 trials, with five per protocol at 0.5 and 1.0 Mbps. It also records the output of 18 passing automated tests. These trials used one macOS computer over IPv4 loopback. They measure local application behavior. Cross-host LAN behavior and other operating systems remain unverified.

## References

- TCP: https://www.rfc-editor.org/rfc/rfc9293.html
- UDP: https://www.rfc-editor.org/rfc/rfc768.html
- UDP usage guidance: https://www.rfc-editor.org/rfc/rfc8085.html
