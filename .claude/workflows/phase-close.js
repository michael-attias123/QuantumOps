export const meta = {
  name: 'phase-close',
  description: 'Check every Definition of Done item of a phase against evidence, then write its overview',
  whenToUse:
    'After all PRs of a phase are merged and the owner ran make verify-pN. args: { phase: "p4", log?: ".cache/verify-p4.log", notes?: "what the owner saw" }',
  phases: [
    { title: 'Evidence', detail: 'proven or unproven, item by item' },
    { title: 'Docs', detail: 'overview, roadmap status and the draft PR' },
  ],
}

const EVIDENCE = {
  type: 'object',
  required: ['items', 'problems'],
  properties: {
    items: {
      type: 'array',
      minItems: 1,
      items: {
        type: 'object',
        required: ['item', 'status', 'evidence', 'missing'],
        properties: {
          item: { type: 'string' },
          status: { enum: ['proven', 'unproven'] },
          evidence: { type: 'string', description: 'quoted log line, CI run or PR link; empty when unproven' },
          missing: { type: 'string', description: 'what is missing and the command that would prove it; empty when proven' },
        },
      },
    },
    problems: { type: 'array', items: { type: 'string' }, description: 'unmerged PRs, red CI, a log from another commit' },
  },
}
const DOCS = {
  type: 'object',
  required: ['prUrl', 'ci'],
  properties: { prUrl: { type: 'string' }, ci: { enum: ['passed', 'failed', 'not finished'] } },
}

const input = typeof args === 'string' ? { phase: args } : args || {}
const p = (String(input.phase || '').toLowerCase().match(/\bp\d+\b/) || [])[0]
if (!p) return { error: 'Which phase? Pass args such as { "phase": "p4" }.' }
const P = p.toUpperCase()
const file = input.log || `.cache/verify-${p}.log`
const notes = input.notes ? `\nThe owner's notes: ${input.notes}` : ''

phase('Evidence')
const check = await agent(
  `Check the Definition of Done of phase ${P}. Run \`git fetch origin\` and read docs/ROADMAP.md and docs/phases/${p}-plan.md (if there is one) ` +
    `as they are on origin/main. The owner's log of \`make verify-${p}\` is ${file} in the repository root. If it is missing, every item that needs the live cluster is unproven.${notes}`,
  { agentType: 'closer', label: `evidence ${P}`, schema: EVIDENCE },
)
if (!check) return { error: 'The closer did not finish. Run it again.' }

const unproven = check.items.filter(i => i.status !== 'proven' || !i.evidence.trim())
if (unproven.length || check.problems.length) {
  log(`${P} is not done: ${unproven.length} of ${check.items.length} items unproven, ${check.problems.length} other problems`)
  return { phase: p, done: false, unproven, problems: check.problems, next: 'Nothing was written. Fix these, then run /phase-close again.' }
}

phase('Docs')
const branch = `phase/${p}/close`
const docs = await agent(
  `Close phase ${P}: every Definition of Done item is proven.

Run \`bash .claude/scripts/worktree.sh new ${branch}\` from the repository root. It prints the path of a worktree. Work only there: ` +
    `start every Bash command with \`cd <path> && \` and use absolute paths under it with the file tools.

Write docs/phases/${p}-overview.md, and update docs/ROADMAP.md and docs/README.md. Use this evidence, and add no claim beyond it:
${JSON.stringify(check.items, null, 2)}${notes}

Commit, \`git push -u origin ${branch}\`, and open a draft PR with \`gh pr create --draft --title ... --body-file ...\` (or update the one it has). ` +
    'Then wait for CI with `gh pr checks --watch`.',
  { agentType: 'docs', label: `overview ${P}`, schema: DOCS },
)
if (!docs) return { error: `${P} is proven, but the docs agent did not finish. Run /phase-close again.`, items: check.items }

return {
  phase: p,
  done: true,
  prUrl: docs.prUrl,
  ci: docs.ci,
  items: check.items,
  next: `The owner merges the PR, then tags the merge: git tag -a ${p}-<name> -m "${P}: <title>" <merge commit> && git push origin ${p}-<name>`,
}
