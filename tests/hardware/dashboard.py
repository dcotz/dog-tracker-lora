"""Local hardware console. The suite subprocess remains the only source of verdicts."""

import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time

import preflight as h
import private_paths
import suite

NAMES = dict(
    zip(
        suite.CASES,
        (
            "Devices & builds",
            "Receiver connections",
            "GPS freshness",
            "Battery & telemetry",
            "Private message",
            "Disconnect & recover",
            "Restart & persistence",
            "CSV & restoration",
        ),
    )
)
FIELDS = {
    "iphone_identifier": "iPhone • CoreDevice UUID",
    "tiff_node": "iPhone • expected radio ID",
    "tablet_serial": "Tablet • ADB serial",
    "berry_node": "Tablet • expected radio ID",
    "host": "Dashboard • local IPv4",
    "port": "Dashboard • HTTP port",
    "sarn_node": "Dashboard • expected radio ID",
    "sarn_host": "Radio • Wi-Fi IPv4",
    "sarn_port": "Radio • TCP port",
}
RISKS = {
    "H05": "Send one real TEST to the verified private group and read both chats.",
    "H06": "Disconnect and reconnect the selected mobile receivers.",
    "H07": "Stop and relaunch the selected mobile apps.",
    "H08": "Temporarily stop the dashboard for exclusive CSV recording and attempt restoration.",
}
ROOT = h.ROOT
REPORTS = ROOT / "test-reports/hardware"
NAVY, INK, PAPER, TEAL, MUTED = "#10243b", "#142e43", "#f0f4f7", "#007667", "#52697b"
COLORS = {"PASS": TEAL, "BLOCKED": "#9b5300", "FAIL": "#b13140", "RUNNING": "#145fc7"}


def validate(values):
    data = {k: values[k].strip() for k in FIELDS}
    for key in ("port", "sarn_port"):
        data[key] = int(data[key])
        if not 1 <= data[key] <= 65535:
            raise ValueError
    for key in ("host", "sarn_host"):
        addr = ipaddress.IPv4Address(data[key])
        if not addr.is_private or addr.is_multicast or addr.is_unspecified:
            raise ValueError
    if h.mapping(data)[0] != h.PASS:
        raise ValueError
    return data


def save_private(name, data):
    base = private_paths.directory()
    dest = base / name
    private_paths.ignored(dest)
    if os.path.lexists(dest):
        private_paths.input_path(dest)
    with tempfile.NamedTemporaryFile(mode="w", dir=private_paths.work(), delete=False) as tmp:
        try:
            json.dump(data, tmp, indent=2)
            tmp.flush()
            os.replace(tmp.name, dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return dest


def make_plan(channel, slots):
    return suite.messages.validate_plan(
        dict(
            case=secrets.token_hex(16),
            channel=channel.strip(),
            slots=slots,
            private_verified=True,
            expires=int(time.time()) + 3500,
        )
    )


def flags(cases, seconds, target, retry, plan=None):
    if not cases or not set(cases) <= NAMES.keys() or not 6 <= seconds <= 900:
        raise ValueError
    args = [*cases, "--seconds", str(seconds), "--auto-tabs"]
    if set(cases).intersection(("H02", "H03", "H04", "H05")) or (
        set(cases).intersection(("H06", "H07")) and target != "tablet"
    ):
        args.append("--signed-ios")
    if set(cases).intersection(RISKS) or retry and "H02" in cases:
        args.append("--automatic")
    if "H02" in cases and retry:
        args.append("--connect-saved")
    if "H05" in cases:
        if not plan:
            raise ValueError
        args += ["--source", "dashboard", "--plan", str(plan)]
    if set(cases).intersection(("H06", "H07")):
        if target not in ("both", "iphone", "tablet"):
            raise ValueError
        args += ["--target", target]
    if "H08" in cases:
        args.append("--handoff")
    return args


def verified_report(folder, cases, code, sha):
    import report_paths

    report_paths.guard(ROOT, "test-reports", folder / "report.json")
    data = json.loads((folder / "report.json").read_text())
    rows = data["cases"]
    from argparse import Namespace

    for case in cases:
        row = rows[case]
        if row["status"] == h.PASS:
            checks = row["checks"]
            if set(checks) != suite.inventory(
                case, Namespace(target=data.get("target"), source=data.get("source"))
            ) or any(v != h.PASS for v in checks.values()):
                raise ValueError
    if (
        data["selected"] != list(cases)
        or set(rows) != NAMES.keys()
        or data["checkout_sha"] != sha
        or code != data["exit_code"]
        or data["status"] != suite.overall(cases, rows)
        or suite.CODES[data["status"]] != code
    ):
        raise ValueError
    return data


def worker():
    import hil_progress

    def output(kind, text):
        print("@hil " + json.dumps([kind, text]), flush=True)

    hil_progress.sink = output
    return suite.main(sys.argv[2:])


if __name__ == "__main__" and sys.argv[1:2] == ["--worker"]:
    raise SystemExit(worker())

import bench_setup
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText


class Console:
    def __init__(self, root):
        self.root = root
        root.title("Dog Tracking  /  Hardware tests")
        root.geometry("1110x720")
        root.minsize(975, 635)
        root.configure(bg=PAPER)
        self.events = queue.Queue()
        self.buttons, self.rows = [], {}
        self.busy = False
        self.folder = None
        self.retry = tk.BooleanVar(value=False)
        self.seconds = tk.StringVar(value="180")
        self.target = tk.StringVar(value="both")
        preferences = private_paths.base() / "console.json"
        if preferences.exists():
            try:
                saved = json.loads(private_paths.input_path(preferences).read_text())
                if (
                    saved["target"] in ("tablet", "iphone", "both")
                    and 6 <= int(saved["seconds"]) <= 900
                ):
                    self.seconds.set(str(saved["seconds"]))
                    self.target.set(saved["target"])
            except Exception:
                pass  # Optional preferences never arm tests or enable Retry.
        top = tk.Frame(root, bg=NAVY, padx=22, pady=17)
        top.pack(fill="x")
        self.button(top, "Run backend", self.backend).pack(side="right", padx=6)
        self.button(top, "Message plan", self.plan).pack(side="right")
        self.button(top, "Bench setup", self.setup).pack(side="right")
        self.button(
            top, "Open guide", lambda: self.open(Path(__file__).with_name("README.md"))
        ).pack(side="right", padx=8)
        self.label(top, "DOG TRACKING     /     HARDWARE LAB", "#72daca", 11, True).pack(anchor="w")
        self.title = self.label(top, "Hardware acceptance", "white", 23, True)
        self.title.pack(anchor="w")
        bar = tk.Frame(root, bg=PAPER)
        bar.pack(fill="x", padx=18, pady=12)
        self.button(bar, "▶  Run all 8", lambda: self.start(tuple(NAMES))).pack(side="left")
        self.button(bar, "Observe H01–04", lambda: self.start(suite.CASES[:4])).pack(
            side="left", padx=6
        )
        self.label(bar, "Window (s)").pack(side="left", padx=4)
        sec = ttk.Spinbox(bar, from_=6, to=900, width=5, textvariable=self.seconds)
        sec.pack(side="left")
        self.label(bar, "H06–07").pack(side="left", padx=6)
        target = ttk.Combobox(
            bar,
            values=("both", "tablet", "iphone"),
            width=8,
            state="readonly",
            textvariable=self.target,
        )
        target.pack(side="left")
        retry = ttk.Checkbutton(bar, text="Retry saved radio", variable=self.retry)
        retry.pack(side="left", padx=7)
        self.options = [sec, target, retry]
        self.stop = ttk.Button(bar, text="Stop safely", state="disabled", command=self.cancel)
        self.stop.pack(side="right")
        body = tk.Frame(root, bg=PAPER)
        body.pack(fill="both", expand=True, padx=20)
        left = tk.Frame(body, bg="white", padx=12, pady=10)
        left.pack(side="left", fill="both", padx=(0, 12))
        self.label(left, "TEST CASES", MUTED, 11, True).grid(
            row=0, column=0, columnspan=4, sticky="w"
        )
        for i, (case, name) in enumerate(NAMES.items(), 1):
            left.rowconfigure(i, weight=1)
            self.label(left, case, TEAL, 12, True).grid(row=i, column=0, padx=4)
            self.label(left, name, INK, 13, True).grid(row=i, column=1, sticky="w", padx=7)
            status = self.label(left, "NOT RUN", MUTED, 11, True)
            status.configure(width=11)
            status.grid(row=i, column=2)
            self.rows[case] = status
            self.button(left, "Run", lambda c=case: self.start((c,))).grid(row=i, column=3)
        right = tk.Frame(body, bg=NAVY, padx=14, pady=12)
        right.pack(fill="both", expand=True)
        self.clock = self.label(right, "00:00", "#99b9d1", 13, True)
        self.clock.pack(anchor="e")
        self.label(right, "Live evidence", "white", 18, True).pack(anchor="w")
        self.log = ScrolledText(
            right,
            wrap="word",
            bg=NAVY,
            fg="#e1eff8",
            font=("Menlo", 12),
            width=35,
            height=10,
            bd=0,
            highlightthickness=0,
            state="disabled",
        )
        self.log.pack(fill="both", expand=True, pady=8)
        for tag, color in (("check", "#6de1bd"), ("attention", "#ffca79"), ("running", "#93c5ff")):
            self.log.tag_configure(tag, foreground=color)
        self.notice = self.label(
            root,
            "Keep devices unlocked with Dog Tracking in front. Active tests require confirmation.",
            INK,
            13,
            True,
        )
        self.notice.pack(fill="x", padx=20, pady=(12, 3))
        self.notice.configure(anchor="w", wraplength=935, justify="left")
        footer = tk.Frame(root, bg=PAPER)
        footer.pack(fill="x", padx=18, pady=10)
        self.open_result = ttk.Button(
            footer,
            text="View report",
            state="disabled",
            command=lambda: self.open(self.folder / "report.txt"),
        )
        self.open_result.pack(side="right")
        ttk.Button(footer, text="All reports", command=lambda: self.open(REPORTS)).pack(
            side="right"
        )
        self.location = self.label(footer, "No run selected", MUTED)
        self.location.pack(side="left")
        self.write(
            "Choose a test or run the suite. Evidence appears here as the runner checks each device."
        )
        self.write(
            "H01 checks devices, builds and backend. H02 also verifies live receivers. H03 and H04 share one listening window."
        )
        self.write("H05 sends a real message. H06–08 interrupt connections or apps.", "attention")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(150, self.poll)

    def label(self, parent, text, color=INK, size=12, bold=False):
        return tk.Label(
            parent,
            text=text,
            fg=color,
            bg=parent["bg"],
            font=("Helvetica", size, "bold" if bold else "normal"),
        )

    def button(self, parent, text, command):
        b = ttk.Button(parent, text=text, command=command)
        self.buttons.append(b)
        return b

    def open(self, path):
        if path.exists():
            subprocess.Popen(["open", str(path)])
        else:
            self.notice.config(text="No saved report here yet.")

    def write(self, text, tag="step"):
        self.log.config(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S  ") + text + "\n\n", tag)
        self.log.see("end")
        if int(self.log.index("end-1c").split(".")[0]) > 2000:
            self.log.delete("1.0", "201.0")
        self.log.config(state="disabled")

    def mark(self, c, status):
        self.rows[c].config(text=status, fg=COLORS.get(status, MUTED))

    def plan(self):
        win = tk.Toplevel(self.root)
        win.title("One private H05 challenge")
        win.transient(self.root)
        win.grab_set()
        form = ttk.Frame(win, padding=20)
        form.pack()
        ttk.Label(form, text="Check the exact private channel and slots on each radio.").grid(
            row=0, columnspan=2
        )
        ttk.Label(form, text="Channel name").grid(row=1, column=0, sticky="w")
        channel = ttk.Entry(form, width=28)
        channel.grid(row=1, column=1, pady=8)
        slots = {}
        for i, role in enumerate(suite.messages.ROLES, 2):
            ttk.Label(form, text=role + " slot").grid(row=i, column=0, sticky="w")
            slots[role] = ttk.Combobox(form, values=list(range(8)), state="readonly", width=24)
            slots[role].grid(row=i, column=1, pady=4)

        def save():
            try:
                plan = make_plan(channel.get(), {k: int(v.get()) for k, v in slots.items()})
                if not messagebox.askyesno(
                    "Verify private group",
                    "I verified that all three slots belong to my private group. Replace the local one-use plan? Never renew an uncertain send.",
                    default="no",
                    parent=win,
                ):
                    return
                save_private("h05.json", plan)
            except Exception:
                messagebox.showerror(
                    "Check the plan",
                    "Use an explicit private channel name and select all three slots. Check file permissions.",
                    parent=win,
                )
                return
            self.notice.config(text="One-use plan saved for 58 minutes. No message sent.")
            win.destroy()

        ttk.Button(form, text="Save one-use plan", command=save).grid(row=6, columnspan=2, pady=12)

    def backend(self):
        if self.busy:
            return
        try:
            cfg = json.loads(private_paths.config().read_text())
            validate({k: str(v) for k, v in cfg.items()})
            if cfg["host"] not in bench_setup.addresses():
                raise ValueError
        except Exception:
            messagebox.showerror("Run backend", "Check the saved mapping and this Mac’s local IPv4 in Bench setup.")
            return
        if not messagebox.askokcancel("Run backend",
                f"Check or start the trusted-LAN service on http://{cfg['host']}:{cfg['port']}/? "
                "Local viewers can see positions. The backend stays running after you close this window. "
                "Keep other receiver clients closed.", default="cancel"):
            return
        self.busy = True
        self.started = time.monotonic()
        self.proc = None
        self.title.configure(text="Checking backend")
        for button in self.buttons + self.options:
            button.configure(state="disabled")

        def launch():
            try:
                result = bench_setup.start(cfg, lambda text: self.events.put(("step", text)))
            except Exception:
                result = False, ("Backend not verified. Check the port, clean checkout, database, "
                                 "Wi-Fi receiver and competing clients. A service may still be running.")
            self.events.put(("backend", result))
        threading.Thread(target=launch, daemon=False).start()

    def setup(self):
        try:
            path = private_paths.config()
            data = json.loads(
                (
                    path if path.exists() else Path(__file__).with_name("config.example.json")
                ).read_text()
            )
        except Exception:
            messagebox.showerror(
                "Setup", "Check the private mapping file and permissions. Nothing was changed."
            )
            return
        win = tk.Toplevel(self.root)
        win.title("Bench setup")
        win.transient(self.root)
        win.grab_set()
        form = ttk.Frame(win, padding=20)
        form.pack()
        ttk.Label(form, text="Expected connections", font=("Helvetica", 18, "bold")).grid(
            row=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            form,
            text="Use ! plus eight lowercase hex digits. These assignments do not pair radios.",
        ).grid(row=1, columnspan=2, pady=10)
        fields = {}
        choices = {}
        for i, (key, label) in enumerate(FIELDS.items(), 2):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w")
            if key in ("iphone_identifier", "tablet_serial", "host", "sarn_host"):
                fields[key] = ttk.Combobox(form, width=42)
            else:
                fields[key] = ttk.Entry(form, width=42)
            fields[key].insert(0, str(data.get(key, "")))
            fields[key].grid(row=i, column=1, pady=4)

        destination = private_paths.base() / "h01.json"
        ttk.Label(form, text="Saved to " + str(destination), wraplength=560).grid(
            row=11, columnspan=2, sticky="w", pady=6)
        hint = ttk.Label(form, wraplength=560)
        hint.grid(row=12, columnspan=2, sticky="w")
        buttons = ttk.Frame(form)
        buttons.grid(row=13, columnspan=2, sticky="w")
        pending = queue.Queue()
        sources = {"iphone_identifier": ("iPhone", bench_setup.iphones),
                   "tablet_serial": ("USB", bench_setup.tablets),
                   "host": ("Mac", bench_setup.addresses)}

        def load(key, provider):
            try:
                items = provider()
            except Exception:
                items = None
            pending.put((key, items))

        def refresh(wifi=False):
            providers = {"sarn_host": ("Wi-Fi", bench_setup.radios)} if wifi else sources
            for b in buttons.winfo_children():
                b.configure(state="disabled")
            hint.configure(text="Looking for local announcements…" if wifi else
                           "Discovering devices… Unlock and trust the Mac if prompted.")
            remaining = set(providers)
            summary = []

            def collect():
                if not win.winfo_exists():
                    return
                while not pending.empty():
                    key, items = pending.get_nowait()
                    remaining.remove(key)
                    label = providers[key][0]
                    summary.append(f"{label}: {len(items)}" if items is not None else f"{label}: tool unavailable")
                    choices[key] = items or {}
                    fields[key].configure(values=list(choices[key]))
                if remaining:
                    win.after(150, collect)
                else:
                    for b in buttons.winfo_children():
                        b.configure(state="normal")
                    hint.configure(text="   ·   ".join(summary) + "   —   Choose a device from its dropdown.")
            for key, (_, provider) in providers.items():
                threading.Thread(target=load, args=(key, provider), daemon=True).start()
            collect()

        def select(key):
            value = choices[key][fields[key].get()]
            if key == "sarn_host":
                value, port = value
                fields["sarn_port"].delete(0, "end")
                fields["sarn_port"].insert(0, str(port))
            fields[key].set(value)

        for key in (*sources, "sarn_host"):
            fields[key].bind("<<ComboboxSelected>>", lambda event, k=key: select(k))
        ttk.Button(buttons, text="Refresh devices", command=refresh).pack(side="left")
        ttk.Button(buttons, text="Find Wi-Fi radios", command=lambda: refresh(True)).pack(side="left")
        refresh()

        def save():
            try:
                new = validate({k: e.get() for k, e in fields.items()})
                if not messagebox.askokcancel(
                    "Save bench mapping",
                    "Replace this checkout’s private h01.json? The running dashboard and paired radios will not be changed.",
                    parent=win,
                ):
                    return
                save_private("h01.json", new)
            except Exception:
                messagebox.showerror(
                    "Cannot save",
                    "Check device IDs, three distinct radio IDs, private IPv4 addresses, port numbers and file permissions.",
                    parent=win,
                )
                return
            win.destroy()
            self.notice.config(
                text="Saved locally. If the dashboard endpoint changed, check its launcher mapping separately."
            )

        ttk.Button(form, text="Save mapping", command=save).grid(
            row=13, column=1, sticky="e", pady=12
        )

    def start(self, cases):
        if self.busy:
            return
        try:
            self.sha = h.checkout()[1]
            validate({k: str(v) for k, v in json.loads(private_paths.config().read_text()).items()})
            seconds = int(self.seconds.get())
            if not 6 <= seconds <= 900:
                raise ValueError
        except Exception:
            messagebox.showerror(
                "Preflight",
                "Check Bench setup, a clean Git checkout and a window of 6–900 seconds.",
            )
            return
        risks = [v for c, v in RISKS.items() if c in cases]
        if self.retry.get() and "H02" in cases:
            risks.append("Allow one saved receiver retry on an idle disconnected device.")
        if "H08" in cases:
            import importlib.util

            if any(
                importlib.util.find_spec(m) is None for m in ("meshtastic", "fastapi", "uvicorn")
            ):
                messagebox.showerror(
                    "H08 requires the bench Python",
                    "Launch with HIL_PYTHON set to the same Python as the verified dashboard. Install backend requirements first. No tests started.",
                )
                return
        plan = None
        if "H05" in cases:
            plan = private_paths.base() / "h05.json"
            try:
                suite.messages.plan(plan)
            except Exception:
                messagebox.showerror(
                    "Message authorisation",
                    "Provide a fresh private h05.json as described in the guide. No tests started.",
                )
                return
        if risks and not messagebox.askokcancel(
            "Live hardware actions",
            "Idle bench only. Do not use during a hike.\n\n"
            + "\n\n".join(risks)
            + "\n\nStart this run?",
            default="cancel",
        ):
            return
        args = flags(cases, seconds, self.target.get(), self.retry.get(), plan)
        if "--signed-ios" in args and not (
            os.environ.get("DOG_TRACKING_INSTALLED_XCTESTRUN")
            or (private_paths.base() / "Handheld.xctestrun").is_file()
        ):
            messagebox.showerror(
                "Missing runner plan",
                "Install the signed runner and provide its original plan. See Open guide.",
            )
            return
        try:
            save_private("console.json", dict(seconds=seconds, target=self.target.get()))
        except Exception:
            messagebox.showerror("Local inputs", "Cannot verify the private preferences path.")
            return
        self.cases = cases
        self.folder = None
        self.started = time.monotonic()
        self.busy = True
        self.cancelled = False
        self.proc = None
        self.clock.configure(text="00:00")
        for c in NAMES:
            self.mark(c, "QUEUED" if c in cases else "NOT RUN")
        for b in self.buttons + self.options:
            b.configure(state="disabled")
        self.open_result.configure(state="disabled")
        self.location.configure(text="Preparing run…")
        self.title.configure(text="Starting checks")
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.notice.configure(
            text="Keep both devices unlocked. Approve USB trust or UI Automation on the device if prompted."
        )
        self.write("Starting " + ", ".join(cases) + "  •  " + self.sha[:8], "running")
        threading.Thread(target=self.launch, args=(args,), daemon=False).start()

    def launch(self, args):
        # Keep the secret in an OS pipe, never in the GUI, arguments, or log.
        key = None
        try:
            if "H05" in self.cases:
                import getpass

                self.events.put(
                    ("step", "Checking Keychain access. Allow the request on the Mac if prompted.")
                )
                key = subprocess.Popen(
                    [
                        "/usr/bin/security",
                        "find-generic-password",
                        "-s",
                        "DogTracking-HIL",
                        "-a",
                        getpass.getuser(),
                        "-w",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            env = dict(os.environ, TMPDIR=str(private_paths.work()))
            env["PATH"] = (
                str(Path.home() / "Library/Android/sdk/platform-tools")
                + ":/usr/local/bin:/opt/homebrew/bin:/usr/sbin:"
                + env["PATH"]
            )
            with subprocess.Popen(
                [sys.executable, "-Bu", str(Path(__file__).resolve()), "--worker", *args],
                cwd=ROOT,
                env=env,
                stdin=key.stdout if key else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
            ) as proc:
                if key:
                    key.stdout.close()
                self.events.put(("process", proc))
                for line in proc.stdout:
                    if line.startswith("@hil "):
                        self.events.put(json.loads(line[5:]))
                code = proc.wait()
        except Exception:
            code = 3
        finally:
            if key and key.poll() is None:
                key.terminate()
        self.events.put(("done", code))

    def poll(self):
        try:
            while not self.events.empty():
                kind, text = self.events.get_nowait()
                if kind == "backend":
                    ok, message = text
                    self.busy = False
                    for button in self.buttons + self.options:
                        button.configure(state="normal")
                    self.options[1].configure(state="readonly")
                    self.title.configure(text="Backend ready" if ok else "Backend not verified")
                    self.notice.configure(text=message)
                    self.write(message, "check" if ok else "attention")
                elif kind == "process":
                    self.proc = text
                    self.stop.configure(state="normal")
                elif kind == "folder":
                    if re.fullmatch(r"\d{4}-\d\d-\d\d_run-\d{3,}", text):
                        self.folder = REPORTS / text
                        self.location.configure(text=text + "   •   " + self.sha[:8])
                elif kind == "done":
                    self.finish(text)
                elif kind == "case":
                    self.mark(*text.split(" ", 1))
                else:
                    if kind == "running":
                        for c in text.split():
                            self.mark(c, "RUNNING")
                        self.title.configure(text="Running " + text)
                    if kind in ("step", "attention"):
                        self.notice.configure(text=text)
                    self.write(text, kind)
            if self.busy:
                elapsed = int(time.monotonic() - self.started)
                self.clock.configure(text=f"{elapsed//60:02}:{elapsed%60:02}")
        finally:
            self.root.after(150, self.poll)

    def finish(self, code):
        self.busy = False
        self.stop.configure(state="disabled")
        for b in self.buttons + self.options:
            b.configure(state="normal")
        self.options[1].configure(state="readonly")
        try:
            report = verified_report(self.folder, self.cases, code, self.sha)
            for c, row in report["cases"].items():
                self.mark(c, row["status"])
                if c in self.cases and row.get("reason"):
                    self.write(c + " · " + row["reason"], "attention")
            summary = report["status"]
            self.open_result.configure(state="normal")
        except Exception:
            for c in self.cases:
                self.mark(c, "BLOCKED")
            summary = "INCOMPLETE"
            self.write(
                "No matching complete report. Check private inputs, dependencies and bench restoration.",
                "attention",
            )
        self.title.configure(text="Selected tests  ·  " + summary)
        self.notice.configure(
            text=(
                "Results saved. Open the report for the full check list."
                if summary == "PASS"
                else "Review the evidence and confirm bench restoration before continuing. Never resend an uncertain message."
            )
        )
        self.write(f"{summary}  •  exit {code}", "check" if summary == "PASS" else "attention")

    def cancel(self):
        if self.busy and self.proc and self.proc.poll() is None and not self.cancelled:
            self.cancelled = True
            self.stop.configure(state="disabled")
            self.write("Stop requested. Wait for cleanup and verify restoration.", "attention")
            self.proc.send_signal(signal.SIGINT)

    def close(self):
        if self.busy:
            messagebox.showinfo("Test running", "Stop safely and wait for cleanup before closing.")
        else:
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Console(root)
    root.mainloop()
