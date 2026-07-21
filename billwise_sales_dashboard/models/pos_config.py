from odoo import fields, models


class PosConfig(models.Model):
    _inherit = "pos.config"

    x_billwise_state_id = fields.Many2one(
        "res.country.state",
        string="State",
        help="Geographic state this Point of Sale shop belongs to, used to "
        "group/filter it on the BillWise Sales Summary dashboard.",
    )
