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
