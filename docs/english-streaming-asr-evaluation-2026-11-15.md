# English streaming ASR trial — 2026-11-15

## Candidate

- Model: NVIDIA Nemotron Speech Streaming English, 0.6B parameters, sherpa-onnx ONNX export, INT8, 560 ms chunks.
- Archive: `sherpa-onnx-nemotron-speech-streaming-en-0.6b-560ms-int8-2026-04-25.tar.bz2` from the [sherpa-onnx ASR models release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models).
- SHA-256: `78e2b79fcf7271553a74402a76b771b09ea40117a39566a79f52235b23db6358`.
- Runtime: installed project venv `sherpa-onnx` 2.0.1; CPU provider; Apple M5 Max; 4 inference threads.
- License shown on the NVIDIA English model card: NVIDIA Open Model License Agreement. Verify the exact exported package and notices before redistribution; this trial does not add model weights to the repository or application bundle.
- Local test copy: `~/Library/Application Support/ai_help/model-tests/nemotron-en/`.

## Results

Three bundled reference WAVs include expected transcripts in the archive. Two 16 kHz examples were recognized correctly apart from capitalization/punctuation:

| Audio | Duration | Decode time | Result |
|---|---:|---:|---|
| `0.wav` | 6.62 s | 0.37 s | “After early nightfall, the yellow lamps would light up here and there the squalid quarter of the brothels” |
| `1.wav` | 16.71 s | 0.95 s | Full expected sentence, with capitalization and punctuation |

A local macOS voice generated a 3.44 s PCM/16 kHz mono test phrase: “Good morning. Please move the meeting to Thursday at three PM.” Processing took 0.20 s. The online stream yielded useful partial hypotheses after roughly 1.1 s, but the final hypothesis omitted “Good” and “PM”. This demonstrates that latency is promising, while short leading words and utterance-end completion need improvement and broader testing.

## Interpretation and next work

This is a smoke test on two bundled reference utterances and one synthetic phrase, not a quality benchmark for the user's microphone. It supports trying this model as the English streaming candidate on the Mac; it does not justify replacing the current recognizer yet.

The ai_help microphone path currently buffers phrases and calls a whole-phrase recognizer. It does not forward live partial hypotheses to assistant messages. Integrating true streaming therefore requires a separate English stream lifecycle, partial/commit handling, language-profile routing shared by assistant voice input and meeting audio, and an explicit assistant-message mode for English-to-Russian translation. Keep the active GigaAM selection and meeting/archive paths unchanged until the integrated path passes golden audio and live microphone tests.

The model files, generated audio, and test WAVs remain outside the repository. No production settings, models, or installed app were changed in this trial.
