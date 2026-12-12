"""Linux tty integration against the compiled on-target C protocol state machine."""
import ctypes
import os
from pathlib import Path
import pty
import select
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT.parent/'host'), str(ROOT)]
from cam_io import CamIO, Rejected
import flash

sim = ctypes.CDLL(str(ROOT/'build'/'sim.so'))
sim.feed.argtypes = [ctypes.c_uint, ctypes.c_char_p]
sim.feed.restype = ctypes.c_uint


class Integration(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.port = os.ttyname(self.slave)
        self.done = threading.Event()
        sim.reset_sim()
        sim.advance(100,0,1)
        self.thread = threading.Thread(target=self.run_controller, daemon=True)
        self.thread.start()

    def run_controller(self):
        buf = ctypes.create_string_buffer(64)
        while not self.done.is_set():
            if not select.select([self.master],[],[],.02)[0]:
                continue
            for b in os.read(self.master,128):
                n = sim.feed(b,buf)
                if n:
                    os.write(self.master,buf.raw[:4])
                    os.write(self.master,buf.raw[4:n])

    def tearDown(self):
        self.done.set()
        self.thread.join()
        os.close(self.master)
        os.close(self.slave)

    def test_session(self):
        with CamIO(self.port) as io:
            self.assertEqual(io.status().armed,0)
            self.assertEqual(io.status().power,1)
            io.configure()
            self.assertEqual(io.arm().pan_us,0)
            run = io.set(1122,1300,3)
            self.assertEqual((run.pan_us, run.tilt_us, run.relays),(1122,1300,3))
            with self.assertRaises(BlockingIOError):
                with CamIO(self.port):
                    self.fail('two owners')
        with CamIO(self.port) as io:
            self.assertEqual(io.status().armed,0)
            self.assertEqual(io.status().relays,0)
            with self.assertRaises(Rejected):
                io.arm()

    def test_stops(self):
        with CamIO(self.port) as io:
            sim.advance(5,0x81,1)
            io.configure(nc=0x80,trip=0x80,tilt_limits=(700,1400))
            io.arm()
            self.assertEqual(io.set(0,730,2).active,1)
            sim.advance(1,1,1)
            with self.assertRaises(Rejected) as cm:
                io.set(0,730,2)
            state = cm.exception.state
            self.assertEqual((state.armed,state.fault,state.tripped,state.relays),(0,5,128,0))
            sim.advance(4,1,1)
            self.assertEqual(io.status().closed,1)

    def test_timeout(self):
        with CamIO(self.port) as io:
            io.configure()
            io.arm()
            io.set(1000,0,1)
            sim.advance(349,0,1)
            self.assertEqual(io.status().armed,1)
            sim.advance(1,0,1)
            self.assertEqual(io.status().fault,7)
            io.configure()
            io.arm()
            io.set(1000,0,1)
            sim.advance(1,0,0)
            self.assertEqual(io.status().fault,4)

    def test_bad_data(self):
        with CamIO(self.port) as io:
            with self.assertRaises(ValueError):
                io.set('0\nARM',0,3)
            io.configure()
            io.arm()
            with self.assertRaises(Rejected) as cm:
                io.set(999,0,1)
            self.assertEqual(cm.exception.state.fault,2)
            self.assertEqual(io.status().armed,0)

    def test_dfu_isolation(self):
        line = ('Found DFU: [0483:df11] ver=2200, devnum=7, cfg=1, intf=0, '
                'path="2-1.3", alt=0, name="@Internal Flash  /0x08000000/032*0002Kg", '
                'serial="ABCD"\n')
        self.assertEqual(flash.target(line+line.replace('alt=0','alt=1')),('2-1.3','7'))
        for bad in ('',line*2,line.replace('032*','016*'),line.replace('df11','5740'),
                    line.replace('0x08000000','0x1FFF0000')):
            with self.assertRaises(ValueError):
                flash.target(bad)


if __name__ == '__main__':
    unittest.main()
