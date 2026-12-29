"""Regenerate the VL53L9 patch from the retained, BSD-licensed ST C header."""
from pathlib import Path
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = (ROOT / 'tests/c_reference/vl53l9/vl53l9_patch.h').read_text()
    array = source.split('g_vl53l9_fw_patch[] = {', 1)[1].split('}', 1)[0]
    firmware = bytes(int(value, 16) for value in re.findall(r'0x([0-9a-fA-F]{2})', array))
    expected = '09ad32f8f20b226b1544169a632e2cebc0081d8846892e685c9e8d8f3313c2cf'
    digest = hashlib.sha256(firmware).hexdigest()
    if len(firmware) != 9865 or digest != expected:
        raise ValueError('Unexpected patch; update the port and reference together')
    output = ROOT / 'vl53l9_data'
    output.mkdir(exist_ok=True)
    (output / 'firmware.bin').write_bytes(firmware)
    (output / 'manifest.json').write_text(json.dumps({'firmware.bin': {
        'size': len(firmware), 'sha256': digest, 'version': '0.17'}}, indent=2) + '\n')
    (output / 'LICENSE.md').write_text((ROOT / 'tests/c_reference/vl53l9/LICENSE.md').read_text())


if __name__ == '__main__':
    main()
