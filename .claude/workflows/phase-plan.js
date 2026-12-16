export const meta = {
  name: 'phase-plan',
  description: 'Plan one roadmap phase as small PRs, and open a draft PR with the plan',
  whenToUse: 'Before building a phase. args: { phase: "p5", notes?: "decisions or limits from the owner" }',
  phases: [
    { title: 'Research', detail: 'repo facts, and provider limits from official docs' },
    { title: 'Plan', detail: 'small PRs, checks, owner steps' },
  ],
}

const PLAN = {
  type: 'object',
  required: ['status', 'reason', 'prUrl', 'prs', 'ownerSteps', 'decisions', 'risks'],
  properties: {
    status: { enum: ['ready', 'blocked'] },
    reason: { type: 'string', description: 'why it is blocked; empty when ready' },
    prUrl: { type: 'string' },
    prs: {
      type: 'array',
      items: {
        type: 'object',
        required: ['slug', 'title', 'builder', 'goal', 'paths', 'checks', 'dependsOn'],
        properties: {
          slug: { type: 'string', pattern: '^[a-z0-9][a-z0-9-]*$' },
          title: { type: 'string' },
          builder: { enum: ['app', 'platform'] },
          goal: { type: 'string' },
          paths: { type: 'array', items: { type: 'string' } },
          checks: { type: 'array', items: { type: 'string' } },
          dependsOn: { type: 'array', items: { type: 'string' } },
        },
      },
    },
    ownerSteps: { type: 'array', items: { type: 'string' } },
    decisions: { type: 'array', items: { type: 'string' }, description: 'each with your recommendation' },
    risks: { type: 'array', items: { type: 'string' } },
  },
}

const input = typeof args === 'string' ? { phase: args } : args || {}
const name = String(input.phase || '').toLowerCase().match(/\bp\d+\b/)
if (!name) return { error: 'Which phase? Pass args such as { "phase": "p5" }.' }
const p = name[0]
const P = p.toUpperCase()
const notes = input.notes ? `\n\nFrom the owner:\n${input.notes}` : ''

phase('Research')
const facts = await agent(
  `Collect the facts for planning phase ${P} of docs/ROADMAP.md. Run \`git fetch origin\` first and read the files as ` +
    `they are on origin/main and on any newer open branch.${notes}`,
  { agentType: 'researcher', label: `facts ${P}` },
)
if (!facts) return { error: 'The researcher did not finish, so nothing was planned. Run it again.' }

phase('Plan')
const plan = await agent(
  `Write the plan for phase ${P}.

1. Run \`bash .claude/scripts/worktree.sh new phase/${p}/plan\` from the repository root. It prints the path of a worktree. ` +
    `Work only there: start every Bash command with \`cd <path> && \` and use absolute paths under it with the file tools.
2. Write docs/phases/${p}-plan.md. If the facts show that the phase's section in docs/ROADMAP.md is out of date, correct it too.
3. Commit, run \`git push -u origin phase/${p}/plan\`, and open a draft PR with \`gh pr create --draft --title ... --body-file ...\`. ` +
    `The PR description lists the PRs, the decisions for the owner and the risks. If the branch already has a PR, update that one.${notes}

The researcher's facts:
${facts}`,
  { agentType: 'planner', label: `plan ${P}`, schema: PLAN },
)
if (!plan) return { error: 'The planner did not finish. Run it again: the worktree keeps what it wrote.' }

const slugs = plan.prs.map(pr => pr.slug)
const problems = [
  ...slugs.filter((s, i) => slugs.indexOf(s) !== i).map(s => `two PRs are called ${s}`),
  ...plan.prs.flatMap(pr => pr.dependsOn.filter(d => !slugs.includes(d)).map(d => `${pr.slug} depends on ${d}, which isn't in the plan`)),
]
if (plan.status === 'ready' && !plan.prUrl) problems.push('the plan has no PR')
problems.forEach(problem => log(`Plan problem: ${problem}`))

return { phase: p, ...plan, problems, next: 'The owner reviews the plan PR. Merging it approves the plan.' }
