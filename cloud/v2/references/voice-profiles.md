# Approved voice profiles
## Telugu
- Hima Telugu model `Prahaladha/hima-tts-nano-te-ONNX`, built-in Karthik, full-precision step/frame/decoder (not int8). Verified private model revision in MODEL_REVISION and file hashes in SHA256SUMS. Exact voice sample was explicitly approved Dec 23 2026.
- Model repository https://huggingface.co/Prahaladha/hima-tts-nano-te-ONNX ; license is 'other'. Keep weights as a private local model cache, not distributed in this ZIP. Only private demos until commercial model, training voice and output permissions are resolved.
- Sentence-by-sentence synthesis, seed 28+card_index+17*sentence_index, 0.1-second sentence gap, trim excess leading/trailing silence only, 6 ms edge ramp. For the approved script full-precision raw TTS was faster than earlier quantized take; atempo=0.86 achieved the user's preferred 37.2-second pacing (vs 41 s old). New scripts adjust tempo only to match natural conversational pacing. High-pass 65 Hz / low-pass 10 kHz, avoid heavy denoise. Normalize final mix to -16 LUFS, true peak target -1.8 dBTP.
- Model directory private reference: select the cached `hima-karthik-fp32` directory on the rendering computer, or fetch files at the pinned model revision and validate hashes. Required packages: onnxruntime, numpy, safetensors, sentencepiece, PyYAML. Do not execute unknown remote code; review bundled inference scripts before running.
## English
- Kokoro v1.0 int8 ONNX, voice `af_heart`, English US, speed 1.0. Files kokoro-v1.0.int8.onnx and voices-v1.0.bin, hashes in english-model-sha256.txt. This is the earlier approved female voice, not the experimental male speaking English.
- Dependencies kokoro-onnx, onnxruntime, numpy and its phonemizer dependencies. Use the preserved original Top 10 source archive for baseline exactness.
## Audio
- `assets/approved-music.wav` is the original composed tonal instrumental bed. No copyrighted songs, white noise, or repeated hiss/woosh effects. For carousel use continuous bed with voice priority; set volume ≈ 0.065, final normalize. For Top10 use original 112 BPM score and mix in baseline source archive.
- English Karthik private audition not yet selected. Never substitute it automatically.
