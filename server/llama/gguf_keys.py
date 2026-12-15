#!/usr/bin/env python3
"""Print a GGUF file's settings (not the tokenizer lists): what a model file
says it is, with nothing to install. Handy when llama-server says
"key not found in model".

    python3 gguf_keys.py models/some-model.gguf
"""
import struct
import sys

SIZES = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}


def main(path):
    f = open(path, 'rb')

    def r(fmt):
        return struct.unpack('<' + fmt, f.read(struct.calcsize('<' + fmt)))[0]

    def s():
        return f.read(r('Q')).decode('utf-8', 'replace')

    def val(t):
        if t == 8:
            return s()
        if t == 9:
            it, n = r('I'), r('Q')
            items = [val(it) for _ in range(n)]
            return f'[array of {n}]' if n > 8 else items
        return r(SIZES[t])

    if f.read(4) != b'GGUF':
        sys.exit(f'{path}: not a GGUF file')
    print('version', r('I'), 'tensors', r('Q'))
    for _ in range(r('Q')):
        k, t = s(), r('I')
        v = val(t)
        if 'token' not in k:
            print(k, '=', v)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
