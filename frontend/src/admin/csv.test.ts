import { describe, expect, it } from 'vitest'
import type { Lead } from './api'
import { csvCell, leadsToCsv } from './csv'

const lead = (overrides: Partial<Lead> = {}): Lead => ({
  id: '1',
  visitor_name: 'Sam Rivera',
  visitor_contact: 'sam@example.com',
  inquiry_summary: 'Wants a cleaning',
  intent: 'quote',
  urgency: 'normal',
  notified_via_aws: false,
  created_at: '2026-12-24T12:00:00Z',
  ...overrides,
})

describe('csvCell', () => {
  it('quotes values that would break the columns', () => {
    expect(csvCell('plain')).toBe('plain')
    expect(csvCell('a,b')).toBe('"a,b"')
    expect(csvCell('say "hi"')).toBe('"say ""hi"""')
    expect(csvCell('two\nlines')).toBe('"two\nlines"')
  })

  it.each(['=HYPERLINK("http://evil.example","click")', '+1+1', '-2+3', '@SUM(A1)', '\tcmd'])(
    'defuses spreadsheet formulas typed by a stranger: %j',
    (attack) => {
      expect(csvCell(attack).replace(/^"/, '').startsWith("'")).toBe(true)
    },
  )
})

describe('leadsToCsv', () => {
  it('has a header and one row per lead', () => {
    const lines = leadsToCsv([lead(), lead({ visitor_name: 'Dana' })]).trim().split('\r\n')
    expect(lines).toHaveLength(3)
    expect(lines[0]).toBe('Date,Name,Contact,What they want,Intent,Urgency')
    expect(lines[2]).toContain('Dana')
  })

  it('includes the triage fields', () => {
    const [, row] = leadsToCsv([lead({ intent: 'booking', urgency: 'urgent' })]).trim().split('\r\n')
    expect(row?.endsWith(',booking,urgent')).toBe(true)
  })

  it("doesn't let a malicious visitor turn their name into a formula", () => {
    const csv = leadsToCsv([lead({ visitor_name: '=cmd|"/c calc"!A1', inquiry_summary: null })])
    expect(csv).not.toMatch(/(^|,)=cmd/m)
    expect(csv).toContain("'=cmd")
  })
})
