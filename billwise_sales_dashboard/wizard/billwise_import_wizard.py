import base64
import csv
import io
import logging
from collections import defaultdict
from datetime import datetime

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = ["date", "bill no", "site", "article", "qty", "net amount"]
DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"]


class BillwiseImportWizard(models.TransientModel):
    _name = "billwise.import.wizard"
    _description = "BillWise Sales Data Import"

    file = fields.Binary(string="CSV File", required=True)
    filename = fields.Char()
    help_text = fields.Text(
        default=lambda self: self._default_help_text(), readonly=True
    )

    def _default_help_text(self):
        return _(
            "Upload a CSV export of your bills with these columns "
            "(case-insensitive, extra columns are ignored):\n"
            "Date, Bill No, State, Site, Family, Category, Class, Brick, "
            "Article, Brand, Employee, Qty, Net Amount, Discount %%\n\n"
            "Rows sharing the same Bill No + Site + Date are grouped into "
            "one bill with one line per row. Sites, brands, articles and "
            "employees are matched by name, or created if not found."
        )

    def action_import(self):
        self.ensure_one()
        if not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Only Point of Sale managers can import sales data."))
        if not self.file:
            raise UserError(_("Please choose a CSV file first."))

        rows = self._parse_csv()
        bills = self._group_rows(rows)
        created, errors = self._create_bills(bills)

        message = _("%d bill(s) imported.") % created
        if errors:
            message += "\n" + _("%d row group(s) failed, see server log.") % len(errors)
            for err in errors[:10]:
                _logger.warning("BillWise import error: %s", err)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Import finished"),
                "message": message,
                "type": "warning" if errors else "success",
                "sticky": bool(errors),
            },
        }

    def _parse_csv(self):
        try:
            content = base64.b64decode(self.file)
            text = content.decode("utf-8-sig")
        except Exception as exc:
            raise UserError(_("Could not read the file as UTF-8 CSV: %s") % exc)

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise UserError(_("The file has no header row."))

        header_map = {h.strip().lower(): h for h in reader.fieldnames}
        missing = [c for c in REQUIRED_COLUMNS if c not in header_map]
        if missing:
            raise UserError(
                _("Missing required column(s): %s") % ", ".join(missing)
            )

        rows = []
        for raw_row in reader:
            row = {key: (raw_row.get(header_map[key]) or "").strip() for key in header_map}
            if any(row.values()):
                rows.append(row)
        if not rows:
            raise UserError(_("No data rows found in the file."))
        return rows

    def _parse_date(self, value):
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        raise UserError(_("Could not parse date '%s'. Use YYYY-MM-DD.") % value)

    def _group_rows(self, rows):
        bills = defaultdict(list)
        for row in rows:
            key = (row.get("bill no"), row.get("site"), row.get("date"))
            bills[key].append(row)
        return bills

    def _create_bills(self, bills):
        Config = self.env["pos.config"].sudo()
        State = self.env["res.country.state"].sudo()
        Brand = self.env["product.brand"].sudo()
        Product = self.env["product.template"].sudo()
        Users = self.env["res.users"].sudo()
        Order = self.env["pos.order"].sudo()

        session_by_config = {}
        created = 0
        errors = []

        for (bill_no, site_name, date_str), rows in bills.items():
            try:
                if not site_name:
                    raise UserError(_("Row is missing a Site."))
                config = Config.search([("name", "=", site_name)], limit=1)
                if not config:
                    state = False
                    state_name = rows[0].get("state")
                    if state_name:
                        state = State.search([("name", "=", state_name)], limit=1)
                    config = Config.create({
                        "name": site_name,
                        "x_billwise_state_id": state.id if state else False,
                    })

                if config.id not in session_by_config:
                    session_by_config[config.id] = self._get_or_create_session(config)
                session = session_by_config[config.id]

                order_date = self._parse_date(date_str) if date_str else fields.Date.context_today(self)
                order_datetime = datetime.combine(order_date, datetime.min.time()).replace(hour=12)

                line_vals = []
                total = 0.0
                for row in rows:
                    article = row.get("article")
                    if not article:
                        raise UserError(_("Row is missing an Article."))
                    qty = float(row.get("qty") or 1)
                    net_amount = float(row.get("net amount") or 0)

                    brand_id = False
                    brand_name = row.get("brand")
                    if brand_name:
                        brand = Brand.search([("name", "=", brand_name)], limit=1)
                        if not brand:
                            brand = Brand.create({"name": brand_name})
                        brand_id = brand.id

                    product = Product.search([("name", "=", article)], limit=1)
                    if not product:
                        product = Product.create({
                            "name": article,
                            "type": "consu",
                            "list_price": qty and abs(net_amount) / qty or 0.0,
                            "available_in_pos": True,
                            "x_billwise_family": row.get("family") or False,
                            "x_billwise_category": row.get("category") or False,
                            "x_billwise_class": row.get("class") or False,
                            "x_billwise_brick": row.get("brick") or False,
                            "x_billwise_brand_id": brand_id,
                        })

                    price_unit = qty and net_amount / qty or 0.0
                    total += net_amount
                    line_vals.append((0, 0, {
                        "product_id": product.product_variant_id.id,
                        "full_product_name": product.name,
                        "qty": qty,
                        "price_unit": price_unit,
                        "discount": float(row.get("discount %") or 0),
                        "price_subtotal": net_amount,
                        "price_subtotal_incl": net_amount,
                    }))

                employee_name = rows[0].get("employee")
                user = self.env.user
                if employee_name:
                    user = Users.search([("name", "ilike", employee_name)], limit=1) or self.env.user

                Order.create({
                    "session_id": session.id,
                    "company_id": config.company_id.id,
                    "user_id": user.id,
                    "pos_reference": bill_no or False,
                    "date_order": order_datetime,
                    "state": "paid",
                    "amount_paid": total,
                    "amount_total": total,
                    "amount_tax": 0.0,
                    "amount_return": 0.0,
                    "lines": line_vals,
                })
                created += 1
            except Exception as exc:
                errors.append("%s / %s / %s: %s" % (bill_no, site_name, date_str, exc))

        return created, errors

    def _get_or_create_session(self, config):
        Session = self.env["pos.session"].sudo()
        session = Session.search([
            ("config_id", "=", config.id),
            ("state", "!=", "closed"),
        ], limit=1)
        if not session:
            session = Session.create({"config_id": config.id, "user_id": self.env.user.id})
        return session
