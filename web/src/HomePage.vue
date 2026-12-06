<script setup>
import { AudioLines, ArrowDown, ArrowRight, Brain, LibraryBig, MessageCircle, Music2, Piano, ScanLine, SquarePen } from '@lucide/vue'
import BrandLink from './BrandLink.vue'
import SignInForm from './SignInForm.vue'

defineProps({
  user: Object,
  changeSession: { type: Function, required: true },
  checking: Boolean,
  sessionProblem: String,
  assistantOpen: Boolean,
})
defineEmits(['enter', 'home', 'assistant'])

const features = [
  { icon: LibraryBig, title: 'A Humdrum **kern library', text: 'Organize scores by style, composer, and tags. Store notation, expression markings, and page layout in an editable source. Faithful MusicXML reconstruction is a design goal.' },
  { icon: SquarePen, title: 'Read, edit, and listen', text: 'Edit Kern beside the engraved score. Play Score MIDI, follow the synchronized cursor, or jump to a passage from its source row.' },
  { icon: ScanLine, title: 'Turn scans into scores', text: 'Upload a PDF or image to Transcoda. Compare the result with the original, correct each page, and save it to your library.' },
  { icon: AudioLines, title: 'Hear aligned performances', text: 'Choose a linked PianoCoRe or ASAP performance when available. Use the same recording in Reader and Melody.' },
  { icon: Music2, title: 'Melody 3D', text: 'Let the WebGL camera follow the selected performance across original pages or one continuous system.' },
  { icon: Brain, title: 'MuseAgent', text: 'Ask about a score, review suggested Kern edits, or search Library metadata.' },
  { icon: AudioLines, title: 'INSPIRE synthesis', text: 'Generate expressive MIDI and save it privately with the score for playback.' },
  { icon: SquarePen, title: 'On-score annotations', text: 'Save private fingerings, chord labels, melody traces and practice marks. Edit them on the score or as TSV.' },
]

const planned = [
  { icon: Piano, title: 'Piano waterfall', text: 'Follow the performance with falling notes and explore WebGL effects inspired by SeeMusic.' },
]
</script>

<template>
  <div class="home-page">
    <header class="site-header home-header">
      <BrandLink @click.exact.prevent="$emit('home')" />
      <nav aria-label="Home navigation">
        <a href="#features">Features</a>
        <a href="#roadmap">Roadmap</a>
      </nav>
      <div v-if="user" class="home-workspace-actions">
        <button type="button" class="icon-button" aria-label="MuseAgent" title="MuseAgent" :aria-pressed="assistantOpen"
          @click="$emit('assistant')"><MessageCircle :size="18" /></button>
        <a class="home-entry" href="/reader" @click.prevent="$emit('enter')">Open workspace <ArrowRight :size="17" /></a>
      </div>
      <a v-else class="home-entry" href="#access">Sign in <ArrowRight :size="17" /></a>
    </header>

    <main>
      <section class="home-hero" aria-labelledby="home-title">
        <div class="hero-content">
          <div class="hero-intro">
            <img class="hero-mark" src="/notadance-mono.svg" alt="" width="64" height="64" />
            <h1 id="home-title">Your sheet music,<br /> <em>in motion.</em></h1>
            <p>A workspace for collecting, editing, and playing scores. Start with a PDF or Humdrum file and follow the performance from engraved notation to 3D.</p>
            <a href="#features" class="home-more"><ArrowDown :size="16" /> Explore NotaDance</a>
          </div>
          <div id="access" class="home-access">
            <p v-if="checking" class="access-status" role="status">Checking your session…</p>
            <section v-else-if="user" class="signed-in-card">
              <h2>{{ user.displayName }}</h2>
              <a class="primary" href="/reader" @click.prevent="$emit('enter')">Open workspace <ArrowRight :size="16" /></a>
            </section>
            <template v-else>
              <p v-if="sessionProblem" class="access-status" role="alert">{{ sessionProblem }}</p>
              <p class="access-note">Sign in or create an account to save scores, OMR conversions, and personal settings.</p>
              <SignInForm :change-session="changeSession" />
            </template>
          </div>
        </div>
        <figure class="hero-figure">
          <img src="/previews/melody.webp" width="1080" height="560" fetchpriority="high" alt="Chopin’s score lit by the active notes in Melody" />
          <figcaption><span><Music2 :size="15" /> Melody in WebGL</span><span>Chopin · Étude Op. 25 No. 9</span></figcaption>
        </figure>
      </section>

      <section id="features" class="home-section" aria-labelledby="features-title">
        <h2 id="features-title">From the page to the performance</h2>
        <div class="home-previews">
          <figure>
            <img src="/previews/reader.webp" width="1240" height="691" loading="lazy" alt="Humdrum source and engraved piano score in Reader" />
            <figcaption>Reader · notation and synchronized Kern source</figcaption>
          </figure>
          <figure>
            <img src="/previews/omr.webp" width="1050" height="743" loading="lazy" alt="Original scanned score beside the recognized Kern source in OMR" />
            <figcaption>OMR · side-by-side review</figcaption>
          </figure>
        </div>
        <ul class="home-feature-list">
          <li v-for="feature in features" :key="feature.title">
            <component :is="feature.icon" :size="21" :stroke-width="1.65" />
            <div><h3>{{ feature.title }}</h3><p>{{ feature.text }}</p></div>
          </li>
        </ul>
      </section>

      <section id="roadmap" class="home-section home-roadmap" aria-labelledby="roadmap-title">
        <h2 id="roadmap-title">Planned capabilities</h2>
        <ul class="home-feature-list">
          <li v-for="feature in planned" :key="feature.title">
            <component :is="feature.icon" :size="21" :stroke-width="1.65" />
            <div><h3>{{ feature.title }}</h3><p>{{ feature.text }}</p></div>
          </li>
        </ul>
      </section>
    </main>

    <footer class="home-footer">
      <span>NotaDance</span>
      <a href="https://github.com/cs-anonymous/ScoreViewer/tree/scoreviewer-app">GitHub <ArrowRight :size="15" /></a>
    </footer>
  </div>
</template>

<style scoped>
.home-workspace-actions { display: flex; align-items: center; gap: .35rem; }
.home-page {
  --ink: #1d1917;
  --soft: #625852;
  --rule: #ded6ca;
  --paper: #f8f4ec;
  --accent: #4e3c77;
  --brand: #4e3c77;
  min-height: 100dvh;
  color: var(--ink);
  background: var(--paper);
  font-family: "Instrument Sans", Inter, system-ui, sans-serif;
}
.home-hero, .home-section, .home-footer {
  width: var(--site-width);
  margin-inline: auto;
}
.home-header { display: flex; align-items: center; gap: clamp(1rem, 4vw, 3rem); min-height: 70px; border-bottom: 1px solid var(--rule); }
.home-header nav { display: flex; gap: clamp(.75rem, 3vw, 2rem); color: var(--soft); font-size: .88rem; }
.home-entry, .home-more, .home-footer a { display: inline-flex; align-items: center; gap: .55rem; font-weight: 650; font-size: .88rem; }
.home-entry { margin-left: auto; white-space: nowrap; }
.home-entry:hover, .home-more:hover, .home-header nav a:hover, .home-footer a:hover { color: var(--accent); text-decoration: underline; text-underline-offset: .22em; }
.home-hero { padding-top: clamp(1.8rem, 5vw, 4.6rem); }
.hero-content { display: grid; grid-template-columns: minmax(0, 1fr) minmax(18rem, 22rem); align-items: center; gap: clamp(1.3rem, 5vw, 5rem); margin-bottom: clamp(1.5rem, 3vw, 2.8rem); }
.hero-mark { display: block; width: clamp(3rem, 6vw, 4rem); height: auto; margin-bottom: .75rem; }
.hero-intro h1, .home-section h2 { font-family: "Instrument Serif", "Baskervville", Georgia, serif; font-weight: 400; letter-spacing: -.06em; }
.hero-intro h1 { font-size: clamp(3.05rem, 7.4vw, 7.7rem); line-height: .91; }
.hero-intro h1 em { color: var(--accent); font-weight: inherit; }
.hero-intro p { max-width: 31rem; margin-block: 1.35rem 1.05rem; color: var(--soft); font-size: clamp(1rem, 1.65vw, 1.15rem); line-height: 1.62; }
.home-more { color: var(--accent); }
.home-access { display: grid; align-content: center; min-height: 17.5rem; scroll-margin-top: 1rem; }
.home-access :deep(.sign-in-form) { gap: .72rem; padding: 1.2rem; background: #fffdfa; border: 1px solid var(--rule); border-radius: 12px; }
.home-access :deep(.sign-in-form label) { color: var(--ink); }
.home-access :deep(.sign-in-form input) { border-color: var(--rule); border-radius: 7px; background: var(--paper); }
.home-access :deep(.sign-in-form .primary) { background: var(--accent); }
.home-access :deep(.sign-in-form .text-button) { color: var(--accent); }
.access-status { padding: .65rem 0; color: var(--soft); font-size: .9rem; }
.access-note { margin-bottom: .55rem; color: var(--soft); font-size: .84rem; line-height: 1.45; }
.signed-in-card { padding: 1.45rem; background: #fffdfa; border: 1px solid var(--rule); border-radius: 12px; }
.signed-in-card h2 { margin-bottom: 1rem; overflow-wrap: anywhere; }
figure { margin: 0; }
.hero-figure { overflow: hidden; border-radius: 16px; color: #f8f4ec; background: #241f24; }
.hero-figure img { display: block; width: 100%; height: clamp(225px, 37vw, 490px); object-fit: cover; object-position: center 54%; }
.hero-figure figcaption { display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: .78rem clamp(.8rem, 2vw, 1.3rem); color: #eee7e4; font-size: .8rem; }
.hero-figure figcaption span:first-child { display: inline-flex; align-items: center; gap: .5rem; font-weight: 650; }
.home-section { padding-block: clamp(2.5rem, 6vw, 5.4rem); }
.home-section h2 { margin-bottom: clamp(1.1rem, 3vw, 2rem); font-size: clamp(2.25rem, 4.7vw, 4.9rem); line-height: 1; }
.home-previews, .home-feature-list { display: grid; grid-template-columns: 1fr 1fr; gap: 1.15rem clamp(1.2rem, 3.8vw, 3rem); }
.home-previews figure { border: 1px solid var(--rule); border-radius: 12px; overflow: hidden; background: #fffdfa; }
.home-previews img { display: block; width: 100%; height: auto; aspect-ratio: 1.85; object-fit: cover; object-position: top; }
.home-previews figcaption { padding: .65rem .9rem; color: var(--soft); font-size: .84rem; }
.home-feature-list { margin: 1.5rem 0 0; padding: 0; list-style: none; row-gap: 0; }
.home-feature-list li { display: grid; grid-template-columns: auto 1fr; gap: .9rem; padding: 1.25rem 0; border-top: 1px solid var(--rule); }
.home-feature-list svg { color: var(--accent); margin-top: 2px; }
.home-feature-list h3 { margin: 0 0 .38rem; font-size: 1.05rem; }
.home-feature-list p { max-width: 33rem; color: var(--soft); font-size: .92rem; line-height: 1.55; }
.home-roadmap { border-top: 1px solid var(--rule); }
.home-footer { display: flex; justify-content: space-between; padding-block: 1.3rem; border-top: 1px solid var(--rule); color: var(--soft); font-size: .85rem; }
@media (max-width: 700px) {
  .hero-content, .home-feature-list { grid-template-columns: 1fr; }
  .home-access { min-height: 0; }
  .home-header { min-height: 59px; }
  .home-header nav { display: none; }
}
@media (max-width: 470px) {
  .home-previews { grid-template-columns: 1fr; }
  .hero-figure figcaption { font-size: .71rem; }
}
</style>
