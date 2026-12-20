"""The head's one link: Arm Doctor holds it, and every page talks to Arm Doctor.

Before, the Follow page and Arm Doctor's Move page each opened their own Web Bluetooth link to the head.
The head takes one link at a time, and Chrome forgot the head on every page reload. Now Arm Doctor connects
to BunnyHead over Bluetooth once, when it starts, keeps the link up by itself and reconnects when it drops.
The pages only call Arm Doctor (/api/head_status, /api/head_send, /api/head_reconnect), so they never
connect anything and a reload changes nothing.

It needs the `bleak` package (Bluetooth from Python): ARM_DOCTOR.bat installs it the first time.
The head's firmware doesn't change: the same text lines as before, over the same Nordic UART service.

If the head later moves onto the servo bus, only this file changes: the pages and their calls stay the same.
"""
import asyncio, collections, threading, time

NAME = "BunnyHead"
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"   # write text lines here, newline-terminated
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"   # the head's answers arrive here as notifications
CHUNK = 20                                          # bytes per write: fits any Bluetooth link
PING_EVERY = 2.0                                    # s between PINGs while connected
SILENT_DROP = 7.0                                   # s without any answer: the link is dead (the head restarted?), connect again
RETRY_EVERY = 2.0                                   # s between tries while the head isn't found
CAMERA = ("E ",)                                    # camera lines: only the newest one matters, older ones are dropped


def _short(e):
    s = str(e) or type(e).__name__
    return s if len(s) < 160 else s[:157] + "..."


class HeadLink:
    """One Bluetooth link to the head, kept up in a background thread."""

    def __init__(self, name=NAME):
        self.name = name
        self.state = "starting"        # starting, searching, connecting, connected, no-bleak
        self.error = ""
        self.lines = collections.deque(maxlen=60)   # (time, line) answers from the head
        self.cond = threading.Condition()
        self.cmds = collections.deque()             # commands, in order
        self.camera = None                          # the newest camera line, if one is waiting
        self.hold_until = 0.0                       # camera lines are dropped until then (a manual test has the head)
        self.kick = False                           # drop the link and connect again
        self.connected_at = 0.0
        self.last_heard = 0.0
        self.drops = 0
        self.boot = ""                              # why the head last started, from STATUS ("brownout" = servos pulled its power down)
        self.links = None                           # how many Bluetooth links the head says it has
        self.loop = None
        self.wake = None

    # ------------------------------------------------------------ called from the web server's threads
    def start(self):
        try:
            import bleak  # noqa: F401
        except ImportError:
            self.state = "no-bleak"
            self.error = ("Arm Doctor can't use Bluetooth yet: the 'bleak' add-on isn't installed. Close Arm Doctor and "
                          "double-click ARM_DOCTOR.bat again (it installs it), or run: .venv\\Scripts\\python.exe -m pip install bleak")
            return self
        threading.Thread(target=self._thread, name="head-link", daemon=True).start()
        return self

    def connected(self):
        return self.state == "connected"

    def send(self, line, expect=None, timeout=1.5, hold=0):
        """Queue one line for the head. With `expect`, wait for the head's answer that starts with it and return it."""
        line = " ".join(str(line).split())[:120]
        if not line: return {"ok": False, "error": "empty line", **self.status()}
        if not self.connected(): return {"ok": False, "error": self._why(), **self.status()}
        t0 = time.time()
        if hold: self.hold_until = max(self.hold_until, t0 + float(hold))
        if line.startswith(CAMERA) and not expect:
            if t0 < self.hold_until: return {"ok": True, "held": True, **self.status()}
            self.camera = line
        else:
            self.cmds.append(line)
        self._nudge()
        reply = self._wait_for(expect, t0, timeout) if expect else None
        out = {"ok": True, **self.status()}
        if expect:
            out["reply"] = reply
            if reply is None: out["ok"] = False; out["error"] = f"the head didn't answer {line.split()[0]}"
        return out

    def reconnect(self):
        self.kick = True
        self._nudge()
        return self.status()

    def status(self):
        now = time.time()
        last = self.lines[-1] if self.lines else None
        return {"head": self.state, "connected": self.connected(), "head_error": "" if self.connected() else self._why(),
                "reply": last[1] if last else "", "reply_age": round(now - last[0], 1) if last else None,
                "up_s": round(now - self.connected_at) if self.connected() else 0,
                "drops": self.drops, "boot": self.boot, "links": self.links}

    def _why(self):
        if self.state == "no-bleak": return self.error
        if self.state == "connected": return ""
        return self.error or f"looking for {self.name}…"

    def _wait_for(self, prefix, t0, timeout):
        end = t0 + timeout
        with self.cond:
            while True:
                for t, l in reversed(self.lines):
                    if t < t0: break
                    if l.startswith(prefix): return l
                    if l.startswith("err"): return l
                left = end - time.time()
                if left <= 0: return None
                self.cond.wait(left)

    def _nudge(self):
        if self.loop and self.wake:
            try: self.loop.call_soon_threadsafe(self.wake.set)
            except RuntimeError: pass

    # ------------------------------------------------------------ the link itself (its own thread and event loop)
    def _thread(self):
        try:                                            # Windows: Bluetooth from Python wants this thread free of COM apartment rules
            from bleak.backends.winrt.util import uninitialize_sta
            uninitialize_sta()
        except Exception:
            pass
        asyncio.run(self._main())

    async def _main(self):
        self.loop = asyncio.get_running_loop()
        self.wake = asyncio.Event()
        while True:
            self.kick = False
            try:
                await self._session()
            except Exception as e:
                self.error = "Bluetooth: " + _short(e)
            if self.state == "connected": self.drops += 1
            self.state = "searching"
            self.wake.clear()
            try: await asyncio.wait_for(self.wake.wait(), RETRY_EVERY)
            except asyncio.TimeoutError: pass

    async def _session(self):
        from bleak import BleakClient, BleakScanner
        self.state = "searching"
        dev = await BleakScanner.find_device_by_name(self.name, timeout=6.0)
        if dev is None:
            self.error = (f"{self.name} not found. Is the head powered (the arm's 12 V on)? Close any phone app that holds it. "
                          f"If Windows Settings → Bluetooth & devices lists {self.name}, remove it there.")
            return
        self.state = "connecting"
        gone = asyncio.Event()
        loop = self.loop

        def on_gone(_client):
            loop.call_soon_threadsafe(gone.set)
            loop.call_soon_threadsafe(self.wake.set)

        buf = bytearray()

        def hear(_sender, data):
            nonlocal buf
            buf += data
            while b"\n" in buf:
                raw, _, rest = bytes(buf).partition(b"\n")
                buf = bytearray(rest)
                line = raw.decode("utf-8", "replace").strip()
                if line: self._heard(line)
            if len(buf) > 300: buf = bytearray()

        async with BleakClient(dev, disconnected_callback=on_gone, timeout=15.0) as c:
            await c.start_notify(NUS_TX, hear)
            self.state = "connected"; self.error = ""
            self.connected_at = self.last_heard = time.time()
            self.cmds.clear(); self.camera = None
            await self._write(c, "STATUS")               # why it last started, and how many links it has
            last_ping = time.time()
            while not gone.is_set() and c.is_connected and not self.kick:
                now = time.time()
                if now - self.last_heard > SILENT_DROP:
                    self.error = f"the head stopped answering for {SILENT_DROP:.0f} s (did it restart?), connecting again"
                    break
                if self.cmds: await self._write(c, self.cmds.popleft()); continue
                if self.camera and now >= self.hold_until:
                    line, self.camera = self.camera, None
                    await self._write(c, line); continue
                if now - last_ping > PING_EVERY:
                    last_ping = now; await self._write(c, "PING"); continue
                self.wake.clear()
                try: await asyncio.wait_for(self.wake.wait(), 0.1)
                except asyncio.TimeoutError: pass
            if self.kick: self.error = "reconnecting (asked from a page)"
            elif gone.is_set() and not self.error: self.error = "the link dropped, connecting again"

    async def _write(self, c, line):
        b = (line + "\n").encode()
        for i in range(0, len(b), CHUNK):
            await c.write_gatt_char(NUS_RX, b[i:i + CHUNK], response=False)

    def _heard(self, line):
        now = time.time()
        self.last_heard = now
        if " boot " in f" {line} ":
            w = line.split()
            try: self.boot = w[w.index("boot") + 1]
            except (ValueError, IndexError): pass
            try: self.links = int(w[w.index("bluetooth") + 1])
            except (ValueError, IndexError): pass
        with self.cond:
            self.lines.append((now, line))
            self.cond.notify_all()


class FakeHead(HeadLink):
    """Arm Doctor --demo: a head that answers like the real one, with no Bluetooth."""

    def start(self):
        self.state = "connected"; self.connected_at = time.time(); self.boot = "power-on"; self.links = 1
        self.rng = [30, 90, 150, 90, 115]
        return self

    def reconnect(self): return self.status()

    def send(self, line, expect=None, timeout=1.5, hold=0):
        line = " ".join(str(line).split())[:120]
        w = line.split(); cmd = w[0].upper() if w else ""
        if cmd == "RANGE" and len(w) >= 5 and w[1].upper() == "ROLL": self.rng[0:3] = [int(float(x)) for x in w[2:5]]
        if cmd == "RANGE" and len(w) >= 4 and w[1].upper() == "EARS": self.rng[3:5] = [int(float(x)) for x in w[2:4]]
        ans = {"PING": "pong face idle ears 8.0 mood -", "SERVO": "ok servo " + " ".join(w[1:]),
               "STATUS": "face idle ears 8.0 roll 0.0 bluetooth 1 camera off wifi off boot power-on",
               "RANGE": "range roll {} {} {} ears {} {}".format(*self.rng)}.get(cmd, "" if cmd == "E" else "ok " + line.lower())
        if ans: self._heard(ans)
        out = {"ok": True, **self.status()}
        if expect: out["reply"] = ans if ans.startswith(expect) else None
        return out


HEAD = None


def get(demo=False):
    """The one head link for this Arm Doctor (started on first use)."""
    global HEAD
    if HEAD is None: HEAD = (FakeHead() if demo else HeadLink()).start()
    return HEAD
