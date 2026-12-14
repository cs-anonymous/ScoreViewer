# INSPIRE

**INtegrated Score-to-Performance InterpRetation for Expressive Piano Rendering**

*From score to expressive performance.*

INSPIRE is a workspace for reading and annotating piano scores, converting sheet music scans, and generating expressive MIDI performances. It serves a Vue score library and the Verovio Humdrum Viewer editor from one FastAPI application. The original VHV editing commands remain available inside the editor at `/vhv/`.

## Deployment targets

- Main INSPIRE workspace at [inspire0.com](https://inspire0.com).
- Performance study demo at [demo.inspire0.com](https://demo.inspire0.com), served from the sibling `INSPIRE-study` project and its PC50 and ASAP23 performance data.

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

Open [INSPIRE on port 8765](http://127.0.0.1:8765). For an SSH workspace, forward that port in VS Code. The build requires Node.js 20.19+ or 22.12+.

Built-in examples include a compact Transcoda score. Open it from the library or import a local `.krn` file. Reader's **Compact Kern notation** uses Transcoda's chord-duration shorthand and empty **kern** cells for null tokens. Editing preserves the Humdrum headers, spines, expression markings, and line numbers. INSPIRE expands the shorthand when rendering or saving standard Humdrum. The editor also reads page breaks and page geometry from `!!!KERN-LAYOUT:` reference records.

The reader opens scores in tabs and restores their position when switching back. It starts in vertical scroll mode and fits one page per row to the available width. Change **Pages per row** in **Reader settings** to show up to four pages side by side. Pinch on a touch screen or use a trackpad pinch or Ctrl/Command-scroll over the score to zoom. In horizontal paging mode, swipe right to advance or left to go back.

Scroll while paused or drag the bottom timeline to update the playback time and displayed pages. During playback, a translucent cursor follows the score and the corresponding Kern row is highlighted. Double-click a musical row in the source to move the cursor and playback position there. The current system stays centered during playback. Manual scrolling keeps the audio running and the reader returns to the current system after the gesture ends. The translucent playback controls include the speed slider and the recording chooser. FluidSynth plays MIDI with the bundled TimGM SoundFont or the SoundFont uploaded to your account. The reader starts with Score MIDI generated from the current notation. In the recording chooser, a dataset performance can follow the score using its aligned notes. ASAP performances can use notes inferred from the dataset's beat annotations or fall back to beat-level synchronization. When a recording has insufficient alignment for the current edition, the player still offers its MIDI.

The recording catalog reads the original performance files from the local PianoCoRe and ASAP datasets. Set `SCOREVIEWER_CATALOG` to the score-source CSV and `SCOREVIEWER_PIANOCORE_DIR` or `SCOREVIEWER_ASAP_DIR` to point to another dataset installation. The catalogue retains the source linkage when a library score is saved as a personal copy.

The library at `/library` has **Public Library** and **My Library**. Public works use the same relative path to match their Kern and Transcoda files. Each work appears once and opens in Kern by default when both formats are available. The format selector opens the corresponding source file. `/api/library/coverage` lists public works missing either format. Tags can be filtered in the library and edited from an open score. They are stored in a `!!!LAB:` record as comma-separated labels.

Use **Save to library** to make editable copies. The app writes them under `data/scores/`. Set `SCOREVIEWER_DATA_DIR` to change that directory. The library discovers the adjacent Transcoda output directories when available. The environment variables below configure the two public format roots.

```sh
SCOREVIEWER_LIBRARY_DIR=../transcoda/outputs/kern-with-layout \
  SCOREVIEWER_COMPACT_LIBRARY_DIR=../transcoda/outputs/transcoda-v2 \
  python -m uvicorn server.main:app --host 127.0.0.1 --port 8765
```

The score-first reader, nearby page controls and tag filters draw on [Piascore's reader](https://piascore.com/en/service/piascore/).

## Melody

Open a Library score in Reader and click **Melody** to switch the current tab to the three-dimensional view. Both views share the tabs, recording, speed, and playhead. Click **Score** to return to Reader for Kern editing. **Original pages** uses the score's encoded pagination when available. **Single line** lays out the entire score as one continuous system. The camera follows the performance in either layout, including after a timeline seek or layout change.

The player starts with Score MIDI and uses the Reader's SoundFont and playback speed. Choose a linked performance to use its MIDI and alignment. MIDI without alignment is playable with a stationary score. The browser needs WebGL 2 for the 3D stage. [Melody project](https://github.com/cs-anonymous/melody)

### Reader annotations

Open **Annotations** in Reader to edit your private score annotations. **Reader settings → Annotation settings** contains display options and tools for adding fingerings, practice circles or accidentals, text and chord labels, melody traces, and boxes. Valid TSV edits save automatically.

The Kern and Annotation editors share a resizable split with the score. Drag the divider to resize both editors. Click a score annotation to jump to its numbered TSV group, or double-click a TSV row to locate the associated group in the score. Open **MuseAgent** and choose **Annotate** to generate annotations. Review the result on the score before applying the groups you want to keep.

## Accounts

Register or sign in on the public home page with a username and password. Registration starts with your username as your display name. Open the account page from the account icon to edit your display name, set the default playback speed and SoundFont, and configure Reader, Melody, Library, and OMR. Each workspace also provides its own settings from the gear icon in the upper right. Settings, personal scores, and OMR tasks belong to the signed-in account. The built-in catalogue is shared.

If this installation contains personal scores or OMR tasks created before accounts were added, create the destination account and run `python -m server.claim_legacy USERNAME` from the project directory to assign those records. To assign data saved in a former guest session, add `--guest-owner` with the matching `guest-…` owner value from the score metadata or OMR database.

## OMR

Open [OMR](http://127.0.0.1:8765/omr) to upload a PDF, PNG, JPEG, or WebP. Each upload has a persistent task URL and page-by-page progress. The original, editable **Kern**, and rendered score are visible together. Choose **Save draft** or **Mark reviewed** when you finish editing. Failed pages can be retried or corrected manually. **Export to Library** saves a single editable Humdrum score with the source page breaks and opens it in Reader. Later exports create separate copies when their content or metadata changes.

The server stores originals, page previews, recognition results, and corrections in `data/omr/`. Files may be up to 50 MiB, with up to 100 pages per PDF. Install Poppler (`pdfinfo` and `pdftoppm`) for PDF uploads. Each pending page starts its own Transcoda process, and each INSPIRE synthesis runs independently. Neither task type has an application concurrency cap.

Set up the [Transcoda V2.1 inference environment](https://github.com/btrkeks/transcoda#quickstart) in an adjacent `transcoda` checkout. INSPIRE runs recognition locally using that checkout's `.venv` when available. The worker uses CPU by default and can be configured with:

| Environment variable | Purpose |
| --- | --- |
| `SCOREVIEWER_TRANSCODA_DIR` | Path to the Transcoda checkout |
| `SCOREVIEWER_TRANSCODA_PYTHON` | Python interpreter with Transcoda's inference dependencies |
| `SCOREVIEWER_TRANSCODA_CHECKPOINT` | Optional checkpoint path |
| `SCOREVIEWER_TRANSCODA_DEVICE` | Inference device, such as `cpu` or `cuda:0` |
| `SCOREVIEWER_TRANSCODA_THREADS` | CPU threads per model worker, default 4 |

The published Transcoda weights are licensed under [CC BY-NC 4.0](https://huggingface.co/btrkeks/transcoda-v2.1). Dynamics, fingerings, and other performance markings can require manual correction.

### OMR assistant

**Review pages** opens the assistant with editable instructions. Choose **Page range** to select the first and last pages, or specify a range such as “only review pages 1–6” in a project request. Choose the current page to request a single-page revision. For a question about the current page, use the regular chat composer. Select **Send** to start. The server compares each page’s saved Kern and original image in parallel. Review, editing, chat, and context compaction share 10 concurrent model requests. A failed page gets up to three immediate retries. After the other pages finish, you can retry any failed pages or apply the completed pages.

Proposed changes appear in the editor and rendered score as each page finishes, with green added lines and red deleted lines. **Apply to project** saves the reviewed pages in one transaction. Draft edits stay available while switching pages. **Save all drafts** saves them together. The export dialog accepts a range of recognized pages, even while recognition is still running.

Set `SCOREVIEWER_OMR_AI_MODEL` to a model that supports streaming, function tools, and image input over the Responses API. Put `SCOREVIEWER_OMR_AI_KEY` in the project root’s server-side `.env` for an authenticated provider. The default API base URL is `https://api.openai.com/v1`. Set `SCOREVIEWER_OMR_AI_URL` to use a different OpenAI-compatible API. MuseAgent runs on the INSPIRE server through Pydantic AI. For model requests the server resizes the original page preview to a maximum long edge of 1920 pixels and compresses it, keeping the uploaded source and Transcoda input at their original resolution.

### MuseAgent and INSPIRE

Click **MuseAgent** in the toolbar to open the right sidebar. Expand it to focus on the conversation. The **Agent** tab lists all your conversations. You can create, filter and rename conversations and return to the resource from the same thread. Multiple conversations can belong to one score or OMR project. Library conversations search metadata available to your account. For an imported file still stored in the browser, reopen the file in Reader to supply its Kern.

Reader sends the active Kern and matching saved personal annotations with ordinary questions. **Edit Kern**, **Locate**, **Generate annotations**, and **Synthesize with INSPIRE** are explicit actions. The Kern preview marks removed lines in red and additions in green. **Apply to editor** saves the accepted proposal and adds a version. Applying an edit to a shared score creates a private copy. OMR conversations stay within the linked project, and OMR recognition retries and INSPIRE synthesis run through scoped MCP tools.

The server saves conversation history, proposals, and run events in SQLite. Refreshing or navigating away preserves an active run. Interrupted OMR project reviews resume from their saved page states. An interrupted ordinary model run can be retried after a server restart. Existing ChatKit transcripts and pending proposals are imported on first startup.

In Reader, open **Recordings** and choose **Synthesize with INSPIRE V1**. The server renders the current Kern using the original E + DLM checkpoint from INSPIRE2’s `docs/exp1202.md` at step 15,284. The result appears as **INSPIRE V1 performance**. Select it and press **Play**. The recording is saved in **My Library**. A shared score or an unsaved revision is saved as a private copy.

Set `SCOREVIEWER_INSPIRE_DIR` to the INSPIRE2 checkout and `SCOREVIEWER_INSPIRE_PYTHON` to its Python interpreter. V1 reads `training/t5/checkpoint_15284.pt` and `metadata.json` from `results/exp1202_e_test_valid`. Use `SCOREVIEWER_INSPIRE_V1_DIR` to point to a relocated experiment directory and `SCOREVIEWER_INSPIRE_V1_DEVICE` to select a device. The default uses the first CUDA GPU when available, with a CPU fallback.

**Synthesize with INSPIRE** in MuseAgent uses the published Pianist Transformer rendering checkpoint from `SCOREVIEWER_INSPIRE_CHECKPOINT`. Set `SCOREVIEWER_INSPIRE_DEVICE` to override its CPU default.

### Version history

Use **History** in Reader or an OMR project to browse saved versions, compare any two versions, and restore an earlier one. Reader **Apply to editor** saves a version and creates a copy in **My Library** for a shared score. OMR **Apply to editor**, **Save draft**, **Save all drafts**, and **Apply to project** each create one project version. The OMR diff can be viewed by changed page. Restoring creates a new version and keeps earlier versions available. History stores compressed Kern and reuses identical page text between versions.

## Upstream Verovio Humdrum Viewer

[VHV](http://verovio.humdrum.org) is an online
[Humdrum](http://www.humdrum.org) file notation editor and renderer that uses
the [verovio](http://verovio.org) typesetting engine for generating graphical notation, the 
[ace text editor](https://ace.c9.io) for editing the score text, and
[humlib](http://humlib.humdrum.org) for digital score processing in the Humdrum file syntax.

* [Documentation for VHV](http://doc.verovio.humdrum.org)
* [Maintenance documentation for VHV](http://doc.verovio.humdrum.org/maintenance/newpage)
* [Presentation of VHV at the Music Encoding Conference, Tours, France 2017](http://bit.ly/mec2017-vhv)

