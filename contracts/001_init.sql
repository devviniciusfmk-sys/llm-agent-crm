-- Contract v1.1, 2026-12-29. PostgreSQL 16+ with pgvector.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email         text NOT NULL,
  name          text NOT NULL,
  password_hash text NOT NULL,
  role          text NOT NULL CHECK (role IN ('manager', 'seller')),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE sessions (
  token_hash bytea PRIMARY KEY,                 -- sha256 of the cookie, never the cookie
  user_id    bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at timestamptz NOT NULL
);

CREATE TABLE contacts (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  phone        text UNIQUE CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),  -- Meta sends it without "+"
  wa_user_id   text UNIQUE,                     -- Meta may omit the phone when the person uses a username
  name         text NOT NULL DEFAULT '',
  opted_out_at timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (phone IS NOT NULL OR wa_user_id IS NOT NULL)
);

CREATE TABLE conversations (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  contact_id      bigint NOT NULL UNIQUE REFERENCES contacts,
  mode            text NOT NULL DEFAULT 'agent' CHECK (mode IN ('agent', 'human')),
  assignee_id     bigint REFERENCES users,
  last_inbound_at timestamptz,
  UNIQUE (id, contact_id)
);

CREATE TABLE messages (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id     bigint NOT NULL REFERENCES conversations,
  provider_message_id text UNIQUE,              -- Meta resends: same id must not create a second row
  direction           text NOT NULL CHECK (direction IN ('in', 'out')),
  author              text NOT NULL CHECK (author IN ('customer', 'agent', 'user')),
  user_id             bigint REFERENCES users,
  body                text NOT NULL,
  status              text NOT NULL CHECK (status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed')),
  sources             jsonb NOT NULL DEFAULT '[]',  -- [{chunk_id, document_title, quote}]
  created_at          timestamptz NOT NULL DEFAULT now(),
  CHECK ((direction = 'in') = (author = 'customer')),
  CHECK ((author = 'user') = (user_id IS NOT NULL)),
  UNIQUE (id, conversation_id, direction)       -- target of proposals.evidence
);
CREATE INDEX messages_conversation_idx ON messages (conversation_id, id);

CREATE TABLE stages (
  id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  key      text NOT NULL UNIQUE,
  name     text NOT NULL,
  position integer NOT NULL UNIQUE,
  kind     text NOT NULL CHECK (kind IN ('open', 'won', 'lost'))
);
INSERT INTO stages (key, name, position, kind) VALUES
  ('new', 'New', 1, 'open'), ('qualifying', 'Qualifying', 2, 'open'),
  ('proposal', 'Proposal', 3, 'open'), ('negotiation', 'Negotiation', 4, 'open'),
  ('won', 'Won', 5, 'won'), ('lost', 'Lost', 6, 'lost');

CREATE TABLE deals (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  contact_id       bigint NOT NULL REFERENCES contacts,
  title            text NOT NULL,
  value_cents      bigint NOT NULL DEFAULT 0 CHECK (value_cents >= 0),
  currency         char(3) NOT NULL DEFAULT 'USD',
  stage_id         bigint NOT NULL REFERENCES stages,
  position         numeric NOT NULL,            -- between two neighbours; server computes it
  owner_id         bigint REFERENCES users,
  version          integer NOT NULL DEFAULT 1,  -- +1 on every change; stale version -> 409
  stage_entered_at timestamptz NOT NULL DEFAULT now(),
  created_at       timestamptz NOT NULL DEFAULT now(),
  archived_at      timestamptz,
  UNIQUE (id, contact_id)
);
CREATE INDEX deals_board_idx ON deals (stage_id, position, id) WHERE archived_at IS NULL;

CREATE TABLE proposals (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  contact_id          bigint NOT NULL,
  deal_id             bigint NOT NULL,
  deal_version        integer NOT NULL,         -- record only; expiry compares "before" with the deal
  conversation_id     bigint NOT NULL,
  evidence_message_id bigint NOT NULL,
  evidence_direction  text NOT NULL DEFAULT 'in' CHECK (evidence_direction = 'in'),
  evidence_quote      text NOT NULL CHECK (length(btrim(evidence_quote)) > 0),
  action              text NOT NULL CHECK (action IN ('move_stage', 'set_value', 'set_owner')),
  before              jsonb NOT NULL,           -- same shape as after
  after               jsonb NOT NULL,
  status              text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'expired')),
  decided_by          bigint REFERENCES users,
  decided_at          timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now(),
  -- deal, conversation and evidence must belong to the same customer
  FOREIGN KEY (deal_id, contact_id) REFERENCES deals (id, contact_id),
  FOREIGN KEY (conversation_id, contact_id) REFERENCES conversations (id, contact_id),
  FOREIGN KEY (evidence_message_id, conversation_id, evidence_direction)
    REFERENCES messages (id, conversation_id, direction),
  CHECK (CASE action
    WHEN 'move_stage' THEN after ? 'stage_id' AND before ? 'stage_id'
    WHEN 'set_value' THEN after ? 'value_cents' AND before ? 'value_cents'
    WHEN 'set_owner' THEN after ? 'owner_id' AND before ? 'owner_id'
  END),
  CHECK ((status IN ('approved', 'rejected')) = (decided_by IS NOT NULL)),
  CHECK ((status = 'pending') = (decided_at IS NULL))
);
CREATE UNIQUE INDEX proposals_one_pending ON proposals (deal_id, action) WHERE status = 'pending';

CREATE TABLE deal_events (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  deal_id         bigint NOT NULL REFERENCES deals,
  actor           text NOT NULL CHECK (actor IN ('user', 'agent', 'system')),
  user_id         bigint REFERENCES users,
  action          text NOT NULL CHECK (action IN ('created', 'move_stage', 'reordered', 'set_value', 'set_owner', 'edited', 'archived')),
  before          jsonb,
  after           jsonb NOT NULL,
  proposal_id     bigint UNIQUE REFERENCES proposals,   -- approving twice cannot apply twice
  undoes_event_id bigint UNIQUE REFERENCES deal_events, -- undo is a new event, once
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK ((actor = 'user') = (user_id IS NOT NULL))
);
CREATE INDEX deal_events_deal_idx ON deal_events (deal_id, id);

CREATE FUNCTION deal_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'deal_events is append-only';
END $$;
CREATE TRIGGER deal_events_no_change BEFORE UPDATE OR DELETE ON deal_events
  FOR EACH ROW EXECUTE FUNCTION deal_events_append_only();

CREATE TABLE tasks (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  deal_id    bigint NOT NULL REFERENCES deals,
  title      text NOT NULL,
  due_at     timestamptz NOT NULL,
  done_at    timestamptz,
  created_by text NOT NULL CHECK (created_by IN ('user', 'agent')),
  user_id    bigint REFERENCES users,
  CHECK ((created_by = 'user') = (user_id IS NOT NULL))
);

CREATE TABLE kb_documents (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug       text NOT NULL,
  title      text NOT NULL,
  lang       text NOT NULL CHECK (lang IN ('pt', 'en', 'es')),
  version    integer NOT NULL,
  active     boolean NOT NULL DEFAULT true,
  UNIQUE (slug, version)
);
CREATE UNIQUE INDEX kb_one_active_version ON kb_documents (slug) WHERE active;

CREATE TABLE kb_chunks (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  document_id bigint NOT NULL REFERENCES kb_documents ON DELETE CASCADE,
  ordinal     integer NOT NULL,
  heading     text NOT NULL DEFAULT '',
  body        text NOT NULL,
  embedding   vector(384) NOT NULL,
  search      tsvector GENERATED ALWAYS AS (to_tsvector('simple', heading || ' ' || body)) STORED,
  UNIQUE (document_id, ordinal)
);
CREATE INDEX kb_chunks_search_idx ON kb_chunks USING gin (search);

CREATE TABLE jobs (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('process_inbound', 'send_message')),
  message_id bigint NOT NULL REFERENCES messages,
  status     text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'dead')),
  attempts   integer NOT NULL DEFAULT 0,
  run_after  timestamptz NOT NULL DEFAULT now(),
  locked_at  timestamptz,                       -- process_inbound stuck 2 min -> queued; send_message stuck -> dead + message failed
  last_error text,
  UNIQUE (kind, message_id)
);
CREATE INDEX jobs_ready_idx ON jobs (run_after, id) WHERE status = 'queued';

-- Every change reaches the screens through one channel, whoever wrote it (API or worker).
-- Payload: {"event": "deal.changed", "id": 1, "version": 2}. version is null outside deals.
CREATE FUNCTION crm_notify() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('crm_events', json_build_object(
    'event', TG_ARGV[0], 'id', NEW.id, 'version', to_jsonb(NEW) -> 'version')::text);
  RETURN NULL;
END $$;
CREATE TRIGGER deals_notify AFTER INSERT OR UPDATE ON deals
  FOR EACH ROW EXECUTE FUNCTION crm_notify('deal.changed');
CREATE TRIGGER proposals_notify AFTER INSERT OR UPDATE ON proposals
  FOR EACH ROW EXECUTE FUNCTION crm_notify('proposal.changed');
CREATE TRIGGER messages_notify AFTER INSERT ON messages
  FOR EACH ROW EXECUTE FUNCTION crm_notify('message.created');
CREATE TRIGGER messages_status_notify AFTER UPDATE OF status ON messages
  FOR EACH ROW EXECUTE FUNCTION crm_notify('message.changed');
CREATE TRIGGER conversations_notify AFTER INSERT OR UPDATE ON conversations
  FOR EACH ROW EXECUTE FUNCTION crm_notify('conversation.changed');

-- Contacts and tasks show up inside conversations and cards, so they announce those.
CREATE FUNCTION crm_notify_contact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('crm_events', json_build_object(
    'event', 'conversation.changed', 'id', id, 'version', NULL)::text)
    FROM conversations WHERE contact_id = NEW.id;
  PERFORM pg_notify('crm_events', json_build_object(
    'event', 'deal.changed', 'id', id, 'version', version)::text)
    FROM deals WHERE contact_id = NEW.id AND archived_at IS NULL;
  RETURN NULL;
END $$;
CREATE TRIGGER contacts_notify AFTER UPDATE ON contacts
  FOR EACH ROW EXECUTE FUNCTION crm_notify_contact();

CREATE FUNCTION crm_notify_task() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('crm_events', json_build_object(
    'event', 'deal.changed', 'id', id, 'version', version)::text)
    FROM deals WHERE id = NEW.deal_id;
  RETURN NULL;
END $$;
CREATE TRIGGER tasks_notify AFTER INSERT OR UPDATE ON tasks
  FOR EACH ROW EXECUTE FUNCTION crm_notify_task();
