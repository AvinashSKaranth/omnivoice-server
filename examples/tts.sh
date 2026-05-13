#!/bin/bash

set -eu

../build/omnivoice-tts \
    --model ../../models/omnivoice-base-Q4_K_M.gguf \
    --codec ../../models/omnivoice-tokenizer-Q4_K_M.gguf \
    --instruct "male, young adult, moderate pitch" \
    --lang English \
    -o tts.wav < prompt.txt
