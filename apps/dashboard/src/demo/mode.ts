// The public demo (`vite build --mode demo`): a made-up household, read from recorded answers.
export const isDemo = () => import.meta.env.VITE_DEMO === '1'

export const NOT_IN_DEMO = 'Not part of the demo'
export const NOTHING_SAVED = 'This is a demo: nothing is saved.'
export const DEMO_BANNER = 'Demo: a made-up household. Nothing you do here is saved.'
