CREATE TABLE IF NOT EXISTS products (
    id text PRIMARY KEY,
    source_account text NOT NULL CHECK (source_account = 'benly_2hand'),
    source_type text NOT NULL,
    source_key text NOT NULL,
    caption text NOT NULL DEFAULT '',
    posted_at timestamptz,
    name text NOT NULL DEFAULT '',
    category text NOT NULL DEFAULT '',
    price integer CHECK (price > 0),
    size text NOT NULL DEFAULT '',
    measurements jsonb NOT NULL DEFAULT '{}'::jsonb,
    condition text NOT NULL DEFAULT '',
    media jsonb NOT NULL DEFAULT '[]'::jsonb,
    source_url text,
    inferred_status text NOT NULL DEFAULT 'unknown' CHECK (inferred_status IN ('unknown','available','sold')),
    status text NOT NULL DEFAULT 'review' CHECK (status IN ('review','available','sold','reserved','hidden')),
    ai_suggestion jsonb,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(source_account,source_type,source_key)
);
CREATE INDEX IF NOT EXISTS products_status_idx ON products(status,posted_at DESC);
CREATE TABLE IF NOT EXISTS orders (
    id uuid PRIMARY KEY,
    customer text NOT NULL,
    contact text NOT NULL,
    address text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','confirmed','cancelled')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id uuid NOT NULL REFERENCES orders(id),
    product_id text NOT NULL REFERENCES products(id),
    price integer NOT NULL CHECK (price > 0),
    PRIMARY KEY(order_id,product_id)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key text PRIMARY KEY,
    value jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS import_runs (
    id uuid PRIMARY KEY,
    folder text NOT NULL,
    mode text NOT NULL,
    status text NOT NULL,
    report text NOT NULL DEFAULT '',
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

CREATE TABLE IF NOT EXISTS ig_links (
    graph_id text PRIMARY KEY,
    product_id text NOT NULL UNIQUE REFERENCES products(id)
);
CREATE TABLE IF NOT EXISTS ig_sync_runs (
    id uuid PRIMARY KEY,
    mode text NOT NULL,
    status text NOT NULL,
    report jsonb NOT NULL DEFAULT '{}'::jsonb,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

ALTER TABLE products ADD COLUMN IF NOT EXISTS material text NOT NULL DEFAULT '';
ALTER TABLE ig_links ADD COLUMN IF NOT EXISTS media_signature text NOT NULL DEFAULT '';

ALTER TABLE products ADD COLUMN IF NOT EXISTS vision_suggestion jsonb;
ALTER TABLE products ADD COLUMN IF NOT EXISTS vision_verified jsonb;

-- V4.2: additive account tables, existing products and orders unchanged.
CREATE TABLE IF NOT EXISTS customer_accounts(id uuid PRIMARY KEY,email text UNIQUE NOT NULL,name text NOT NULL,salt text NOT NULL,password_hash text NOT NULL,created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS customer_sessions(token_hash text PRIMARY KEY,customer_id uuid NOT NULL REFERENCES customer_accounts(id),expires_at timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS customer_sessions_expiry ON customer_sessions(expires_at);
CREATE TABLE IF NOT EXISTS customer_addresses(customer_id uuid PRIMARY KEY REFERENCES customer_accounts(id),recipient text NOT NULL,phone text NOT NULL,province_id text NOT NULL,province_name text NOT NULL,ward_code text NOT NULL,ward_name text NOT NULL,street text NOT NULL);
