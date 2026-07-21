{
    "name": "BillWise Sales Summary Dashboard",
    "version": "17.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Day-wise, bill-wise sales analytics dashboard for Point of Sale",
    "description": """
BillWise Sales Summary Dashboard
=================================
A store & merchandise analytics dashboard built on top of Point of Sale data:

* KPI tiles: Net Sales, Qty Sold, Avg Bill Value, Total Discount, Sell Realization
* Net sales trend (combo line + bar) and discount composition (donut)
* Sales by site and Top articles by net sales bar charts
* Filterable, searchable, paginated bill-line records table
* Filters: date range with quick ranges (FTD/WTD/MTD/QTD/Yearly/All time),
  prior-period comparison, State, Site, Family, Category, Class, Brick,
  Sales Employee, Brand and Promo Applied
* Sample data generator and a CSV bill-line importer

The dashboard reads directly from Point of Sale orders/order lines; a small
set of fields (Family/Category/Class/Brick/Brand on products, State on POS
Shops) are added so retail merchandise hierarchies can be filtered on.
""",
    "author": "BillWise",
    "license": "LGPL-3",
    "depends": ["point_of_sale", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/product_brand_views.xml",
        "views/product_template_views.xml",
        "views/pos_config_views.xml",
        "wizard/billwise_import_wizard_views.xml",
        "views/billwise_dashboard_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billwise_sales_dashboard/static/src/scss/billwise_dashboard.css",
            "billwise_sales_dashboard/static/src/js/billwise_dashboard.js",
            "billwise_sales_dashboard/static/src/xml/billwise_dashboard.xml",
        ],
    },
    "installable": True,
    "application": True,
}
