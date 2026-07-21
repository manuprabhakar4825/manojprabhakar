from odoo import fields, models, tools


class BillwiseSalesReport(models.Model):
    """Bill-line grain analytics source for the BillWise Sales Summary
    dashboard: one row per sellable (non-reward) POS order line, on top of
    confirmed (paid/done/invoiced) orders only.
    """

    _name = "billwise.sales.report"
    _description = "BillWise Sales Summary Line"
    _auto = False
    _order = "date_order desc, id desc"

    order_id = fields.Many2one("pos.order", string="Bill", readonly=True)
    name = fields.Char(string="Bill No", readonly=True)
    date_order = fields.Date(string="Date", readonly=True)
    config_id = fields.Many2one("pos.config", string="Site", readonly=True)
    state_id = fields.Many2one("res.country.state", string="State", readonly=True)
    user_id = fields.Many2one("res.users", string="Sales Employee", readonly=True)
    product_tmpl_id = fields.Many2one("product.template", string="Article", readonly=True)
    article = fields.Char(related="product_tmpl_id.name", string="Article Name", readonly=True)
    family = fields.Char(string="Family", readonly=True)
    category = fields.Char(string="Category", readonly=True)
    product_class = fields.Char(string="Class", readonly=True)
    brick = fields.Char(string="Brick", readonly=True)
    brand_id = fields.Many2one("product.brand", string="Brand", readonly=True)
    promo_applied = fields.Boolean(string="Promo Applied", readonly=True)
    qty = fields.Float(string="Qty", readonly=True)
    net_amount = fields.Float(string="Net Amount", readonly=True)
    mrp_amount = fields.Float(string="MRP Amount", readonly=True)
    line_discount = fields.Float(string="Line Discount", readonly=True)
    global_discount = fields.Float(string="Global Discount", readonly=True)
    promo_discount = fields.Float(string="Promo Discount", readonly=True)
    company_id = fields.Many2one("res.company", string="Company", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW %s AS (
                SELECT
                    l.id AS id,
                    o.id AS order_id,
                    o.pos_reference AS name,
                    (o.date_order AT TIME ZONE 'UTC')::date AS date_order,
                    o.config_id AS config_id,
                    pc.x_billwise_state_id AS state_id,
                    o.user_id AS user_id,
                    pt.id AS product_tmpl_id,
                    pt.x_billwise_family AS family,
                    pt.x_billwise_category AS category,
                    pt.x_billwise_class AS product_class,
                    pt.x_billwise_brick AS brick,
                    pt.x_billwise_brand_id AS brand_id,
                    o.x_billwise_promo_applied AS promo_applied,
                    l.qty AS qty,
                    l.price_subtotal_incl AS net_amount,
                    l.x_billwise_mrp_amount AS mrp_amount,
                    l.x_billwise_line_discount AS line_discount,
                    l.x_billwise_alloc_global_discount AS global_discount,
                    l.x_billwise_alloc_promo_discount AS promo_discount,
                    o.company_id AS company_id
                FROM pos_order_line l
                JOIN pos_order o ON o.id = l.order_id
                LEFT JOIN pos_config pc ON pc.id = o.config_id
                JOIN product_product pp ON pp.id = l.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                WHERE COALESCE(l.is_reward_line, false) = false
                  AND o.state IN ('paid', 'done', 'invoiced')
            )
        """ % self._table)
