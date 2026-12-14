# Playback assets

`synth-worker.js` combines FluidSynth 2.4.6 with libsndfile, js-synthesizer 1.13.0, and the WAV rendering worker from Humdrum Score Viewer. The first two components are distributed in the pinned js-synthesizer package. See the source for [js-synthesizer](https://github.com/jet2jet/js-synthesizer/tree/v1.13.0) and [fluidsynth-emscripten](https://github.com/jet2jet/fluidsynth-emscripten).

TimGM6mb is distributed under GPL-2.0-only. The SoundFont is available from the [MuseScore repository](https://github.com/musescore/musescore-old/commit/90c33ef9d87b3f5ff92efd3b07d89eb455fb1fef). See `TimGM6mb-Copyright.txt` for the copyright notice.

The homepage comparison uses the matching **Score MIDI** and **INSPIRE** PC50 renders of Chopin's *Fantaisie-Impromptu*, Op. 66, from the sibling `INSPIRE-study/PC50/01` data. The public audio files are named `op66-score.mp3` and `op66-inspire.mp3`.
