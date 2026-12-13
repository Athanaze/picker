"""Check target, entry, image bounds and USB identity without hardware."""
import hashlib
from pathlib import Path
import sys

image = Path(sys.argv[1]).read_bytes()
assert 1024 <= len(image) <= 62 * 1024 and len(image) % 4 == 0
assert image[:16] == bytes.fromhex("6f000001") + b"CAMD-X035G8R"
assert bytes.fromhex("12010002ef020140feca0140000201020301") in image
print(f'CH32X035G8R6 {len(image)} bytes SHA-256 {hashlib.sha256(image).hexdigest()}')
