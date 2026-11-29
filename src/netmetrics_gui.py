"""Desktop interface for the CPSC 462 TCP and UDP metric application."""
from __future__ import annotations

import ipaddress
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from netmetrics import Server, TrialConfig, run_trial, write_csv

TEAM = 'Salvatore DeLuca, Atticus Usseglio, & Ryan Miller'
LOCAL = 'This computer'
REMOTE = 'Remote lab server'


def trial_plan(protocol, duration, rate, size, samples, repeats):
    if protocol not in ('Both', 'TCP', 'UDP'):
        raise ValueError('Choose Both, TCP, or UDP.')
    repeats = int(repeats)
    if not 1 <= repeats <= 10:
        raise ValueError('Repetitions must be between 1 and 10.')
    protocols = ('TCP', 'UDP') if protocol == 'Both' else (protocol,)
    settings = float(duration), float(rate), int(size), int(samples)
    return [
        TrialConfig(p, *settings)
        for index in range(repeats)
        for p in (protocols if index % 2 == 0 else protocols[::-1])
    ]


def endpoint_for(mode, host, port):
    if mode == LOCAL:
        return None
    address = str(ipaddress.IPv4Address(host.strip()))
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError('TCP port must be between 1 and 65535.')
    return address, port


def run_batch(endpoint, plan, stop, on_row, on_trial, *, cooldown=.3):
    def measure(address):
        for index, config in enumerate(plan, 1):
            if stop.is_set():
                return
            on_trial(index, config.protocol)
            on_row(run_trial(*address, config))
            if index < len(plan) and stop.wait(cooldown):
                return

    if endpoint is not None:
        measure(endpoint)
        return
    with Server('127.0.0.1', 0) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            measure(('127.0.0.1', server.port))
        finally:
            server.shutdown()
            worker.join()


class MetricsApp:
    def __init__(self, window):
        self.window = window
        window.title('NetMetrics | CPSC 462')
        window.geometry('970x600')
        window.minsize(850, 520)
        self.settings = {}
        self.controls = []
        self.rows = []
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.running = False
        self.closing = False
        self.last_endpoint = LOCAL

        base = ttk.Frame(window, padding=22)
        base.pack(fill='both', expand=True)
        ttk.Label(base, text='TCP and UDP Metric Application', font=('TkDefaultFont', 24, 'bold')).pack(anchor='w')
        ttk.Label(base, text=TEAM).pack(anchor='w', pady=(4, 15))
        form = ttk.LabelFrame(base, text='Trial settings', padding=12)
        form.pack(fill='x')
        self.field(form, 'mode', 'Server', LOCAL, 0, 0, (LOCAL, REMOTE), 19)
        self.host = self.field(form, 'host', 'IPv4 address', '127.0.0.1', 0, 1)
        self.port = self.field(form, 'port', 'TCP port', '46200', 0, 2)
        self.field(form, 'protocol', 'Protocol', 'Both', 0, 3, ('Both', 'TCP', 'UDP'))
        fields = [
            ('duration', 'Duration (s)', '2'),
            ('rate', 'Payload rate (Mbps)', '1'),
            ('size', 'Payload bytes', '1024'),
            ('samples', 'RTT probes', '10'),
            ('repeats', 'Trials per protocol', '3'),
        ]
        for i, (key, label, value) in enumerate(fields):
            self.field(form, key, label, value, 2, i)

        actions = ttk.Frame(base)
        actions.pack(fill='x', pady=(14, 8))
        self.run_button = ttk.Button(actions, text='Run trials', command=self.start)
        self.stop_button = ttk.Button(actions, text='Stop after trial', command=self.request_stop, state='disabled')
        self.export_button = ttk.Button(actions, text='Export CSV', command=self.export, state='disabled')
        self.clear_button = ttk.Button(actions, text='Clear results', command=self.clear, state='disabled')
        for button in (self.run_button, self.stop_button, self.export_button, self.clear_button):
            button.pack(side='left', padx=(0, 8))
        self.progress = ttk.Progressbar(actions, mode='determinate', length=160)
        self.progress.pack(side='right')

        labels = ('Trial', 'Protocol', 'Mean RTT (ms)', 'Goodput (Mbps)', 'UDP loss (%)', 'Received / sent', 'RTT replies')
        table_frame = ttk.Frame(base)
        table_frame.pack(fill='both', expand=True)
        self.table = ttk.Treeview(table_frame, columns=labels, show='headings', selectmode='browse')
        for label, width in zip(labels, (54, 80, 117, 135, 110, 129, 94)):
            self.table.heading(label, text=label)
            self.table.column(label, width=width, minwidth=min(width, 68), anchor='center')
        scroll = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.status = tk.StringVar(value='Ready. Local mode starts a loopback server automatically.')
        ttk.Label(base, textvariable=self.status, wraplength=790).pack(anchor='w', pady=(10, 0))
        self.settings['mode'].trace_add('write', lambda *_: self.update_fields())
        self.update_fields()
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.after(80, self.poll)

    def field(self, form, key, label, value, row, column, choices=(), width=13):
        ttk.Label(form, text=label).grid(row=row, column=column, sticky='w', padx=(0, 12))
        variable = tk.StringVar(value=value)
        self.settings[key] = variable
        if choices:
            widget = ttk.Combobox(form, textvariable=variable, values=choices, width=width, state='readonly')
        else:
            widget = ttk.Entry(form, textvariable=variable, width=width)
        widget.grid(row=row + 1, column=column, sticky='w', padx=(0, 12), pady=(3, 9))
        self.controls.append(widget)
        return widget

    def update_fields(self):
        for widget in self.controls:
            widget.configure(state='disabled' if self.running else
                             'readonly' if isinstance(widget, ttk.Combobox) else 'normal')
        if self.running or self.settings['mode'].get() == LOCAL:
            self.host.configure(state='disabled')
            self.port.configure(state='disabled')
        self.run_button.configure(state='disabled' if self.running else 'normal')
        state = 'normal' if self.rows and not self.running else 'disabled'
        self.export_button.configure(state=state)
        self.clear_button.configure(state=state)
        self.stop_button.configure(state='normal' if self.running and not self.stop_event.is_set() else 'disabled')

    def start(self):
        values = {key: var.get() for key, var in self.settings.items()}
        try:
            plan = trial_plan(*(values[key] for key in ('protocol', 'duration', 'rate', 'size', 'samples', 'repeats')))
            endpoint = endpoint_for(values['mode'], values['host'], values['port'])
        except (ValueError, TypeError) as exc:
            messagebox.showerror('Invalid trial settings', str(exc), parent=self.window)
            return
        self.last_endpoint = LOCAL if endpoint is None else f'{endpoint[0]}:{endpoint[1]}'
        self.stop_event.clear()
        self.running = True
        self.completed_batch_rows = 0
        self.progress.configure(maximum=len(plan), value=0)
        self.status.set(f'Running {len(plan)} trials on {self.last_endpoint}.')
        self.update_fields()
        threading.Thread(target=self.worker, args=(endpoint, plan), daemon=True).start()

    def worker(self, endpoint, plan):
        try:
            run_batch(endpoint, plan, self.stop_event,
                      lambda row: self.events.put(('row', row)),
                      lambda i, p: self.events.put(('trial', (i, len(plan), p))))
        except (OSError, EOFError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            self.events.put(('error', str(exc)))
        else:
            self.events.put(('done', self.stop_event.is_set()))

    def poll(self):
        while True:
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if event == 'trial':
                index, total, protocol = payload
                if not self.stop_event.is_set():
                    self.status.set(f'{self.last_endpoint}  |  Trial {index} of {total} ({protocol})')
            elif event == 'row':
                self.add_row(payload)
                self.completed_batch_rows += 1
                self.progress.configure(value=self.completed_batch_rows)
            else:
                self.running = False
                if self.closing:
                    self.window.destroy()
                    return
                self.update_fields()
                if event == 'error':
                    self.status.set(f'Trial error. {len(self.rows)} completed records are available.')
                    messagebox.showerror('Trial error', payload, parent=self.window)
                else:
                    action = 'Stopped' if payload else 'Completed'
                    self.status.set(f'{action} on {self.last_endpoint}. '
                                    f'{len(self.rows)} records available for export.')
        self.window.after(80, self.poll)

    def add_row(self, row):
        def format_value(value):
            return f'{value:.3f}' if value != '' else '—'
        self.rows.append(row)
        item = self.table.insert('', 'end', values=(
            len(self.rows), row['protocol'], format_value(row['rtt_mean_ms']),
            format_value(row['goodput_mbps']), format_value(row['udp_loss_percent']),
            f"{row['messages_received']} / {row['messages_sent']}",
            f"{row['rtt_samples_received']} / {row['rtt_samples_sent']}",
        ))
        self.table.see(item)

    def request_stop(self):
        self.stop_event.set()
        self.status.set('Stopping after the active trial returns.')
        self.update_fields()

    def close(self):
        if self.running:
            self.closing = True
            self.request_stop()
        else:
            self.window.destroy()

    def clear(self):
        self.rows.clear()
        self.table.delete(*self.table.get_children())
        self.progress.configure(value=0)
        self.status.set('Results cleared.')
        self.update_fields()

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.window, title='Export trial results',
                                            defaultextension='.csv', initialfile='netmetrics_results.csv',
                                            filetypes=[('CSV files', '*.csv')])
        if not path:
            return
        try:
            # A save dialog confirms any existing target. Write the current table once.
            from pathlib import Path
            from tempfile import NamedTemporaryFile
            target = Path(path)
            with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                staged = Path(temporary.name)
            try:
                write_csv(staged, self.rows)
                staged.replace(target)
            finally:
                staged.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            messagebox.showerror('CSV export failed', str(exc), parent=self.window)
            return
        self.status.set(f'Exported {len(self.rows)} records to {target.name}.')


def main():
    window = tk.Tk()
    MetricsApp(window)
    window.mainloop()


if __name__ == '__main__':
    main()
