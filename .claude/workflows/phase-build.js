export const meta = {
  name: 'phase-build',
  description: 'Build one or two planned PRs: code, review, fixes and docs, each ending as a draft PR',
  whenToUse:
    'After the plan PR is merged. args: { phase: "p5", prs: [entries of the json block in docs/phases/p5-plan.md] }. ' +
    'For code that is already on a branch, add branch: "<branch>" and built: true to its entry.',
  phases: [
    { title: 'Build', detail: 'one builder per PR, in its own worktree' },
    { title: 'Review', detail: 'independent review; at most two rounds of fixes' },
    { title: 'Docs', detail: 'ADR, runbook and the draft PR' },
  ],
}

const MAX_PRS = 2
const FIX_ROUNDS = 2
const BUILDERS = { app: 'app-builder', platform: 'platform-builder' }

const strings = { type: 'array', items: { type: 'string' } }
const BUILD = {
  type: 'object',
  required: ['status', 'reason', 'summary', 'checks', 'ci', 'notChecked', 'ownerSteps'],
  properties: {
    status: { enum: ['ready', 'blocked'] },
    reason: { type: 'string', description: 'why it is blocked; empty when ready' },
    summary: { type: 'string' },
    checks: {
      type: 'array',
      items: {
        type: 'object',
        required: ['command', 'result'],
        properties: { command: { type: 'string' }, result: { enum: ['passed', 'failed', 'not run'] }, note: { type: 'string' } },
      },
    },
    ci: { enum: ['passed', 'failed', 'not finished'], description: 'CI on the last pushed commit' },
    notChecked: strings,
    ownerSteps: strings,
  },
}
const REVIEW = {
  type: 'object',
  required: ['findings', 'ci'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['severity', 'file', 'line', 'problem', 'failure'],
        properties: {
          severity: { enum: ['blocking', 'minor'] },
          file: { type: 'string' },
          line: { type: 'integer' },
          problem: { type: 'string' },
          failure: { type: 'string', description: 'this input or state, that wrong result' },
        },
      },
    },
    ci: { enum: ['passed', 'failed', 'not finished'] },
  },
}
const DOCS = {
  type: 'object',
  required: ['prUrl', 'files', 'ci'],
  properties: { prUrl: { type: 'string' }, files: strings, ci: { enum: ['passed', 'failed', 'not finished'] } },
}

const input = args && typeof args === 'object' ? args : {}
const p = (String(input.phase || '').toLowerCase().match(/\bp\d+\b/) || [])[0]
const prs = Array.isArray(input.prs) ? input.prs : []

function problemsWith(list) {
  const found = []
  if (!p) found.push('no phase, such as "p5"')
  if (!list.length) found.push('no prs: pass entries of the json block in the phase plan')
  if (list.length > MAX_PRS) found.push(`${list.length} PRs: build at most ${MAX_PRS} at once`)
  for (const pr of list) {
    if (!/^[a-z0-9][a-z0-9-]*$/.test(pr.slug || '')) found.push(`bad slug "${pr.slug}"`)
    if (!BUILDERS[pr.builder]) found.push(`${pr.slug}: builder must be "app" or "platform"`)
    if (!pr.goal) found.push(`${pr.slug}: no goal`)
    if (!Array.isArray(pr.paths) || !pr.paths.length) found.push(`${pr.slug}: no paths`)
    for (const other of list) {
      if (other !== pr && (pr.dependsOn || []).includes(other.slug)) found.push(`${pr.slug} needs ${other.slug} merged first`)
    }
  }
  if (found.length) return found
  const clean = path => path.replace(/\*+.*$/, '').replace(/\/+$/, '')
  const inside = (a, b) => a === b || a === '' || b.startsWith(`${a}/`)
  list.forEach((a, i) =>
    list.slice(i + 1).forEach(b => {
      if (a.slug === b.slug) found.push(`two PRs are called ${a.slug}`)
      const shared = a.paths.map(clean).filter(x => b.paths.map(clean).some(y => inside(x, y) || inside(y, x)))
      if (shared.length) found.push(`${a.slug} and ${b.slug} share ${shared.join(', ')}: build one, merge it, then the other`)
    }),
  )
  return found
}

const problems = problemsWith(prs)
if (problems.length) return { error: `Nothing was built: ${problems.join('; ')}.` }

const CI = 'wait for CI on your last commit (`gh run list --branch <branch>`, then `gh run watch <id> --exit-status` with a 10-minute timeout, again if needed)'

async function deliver(pr) {
  const branch = pr.branch || `phase/${p}/${pr.slug}`
  const where =
    `Branch: ${branch}. Run \`bash .claude/scripts/worktree.sh new ${branch}\` from the repository root. It prints the path of this ` +
    `PR's worktree. Work only there: start every Bash command with \`cd <path> && \`, and use absolute paths under it with the file tools.`
  const task = `The PR, from docs/phases/${p}-plan.md:\n${JSON.stringify(pr, null, 2)}`
  const builder = BUILDERS[pr.builder]
  const label = step => `${step}: ${pr.slug}`
  const stop = (status, reason, more) => ({ slug: pr.slug, branch, status, reason, ...more })

  let build = null
  if (!pr.built) {
    build = await agent(
      `Build this PR.\n\n${where}\n\n${task}

First check that every PR in dependsOn is merged (\`gh pr list --state merged --head phase/${p}/<slug>\`). If one isn't, report blocked.
When the checks pass, run \`uv run pre-commit run --all-files\` (it includes the secret scan; this repository is public), commit, ` +
        `\`git push -u origin ${branch}\`, and ${CI}. Fix what fails. Don't open the PR: the docs agent does.
Report blocked if a needed tool is missing, the plan is wrong, or a live resource would be deleted or replaced.`,
      { agentType: builder, label: label('build'), phase: 'Build', schema: BUILD },
    )
    if (!build) return stop('failed', 'the builder did not finish; its worktree is kept')
    if (build.status === 'blocked') return stop('blocked', build.reason, { build })
  }

  let review = null
  let blocking = []
  for (let round = 0; ; round++) {
    review = await agent(
      `Review branch ${branch} against origin/main${round ? `, round ${round + 1}. Check that each earlier finding is really fixed, and review what changed since` : ''}.

${where} Change nothing there.

${task}

Builder's summary (read it last): ${build ? JSON.stringify(build) : 'none, the code was written before this workflow'}
Earlier blocking findings: ${JSON.stringify(blocking)}
Also report CI for the branch's last commit.`,
      { agentType: 'reviewer', label: label(round ? `review ${round + 1}` : 'review'), phase: 'Review', schema: REVIEW },
    )
    if (!review) return stop('failed', 'the reviewer did not finish, so no PR was opened', { build })
    blocking = review.findings.filter(f => f.severity === 'blocking')
    if (review.ci === 'failed') {
      blocking.push({ severity: 'blocking', file: '.github/workflows', line: 0, problem: 'CI fails on this branch', failure: 'see `gh run view --log-failed`' })
    }
    if (!blocking.length || round === FIX_ROUNDS) break
    log(`${pr.slug}: ${blocking.length} blocking, fix round ${round + 1} of ${FIX_ROUNDS}`)
    const fix = await agent(
      `Fix the blocking review findings on this PR, and nothing else. If a finding is wrong, don't change the code: say why in the summary.

${where}\n\n${task}\n\nFindings:\n${JSON.stringify(blocking, null, 2)}

Run the checks again, commit, \`git push -u origin ${branch}\`, and ${CI}. Report the whole PR's state, not only the fixes.`,
      { agentType: builder, label: label(`fix ${round + 1}`), phase: 'Build', schema: BUILD },
    )
    if (!fix) return stop('failed', 'the builder did not finish the fixes; its worktree is kept', { build, open: blocking })
    build = fix
    if (fix.status === 'blocked') return stop('blocked', fix.reason, { build, open: blocking })
  }

  const minor = review.findings.filter(f => f.severity === 'minor')
  const docs = await agent(
    `Document this PR and open it as a draft.\n\n${where}\n\n${task}

Builder's report: ${build ? JSON.stringify(build) : "none: take the checks from CI and the branch's own PR description"}
Open blocking findings (put them first in the description, under "Not ready"): ${JSON.stringify(blocking)}
Minor findings (list them): ${JSON.stringify(minor)}

Commit the docs, \`git push -u origin ${branch}\`, then \`gh pr create --draft --base main --head ${branch} --title ... --body-file ...\`. ` +
      `If the branch already has a PR, update its description with \`gh pr edit\` instead. Then ${CI}.`,
    { agentType: 'docs', label: label('docs'), phase: 'Docs', schema: DOCS },
  )
  if (!docs) return stop('failed', 'the code is pushed and reviewed, but the docs agent did not finish', { build, open: blocking, minor })

  const green = docs.ci === 'passed'
  return stop(blocking.length || !green ? 'needs owner' : 'ready to merge', blocking.length ? 'blocking findings are still open' : green ? '' : `CI: ${docs.ci}`, {
    prUrl: docs.prUrl,
    open: blocking,
    minor,
    notChecked: build ? build.notChecked : [],
    ownerSteps: build ? build.ownerSteps : [],
  })
}

const results = await parallel(prs.map(pr => () => deliver(pr)))
return {
  phase: p,
  prs: results.map((r, i) => r || { slug: prs[i].slug, status: 'failed', reason: 'an agent stopped with an error; its worktree is kept' }),
  next: 'The owner reviews and merges each PR that is ready, then runs its owner steps.',
}
