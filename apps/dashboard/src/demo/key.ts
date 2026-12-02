// Query pairs in one order: by name, then by value.
export const byNameThenValue = ([a, x]: [string, string], [b, y]: [string, string]) => (a < b ? -1 : a > b ? 1 : x < y ? -1 : x > y ? 1 : 0)

// How a request is found among the recorded answers: the method, the path and the query decoded
// and sorted, so the order and the encoding a page happens to use do not matter.
export function demoKey(method: string, path: string): string {
  const at = path.indexOf('?')
  const pathname = at < 0 ? path : path.slice(0, at)
  const pairs = at < 0 ? [] : [...new URLSearchParams(path.slice(at + 1))]
  pairs.sort(byNameThenValue)
  return JSON.stringify([method.toUpperCase(), pathname, pairs])
}

// The answer's file: the first 32 hex characters of the key's SHA-256.
export async function demoFileName(key: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(key))
  const hex = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 32)}.json`
}
