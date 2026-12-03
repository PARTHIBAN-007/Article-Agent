import React from 'react'

const SAFE_URL_RE = /^(https?:\/\/|\/|#)/i

function sanitizeUrl(rawUrl) {
  const trimmed = (rawUrl || '').trim()
  return SAFE_URL_RE.test(trimmed) ? trimmed : null
}

function renderInline(text, keyPrefix = 'in') {
  if (!text) return null
  const nodes = []
  const tokenRe = /(`[^`]+`|\[[^\]]+\]\([^)]+\)|\*\*\*[^*]+\*\*\*|\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|_[^_\n]+_)/g
  let lastIndex = 0
  let match
  let idx = 0

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index))
    }

    const token = match[0]
    const key = `${keyPrefix}-${idx++}`

    if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(<code key={key}>{token.slice(1, -1)}</code>)
    } else if (token.startsWith('[')) {
      const linkMatch = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token)
      if (linkMatch) {
        const [, label, rawUrl] = linkMatch
        const safeUrl = sanitizeUrl(rawUrl)
        if (safeUrl) {
          nodes.push(
            <a key={key} href={safeUrl} target="_blank" rel="noreferrer">
              {renderInline(label, `${key}-l`)}
            </a>
          )
        } else {
          nodes.push(label)
        }
      } else {
        nodes.push(token)
      }
    } else if (token.startsWith('***') && token.endsWith('***')) {
      nodes.push(
        <strong key={key}>
          <em>{renderInline(token.slice(3, -3), `${key}-bi`)}</em>
        </strong>
      )
    } else if ((token.startsWith('**') && token.endsWith('**')) || (token.startsWith('__') && token.endsWith('__'))) {
      nodes.push(<strong key={key}>{renderInline(token.slice(2, -2), `${key}-b`)}</strong>)
    } else if ((token.startsWith('*') && token.endsWith('*')) || (token.startsWith('_') && token.endsWith('_'))) {
      nodes.push(<em key={key}>{renderInline(token.slice(1, -1), `${key}-i`)}</em>)
    } else {
      nodes.push(token)
    }

    lastIndex = match.index + token.length
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex))
  }

  return nodes
}

function splitTableRow(line) {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1)
  return trimmed.split('|').map((cell) => cell.trim())
}

function isTableSeparator(line) {
  const cells = splitTableRow(line)
  return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell))
}

function isBlockStart(line, nextLine = '') {
  return (
    /^```/.test(line) ||
    /^#{1,6}\s+/.test(line) ||
    /^\s*([-*_])(?:\s*\1){2,}\s*$/.test(line) ||
    /^\s*>\s?/.test(line) ||
    /^\s*[-*+]\s+/.test(line) ||
    /^\s*\d+\.\s+/.test(line) ||
    (line.includes('|') && isTableSeparator(nextLine))
  )
}

export function Markdown({ content }) {
  if (!content) return null
  const lines = content.replace(/\r\n/g, '\n').split('\n')
  const blocks = []
  let i = 0
  let blockKey = 0

  while (i < lines.length) {
    const line = lines[i]

    if (!line.trim()) {
      i += 1
      continue
    }

    const fenceMatch = /^```([^\s`]*)\s*$/.exec(line.trim())
    if (fenceMatch) {
      const lang = fenceMatch[1]
      const codeLines = []
      i += 1
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        codeLines.push(lines[i])
        i += 1
      }
      if (i < lines.length && /^```\s*$/.test(lines[i].trim())) {
        i += 1
      }
      blocks.push(
        <pre key={`b-${blockKey++}`} className="md-pre">
          <code className={lang ? `language-${lang}` : undefined}>{codeLines.join('\n')}</code>
        </pre>
      )
      continue
    }

    const headingMatch = /^(#{1,6})\s+(.+)$/.exec(line)
    if (headingMatch) {
      const level = headingMatch[1].length
      const Tag = `h${Math.min(level, 6)}`
      blocks.push(<Tag key={`b-${blockKey++}`}>{renderInline(headingMatch[2], `h-${blockKey}`)}</Tag>)
      i += 1
      continue
    }

    if (/^\s*([-*_])(?:\s*\1){2,}\s*$/.test(line)) {
      blocks.push(<hr key={`b-${blockKey++}`} />)
      i += 1
      continue
    }

    if (/^\s*>\s?/.test(line)) {
      const quoteLines = []
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ''))
        i += 1
      }
      blocks.push(
        <blockquote key={`b-${blockKey++}`}>
          <Markdown content={quoteLines.join('\n')} />
        </blockquote>
      )
      continue
    }

    if (line.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(line)
      i += 2
      const rows = []
      while (i < lines.length && lines[i].trim() && lines[i].includes('|') && !isBlockStart(lines[i], lines[i + 1] || '')) {
        rows.push(splitTableRow(lines[i]))
        i += 1
      }
      const tableKey = `b-${blockKey++}`
      blocks.push(
        <div key={tableKey} className="md-table-wrap">
          <table>
            <thead>
              <tr>
                {headers.map((cell, cIdx) => (
                  <th key={cIdx}>{renderInline(cell, `${tableKey}-th-${cIdx}`)}</th>
                ))}
              </tr>
            </thead>
            {rows.length > 0 && (
              <tbody>
                {rows.map((row, rIdx) => (
                  <tr key={rIdx}>
                    {headers.map((_, cIdx) => (
                      <td key={cIdx}>{renderInline(row[cIdx] || '', `${tableKey}-td-${rIdx}-${cIdx}`)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      )
      continue
    }

    const ulMatch = /^(\s*)[-*+]\s+(.+)$/.exec(line)
    const olMatch = /^(\s*)\d+\.\s+(.+)$/.exec(line)
    if (ulMatch || olMatch) {
      const ordered = Boolean(olMatch)
      const ListTag = ordered ? 'ol' : 'ul'
      const itemPattern = ordered ? /^(\s*)\d+\.\s+(.+)$/ : /^(\s*)[-*+]\s+(.+)$/
      const items = []

      while (i < lines.length) {
        const currentMatch = itemPattern.exec(lines[i])
        if (!currentMatch) break
        const itemLines = [currentMatch[2]]
        i += 1
        while (
          i < lines.length &&
          lines[i].trim() &&
          !/^\s*[-*+]\s+/.test(lines[i]) &&
          !/^\s*\d+\.\s+/.test(lines[i]) &&
          !isBlockStart(lines[i], lines[i + 1] || '') &&
          /^\s{2,}/.test(lines[i])
        ) {
          itemLines.push(lines[i].trim())
          i += 1
        }
        items.push(itemLines.join(' '))
      }

      blocks.push(
        <ListTag key={`b-${blockKey++}`}>
          {items.map((itemText, itemIdx) => (
            <li key={itemIdx}>{renderInline(itemText, `li-${blockKey}-${itemIdx}`)}</li>
          ))}
        </ListTag>
      )
      continue
    }

    const paraLines = []
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i], lines[i + 1] || '')) {
      paraLines.push(lines[i])
      i += 1
    }
    blocks.push(
      <p key={`b-${blockKey++}`}>
        {paraLines.map((pLine, pIdx) => (
          <React.Fragment key={pIdx}>
            {pIdx > 0 && <br />}
            {renderInline(pLine, `p-${blockKey}-${pIdx}`)}
          </React.Fragment>
        ))}
      </p>
    )
  }

  return <div className="markdown">{blocks}</div>
}
