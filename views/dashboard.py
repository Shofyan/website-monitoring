"""Executive C-Level Bento monitoring dashboard with a zero-scroll 3x3 9-chart grid."""

import html
import json
from urllib.parse import urlparse

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics.insights import build_insights
from config.settings import load_app_config, load_websites
from database.db import get_history


# Harmonious Modern Executive Palette (Emerald · Indigo · Violet · Amber · Rose · Slate)
STATE_COLORS = {
    "Normal": "#10B981",
    "Lambat": "#F59E0B",
    "Bermasalah": "#F43F5E",
    "Data terlambat": "#64748B",
    "Belum diperiksa": "#94A3B8",
}
STATE_BADGES = {
    "Bermasalah": "🔴 Bermasalah",
    "Lambat": "🟠 Lambat",
    "Data terlambat": "🕒 Data terlambat",
    "Belum diperiksa": "⚪ Belum diperiksa",
    "Normal": "🟢 Normal",
}
PERIODS = {
    "1 jam terakhir": 1,
    "24 jam terakhir": 24,
    "7 hari terakhir": 168,
    "30 hari terakhir": 720,
    "Semua data": None,
}
CHART_HEIGHT = 156
GRID_COLOR = "rgba(148, 163, 184, 0.16)"
AXIS_FONT = dict(size=10, color="#64748B")


def percent(value):
    return f"{value:.1f}%" if value is not None else "—"


def seconds(value):
    return f"{value:.2f}s" if value is not None else "—"


def timestamp(value):
    return value.strftime("%d %b, %H:%M WIB") if value else "Belum ada"


def short_host(url: str) -> str:
    if not url:
        return "-"
    try:
        parsed = urlparse(url.strip())
        host = parsed.netloc or url.strip()
        path = parsed.path.rstrip("/")
        return f"{host}{path}" if path else host
    except ValueError:
        return url


def short_name(name: str, limit: int = 17) -> str:
    return name if len(name) <= limit else name[: limit - 1] + "…"


def age_label(value):
    if value is None:
        return "Belum pernah"
    if value < 60:
        return "< 1 mnt lalu"
    if value < 3600:
        return f"{int(value // 60)} mnt lalu"
    if value < 86400:
        return f"{int(value // 3600)} jam lalu"
    return f"{int(value // 86400)} hari lalu"


def finding(item):
    row = item["latest"]
    if not row:
        return "Belum ada hasil pemeriksaan nyata untuk website ini."
    if item["state"] == "Data terlambat":
        return f"Hasil terakhir {age_label(item['age_seconds']).lower()}; kondisi saat ini belum terkonfirmasi."
    if row.get("status") == "ERROR":
        code = row.get("http_status")
        if isinstance(code, int) and code >= 500:
            return f"Server mengembalikan kesalahan (HTTP {code})."
        return f"Halaman tidak dapat diakses (HTTP {code})." if code else "Gagal koneksi / SSL / batas waktu pada pemeriksaan terakhir."
    if row.get("workflow_status") == "FAIL":
        return "Website dapat diakses via HTTP, tetapi simulasi alur browser gagal."
    if row.get("status") == "SLOW":
        threshold = item["site"].get("threshold_seconds", 5)
        return f"Respons {seconds(row.get('response_time'))}, melewati ambang {threshold:g} detik."
    return "Akses website dan pemeriksaan alur pengguna normal."


def _card_header(num: str, title: str, subtitle: str, accent_fg: str = "#4F46E5", accent_bg: str = "rgba(79,70,229,0.10)"):
    st.markdown(
        f'<div class="chart-card-head">'
        f'<span class="chart-card-left">'
        f'<span class="chart-badge" style="--badge-fg:{accent_fg};--badge-bg:{accent_bg}">{html.escape(num)}</span>'
        f'<span class="chart-card-title">{html.escape(title)}</span>'
        f'</span>'
        f'<span class="chart-card-sub">{html.escape(subtitle)}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _compact_layout(
    fig,
    height: int = CHART_HEIGHT,
    show_legend: bool = True,
    legend_side: str = "top",
    top: int = 6,
    bottom: int = 4,
    left: int = 4,
    right: int = 8,
):
    legend_cfg = (
        dict(
            orientation="v",
            yanchor="middle",
            y=0.5,
            xanchor="left",
            x=0.96,
            title=None,
            font=dict(size=9.5, color="#475569"),
            itemwidth=30,
        )
        if legend_side == "right"
        else dict(
            orientation="h",
            yanchor="bottom",
            y=1.01,
            xanchor="right",
            x=1.0,
            title=None,
            font=dict(size=9.5, color="#475569"),
        )
    )
    fig.update_layout(
        height=height,
        margin=dict(l=left, r=right, t=top, b=bottom),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=show_legend,
        font=dict(family="Inter, system-ui, -apple-system, sans-serif", size=10, color="#334155"),
        legend=legend_cfg,
        hoverlabel=dict(
            bgcolor="#0F172A",
            font_size=11,
            font_color="#F8FAFC",
            bordercolor="#334155",
        ),
    )
    return fig


def _style_cartesian_axes(fig, x_grid: bool = False, y_grid: bool = True):
    fig.update_xaxes(
        showgrid=x_grid,
        gridcolor=GRID_COLOR,
        gridwidth=1,
        griddash="dot",
        zeroline=False,
        showline=False,
        tickfont=AXIS_FONT,
    )
    fig.update_yaxes(
        showgrid=y_grid,
        gridcolor=GRID_COLOR,
        gridwidth=1,
        griddash="dot",
        zeroline=False,
        showline=False,
        tickfont=AXIS_FONT,
    )


def _time_tickformat(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "%H:%M"
    span_hours = (frame["Waktu"].max() - frame["Waktu"].min()).total_seconds() / 3600.0
    return "%H:%M" if span_hours <= 36 else "%d %b"


def chart_frame(model):
    labels = {item["site"]["id"]: item["label"] for item in model["snapshots"]}
    urls = {item["site"]["id"]: (item["site"].get("url") or "-").strip() for item in model["snapshots"]}
    rows = []
    for row in model["history"]:
        if row.get("status") not in {"ONLINE", "SLOW", "ERROR"}:
            continue
        state = (
            "Bermasalah"
            if row["status"] == "ERROR" or row.get("workflow_status") == "FAIL"
            else "Lambat"
            if row["status"] == "SLOW"
            else "Normal"
        )
        rows.append({
            "Waktu": row["_time"].replace(tzinfo=None),
            "Website": labels[row["website_id"]],
            "URL": urls[row["website_id"]],
            "Kondisi": state,
            "Status HTTP": row.get("status"),
            "Kode HTTP": row.get("http_status"),
            "Respons (dtk)": row.get("response_time"),
            "Page Load (dtk)": row.get("page_load_time"),
            "Alur pengguna": row.get("workflow_status") or "SKIPPED",
        })
    return pd.DataFrame(rows)


def _choose_bucket_rule(frame: pd.DataFrame) -> tuple[str, str]:
    if frame.empty:
        return "15min", "15m"
    span_seconds = (frame["Waktu"].max() - frame["Waktu"].min()).total_seconds()
    span_hours = span_seconds / 3600.0
    if span_hours <= 1.5:
        return "5min", "5m"
    if span_hours <= 8:
        return "15min", "15m"
    if span_hours <= 36:
        return "1h", "1j"
    if span_hours <= 240:
        return "4h", "4j"
    return "1D", "1hr"


# =========================================================
# 9 EXECUTIVE BENTO CHARTS (ZERO-SCROLL 3x3 GRID)
# =========================================================

def _chart_1_current_state_donut(model):
    with st.container(border=True):
        _card_header("01", "Kesehatan Layanan", "Status saat ini", "#059669", "rgba(16,185,129,0.12)")
        order = ["Normal", "Lambat", "Bermasalah", "Data terlambat", "Belum diperiksa"]
        short_labels = {
            "Normal": "Sehat",
            "Lambat": "Lambat",
            "Bermasalah": "Gangguan",
            "Data terlambat": "Terlambat",
            "Belum diperiksa": "Belum Cek",
        }
        items = [
            (short_labels[s], model["counts"].get(s, 0), STATE_COLORS[s], 0.04 if s == "Bermasalah" else 0.0)
            for s in order
            if model["counts"].get(s, 0) > 0
        ]
        if not items:
            st.caption("Belum ada data.")
            return

        healthy_pct = round(model["counts"].get("Normal", 0) / max(model["active_count"], 1) * 100)
        fig = go.Figure(go.Pie(
            labels=[i[0] for i in items],
            values=[i[1] for i in items],
            hole=0.68,
            pull=[i[3] for i in items],
            sort=False,
            direction="clockwise",
            marker=dict(
                colors=[i[2] for i in items],
                line=dict(color="#FFFFFF", width=2.5),
            ),
            textinfo="value",
            textfont=dict(size=10, color="#FFFFFF", weight="bold"),
            hovertemplate="<b>%{label}</b>: %{value} website (%{percent})<extra></extra>",
        ))
        fig.add_annotation(
            text=(
                f"<b style='font-size:15px;color:#0F172A'>{healthy_pct}%</b>"
                f"<br><span style='font-size:9px;color:#64748B'>{model['counts'].get('Normal', 0)}/{model['active_count']} Sehat</span>"
            ),
            showarrow=False, x=0.5, y=0.5,
        )
        _compact_layout(fig, legend_side="right", top=4, bottom=4, left=2, right=6)
        st.plotly_chart(fig, width="stretch", key="c1_state_donut", config={"displayModeBar": False})


def _chart_2_http_code_breakdown(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("02", "Klasifikasi Respons HTTP", "Kode status", "#4F46E5", "rgba(79,70,229,0.12)")
        if frame.empty:
            st.caption("Belum ada pemeriksaan.")
            return

        def _classify_code(code):
            if pd.isna(code):
                return "SSL/Timeout"
            c = int(code)
            if 200 <= c < 300:
                return "2xx OK"
            if 300 <= c < 400:
                return "3xx Redirect"
            if 400 <= c < 500:
                return "4xx Klien"
            return "5xx Server"

        cats = ["2xx OK", "3xx Redirect", "4xx Klien", "5xx Server", "SSL/Timeout"]
        colors = {
            "2xx OK": "#10B981",
            "3xx Redirect": "#6366F1",
            "4xx Klien": "#F59E0B",
            "5xx Server": "#F43F5E",
            "SSL/Timeout": "#FB7185",
        }
        counts = frame["Kode HTTP"].map(_classify_code).value_counts()
        df = pd.DataFrame([{"Kode": k, "Jumlah": int(counts.get(k, 0))} for k in cats if counts.get(k, 0) > 0])
        total_cnt = max(int(df["Jumlah"].sum()), 1)

        fig = go.Figure(go.Bar(
            x=df["Kode"],
            y=df["Jumlah"],
            marker=dict(
                color=[colors[k] for k in df["Kode"]],
                cornerradius=6,
            ),
            text=[f"{v}" for v in df["Jumlah"]],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=10, color="#334155", weight="bold"),
            customdata=[round(v / total_cnt * 100, 1) for v in df["Jumlah"]],
            hovertemplate="<b>%{x}</b><br>Jumlah: %{y} (%{customdata}%)<extra></extra>",
        ))
        max_y = max(int(df["Jumlah"].max()), 1)
        _style_cartesian_axes(fig, x_grid=False, y_grid=True)
        fig.update_yaxes(range=[0, max_y * 1.34], title=None, nticks=4)
        fig.update_xaxes(title=None, tickangle=0)
        _compact_layout(fig, show_legend=False, top=14, bottom=4, left=6, right=8)
        st.plotly_chart(fig, width="stretch", key="c2_http_codes", config={"displayModeBar": False})


def _chart_3_workflow_donut(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("03", "Simulasi Alur Browser", "Playwright E2E", "#7C3AED", "rgba(124,58,237,0.12)")
        if frame.empty:
            st.caption("Belum ada data.")
            return
        wf_counts = frame["Alur pengguna"].value_counts()
        order = [("PASS", "Berhasil", "#8B5CF6", 0.0), ("FAIL", "Gagal", "#F43F5E", 0.04), ("SKIPPED", "Lewati", "#CBD5E1", 0.0)]
        items = [(label, int(wf_counts.get(raw, 0)), col, pull) for raw, label, col, pull in order if wf_counts.get(raw, 0) > 0]
        if not items:
            st.caption("Belum diuji.")
            return
        total_tested = int(wf_counts.get("PASS", 0) + wf_counts.get("FAIL", 0))
        pass_pct = f"{wf_counts.get('PASS', 0) / total_tested * 100:.0f}%" if total_tested else "—"

        fig = go.Figure(go.Pie(
            labels=[i[0] for i in items],
            values=[i[1] for i in items],
            hole=0.68,
            pull=[i[3] for i in items],
            sort=False,
            direction="clockwise",
            marker=dict(
                colors=[i[2] for i in items],
                line=dict(color="#FFFFFF", width=2.5),
            ),
            textinfo="value",
            textfont=dict(size=10, color="#FFFFFF", weight="bold"),
            hovertemplate="<b>Alur %{label}</b>: %{value} uji (%{percent})<extra></extra>",
        ))
        fig.add_annotation(
            text=(
                f"<b style='font-size:15px;color:#0F172A'>{pass_pct}</b>"
                f"<br><span style='font-size:9px;color:#64748B'>E2E PASS</span>"
            ),
            showarrow=False, x=0.5, y=0.5,
        )
        _compact_layout(fig, legend_side="right", top=4, bottom=4, left=2, right=6)
        st.plotly_chart(fig, width="stretch", key="c3_workflow_donut", config={"displayModeBar": False})


def _chart_4_response_trend_agg(frame: pd.DataFrame):
    with st.container(border=True):
        rule, rule_label = _choose_bucket_rule(frame)
        _card_header("04", "Tren Waktu Respons", f"Avg & P95 / {rule_label}", "#0284C7", "rgba(14,165,233,0.12)")
        resp = frame.copy()
        resp["val"] = pd.to_numeric(resp["Respons (dtk)"], errors="coerce")
        resp = resp[resp["val"].ge(0) & resp["val"].lt(float("inf"))]
        if resp.empty:
            st.caption("Belum ada data respons.")
            return
        grouped = (
            resp.set_index("Waktu")["val"]
            .resample(rule)
            .agg(
                Avg="mean",
                P95=lambda s: s.quantile(0.95) if len(s) else None,
            )
            .dropna(subset=["Avg"])
            .reset_index()
        )
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=grouped["Waktu"], y=grouped["P95"].round(3),
            mode="lines+markers", name="P95",
            fill="tozeroy", fillcolor="rgba(245, 158, 11, 0.06)",
            line=dict(color="#F59E0B", width=1.8, dash="dot", shape="spline", smoothing=0.75),
            marker=dict(size=5, color="#F59E0B", line=dict(width=1.2, color="#FFFFFF")),
            hovertemplate="P95: <b>%{y:.2f}s</b><br>%{x|%d %b %H:%M}<extra></extra>",
        ))
        fig.add_trace(go.Scatter(
            x=grouped["Waktu"], y=grouped["Avg"].round(3),
            mode="lines+markers", name="Rata-rata",
            fill="tozeroy", fillcolor="rgba(79, 70, 229, 0.16)",
            line=dict(color="#4F46E5", width=2.4, shape="spline", smoothing=0.75),
            marker=dict(size=5.5, color="#4F46E5", line=dict(width=1.4, color="#FFFFFF")),
            hovertemplate="Rata-rata: <b>%{y:.2f}s</b><br>%{x|%d %b %H:%M}<extra></extra>",
        ))
        _style_cartesian_axes(fig, x_grid=False, y_grid=True)
        fig.update_yaxes(rangemode="tozero", title=None, ticksuffix="s", nticks=4)
        fig.update_xaxes(title=None, tickformat=_time_tickformat(resp), nticks=5)
        _compact_layout(fig, top=18, bottom=4, left=6, right=8)
        st.plotly_chart(fig, width="stretch", key="c4_resp_trend", config={"displayModeBar": False})


def _chart_5_incident_volume_trend(frame: pd.DataFrame):
    with st.container(border=True):
        rule, rule_label = _choose_bucket_rule(frame)
        _card_header("05", "Dinamika Pemeriksaan", f"Volume / {rule_label}", "#059669", "rgba(16,185,129,0.12)")
        if frame.empty:
            st.caption("Belum ada riwayat.")
            return
        grouped = (
            frame.set_index("Waktu")
            .groupby([pd.Grouper(freq=rule), "Kondisi"])
            .size()
            .reset_index(name="Jumlah")
        )
        grouped = grouped[grouped["Jumlah"] > 0]
        fig = go.Figure()
        for state_name, label_id in [("Normal", "Sehat"), ("Lambat", "Lambat"), ("Bermasalah", "Gangguan")]:
            sub = grouped[grouped["Kondisi"] == state_name]
            if sub.empty:
                continue
            fig.add_trace(go.Bar(
                x=sub["Waktu"],
                y=sub["Jumlah"],
                name=label_id,
                marker=dict(color=STATE_COLORS[state_name], cornerradius=4),
                hovertemplate=f"<b>{label_id}</b>: %{{y}} cek<br>%{{x|%d %b %H:%M}}<extra></extra>",
            ))
        fig.update_layout(barmode="stack", bargap=0.25)
        _style_cartesian_axes(fig, x_grid=False, y_grid=True)
        fig.update_yaxes(title=None, nticks=4)
        fig.update_xaxes(title=None, tickformat=_time_tickformat(frame), nticks=5)
        _compact_layout(fig, top=18, bottom=4, left=6, right=8)
        st.plotly_chart(fig, width="stretch", key="c5_incident_trend", config={"displayModeBar": False})


def _chart_6_latency_buckets(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("06", "Distribusi Kecepatan", "Bucket latensi", "#0D9488", "rgba(20,184,166,0.12)")
        resp = pd.to_numeric(frame["Respons (dtk)"], errors="coerce").dropna() if not frame.empty else pd.Series(dtype=float)
        resp = resp[resp.ge(0) & resp.lt(float("inf"))]
        if resp.empty:
            st.caption("Belum ada data durasi.")
            return
        bins = [-0.001, 0.5, 1.0, 3.0, 5.0, float("inf")]
        labels = ["<0.5s", "0.5–1s", "1–3s", "3–5s", ">5s"]
        palette = ["#10B981", "#14B8A6", "#6366F1", "#F59E0B", "#F43F5E"]
        bucketed = pd.cut(resp, bins=bins, labels=labels).value_counts().reindex(labels, fill_value=0)
        vals = [int(v) for v in bucketed.values]
        total_v = max(sum(vals), 1)

        fig = go.Figure(go.Bar(
            x=labels,
            y=vals,
            marker=dict(color=palette, cornerradius=6),
            text=[str(v) for v in vals],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=10, color="#334155", weight="bold"),
            customdata=[round(v / total_v * 100, 1) for v in vals],
            hovertemplate="Rentang <b>%{x}</b><br>%{y} pemeriksaan (%{customdata}%)<extra></extra>",
        ))
        _style_cartesian_axes(fig, x_grid=False, y_grid=True)
        fig.update_yaxes(range=[0, max(max(vals), 1) * 1.34], title=None, nticks=4)
        fig.update_xaxes(title=None, tickangle=0)
        _compact_layout(fig, show_legend=False, top=14, bottom=4, left=6, right=8)
        st.plotly_chart(fig, width="stretch", key="c6_latency_dist", config={"displayModeBar": False})


def _chart_7_top_slowest_sites(model):
    with st.container(border=True):
        _card_header("07", "Top 5 Respons Terlambat", "Rata-rata HTTP", "#D97706", "rgba(245,158,11,0.14)")
        rows = []
        for item in model["snapshots"]:
            avg = item["metrics"].get("avg_response")
            if avg is None:
                continue
            rows.append({
                "Label": short_name(item["label"], 16),
                "Website": item["label"],
                "URL": (item["site"].get("url") or "-").strip(),
                "Respons": float(avg),
                "Kondisi": item["state"] if item["state"] in STATE_COLORS else "Normal",
            })
        if not rows:
            st.caption("Belum ada data.")
            return
        df = pd.DataFrame(rows).sort_values("Respons", ascending=False).head(5).iloc[::-1]
        bar_colors = [
            "#F43F5E" if r["Kondisi"] == "Bermasalah"
            else "#F59E0B" if r["Kondisi"] == "Lambat" or r["Respons"] >= 3.0
            else "#0EA5E9"
            for _, r in df.iterrows()
        ]
        fig = go.Figure(go.Bar(
            x=df["Respons"],
            y=df["Label"],
            orientation="h",
            marker=dict(color=bar_colors, cornerradius=5),
            text=[f"{v:.2f}s" for v in df["Respons"]],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=9.5, color="#334155", weight="bold"),
            customdata=list(zip(df["Website"], df["URL"], df["Kondisi"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Rata-rata: <b>%{x:.2f}s</b> (%{customdata[2]})<extra></extra>",
        ))
        _style_cartesian_axes(fig, x_grid=True, y_grid=False)
        fig.update_xaxes(range=[0, max(float(df["Respons"].max()) * 1.34, 0.5)], title=None, ticksuffix="s", nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, show_legend=False, top=6, bottom=4, left=6, right=30)
        st.plotly_chart(fig, width="stretch", key="c7_top_slow", config={"displayModeBar": False})


def _chart_8_http_vs_pageload(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("08", "HTTP vs Muat Browser", "Top 5 beban penuh", "#6366F1", "rgba(99,102,241,0.12)")
        if frame.empty:
            st.caption("Belum ada data.")
            return
        tmp = frame.copy()
        tmp["http_s"] = pd.to_numeric(tmp["Respons (dtk)"], errors="coerce")
        tmp["load_s"] = pd.to_numeric(tmp["Page Load (dtk)"], errors="coerce")
        agg = (
            tmp.groupby(["Website", "URL"], as_index=False)
            .agg(HTTP=("http_s", "mean"), PageLoad=("load_s", "mean"))
            .dropna(subset=["HTTP", "PageLoad"], how="all")
        )
        if agg.empty:
            st.caption("Belum ada data load.")
            return
        agg["SortKey"] = agg[["PageLoad", "HTTP"]].max(axis=1)
        agg = agg.sort_values("SortKey", ascending=False).head(5).iloc[::-1]
        agg["Label"] = agg["Website"].map(lambda s: short_name(s, 16))

        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=agg["Label"], x=agg["HTTP"].fillna(0).round(2),
            name="HTTP", orientation="h",
            marker=dict(color="#38BDF8", cornerradius=4),
            customdata=list(zip(agg["Website"], agg["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>HTTP: <b>%{x:.2f}s</b><extra></extra>",
        ))
        fig.add_trace(go.Bar(
            y=agg["Label"], x=agg["PageLoad"].fillna(0).round(2),
            name="Browser", orientation="h",
            marker=dict(color="#6366F1", cornerradius=4),
            customdata=list(zip(agg["Website"], agg["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Browser Load: <b>%{x:.2f}s</b><extra></extra>",
        ))
        fig.update_layout(barmode="group", bargap=0.22)
        _style_cartesian_axes(fig, x_grid=True, y_grid=False)
        fig.update_xaxes(title=None, ticksuffix="s", nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, top=18, bottom=4, left=6, right=10)
        st.plotly_chart(fig, width="stretch", key="c8_http_vs_load", config={"displayModeBar": False})


def _chart_9_top_errors_by_site(model):
    with st.container(border=True):
        _card_header("09", "Top 5 Insiden Website", "Gagal HTTP & Alur", "#E11D48", "rgba(244,63,94,0.12)")
        rows = []
        for item in model["snapshots"]:
            m = item["metrics"]
            http_err = int(m.get("errors", 0))
            wf_err = int(m.get("workflow_fail", 0))
            if http_err + wf_err > 0:
                rows.append({
                    "Label": short_name(item["label"], 16),
                    "Website": item["label"],
                    "URL": (item["site"].get("url") or "-").strip(),
                    "HTTP": http_err,
                    "Alur": wf_err,
                    "Total": http_err + wf_err,
                })
        if not rows:
            fig = go.Figure(go.Indicator(
                mode="number",
                value=0,
                number={"font": {"size": 32, "color": "#10B981"}},
                title={"text": "Zero Incident · Semua Terkendali", "font": {"size": 11, "color": "#64748B"}},
            ))
            _compact_layout(fig, show_legend=False, top=14, bottom=6)
            st.plotly_chart(fig, width="stretch", key="c9_zero_errors", config={"displayModeBar": False})
            return

        df = pd.DataFrame(rows).sort_values("Total", ascending=False).head(5).iloc[::-1]
        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=df["Label"], x=df["HTTP"], name="HTTP",
            orientation="h",
            marker=dict(color="#F43F5E", cornerradius=4),
            customdata=list(zip(df["Website"], df["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Gagal HTTP: <b>%{x}x</b><extra></extra>",
        ))
        fig.add_trace(go.Bar(
            y=df["Label"], x=df["Alur"], name="Alur",
            orientation="h",
            marker=dict(color="#FB923C", cornerradius=4),
            text=[f" {tot}x" for tot in df["Total"]],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=9.5, color="#334155", weight="bold"),
            customdata=list(zip(df["Website"], df["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Gagal Alur: <b>%{x}x</b><extra></extra>",
        ))
        fig.update_layout(barmode="stack", bargap=0.25)
        _style_cartesian_axes(fig, x_grid=True, y_grid=False)
        fig.update_xaxes(range=[0, max(int(df["Total"].max()) * 1.25, 2)], title=None, nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, top=18, bottom=4, left=6, right=26)
        st.plotly_chart(fig, width="stretch", key="c9_top_errors", config={"displayModeBar": False})


def render_charts(model):
    frame = chart_frame(model)
    r1c1, r1c2, r1c3 = st.columns(3, gap="small")
    with r1c1:
        _chart_1_current_state_donut(model)
    with r1c2:
        _chart_2_http_code_breakdown(frame)
    with r1c3:
        _chart_3_workflow_donut(frame)

    r2c1, r2c2, r2c3 = st.columns(3, gap="small")
    with r2c1:
        _chart_4_response_trend_agg(frame)
    with r2c2:
        _chart_5_incident_volume_trend(frame)
    with r2c3:
        _chart_6_latency_buckets(frame)

    r3c1, r3c2, r3c3 = st.columns(3, gap="small")
    with r3c1:
        _chart_7_top_slowest_sites(model)
    with r3c2:
        _chart_8_http_vs_pageload(frame)
    with r3c3:
        _chart_9_top_errors_by_site(model)


# =========================================================
# COMPACT PRIORITY CARDS, COMPARISON TABLE & DETAILS
# =========================================================

def _render_priority_card(item):
    site_url = (item["site"].get("url") or "").strip()
    row = item["latest"]
    badge = STATE_BADGES.get(item["state"], item["state"])

    with st.container(border=True):
        title_col, status_col = st.columns([3, 1.2])
        title_col.markdown(f"**{item['label']}**")
        status_col.markdown(f"**{badge}**")

        if site_url:
            st.markdown(f"🌐 **URL:** [{site_url}]({site_url})")
            final_url = (row.get("final_url") or "").strip() if row else ""
            if final_url and final_url.rstrip("/") != site_url.rstrip("/"):
                st.caption(f"↪ Redirect: {final_url}")

        if row:
            http_info = row.get("http_status") or "Error/Timeout"
            resp_info = seconds(row.get("response_time"))
            wf_info = row.get("workflow_status") or "—"
            st.caption(
                f"HTTP: **{http_info}** · Respons: **{resp_info}** · "
                f"Workflow: **{wf_info}** · Cek: {age_label(item['age_seconds'])}"
            )
        st.caption(f"{finding(item)} — **Tindak lanjut:** {item['recommendation']}")


def render_priorities(model):
    priorities = [item for item in model["snapshots"] if item["state"] != "Normal"]
    if not priorities:
        st.success("Seluruh website aktif berada dalam kondisi Normal. Tidak ada tindak lanjut mendesak.", icon="✅")
        return

    urgent = [item for item in priorities if item["state"] in {"Bermasalah", "Lambat"}]
    others = [item for item in priorities if item["state"] not in {"Bermasalah", "Lambat"}]

    if urgent:
        for idx in range(0, len(urgent), 2):
            cols = st.columns(2, gap="small")
            for col_idx, item in enumerate(urgent[idx : idx + 2]):
                with cols[col_idx]:
                    _render_priority_card(item)

    if others:
        rows = [
            {
                "Website": item["label"],
                "URL": (item["site"].get("url") or "").strip(),
                "Status": item["state"],
                "Pemeriksaan Terakhir": age_label(item["age_seconds"]),
                "Tindak Lanjut": item["recommendation"],
            }
            for item in others
        ]
        if urgent:
            st.caption(f"Website lainnya dengan status Data terlambat / Belum diperiksa ({len(others)}):")
        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            width="stretch",
            column_config={"URL": st.column_config.LinkColumn("Alamat URL", width="medium")},
        )


def render_site_table(model):
    rows = []
    for item in model["snapshots"]:
        metrics = item["metrics"]
        rows.append({
            "Website": item["label"],
            "URL": (item["site"].get("url") or "").strip(),
            "Kondisi": item["state"],
            "Akses Berhasil (%)": metrics["access_success_rate"],
            "Rata-rata Respons (s)": metrics["avg_response"],
            "Gagal HTTP": metrics["errors"],
            "Gagal Alur": metrics["workflow_fail"],
            "Pemeriksaan": metrics["total_checks"],
            "Terakhir Cek": age_label(item["age_seconds"]),
        })
    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
        column_config={
            "Website": st.column_config.TextColumn(width="medium"),
            "URL": st.column_config.LinkColumn("Alamat URL", width="medium"),
            "Akses Berhasil (%)": st.column_config.NumberColumn(format="%.1f%%"),
            "Rata-rata Respons (s)": st.column_config.NumberColumn(format="%.2f"),
        },
    )


def render_details(model):
    st.caption(
        "**Akses berhasil** = (ONLINE + SLOW) ÷ seluruh pemeriksaan HTTP · "
        "**Alur berhasil** = PASS ÷ (PASS + FAIL) · Data demo dikecualikan."
    )
    if model["invalid_timestamps"]:
        st.warning(f"{model['invalid_timestamps']} catatan diabaikan karena timestamp tidak valid.")
    for item in model["snapshots"]:
        row = item["latest"]
        if not row:
            continue
        site_url = (item["site"].get("url") or "").strip()
        with st.expander(f"{STATE_BADGES.get(item['state'], item['state'])} · {item['label']} ({short_host(site_url)})"):
            if site_url:
                st.markdown(f"🌐 **URL:** [{site_url}]({site_url})")
            st.write(
                f"HTTP: `{row.get('http_status') or 'Tidak ada respons'}` · "
                f"Status: `{row.get('status')}` · "
                f"Respons: `{seconds(row.get('response_time'))}` · "
                f"Workflow: `{row.get('workflow_status') or 'Tidak diuji'}` · "
                f"Waktu: {timestamp(row['_time'])}"
            )
            st.caption(row.get("message") or "Tidak ada keterangan HTTP.")
            if row.get("workflow_message"):
                st.caption(f"Workflow: {row['workflow_message']}")
            steps = row.get("workflow_steps") or []
            if isinstance(steps, str):
                try:
                    steps = json.loads(steps)
                except (ValueError, TypeError):
                    steps = []
            if isinstance(steps, list) and steps:
                st.dataframe(pd.DataFrame(steps), hide_index=True, width="stretch")


@st.fragment(run_every="30s")
def render_dashboard():
    cfg = load_app_config()
    websites = load_websites()
    active_sites = [site for site in websites if site.get("enabled", True)]
    interval = int(cfg.get("monitoring_interval", 300))

    if not active_sites:
        st.info("Belum ada website aktif. Tambahkan atau aktifkan website melalui menu Kelola Website.")
        return

    # Baris kontrol eksekutif ultra-ringkas
    t_col, p_col, s_col, r_col = st.columns([1.45, 0.9, 1.95, 0.42], vertical_alignment="center", gap="small")
    period = p_col.selectbox(
        "Periode analisis",
        list(PERIODS),
        index=1,
        key="dashboard_metrics_period",
        label_visibility="collapsed",
    )
    site_map = {site["id"]: site for site in active_sites}
    selected_ids = s_col.multiselect(
        "Fokus website",
        list(site_map),
        format_func=lambda value: f"{site_map[value]['name']} ({short_host(site_map[value].get('url', ''))})",
        placeholder=f"Semua website aktif ({len(active_sites)})",
        key="dashboard_sites",
        label_visibility="collapsed",
    )
    r_col.button("↻", key="dashboard_refresh", width="stretch", help="Perbarui data sekarang")

    selected_sites = [site for site in active_sites if not selected_ids or site["id"] in selected_ids]
    history = get_history()
    model = build_insights(selected_sites, history, hours=PERIODS[period], interval_seconds=interval)

    counts = model["counts"]
    attention = model["attention_count"]
    current_m = model["metrics"]

    t_col.markdown(
        f'<div class="exec-topbar">'
        f'<span class="exec-title">Executive Overview</span>'
        f'<span class="live-badge"><span class="live-dot"></span>LIVE</span>'
        f'<span class="exec-time">{timestamp(model["latest_time"])}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Strip 6 KPI beraksen warna semantik
    action_accent = "#F43F5E" if attention > 0 else "#10B981"
    action_text = "#E11D48" if attention > 0 else "#059669"
    kpi_items = [
        ("🟢 Layanan Sehat", f"{counts['Normal']}/{model['active_count']}", "#10B981", "#059669"),
        ("🚨 Perlu Tindakan", str(attention), action_accent, action_text),
        ("🌐 Akses HTTP", percent(current_m["access_success_rate"]), "#4F46E5", "#3730A3"),
        ("⚡ Avg Respons", seconds(current_m["avg_response"]), "#0EA5E9", "#0369A1"),
        ("⏱️ Rasio Lambat", percent(current_m["slow_rate"]), "#F59E0B", "#B45309"),
        ("🧭 Browser PASS", percent(current_m["workflow_success_rate"]), "#8B5CF6", "#6D28D9"),
    ]
    pills_html = "".join(
        f'<div class="kpi-pill" style="--kpi-accent:{accent};--kpi-color:{fg}">'
        f'<span class="kpi-pill-label">{label}</span>'
        f'<span class="kpi-pill-val">{val}</span>'
        f'</div>'
        for label, val, accent, fg in kpi_items
    )
    st.markdown(f'<div class="kpi-strip">{pills_html}</div>', unsafe_allow_html=True)

    # Grid Bento 3x3 (9 Chart tampil penuh dalam 1 layar tanpa scroll)
    render_charts(model)

    # Detail & Tindak lanjut tetap tersedia rapi di bawah
    with st.expander(
        f"🚨 Prioritas Tindak Lanjut ({sum(1 for i in model['snapshots'] if i['state'] != 'Normal')}) · "
        f"📋 Perbandingan & Detail ({len(model['snapshots'])} Website)",
        expanded=False,
    ):
        tab_prio, tab_table, tab_detail = st.tabs([
            "🚨 Prioritas Tindak Lanjut",
            "📋 Perbandingan Website",
            "🔍 Detail Pemeriksaan",
        ])
        with tab_prio:
            render_priorities(model)
        with tab_table:
            render_site_table(model)
        with tab_detail:
            render_details(model)
