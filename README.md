# EDMC-C14-SoundViewer

[EDMC](https://github.com/EDCD/EDMarketConnector) plugin showing your computer's sound in real time inside the
EDMC window: spectrogram, scrolling waveform and oscilloscope. Handy to inspect odd in-game sounds
(Thargoid probes and the like) without firing up Audacity.

![c14-soundviewer-spectro](https://user-images.githubusercontent.com/114026279/205447387-2ca2c480-deb7-4aa9-9b77-2008b82b79b6.png)

## What's new in 2.0

- **Captures your speakers directly**: no "Stereo Mix" or virtual audio cable needed anymore
  (WASAPI loopback on Windows, PulseAudio/PipeWire monitor on Linux).
- **Linear-frequency spectrogram** in dBFS: shapes hidden in a sound keep their proportions.
- Continuous capture, no gaps; smooth scrolling; much lighter on EDMC.
- **Save button**: writes the last seconds as WAV + full-resolution spectrogram PNG.
  Nothing is ever written to disk unless you press it.
- Settings tab in EDMC preferences (frequency range, contrast, size, time span, save folder…).

## Installation

1. Download the latest release zip for your system (`-windows.zip` or `-linux.zip`).
2. Close EDMC. **Upgrading from 1.x?** Delete the old `EDMC-C14-SoundViewer` folder first.
3. Extract the zip into the EDMC plugins folder (*File → Settings → Plugins → Open*). You should get
   `plugins/EDMC_C14_SoundViewer/` containing `load.py` and `bin/C14-webservice(.exe)`.
4. Start EDMC.

## Usage

Press **▶**: the plugin starts the capture server in the background and listens to your default
speakers. Pick another output or an input (microphone) in the list if needed. Switch views with
**Spectrum / Wave / Scope**, press **Save** to keep the last seconds (default 10 s, saved in
`Documents/C14-SoundViewer`). For a clean reading, mute music and voice chat.

### Linux

- **EDMC running natively** (from source): use the Linux release; the plugin starts `bin/C14-webservice`.
- **EDMC running inside the game's Proton/Wine prefix**: start the Linux `C14-webservice` natively
  yourself (it listens on `127.0.0.1:5005`); the plugin connects to it.

## Troubleshooting

- Status line starting with ⚠: the message tells what went wrong; server logs are in
  `%TEMP%\C14-webservice.log` (Windows) or `/tmp/C14-webservice.log` (Linux).
- The server uses port 5005 (changeable in settings) and stops by itself 30 s after EDMC stops polling it.

## How it works

The plugin (pure Python, only uses what EDMC ships) talks over HTTP on localhost to
[C14-SoundViewer-webservice](https://github.com/Caprica-XIV/C14-SoundViewer-webservice), a separate program doing the audio
capture and FFT with numpy. Keeping it separate keeps EDMC responsive and safe from audio driver crashes.

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q          # worker tests use ../C14-SoundViewer-webservice if present
.\tools\install-dev.ps1                    # copy plugin + built server into EDMC plugins folder
```

## Disclaimer

This software is provided as is, you might use it at your own risk.
By using this software you acknowledge that the writer shall not be responsible for any damages
or consequences resulting of the uses of the software.

You can contact me here, on [Bluesky](https://bsky.app/profile/cmdxiv.bsky.social) or through [twitter](https://twitter.com/CmdrXiv) ;)

## License

This software is under the [MIT license](LICENSE).
