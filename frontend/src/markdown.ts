/** Lightweight Markdown → safe HTML for chat answers (no external deps). */

/** `1. ` / `1) ` / `1、` / `1、无空格` */
const ORDERED_ITEM = /^(\d+)(?:[.)]\s+|、\s*)(.+)$/
const UNORDERED_ITEM = /^[-*+]\s+(.+)$/

function escapeHtml(text: string) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function inlineFormat(text: string) {
  let out = escapeHtml(text)
  out = out.replace(/\s*\[(\d+)\]/g, '')
  out = out.replace(/`([^`]+)`/g, '<code>$1</code>')
  out = out.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/__(.+?)__/g, '<strong>$1</strong>')
  out = out.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>')
  return out
}

function nextNonEmpty(lines: string[], from: number) {
  for (let j = from; j < lines.length; j += 1) {
    const text = lines[j].trim()
    if (text) return { index: j, text }
  }
  return null
}

/** Collect loose/tight list items; blank lines between items stay in one <ol>/<ul>. */
function takeListItems(
  lines: string[],
  start: number,
  kind: 'ordered' | 'unordered',
): { items: string[]; next: number; startNum: number } {
  const items: string[] = []
  let i = start
  let startNum = 1

  while (i < lines.length) {
    const trimmed = lines[i].trim()
    if (!trimmed) {
      const peek = nextNonEmpty(lines, i + 1)
      if (!peek) break
      const stillList =
        kind === 'ordered' ? ORDERED_ITEM.test(peek.text) : UNORDERED_ITEM.test(peek.text)
      if (!stillList) break
      i = peek.index
      continue
    }

    if (kind === 'ordered') {
      const match = ORDERED_ITEM.exec(trimmed)
      if (!match) break
      if (items.length === 0) startNum = Number(match[1]) || 1
      items.push(match[2])
    } else {
      const match = UNORDERED_ITEM.exec(trimmed)
      if (!match) break
      items.push(match[1])
    }
    i += 1

    while (i < lines.length) {
      const cont = lines[i].trim()
      if (!cont) break
      if (ORDERED_ITEM.test(cont) || UNORDERED_ITEM.test(cont)) break
      if (/^#{1,3}\s/.test(cont) || cont.startsWith('```') || cont.startsWith('>')) break
      if (cont.includes('|') && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(cont)) break
      items[items.length - 1] = `${items[items.length - 1]} ${cont}`
      i += 1
    }
  }

  return { items, next: i, startNum }
}

function joinSoftLines(lines: string[]) {
  return lines
    .map((line) => line.trim())
    .filter(Boolean)
    .reduce((acc, line, index) => {
      if (index === 0) return line
      const prev = acc.slice(-1)
      const next = line[0] || ''
      const needSpace = /[A-Za-z0-9.,;:!?)]$/.test(prev) && /^[A-Za-z0-9(“"]/.test(next)
      return acc + (needSpace ? ' ' : '') + line
    }, '')
}

function flushParagraph(lines: string[], html: string[]) {
  const text = joinSoftLines(lines).trim()
  if (!text) return
  html.push(`<p>${inlineFormat(text)}</p>`)
  lines.length = 0
}

function joinProseSentences(parts: string[]) {
  return parts.reduce((acc, part, index) => {
    if (index === 0) return part
    const prev = acc.slice(-1)
    const needSpace = /[.!?]$/.test(prev) && /^[A-Za-z0-9]/.test(part)
    return acc + (needSpace ? ' ' : '') + part
  }, '')
}

/** Merge blank-line-separated single short sentences into prose paragraphs. */
export function coalesceMechanicalBreaks(source: string) {
  const raw = (source || '').replace(/\r\n/g, '\n').trim()
  if (!raw) return ''

  const blocks = raw.split(/\n{2,}/)
  const out: string[] = []
  let proseBuf: string[] = []

  const flushProse = () => {
    if (!proseBuf.length) return
    out.push(joinProseSentences(proseBuf))
    proseBuf = []
  }

  const isStructured = (block: string) => {
    const t = block.trim()
    if (!t) return true
    if (t.startsWith('```')) return true
    if (/^#{1,3}\s/.test(t)) return true
    if (/^([-*+]\s|\d+(?:[.)]\s+|、\s*))/m.test(t)) return true
    if (t.includes('|') && /\n\s*\|?\s*:?-+:?\s*\|/.test(`\n${t}`)) return true
    if (t.startsWith('>')) return true
    return false
  }

  const isShortSentenceBlock = (block: string) => {
    const t = block.trim()
    if (!t || t.includes('\n')) return false
    if (isStructured(t)) return false
    if (t.length > 120) return false
    return /[。！？.!?]$/.test(t)
  }

  for (const block of blocks) {
    const t = block.trim()
    if (!t) continue
    if (isShortSentenceBlock(t)) {
      proseBuf.push(t)
      continue
    }
    flushProse()
    out.push(t)
  }
  flushProse()
  return out.join('\n\n')
}

export function renderMarkdown(source: string) {
  const raw = coalesceMechanicalBreaks(source)
  if (!raw) return ''

  const lines = raw.split('\n')
  const html: string[] = []
  const paragraph: string[] = []
  let i = 0

  while (i < lines.length) {
    const trimmed = lines[i].trim()

    if (trimmed.startsWith('```')) {
      flushParagraph(paragraph, html)
      const lang = escapeHtml(trimmed.slice(3).trim())
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      html.push(
        `<pre class="md-code"${lang ? ` data-lang="${lang}"` : ''}><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`,
      )
      i += 1
      continue
    }

    if (!trimmed) {
      flushParagraph(paragraph, html)
      i += 1
      continue
    }

    const heading = /^(#{1,3})\s+(.+)$/.exec(trimmed)
    if (heading) {
      flushParagraph(paragraph, html)
      const level = heading[1].length
      html.push(`<h${level}>${inlineFormat(heading[2])}</h${level}>`)
      i += 1
      continue
    }

    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(lines[i + 1])
    ) {
      flushParagraph(paragraph, html)
      const parseRow = (row: string) =>
        row
          .replace(/^\|/, '')
          .replace(/\|$/, '')
          .split('|')
          .map((cell) => cell.trim())
      const header = parseRow(trimmed)
      i += 2
      const body: string[][] = []
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        body.push(parseRow(lines[i].trim()))
        i += 1
      }
      const thead = `<thead><tr>${header.map((c) => `<th>${inlineFormat(c)}</th>`).join('')}</tr></thead>`
      const tbody = `<tbody>${body
        .map((row) => `<tr>${row.map((c) => `<td>${inlineFormat(c)}</td>`).join('')}</tr>`)
        .join('')}</tbody>`
      html.push(`<table class="md-table">${thead}${tbody}</table>`)
      continue
    }

    if (UNORDERED_ITEM.test(trimmed)) {
      flushParagraph(paragraph, html)
      const { items, next } = takeListItems(lines, i, 'unordered')
      html.push(`<ul>${items.map((item) => `<li>${inlineFormat(item)}</li>`).join('')}</ul>`)
      i = next
      continue
    }

    if (ORDERED_ITEM.test(trimmed)) {
      flushParagraph(paragraph, html)
      const { items, next, startNum } = takeListItems(lines, i, 'ordered')
      const startAttr = startNum > 1 ? ` start="${startNum}"` : ''
      html.push(
        `<ol${startAttr}>${items.map((item) => `<li>${inlineFormat(item)}</li>`).join('')}</ol>`,
      )
      i = next
      continue
    }

    if (trimmed.startsWith('>')) {
      flushParagraph(paragraph, html)
      const quote: string[] = []
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quote.push(lines[i].trim().replace(/^>\s?/, ''))
        i += 1
      }
      html.push(`<blockquote>${inlineFormat(quote.join(' '))}</blockquote>`)
      continue
    }

    paragraph.push(trimmed)
    i += 1
  }

  flushParagraph(paragraph, html)
  return html.join('')
}
