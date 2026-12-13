"""Compare the package pin assignments used by the fixture with KiCad."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

netlist = ET.parse(Path(sys.argv[1]))
assert netlist.findtext("components/comp[@ref='U1']/value") == "CH32X035G8R6"
expected = {
    2: ("USB_DM", "PC16"), 3: ("USB_DP", "PC17"),
    6: ("+3V3", "VDD"), 7: ("GND", "GND"),
    9: ("PAN", "PA0"), 10: ("TILT", "PA1"),
    13: ("LIM1", "PA6"), 14: ("LIM2", "PB0"),
    15: ("LIM3", "PA4"), 16: ("LIM4", "PA5"),
    17: ("LIM5", "PA7"), 18: ("LIM6", "PB3"),
    19: ("LIM7", "PB4"), 21: ("LIM8", "PB6"),
    22: ("REL1", "PB7"), 23: ("REL2", "PB8"),
    24: ("LED", "PB9"), 27: ("SENSE_N", "PB12"),
}
seen = set()
for net in netlist.findall("nets/net"):
    for node in net.findall("node[@ref='U1']"):
        pin = int(node.attrib["pin"])
        name = net.attrib["name"].lstrip("/")
        function = node.attrib["pinfunction"].split("_")[0]
        assert pin not in seen
        seen.add(pin)
        if pin in expected:
            assert (name, function) == expected[pin], (pin, name, function)
        else:
            assert name.startswith("unconnected-"), (pin, name)
assert seen == set(range(1, 29))
print("PASS all 28 CH32X035G8R6 pins against the KiCad netlist")
