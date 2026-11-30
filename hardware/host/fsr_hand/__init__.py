"""Host library for the FSR Hand Sensor boards (4 x FSR400 -> RP2040 or CH32X035 -> USB CDC).

    from fsr_hand import FsrHand
    with FsrHand.open() as hand:
        s = hand.read(timeout=1.0)
        print(s.seq, s.t_host, s.values)

``hand.board`` is the board found (:data:`fsr_hand.boards.RP2040` or :data:`~fsr_hand.boards.CH32X035`, None if
unknown). ``fsr-hand flash`` (module :mod:`fsr_hand.flash`) puts firmware on either board over USB.
"""
__version__ = "2.0.0"

from .boards import BOARDS, CH32X035, RP2040, Board  # noqa: E402,F401
from .calib import Calibration, fsr_conductance_us, fsr_resistance  # noqa: E402,F401
from .device import FsrError, FsrHand, find_devices  # noqa: E402,F401
from .protocol import FULL_SCALE, RawSample, StreamParser, TextLine  # noqa: E402,F401
from .timesync import ClockSync, Sample, Timeline, Unwrapper  # noqa: E402,F401
