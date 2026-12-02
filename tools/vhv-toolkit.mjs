import createVerovio from 'verovio/wasm-hum'
import { VerovioToolkit } from 'verovio/esm'

self.scoreViewerToolkit = createVerovio().then(module => new VerovioToolkit(module))
