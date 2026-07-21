from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    x_billwise_family = fields.Char(string="Family", index=True)
    x_billwise_category = fields.Char(string="Category", index=True)
    x_billwise_class = fields.Char(string="Class", index=True)
    x_billwise_brick = fields.Char(string="Brick", index=True)
    x_billwise_brand_id = fields.Many2one(
        "product.brand", string="Brand", index=True, ondelete="set null"
    )
