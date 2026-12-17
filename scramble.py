#!/usr/bin/env python3

from PIL import Image
import numpy as np
import hashlib
import sys

def make_seed(key):
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % (2**32)

def scramble_image(input_file, output_file, key):
    img = Image.open(input_file)
    arr = np.array(img)

    shape = arr.shape
    flat = arr.reshape(-1, arr.shape[-1])

    seed = make_seed(key)
    rng = np.random.default_rng(seed)

    perm = rng.permutation(len(flat))

    scrambled = flat[perm]
    scrambled = scrambled.reshape(shape)

    Image.fromarray(scrambled).save(output_file)

def unscramble_image(input_file, output_file, key):
    img = Image.open(input_file)
    arr = np.array(img)

    shape = arr.shape
    flat = arr.reshape(-1, arr.shape[-1])

    seed = make_seed(key)
    rng = np.random.default_rng(seed)

    perm = rng.permutation(len(flat))

    inverse = np.argsort(perm)

    restored = flat[inverse]
    restored = restored.reshape(shape)

    Image.fromarray(restored).save(output_file)

if __name__ == "__main__":
    mode = sys.argv[1]
    infile = sys.argv[2]
    outfile = sys.argv[3]
    key = sys.argv[4]

    if mode == "scramble":
        scramble_image(infile, outfile, key)
    elif mode == "unscramble":
        unscramble_image(infile, outfile, key)
