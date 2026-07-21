from odoo import api, fields, models


class PosOrder(models.Model):
    _inherit = "pos.order"

    x_billwise_is_sample = fields.Boolean(
        string="BillWise Sample Data", default=False, copy=False,
        help="Set on orders created by the BillWise dashboard's sample data "
        "generator, so a later reload can find and clean them up.",
    )
    x_billwise_global_discount = fields.Float(
        string="Global Discount (BillWise)",
        compute="_compute_x_billwise_order_discounts", store=True,
    )
    x_billwise_promo_discount = fields.Float(
        string="Promo Discount (BillWise)",
        compute="_compute_x_billwise_order_discounts", store=True,
    )
    x_billwise_promo_applied = fields.Boolean(
        string="Promo Applied",
        compute="_compute_x_billwise_order_discounts", store=True,
    )

    @api.depends("lines.is_reward_line", "lines.price_subtotal_incl", "lines.reward_id", "lines.product_id")
    def _compute_x_billwise_order_discounts(self):
        # Reward lines added by the POS loyalty engine (coupon programs) are
        # split into "promo" (requires a code) vs "global" (automatic) based
        # on the program's trigger; synthetic reward lines added by the
        # sample data generator carry no reward_id, so they are classified
        # from their (service) product name instead.
        for order in self:
            global_total = 0.0
            promo_total = 0.0
            for line in order.lines:
                if not line.is_reward_line:
                    continue
                amount = abs(line.price_subtotal_incl)
                if line._billwise_reward_kind() == "promo":
                    promo_total += amount
                else:
                    global_total += amount
            order.x_billwise_global_discount = global_total
            order.x_billwise_promo_discount = promo_total
            order.x_billwise_promo_applied = promo_total > 0.0


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    x_billwise_mrp_amount = fields.Float(
        string="MRP Amount (BillWise)",
        compute="_compute_x_billwise_line_amounts", store=True,
    )
    x_billwise_line_discount = fields.Float(
        string="Line Discount (BillWise)",
        compute="_compute_x_billwise_line_amounts", store=True,
    )
    x_billwise_alloc_global_discount = fields.Float(
        string="Allocated Global Discount (BillWise)",
        compute="_compute_x_billwise_line_amounts", store=True,
    )
    x_billwise_alloc_promo_discount = fields.Float(
        string="Allocated Promo Discount (BillWise)",
        compute="_compute_x_billwise_line_amounts", store=True,
    )

    def _billwise_reward_kind(self):
        self.ensure_one()
        reward = self.reward_id if "reward_id" in self._fields else False
        program = reward.program_id if reward else False
        if program:
            return "promo" if program.trigger == "with_code" else "global"
        name = (self.product_id.display_name or "").lower()
        return "promo" if "promo" in name else "global"

    @api.depends(
        "qty", "price_unit", "discount", "price_subtotal_incl", "is_reward_line",
        "product_id.lst_price",
        "order_id.x_billwise_global_discount", "order_id.x_billwise_promo_discount",
        "order_id.lines.price_subtotal_incl", "order_id.lines.is_reward_line",
    )
    def _compute_x_billwise_line_amounts(self):
        # Order-level global/promo discounts (from reward lines) are
        # allocated back onto each sellable line pro-rata to its share of
        # the order's net amount, so summing this field across the report's
        # line-level rows reproduces the order total without double counting.
        for line in self:
            if line.is_reward_line:
                line.x_billwise_mrp_amount = 0.0
                line.x_billwise_line_discount = 0.0
                line.x_billwise_alloc_global_discount = 0.0
                line.x_billwise_alloc_promo_discount = 0.0
                continue
            line.x_billwise_mrp_amount = line.qty * (line.product_id.lst_price or 0.0)
            line.x_billwise_line_discount = (
                line.qty * line.price_unit * (line.discount or 0.0) / 100.0
            )
            base_lines = line.order_id.lines.filtered(lambda l: not l.is_reward_line)
            base_total = sum(base_lines.mapped("price_subtotal_incl"))
            share = (line.price_subtotal_incl / base_total) if base_total else 0.0
            line.x_billwise_alloc_global_discount = line.order_id.x_billwise_global_discount * share
            line.x_billwise_alloc_promo_discount = line.order_id.x_billwise_promo_discount * share
