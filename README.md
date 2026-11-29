# NetMetrics

NetMetrics is a Python-based network performance analysis application designed to evaluate and compare TCP and UDP transport-layer protocols through controlled network experiments.

The application uses a client-server architecture to measure payload goodput, round-trip latency (RTT), and UDP packet loss. It provides both a graphical desktop interface and a command-line interface, supporting local and remote network testing.

## Features

- TCP and UDP performance comparison
- Round-trip latency measurement
- Payload goodput measurement
- UDP packet loss detection
- Configurable transmission rates, payload sizes, and test durations
- Local and remote client-server testing
- Graphical and command-line interfaces
- CSV results export
- Automated software verification

## Experimental Validation

NetMetrics was evaluated through 85 experimental trials and 18 passing automated tests. Testing included loopback communication, controlled UDP message omission, and isolated virtual network experiments with configurable network-layer packet loss.

The virtual network experiments demonstrated TCP's retransmission and reliable delivery mechanisms compared to UDP's lack of guaranteed delivery under controlled network impairment.

## Technologies

- Python
- TCP/IP and UDP
- Socket programming
- Tkinter
- Multithreading
- Linux network namespaces
- Virtual Ethernet interfaces
- CSV data analysis

Developed as a final project for CPSC 462: Computer Networks at Embry-Riddle Aeronautical University.
