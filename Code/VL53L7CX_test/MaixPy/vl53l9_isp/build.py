"""Build with the target's compiler: CC=/path/to/target-gcc python build.py."""
import os
from pathlib import Path
import shlex
import subprocess

root = Path(__file__).resolve().parent
vendor = root / 'vendor'
st = vendor / 'vl53l9-transform-c/vl53l9-transform-c-lib'
includes = [st/'include/public', st/'include/private',
            vendor/'media-object/media-c/header-lib/include/public',
            vendor/'media-object/transform-c/header-lib/include/public']
out = Path(os.environ.get('L9_ISP_OUTPUT', str(root/'libsideeye_l9.so')))
subprocess.run(shlex.split(os.environ.get('CC', 'cc')) +
               ['-std=c11', '-O2', '-fPIC', '-shared', '-DVL53L9_TRANSFORM_LIGHT=0'] +
               ['-I'+str(p) for p in includes] + [str(root/'bridge.c')] +
               [str(p) for p in sorted((st/'src').rglob('*.c'))] +
               ['-lm', '-o', str(out)], check=True)
print(out)
