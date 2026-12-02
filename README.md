# ScoreViewer

ScoreViewer serves a Vue score library and the Verovio Humdrum Viewer editor from one FastAPI application. The original VHV editing commands remain available inside the editor at `/vhv/`.

## Run locally

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
npm --prefix tools ci
npm --prefix tools run build
npm --prefix web ci
npm --prefix web run build
python -m uvicorn server.main:app --host 127.0.0.1 --port 8765
```

Open [ScoreViewer on port 8765](http://127.0.0.1:8765). For an SSH workspace, forward that port in VS Code. The build requires Node.js 20.19+ or 22.12+.

Built-in examples include a compact Transcoda score. Open it from the library or import a local `.krn` file. ScoreViewer expands the Transcoda shorthand before editing and saves editable standard Humdrum. The editor also reads page breaks and page geometry from `!!!KERN-LAYOUT:` reference records when present.

The reader opens scores in tabs and restores their position when switching back. It starts in vertical scroll mode and fits one page per row to the available width. Change **Pages per row** under **Settings → Reader** to show up to four pages side by side. Pinch on a touch screen or use a trackpad pinch or Ctrl/Command-scroll over the score to zoom. In horizontal paging mode, swipe right to advance or left to go back.

Scroll while paused or drag the bottom timeline to update the playback time and displayed pages. During playback, the current system stays centered. Manual scrolling keeps the audio running and the reader returns to the current system after the gesture ends. The translucent playback controls include the speed slider and the recording chooser. FluidSynth plays MIDI with the bundled TimGM SoundFont. The reader starts with Score MIDI generated from the current notation. In the recording chooser, a dataset performance can follow the score using its aligned notes. ASAP performances can use notes inferred from the dataset's beat annotations or fall back to beat-level synchronization. When a recording has insufficient alignment for the current edition, the player still offers its MIDI.

The recording catalog reads the original performance files from the local PianoCoRe and ASAP datasets. Set `SCOREVIEWER_CATALOG` to the score-source CSV and `SCOREVIEWER_PIANOCORE_DIR` or `SCOREVIEWER_ASAP_DIR` to point to another dataset installation. The catalogue retains the source linkage when a library score is saved as a personal copy.

The library at `/library` displays folder trees for full scores, compact scores and saved copies. Tags can be filtered in the library and edited from an open score. They are stored in a `!!!LAB:` record as comma-separated labels. The catalogue shows style and format as default tags for source scores that lack labels.

Use **Save to library** to make editable copies. The app writes them under `data/scores/`. Set `SCOREVIEWER_DATA_DIR` to change that directory. The library discovers the adjacent Transcoda output directories when available. Set either environment variable below to index a different collection.

```sh
SCOREVIEWER_LIBRARY_DIR=../transcoda/outputs/kern-with-layout \
  SCOREVIEWER_COMPACT_LIBRARY_DIR=../transcoda/outputs/transcoda-v2 \
  python -m uvicorn server.main:app --host 127.0.0.1 --port 8765
```

The score-first reader, nearby page controls and tag filters draw on [Piascore's reader](https://piascore.com/en/service/piascore/).

## Upstream Verovio Humdrum Viewer

[VHV](http://verovio.humdrum.org) is an online
[Humdrum](http://www.humdrum.org) file notation editor and renderer that uses
the [verovio](http://verovio.org) typesetting engine for generating graphical notation, the 
[ace text editor](https://ace.c9.io) for editing the score text, and
[humlib](http://humlib.humdrum.org) for digital score processing in the Humdrum file syntax.

* [Documentation for VHV](http://doc.verovio.humdrum.org)
* [Maintenance documentation for VHV](http://doc.verovio.humdrum.org/maintenance/newpage)
* [Presentation of VHV at the Music Encoding Conference, Tours, France 2017](http://bit.ly/mec2017-vhv)

