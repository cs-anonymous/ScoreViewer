<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  ArrowDown, ArrowRight, ArrowUpRight, AudioLines, Check, Moon, Pause, Play, Sparkles, Sun,
} from '@lucide/vue'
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
  theme: { type: String, default: 'dark' },
})
defineEmits(['enter', 'home', 'update:language', 'update:theme'])

const copy = computed(() => homeCopy[props.language])
const featureImage = feature => `/previews/${feature.image}-${props.theme}.webp`
const sample = ref(null)
const activeSample = ref(null)
const sampleMethod = ref('')
const sampleTime = ref(0)
const sampleDuration = ref(0)
const sampleProgress = computed(() => sampleDuration.value
  ? Math.min(100, sampleTime.value / sampleDuration.value * 100)
  : 0)
const themeLabel = computed(() => props.theme === 'dark'
  ? props.language === 'zh' ? '切换为浅色主题' : 'Switch to light theme'
  : props.language === 'zh' ? '切换为暗色主题' : 'Switch to dark theme')
const sampleTitles = computed(() => props.language === 'zh'
  ? ['乐谱直出版', 'INSPIRE 表现演奏']
  : ['Score rendering', 'INSPIRE performance'])

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60)
  const wholeSeconds = Math.floor(seconds % 60).toString().padStart(2, '0')
  return minutes + ':' + wholeSeconds
}

async function playSample(method) {
  if (!sample.value) return
  if (sampleMethod.value === method && activeSample.value === method && !sample.value.paused) {
    sample.value.pause()
    activeSample.value = null
    return
  }
  if (activeSample.value !== method) {
    sample.value.pause()
    activeSample.value = method
    sampleMethod.value = method
    sample.value.src = method === 'inspire' ? '/audio/op66-inspire.mp3' : '/audio/op66-score.mp3'
    sampleTime.value = 0
    sampleDuration.value = 0
    sample.value.load()
  } else if (sample.value.ended) {
    sample.value.currentTime = 0
  }
  try {
    await sample.value.play()
  } catch {
    activeSample.value = null
  }
}

function updateSample() {
  if (!sample.value) return
  sampleTime.value = Number.isFinite(sample.value.currentTime) ? sample.value.currentTime : 0
  sampleDuration.value = Number.isFinite(sample.value.duration) ? sample.value.duration : 0
}

onBeforeUnmount(() => {
  sample.value?.pause()
})
</script>

<template>
  <div class="home-page" :lang="copy.lang">
    <header v-if="!user" class="site-header home-header">
      <BrandLink :label="copy.home" @click.exact.prevent="$emit('home')" />
      <nav :aria-label="copy.navigation">
        <a href="#features">{{ copy.features }}</a>
        <a href="#performance">{{ copy.listen }}</a>
      </nav>
      <div class="home-header-actions">
        <HomeLanguage :language="language" @change="$emit('update:language', $event)" />
        <button class="home-theme" type="button" :aria-label="themeLabel" :title="themeLabel"
          :aria-pressed="theme === 'dark'" @click="$emit('update:theme', theme === 'dark' ? 'light' : 'dark')">
          <Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" />
        </button>
        <a class="home-entry" href="#access">{{ copy.signIn }} <ArrowRight :size="16" /></a>
      </div>
    </header>

    <main>
      <section class="home-hero" aria-labelledby="home-title">
        <div class="hero-intro">
          <p class="hero-eyebrow"><span class="live-mark"></span>{{ copy.eyebrow }}</p>
          <h1 id="home-title">{{ copy.headline[0] }} <em>{{ copy.headline[1] }}</em></h1>
          <p class="hero-description">{{ copy.description }}</p>
          <p class="hero-expansion" lang="en">{{ copy.expansion }}</p>
          <div class="hero-actions">
            <a v-if="user" class="primary hero-primary" href="/reader" @click.prevent="$emit('enter')">
              {{ copy.openWorkspace }} <ArrowRight :size="17" />
            </a>
            <a v-else class="primary hero-primary" href="#access">
              {{ copy.getStarted }} <ArrowRight :size="17" />
            </a>
            <a href="#performance" class="home-more"><Play :size="15" /> {{ copy.hear }}</a>
          </div>
          <div class="hero-proof" aria-label="Integrated score workspace">
            <span><Check :size="14" /> {{ copy.proof[0] }}</span>
            <span><Check :size="14" /> {{ copy.proof[1] }}</span>
            <span><Check :size="14" /> {{ copy.proof[2] }}</span>
          </div>
        </div>
        <figure class="hero-figure">
          <div class="hero-artwork" aria-label="A three-dimensional piano keyboard with musical notation">
            <div class="hero-aura"></div>
            <img class="keybed-art" src="/previews/artwork/piano-keys.webp" width="1400" height="924" fetchpriority="high" alt="" />
            <svg class="hero-staff-art" viewBox="0 0 530 138" fill="none" aria-hidden="true">
              <path class="staff-rule" d="M6 25.5H522M6 40.5H522M6 55.5H522M6 70.5H522M6 85.5H522" />
              <path class="staff-bar" d="M9 25v61M517 25v61" />
              <path class="staff-note" d="M57 51v33m34-47v40m38-10V43m42 4v40m36-41V30m42 17v41m40-56v40m39-12v35m42-41V31m41 17v42m41-13V43" />
              <path class="staff-beam" d="M51 50l45-12m0 0l42-12m0 0l46 13m0 0l41-14m0 0l43 14" />
              <g class="staff-head"><ellipse cx="56" cy="50" rx="6.1" ry="4.1" transform="rotate(-18 56 50)"/><ellipse cx="90" cy="36" rx="6.1" ry="4.1" transform="rotate(-18 90 36)"/><ellipse cx="128" cy="62" rx="6.1" ry="4.1" transform="rotate(-18 128 62)"/><ellipse cx="171" cy="46" rx="6.1" ry="4.1" transform="rotate(-18 171 46)"/><ellipse cx="207" cy="47" rx="6.1" ry="4.1" transform="rotate(-18 207 47)"/><ellipse cx="249" cy="31" rx="6.1" ry="4.1" transform="rotate(-18 249 31)"/><ellipse cx="291" cy="47" rx="6.1" ry="4.1" transform="rotate(-18 291 47)"/><ellipse cx="332" cy="55" rx="6.1" ry="4.1" transform="rotate(-18 332 55)"/><ellipse cx="373" cy="43" rx="6.1" ry="4.1" transform="rotate(-18 373 43)"/><ellipse cx="415" cy="48" rx="6.1" ry="4.1" transform="rotate(-18 415 48)"/><ellipse cx="455" cy="66" rx="6.1" ry="4.1" transform="rotate(-18 455 66)"/></g>
              <path class="score-beam" d="M8 0H8V122" transform="translate(148 8)" />
            </svg>
            <span class="art-label art-label-top"><AudioLines :size="15" /> {{ copy.artTop }}</span>
            <span class="art-label art-label-bottom">{{ copy.artBottom }}</span>
            <span class="art-spark art-spark-one"></span><span class="art-spark art-spark-two"></span>
          </div>
          <figcaption><span>{{ copy.heroCaption }}</span><span class="hero-opus">{{ copy.opus }}</span></figcaption>
        </figure>
      </section>

      <section id="performance" class="performance-section" aria-labelledby="performance-title">
        <div class="performance-intro">
          <div class="section-kicker"><AudioLines :size="15" /> {{ copy.performanceEyebrow }}</div>
          <h2 id="performance-title">{{ copy.performanceTitle[0] }} <em>{{ copy.performanceTitle[1] }}</em></h2>
          <p>{{ copy.performanceDescription }}</p>
        </div>
        <div class="listening-card">
          <div class="listening-card-top"><span class="mini-score-icon">♩</span><span>{{ copy.workTitle }}</span><small>{{ copy.workKey }}</small></div>
          <div class="audio-switcher" role="group" :aria-label="copy.audioChoice">
            <button type="button" class="audio-option" :class="{ selected: sampleMethod === 'score' }"
              :aria-pressed="sampleMethod === 'score'" @click="playSample('score')">
              <span class="audio-option-play"><Pause v-if="sampleMethod === 'score' && sample && !sample.paused" :size="16" /><Play v-else :size="16" /></span>
              <span><strong>{{ sampleTitles[0] }}</strong><small>{{ copy.scoreDetail }}</small></span>
            </button>
            <button type="button" class="audio-option inspire-option" :class="{ selected: sampleMethod === 'inspire' }"
              :aria-pressed="sampleMethod === 'inspire'" @click="playSample('inspire')">
              <span class="audio-option-play"><Pause v-if="sampleMethod === 'inspire' && sample && !sample.paused" :size="16" /><Play v-else :size="16" /></span>
              <span><strong>{{ sampleTitles[1] }}</strong><small>{{ copy.inspireDetail }}</small></span>
              <Sparkles :size="16" class="inspire-sparkle" />
            </button>
          </div>
          <div class="sample-progress" role="presentation"><span :style="{ width: sampleProgress + '%' }"></span></div>
          <div class="sample-time"><span>{{ formatTime(sampleTime) }}</span><span>{{ formatTime(sampleDuration) || copy.listenPrompt }}</span></div>
          <audio ref="sample" preload="none" @timeupdate="updateSample" @loadedmetadata="updateSample"
            @ended="activeSample = null"></audio>
        </div>
        <a class="research-demo-link" href="https://demo.inspire0.com" target="_blank" rel="noopener">
          <span class="demo-link-mark"><ArrowUpRight :size="19" /></span>
          <span><strong>{{ copy.researchDemo }}</strong><small>{{ copy.researchDemoDetail }}</small></span>
          <ArrowRight :size="17" class="demo-link-arrow" />
        </a>
      </section>

      <section id="features" class="home-section features-section" aria-labelledby="features-title">
        <div class="section-heading-row">
          <div>
            <div class="section-kicker"><Sparkles :size="15" /> {{ copy.featureEyebrow }}</div>
            <h2 id="features-title">{{ copy.featuresTitle[0] }} <em>{{ copy.featuresTitle[1] }}</em></h2>
          </div>
          <p class="feature-intro-copy">{{ copy.featuresDescription }}</p>
        </div>
        <ul class="home-previews">
          <li v-for="(feature, index) in homeFeatures" :key="feature.image" class="feature-card">
            <figure class="feature-preview">
              <a :href="featureImage(feature)" target="_blank" rel="noopener"
                class="feature-image" :aria-label="copy.enlarge + ' · ' + feature[language][0]">
                <img :src="featureImage(feature)" width="1440" height="860" loading="lazy" decoding="async" alt="" />
                <span class="feature-index">0{{ index + 1 }}</span>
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

      <section v-if="!user" id="access" class="home-access" aria-labelledby="access-title">
        <div class="access-note"><span class="access-mark"><Sparkles :size="21" /></span><div>
          <div class="section-kicker">{{ copy.accessEyebrow }}</div>
          <h2 id="access-title">{{ copy.access }}</h2>
          <p>{{ copy.accessDescription }}</p>
        </div></div>
        <div class="access-form-wrap">
          <p v-if="checking" class="access-status" role="status">{{ copy.checking }}</p>
          <template v-else>
            <p v-if="sessionProblem" class="access-status" role="alert">{{ copy.sessionError }}</p>
            <SignInForm :change-session="changeSession" :copy="copy" />
          </template>
        </div>
      </section>
    </main>

    <footer class="home-footer">
      <span class="footer-brand">INSPIRE <i>·</i> {{ copy.footerTitle }}</span>
      <div><a href="https://github.com/cs-anonymous/ScoreViewer/tree/scoreviewer-app">GitHub <ArrowRight :size="15" /></a>
        <a href="https://demo.inspire0.com" target="_blank" rel="noopener">{{ copy.researchDemo }} <ArrowUpRight :size="15" /></a></div>
    </footer>
  </div>
</template>

<style scoped>
.home-page {
  --home-max: 1440px;
  --home-gutter: clamp(1.1rem, 6.25vw, 6.5rem);
  --home-content: min(calc(100% - 2 * var(--home-gutter)), var(--home-max));
  min-height: 100dvh;
  overflow: hidden;
  color: var(--text);
  background: var(--bg);
  font-family: "Instrument Sans", Inter, system-ui, sans-serif;
}
:root[data-theme="dark"] .home-page {
  background:
    radial-gradient(ellipse at 78% 5%, rgb(111 78 201 / .17), transparent 37rem),
    radial-gradient(ellipse at 18% 42%, rgb(29 139 157 / .11), transparent 33rem),
    var(--bg);
}
.home-header, .home-hero, .performance-section, .home-section, .home-access, .home-footer {
  width: var(--home-content);
  margin-inline: auto;
}
.home-header {
  display: flex;
  align-items: center;
  gap: clamp(.8rem, 3.5vw, 3.1rem);
  min-height: clamp(61px, 7vw, 76px);
  border-bottom: 1px solid var(--line);
}
.home-header :deep(.brand) { color: var(--text); font-size: 1.05rem; }
.home-header :deep(.brand-icon) { width: 36px; height: 36px; }
.home-header nav { display: flex; gap: clamp(.9rem, 3vw, 2.1rem); color: var(--muted); font-size: .86rem; }
.home-header nav a, .home-header-actions > *, .home-footer a { transition: color .2s ease, border-color .2s ease, background-color .2s ease; }
.home-header nav a:hover, .home-footer a:hover { color: var(--text); }
.home-header-actions { display: flex; align-items: center; gap: clamp(.55rem, 1.5vw, 1.2rem); margin-inline-start: auto; }
.home-header-actions :deep(.home-language), .home-theme {
  display: grid; place-items: center; min-height: 35px; min-width: 35px; padding: .24rem .62rem;
  color: var(--muted); background: transparent; border: 1px solid var(--line); border-radius: 7px;
  font-size: .8rem; font-weight: 570;
}
.home-theme { padding: .3rem; }
.home-theme:hover, .home-header-actions :deep(.home-language:hover) { color: var(--text); border-color: var(--muted); }
.home-entry, .home-more, .home-footer a { display: inline-flex; align-items: center; gap: .52rem; font-size: .86rem; font-weight: 570; }
.home-entry { color: var(--text); white-space: nowrap; }
.home-entry svg, .home-more svg { transition: transform .2s ease; }
.home-entry:hover svg { transform: translateX(3px); }
.hero-intro h1, .home-section h2, .performance-intro h2, .access-note h2 {
  font-family: "Instrument Serif", "Baskervville", Georgia, "Songti SC", "Noto Serif CJK SC", SimSun, serif;
  font-weight: 400; letter-spacing: -.044em;
}
.home-hero {
  display: grid; grid-template-columns: minmax(0, .9fr) minmax(0, 1.1fr); align-items: center;
  gap: clamp(2.1rem, 5vw, 5.4rem); min-height: min(730px, calc(100svh - 75px));
  padding-block: clamp(3.7rem, 7vw, 7rem) clamp(4.4rem, 8.5vw, 8.3rem);
}
.hero-intro { position: relative; z-index: 1; padding-bottom: .4rem; }
.hero-eyebrow, .section-kicker { display: flex; align-items: center; gap: .52rem; color: var(--brand); font-size: .76rem; font-weight: 680; letter-spacing: .085em; text-transform: uppercase; }
.hero-eyebrow { margin-bottom: clamp(1.4rem, 3.6vw, 3rem); }
.live-mark { width: 8px; height: 8px; border-radius: 50%; background: var(--brand); box-shadow: 0 0 0 4px color-mix(in srgb, var(--brand) 16%, transparent); animation: mark-pulse 3s ease-in-out infinite; }
.hero-intro h1 { max-width: 8.4em; font-size: clamp(3.4rem, 6.2vw, 6.1rem); line-height: 1.03; }
.hero-intro h1 em { display: block; color: var(--brand); font-style: italic; text-wrap: nowrap; }
.home-page:lang(zh) .hero-intro h1 { max-width: 7em; font-size: clamp(3.6rem, 6.5vw, 6.3rem); }
.home-page:lang(zh) .hero-intro h1 em { font-style: normal; }
.hero-description { max-width: 29rem; margin-top: clamp(1.3rem, 2.5vw, 2rem); color: var(--muted); font-size: clamp(.98rem, 1.3vw, 1.08rem); line-height: 1.85; text-wrap: pretty; }
.hero-expansion { max-width: 28rem; margin-top: .8rem; color: color-mix(in srgb, var(--muted) 78%, transparent); font-size: .72rem; letter-spacing: .035em; line-height: 1.55; }
.hero-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 1.15rem 1.45rem; margin-top: clamp(1.5rem, 3vw, 2.3rem); }
.hero-primary { min-height: 49px; padding-inline: 1.15rem; border-radius: 9px; background: var(--accent); box-shadow: 0 8px 28px color-mix(in srgb, var(--accent) 24%, transparent); }
.hero-primary svg { transition: transform .2s ease; }
.hero-primary:hover svg { transform: translateX(3px); }
.home-more { color: var(--muted); }
.home-more:hover { color: var(--text); }
.home-more:hover svg { transform: scale(1.12); }
.hero-proof { display: flex; flex-wrap: wrap; gap: .62rem 1.15rem; margin-top: clamp(1.8rem, 4vw, 3.1rem); color: var(--muted); font-size: .74rem; }
.hero-proof span { display: inline-flex; align-items: center; gap: .3rem; }
.hero-proof svg { color: #62d5a1; }
figure { margin: 0; }
.hero-figure { min-width: 0; margin-inline: -2.7% -7.5%; }
.hero-artwork { position: relative; aspect-ratio: 1.28; isolation: isolate; }
.hero-aura { position: absolute; z-index: -2; inset: 6% -7% -6% 1%; border-radius: 50%; background: radial-gradient(ellipse, color-mix(in srgb, var(--accent) 21%, transparent), color-mix(in srgb, #4c6ce6 12%, transparent) 38%, transparent 72%); filter: blur(36px); }
.keybed-art { position: absolute; z-index: -1; inset: 2% -2% 2% -3%; display: block; width: 106%; height: 96%; object-fit: contain; filter: drop-shadow(0 30px 50px color-mix(in srgb, #04030c 40%, transparent)); animation: keyboard-float 9s ease-in-out infinite; }
.hero-staff-art { position: absolute; right: -4%; top: 16%; width: min(86%, 550px); overflow: visible; transform: rotate(-8deg) skewX(-8deg); filter: drop-shadow(0 0 18px color-mix(in srgb, var(--brand) 32%, transparent)); animation: staff-drift 9s ease-in-out infinite; }
.staff-rule, .staff-bar { stroke: color-mix(in srgb, var(--brand) 55%, white); stroke-width: 1; opacity: .46; }
.staff-bar { stroke-width: 1.6; opacity: .66; }
.staff-note, .staff-beam { stroke: #e4dcff; stroke-width: 1.35; stroke-linecap: round; }
.staff-beam { stroke-width: 5; stroke-linejoin: round; }
.staff-head ellipse { fill: #f7f2ff; stroke: color-mix(in srgb, var(--brand) 78%, white); stroke-width: 1.3; animation: notes-glow 2.7s ease-in-out infinite alternate; }
.staff-head ellipse:nth-child(3n) { animation-delay: .7s; }
.score-beam { stroke: color-mix(in srgb, var(--brand) 60%, transparent); stroke-width: 1.3; stroke-dasharray: 4 8; opacity: .8; }
.art-label { position: absolute; display: flex; align-items: center; gap: .48rem; padding: .58rem .76rem; border: 1px solid color-mix(in srgb, white 14%, transparent); border-radius: 8px; color: #f5f1ff; background: color-mix(in srgb, #161522 82%, transparent); box-shadow: 0 12px 34px #03030b44; backdrop-filter: blur(15px); font-size: .72rem; font-weight: 540; letter-spacing: .035em; }
.art-label-top { right: 0; top: 1%; animation: label-drift 7s ease-in-out infinite; }
.art-label-bottom { left: 2%; bottom: 3%; color: #c9c3d9; font-size: .68rem; }
.art-spark { position: absolute; z-index: 1; width: 9px; height: 9px; border-radius: 50%; background: #eee7ff; box-shadow: 0 0 12px 4px #b99aff99; animation: notes-glow 1.7s infinite alternate; }
.art-spark-one { right: 31%; top: 30%; }.art-spark-two { left: 40%; bottom: 23%; animation-delay: .8s; }
.hero-figure figcaption { display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: 0 .5rem; color: var(--muted); font-size: .71rem; letter-spacing: .025em; }
.hero-opus { color: color-mix(in srgb, var(--muted) 76%, transparent); }
.performance-section { display: grid; grid-template-columns: minmax(0, .8fr) minmax(19rem, .86fr) minmax(13rem, .58fr); align-items: center; gap: clamp(1.4rem, 4vw, 4rem); padding-block: clamp(3rem, 6vw, 5.4rem); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.performance-intro .section-kicker, .home-section .section-kicker { margin-bottom: .75rem; }
.performance-intro h2, .home-section h2, .access-note h2 { font-size: clamp(2.1rem, 4.2vw, 4rem); line-height: 1.09; }
.performance-intro h2 em, .home-section h2 em { color: var(--brand); font-style: italic; }
.home-page:lang(zh) .performance-intro h2 em, .home-page:lang(zh) .home-section h2 em { font-style: normal; }
.performance-intro > p, .feature-intro-copy, .access-note > div > p { margin-top: .75rem; color: var(--muted); font-size: .9rem; line-height: 1.8; }
.listening-card { min-width: 0; padding: .9rem; border: 1px solid var(--line); border-radius: 14px; background: linear-gradient(145deg, var(--surface), var(--paper)); box-shadow: var(--shadow); }
.listening-card-top { display: flex; align-items: center; gap: .65rem; min-width: 0; padding: .08rem .2rem .85rem; border-bottom: 1px solid var(--line); font-size: .81rem; font-weight: 610; }
.listening-card-top > span:nth-child(2) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.listening-card-top > small { margin-inline-start: auto; color: var(--muted); font-size: .7rem; white-space: nowrap; }
.mini-score-icon { color: var(--brand); font-family: Georgia, serif; font-size: 1.2rem; }
.audio-switcher { display: grid; gap: .38rem; padding-top: .55rem; }
.audio-option { display: flex; align-items: center; gap: .72rem; min-width: 0; width: 100%; padding: .65rem .58rem; text-align: left; color: var(--text); background: transparent; border: 1px solid transparent; border-radius: 9px; transition: background .2s ease, border-color .2s ease; }
.audio-option:hover { background: var(--surface); }
.audio-option.selected { border-color: color-mix(in srgb, var(--brand) 50%, var(--line)); background: var(--pale); }
.audio-option > span:nth-child(2) { display: grid; gap: .2rem; min-width: 0; }
.audio-option strong { overflow: hidden; font-size: .79rem; font-weight: 620; text-overflow: ellipsis; white-space: nowrap; }
.audio-option small { overflow: hidden; color: var(--muted); font-size: .68rem; text-overflow: ellipsis; white-space: nowrap; }
.audio-option-play { display: grid; place-items: center; flex: 0 0 31px; height: 31px; border-radius: 50%; color: var(--text); background: var(--surface-2); }
.inspire-option.selected .audio-option-play { color: white; background: var(--accent); }
.inspire-sparkle { flex: 0 0 auto; margin-inline-start: auto; color: var(--brand); }
.sample-progress { overflow: hidden; height: 3px; margin: .5rem .2rem .38rem; border-radius: 4px; background: var(--line); }
.sample-progress span { display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, var(--accent), var(--brand)); transition: width .14s linear; }
.sample-time { display: flex; justify-content: space-between; padding-inline: .2rem; color: var(--muted); font-size: .66rem; font-variant-numeric: tabular-nums; }
.listening-card audio { display: none; }
.research-demo-link { display: flex; align-items: center; gap: .75rem; min-width: 0; padding: .9rem .4rem; color: var(--text); transition: color .2s ease; }
.demo-link-mark { display: grid; place-items: center; flex: 0 0 38px; height: 38px; border: 1px solid var(--line); border-radius: 9px; color: var(--brand); background: var(--surface); }
.research-demo-link > span:nth-child(2) { display: grid; gap: .27rem; min-width: 0; }
.research-demo-link strong { font-size: .82rem; font-weight: 620; }
.research-demo-link small { color: var(--muted); font-size: .68rem; line-height: 1.5; }
.research-demo-link:hover { color: var(--brand); }
.research-demo-link:hover .demo-link-mark { border-color: var(--brand); }
.demo-link-arrow { flex: 0 0 auto; margin-inline-start: auto; color: var(--muted); }
.home-section { padding-block: clamp(4rem, 8.5vw, 8rem); }
.section-heading-row { display: flex; justify-content: space-between; align-items: end; gap: 2rem; margin-bottom: clamp(1.7rem, 4vw, 3rem); }
.section-heading-row > div { min-width: 0; }
.home-section h2 { max-width: 14em; }
.feature-intro-copy { max-width: 24rem; margin: 0 0 .3rem; }
.home-previews { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: clamp(1.1rem, 2.2vw, 1.8rem); margin: 0; padding: 0; list-style: none; }
.feature-card { min-width: 0; }
.feature-preview { height: 100%; overflow: hidden; border: 1px solid var(--line); border-radius: 12px; background: var(--paper); transition: transform .25s ease, border-color .25s ease, box-shadow .25s ease; }
.feature-preview:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand) 56%, var(--line)); box-shadow: 0 18px 44px color-mix(in srgb, #000 24%, transparent); }
.feature-image { position: relative; display: block; overflow: hidden; border-bottom: 1px solid var(--line); background: var(--surface); }
.feature-image::after { position: absolute; inset: 50% 0 0; background: linear-gradient(0deg, #0b0c1288, transparent); content: ""; opacity: 0; transition: opacity .2s ease; pointer-events: none; }
.feature-image img { display: block; width: 100%; height: auto; aspect-ratio: 1440 / 860; object-fit: cover; transition: transform .5s cubic-bezier(.2,.8,.2,1); }
.feature-preview:hover .feature-image img { transform: scale(1.025); }
.feature-index { position: absolute; z-index: 1; left: .7rem; bottom: .62rem; color: white; font-size: .65rem; font-variant-numeric: tabular-nums; opacity: .8; }
.feature-enlarge { position: absolute; z-index: 1; top: .55rem; right: .55rem; display: grid; place-items: center; width: 30px; height: 30px; border: 1px solid color-mix(in srgb, white 25%, transparent); border-radius: 7px; color: white; background: #13141cc9; opacity: 0; backdrop-filter: blur(8px); transform: translateY(3px); transition: opacity .2s ease, transform .2s ease; }
.feature-image:hover .feature-enlarge, .feature-image:focus-visible .feature-enlarge { opacity: 1; transform: translateY(0); }
.feature-preview figcaption { padding: .9rem clamp(.85rem, 2vw, 1.3rem) 1rem; }
.feature-preview h3 { margin: 0 0 .34rem; color: var(--text); font-size: .97rem; font-weight: 620; }
.feature-preview p { color: var(--muted); font-size: .8rem; line-height: 1.65; }
.home-access { display: grid; grid-template-columns: minmax(0, 1fr) minmax(16rem, 22rem); align-items: center; gap: clamp(1.5rem, 5vw, 5rem); padding-block: clamp(2.5rem, 5vw, 4.2rem); border-top: 1px solid var(--line); }
.access-note { display: flex; gap: 1.05rem; align-items: flex-start; }
.access-note h2 { font-size: clamp(1.9rem, 3.7vw, 3.15rem); }
.access-note > div > .section-kicker { margin-bottom: .5rem; }
.access-note > div > p { margin-top: .55rem; }
.access-mark { display: grid; place-items: center; flex: 0 0 43px; height: 43px; border: 1px solid color-mix(in srgb, var(--brand) 30%, var(--line)); border-radius: 12px; color: var(--brand); background: var(--pale); }
.access-form-wrap { min-width: 0; }
.access-form-wrap :deep(.sign-in-form) { gap: .72rem; padding: 1rem 1.05rem; border: 1px solid var(--line); border-radius: 12px; background: var(--paper); box-shadow: var(--shadow); }
.access-form-wrap :deep(.sign-in-form label) { color: var(--text); font-size: .8rem; }
.access-form-wrap :deep(.sign-in-form input) { border-color: var(--line); border-radius: 7px; color: var(--text); background: var(--surface); }
.access-form-wrap :deep(.sign-in-form .primary) { background: var(--accent); }
.access-form-wrap :deep(.sign-in-form .text-button) { color: var(--brand); }
.access-status { padding: .65rem 0; color: var(--muted); font-size: .88rem; }
.home-footer { display: flex; justify-content: space-between; gap: 1rem; padding-block: 1.15rem 1.4rem; border-top: 1px solid var(--line); color: var(--muted); font-size: .8rem; }
.home-footer > div { display: flex; gap: 1.1rem; }
.home-footer a { font-size: .78rem; }
.footer-brand { letter-spacing: .025em; }
.footer-brand i { margin-inline: .22rem; color: var(--brand); font-style: normal; }
@keyframes keyboard-float { 0%, 100% { transform: translateY(0) rotate(-.15deg); } 50% { transform: translateY(-9px) rotate(.2deg); } }
@keyframes staff-drift { 0%, 100% { transform: rotate(-8deg) skewX(-8deg) translateY(0); } 50% { transform: rotate(-6deg) skewX(-8deg) translateY(-7px); } }
@keyframes label-drift { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-5px); } }
@keyframes notes-glow { from { opacity: .58; filter: brightness(.94); } to { opacity: 1; filter: brightness(1.45); } }
@keyframes mark-pulse { 50% { box-shadow: 0 0 0 7px color-mix(in srgb, var(--brand) 2%, transparent); } }
@media (max-width: 900px) {
  .home-hero { min-height: auto; grid-template-columns: minmax(0, .92fr) minmax(0, 1fr); gap: 1.5rem; padding-block: 4rem 5rem; }
  .hero-intro h1 { font-size: clamp(3.1rem, 7vw, 4.7rem); }
  .home-page:lang(zh) .hero-intro h1 { font-size: clamp(3.1rem, 7.5vw, 4.8rem); }
  .hero-figure { margin-inline: -8% -10%; }
  .performance-section { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .research-demo-link { grid-column: 2; grid-row: 2; }
  .section-heading-row { align-items: flex-start; flex-direction: column; gap: .8rem; }
  .feature-intro-copy { max-width: 34rem; }
}
@media (max-width: 640px) {
  .home-header { min-height: 61px; gap: .7rem; }
  .home-header :deep(.brand) { gap: .36rem; font-size: .92rem; }
  .home-header :deep(.brand-icon) { width: 31px; height: 31px; }
  .home-header nav { display: none; }
  .home-header-actions { gap: .45rem; }
  .home-header-actions :deep(.home-language) { min-height: 32px; padding-inline: .45rem; }
  .home-entry { font-size: .79rem; }
  .home-hero { grid-template-columns: 1fr; gap: .8rem; padding-block: 3.2rem 2.2rem; }
  .hero-eyebrow { margin-bottom: 1rem; }
  .hero-intro h1, .home-page:lang(zh) .hero-intro h1 { max-width: 100%; font-size: clamp(3.15rem, 12vw, 4.5rem); }
  .home-page:lang(en) .hero-intro h1 em { white-space: normal; }
  .hero-description { margin-top: 1rem; font-size: .92rem; }
  .hero-expansion { max-width: 25rem; font-size: .67rem; }
  .hero-actions { margin-top: 1.25rem; }
  .hero-proof { gap: .55rem 1rem; margin-top: 1.3rem; font-size: .68rem; }
  .hero-figure { margin: -1.8rem -8% 0 -10%; }
  .hero-artwork { aspect-ratio: 1.15; }
  .hero-staff-art { top: 15%; width: 92%; right: -4%; }
  .art-label-top { right: 5%; top: 0; }
  .art-label-bottom { left: 8%; bottom: 1%; }
  .hero-figure figcaption { padding-inline: 6%; font-size: .65rem; }
  .performance-section { grid-template-columns: 1fr; gap: .8rem; padding-block: 2.7rem; }
  .performance-intro h2, .home-section h2 { font-size: clamp(2.35rem, 10vw, 3.4rem); }
  .listening-card { width: 100%; }
  .research-demo-link { grid-column: auto; grid-row: auto; padding-inline: .1rem; }
  .home-section { padding-block: 3.3rem; }
  .section-heading-row { gap: .45rem; margin-bottom: 1.4rem; }
  .home-previews { grid-template-columns: 1fr; gap: 1rem; }
  .feature-image img { aspect-ratio: 1.62; }
  .feature-enlarge { opacity: 1; transform: none; }
  .home-access { grid-template-columns: 1fr; gap: 1.3rem; padding-block: 2.4rem; }
  .access-note { gap: .75rem; }
  .access-mark { flex-basis: 38px; height: 38px; }
  .home-footer { flex-wrap: wrap; padding-block: .9rem 1.1rem; }
  .home-footer > div { width: 100%; justify-content: space-between; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; scroll-behavior: auto !important; transition-duration: .01ms !important; }
}
</style>
