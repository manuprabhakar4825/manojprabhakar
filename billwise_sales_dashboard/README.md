# BillWise Sales Summary Dashboard (Odoo 17)

A store & merchandise analytics dashboard, built on top of real Point of
Sale data, matching the provided mockup: KPI tiles, a net-sales trend
combo chart, a discount-composition donut, site/article bar charts, and a
filterable, searchable, paginated bill-line records table.

## Install

1. Copy `billwise_sales_dashboard/` into your Odoo 17 `addons` path.
2. Update Apps list, install **BillWise Sales Summary Dashboard**
   (depends on `point_of_sale`).
3. Open **BillWise Sales > Dashboard**.
4. As a Point of Sale manager, click **Reload sample data** to generate
   ~400 demo bills across 8 sites, or **Import your data** to load a CSV
   of your own historical bills.

## How it maps onto Odoo

- **Bill / line item** = `pos.order` / `pos.order.line`. The dashboard
  only reads confirmed orders (`paid`/`done`/`invoiced`) and excludes
  loyalty reward lines from the line-item table.
- **Site** = `pos.config` (a POS Shop). **State** is a new
  `x_billwise_state_id` field added to `pos.config` — set it on each of
  your shops under Point of Sale > Configuration > Point of Sale.
- **Family / Category / Class / Brick / Brand** are new fields
  (`x_billwise_*`) added to `product.template`, editable from a new
  "BillWise Dashboard" tab on the product form, or via CSV import.
  `product.brand` is a small new master-data model (Point of Sale
  managers can manage it under BillWise Sales > Configuration > Brands).
- **Sales Employee** = the POS order's cashier (`user_id`).
- **Discount Composition** splits into Line / Global / Promo:
  - *Line Discount* comes from each order line's own `discount` %.
  - *Global* and *Promo* come from the POS loyalty engine's reward lines
    (`is_reward_line`), split by whether the underlying `loyalty.program`
    requires a code. These are pro-rated back onto each sellable line by
    its share of the bill, so summing the report's line-level rows never
    double-counts an order-level discount.
- **Sell Realization** = Net Sales ÷ MRP, where MRP is
  `qty × product.lst_price` (the product's list price).

The report itself (`billwise.sales.report`) is a SQL view over
`pos_order_line`/`pos_order` (the same technique Odoo core uses for
`sale.report`), so all dashboard queries are aggregate `read_group`/
`search_read` calls — no data is duplicated or synced.

## Known simplifications / things to check on your data

- **Dates** are truncated to the day in UTC. If your POS runs in a very
  different timezone than UTC, the day-bucketing on the trend chart may
  be off by a few hours near midnight.
- **"State"** is a plain field you set per shop, not derived from an
  address — a shop can serve a wider region than one Indian state.
- The **CSV importer** creates real `pos.order`/`pos.order.line` records
  (grouped by Bill No + Site + Date) and expects columns `Date, Bill No,
  State, Site, Family, Category, Class, Brick, Article, Brand, Employee,
  Qty, Net Amount, Discount %` (see the wizard's help text). It matches
  Sites/Brands/Articles/Employees by name, creating them if missing —
  review the created products afterwards (MRP is estimated from the
  imported Net Amount when a new article is created).
- The **sample data generator** creates its own `pos.session` per site
  (left open) and bypasses the interactive POS checkout flow to backdate
  orders across the last 30 days; it's meant for demoing the dashboard,
  not as a template for real POS usage.
- This was built and reviewed without a live Odoo 17 instance available
  in this environment (Python/XML/JS were syntax-checked, but the module
  has not been exercised against a running database). After installing,
  please sanity-check: the product form's new tab, the POS Shop's new
  State field, sample data generation, and the dashboard's charts/table
  before relying on it.
