import type { DevHealth, DevSummary } from '../src/core/api/types'

export function makeSummary(overrides: Partial<DevSummary> = {}): DevSummary {
  return {
    phases: [{ id: 0, name: 'Foundation', total: 16, done: 12, in_progress: 1, blocked: 1, todo: 2 }],
    total: 69,
    done: 12,
    current: {
      id: 'F-013',
      title: 'Dev page',
      phase: 0,
      started_at: '2026-11-18T05:39:10Z',
      acceptance: [
        { text: 'Shows progress by phase', done: true },
        { text: 'Refreshes every 10 seconds', done: false }
      ],
      next_step: 'Build the frontend'
    },
    blocked: [
      {
        id: 'F-105',
        title: 'CSV import',
        phase: 1,
        blocked_at: '2026-11-18T04:00:00Z',
        questions: [{ id: 'Q-1', title: 'F-105 CSV import (2026-11-18)', feature_id: 'F-105', text: 'Create missing categories?' }]
      }
    ],
    questions: [{ id: 'Q-1', title: 'F-105 CSV import (2026-11-18)', feature_id: 'F-105', text: 'Create missing categories?' }],
    history: [
      { id: 'F-012', title: 'Impersonation', started_at: '2026-11-18T03:00:00Z', finished_at: '2026-11-18T04:30:00Z', duration_secs: 5400, commit: 'fa80319' }
    ],
    runs: [
      { id: 'r1', type: 'frontend-builder', started_at: '2026-11-18T05:40:00Z', secs: 372, calls: 74, outcome: 'running' },
      { id: 'r2', type: 'backend-builder', started_at: '2026-11-18T05:00:00Z', secs: 900, calls: 188, outcome: 'cut_off' },
      { id: 'r3', type: 'reviewer', started_at: '2026-11-18T04:50:00Z', secs: 185, calls: 22, outcome: 'stopped' },
      { id: 'r4', type: 'verifier', started_at: null, secs: null, calls: null, outcome: 'lost' }
    ],
    totals: [{ type: 'backend-builder', runs: 3, secs: 2000, calls: 300, cut_off: 1, lost: 0, running: 0 }],
    verify: { ok: true, at: '2026-11-18T05:36:00Z', age_secs: 240 },
    learnings: [{ title: 'frontend', items: ['Bind 0.0.0.0'] }],
    changelog: ['Added the dev page'],
    config: { subagent_hard_seconds: 900, protected: ['.env', 'scripts/kit.py'] },
    agents: [{ name: 'reviewer', description: 'Reviews the diff' }],
    skills: [{ name: 'frontend', description: 'Frontend conventions' }],
    problems: [],
    ...overrides
  }
}

export function makeHealth(overrides: Partial<DevHealth> = {}): DevHealth {
  return {
    app_env: 'dev',
    database: { ok: true, latency_ms: 1.6, error: null },
    worker_status: 'absent',
    worker_last_seen: null,
    queue_depth: null,
    adapters: [{ port: 'clock', adapter: 'SystemClock' }],
    secrets: [
      { key: 'telegram', label: 'Telegram bot token', env_var: 'TELEGRAM_BOT_TOKEN', is_set: true, state: 'malformed' },
      { key: 'jwt', label: 'JWT secret', env_var: 'JWT_SECRET', is_set: true }
    ],
    ...overrides
  }
}
