# Clean Mic: design

Approved in chat on 2026-12-24 ("Build for Windows"). Items marked **(call)** are the builder's decisions.

## Intent
A Windows app that sits between the real microphone and meeting apps. It learns the user's voice, removes
everyone and everything else, and, only when a button is on, turns speech that is quieter than the user's
usual level into their normal voice. Presumed reason (stated to the user, not corrected): joining calls
where they cannot speak up.

## What the user sees
1. **Learn my voice**: read sentences shown on screen, about 2 minutes. Stored only on this PC, deletable.
2. **Meeting mic**: pick the app's virtual microphone in Zoom, Meet or Teams.
3. **Only my voice**: on by default.
4. **Make it sound normal**: off by default; acts only on quieter-than-usual speech. Normal speech passes.
5. **Test**: record 10 seconds, play before and after.

## Look (requested by the user)
Curved window corners and an easy-to-read interface in the style of a terminal assistant such as the
Claude CLI: dark warm background, monospace text, one accent colour, rounded boxes, single-key shortcuts.
Own name and mark; no Claude logo or wordmark. **(call)**

## Non-goals and anti-goals
- No cloud processing, no accounts, no saved meeting audio.
- No voice import from files: the sample is read live, so the app is for the user's own voice. **(call)**
- Must never cut the user off to keep someone else out: when unsure, let audio through. **(call)**
- With "Make it sound normal" off, speech is never regenerated or boosted.

## Approaches
| Approach | Trade-off |
|---|---|
| **Desktop app + virtual cable (picked)** | Works in every meeting app; needs a one-time driver install |
| Browser extension | No driver, but only browser meetings, and too weak for whisper rebuilding |
| Cloud voice service | Best quality, but sends all speech to a third party, costs money, adds delay |

## Measured on 4 CPU cores, no GPU (real VCTK voices, simulated whispers)
| Question | Result |
|---|---|
| Rebuilt whisper, streamed | 3-8% word errors; speaker similarity 0.52 -> 0.75 (real speech 0.85) |
| Rebuild time per 200 ms | ~120 ms (int8 encoder 30 ms + vocoder 90 ms) |
| Voiceprint, 1.2 s clips | 0% errors over 4 speakers; 0.5 s clips 1.2% |
| VoxLock isolation | One pair separated perfectly even at +5 dB; one similar-sounding pair not separated |
| VoxLock on whispers | Normal sample suppresses whisper by ~20 dB; whispered sample keeps it through babble |
| Lighter noise removers on whispers | DPDFNet raised word errors from 0% to as much as 62%, so not used there |
| VoxLock slice size | Must be >= 40 ms; 8 ms slices run 4-6x too slow |

## Sound path (16 kHz mono, 64 ms slices)
- **Only my voice** = VoxLock with the normal sample, then a voiceprint gate that closes after ~0.8 s of
  evidence that the speaker is not the user. The gate covers the similar-voice failure above.
- **Quiet** = below the learned usual level by a margin. Quiet with vocal tone: boost to the usual level.
  Quiet without vocal tone (whisper): rebuild directly.
- VoxLock is not used on whispers: in the finished engine it raised word errors from 0-2% to 15-58%. A whisper
  voiceprint decides whether a whisper is the user's; the short whispered passage is learned for that.
- **Rebuild** = kNN-VC: WavLM layer 6 features matched to the user's own recordings, then HiFi-GAN.
  Matching uses a simulated-whisper copy of the sample, paired frame by frame with the original.
- With "Make it sound normal" on, all sound is delayed equally so switching between paths is seamless.
- Only a voice already recognised as the user's is raised, so a quiet stranger never is. **(call)**
- Delay with "Make it sound normal" on: 0.28 s in a simulated live run on 4 cores (0.69 s in the first version).
  Steps of 120 ms with 40 ms of look-ahead and a 20-frame encoder window. Whisper word errors, two speakers: 4% and 7%
  in quiet (first version 4% and 0%), 21% and 16% with loud chatter (first version 12% and 4%).
- Pieces are shifted by up to 10 ms so their waveforms line up where they join.

## Constraints
- A Windows virtual microphone needs a signed driver, so the app uses VB-CABLE, which the user installs
  themselves. It appears as "CABLE Output" unless renamed in Windows sound settings.
- Known limit: someone talking loudly over a whisper is not removed reliably.
- Licences: VoxLock, sherpa-onnx Apache-2.0; kNN-VC MIT.
- Built on Linux and tested as a Windows program under Wine with a virtual microphone and cable: normal speech
  unchanged, whisper rebuilt with 0% word errors, another speaker 15 dB quieter. Not yet tried on a real Windows PC.

## Never deleting the user
Isolation removes whispers, and can remove the user's own voice on a microphone that sounds different from the one it was
learned on. So whenever it deletes most of what is said, the untouched sound is compared with the user's voiceprints; if
it is the user, the untouched sound goes through. This takes about 1 second of speech the first time, and other people
are still blocked. The window then suggests learning the voice again on that microphone.

## Installer
One per-user `CleanMic-Setup.exe` (NSIS) with its own Python, libraries and models; no downloads or administrator
rights. Start menu and desktop shortcuts, an entry in Windows' app list, and an uninstaller that keeps the learned voice
unless told otherwise. It will not replace files while the app is open. A second start shows the open window. It is not
code-signed, which would need a paid certificate, so Windows shows a warning. numpy and Qt are pinned to versions that
also run under Wine, so the tested build is the shipped build. **(call)**

## Left to the builder
Python, onnxruntime, sounddevice, PySide6; thresholds; packaging.
