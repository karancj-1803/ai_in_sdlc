// Parse one source file; it only parses, the code is never run.
// Usage: node syntax_check.mjs <jsx|tsx|ts|js|css|scss|less> <file>
//   jsx, tsx, ts, js  -> the oxc parser that ships inside rolldown
//   css, scss, less   -> postcss (with postcss-scss / postcss-less for those two)
// Exit 0 when the file parses. Exit 1 and print the first error on one line when it does not.
import { readFileSync } from 'node:fs'

const [lang, file] = process.argv.slice(2)
const source = readFileSync(file, 'utf8')

function lineOf(position) {
  return typeof position === 'number' ? source.slice(0, position).split('\n').length : undefined
}

async function parse() {
  if (lang === 'css' || lang === 'scss' || lang === 'less') {
    const { default: postcss } = await import('postcss')
    const parser = lang === 'scss' ? (await import('postcss-scss')).default
      : lang === 'less' ? (await import('postcss-less')).default
      : postcss
    parser.parse(source, { from: file })
    return
  }
  const { parseAst } = await import('rolldown/parseAst')
  parseAst(source, { lang })
}

try {
  await parse()
} catch (error) {
  let detail
  let line
  if (error && error.name === 'CssSyntaxError') {
    detail = error.reason
    line = error.line
  } else {
    // oxc: the message is "Parse failed with N error(s):" followed by the parser's own text.
    const lines = String(error.message || error).split('\n').map((text) => text.trim()).filter(Boolean)
    detail = lines.find((text, index) => index > 0 && !/^\d+:/.test(text)) || lines[0] || 'syntax error'
    line = lineOf(error.pos)
  }
  console.log(`${detail}${line ? ` (line ${line})` : ''}`.slice(0, 200))
  process.exit(1)
}
