"""The head's one link: Arm Doctor holds it, and every page talks to Arm Doctor.

Before, the Follow page and Arm Doctor's Move page each opened their own Web Bluetooth link to the head.
The head takes one link at a time, and Chrome forgot the head on every page reload. Now Arm Doctor holds the
one Bluetooth link to BunnyHead, keeps it up by itself and reconnects when it drops. The pages only call
Arm Doctor (/api/head_status, head_send, head_scan, head_connect, head_disconnect), so they never connect
anything and a reload changes nothing.

The Head menu (right end of Arm Doctor's top bar) scans for heads, lets you pick one, connect and disconnect.
The pick is saved in head_settings.json next to this file, so the next start connects to the same head.

It needs the `bleak` package (Bluetooth from Python): ARM_DOCTOR.bat installs it the first time.
The head's firmware doesn't change: the same text lines as before, over the same Nordic UART service.
If the head later moves onto the servo bus, only this file changes: the pages and their calls stay the same.
"""
import asyncio, collections, json, os, threading, time

NAME = "BunnyHead"
NUS = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"      # Nordic UART service
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"   # write text lines here, newline-terminated
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"   # the head's answers arrive here as notifications
CHUNK = 20                                          # bytes per write: fits any Bluetooth link
PING_EVERY = 2.0                                    # s between PINGs while connected
SILENT_DROP = 10.0                                  # s without any answer: the link is dead (the head restarted?), connect again
                                                    # (the head drops a link that's quiet for 9 s from its side, so both let go)
RETRY_EVERY = 3.0                                   # s before the next try; doubles after each failed try, up to RETRY_MAX
RETRY_MAX = 10.0
CONNECT_TIMEOUT = 15.0
CAMERA = ("E ",)                                    # camera lines: only the newest one matters, older ones are dropped
SETTINGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "head_settings.json")

TIMEOUT_HINT = ("The head drops a dead link by itself within about 10 s (new head code) and Arm Doctor keeps trying, so leave it a "
                "moment. If it keeps failing: Windows Settings → Bluetooth & devices, remove BunnyHead if it's listed, and close "
                "any Follow tab in Chrome that still says \"Head connected\".")
BUSY_HINT = ("Something else is probably holding the head: an old Arm Doctor or Follow tab in Chrome that still says "
             "\"Head connected\", a second Arm Doctor window, a phone app (nRF Connect), or Windows (Settings → Bluetooth & devices: "
             "remove BunnyHead). Close those, then press Connect again.")


def _short(e):
    s = str(e) or type(e).__name__
    return s if len(s) < 200 else s[:197] + "..."


def _explain(e):
    """A Bluetooth error, in words that say what to do."""
    s = _short(e)
    low = s.lower()
    if isinstance(e, asyncio.TimeoutError) or "timeout" in low or "timed out" in low:
        return f"Found the head but couldn't open a link in {CONNECT_TIMEOUT:.0f} s. " + TIMEOUT_HINT
    if "unreachable" in low or "access" in low or "in use" in low:
        return "The head turned the link down (" + s + "). " + BUSY_HINT
    if "bluetooth" in low and ("off" in low or "not available" in low or "radio" in low or "adapter" in low):
        return "This laptop's Bluetooth looks off or missing (" + s + "). Turn Bluetooth on in Windows, then press Connect."
    return "Bluetooth: " + s


class HeadLink:
    """One Bluetooth link to the head, kept up in a background thread."""

    def __init__(self, name=NAME):
        self.name = name
        self.state = "starting"        # starting, searching, connecting, connected, off (you pressed Disconnect), no-bleak
        self.error = ""
        self.lines = collections.deque(maxlen=60)   # (time, line) answers from the head
        self.cond = threading.Condition()
        self.cmds = collections.deque()             # commands, in order
        self.camera = None                          # the newest camera line, if one is waiting
        self.hold_until = 0.0                       # camera lines are dropped until then (a manual test has the head)
        self.kick = False                           # drop the link (and connect again if wanted)
        self.connected_at = 0.0
        self.last_heard = 0.0
        self.drops = 0
        self.history = collections.deque(maxlen=8)  # (clock time, what happened): drops and failed tries, newest last
        self.tries = 0                              # tries since the last good link
        self.boot = ""                              # why the head last started, from STATUS ("brownout" = servos pulled its power down)
        self.links = None                           # how many Bluetooth links the head says it has
        self.found = []                             # the last scan: [{name, address, rssi, head}]
        self.loop = None
        self.wake = None
        self.radio = None                           # asyncio.Lock: one scan or connect at a time
        s = self._load()
        self.address = s.get("address") or ""       # the head you picked ("" = the first one named BunnyHead)
        self.picked_name = s.get("name") or ""
        self.want = s.get("want", True)             # False after Disconnect, until you press Connect

    # ------------------------------------------------------------ settings
    def _load(self):
        try:
            with open(SETTINGS) as f: return json.load(f)
        except Exception: return {}

    def _save(self):
        try:
            with open(SETTINGS, "w") as f:
                json.dump({"address": self.address, "name": self.picked_name, "want": self.want}, f, indent=2)
        except Exception: pass

    # ------------------------------------------------------------ called from the web server's threads
    def start(self):
        try:
            import bleak  # noqa: F401
        except ImportError:
            self.state = "no-bleak"
            self.error = ("Arm Doctor can't use Bluetooth yet: the 'bleak' add-on isn't installed. Close Arm Doctor and "
                          "double-click ARM_DOCTOR.bat again (it installs it), or run: .venv\\Scripts\\python.exe -m pip install bleak")
            return self
        if not self.want: self.state = "off"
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

    def scan(self, seconds=5.0):
        """Look for heads (and other Bluetooth devices with a name) for a few seconds."""
        if self.state == "no-bleak": return {"ok": False, "error": self.error, "devices": [], **self.status()}
        if not self.loop: return {"ok": False, "error": "Bluetooth is still starting, try again in a second", "devices": [], **self.status()}
        fut = asyncio.run_coroutine_threadsafe(self._scan(float(seconds)), self.loop)
        try:
            self.found = fut.result(seconds + 20)
            return {"ok": True, "devices": self.found, **self.status()}
        except Exception as e:
            return {"ok": False, "error": _explain(e), "devices": [], **self.status()}

    def connect(self, address=None, name=None):
        if address is not None:
            self.address = str(address)[:40]
            self.picked_name = str(name or "")[:40]
        self.want = True; self.tries = 0; self.error = ""
        if self.state in ("off", "starting"): self.state = "searching"
        self._save()
        self.kick = True
        self._nudge()
        return self.status()

    reconnect = connect

    def disconnect(self):
        self.want = False; self._save()
        self.kick = True; self.error = ""
        self._nudge()
        return self.status()

    def close(self, wait=3.0):
        """Arm Doctor is quitting: drop the link now, so nothing keeps holding the head."""
        self.want = False; self.kick = True; self._nudge()
        end = time.time() + wait
        while self.state not in ("off", "no-bleak", "starting") and time.time() < end: time.sleep(0.05)

    def status(self):
        now = time.time()
        last = self.lines[-1] if self.lines else None
        return {"head": self.state, "connected": self.connected(), "head_error": "" if self.connected() else self._why(),
                "reply": last[1] if last else "", "reply_age": round(now - last[0], 1) if last else None,
                "up_s": round(now - self.connected_at) if self.connected() else 0,
                "drops": self.drops, "tries": self.tries, "history": [f"{t} {w}" for t, w in self.history], "boot": self.boot, "links": self.links,
                "address": self.address, "picked": self.picked_name or (self.name if not self.address else ""), "want": self.want}

    def _why(self):
        if self.state == "no-bleak": return self.error
        if self.state == "connected": return ""
        if self.state == "off": return "Disconnected. Press Connect to link the head again."
        if self.state == "connecting": return f"Found {self.picked_name or self.name}, opening the link…" + (f" (last try: {self.error})" if self.error else "")
        return self.error or f"looking for {self.picked_name or self.name}…"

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
        self.radio = asyncio.Lock()
        while True:
            self.kick = False
            if not self.want:
                self.state = "off"
                self.wake.clear()
                try: await asyncio.wait_for(self.wake.wait(), 1.0)
                except asyncio.TimeoutError: pass
                continue
            was_up = False
            try:
                was_up = await self._session()
            except Exception as e:
                self.error = _explain(e)
                self._log("couldn't connect: " + _short(e)[:80])
            if (was_up or self.state == "connected") and not self.want:
                self._log("disconnected (you pressed Disconnect)")
            elif was_up or self.state == "connected":
                self.drops += 1; self._log("dropped: " + (self.error or "link closed")[:90])
            if self.want: self.state = "searching"
            if self.kick: continue
            self.wake.clear()
            wait = RETRY_EVERY if self.tries <= 1 else min(RETRY_MAX, RETRY_EVERY * 2 ** (self.tries - 1))   # back off while it keeps failing
            try: await asyncio.wait_for(self.wake.wait(), wait)
            except asyncio.TimeoutError: pass

    async def _scan(self, seconds):
        from bleak import BleakScanner
        async with self.radio:
            res = await BleakScanner.discover(timeout=seconds, return_adv=True)
        out = []
        for _addr, (d, adv) in res.items():
            name = d.name or getattr(adv, "local_name", None) or ""
            uuids = [u.lower() for u in (getattr(adv, "service_uuids", None) or [])]
            if not name and NUS not in uuids: continue
            head = NUS in uuids or "bunny" in name.lower()
            out.append({"name": name or "(no name)", "address": d.address, "rssi": getattr(adv, "rssi", None), "head": head})
        out.sort(key=lambda x: (not x["head"], -(x["rssi"] or -999)))
        return out[:20]

    async def _session(self):
        from bleak import BleakClient, BleakScanner
        self.state = "searching"
        self.tries += 1
        async with self.radio:
            if self.address: dev = await BleakScanner.find_device_by_address(self.address, timeout=6.0)
            else: dev = await BleakScanner.find_device_by_name(self.name, timeout=6.0)
        if dev is None:
            who = self.picked_name or self.name
            if self.tries in (1, 4) or self.tries % 10 == 0: self._log("not found")
            self.error = (f"Can't find {who}{' (' + self.address + ')' if self.address else ''} (try {self.tries}). "
                          f"Is the head powered (the arm's 12 V on)? Press Scan to see what's nearby. "
                          f"If something else holds it, it may not show up: close other Arm Doctor or Follow tabs and phone apps.")
            return
        if self.kick or not self.want: return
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

        try:
            client = BleakClient(dev, disconnected_callback=on_gone, timeout=CONNECT_TIMEOUT,
                                 winrt={"use_cached_services": False})          # Windows: don't trust an old cached service list
        except TypeError:
            client = BleakClient(dev, disconnected_callback=on_gone, timeout=CONNECT_TIMEOUT)
        up = False
        try:
            async with self.radio:
                await asyncio.wait_for(client.connect(), CONNECT_TIMEOUT + 5)
            try:
                await client.start_notify(NUS_TX, hear)
            except Exception as e:
                raise RuntimeError("connected, but this device has no BunnyHead serial service. Is it the right device? (" + _short(e) + ")")
            self.state = "connected"; self.error = ""; self.tries = 0; up = True
            self.connected_at = self.last_heard = time.time()
            if not self.picked_name: self.picked_name = getattr(dev, "name", None) or self.name
            self.cmds.clear(); self.camera = None
            await self._write(client, "STATUS")          # why it last started, and how many links it has
            last_ping = time.time()
            while not gone.is_set() and client.is_connected and not self.kick:
                now = time.time()
                if now - self.last_heard > SILENT_DROP:
                    self.error = f"The head stopped answering for {SILENT_DROP:.0f} s (did it restart?). Connecting again."
                    break
                if self.cmds: await self._write(client, self.cmds.popleft()); continue
                if self.camera and now >= self.hold_until:
                    line, self.camera = self.camera, None
                    await self._write(client, line); continue
                if now - last_ping > PING_EVERY:
                    last_ping = now; await self._write(client, "PING"); continue
                self.wake.clear()
                try: await asyncio.wait_for(self.wake.wait(), 0.1)
                except asyncio.TimeoutError: pass
            if gone.is_set() and not self.kick and not self.error: self.error = "The link dropped. Connecting again."
        finally:
            try: await asyncio.wait_for(client.disconnect(), 5)     # Windows: let go of the old link before the next try
            except Exception: pass
            client = None
            if up:
                self.state = "searching" if self.want else "off"
                await asyncio.sleep(1.0)                            # give Windows a moment to close the old link fully
        return up

    def _log(self, what):
        self.history.append((time.strftime("%H:%M:%S"), what))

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
        self.want = True; self.address = ""; self.picked_name = NAME
        self.state = "connected"; self.connected_at = time.time(); self.boot = "power-on"; self.links = 1
        self.rng = [30, 90, 150, 90, 115]
        return self

    def _save(self): pass

    def scan(self, seconds=5.0):
        time.sleep(min(1.0, seconds))
        self.found = [{"name": NAME, "address": "DE:MO:00:00:00:01", "rssi": -48, "head": True},
                      {"name": "Someone's headphones", "address": "DE:MO:00:00:00:02", "rssi": -80, "head": False}]
        return {"ok": True, "devices": self.found, **self.status()}

    def connect(self, address=None, name=None):
        if address is not None: self.address = address; self.picked_name = name or ""
        self.want = True; self.state = "connected"; self.connected_at = time.time()
        return self.status()

    reconnect = connect

    def disconnect(self):
        self.want = False; self.state = "off"
        return self.status()

    def close(self, wait=0): self.disconnect()

    def send(self, line, expect=None, timeout=1.5, hold=0):
        if not self.connected(): return {"ok": False, "error": self._why(), **self.status()}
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
