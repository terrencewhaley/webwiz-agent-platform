import type { Lead } from './api'

/**
 * One CSV cell. Two things matter:
 *  - quoting, so commas, quotes and line breaks inside a value don't break the columns;
 *  - "formula injection": text a stranger typed into the chat ends up in this file, and a cell
 *    starting with = + - or @ is run as a formula when the file is opened in Excel or Sheets.
 *    A leading apostrophe turns it back into plain text.
 */
export function csvCell(value: string): string {
  let cell = value
  if (/^[=+\-@\t\r]/.test(cell)) cell = `'${cell}`
  if (/[",\n\r]/.test(cell)) cell = `"${cell.replaceAll('"', '""')}"`
  return cell
}

export function leadsToCsv(leads: Lead[]): string {
  const rows = [['Date', 'Name', 'Contact', 'What they want', 'Intent', 'Urgency']]
  for (const lead of leads) {
    rows.push([lead.created_at, lead.visitor_name, lead.visitor_contact, lead.inquiry_summary ?? '', lead.intent, lead.urgency])
  }
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function downloadText(filename: string, text: string, type = 'text/csv;charset=utf-8'): void {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
