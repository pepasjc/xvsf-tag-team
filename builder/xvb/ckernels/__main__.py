import os
from . import build_native, build_wasm, WASM
print(build_native(force=True))
print(build_wasm(), os.path.getsize(WASM), "bytes")
