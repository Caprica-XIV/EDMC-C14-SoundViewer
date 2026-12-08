# Changelog

## 2.0.0

Complete rewrite of the plugin and of its capture server.

- **No more "Stereo Mix" or virtual cable**: captures your speakers directly
  (WASAPI loopback on Windows, PulseAudio/PipeWire monitor on Linux).
- **Linux support** (EDMC from source, or EDMC inside the Proton prefix with the Linux server run natively).
- **Linear-frequency spectrogram** in dBFS: shapes hidden in a sound keep their proportions
  (the previous Mel scale distorted them).
- **Lin/Log toggle** for the spectrogram: linear keeps shapes faithful, logarithmic details the low end.
- **Resizable view**: follows the EDMC window width, drag the bar under it to change its height;
  the last seconds are redrawn at the new size, nothing is lost.
- Continuous capture without gaps, smooth scrolling views (spectrum, wave, scope), automatic gain.
- **Save** button: last seconds as WAV + full-resolution spectrogram PNG. Nothing is written otherwise.
- Settings tab in EDMC preferences; selected device remembered.
- Much more stable: EDMC's UI is only touched from its main thread; the server stops with EDMC.
- Plugin folder renamed `EDMC_C14_SoundViewer` (importable name required by EDMC):
  **delete the old `EDMC-C14-SoundViewer` folder** before installing.
- Server executable is 4× smaller (~20 MB instead of 97 MB).

## 1.0.0

- Start server button.
