CREATE TABLE orders (
  order_id bigserial PRIMARY KEY,
  customer_name text NOT NULL,
  customer_email text NOT NULL,
  customer_phone text NOT NULL,
  region text NOT NULL,
  amount numeric(12,2) NOT NULL,
  currency text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  run_id bigint
);
CREATE TABLE payments (
  payment_id bigserial PRIMARY KEY,
  order_id bigint NOT NULL UNIQUE,
  region text NOT NULL,
  amount numeric(12,2),
  currency text NOT NULL,
  status text NOT NULL,
  paid_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE shipments (
  shipment_id bigserial PRIMARY KEY,
  payment_id bigint NOT NULL UNIQUE,
  region text NOT NULL,
  insured_value numeric(12,2) NOT NULL,
  premium numeric(12,2) NOT NULL,
  status text NOT NULL,
  shipped_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE delivery_dashboard (
  snapshot_at timestamptz NOT NULL,
  region text NOT NULL,
  parcels integer NOT NULL,
  insured_total numeric(14,2) NOT NULL,
  PRIMARY KEY (snapshot_at, region)
);
