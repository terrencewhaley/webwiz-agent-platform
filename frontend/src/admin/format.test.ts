import { describe, expect, it } from 'vitest'
import { formatInt, formatUsd, monthLabel, parseLines, timeAgo } from './format'

describe('format', () => {
  it('formats numbers and money', () => {
    expect(formatInt(12345)).toBe('12,345')
    expect(formatUsd(0)).toBe('$0.00')
    expect(formatUsd(0.0023)).toBe('$0.0023') // tiny amounts keep their precision
    expect(formatUsd(36.5)).toBe('$36.50')
  })

  it('says how long ago something happened', () => {
    const now = new Date('2026-12-24T12:00:00Z')
    expect(timeAgo('2026-12-24T11:59:30Z', now)).toBe('just now')
    expect(timeAgo('2026-12-24T11:55:00Z', now)).toBe('5 minutes ago')
    expect(timeAgo('2026-12-24T11:00:00Z', now)).toBe('1 hour ago')
    expect(timeAgo('2026-12-22T12:00:00Z', now)).toBe('2 days ago')
    expect(timeAgo('2026-10-24T12:00:00Z', now)).toBe('2 months ago')
  })

  it('names months in UTC, matching how the server groups them', () => {
    expect(monthLabel('2026-12')).toBe('December 2026')
    expect(monthLabel('2027-01')).toBe('January 2027')
    expect(monthLabel('garbage')).toBe('garbage')
  })

  it('turns a textarea into a clean list', () => {
    expect(parseLines(' https://a.com \n\nhttps://b.com\nhttps://a.com\n')).toEqual(['https://a.com', 'https://b.com'])
    expect(parseLines('')).toEqual([])
  })
})
