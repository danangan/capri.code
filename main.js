// Types a sample task into the terminal, then reveals sections as they scroll into view.

const LINES = [
  ['New task: ', 'dim', 'Fix the flaky date test in billing'],
  ['', 'dim', '→ Starting a sandbox VM'],
  ['', 'ok', '✓ Cloned acme/billing'],
  ['', '', '→ Running the tests'],
  ['', 'hl', '✗ test_invoice_due_date: off by one day in UTC+13'],
  ['', '', '→ Editing src/billing/dates.py'],
  ['', '', '→ Running the tests again'],
  ['', 'ok', '✓ 214 passed'],
  ['', 'ok', '✓ Pushed agent/fix-due-date'],
  ['', 'hl', '✓ Opened pull request #482'],
  ['', 'dim', '→ Deleted the sandbox VM'],
]

const output = document.getElementById('terminal-output')
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches

function addLine([prompt, style, text]) {
  const line = document.createElement('span')
  if (style) line.className = style
  line.textContent = `${prompt}${text}\n`
  output.append(line)
  return line
}

async function typeLine(entry) {
  const [prompt, style, text] = entry
  const line = addLine([prompt, style, ''])
  for (let i = 1; i <= text.length; i++) {
    line.textContent = `${prompt}${text.slice(0, i)}\n`
    await sleep(18)
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function play() {
  while (true) {
    output.textContent = ''
    for (const entry of LINES) {
      if (entry[0]) await typeLine(entry)
      else addLine(entry)
      await sleep(entry[2].startsWith('→') ? 650 : 380)
    }
    await sleep(4000)
  }
}

if (reduceMotion) {
  LINES.forEach(addLine)
} else {
  play()
}

const observer = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        entry.target.classList.add('visible')
        observer.unobserve(entry.target)
      }
    }
  },
  { threshold: 0.15 },
)
document.querySelectorAll('.card, .steps li, .section h2').forEach((element) => {
  element.classList.add('reveal')
  observer.observe(element)
})
