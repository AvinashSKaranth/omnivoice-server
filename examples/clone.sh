#!/bin/bash

set -eu

../build/omnivoice-tts \
    --model ../../models/omnivoice-base-Q4_K_M.gguf \
    --codec ../../models/omnivoice-tokenizer-Q4_K_M.gguf \
    --ref-wav freeman.wav \
    --ref-text freeman.txt \
    --lang English \
    -o clone.wav < prompt.txt
