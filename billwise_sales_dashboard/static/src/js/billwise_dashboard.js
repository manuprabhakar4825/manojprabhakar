/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadJS } from "@web/core/assets";
import { Component, useState, useRef, useEffect, onWillStart, onWillUnmount } from "@odoo/owl";
import { DateTime } from "luxon";

const REPORT_MODEL = "billwise.sales.report";
const MEASURES = [
    "qty:sum",
    "net_amount:sum",
    "mrp_amount:sum",
    "line_discount:sum",
    "global_discount:sum",
    "promo_discount:sum",
];

const DIMENSIONS = [
    ["state_id", "states", "State"],
    ["config_id", "sites", "Site"],
    ["family", "families", "Family"],
    ["category", "categories", "Category"],
    ["product_class", "classes", "Class"],
    ["brick", "bricks", "Brick"],
    ["user_id", "salesEmps", "Sales Employee"],
    ["brand_id", "brands", "Brand"],
];

const PAGE_SIZE = 11;
const ID_FILTER_FIELDS = new Set(["state_id", "config_id", "user_id", "brand_id"]);

const CHART_COLORS = {
    navy: "#1f3a5f",
    teal: "#2f9e8f",
    gold: "#e0a52c",
    red: "#c0392b",
    purple: "#6c4a8e",
    tealFill: "rgba(47, 158, 143, 0.25)",
};

export class BillwiseSalesDashboard extends Component {
    static template = "billwise_sales_dashboard.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.companyService = useService("company");

        this.netSalesCanvas = useRef("netSalesCanvas");
        this.discountCanvas = useRef("discountCanvas");
        this.siteCanvas = useRef("siteCanvas");
        this.articlesCanvas = useRef("articlesCanvas");
        this.charts = {};

        this.state = useState({
            loading: true,
            currencySymbol: "₹",
            datasetCount: 0,
            dateFrom: "",
            dateTo: "",
            quickRange: "mtd",
            compare: false,
            dataBounds: { from: "", to: "" },
            search: "",
            page: 1,
            pageSize: PAGE_SIZE,
            filters: {
                state_id: false,
                config_id: false,
                family: false,
                category: false,
                product_class: false,
                brick: false,
                user_id: false,
                brand_id: false,
                promo_applied: false,
            },
            options: {
                states: [], sites: [], families: [], categories: [],
                classes: [], bricks: [], salesEmps: [], brands: [],
            },
            kpis: {
                netSales: 0, qty: 0, avgBill: 0, totalDiscount: 0,
                discountPctOfMrp: 0, sellRealization: 0, lineCount: 0, billCount: 0,
                delta: null,
            },
            chartData: null,
            table: { rows: [], count: 0 },
        });

        this.dimensions = DIMENSIONS;

        onWillStart(async () => {
            await loadJS("/web/static/lib/Chart/Chart.js");
            await Promise.all([
                this._loadCurrencySymbol(),
                this._loadDateBounds(),
                this._loadDatasetCount(),
                this.loadFilterOptions(),
            ]);
            this.applyQuickRange(this.state.quickRange);
            await this.loadData();
            this.state.loading = false;
        });

        useEffect(
            () => {
                this.renderCharts();
            },
            () => [this.state.chartData]
        );

        onWillUnmount(() => {
            Object.values(this.charts).forEach((chart) => chart && chart.destroy());
        });
    }

    // ------------------------------------------------------------------
    // Data loading
    // ------------------------------------------------------------------

    async _loadCurrencySymbol() {
        try {
            const companyId = this.companyService.currentCompany.id;
            const companies = await this.orm.searchRead(
                "res.company", [["id", "=", companyId]], ["currency_id"]
            );
            const currencyId = companies[0] && companies[0].currency_id && companies[0].currency_id[0];
            if (currencyId) {
                const currencies = await this.orm.searchRead(
                    "res.currency", [["id", "=", currencyId]], ["symbol"]
                );
                if (currencies[0] && currencies[0].symbol) {
                    this.state.currencySymbol = currencies[0].symbol;
                }
            }
        } catch {
            // keep the default symbol
        }
    }

    async _loadDateBounds() {
        const [first] = await this.orm.searchRead(REPORT_MODEL, [], ["date_order"], {
            order: "date_order asc", limit: 1,
        });
        const [last] = await this.orm.searchRead(REPORT_MODEL, [], ["date_order"], {
            order: "date_order desc", limit: 1,
        });
        const today = DateTime.local().toISODate();
        this.state.dataBounds = {
            from: (first && first.date_order) || today,
            to: (last && last.date_order) || today,
        };
    }

    async _loadDatasetCount() {
        this.state.datasetCount = await this.orm.searchCount(REPORT_MODEL, []);
    }

    async loadFilterOptions() {
        for (const [field, key] of this.dimensions) {
            const groups = await this.orm.readGroup(REPORT_MODEL, [], [field], [field]);
            const seen = new Set();
            const options = [];
            for (const group of groups) {
                const value = group[field];
                if (!value) {
                    continue;
                }
                const id = Array.isArray(value) ? value[0] : value;
                const name = Array.isArray(value) ? value[1] : value;
                if (seen.has(id)) {
                    continue;
                }
                seen.add(id);
                options.push({ id, name });
            }
            options.sort((a, b) => String(a.name).localeCompare(String(b.name)));
            this.state.options[key] = options;
        }
    }

    buildDomain(opts = {}) {
        const domain = [];
        const from = (opts.dateOverride && opts.dateOverride.from) || this.state.dateFrom;
        const to = (opts.dateOverride && opts.dateOverride.to) || this.state.dateTo;
        if (from) {
            domain.push(["date_order", ">=", from]);
        }
        if (to) {
            domain.push(["date_order", "<=", to]);
        }
        const f = this.state.filters;
        if (f.state_id) domain.push(["state_id", "=", f.state_id]);
        if (f.config_id) domain.push(["config_id", "=", f.config_id]);
        if (f.family) domain.push(["family", "=", f.family]);
        if (f.category) domain.push(["category", "=", f.category]);
        if (f.product_class) domain.push(["product_class", "=", f.product_class]);
        if (f.brick) domain.push(["brick", "=", f.brick]);
        if (f.user_id) domain.push(["user_id", "=", f.user_id]);
        if (f.brand_id) domain.push(["brand_id", "=", f.brand_id]);
        if (f.promo_applied) domain.push(["promo_applied", "=", f.promo_applied === "yes"]);
        return domain;
    }

    buildTableDomain() {
        const domain = this.buildDomain();
        if (this.state.search) {
            domain.push("|", "|",
                ["name", "ilike", this.state.search],
                ["article", "ilike", this.state.search],
                ["user_id.name", "ilike", this.state.search]
            );
        }
        return domain;
    }

    _priorPeriod(from, to) {
        const f = DateTime.fromISO(from);
        const t = DateTime.fromISO(to);
        const days = Math.max(1, t.diff(f, "days").days + 1);
        const prevTo = f.minus({ days: 1 });
        const prevFrom = prevTo.minus({ days: days - 1 });
        return { from: prevFrom.toISODate(), to: prevTo.toISODate() };
    }

    async loadData() {
        await Promise.all([this.loadAggregates(), this.loadTable()]);
    }

    async loadAggregates() {
        const domain = this.buildDomain();
        const [aggRes, billGroups, lineCount, trend, bySite, topArticlesRaw] = await Promise.all([
            this.orm.readGroup(REPORT_MODEL, domain, MEASURES, []),
            this.orm.readGroup(REPORT_MODEL, domain, ["order_id"], ["order_id"]),
            this.orm.searchCount(REPORT_MODEL, domain),
            this.orm.readGroup(REPORT_MODEL, domain, ["net_amount:sum", "qty:sum"], ["date_order:day"]),
            this.orm.readGroup(REPORT_MODEL, domain, ["net_amount:sum"], ["config_id"]),
            this.orm.readGroup(REPORT_MODEL, domain, ["net_amount:sum"], ["product_tmpl_id"]),
        ]);

        const agg = aggRes[0] || {};
        const netSales = agg.net_amount || 0;
        const qty = agg.qty || 0;
        const mrp = agg.mrp_amount || 0;
        const lineDiscount = agg.line_discount || 0;
        const globalDiscount = agg.global_discount || 0;
        const promoDiscount = agg.promo_discount || 0;
        const totalDiscount = lineDiscount + globalDiscount + promoDiscount;
        const billCount = billGroups.length;

        let delta = null;
        if (this.state.compare && this.state.dateFrom && this.state.dateTo) {
            const prev = this._priorPeriod(this.state.dateFrom, this.state.dateTo);
            const prevDomain = this.buildDomain({ dateOverride: prev });
            const [prevAggRes, prevBillGroups] = await Promise.all([
                this.orm.readGroup(REPORT_MODEL, prevDomain, MEASURES, []),
                this.orm.readGroup(REPORT_MODEL, prevDomain, ["order_id"], ["order_id"]),
            ]);
            const prevAgg = prevAggRes[0] || {};
            const prevNetSales = prevAgg.net_amount || 0;
            const prevQty = prevAgg.qty || 0;
            const prevBillCount = prevBillGroups.length;
            const prevAvgBill = prevBillCount ? prevNetSales / prevBillCount : 0;
            const avgBill = billCount ? netSales / billCount : 0;
            delta = {
                netSales: this._pctDelta(netSales, prevNetSales),
                qty: this._pctDelta(qty, prevQty),
                avgBill: this._pctDelta(avgBill, prevAvgBill),
                period: `${prev.from} → ${prev.to}`,
            };
        }

        this.state.kpis = {
            netSales,
            qty,
            avgBill: billCount ? netSales / billCount : 0,
            totalDiscount,
            discountPctOfMrp: mrp ? (totalDiscount / mrp) * 100 : 0,
            sellRealization: mrp ? (netSales / mrp) * 100 : 0,
            lineCount,
            billCount,
            delta,
        };

        const topArticles = [...topArticlesRaw]
            .filter((g) => g.product_tmpl_id)
            .sort((a, b) => (b.net_amount || 0) - (a.net_amount || 0))
            .slice(0, 10)
            .reverse();

        const siteRows = [...bySite]
            .filter((g) => g.config_id)
            .sort((a, b) => (a.net_amount || 0) - (b.net_amount || 0))
            .slice(-10);

        this.state.chartData = {
            trend: trend
                .filter((g) => g["date_order:day"])
                .sort((a, b) => a["date_order:day"].localeCompare(b["date_order:day"])),
            bySite: siteRows,
            topArticles,
            discount: { line: lineDiscount, global: globalDiscount, promo: promoDiscount },
        };
    }

    _pctDelta(current, previous) {
        if (!previous) {
            return current ? 100 : 0;
        }
        return ((current - previous) / Math.abs(previous)) * 100;
    }

    async loadTable() {
        const domain = this.buildTableDomain();
        const offset = (this.state.page - 1) * this.state.pageSize;
        const [rows, count] = await Promise.all([
            this.orm.searchRead(
                REPORT_MODEL,
                domain,
                ["date_order", "name", "state_id", "config_id", "family", "category",
                    "article", "brand_id", "user_id", "qty", "net_amount"],
                { offset, limit: this.state.pageSize, order: "date_order desc, id desc" }
            ),
            this.orm.searchCount(REPORT_MODEL, domain),
        ]);
        this.state.table.rows = rows;
        this.state.table.count = count;
    }

    // ------------------------------------------------------------------
    // Date range handling
    // ------------------------------------------------------------------

    applyQuickRange(key) {
        this.state.quickRange = key;
        const now = DateTime.local();
        let from;
        const to = now.toISODate();
        switch (key) {
            case "ftd":
                from = now.toISODate();
                break;
            case "wtd":
                from = now.startOf("week").toISODate();
                break;
            case "mtd":
                from = now.startOf("month").toISODate();
                break;
            case "qtd":
                from = now.startOf("quarter").toISODate();
                break;
            case "yearly":
                from = now.startOf("year").toISODate();
                break;
            case "all":
            default:
                this.state.dateFrom = this.state.dataBounds.from;
                this.state.dateTo = this.state.dataBounds.to;
                return;
        }
        this.state.dateFrom = from;
        this.state.dateTo = to;
    }

    onQuickRangeClick(key) {
        this.applyQuickRange(key);
        this.state.page = 1;
        this.loadData();
    }

    onDateChange(field, ev) {
        this.state.quickRange = "";
        this.state[field] = ev.target.value;
        this.state.page = 1;
        this.loadData();
    }

    onCompareToggle(ev) {
        this.state.compare = ev.target.checked;
        this.loadAggregates();
    }

    // ------------------------------------------------------------------
    // Filters
    // ------------------------------------------------------------------

    onFilterChange(field, ev) {
        const raw = ev.target.value;
        let value = raw || false;
        if (value && ID_FILTER_FIELDS.has(field)) {
            value = parseInt(raw, 10);
        }
        this.state.filters[field] = value;
        this.state.page = 1;
        this.loadData();
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
        this.state.page = 1;
        this.loadTable();
    }

    onResetFilters() {
        for (const key of Object.keys(this.state.filters)) {
            this.state.filters[key] = false;
        }
        this.state.search = "";
        this.state.compare = false;
        this.applyQuickRange("mtd");
        this.state.page = 1;
        this.loadData();
    }

    // ------------------------------------------------------------------
    // Pagination
    // ------------------------------------------------------------------

    get pageCount() {
        return Math.max(1, Math.ceil(this.state.table.count / this.state.pageSize));
    }

    onPrevPage() {
        if (this.state.page > 1) {
            this.state.page -= 1;
            this.loadTable();
        }
    }

    onNextPage() {
        if (this.state.page < this.pageCount) {
            this.state.page += 1;
            this.loadTable();
        }
    }

    // ------------------------------------------------------------------
    // Import / sample data
    // ------------------------------------------------------------------

    async onReloadSampleData() {
        this.state.loading = true;
        try {
            const result = await this.orm.call(REPORT_MODEL, "action_reload_sample_data", []);
            if (result && result.type) {
                await this.action.doAction(result);
            }
            await Promise.all([this._loadDateBounds(), this._loadDatasetCount(), this.loadFilterOptions()]);
            await this.loadData();
        } finally {
            this.state.loading = false;
        }
    }

    onImportData() {
        this.action.doAction("billwise_sales_dashboard.action_billwise_import_wizard", {
            onClose: async () => {
                await Promise.all([this._loadDateBounds(), this._loadDatasetCount(), this.loadFilterOptions()]);
                await this.loadData();
            },
        });
    }

    // ------------------------------------------------------------------
    // Formatting helpers (used from the template)
    // ------------------------------------------------------------------

    formatCurrency(value) {
        return this.state.currencySymbol + Math.round(value || 0).toLocaleString("en-US");
    }

    formatNumber(value) {
        return Math.round(value || 0).toLocaleString("en-US");
    }

    formatPercent(value) {
        return (value || 0).toFixed(1) + "%";
    }

    formatDelta(value) {
        if (value === null || value === undefined) {
            return "";
        }
        const sign = value >= 0 ? "+" : "";
        return `${sign}${value.toFixed(1)}% vs prior period`;
    }

    // ------------------------------------------------------------------
    // Charts
    // ------------------------------------------------------------------

    renderCharts() {
        if (!this.state.chartData) {
            return;
        }
        this._renderTrendChart();
        this._renderDiscountChart();
        this._renderSiteChart();
        this._renderArticlesChart();
    }

    _destroy(key) {
        if (this.charts[key]) {
            this.charts[key].destroy();
            this.charts[key] = null;
        }
    }

    _renderTrendChart() {
        const canvas = this.netSalesCanvas.el;
        if (!canvas) {
            return;
        }
        this._destroy("trend");
        const data = this.state.chartData.trend;
        const labels = data.map((g) => g["date_order:day"]);
        this.charts.trend = new window.Chart(canvas.getContext("2d"), {
            data: {
                labels,
                datasets: [
                    {
                        type: "bar",
                        label: "Qty",
                        data: data.map((g) => g.qty || 0),
                        backgroundColor: CHART_COLORS.tealFill,
                        yAxisID: "qty",
                        order: 2,
                    },
                    {
                        type: "line",
                        label: "Net Sales",
                        data: data.map((g) => g.net_amount || 0),
                        borderColor: CHART_COLORS.navy,
                        backgroundColor: CHART_COLORS.navy,
                        tension: 0.3,
                        yAxisID: "amount",
                        order: 1,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: "index", intersect: false },
                scales: {
                    amount: { type: "linear", position: "left" },
                    qty: { type: "linear", position: "right", grid: { drawOnChartArea: false } },
                },
            },
        });
    }

    _renderDiscountChart() {
        const canvas = this.discountCanvas.el;
        if (!canvas) {
            return;
        }
        this._destroy("discount");
        const { line, global: globalD, promo } = this.state.chartData.discount;
        this.charts.discount = new window.Chart(canvas.getContext("2d"), {
            type: "doughnut",
            data: {
                labels: ["Line Discount", "Global Discount", "Promo Discount"],
                datasets: [{
                    data: [line, globalD, promo],
                    backgroundColor: [CHART_COLORS.navy, CHART_COLORS.gold, CHART_COLORS.red],
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "60%",
            },
        });
    }

    _renderSiteChart() {
        const canvas = this.siteCanvas.el;
        if (!canvas) {
            return;
        }
        this._destroy("site");
        const rows = this.state.chartData.bySite;
        this.charts.site = new window.Chart(canvas.getContext("2d"), {
            type: "bar",
            data: {
                labels: rows.map((g) => (g.config_id && g.config_id[1]) || ""),
                datasets: [{
                    label: "Net Sales",
                    data: rows.map((g) => g.net_amount || 0),
                    backgroundColor: CHART_COLORS.teal,
                }],
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
            },
        });
    }

    _renderArticlesChart() {
        const canvas = this.articlesCanvas.el;
        if (!canvas) {
            return;
        }
        this._destroy("articles");
        const rows = this.state.chartData.topArticles;
        this.charts.articles = new window.Chart(canvas.getContext("2d"), {
            type: "bar",
            data: {
                labels: rows.map((g) => (g.product_tmpl_id && g.product_tmpl_id[1]) || ""),
                datasets: [{
                    label: "Net Sales",
                    data: rows.map((g) => g.net_amount || 0),
                    backgroundColor: CHART_COLORS.red,
                }],
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
            },
        });
    }
}

registry.category("actions").add("billwise_sales_dashboard.dashboard", BillwiseSalesDashboard);
