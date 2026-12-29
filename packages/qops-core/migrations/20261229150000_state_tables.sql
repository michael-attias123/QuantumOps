-- migrate:up
SET LOCAL ROLE qops_owner;

-- One execution of an experiment. The unique key makes a repeated start event a no-op.
CREATE TABLE qops.runs (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  experiment    text NOT NULL,
  generation    bigint NOT NULL CHECK (generation >= 1),
  run_revision  integer NOT NULL DEFAULT 1 CHECK (run_revision >= 1),
  kind          text NOT NULL CHECK (kind IN ('sampling', 'variational', 'qec-memory')),
  spec          jsonb NOT NULL,
  git_sha       text NOT NULL,
  image_digests jsonb NOT NULL DEFAULT '{}',
  status        text NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING', 'ACTIVE', 'SUCCEEDED', 'FAILED', 'CANCELLED', 'BUDGET_EXCEEDED')),
  best_value    double precision,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (experiment, generation, run_revision)
);

-- One quantum round trip of a run. States: ARCHITECTURE §8. The *_ref columns are artifact paths.
CREATE TABLE qops.iterations (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id       uuid NOT NULL REFERENCES qops.runs (id) ON DELETE CASCADE,
  n            integer NOT NULL CHECK (n >= 0),
  status       text NOT NULL DEFAULT 'PREPARING'
    CHECK (status IN ('PREPARING', 'SUBMITTED', 'QUEUED', 'RUNNING', 'READY', 'DISPATCHED', 'POSTPROCESSING',
                      'GPU_SUBMITTED', 'GPU_READY', 'DONE', 'FAILED', 'CANCELLED')),
  state_ref    text,
  circuits_ref text,
  results_ref  text,
  prep_meta    jsonb NOT NULL DEFAULT '{}',
  metrics      jsonb NOT NULL DEFAULT '{}',
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, n)
);

CREATE TABLE qops.remote_jobs (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  iteration_id    bigint NOT NULL REFERENCES qops.iterations (id) ON DELETE CASCADE,
  kind            text NOT NULL CHECK (kind IN ('qpu', 'gpu')),
  provider        text NOT NULL,
  backend         text NOT NULL,
  provider_job_id text NOT NULL,
  status          text NOT NULL DEFAULT 'QUEUED'
    CHECK (status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED')),
  queue_info      jsonb NOT NULL DEFAULT '{}',
  next_poll_at    timestamptz NOT NULL DEFAULT now(),
  attempts        integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  qpu_seconds     numeric(12, 3) CHECK (qpu_seconds >= 0),
  error           text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_job_id)
);
CREATE INDEX remote_jobs_iteration ON qops.remote_jobs (iteration_id);
CREATE INDEX remote_jobs_due ON qops.remote_jobs (next_poll_at) WHERE status IN ('QUEUED', 'RUNNING');

-- Events, written in the same transaction as the state change they announce.
CREATE TABLE qops.outbox (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_type    text NOT NULL,
  payload       jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  dispatched_at timestamptz,
  attempts      integer NOT NULL DEFAULT 0 CHECK (attempts >= 0)
);
CREATE INDEX outbox_pending ON qops.outbox (created_at) WHERE dispatched_at IS NULL;

-- Usage totals for the cost guard. `month` is the first day of the month, `week` its Monday.
CREATE TABLE qops.qpu_usage (
  provider    text NOT NULL,
  month       date NOT NULL CHECK (extract(day FROM month) = 1),
  qpu_seconds numeric(12, 3) NOT NULL DEFAULT 0 CHECK (qpu_seconds >= 0),
  usd         numeric(12, 4) NOT NULL DEFAULT 0 CHECK (usd >= 0),
  PRIMARY KEY (provider, month)
);

CREATE TABLE qops.gpu_usage (
  provider  text NOT NULL,
  week      date NOT NULL CHECK (extract(isodow FROM week) = 1),
  gpu_hours numeric(8, 3) NOT NULL DEFAULT 0 CHECK (gpu_hours >= 0),
  PRIMARY KEY (provider, week)
);

CREATE TABLE qops.backend_cache (
  provider        text NOT NULL,
  backend         text NOT NULL,
  day             date NOT NULL,
  target_ref      text NOT NULL,
  calibration_ref text,
  PRIMARY KEY (provider, backend, day)
);

-- migrate:down
SET LOCAL ROLE qops_owner;
DROP TABLE qops.backend_cache, qops.gpu_usage, qops.qpu_usage, qops.outbox, qops.remote_jobs, qops.iterations, qops.runs;
