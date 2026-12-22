"""Retail Sales Analytics dashboard.

The original single-file dashboard, now rendered behind authentication: data comes from the FastAPI backend
(PostgreSQL) and the sidebar is role-aware. Charts, filters and analytics are unchanged.
"""
import html

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, to_hex
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import seaborn as sns
import streamlit as st

from components import data_loader, session, styles
from components.branding import logo_row
from pages import admin as admin_page
from pages import profile

# --------------------------------------------------------------------------
# Page + theme
# --------------------------------------------------------------------------

PALETTE = ["#3B6BE8", "#8DB9F5", "#A3CF3B", "#6C8CF0", "#F59E0B", "#EF4444", "#14B8A6", "#64748B"]
STATUS_COLORS = {"Delivered": "#84CC16", "Pending": "#F59E0B", "Cancelled": "#EF4444", "Returned": "#3B6BE8"}
PAY_ORDER = ["UPI", "Credit/Debit Card", "Cash on Delivery", "Net Banking"]
CURRENCY = "£"
sns.set_theme(style="white", palette=PALETTE, rc={"axes.edgecolor": "#E5E7EB", "axes.labelcolor": "#6B7280",
                                               "xtick.color": "#6B7280", "ytick.color": "#6B7280",
                                               "font.family": "DejaVu Sans"})



# --------------------------------------------------------------------------
# Data loading + feature engineering
# --------------------------------------------------------------------------
CATEGORY_RULES = [  # first match wins
    ("Christmas & Seasonal", r"CHRISTMAS|XMAS|SANTA|EASTER|ADVENT|REINDEER|SNOW|HALLOWEEN|STOCKING|TREE DECOR"),
    ("Lighting & Candles", r"LIGHT|LAMP|CANDLE|LANTERN|T-LIGHT|TEALIGHT|LAMPSHADE|INCENSE|FAIRY"),
    ("Kitchen & Dining", r"MUG|CUP|PLATE|BOWL|TEA\b|TEAPOT|CAKE|SPOON|KITCHEN|BAKING|COOKIE|JAM|JAR|BOTTLE|"
                         r"APRON|NAPKIN|COASTER|CUTLERY|PICNIC|LUNCH|SALT|TRAY|KNIFE|FORK|GLASS|MILK|SUGAR|CAKESTAND"),
    ("Bags & Storage", r"BAG|BOX|BASKET|STORAGE|TRUNK|CASE|TIN\b|DRAWER|CABINET|HOLDER|RACK|HOOK|SHELF|BIN\b|CRATE"),
    ("Toys & Games", r"TOY|GAME|DOLL|PUZZLE|SPACEBOY|DOLLY|BLOCK|PLAYING|SKITTLES|DOMINO|BALLOON|KIT\b|CRAYON"),
    ("Stationery & Gifts", r"CARD|PAPER|NOTEBOOK|PENCIL|PEN\b|WRAP|GIFT|STICKER|RIBBON|BOOK|STAMP|TAG\b|ALBUM|ERASER|RULER"),
    ("Jewellery & Accessories", r"NECKLACE|BRACELET|EARRING|BEAD|HAIR|BROOCH|RING\b|PURSE|SCARF|UMBRELLA|BADGE|FAN\b"),
    ("Garden & Outdoor", r"GARDEN|PLANTER|BIRD|FLOWER|WATERING|PLANT|SEED|POT\b|HERB|GNOME|OUTDOOR|WINDMILL"),
    ("Home Decor", r"FRAME|HEART|CLOCK|SIGN|DECORATION|MIRROR|VASE|DOORMAT|CUSHION|CURTAIN|WALL|DOOR|"
                   r"HANGING|BUNTING|METAL|WOODEN|CERAMIC|POSTER|FLAG|BELL|CHIME|SHELL|STAR|BUTTERFLY"),
]

COUNTRY_FIX = {"EIRE": "Ireland", "RSA": "South Africa", "USA": "United States",
               "Channel Islands": "Jersey", "Czech Republic": "Czechia"}
NON_MAPPABLE = {"Unspecified", "European Community"}

# Optional real columns (auto-detected, case-insensitive) override anything we derive.
ALIASES = {
    "Category": ["category", "productcategory", "product_category"],
    "Payment": ["payment", "paymentmethod", "payment_method", "paymenttype"],
    "Status": ["status", "orderstatus", "order_status"],
    "City": ["city"], "State": ["state", "region"],
    "Profit": ["profit"],
}


@st.cache_resource(show_spinner="Preparing data…")
def prepare(_raw: pd.DataFrame, data_key: tuple, simulate: bool, seed: int = 42):
    df = _raw.copy()
    lower = {c.lower().replace(" ", ""): c for c in df.columns}
    for target, names in ALIASES.items():
        for n in names:
            if n in lower and target not in df.columns:
                df = df.rename(columns={lower[n]: target})

    if "Payment" in df.columns and df["Payment"].notna().mean() < 0.5:
        df = df.drop(columns="Payment")  # too sparse to be useful
    df["InvoiceNo"] = df["InvoiceNo"].astype(str)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], errors="coerce")
    df = df.dropna(subset=["InvoiceDate"])
    df = df[df["UnitPrice"] > 0].copy()  # drop free items / accounting adjustments
    df["Description"] = df["Description"].fillna("UNKNOWN").str.strip().str.upper()
    df["Country"] = df["Country"].replace(COUNTRY_FIX)
    df["Amount"] = df["Quantity"] * df["UnitPrice"]
    df["CustomerID"] = df["CustomerID"].astype("Int64")
    df["IsProduct"] = df["StockCode"].astype(str).str.match(r"^\d{5}")  # excludes POST, DOT, M, fees…
    df["Date"] = df["InvoiceDate"].dt.normalize()

    # ---- category ----
    if "Category" not in df.columns:
        cat = pd.Series("Other", index=df.index)
        unmatched = pd.Series(True, index=df.index)
        for name, pattern in CATEGORY_RULES:
            hit = unmatched & df["Description"].str.contains(pattern, regex=True)
            cat[hit] = name
            unmatched &= ~hit
        df["Category"] = cat

    # ---- order status ----
    is_cancel = df["InvoiceNo"].str.startswith("C")
    if "Status" not in df.columns:
        status = pd.Series("Delivered", index=df.index)
        status[is_cancel] = "Cancelled"
        if simulate:
            inv = df.loc[~is_cancel, "InvoiceNo"].unique()
            rng = np.random.RandomState(seed)
            pick = rng.choice(["Delivered", "Pending", "Returned"], size=len(inv), p=[0.90, 0.05, 0.05])
            status[~is_cancel] = df.loc[~is_cancel, "InvoiceNo"].map(dict(zip(inv, pick)))
        df["Status"] = status
        df["StatusSimulated"] = simulate
    else:
        df["StatusSimulated"] = False

    # ---- payment ----
    if "Payment" in df.columns:
        df["Payment"] = df["Payment"].fillna("Not recorded")
    if "Payment" not in df.columns:
        if simulate:
            inv = df["InvoiceNo"].unique()
            rng = np.random.RandomState(seed + 1)
            pick = rng.choice(PAY_ORDER, size=len(inv), p=[0.35, 0.30, 0.20, 0.15])
            df["Payment"] = df["InvoiceNo"].map(dict(zip(inv, pick)))
        else:
            df["Payment"] = "Not available"
        df["PaymentSimulated"] = simulate
    else:
        df["PaymentSimulated"] = False

    # ---- first purchase date per customer (from FULL history, for new vs returning) ----
    sales_rows = df[~is_cancel & df["CustomerID"].notna()]
    first = sales_rows.groupby("CustomerID")["InvoiceDate"].min().dt.to_period("M")
    df["FirstMonth"] = df["CustomerID"].map(first)
    df["FirstDate"] = df["CustomerID"].map(sales_rows.groupby("CustomerID")["InvoiceDate"].min())
    df["Month"] = df["InvoiceDate"].dt.to_period("M")

    for c in ["Country", "Category", "Status", "Payment"]:
        df[c] = df[c].astype("category")
    return df


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def money(x):
    if abs(x) >= 1e6:
        return f"{CURRENCY}{x/1e6:,.2f}M"
    if abs(x) >= 1e3:
        return f"{CURRENCY}{x/1e3:,.1f}K"
    return f"{CURRENCY}{x:,.0f}"


def style(fig, height=380):
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=55, b=10),
                      font=dict(family="Inter, Arial", size=12, color="#6B7280"), legend_title_text="",
                      title_font=dict(size=16, color="#111827"), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", title_x=0.02)
    fig.update_xaxes(showgrid=False, linecolor="#E5E7EB")
    fig.update_yaxes(gridcolor="#EDF1F7", zeroline=False)
    return fig


def net_sales(d):
    return d[d["Status"].isin(["Delivered", "Pending"])]


def compute_kpis(d, margin):
    ns = net_sales(d)
    orders = ns["InvoiceNo"].nunique()
    revenue = ns["Amount"].sum()
    if "Profit" in ns.columns:
        profit = ns["Profit"].sum()
    else:
        profit = revenue * margin
    customers = ns["CustomerID"].nunique()
    aov = revenue / orders if orders else 0
    total_orders = d["InvoiceNo"].nunique()
    conv = orders / total_orders * 100 if total_orders else 0
    return dict(revenue=revenue, orders=orders, profit=profit, customers=customers, aov=aov, conv=conv)


ICONS = {
    "revenue": '<circle cx="12" cy="12" r="9"/><path d="M14.5 9.2c-.4-1-1.3-1.5-2.5-1.5-1.5 0-2.5.8-2.5 1.9s1 1.5 2.5 1.8 2.5.8 2.5 1.9-1 1.9-2.5 1.9c-1.2 0-2.1-.5-2.5-1.5M12 6.5v1.2M12 16.3v1.2"/>',
    "orders": '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.5 12h11l2-8H6"/>',
    "profit": '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    "customers": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
    "aov": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "conv": '<path d="M12 3a9 9 0 1 0 9 9h-9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>',
}


def kpi_card(label, value, icon, tint="#EEF7D8", delta=None, pp=False, hint=""):
    if delta is None or np.isnan(delta):
        pill = '<span class="pill flat">—</span>'
    else:
        cls = "up" if delta > 0 else "down" if delta < 0 else "flat"
        arrow = "▲" if delta > 0 else "▼" if delta < 0 else "■"
        pill = f'<span class="pill {cls}">{arrow} {delta:+.1f}{" pp" if pp else "%"}</span>'
    h = f'<div class="hint">{hint}</div>' if hint else ""
    svg = (f'<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
           f'stroke-linecap="round" stroke-linejoin="round">{ICONS[icon]}</svg>')
    return (f'<div class="kpi" style="--tint:{tint}"><div class="top"><div class="label">{label}</div>{svg}</div>'
            f'<div class="value">{value}</div><div>{pill}<span class="vs">vs previous period</span></div>{h}</div>')


def pct_change(cur, prev):
    return (cur - prev) / prev * 100 if prev else np.nan




def render(user: dict, token: str) -> None:
    """Draws the signed-in app: sidebar navigation, user card + logout, and the selected page."""
    styles.inject("dashboard")
    is_admin = user["role"] == "admin"

    # Settings live on the Settings page; they are mirrored into plain session keys so they persist across pages.
    st.session_state.setdefault("sim", True)
    st.session_state.setdefault("margin_pct", 30)
    simulate = st.session_state["sim"]
    margin = st.session_state["margin_pct"] / 100

    ALL_PAGES = [("home", "Dashboard"), ("shopping_cart", "Orders"), ("category", "Products"), ("group", "Customers"),
                 ("analytics", "Analytics"), ("campaign", "Marketing"), ("warehouse", "Inventory"),
                 ("description", "Reports"), ("settings", "Settings"), ("person", "Profile"),
                 ("admin_panel_settings", "Admin")]
    # Role-based navigation (the API enforces the same rules server-side).
    ALLOWED = {"admin": {t for _, t in ALL_PAGES},
               "customer": {"Dashboard", "Orders", "Products", "Analytics", "Profile"}}
    PAGE_META = [m for m in ALL_PAGES if m[1] in ALLOWED.get(user["role"], {"Profile"})]
    PAGES = [f":material/{icon}:  {title}" for icon, title in PAGE_META]
    WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    # ---------------- sidebar: logo, navigation, user card, upgrade card ----------------
    st.sidebar.markdown(logo_row(), unsafe_allow_html=True)
    with st.sidebar:
        session.apply_cookie_action()
    page = st.sidebar.radio("Navigation", PAGES, label_visibility="collapsed", key="nav")
    PAGE = PAGE_META[PAGES.index(page)][1]
    divider_at = next((i + 1 for i, (_, t) in enumerate(PAGE_META) if t in ("Reports", "Settings", "Profile")), None)
    if divider_at:  # thin line between the analytics pages and the account pages
        st.markdown(f"<style>[data-testid='stSidebar'] [data-testid='stRadio'] label:nth-of-type({divider_at}) "
                    "{margin-top:16px;} [data-testid='stSidebar'] [data-testid='stRadio'] "
                    f"label:nth-of-type({divider_at})::before {{content:'';position:absolute;top:-9px;left:6px;right:6px;"
                    "height:1px;background:#EAEEF5;}</style>", unsafe_allow_html=True)
    with st.sidebar.container(key="user_card"):
        initials = "".join(w[0] for w in user["full_name"].split()[:2]).upper() or "U"
        st.markdown(f'<div class="user-chip"><div class="avatar">{html.escape(initials)}</div><div class="who">'
                    f'<b>{html.escape(user["full_name"])}</b><span class="role-badge {html.escape(user["role"])}">'
                    f'{html.escape(user["role"].title())}</span></div></div>', unsafe_allow_html=True)
        if st.button("Log out", icon=":material/logout:", key="logout_btn", width="stretch"):
            session.logout()
            st.rerun()
    with st.sidebar.container(key="upgrade_card"):
        st.markdown('<div class="up-icon">🚀</div><div class="up-title">Upgrade to Pro</div>'
                    '<div class="up-text">Get advanced analytics, team access and more.</div>', unsafe_allow_html=True)
        if st.button("Upgrade Now", key="upgrade_btn", width="stretch"):
            st.toast("Upgrade isn't connected in this demo build.", icon="🚀")

    # ---------------- account pages (no sales data needed) ----------------
    if PAGE == "Profile":
        profile.render(user)
        return
    if PAGE == "Admin" and is_admin:
        admin_page.render(user)
        return

    # ---------------- sales data (from PostgreSQL through the API) ----------------
    raw = data_loader.load(user, token)
    data_key = (len(raw), float(raw["Quantity"].sum()), float(raw["UnitPrice"].sum()))

    # ---------------- header row: title (left) + Filters popover (right) ----------------
    hdr_l, hdr_r = st.columns([6, 1.3], vertical_alignment="center")
    with hdr_r:
        fpop = st.popover("Filters", icon=":material/tune:", width="stretch")

    df = prepare(raw, data_key, simulate)

    # ---- filters ----
    dmin, dmax = df["Date"].min().date(), df["Date"].max().date()
    cats = sorted(df["Category"].cat.categories)
    countries_all = sorted(df["Country"].cat.categories)
    pays = list(df["Payment"].cat.categories)
    stats = list(df["Status"].cat.categories)
    RANGES = ["All time", "Last 30 days", "Last 90 days", "Last 6 months", "Custom range"]


    def reset_filters():
        st.session_state["f_range"] = "All time"
        st.session_state["f_dates"] = (dmin, dmax)
        for k_ in ["f_cat", "f_country", "f_pay", "f_status", "f_state", "f_city"]:
            if k_ in st.session_state:
                st.session_state[k_] = []


    with fpop:
        st.markdown('<div class="f-title">Period</div>', unsafe_allow_html=True)
        quick = st.selectbox("Time range", RANGES, key="f_range", label_visibility="collapsed")
        if quick == "Custom range":
            picked = st.date_input("Dates", (dmin, dmax), min_value=dmin, max_value=dmax, key="f_dates",
                                   label_visibility="collapsed")
            start, end = picked if isinstance(picked, tuple) and len(picked) == 2 else (dmin, dmax)
        else:
            days = {"Last 30 days": 30, "Last 90 days": 90, "Last 6 months": 182}.get(quick)
            end = dmax
            start = max(dmin, dmax - pd.Timedelta(days=days - 1)) if days else dmin

        st.markdown('<div class="f-title">Product & location</div>', unsafe_allow_html=True)
        sel_cat = st.multiselect("Product category", cats, key="f_cat", placeholder="All categories")
        for extra in ["State", "City"]:  # real city/state columns are used if the file has them
            if extra in df.columns:
                vals = sorted(df[extra].dropna().astype(str).unique())
                sel_extra = st.multiselect(extra, vals, key=f"f_{extra.lower()}", placeholder=f"All {extra.lower()}s")
                if sel_extra:
                    df = df[df[extra].astype(str).isin(sel_extra)]
        sel_countries = st.multiselect("Country", countries_all, key="f_country", placeholder="All countries",
                                       help="This dataset only has country-level location (no city/state).")

        st.markdown('<div class="f-title">Payment method</div>', unsafe_allow_html=True)
        sel_pay = st.pills("Payment method", pays, selection_mode="multi", key="f_pay", label_visibility="collapsed")
        st.markdown('<div class="f-title">Order status</div>', unsafe_allow_html=True)
        sel_status = st.pills("Order status", stats, selection_mode="multi", key="f_status",
                              label_visibility="collapsed")
        st.button("Reset all filters", icon=":material/restart_alt:", on_click=reset_filters, width="stretch",
                  key="f_reset")

    # Empty selection = "All". Only filter when something is selected.
    base = df
    active = []
    if quick != "All time":
        active.append(f"{start:%d %b %y} – {end:%d %b %y}")
    if sel_cat:
        base = base[base["Category"].isin(sel_cat)]
        active.append(f"{len(sel_cat)} categor{'y' if len(sel_cat) == 1 else 'ies'}")
    if sel_countries:
        base = base[base["Country"].isin(sel_countries)]
        active.append(", ".join(sel_countries) if len(sel_countries) <= 2 else f"{len(sel_countries)} countries")
    if sel_pay:
        base = base[base["Payment"].isin(sel_pay)]
        active.append(" / ".join(sel_pay))
    if sel_status:
        base = base[base["Status"].isin(sel_status)]
        active.append(" / ".join(sel_status))

    cur_mask = (base["Date"] >= pd.Timestamp(start)) & (base["Date"] <= pd.Timestamp(end))
    cur = base[cur_mask]
    span = (pd.Timestamp(end) - pd.Timestamp(start)).days + 1
    p_end = pd.Timestamp(start) - pd.Timedelta(days=1)
    p_start = p_end - pd.Timedelta(days=span - 1)
    prev = base[(base["Date"] >= p_start) & (base["Date"] <= p_end)]

    TITLES = {"Dashboard": "Dashboard Overview"}
    if cur.empty and PAGE != "Settings":
        hdr_l.markdown(f'<div class="page-head"><h1>{TITLES.get(PAGE, PAGE)}</h1></div>', unsafe_allow_html=True)
        st.warning("No data for the selected filters. Try widening the period or resetting the filters.")
        st.stop()

    ns = net_sales(cur)
    if not cur.empty:
        hdr_l.markdown(
            f'<div class="page-head"><h1>{TITLES.get(PAGE, PAGE)}</h1>'
            f'<p>{start:%d %b %Y} → {end:%d %b %Y} &nbsp;•&nbsp; {len(cur):,} line items &nbsp;•&nbsp; '
            f'{cur["Country"].nunique()} countries</p></div>', unsafe_allow_html=True)
    else:
        hdr_l.markdown(f'<div class="page-head"><h1>{PAGE}</h1></div>', unsafe_allow_html=True)
    if active:
        st.markdown('<div class="chips"><span class="chip-label">Active filters</span>'
                    + "".join(f'<span class="chip">{a}</span>' for a in active) + '</div>', unsafe_allow_html=True)

    if ns.empty and PAGE not in ("Orders", "Settings"):
        st.info("No completed sales match these filters (for example, only Cancelled or Returned orders are selected). "
                "Open the Orders page to see them, or reset the filters.")
        st.stop()


    def sim_note(text):
        st.markdown(f'<div class="note">{text}</div>', unsafe_allow_html=True)


    # ==========================================================================
    # DASHBOARD
    # ==========================================================================
    if PAGE == "Dashboard":
        k, kp = compute_kpis(cur, margin), (compute_kpis(prev, margin) if not prev.empty else None)

        def d(key, pp=False):
            if kp is None:
                return None
            return (k[key] - kp[key]) if pp else pct_change(k[key], kp[key])

        cards = "".join([
            kpi_card("Total Revenue", money(k["revenue"]), "revenue", "#E3F0C2", d("revenue"), hint="Delivered + pending orders"),
            kpi_card("Total Orders", f'{k["orders"]:,}', "orders", "#DCEAFB", d("orders"), hint="Unique invoices"),
            kpi_card("Total Profit (est.)", money(k["profit"]), "profit", "#E3F0C2", d("profit"),
                     hint=f"Revenue × {margin:.0%} assumed margin" if "Profit" not in ns.columns else "From data"),
            kpi_card("Total Customers", f'{k["customers"]:,}', "customers", "#DCEAFB", d("customers"),
                     hint="Identified customers only"),
            kpi_card("Avg Order Value", f'{CURRENCY}{k["aov"]:,.2f}', "aov", "#E3F0C2", d("aov")),
            kpi_card("Conversion Rate", f'{k["conv"]:.1f}%', "conv", "#DCEAFB", d("conv", pp=True), pp=True,
                     hint="Orders completed ÷ all orders"),
        ])
        st.markdown(f'<div class="kpi-grid">{cards}</div>', unsafe_allow_html=True)
        st.caption("Conversion rate = share of orders that were not cancelled/returned. The data has no website-visit "
                   "counts, so true visit→purchase conversion can't be computed.")

        monthly = ns.groupby("Month")["Amount"].sum().reset_index()
        monthly["Label"] = monthly["Month"].dt.strftime("%b %Y")
        monthly["MoM %"] = monthly["Amount"].pct_change() * 100
        cmap = LinearSegmentedColormap.from_list("bl", ["#A9CBF7", "#3B6BE8", "#6F94EE", "#A3CF3B"])
        n = len(monthly)
        bar_colors = [to_hex(cmap(i / max(n - 1, 1))) for i in range(n)]

        m1, m2 = st.columns([3, 1.35])
        fig = go.Figure()
        fig.add_bar(x=monthly["Label"], y=monthly["Amount"], marker_color=bar_colors, name="Revenue",
                    customdata=monthly["MoM %"].fillna(0),
                    hovertemplate="%{x}<br>Revenue: " + CURRENCY + "%{y:,.0f}<br>MoM: %{customdata:.1f}%<extra></extra>")
        fig.update_layout(title="Monthly Revenue", yaxis_title=f"Revenue ({CURRENCY})", barcornerradius=8)
        m1.plotly_chart(style(fig, 400), width="stretch")

        best = monthly.loc[monthly["Amount"].idxmax()]
        last = monthly.iloc[-1]
        by_country = ns.groupby("Country", observed=True)["Amount"].sum().sort_values(ascending=False)
        by_cat = ns[ns["IsProduct"]].groupby("Category", observed=True)["Amount"].sum().sort_values(ascending=False)
        lines = [f"Revenue reached <b>{money(k['revenue'])}</b> from <b>{k['orders']:,}</b> orders, "
                 f"averaging <b>{CURRENCY}{k['aov']:,.0f}</b> per order.",
                 f"Strongest month: <b>{best['Label']}</b> at {money(best['Amount'])}."]
        if n > 1 and pd.notna(last["MoM %"]):
            lines.append(f"Latest month ({last['Label']}) is <b>{last['MoM %']:+.1f}%</b> vs the month before "
                         "(may be a partial month).")
        if len(by_country):
            lines.append(f"<b>{by_country.index[0]}</b> contributes {by_country.iloc[0] / by_country.sum():.0%} of sales.")
        if len(by_cat):
            lines.append(f"Top category: <b>{by_cat.index[0]}</b> ({by_cat.iloc[0] / by_cat.sum():.0%}).")
        m2.markdown('<div class="ins"><h4>✨ Summary</h4>' + "".join(f"<p>{l}</p>" for l in lines) + '</div>',
                    unsafe_allow_html=True)

        daily = ns.groupby("Date")["Amount"].sum().rename("Revenue").reset_index()
        daily["7-day avg"] = daily["Revenue"].rolling(7, min_periods=1).mean()
        fig = go.Figure()
        fig.add_scatter(x=daily["Date"], y=daily["Revenue"], name="Daily sales",
                        line=dict(color="#B7CDF5", width=1.2, shape="spline"))
        fig.add_scatter(x=daily["Date"], y=daily["7-day avg"], name="7-day average", fill="tozeroy",
                        fillcolor="rgba(59,107,232,0.12)", line=dict(color="#3B6BE8", width=3, shape="spline"))
        fig.update_layout(title="Daily Sales", yaxis_title=f"Revenue ({CURRENCY})", hovermode="x unified")
        st.plotly_chart(style(fig), width="stretch")

        c1, c2 = st.columns([3, 2])
        weekly = ns.set_index("Date")["Amount"].resample("W").sum().reset_index()
        fig = px.area(weekly, x="Date", y="Amount", title="Weekly Sales", color_discrete_sequence=["#A3CF3B"],
                      line_shape="spline")
        fig.update_traces(fillcolor="rgba(163,207,59,0.22)")
        fig.update_layout(yaxis_title=f"Revenue ({CURRENCY})", xaxis_title="")
        c1.plotly_chart(style(fig, 360), width="stretch")

        ost = cur.groupby("Status", observed=True)["InvoiceNo"].nunique().reset_index(name="Orders")
        ost = ost[ost["Orders"] > 0]
        fig = px.pie(ost, names="Status", values="Orders", hole=0.55, title="Order status mix",
                     color="Status", color_discrete_map=STATUS_COLORS)
        c2.plotly_chart(style(fig, 360), width="stretch")

    # ==========================================================================
    # ORDERS
    # ==========================================================================
    elif PAGE == "Orders":
        if simulate:
            sim_note("Pending and Returned statuses are simulated (demo). "
                     "Cancelled = real cancellation invoices (InvoiceNo starting with “C”).")
        else:
            sim_note("Pending and Returned are not recorded in this dataset, so they show 0. "
                     "Cancelled = real cancellation invoices (InvoiceNo starting with “C”).")
        ost = cur.groupby("Status", observed=True)["InvoiceNo"].nunique().reindex(
            ["Pending", "Delivered", "Cancelled", "Returned"]).fillna(0).astype(int)
        cols = st.columns(4)
        for c, (s_, n_) in zip(cols, ost.items()):
            c.markdown(f'<div class="stat" style="--c:{STATUS_COLORS[s_]}"><div class="n">{n_:,}</div>'
                       f'<div class="t">{s_} orders</div></div>', unsafe_allow_html=True)
        st.write("")
        o1, o2 = st.columns([2, 3])
        odf = ost.reset_index(); odf.columns = ["Status", "Orders"]
        fig = px.pie(odf, names="Status", values="Orders", hole=0.55, title="Order status mix",
                     color="Status", color_discrete_map=STATUS_COLORS)
        o1.plotly_chart(style(fig), width="stretch")

        om = cur.groupby(["Month", "Status"], observed=True)["InvoiceNo"].nunique().reset_index(name="Orders")
        om["Label"] = om["Month"].dt.strftime("%b %Y")
        fig = px.bar(om, x="Label", y="Orders", color="Status", title="Orders by status per month",
                     color_discrete_map=STATUS_COLORS)
        fig.update_layout(xaxis_title="")
        o2.plotly_chart(style(fig), width="stretch")

        val = cur.groupby("Status", observed=True)["Amount"].sum().abs().reindex(
            ["Pending", "Delivered", "Cancelled", "Returned"]).fillna(0).reset_index()
        val.columns = ["Status", "Value"]
        fig = px.bar(val, x="Status", y="Value", color="Status", color_discrete_map=STATUS_COLORS,
                     title=f"Order value by status ({CURRENCY})", text_auto=".3s")
        fig.update_layout(showlegend=False, xaxis_title="")
        st.plotly_chart(style(fig, 320), width="stretch")

    # ==========================================================================
    # PRODUCTS
    # ==========================================================================
    elif PAGE == "Products":
        prods = ns[ns["IsProduct"]]
        a, b = st.columns(2)
        metric = a.radio("Rank best-sellers by", ["Revenue", "Units sold"], horizontal=True)
        pg = prods.groupby("Description").agg(Revenue=("Amount", "sum"), Units=("Quantity", "sum"),
                                              Orders=("InvoiceNo", "nunique"))
        col = "Revenue" if metric == "Revenue" else "Units"
        top = pg.sort_values(col, ascending=False).head(10).iloc[::-1].reset_index()
        fig = px.bar(top, x=col, y="Description", orientation="h", title=f"Top 10 best-selling products ({metric.lower()})",
                     color=col, color_continuous_scale="Blues")
        fig.update_layout(coloraxis_showscale=False, yaxis_title="")
        a.plotly_chart(style(fig, 430), width="stretch")

        cat = prods.groupby("Category", observed=True)["Amount"].sum().sort_values(ascending=False).reset_index()
        fig = px.pie(cat, names="Category", values="Amount", hole=0.5, title="Category-wise sales",
                     color_discrete_sequence=PALETTE + ["#CBD5E1", "#94A3B8"])
        fig.update_traces(textposition="inside", textinfo="percent")
        b.write("")
        b.plotly_chart(style(fig, 430), width="stretch")
        b.caption("Categories are derived from product-description keywords (the file has no category column).")

        min_orders = st.slider("Low performers: only products with at least this many orders", 1, 50, 5)
        low = pg[pg["Orders"] >= min_orders].sort_values("Revenue").head(10).reset_index()
        fig_l, ax = plt.subplots(figsize=(10, 4))
        if low.empty:
            ax.text(0.5, 0.5, "No products match", ha="center"); ax.axis("off")
        else:
            sns.barplot(data=low, y="Description", x="Revenue", color="#F87171", ax=ax)
            ax.set_title(f"Lowest-revenue products (≥ {min_orders} orders)", loc="left", fontweight="bold")
            ax.set_xlabel(f"Revenue ({CURRENCY})"); ax.set_ylabel("")
        st.pyplot(fig_l, width="stretch")
        plt.close(fig_l)

    # ==========================================================================
    # CUSTOMERS
    # ==========================================================================
    elif PAGE == "Customers":
        cust = ns[ns["CustomerID"].notna()]
        c1, c2 = st.columns(2)

        cm = cust.drop_duplicates(["CustomerID", "Month"])[["CustomerID", "Month", "FirstMonth"]].copy()
        cm["Type"] = np.where(cm["Month"] == cm["FirstMonth"], "New", "Returning")
        nv = cm.groupby(["Month", "Type"]).size().reset_index(name="Customers")
        nv["Label"] = nv["Month"].dt.strftime("%b %Y")
        fig = px.bar(nv, x="Label", y="Customers", color="Type", title="New vs returning customers (per month)",
                     color_discrete_map={"New": "#A3CF3B", "Returning": "#3B6BE8"})
        fig.update_layout(xaxis_title="", barcornerradius=6)
        c1.plotly_chart(style(fig, 520), width="stretch")

        orders_per_cust = cust.groupby("CustomerID")["InvoiceNo"].nunique()
        repeat_rate = (orders_per_cust >= 2).mean() * 100 if len(orders_per_cust) else 0
        fig = go.Figure(go.Indicator(mode="gauge+number", value=repeat_rate, number={"suffix": "%"},
                                     title={"text": "Repeat purchase rate"},
                                     gauge={"axis": {"range": [0, 100]}, "bar": {"color": "#3B6BE8"},
                                            "steps": [{"range": [0, 100], "color": "#EAF1FD"}]}))
        c2.plotly_chart(style(fig, 260), width="stretch")
        fig_h, ax = plt.subplots(figsize=(6, 2.9))
        sns.histplot(orders_per_cust.clip(upper=15), bins=15, discrete=True, color="#3B6BE8", ax=ax)
        ax.set_xlabel("Orders per customer (15 = 15 or more)"); ax.set_ylabel("Customers")
        c2.pyplot(fig_h, width="stretch")
        plt.close(fig_h)

        loc = cust.groupby("Country", observed=True)["CustomerID"].nunique().reset_index(name="Customers")
        loc = loc[loc["Customers"] > 0]
        m1, m2 = st.columns([3, 2])
        mp = loc[~loc["Country"].isin(NON_MAPPABLE)].copy()
        mp["log"] = np.log10(mp["Customers"])
        fig = px.choropleth(mp, locations="Country", locationmode="country names", color="log",
                            hover_name="Country", hover_data={"log": False, "Customers": True},
                            color_continuous_scale="Blues", title="Customer locations")
        fig.update_coloraxes(colorbar=dict(title="Customers", tickvals=[0, 1, 2, 3],
                                           ticktext=["1", "10", "100", "1,000"]))
        fig.update_geos(showframe=False, showcoastlines=False, projection_type="natural earth")
        m1.plotly_chart(style(fig, 400), width="stretch")
        t10 = loc.sort_values("Customers", ascending=False).head(10).iloc[::-1]
        fig = px.bar(t10, x="Customers", y="Country", orientation="h", title="Top 10 countries",
                     color_discrete_sequence=["#3B6BE8"])
        fig.update_layout(yaxis_title="")
        m2.plotly_chart(style(fig, 400), width="stretch")

        st.markdown("##### Top customers by revenue")
        topc = cust.groupby("CustomerID").agg(Orders=("InvoiceNo", "nunique"), Revenue=("Amount", "sum"),
                                              Country=("Country", lambda x: x.astype(str).iloc[0]))
        topc = topc.sort_values("Revenue", ascending=False).head(10).reset_index()
        topc["CustomerID"] = topc["CustomerID"].astype(str)
        topc["Revenue"] = topc["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}")
        st.dataframe(topc, hide_index=True, width="stretch")

    # ==========================================================================
    # ANALYTICS
    # ==========================================================================
    elif PAGE == "Analytics":
        st.markdown("##### Payment analysis")
        if cur["Payment"].astype(str).eq("Not available").all():
            st.warning("This dataset has no payment-method column. Turn on “Fill missing fields with demo values” "
                       "in Settings to preview this section, or add a `Payment` column to your CSV.")
        else:
            if simulate and cur["PaymentSimulated"].iloc[0]:
                sim_note("Payment methods are simulated (demo values) because the dataset has no payment column. "
                         "Add a column named <code>Payment</code> to use real values.")
            pay = ns.groupby("Payment", observed=True).agg(Orders=("InvoiceNo", "nunique"),
                                                          Revenue=("Amount", "sum")).reset_index()
            pay["AOV"] = pay["Revenue"] / pay["Orders"]
            p1, p2 = st.columns(2)
            fig = px.pie(pay, names="Payment", values="Orders", hole=0.5, title="Orders by payment method",
                         color_discrete_sequence=PALETTE)
            p1.plotly_chart(style(fig), width="stretch")
            fig = px.bar(pay.sort_values("Revenue", ascending=False), x="Payment", y="Revenue",
                         title=f"Revenue by payment method ({CURRENCY})", color="Payment",
                         color_discrete_sequence=PALETTE, text_auto=".3s")
            fig.update_layout(showlegend=False, xaxis_title="", barcornerradius=8)
            p2.plotly_chart(style(fig), width="stretch")

            pm = ns.groupby(["Month", "Payment"], observed=True)["InvoiceNo"].nunique().reset_index(name="Orders")
            pm["Label"] = pm["Month"].dt.strftime("%b %Y")
            fig = px.line(pm, x="Label", y="Orders", color="Payment", markers=True,
                          title="Payment method trend (orders per month)", color_discrete_sequence=PALETTE)
            fig.update_layout(xaxis_title="")
            st.plotly_chart(style(fig), width="stretch")

            show = pay.copy()
            show["Revenue"] = show["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}")
            show["AOV"] = show["AOV"].map(lambda v: f"{CURRENCY}{v:,.2f}")
            st.dataframe(show, hide_index=True, width="stretch")

        st.markdown("##### Purchase patterns")
        tmp = ns.assign(Hour=ns["InvoiceDate"].dt.hour, Weekday=ns["InvoiceDate"].dt.day_name())
        w1, w2 = st.columns(2)
        wk = tmp.groupby("Weekday")["Amount"].sum().reindex(WEEK).fillna(0).reset_index()
        fig = px.bar(wk, x="Weekday", y="Amount", title="Revenue by weekday", color_discrete_sequence=["#3B6BE8"])
        fig.update_layout(xaxis_title="", yaxis_title=f"Revenue ({CURRENCY})", barcornerradius=8)
        w1.plotly_chart(style(fig, 340), width="stretch")
        hr = tmp.groupby("Hour")["Amount"].sum().reset_index()
        fig = px.area(hr, x="Hour", y="Amount", title="Revenue by hour of day", color_discrete_sequence=["#A3CF3B"],
                      line_shape="spline")
        fig.update_traces(fillcolor="rgba(163,207,59,0.22)")
        fig.update_layout(yaxis_title=f"Revenue ({CURRENCY})")
        w2.plotly_chart(style(fig, 340), width="stretch")

        heat = tmp.pivot_table(index="Weekday", columns="Hour", values="Amount", aggfunc="sum").reindex(WEEK)
        fig_m, ax = plt.subplots(figsize=(12, 3.6))
        sns.heatmap(heat.fillna(0), cmap="Blues", ax=ax, cbar_kws={"label": f"Revenue ({CURRENCY})"})
        ax.set_title("When do customers buy? (weekday × hour)", loc="left", fontweight="bold", fontsize=11)
        ax.set_xlabel("Hour of day"); ax.set_ylabel("")
        st.pyplot(fig_m, width="stretch")
        plt.close(fig_m)

    # ==========================================================================
    # MARKETING
    # ==========================================================================
    elif PAGE == "Marketing":
        sim_note("This dataset has no ad-spend or campaign data, so this page shows audiences you can target "
                 "(RFM segments) and how well each monthly customer cohort is retained.")
        cust = ns[ns["CustomerID"].notna()]
        snap = pd.Timestamp(end) + pd.Timedelta(days=1)
        rfm = cust.groupby("CustomerID").agg(Last=("InvoiceDate", "max"), Frequency=("InvoiceNo", "nunique"),
                                             Monetary=("Amount", "sum"))
        rfm["Recency"] = (snap - rfm["Last"]).dt.days
        if len(rfm) < 10:
            st.info("Not enough identified customers in this selection to build segments.")
        else:
            rfm["R"] = pd.qcut(rfm["Recency"].rank(method="first"), 5, labels=[5, 4, 3, 2, 1]).astype(int)
            rfm["F"] = pd.qcut(rfm["Frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
            r_, f_ = rfm["R"], rfm["F"]
            rfm["Segment"] = np.select(
                [(r_ >= 4) & (f_ >= 4), (r_ >= 3) & (f_ >= 3), (r_ >= 4) & (f_ <= 2), (r_ <= 2) & (f_ >= 3),
                 (r_ <= 2) & (f_ <= 2)],
                ["Champions", "Loyal", "Promising", "At risk", "Lost"], default="Needs attention")
            ACTIONS = {"Champions": "Reward them, ask for reviews, early access to new products",
                       "Loyal": "Upsell, loyalty perks, bundle offers",
                       "Promising": "Nurture with a second-purchase offer",
                       "At risk": "Win-back emails with a personalised discount",
                       "Lost": "Low-cost reactivation or let go",
                       "Needs attention": "Reminders and recommendations"}
            SEG_COLORS = {"Champions": "#3B6BE8", "Loyal": "#6F94EE", "Promising": "#A3CF3B", "At risk": "#F59E0B",
                          "Lost": "#EF4444", "Needs attention": "#94A3B8"}
            seg = rfm.groupby("Segment").agg(Customers=("Monetary", "size"), Revenue=("Monetary", "sum"),
                                             AvgOrders=("Frequency", "mean"), AvgRecencyDays=("Recency", "mean")).reset_index()
            g1, g2 = st.columns(2)
            fig = px.bar(seg.sort_values("Customers"), x="Customers", y="Segment", orientation="h", color="Segment",
                         color_discrete_map=SEG_COLORS, title="Customers per segment")
            fig.update_layout(showlegend=False, yaxis_title="", barcornerradius=8)
            g1.plotly_chart(style(fig, 360), width="stretch")
            fig = px.pie(seg, names="Segment", values="Revenue", hole=0.55, color="Segment",
                         color_discrete_map=SEG_COLORS, title="Revenue share by segment")
            g2.plotly_chart(style(fig, 360), width="stretch")

            tbl = seg.copy()
            tbl["Revenue"] = tbl["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}")
            tbl["AvgOrders"] = tbl["AvgOrders"].round(1)
            tbl["AvgRecencyDays"] = tbl["AvgRecencyDays"].round(0).astype(int)
            tbl["Suggested action"] = tbl["Segment"].map(ACTIONS)
            st.dataframe(tbl, hide_index=True, width="stretch")
            out = rfm.reset_index()[["CustomerID", "Recency", "Frequency", "Monetary", "Segment"]]
            st.download_button("Download customer segments (CSV)", out.to_csv(index=False), "customer_segments.csv",
                               "text/csv", icon=":material/download:", key="dl_seg")

            # ---- cohort retention (seaborn) ----
            first = cust.groupby("CustomerID")["Month"].min()
            cm2 = cust.drop_duplicates(["CustomerID", "Month"])[["CustomerID", "Month"]].copy()
            cm2["Cohort"] = cm2["CustomerID"].map(first).astype("period[M]")
            cm2["Offset"] = ((cm2["Month"].dt.year - cm2["Cohort"].dt.year) * 12
                             + (cm2["Month"].dt.month - cm2["Cohort"].dt.month))
            tab = cm2.groupby(["Cohort", "Offset"])["CustomerID"].nunique().unstack(fill_value=0)
            tab = tab.loc[:, [c for c in tab.columns if c <= 12]]
            ret = tab.div(tab[0], axis=0)
            last_m = cm2["Month"].max()
            for coh in ret.index:
                max_off = (last_m.year - coh.year) * 12 + (last_m.month - coh.month)
                ret.loc[coh, [c for c in ret.columns if c > max_off]] = np.nan
            ret.index = [c.strftime("%b %Y") for c in ret.index]
            fig_c, ax = plt.subplots(figsize=(12, 0.45 * len(ret) + 1.6))
            sns.heatmap(ret, annot=len(ret) <= 14, fmt=".0%", annot_kws={"size": 7}, cmap="Blues", vmin=0, vmax=1,
                        ax=ax, cbar_kws={"label": "Customers still buying"})
            ax.set_title("Cohort retention (customers by first-purchase month)", loc="left", fontweight="bold", fontsize=11)
            ax.set_xlabel("Months since first purchase"); ax.set_ylabel("")
            st.pyplot(fig_c, width="stretch")
            plt.close(fig_c)

    # ==========================================================================
    # INVENTORY
    # ==========================================================================
    elif PAGE == "Inventory":
        sim_note("Stock levels aren't in this dataset, so this page shows sales movement: which products move fast, "
                 "which are slow, and which have stopped selling.")
        prods = ns[ns["IsProduct"]]
        span_days = max((pd.Timestamp(end) - pd.Timestamp(start)).days + 1, 1)
        pr = prods.groupby("Description").agg(Units=("Quantity", "sum"), Orders=("InvoiceNo", "nunique"),
                                              Revenue=("Amount", "sum"), LastSale=("Date", "max")).reset_index()
        pr["UnitsPerDay"] = pr["Units"] / span_days
        cut = pd.Timestamp(end) - pd.Timedelta(days=29)
        dormant = pr[pr["LastSale"] < cut]
        cols = st.columns(4)
        for c, (label, val, color) in zip(cols, [
                ("Products sold", f"{len(pr):,}", "#3B6BE8"), ("Units sold", f"{int(pr['Units'].sum()):,}", "#6F94EE"),
                ("Avg units / day", f"{pr['Units'].sum() / span_days:,.0f}", "#84CC16"),
                ("No sale in last 30 days", f"{len(dormant):,}", "#F59E0B")]):
            c.markdown(f'<div class="stat" style="--c:{color}"><div class="n">{val}</div><div class="t">{label}</div></div>',
                       unsafe_allow_html=True)
        st.write("")
        i1, i2 = st.columns(2)
        fast = pr.sort_values("Units", ascending=False).head(10).iloc[::-1]
        fig = px.bar(fast, x="Units", y="Description", orientation="h", title="Fast movers (units sold)",
                     color_discrete_sequence=["#3B6BE8"])
        fig.update_layout(yaxis_title="", barcornerradius=6)
        i1.plotly_chart(style(fig, 420), width="stretch")
        min_o = i2.slider("Slow movers: products with at least this many orders", 1, 30, 5, key="inv_min")
        slow = pr[pr["Orders"] >= min_o].sort_values("Units").head(10).iloc[::-1]
        fig = px.bar(slow, x="Units", y="Description", orientation="h", title="Slow movers (units sold)",
                     color_discrete_sequence=["#F59E0B"])
        fig.update_layout(yaxis_title="", barcornerradius=6)
        i2.plotly_chart(style(fig, 360), width="stretch")

        catu = prods.groupby("Category", observed=True)["Quantity"].sum().sort_values(ascending=False).reset_index()
        fig = px.bar(catu, x="Category", y="Quantity", title="Units sold by category", color_discrete_sequence=["#A3CF3B"])
        fig.update_layout(xaxis_title="", yaxis_title="Units", barcornerradius=8)
        st.plotly_chart(style(fig, 340), width="stretch")

        st.markdown("##### Products with no sale in the last 30 days of the period")
        dd = dormant.sort_values("Revenue", ascending=False).head(15)[["Description", "Units", "Revenue", "LastSale"]].copy()
        dd["Revenue"] = dd["Revenue"].map(lambda v: f"{CURRENCY}{v:,.0f}")
        dd["LastSale"] = dd["LastSale"].dt.strftime("%d %b %Y")
        st.dataframe(dd, hide_index=True, width="stretch")

    # ==========================================================================
    # REPORTS
    # ==========================================================================
    elif PAGE == "Reports":
        st.caption("Preview and download summaries for the current filters and period.")
        prods = ns[ns["IsProduct"]]
        monthly_r = ns.groupby("Month").agg(Revenue=("Amount", "sum"), Orders=("InvoiceNo", "nunique"),
                                            Customers=("CustomerID", "nunique")).reset_index()
        monthly_r["Month"] = monthly_r["Month"].astype(str)
        monthly_r["AvgOrderValue"] = (monthly_r["Revenue"] / monthly_r["Orders"]).round(2)
        prod_r = prods.groupby("Description").agg(Revenue=("Amount", "sum"), Units=("Quantity", "sum"),
                                                  Orders=("InvoiceNo", "nunique")).reset_index() \
            .sort_values("Revenue", ascending=False)
        cust_r = ns[ns["CustomerID"].notna()].groupby("CustomerID").agg(
            Orders=("InvoiceNo", "nunique"), Revenue=("Amount", "sum"), FirstOrder=("Date", "min"),
            LastOrder=("Date", "max")).reset_index().sort_values("Revenue", ascending=False)
        ctry_r = ns.groupby("Country", observed=True).agg(Revenue=("Amount", "sum"), Orders=("InvoiceNo", "nunique"),
                                                         Customers=("CustomerID", "nunique")).reset_index() \
            .sort_values("Revenue", ascending=False)
        stat_r = cur.groupby("Status", observed=True).agg(Orders=("InvoiceNo", "nunique"),
                                                         Value=("Amount", "sum")).reset_index()
        reports = {"Monthly summary": monthly_r, "Product summary": prod_r, "Customer summary": cust_r,
                   "Country summary": ctry_r, "Order status summary": stat_r}
        cols = st.columns(2)
        for i, (name, frame) in enumerate(reports.items()):
            with cols[i % 2]:
                st.markdown(f"##### {name}")
                st.dataframe(frame.head(8), hide_index=True, width="stretch")
                st.download_button(f"Download {name.lower()} (CSV)", frame.to_csv(index=False),
                                   f"{name.lower().replace(' ', '_')}.csv", "text/csv", icon=":material/download:",
                                   key=f"dl_{i}")
                st.write("")

    # ==========================================================================
    # SETTINGS
    # ==========================================================================
    elif PAGE == "Settings":
        st.markdown("##### Data & display")
        s1, s2 = st.columns(2)
        with s1:
            st.toggle("Fill missing fields with demo values", value=st.session_state["sim"], key="w_sim",
                      on_change=lambda: st.session_state.update(sim=st.session_state["w_sim"]),
                      help="The dataset has no payment method and no pending/returned status. When ON, these are randomly "
                           "(but reproducibly) assigned per order so the charts work. When OFF, only real data is shown.")
            st.slider("Assumed profit margin %", 5, 60, value=st.session_state["margin_pct"], key="w_margin",
                      on_change=lambda: st.session_state.update(margin_pct=st.session_state["w_margin"]),
                      help="The dataset has no cost/profit column, so profit = revenue × this margin.")
            st.button("Reset all filters", icon=":material/restart_alt:", on_click=reset_filters, key="set_reset")
        with s2:
            st.markdown(
                f'<div class="ins"><h4>Dataset</h4>'
                f'<p><b>{len(df):,}</b> line items · <b>{df["InvoiceNo"].nunique():,}</b> invoices · '
                f'<b>{df["CustomerID"].nunique():,}</b> customers · <b>{df["Country"].nunique()}</b> countries</p>'
                f'<p>From <b>{dmin:%d %b %Y}</b> to <b>{dmax:%d %b %Y}</b>. Currency shown as {CURRENCY}.</p></div>',
                unsafe_allow_html=True)
        st.markdown("##### What is real, derived or simulated")
        st.markdown(
            "- **Real:** revenue (quantity × unit price), orders (invoices), customers, products, countries, dates, "
            "cancellations (invoice numbers starting with “C”).\n"
            "- **Derived:** product category (keywords in the description), new vs returning customers, repeat purchase "
            "rate, RFM segments, cohorts.\n"
            "- **Estimated:** profit = revenue × the margin above (no cost column in the data).\n"
            "- **Simulated (toggle above):** payment method, pending and returned statuses.\n\n"
            "To use real values, add columns named `Payment`, `Status`, `Category`, `Profit`, `City` or `State` to "
            "the CSV and the app picks them up automatically.")

    st.caption("Built with Streamlit · Plotly · Matplotlib · Seaborn · HTML/CSS")
