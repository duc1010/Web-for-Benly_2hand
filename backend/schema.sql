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

-- V4.3: preserve original order records with nullable customer linkage.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS customer_id uuid REFERENCES customer_accounts(id);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_method text NOT NULL DEFAULT 'cod';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_status text NOT NULL DEFAULT 'unpaid';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipping_fee integer NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS amount bigint;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS address_snapshot jsonb;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS reserve_until timestamptz;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS tracking_code text;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_status text;
CREATE TABLE IF NOT EXISTS payment_intents(code bigserial PRIMARY KEY,customer_id uuid NOT NULL REFERENCES customer_accounts(id),amount bigint NOT NULL CHECK(amount>0),kind text NOT NULL CHECK(kind IN ('topup','order')),order_id uuid UNIQUE REFERENCES orders(id),status text NOT NULL DEFAULT 'pending',created_at timestamptz DEFAULT now(),paid_at timestamptz);
CREATE TABLE IF NOT EXISTS wallet_ledger(id bigserial PRIMARY KEY,customer_id uuid NOT NULL REFERENCES customer_accounts(id),amount bigint NOT NULL CHECK(amount<>0),reference text UNIQUE NOT NULL,created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS wallet_customer ON wallet_ledger(customer_id);
CREATE INDEX IF NOT EXISTS orders_customer ON orders(customer_id,created_at DESC);

ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_checked_at timestamptz;

CREATE TABLE IF NOT EXISTS tryon_usage(id bigserial PRIMARY KEY,customer_id uuid NOT NULL REFERENCES customer_accounts(id),created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS tryon_customer_date ON tryon_usage(customer_id,created_at);

CREATE TABLE IF NOT EXISTS auth_limits(key text PRIMARY KEY,window_start timestamptz NOT NULL,hits integer NOT NULL);

ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS checkout_url text;
CREATE INDEX IF NOT EXISTS products_media_v4_idx ON products USING gin(media jsonb_path_ops);

-- V4.9.1: additive payment lifecycle; NULL means a legacy, possibly issued link.
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS provider_attempted boolean;
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS provider_link_id text;
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS provider_status text;
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS provider_checked_at timestamptz;
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS received_amount bigint;
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS payment_error text;
CREATE INDEX IF NOT EXISTS payment_reconcile_idx ON payment_intents(status,provider_checked_at);
CREATE INDEX IF NOT EXISTS orders_reservation_idx ON orders(status,reserve_until);
CREATE INDEX IF NOT EXISTS order_items_product_idx ON order_items(product_id);
CREATE TABLE IF NOT EXISTS payment_events (
    id bigserial PRIMARY KEY, payment_code bigint NOT NULL REFERENCES payment_intents(code),
    reference text NOT NULL, amount bigint NOT NULL, provider_link_id text,
    created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(payment_code,reference)
);

-- V4.9.2: delivery operations without changing existing orders or inventory.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_error text;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_expected_at text;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS shipment_actual_fee integer;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS packed_at timestamptz;

-- V4.9.3: account verification, reset links and durable notifications.
ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS email_verified_at timestamptz;
CREATE TABLE IF NOT EXISTS account_tokens (
 token_hash text PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customer_accounts(id),
 purpose text NOT NULL CHECK(purpose IN ('verify','reset')), expires_at timestamptz NOT NULL,
 used_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS account_tokens_customer_idx ON account_tokens(customer_id,purpose);
CREATE TABLE IF NOT EXISTS mail_outbox (
 id bigserial PRIMARY KEY, dedupe_key text UNIQUE NOT NULL, recipient text NOT NULL,
 subject text NOT NULL, body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 sent_at timestamptz, attempts integer NOT NULL DEFAULT 0,
 next_attempt_at timestamptz NOT NULL DEFAULT now(), last_error text
);
CREATE INDEX IF NOT EXISTS mail_outbox_pending ON mail_outbox(next_attempt_at) WHERE sent_at IS NULL;

-- V4.9.4: immutable operator resolution log; no automatic fund movement.
CREATE TABLE IF NOT EXISTS payment_actions (
 id bigserial PRIMARY KEY, payment_code bigint NOT NULL REFERENCES payment_intents(code),
 action text NOT NULL, operator text NOT NULL DEFAULT 'admin',
 reference text NOT NULL, note text NOT NULL, amount bigint,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS payment_refund_reference_unique ON payment_actions(reference) WHERE action='refund_recorded';

-- V4.9.6: address book copies existing default addresses, does not replace them.
CREATE TABLE IF NOT EXISTS customer_address_book (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customer_accounts(id),
 recipient text NOT NULL, phone text NOT NULL, province_id text NOT NULL, province_name text NOT NULL,
 ward_code text NOT NULL, ward_name text NOT NULL, street text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(customer_id,recipient,phone,province_id,ward_code,street)
);
INSERT INTO customer_address_book(id,customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street)
 SELECT gen_random_uuid(),customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street
 FROM customer_addresses ON CONFLICT(customer_id,recipient,phone,province_id,ward_code,street) DO NOTHING;

-- V5.0: pilot orders never automatically dispatch a real shipment.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS is_pilot boolean NOT NULL DEFAULT false;
