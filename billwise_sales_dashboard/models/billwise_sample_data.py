import logging
import random
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

# (site name, country code, state name)
SITE_DATA = [
    ("Mumbai - Phoenix Mills", "IN", "Maharashtra"),
    ("Bengaluru - Forum Mall", "IN", "Karnataka"),
    ("Mysuru - Mall of Mysore", "IN", "Karnataka"),
    ("Pune - Seasons Mall", "IN", "Maharashtra"),
    ("Coimbatore - Fun Republic", "IN", "Tamil Nadu"),
    ("Delhi - Select Citywalk", "IN", "Delhi"),
    ("Gurugram - Ambience Mall", "IN", "Haryana"),
    ("Ahmedabad - AlphaOne", "IN", "Gujarat"),
]

BRAND_NAMES = [
    "Cotton Grove", "MarigoldCo", "Studio Weft",
    "Indigo Loom", "Urban Thread", "Zephyr",
]

# name, family, category, class, brick, brand, mrp
ARTICLE_DATA = [
    ("Sandals Slim Fit", "Footwear", "Sandals", "Casual Footwear", "Slim Fit", "Cotton Grove", 1499),
    ("Sandals Oversized", "Footwear", "Sandals", "Casual Footwear", "Oversized", "Zephyr", 1699),
    ("Infant Wear Solid", "Kidswear", "Infant Wear", "Baby Essentials", "Solid", "MarigoldCo", 799),
    ("Boys Casual Slim Fit", "Kidswear", "Boys Casual", "Kids Casual Wear", "Slim Fit", "MarigoldCo", 899),
    ("Girls Casual Slim Fit", "Kidswear", "Girls Casual", "Kids Casual Wear", "Slim Fit", "MarigoldCo", 899),
    ("Tops Slim Fit", "Womenswear", "Tops", "Casual Wear", "Slim Fit", "Studio Weft", 1299),
    ("Kurtas Printed", "Womenswear", "Kurtas", "Ethnic Wear", "Printed", "Indigo Loom", 1599),
    ("Kurtas Regular Fit", "Womenswear", "Kurtas", "Ethnic Wear", "Regular Fit", "Indigo Loom", 1499),
    ("Dresses Slim Fit", "Womenswear", "Dresses", "Western Wear", "Slim Fit", "Studio Weft", 2199),
    ("Sarees Slim Fit", "Womenswear", "Sarees", "Ethnic Wear", "Slim Fit", "Indigo Loom", 2999),
    ("Sarees Oversized", "Womenswear", "Sarees", "Ethnic Wear", "Oversized", "Indigo Loom", 3199),
    ("Scarves Solid", "Accessories", "Scarves", "Fashion Accessories", "Solid", "MarigoldCo", 599),
    ("T-Shirts Oversized", "Menswear", "T-Shirts", "Casual Wear", "Oversized", "Urban Thread", 999),
    ("T-Shirts Slim Fit", "Menswear", "T-Shirts", "Casual Wear", "Slim Fit", "Urban Thread", 949),
    ("Formal Shoes Printed", "Footwear", "Formal Shoes", "Formal Footwear", "Printed", "Zephyr", 2799),
    ("Formal Shoes Regular Fit", "Footwear", "Formal Shoes", "Formal Footwear", "Regular Fit", "Zephyr", 2599),
    ("Formal Shoes Oversized", "Footwear", "Formal Shoes", "Formal Footwear", "Oversized", "Zephyr", 2699),
    ("Sneakers Regular Fit", "Footwear", "Sneakers", "Casual Footwear", "Regular Fit", "Cotton Grove", 2299),
]

SAMPLE_ORDER_COUNT = 400
SAMPLE_WINDOW_DAYS = 30


class BillwiseSalesReport(models.Model):
    _inherit = "billwise.sales.report"

    @api.model
    def action_reload_sample_data(self):
        """Regenerate ~400 sample POS bills across 8 sites so the dashboard
        has something to show out of the box. Best-effort: a failure on one
        site (e.g. incompatible POS config requirements on this database) is
        logged and skipped rather than aborting the whole reload.
        """
        if not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Only Point of Sale managers can reload sample data."))

        self._billwise_clear_sample_data()
        brands = self._billwise_ensure_brands()
        products = self._billwise_ensure_articles(brands)
        discount_products = self._billwise_ensure_discount_products()
        configs = self._billwise_ensure_sites()
        if not configs:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Sample data not loaded"),
                    "message": _("No Point of Sale shop could be created or reused. Check the server log."),
                    "type": "danger",
                },
            }

        users = self.env["res.users"].search([("share", "=", False)], limit=10)
        if not users:
            users = self.env.user

        created = 0
        today = fields.Date.context_today(self)
        start = today - timedelta(days=SAMPLE_WINDOW_DAYS - 1)
        next_seq = self._billwise_next_bill_seq()

        for config in configs:
            try:
                session = self._billwise_get_or_create_sample_session(config)
            except Exception:
                _logger.exception("BillWise: could not open a sample session for %s, skipping", config.name)
                continue
            orders_for_site = SAMPLE_ORDER_COUNT // len(configs)
            for _i in range(orders_for_site):
                try:
                    self._billwise_create_sample_order(
                        session, products, discount_products, users, start, today, next_seq
                    )
                    next_seq += 1
                    created += 1
                except Exception:
                    _logger.exception("BillWise: failed to create a sample order for %s", config.name)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Sample data reloaded"),
                "message": _("%d sample bills were generated.") % created,
                "type": "success",
            },
        }

    def _billwise_next_bill_seq(self):
        last = self.env["pos.order"].search(
            [("pos_reference", "like", "BILL-")], order="id desc", limit=1
        )
        if last and last.pos_reference and last.pos_reference.split("-")[-1].isdigit():
            return int(last.pos_reference.split("-")[-1]) + 1
        return 10001

    def _billwise_clear_sample_data(self):
        orders = self.env["pos.order"].sudo().search([("x_billwise_is_sample", "=", True)])
        try:
            orders.mapped("payment_ids").unlink()
            orders.mapped("lines").unlink()
            orders.unlink()
        except Exception:
            _logger.warning("BillWise: could not remove previous sample orders, appending new ones instead")

    def _billwise_ensure_brands(self):
        Brand = self.env["product.brand"].sudo()
        brands = {}
        for name in BRAND_NAMES:
            brand = Brand.search([("name", "=", name)], limit=1)
            if not brand:
                brand = Brand.create({"name": name})
            brands[name] = brand
        return brands

    def _billwise_ensure_articles(self, brands):
        Product = self.env["product.template"].sudo()
        products = []
        for name, family, category, klass, brick, brand_name, mrp in ARTICLE_DATA:
            product = Product.search([("name", "=", name), ("x_billwise_family", "=", family)], limit=1)
            values = {
                "name": name,
                "type": "consu",
                "list_price": mrp,
                "available_in_pos": True,
                "x_billwise_family": family,
                "x_billwise_category": category,
                "x_billwise_class": klass,
                "x_billwise_brick": brick,
                "x_billwise_brand_id": brands[brand_name].id,
            }
            if product:
                product.write(values)
            else:
                product = Product.create(values)
            products.append(product)
        return products

    def _billwise_ensure_discount_products(self):
        Product = self.env["product.template"].sudo()
        result = {}
        for kind, name in (("global", "Global Discount"), ("promo", "Promo Discount")):
            product = Product.search([("name", "=", name)], limit=1)
            if not product:
                product = Product.create({
                    "name": name,
                    "type": "service",
                    "list_price": 0.0,
                    "available_in_pos": False,
                })
            result[kind] = product
        return result

    def _billwise_ensure_sites(self):
        Config = self.env["pos.config"].sudo()
        State = self.env["res.country.state"].sudo()
        configs = self.env["pos.config"]
        for name, country_code, state_name in SITE_DATA:
            config = Config.search([("name", "=", name)], limit=1)
            state = State.search(
                [("country_id.code", "=", country_code), ("name", "=", state_name)],
                limit=1,
            )
            if not state:
                state = State.search([("name", "=", state_name)], limit=1)
            try:
                if not config:
                    config = Config.create({"name": name, "x_billwise_state_id": state.id if state else False})
                elif state and config.x_billwise_state_id != state:
                    config.write({"x_billwise_state_id": state.id})
                configs |= config
            except Exception:
                _logger.exception("BillWise: could not create/update site %s, skipping", name)
        return configs

    def _billwise_get_or_create_sample_session(self, config):
        Session = self.env["pos.session"].sudo()
        session = Session.search([
            ("config_id", "=", config.id),
            ("state", "!=", "closed"),
        ], limit=1)
        if not session:
            session = Session.create({"config_id": config.id, "user_id": self.env.user.id})
        return session

    def _billwise_create_sample_order(self, session, products, discount_products, users, start, end, seq):
        Order = self.env["pos.order"].sudo()
        span = (end - start).days
        order_date = start + timedelta(days=random.randint(0, span) if span else 0)
        order_date = fields.Datetime.to_datetime(order_date).replace(
            hour=random.randint(10, 20), minute=random.randint(0, 59)
        )
        user = random.choice(users) if len(users) > 1 else users[0]
        chosen = random.sample(products, k=random.randint(1, min(3, len(products))))

        line_vals = []
        subtotal_incl = 0.0
        for product in chosen:
            qty = random.randint(1, 3)
            discount = random.choice([0, 0, 0, 5, 10, 15])
            price_unit = product.list_price
            price_subtotal = qty * price_unit * (1 - discount / 100.0)
            subtotal_incl += price_subtotal
            line_vals.append((0, 0, {
                "product_id": product.product_variant_id.id,
                "full_product_name": product.name,
                "qty": qty,
                "price_unit": price_unit,
                "discount": discount,
                "price_subtotal": price_subtotal,
                "price_subtotal_incl": price_subtotal,
            }))

        if random.random() < 0.2 and subtotal_incl:
            kind = random.choice(["global", "promo"])
            reward_amount = -round(subtotal_incl * random.uniform(0.05, 0.12), 2)
            reward_product = discount_products[kind]
            line_vals.append((0, 0, {
                "product_id": reward_product.product_variant_id.id,
                "full_product_name": reward_product.name,
                "qty": 1,
                "price_unit": reward_amount,
                "discount": 0,
                "price_subtotal": reward_amount,
                "price_subtotal_incl": reward_amount,
                "is_reward_line": True,
            }))
            subtotal_incl += reward_amount

        order = Order.create({
            "session_id": session.id,
            "company_id": session.config_id.company_id.id,
            "partner_id": False,
            "user_id": user.id,
            "pos_reference": "BILL-%05d" % seq,
            "date_order": order_date,
            "state": "paid",
            "amount_paid": subtotal_incl,
            "amount_total": subtotal_incl,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "x_billwise_is_sample": True,
            "lines": line_vals,
        })
        payment_method = session.config_id.payment_method_ids[:1]
        if payment_method:
            self.env["pos.payment"].sudo().create({
                "pos_order_id": order.id,
                "payment_method_id": payment_method.id,
                "amount": subtotal_incl,
            })
        return order
