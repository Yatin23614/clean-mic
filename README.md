# Clean Mic

A microphone for meetings that only lets your voice through, and can turn quiet speech or a whisper into your
normal voice. Everything runs on your own computer; nothing is uploaded.

## Install (Windows 10 version 1809 or later, or Windows 11, 64-bit)

1. Download **CleanMic-Setup.exe** from the [Releases page](../../releases) and run it. It needs no administrator rights and no internet, and about 700 MB of space.
   Windows may say it "protected your PC", because the installer isn't signed with a paid certificate. Choose
   **More info**, then **Run anyway**.
2. Install the free virtual cable from <https://vb-audio.com/Cable/> (run its setup as administrator), then restart Windows.
3. Open **Clean Mic** from the Start menu or desktop, press Space, and read the sentences aloud. The last six are whispered.

**Updating:** close Clean Mic and run the new installer. Your learned voice is kept.
**Removing:** Windows Settings, Apps, Clean Mic, Uninstall. It asks whether to delete your learned voice too.

## In a meeting

Choose **CABLE Output (VB-Audio Virtual Cable)** as the microphone in Zoom, Meet or Teams, and turn off the
meeting app's own noise suppression, which can cut whispers.

| Key | What it does |
|---|---|
| V | Only my voice: removes other people and noise (on at start) |
| N | Make it sound normal: raises quiet speech and rebuilds whispers (off at start) |
| T | Record 10 seconds and compare before and after |
| Space | Pause or start |
| L | Learn my voice again, for example after changing microphone |

Keys work while the Clean Mic window is in front.

## Good to know

- **Delay:** roughly 0.2 seconds normally, and 0.3 seconds with "Make it sound normal" on. A slower computer adds a
  little more by itself, up to about 0.55 seconds, to avoid gaps. There is one
  short pause when you switch it.
- **Similar voices:** someone who sounds a lot like you can be heard for just under a second before being blocked.
- **Whispering while someone near you talks loudly** does not work well: their voice masks yours.
- **Computer:** a processor with 4 or more cores from the last few years. No graphics card needed.
- **Your voice sample** is in `%LOCALAPPDATA%\CleanMic`. "Delete my voice" removes it.
- **If something goes wrong,** details are in `error.log` and `activity.log` in the same folder.
  They hold no sound and nothing you said.

## For developers

Run from source with `pip install -r requirements.txt`, `python -m clean_mic.models` and `python -m clean_mic`.

`python -m pytest` runs the tests. The sound tests need real recordings: clone
[MS-SNSD](https://github.com/microsoft/MS-SNSD) and set `CLEAN_MIC_TEST_AUDIO` to its folder; they are skipped otherwise.
`tools/export_models.py` recreates the two converted models. `installer/build.py` builds the installer on Linux. Design and plan are in `docs/superpowers`.

Built on [VoxLock](https://github.com/arbazsiddiqui/voxlock) and [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
(Apache-2.0), [kNN-VC](https://github.com/bshall/knn-vc) (MIT) with Microsoft's WavLM, and a
[WeSpeaker](https://github.com/wenet-e2e/wespeaker) voiceprint. VB-CABLE is made by VB-Audio and is not included.
