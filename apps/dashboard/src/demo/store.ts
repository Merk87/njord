import { demoFileName, demoKey } from './key'

// One recorded answer: what the server said, status included, so expected failures replay too.
export interface DemoAnswer {
  status: number
  body: unknown
}

// The recorded answer to a GET, or null when the demo never recorded that request.
export async function demoAnswer(path: string): Promise<DemoAnswer | null> {
  const key = demoKey('GET', path)
  const response = await fetch(`${import.meta.env.BASE_URL}demo-data/${await demoFileName(key)}`)
  if (!response.ok) {
    console.info('[njord demo] not recorded:', key)
    return null
  }
  return (await response.json()) as DemoAnswer
}
