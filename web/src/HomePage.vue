<script setup>
import { computed } from 'vue'
import { ArrowDown, ArrowRight, ArrowUpRight, Music2 } from '@lucide/vue'
import BrandLink from './BrandLink.vue'
import HomeLanguage from './HomeLanguage.vue'
import SignInForm from './SignInForm.vue'
import { homeCopy, homeFeatures } from './homeCopy.js'

const props = defineProps({
  user: Object,
  changeSession: { type: Function, required: true },
  checking: Boolean,
  sessionProblem: String,
  language: { type: String, required: true },
})
defineEmits(['enter', 'home', 'update:language'])

const copy = computed(() => homeCopy[props.language])
</script>

<template>
  <div class="home-page" :lang="copy.lang">
    <header v-if="!user" class="site-header home-header">
      <BrandLink :label="copy.home" @click.exact.prevent="$emit('home')" />
      <nav :aria-label="copy.navigation">
        <a href="#features">{{ copy.features }}</a>
      </nav>
      <div class="home-header-actions">
        <HomeLanguage :language="language" @change="$emit('update:language', $event)" />
        <a class="home-entry" href="#access">{{ copy.signIn }} <ArrowRight :size="16" /></a>
      </div>
    </header>

    <main>
      <section class="home-hero" aria-labelledby="home-title">
        <div class="hero-intro">
          <h1 id="home-title">{{ copy.headline[0] }} <em>{{ copy.headline[1] }}</em></h1>
          <p class="hero-expansion" lang="en">INtegrated Score-to-Performance InterpRetation for Expressive Piano Rendering</p>
          <p class="hero-description">{{ copy.description }}</p>
          <div class="hero-actions">
            <a v-if="user" class="primary" href="/reader" @click.prevent="$emit('enter')">{{ copy.openWorkspace }} <ArrowRight :size="16" /></a>
            <a v-else class="primary" href="#access">{{ copy.getStarted }} <ArrowRight :size="16" /></a>
            <a href="#features" class="home-more"><ArrowDown :size="16" /> {{ copy.explore }}</a>
          </div>
        </div>
        <figure class="hero-figure">
          <img src="/previews/melody-hero.webp" width="1440" height="860" fetchpriority="high" :alt="copy.heroAlt" />
          <figcaption><span><Music2 :size="15" /> Melody 3D</span><span>{{ copy.piece }}</span></figcaption>
        </figure>
      </section>

      <section v-if="!user" id="access" class="home-section home-access" aria-labelledby="access-title">
        <div>
          <h2 id="access-title">{{ copy.access }}</h2>
          <p>{{ copy.accessDescription }}</p>
        </div>
        <div>
          <p v-if="checking" class="access-status" role="status">{{ copy.checking }}</p>
          <template v-else>
            <p v-if="sessionProblem" class="access-status" role="alert">{{ copy.sessionError }}</p>
            <SignInForm :change-session="changeSession" :copy="copy" />
          </template>
        </div>
      </section>

      <section id="features" class="home-section" aria-labelledby="features-title">
        <h2 id="features-title">{{ copy.features }}</h2>
        <ul class="home-previews">
          <li v-for="feature in homeFeatures" :key="feature.image">
            <figure class="feature-preview">
              <a :href="'/previews/' + feature.image + '.webp'" target="_blank" rel="noopener"
                class="feature-image" :aria-label="copy.enlarge + ' · ' + feature[language][0]">
                <img :src="'/previews/' + feature.image + '.webp'" width="1440" height="860" loading="lazy" decoding="async" alt="" />
                <span class="feature-enlarge" aria-hidden="true"><ArrowUpRight :size="16" /></span>
              </a>
              <figcaption>
                <h3>{{ feature[language][0] }}</h3>
                <p>{{ feature[language][1] }}</p>
              </figcaption>
            </figure>
          </li>
        </ul>
      </section>
    </main>

    <footer class="home-footer">
      <span>INSPIRE</span>
      <a href="https://github.com/cs-anonymous/ScoreViewer/tree/scoreviewer-app">GitHub <ArrowRight :size="15" /></a>
    </footer>
  </div>
</template>

<style scoped>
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
.home-header { display: flex; align-items: center; gap: clamp(.55rem, 4vw, 3rem); min-height: 48px; border-bottom: 1px solid var(--rule); }
.home-header nav { display: flex; gap: clamp(.75rem, 3vw, 2rem); color: var(--soft); font-size: .88rem; }
.home-header-actions { display: flex; align-items: center; gap: clamp(.6rem, 2vw, 1.25rem); margin-inline-start: auto; }
.home-entry, .home-more, .home-footer a { display: inline-flex; align-items: center; gap: .55rem; font-weight: 650; font-size: .88rem; }
.home-entry { white-space: nowrap; }
.home-entry:hover, .home-more:hover, .home-header nav a:hover, .home-footer a:hover { color: var(--accent); text-decoration: underline; text-underline-offset: .22em; }
.home-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.18fr);
  align-items: center;
  gap: clamp(1.5rem, 5vw, 4.5rem);
  padding-block: clamp(2.2rem, 7vw, 6.75rem);
}
.hero-intro h1, .home-section h2 { font-family: "Instrument Serif", "Baskervville", Georgia, "Songti SC", "Noto Serif CJK SC", SimSun, serif; font-weight: 400; letter-spacing: -.035em; }
.hero-intro h1 { color: var(--ink); font-size: clamp(2.2rem, 4.2vw, 4rem); line-height: 1.12; }
.hero-intro h1 em { display: block; color: var(--accent); }
.home-page:lang(zh) h1 em { font-style: normal; }
.hero-expansion { max-width: 27rem; margin-top: 1.45rem; color: var(--soft); font-size: clamp(.82rem, 1.25vw, .96rem); line-height: 1.55; }
.hero-description { max-width: 25rem; margin-top: 1rem; color: var(--soft); font-size: clamp(.95rem, 1.55vw, 1.1rem); line-height: 1.55; }
.hero-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .65rem 1.15rem; margin-top: 1.35rem; }
.hero-actions .primary { background: var(--accent); }
.home-more { color: var(--accent); }
.home-access { display: grid; grid-template-columns: minmax(0, 1fr) minmax(15rem, 23rem); align-items: center; gap: 1rem 2rem; border-block: 1px solid var(--rule); }
.home-access p { color: var(--soft); line-height: 1.5; }
.home-access :deep(.sign-in-form) { gap: .72rem; padding: 1.2rem; background: #fffdfa; border: 1px solid var(--rule); border-radius: 12px; }
.home-access :deep(.sign-in-form label) { color: var(--ink); }
.home-access :deep(.sign-in-form input) { border-color: var(--rule); border-radius: 7px; background: var(--paper); }
.home-access :deep(.sign-in-form .primary) { background: var(--accent); }
.home-access :deep(.sign-in-form .text-button) { color: var(--accent); }
.access-status { padding: .65rem 0; color: var(--soft); font-size: .9rem; }
figure { margin: 0; }
.hero-figure { overflow: hidden; border-radius: 16px; color: #f8f4ec; background: #241f24; }
.hero-figure img { display: block; width: 100%; height: auto; aspect-ratio: 1.5; object-fit: cover; }
.hero-figure figcaption { display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: .78rem clamp(.8rem, 2vw, 1.3rem); color: #eee7e4; font-size: .8rem; }
.hero-figure figcaption span:first-child { display: inline-flex; align-items: center; gap: .5rem; font-weight: 650; }
.home-section { padding-block: clamp(2.5rem, 6vw, 5.4rem); }
.home-section h2 { margin-bottom: clamp(1.1rem, 3vw, 2rem); font-size: clamp(2.25rem, 4.7vw, 4.9rem); line-height: 1; }
.home-section.home-access { padding-block: clamp(1.65rem, 4vw, 3rem); }
.home-section.home-access h2 { margin-bottom: .65rem; }
.home-previews { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: clamp(1rem, 3vw, 2.6rem); margin: 0; padding: 0; list-style: none; }
.feature-preview { height: 100%; border: 1px solid var(--rule); border-radius: 12px; background: #fffdfa; }
.feature-image { position: relative; display: block; border-bottom: 1px solid var(--rule); border-radius: 11px 11px 0 0; overflow: hidden; background: #eeeae4; }
.feature-image img { display: block; width: 100%; height: auto; aspect-ratio: 1440 / 860; }
.feature-enlarge { position: absolute; top: .5rem; right: .5rem; display: grid; place-items: center; padding: .35rem; border: 1px solid var(--rule); border-radius: 6px; color: var(--accent); background: #fffdfa; }
.feature-image:hover .feature-enlarge { color: #fff; background: var(--accent); }
.feature-preview figcaption { padding: .9rem clamp(.75rem, 2vw, 1.25rem) 1.05rem; }
.feature-preview h3 { margin: 0 0 .35rem; font-size: 1.05rem; }
.feature-preview p { color: var(--soft); font-size: .9rem; line-height: 1.5; }
.home-footer { display: flex; justify-content: space-between; padding-block: 1.3rem; border-top: 1px solid var(--rule); color: var(--soft); font-size: .85rem; }
@media (max-width: 700px) {
  .home-hero, .home-access { grid-template-columns: 1fr; }
  .hero-figure img { aspect-ratio: 1.6; }
  .home-header nav { display: none; }
}
@media (max-width: 550px) {
  .home-previews { grid-template-columns: 1fr; }
  .hero-figure figcaption { font-size: .71rem; }
}
</style>
