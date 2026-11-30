# SPDX-License-Identifier: MIT
"""Scripted USB full-speed host (behaves like Linux) and a CDC-ACM class driver.

All host activity runs as cooperative processes in the emulator's scheduler,
in host time, interleaved exactly with the firmware.  Transactions go straight
to the USBFS device model (periph/usbfs.py), which answers ACK/NAK/STALL or
nothing, like the silicon would.

Enumeration follows the Linux hub driver's "new scheme": wait for the D+
pull-up, 100 ms debounce, bus reset, GET_DESCRIPTOR(device, 64) at address 0,
second reset, SET_ADDRESS, GET_DESCRIPTOR(device, 18), GET_DESCRIPTOR(
DEVICE_QUALIFIER) three times (hub.c check_highspeed(), sent to every full-speed
bcdUSB >= 2.00 device behind a high-speed hub; a full-speed-only device must
STALL it), configuration (9 bytes, then wTotalLength), string descriptors
0/manufacturer/product/serial, SET_CONFIGURATION.  The CDC driver binds like
Linux `cdc_acm` (control interface -> Union functional descriptor -> data
interface) and then mirrors what `cdc_acm` + pyserial do when a program opens
/dev/ttyACM*: SET_CONTROL_LINE_STATE(DTR|RTS) and SET_LINE_CODING, continuous
bulk IN polling, bulk OUT for written data.  suspend()/resume() stop and restart
all bus traffic, like Linux runtime (auto)suspend or system sleep (SOFs are not
modelled either way).
"""
from __future__ import annotations

import struct


class UsbError(Exception):
    pass


class UsbStall(UsbError):
    pass


class UsbTimeout(UsbError):
    pass


class UsbDisconnected(UsbError):
    pass


def bus_time(nbytes: int) -> float:
    """Approximate full-speed bus time of one transaction (token + data + handshake), seconds."""
    return (nbytes + 10) * 8 * 1.17 / 12e6 + 1e-6


class ControlRequest:
    def __init__(self, bm, breq, wval, widx, data_or_len):
        self.args = (bm, breq, wval, widx, data_or_len)
        self.done = False
        self.result = None
        self.error: Exception | None = None


class UsbHost:
    def __init__(self, machine):
        self.m = machine
        self.dev = machine.usbfs
        self.state = "detached"   # detached / attached / addressed / configured / failed
        self.addr = 0
        self.assign_addr = 7
        self.nak_retry = 20e-6
        self.ctrl_timeout = 1.0
        self.second_reset = True
        self.check_highspeed = True     # ask for the DEVICE_QUALIFIER like Linux behind a high-speed hub
        self.qualifier: bytes | None = None
        self.qualifier_tries: list[str] = []   # outcome of each DEVICE_QUALIFIER request ("STALL", ...)
        self.reset_time = 0.020
        self.device: dict | None = None
        self.config_raw = b""
        self.config: dict | None = None
        self.strings: dict[int, str] = {}
        self.lang = 0x0409
        self.events: list[tuple[float, str]] = []
        self.enumerations = 0
        self.enum_error: Exception | None = None
        self.toggle_errors = 0
        self.trace = False
        self.suspended = False     # bus suspended by the host: no transactions at all
        self._queue: list[ControlRequest] = []
        self._session = 0
        self._gen = -1
        self.cdc = CdcAcm(self)
        self._proc = None

    # ----------------------------------------------------------- plumbing
    def start(self):
        if self._proc is None:
            self._proc = self.m.spawn(self._main(), "usb-host")

    def device_reset(self):
        """Called when the chip resets (the host notices the detach by itself)."""

    def event(self, msg: str):
        self.events.append((self.m.host_seconds(), msg))
        self.m.info(f"USB host: {msg}")

    def _check(self):
        if not self.dev.attached() or self.dev.generation != self._gen:
            raise UsbDisconnected("device detached")

    def connected(self) -> bool:
        return self.dev.attached() and self.dev.generation == self._gen

    # ----------------------------------------------------------- main task
    def _main(self):
        while True:
            while not self.dev.attached():
                if self.state != "detached":
                    self._detach()
                yield 0.001
            self.state = "attached"
            self._gen = self.dev.generation
            self.event("device attached (D+ pull-up seen)")
            yield 0.100  # TATTDB debounce
            if not self.connected():
                self._detach()
                continue
            try:
                yield from self._enumerate()
            except UsbDisconnected:
                self._detach()
                continue
            except UsbError as e:
                self.enum_error = e
                self.state = "failed"
                self.event(f"enumeration failed: {type(e).__name__}: {e}")
                while self.connected():
                    yield 0.001
                self._detach()
                continue
            session = self._session
            while self.connected() and session == self._session:
                if self._queue and not self.suspended:
                    req = self._queue.pop(0)
                    try:
                        req.result = yield from self.control(*req.args)
                    except UsbDisconnected as e:
                        req.error = e
                        req.done = True
                        break
                    except UsbError as e:
                        req.error = e
                    req.done = True
                else:
                    yield 0.0005
            self._detach()

    def _detach(self):
        if self.state != "detached":
            self.event("device detached")
        self.state = "detached"
        self.suspended = False
        self.addr = 0
        self._session += 1
        self.cdc.detached()
        for req in self._queue:
            req.error = UsbDisconnected("device detached")
            req.done = True
        self._queue.clear()

    def _bus_reset(self):
        self.dev.bus_reset(True)
        yield self.reset_time
        self.dev.bus_reset(False)
        yield 0.010  # TRSTRCY reset recovery

    def _enumerate(self):
        self.addr = 0
        self.enum_error = None
        yield from self._bus_reset()
        d = yield from self.control(0x80, 6, 0x0100, 0, 64)
        if len(d) < 8 or d[1] != 1:
            raise UsbError(f"bad first device descriptor {d.hex()}")
        if self.second_reset:
            yield from self._bus_reset()
        yield from self.control(0x00, 5, self.assign_addr, 0, b"")
        self.addr = self.assign_addr
        self.state = "addressed"
        yield 0.002  # TRSTRCY after SET_ADDRESS
        dd = yield from self.control(0x80, 6, 0x0100, 0, 18)
        self.device = parse_device_descriptor(dd)
        if self.check_highspeed and self.device["bcdUSB"] >= 0x0200:
            yield from self._check_highspeed()
        cfg9 = yield from self.control(0x80, 6, 0x0200, 0, 9)
        total = struct.unpack_from("<H", cfg9, 2)[0]
        self.config_raw = yield from self.control(0x80, 6, 0x0200, 0, total)
        if len(self.config_raw) != total:
            raise UsbError(f"configuration descriptor: got {len(self.config_raw)} of {total} bytes")
        self.config = parse_config_descriptor(self.config_raw)
        self.strings = {}
        langs = yield from self.control(0x80, 6, 0x0300, 0, 255)
        if len(langs) >= 4:
            self.lang = struct.unpack_from("<H", langs, 2)[0]
        for key in ("iManufacturer", "iProduct", "iSerialNumber"):
            idx = self.device[key]
            if idx:
                raw = yield from self.control(0x80, 6, 0x0300 | idx, self.lang, 255)
                self.strings[idx] = parse_string_descriptor(raw)
        yield from self.control(0x00, 9, self.config["bConfigurationValue"], 0, b"")
        self.state = "configured"
        self.enumerations += 1
        dv = self.device
        self.event(f"configured {dv['idVendor']:04x}:{dv['idProduct']:04x} "
                   f"'{self.product}' serial '{self.serial}'")
        self.cdc.configured()

    def _check_highspeed(self):
        """Linux hub.c check_highspeed() via usb_get_descriptor(): GET_DESCRIPTOR(DEVICE_QUALIFIER, 10)
        up to 3 times (retried on an error or a zero-length answer, not on a time-out).  A full-speed-only
        device answers with a STALL (USB 2.0 9.6.2) and must then handle the next SETUP normally."""
        self.qualifier = None
        self.qualifier_tries = []
        for _ in range(3):
            try:
                q = yield from self.control(0x80, 6, 0x0600, 0, 10)
            except UsbStall:
                self.qualifier_tries.append("STALL")
                continue
            except UsbTimeout:
                self.qualifier_tries.append("TIMEOUT")
                break
            except UsbDisconnected:
                raise
            except UsbError as e:
                self.qualifier_tries.append(f"ERROR {e}")
                continue
            if len(q) > 1 and q[1] != 6 or len(q) == 0:
                self.qualifier_tries.append(f"BAD {q.hex()}")
                continue
            self.qualifier_tries.append(f"DATA {q.hex()}")
            self.qualifier = q
            self.event("the device returned a DEVICE_QUALIFIER (Linux: 'not running at top speed')")
            break

    # ----------------------------------------------------------- properties
    @property
    def manufacturer(self) -> str | None:
        return self.strings.get(self.device["iManufacturer"]) if self.device else None

    @property
    def product(self) -> str | None:
        return self.strings.get(self.device["iProduct"]) if self.device else None

    @property
    def serial(self) -> str | None:
        return self.strings.get(self.device["iSerialNumber"]) if self.device else None

    @property
    def vid_pid(self) -> tuple[int, int] | None:
        return (self.device["idVendor"], self.device["idProduct"]) if self.device else None

    # ----------------------------------------------------------- transactions
    def _in(self, ep, deadline):
        errors = 0
        while True:
            self._check()
            r = self.dev.in_(self.addr, ep)
            if isinstance(r, tuple):
                yield bus_time(len(r[1]))
                return r[1], r[2]
            if r == "NAK":
                if self.m.host_seconds() > deadline:
                    raise UsbTimeout(f"IN EP{ep} NAKed until timeout")
                yield self.nak_retry
            elif r == "STALL":
                yield bus_time(0)
                raise UsbStall(f"IN EP{ep} stalled")
            else:
                errors += 1
                if errors >= 3:
                    raise UsbError(f"IN EP{ep}: no response ({r})")
                yield 20e-6

    def _out(self, ep, tog, data, deadline):
        errors = 0
        while True:
            self._check()
            r = self.dev.out(self.addr, ep, tog, data)
            if r == "ACK":
                yield bus_time(len(data))
                return
            if r == "NAK":
                if self.m.host_seconds() > deadline:
                    raise UsbTimeout(f"OUT EP{ep} NAKed until timeout")
                yield self.nak_retry
            elif r == "STALL":
                yield bus_time(0)
                raise UsbStall(f"OUT EP{ep} stalled")
            else:
                errors += 1
                if errors >= 3:
                    raise UsbError(f"OUT EP{ep}: no valid handshake ({r})")
                yield 20e-6

    def control(self, bm, breq, wval, widx, data_or_len):
        """Generator: one control transfer.  data_or_len = bytes (OUT) or wLength (IN)."""
        is_in = bool(bm & 0x80)
        wlen = data_or_len if is_in else len(data_or_len)
        setup = struct.pack("<BBHHH", bm, breq, wval, widx, wlen)
        deadline = self.m.host_seconds() + self.ctrl_timeout
        if self.trace:
            self.m.info(f"USB host: SETUP {setup.hex()} addr {self.addr}")
        errors = 0
        while True:
            self._check()
            r = self.dev.setup(self.addr, setup)
            if r == "ACK":
                yield bus_time(8)
                break
            errors += 1
            if errors >= 3:
                raise UsbError(f"SETUP {setup.hex()} not answered")
            yield 20e-6
        mps = (self.device or {}).get("bMaxPacketSize0", 64) or 64
        tog = 1
        if is_in:
            buf = b""
            while len(buf) < wlen:
                data, pid = yield from self._in(0, deadline)
                if pid != tog:
                    self.toggle_errors += 1
                    raise UsbError(f"control IN data toggle mismatch (got DATA{pid}, want DATA{tog})")
                buf += data
                tog ^= 1
                if len(data) < mps:
                    break
            yield from self._out(0, 1, b"", deadline)  # status stage
            if self.trace:
                self.m.info(f"USB host:   -> IN {buf.hex()}")
            return buf[:wlen]
        for i in range(0, wlen, mps):
            yield from self._out(0, tog, data_or_len[i:i + mps], deadline)
            tog ^= 1
        data, pid = yield from self._in(0, deadline)  # status stage: zero-length DATA1
        if data or pid != 1:
            raise UsbError(f"bad control status stage (len {len(data)}, DATA{pid})")
        return b""

    # ----------------------------------------------------------- user API
    def control_async(self, bm, breq, wval, widx, data_or_len) -> ControlRequest:
        req = ControlRequest(bm, breq, wval, widx, data_or_len)
        if self.state != "configured":
            req.error = UsbError(f"device not configured (state {self.state})")
            req.done = True
        else:
            self._queue.append(req)
        return req

    def control_sync(self, bm, breq, wval, widx, data_or_len, timeout: float = 2.0):
        req = self.control_async(bm, breq, wval, widx, data_or_len)
        self.m.run_until(lambda: req.done, timeout)
        if not req.done:
            raise UsbTimeout("control request did not finish")
        if req.error:
            raise req.error
        return req.result

    def wait_configured(self, timeout: float = 3.0) -> bool:
        """Run until the device is configured (True) or enumeration failed / timeout (False)."""
        return self.m.run_until(lambda: self.state in ("configured", "failed"), timeout) and \
            self.state == "configured"

    def suspend(self):
        """Suspend the bus, as Linux does for runtime autosuspend (power/control = auto and the
        tty closed) or system sleep: every transaction stops (and with it the SOFs); after 3 ms of
        idle bus the device controller sees the suspend (USB 2.0 7.1.7.6)."""
        self.suspended = True
        self.event("bus suspended")
        self.m.run_for(0.003)
        self.dev.bus_suspend(True)
        self.m.run_for(0.002)

    def resume(self):
        """Host-initiated resume without a reset: resume signalling (K state for 20 ms, which the
        device controller sees at once), then 10 ms recovery (TRSMRCY) before traffic restarts.
        The device keeps its address, configuration and CDC line state."""
        self.dev.bus_suspend(False)
        self.event("bus resumed")
        self.m.run_for(0.030)
        self.suspended = False

    def wait_new_enumeration(self, timeout: float = 3.0) -> bool:
        """After a reset/replug: run until the device has been enumerated once more."""
        n = self.enumerations
        return self.m.run_until(lambda: self.enumerations > n and self.state == "configured", timeout)


class CdcAcm:
    """CDC-ACM data/notification handling, like Linux cdc_acm with a program reading the tty."""

    def __init__(self, host: UsbHost):
        self.h = host
        self.poll_interval = 100e-6    # bulk IN retry period after a NAK
        self.out_idle = 0.0005         # bulk OUT task: how often to look for new data to send
        self.found = False
        self.comm_if = self.data_if = None
        self.ep_in = self.ep_out = self.ep_notify = None
        self.notify_interval = 0.016
        self.rx = bytearray()
        self.rx_log: list[tuple[float, int]] = []  # (host time, bytes) per packet
        self.notifications: list[tuple[float, bytes]] = []
        self.tx = bytearray()
        self.in_paused = False
        self.line_coding = None
        self.dtr = self.rts = False
        self.union: tuple[int, int] | None = None   # (bMasterInterface, bSlaveInterface0)
        self.problem: str | None = None

    # -- lifecycle (called by the host)
    def configured(self):
        """Bind like Linux cdc_acm: the first ACM control interface (class 2, subclass 2), its Union
        functional descriptor names the data interface (bSlaveInterface0), which must be a CDC data
        interface (class 0x0A) with a bulk IN and a bulk OUT endpoint; the control interface needs
        its interrupt IN (notification) endpoint.  Anything missing: not bound (found = False)."""
        cfg = self.h.config
        self.found = False
        self.union = None
        self.problem = None
        by_num = {i["bInterfaceNumber"]: i for i in cfg["interfaces"] if i["bAlternateSetting"] == 0}
        ctrl = next((i for i in by_num.values() if i["bInterfaceClass"] == 2 and i["bInterfaceSubClass"] == 2), None)
        if ctrl is None:
            self.problem = "no CDC-ACM control interface (class 2, subclass 2)"
        else:
            fd = cdc_functional_descriptors(ctrl)
            un = fd.get(0x06)
            if un is None or len(un) < 5:
                self.problem = f"control interface {ctrl['bInterfaceNumber']} has no Union functional descriptor"
            else:
                self.union = (un[3], un[4])
                data = by_num.get(un[4])
                if un[3] != ctrl["bInterfaceNumber"]:
                    self.problem = f"Union bMasterInterface {un[3]} is not the control interface {ctrl['bInterfaceNumber']}"
                elif data is None or data["bInterfaceClass"] != 0x0A:
                    self.problem = f"Union bSlaveInterface0 {un[4]} is not a CDC data interface"
                else:
                    self.comm_if = ctrl["bInterfaceNumber"]
                    self.data_if = data["bInterfaceNumber"]
                    for ep in ctrl["endpoints"]:
                        if ep["bEndpointAddress"] & 0x80 and ep["bmAttributes"] & 3 == 3:
                            self.ep_notify = ep["bEndpointAddress"] & 0xF
                            self.notify_interval = max(1, ep["bInterval"]) * 1e-3
                    for ep in data["endpoints"]:
                        if ep["bmAttributes"] & 3 == 2:
                            if ep["bEndpointAddress"] & 0x80:
                                self.ep_in = ep["bEndpointAddress"] & 0xF
                            else:
                                self.ep_out = ep["bEndpointAddress"] & 0xF
                    if self.ep_notify is None:
                        self.problem = "control interface without an interrupt IN (notification) endpoint"
                    elif self.ep_in is None or self.ep_out is None:
                        self.problem = "data interface without a bulk IN and a bulk OUT endpoint"
        if self.problem:
            self.h.event(f"CDC-ACM: not bound: {self.problem}")
        self.found = self.problem is None
        if self.found:
            self.h.event(f"CDC-ACM: comm if {self.comm_if}, data if {self.data_if}, "
                         f"IN EP{self.ep_in}, OUT EP{self.ep_out}, notify EP{self.ep_notify}")
            sess = self.h._session
            self.h.m.spawn(self._in_task(sess), "cdc-in")
            self.h.m.spawn(self._out_task(sess), "cdc-out")
            if self.ep_notify is not None:
                self.h.m.spawn(self._notify_task(sess), "cdc-notify")

    def detached(self):
        self.union = None
        self.comm_if = self.data_if = None
        self.ep_in = self.ep_out = self.ep_notify = None
        self.found = False
        self.dtr = self.rts = False

    # -- the bulk/interrupt pipes: three independent tasks, like the URBs of cdc_acm
    def _alive(self, session):
        h = self.h
        return h.state == "configured" and session == h._session and h.connected()

    def _in_task(self, session):
        h, dev = self.h, self.h.dev
        tog = 0
        while self._alive(session):
            if self.in_paused or h.suspended:
                yield self.poll_interval
                continue
            r = dev.in_(h.addr, self.ep_in)
            if isinstance(r, tuple):
                _, data, pid = r
                if pid == tog:
                    tog ^= 1
                    self.rx += data
                    self.rx_log.append((h.m.host_seconds(), len(data)))
                else:
                    h.toggle_errors += 1
                    h.event(f"CDC bulk IN toggle mismatch (DATA{pid}), packet dropped")
                yield bus_time(len(data))
            elif r == "STALL":
                h.event(f"CDC bulk IN EP{self.ep_in} stalled")
                yield 0.001
            else:
                yield self.poll_interval

    def _out_task(self, session):
        h, dev = self.h, self.h.dev
        tog = 0
        while self._alive(session):
            if not self.tx or h.suspended:
                yield self.out_idle
                continue
            pkt = bytes(self.tx[:64])
            r = dev.out(h.addr, self.ep_out, tog, pkt)
            if r == "ACK":
                del self.tx[:len(pkt)]
                tog ^= 1
                yield bus_time(len(pkt))
            elif r == "STALL":
                h.event(f"CDC bulk OUT EP{self.ep_out} stalled")
                yield 0.001
            else:
                yield self.poll_interval

    def _notify_task(self, session):
        h, dev = self.h, self.h.dev
        tog = 0
        while self._alive(session):
            if h.suspended:
                yield self.notify_interval
                continue
            r = dev.in_(h.addr, self.ep_notify)
            if isinstance(r, tuple):
                _, data, pid = r
                if pid == tog:
                    tog ^= 1
                    self.notifications.append((h.m.host_seconds(), data))
            yield self.notify_interval

    # -- user API (synchronous: runs the emulator until done)
    def set_control_line_state(self, dtr: bool, rts: bool = True):
        self.h.control_sync(0x21, 0x22, (1 if dtr else 0) | (2 if rts else 0), self.comm_if, b"")
        self.dtr, self.rts = dtr, rts

    def set_line_coding(self, baud: int, stop_bits: int = 0, parity: int = 0, data_bits: int = 8):
        self.h.control_sync(0x21, 0x20, 0, self.comm_if, struct.pack("<IBBB", baud, stop_bits, parity, data_bits))
        self.line_coding = (baud, stop_bits, parity, data_bits)

    def get_line_coding(self):
        raw = self.h.control_sync(0xA1, 0x21, 0, self.comm_if, 7)
        return struct.unpack("<IBBB", raw)

    def open(self, baud: int = 115200):
        """What opening /dev/ttyACMx with pyserial does on Linux."""
        self.set_control_line_state(True, True)
        self.set_line_coding(baud)

    def close(self):
        self.set_control_line_state(False, False)

    def touch_1200(self):
        """The '1200 baud touch' (open at 1200 baud, close): what a flasher does to ask the
        firmware to jump into its bootloader."""
        self.set_line_coding(1200)
        self.set_control_line_state(True, True)
        self.set_control_line_state(False, False)

    def write(self, data: bytes):
        self.tx += data

    def read(self) -> bytes:
        out = bytes(self.rx)
        self.rx.clear()
        return out

    def read_until(self, token: bytes, timeout: float = 1.0) -> bytes:
        m = self.h.m
        m.run_until(lambda: token in self.rx, timeout)
        i = self.rx.find(token)
        if i < 0:
            return b""
        out = bytes(self.rx[:i + len(token)])
        del self.rx[:i + len(token)]
        return out


# ----------------------------------------------------------------- descriptors
def parse_device_descriptor(d: bytes) -> dict:
    if len(d) < 18:
        raise UsbError(f"short device descriptor ({len(d)} bytes)")
    f = struct.unpack("<BBHBBBBHHHBBBB", d[:18])
    keys = ("bLength", "bDescriptorType", "bcdUSB", "bDeviceClass", "bDeviceSubClass", "bDeviceProtocol",
            "bMaxPacketSize0", "idVendor", "idProduct", "bcdDevice", "iManufacturer", "iProduct",
            "iSerialNumber", "bNumConfigurations")
    return dict(zip(keys, f))


def parse_config_descriptor(d: bytes) -> dict:
    cfg = {"wTotalLength": struct.unpack_from("<H", d, 2)[0], "bNumInterfaces": d[4],
           "bConfigurationValue": d[5], "bmAttributes": d[7], "bMaxPower": d[8], "interfaces": [],
           "other": []}
    i = d[0]
    itf = None
    while i + 2 <= len(d):
        ln, ty = d[i], d[i + 1]
        if ln < 2:
            raise UsbError(f"bad descriptor length {ln} at offset {i}")
        body = d[i:i + ln]
        if ty == 4:
            itf = {"bInterfaceNumber": body[2], "bAlternateSetting": body[3], "bNumEndpoints": body[4],
                   "bInterfaceClass": body[5], "bInterfaceSubClass": body[6], "bInterfaceProtocol": body[7],
                   "iInterface": body[8], "endpoints": [], "class_specific": []}
            cfg["interfaces"].append(itf)
        elif ty == 5:
            ep = {"bEndpointAddress": body[2], "bmAttributes": body[3],
                  "wMaxPacketSize": struct.unpack_from("<H", body, 4)[0], "bInterval": body[6]}
            (itf["endpoints"] if itf else cfg["other"]).append(ep)
        else:
            (itf["class_specific"] if itf else cfg["other"]).append(body)
        i += ln
    return cfg


def cdc_functional_descriptors(itf: dict) -> dict[int, bytes]:
    """CDC class-specific (CS_INTERFACE, 0x24) descriptors of an interface: {bDescriptorSubtype: body}
    (0x00 Header, 0x01 Call Management, 0x02 ACM, 0x06 Union)."""
    return {b[2]: b for b in itf["class_specific"] if len(b) >= 3 and b[1] == 0x24}


def parse_string_descriptor(d: bytes) -> str:
    if len(d) < 2 or d[1] != 3:
        raise UsbError(f"bad string descriptor {d.hex()}")
    return d[2:d[0]].decode("utf-16-le", "replace")
