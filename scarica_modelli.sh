#!/bin/bash
# Scarica i modelli gratuiti che girano sul tuo computer (circa 400 MB):
#  - Kokoro (voce di Jarvis)        -> modelli/kokoro-v1.0.onnx, modelli/voices-v1.0.bin
#  - Vosk italiano (parola "Jarvis") -> modelli/vosk-it
set -e
cd "$(dirname "$0")"
mkdir -p modelli && cd modelli
K=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -f kokoro-v1.0.onnx ] || curl -fL -o kokoro-v1.0.onnx "$K/kokoro-v1.0.onnx"
[ -f voices-v1.0.bin ] || curl -fL -o voices-v1.0.bin "$K/voices-v1.0.bin"
if [ ! -d vosk-it ]; then
  curl -fL -o vosk-it.zip https://alphacephei.com/vosk/models/vosk-model-small-it-0.22.zip
  unzip -q vosk-it.zip && rm vosk-it.zip && mv vosk-model-small-it-0.22 vosk-it
fi
echo "Modelli pronti in $(pwd)"
