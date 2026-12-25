import { afterEach, describe, expect, it } from 'vitest'
import { hostToken, isHost } from './host'

afterEach(() => {
  delete window.__NJORD_HOST__
})

describe('the desktop app’s own window', () => {
  it('is recognised by the token the app hands to it, and nowhere else', () => {
    expect(hostToken()).toBeNull()
    expect(isHost()).toBe(false)
    window.__NJORD_HOST__ = { token: 'abc' }
    expect(hostToken()).toBe('abc')
    expect(isHost()).toBe(true)
  })
})
