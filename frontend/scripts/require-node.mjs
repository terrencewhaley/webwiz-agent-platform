// Runs before the dev/build/test scripts. Plain JavaScript on purpose, so it still works on the
// old Node it is warning about. Reads the required version from package.json ("engines.node").
import { readFileSync } from 'node:fs'

const { engines } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'))
const needed = Number.parseInt(String(engines?.node ?? '').replace(/\D*(\d+).*/, '$1'), 10)
const have = Number.parseInt(process.versions.node, 10)

if (Number.isFinite(needed) && have < needed) {
  console.error(`
  This project needs Node ${needed} or newer, but this terminal is running Node ${process.versions.node}.

  Fix:   nvm use          (reads the version from .nvmrc in the repo)
  Then:  node -v          (should say v${needed}.x)

  Terminals that were already open when you upgraded keep the old Node. Opening a new one also works.
`)
  process.exit(1)
}
