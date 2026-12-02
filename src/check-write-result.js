import { readFileSync } from 'node:fs'

try {
  const result = JSON.parse(readFileSync(process.argv[2], 'utf8'))
  if (result.ok !== true || !Array.isArray(result.results) ||
      result.results.some((entry) => !['published', 'rejected', 'duplicate'].includes(entry.status))) {
    process.exitCode = 1
  }
} catch {
  process.exitCode = 1
}
