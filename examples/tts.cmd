@echo off

set PATH=%~dp0..\build\Release;%PATH%

omnivoice-tts.exe ^
    --model ..\..\models\omnivoice-base-Q4_K_M.gguf ^
    --codec ..\..\models\omnivoice-tokenizer-Q4_K_M.gguf ^
    --instruct "male, young adult, moderate pitch, whisper" ^
    --lang English ^
    -o tts.wav < prompt.txt

pause
