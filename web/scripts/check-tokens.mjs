// Fails when a component uses a raw colour value or a font size outside the type scale.
// The tokens live in src/app/index.css; components use their names. Run by `npm run lint`.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const RULES = [
  { name: 'raw colour value', pattern: /#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![0-9a-zA-Z-])|\boklch\(|\brgba?\(|\bhsla?\(/ },
  { name: 'arbitrary font size', pattern: /\btext-\[[0-9.]+(px|rem|em)\]/ },
  { name: 'opacity used as a disabled style', pattern: /disabled:opacity-/ },
]
// SVG artwork may carry its own fills; it is not UI chrome.
const ALLOW = [/\/public\//, /\.test\.tsx?$/, /src\/api\/generated\//]

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (/\.tsx?$/.test(name)) yield path
  }
}

const problems = []
for (const file of files(new URL('../src', import.meta.url).pathname)) {
  if (ALLOW.some((rule) => rule.test(file))) continue
  readFileSync(file, 'utf8')
    .split('\n')
    .forEach((line, index) => {
      if (line.trim().startsWith('//')) return
      for (const rule of RULES) {
        if (rule.pattern.test(line)) problems.push(`${file.replace(/.*\/web\//, 'web/')}:${index + 1}  ${rule.name}: ${line.trim()}`)
      }
    })
}
if (problems.length) {
  console.error(problems.join('\n'))
  console.error(`\n${problems.length} token problem(s). Use the tokens in src/app/index.css.`)
  process.exit(1)
}
console.log('tokens: OK')
