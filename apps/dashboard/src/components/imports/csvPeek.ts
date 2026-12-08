// A look at the first rows of a CSV, as they are in the file, for the "file as it is" table. This is
// display only: what Njord actually reads comes from the server's preview. Cells are plain text.

function splitLine(line: string, delimiter: string): string[] {
  const cells: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cell += '"'
        i++
      } else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === delimiter) {
      cells.push(cell.trim())
      cell = ''
    } else cell += ch
  }
  cells.push(cell.trim())
  return cells
}

// The `count` rows after the header, as cells; [] when the header cannot be found in the text.
export function peekRows(text: string, header: string[], count = 5): string[][] {
  const lines = text.replace(/^﻿/, '').split(/\r\n|\n|\r/)
  const want = header.map((h) => h.trim())
  for (const delimiter of [',', ';', '\t']) {
    const at = lines.findIndex((l) => {
      const cells = splitLine(l, delimiter)
      return cells.length === want.length && cells.every((c, i) => c === want[i])
    })
    if (at < 0) continue
    return lines
      .slice(at + 1)
      .filter((l) => l.trim() !== '')
      .slice(0, count)
      .map((l) => splitLine(l, delimiter))
  }
  return []
}

// A file's text without ever failing: older browsers and test environments lack Blob.text().
export function readText(file: File): Promise<string> {
  if (typeof file.text === 'function') return file.text()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(file)
  })
}
