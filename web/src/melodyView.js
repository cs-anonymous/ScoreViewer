// Camera and light settings from Melody (MIT, see melody-LICENSE.txt).
export const CAMERA_ELEVATION = { min: 10, max: 90, initial: 60 }
export const CAMERA_FIELD_OF_VIEW = { min: 50, max: 150, initial: 90 }
export const SCORE_TILT = { min: -45, max: 45, initial: 5 }
export const LIGHT_BRIGHTNESS = { min: 0, max: 100, initial: 50 }
export const LIGHT_TEMPERATURE = { min: 2000, max: 10000, initial: 5000 }

export const CAMERA_PRESETS = [
  {
    label: 'Preset 1',
    view: {
      elevation: CAMERA_ELEVATION.initial,
      fieldOfView: CAMERA_FIELD_OF_VIEW.initial,
      scoreTilt: SCORE_TILT.initial,
      lightBrightness: LIGHT_BRIGHTNESS.initial,
    },
  },
  { label: 'Preset 2', view: { elevation: 45, fieldOfView: 75, scoreTilt: 20, lightBrightness: 25 } },
]

export const DEFAULT_CAMERA_VIEW = {
  ...CAMERA_PRESETS[0].view,
  backgroundLight: 'camera',
  lightTemperature: LIGHT_TEMPERATURE.initial,
}

export const CAMERA_CONTROLS = [
  { key: 'elevation', label: 'View angle', range: CAMERA_ELEVATION, unit: '°', step: 1 },
  { key: 'fieldOfView', label: 'Field of view', range: CAMERA_FIELD_OF_VIEW, unit: '°', step: 1 },
  { key: 'scoreTilt', label: 'Score tilt', range: SCORE_TILT, unit: '°', step: 1 },
  { key: 'lightBrightness', label: 'Brightness', range: LIGHT_BRIGHTNESS, unit: '%', step: 1 },
  { key: 'lightTemperature', label: 'Color temperature', range: LIGHT_TEMPERATURE, unit: ' K', step: 100 },
]

export function cameraView(settings) {
  const view = { ...DEFAULT_CAMERA_VIEW }
  for (const { key, range } of CAMERA_CONTROLS) {
    const value = settings[key]
    if (Number.isFinite(value)) view[key] = Math.min(range.max, Math.max(range.min, value))
  }
  if (settings.backgroundLight === 'overhead') view.backgroundLight = 'overhead'
  return view
}
