"""Zero-scroll compact executive monitoring dashboard with a 3x3 9-chart grid."""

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


STATE_COLORS = {
    "Normal": "#16805D",
    "Lambat": "#D97706",
    "Bermasalah": "#DC2626",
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


def short_name(name: str, limit: int = 16) -> str:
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


def _card_header(title: str, subtitle: str):
    st.markdown(
        f'<div class="chart-card-head">'
        f'<span class="chart-card-title">{html.escape(title)}</span>'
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
            x=0.98,
            title=None,
            font=dict(size=9.5),
            itemwidth=30,
        )
        if legend_side == "right"
        else dict(
            orientation="h",
            yanchor="bottom",
            y=1.0,
            xanchor="right",
            x=1.0,
            title=None,
            font=dict(size=9.5),
        )
    )
    fig.update_layout(
        height=height,
        margin=dict(l=left, r=right, t=top, b=bottom),
        showlegend=show_legend,
        font=dict(size=10),
        legend=legend_cfg,
    )
    return fig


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
# 9 COMPACT CHARTS (ZERO-SCROLL 3x3 GRID)
# =========================================================

def _chart_1_current_state_donut(model):
    with st.container(border=True):
        _card_header("1. Kondisi Website", "Status terkini")
        order = ["Normal", "Lambat", "Bermasalah", "Data terlambat", "Belum diperiksa"]
        short_labels = {
            "Normal": "Normal",
            "Lambat": "Lambat",
            "Bermasalah": "Error",
            "Data terlambat": "Terlambat",
            "Belum diperiksa": "Belum Cek",
        }
        color_map = {short_labels[k]: v for k, v in STATE_COLORS.items()}
        data = [
            {"Status": short_labels[s], "Jumlah": model["counts"].get(s, 0)}
            for s in order
            if model["counts"].get(s, 0) > 0
        ]
        if not data:
            st.caption("Belum ada data.")
            return
        df = pd.DataFrame(data)
        fig = px.pie(
            df, names="Status", values="Jumlah", hole=0.58,
            color="Status", color_discrete_map=color_map,
        )
        fig.update_traces(textinfo="value", textfont_size=10)
        fig.add_annotation(
            text=f"<b>{model['counts'].get('Normal', 0)}/{model['active_count']}</b>",
            showarrow=False, x=0.5, y=0.5, font=dict(size=12),
        )
        _compact_layout(fig, legend_side="right", top=4, bottom=4, left=2, right=4)
        st.plotly_chart(fig, width="stretch", key="c1_state_donut", config={"displayModeBar": False})


def _chart_2_http_code_breakdown(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("2. Kode Respons HTTP", "Klasifikasi status")
        if frame.empty:
            st.caption("Belum ada pemeriksaan.")
            return

        def _classify_code(code):
            if pd.isna(code):
                return "SSL/Err"
            c = int(code)
            if 200 <= c < 300:
                return "2xx"
            if 300 <= c < 400:
                return "3xx"
            if 400 <= c < 500:
                return "4xx"
            return "5xx"

        cats = ["2xx", "3xx", "4xx", "5xx", "SSL/Err"]
        colors = {
            "2xx": "#16805D",
            "3xx": "#2563EB",
            "4xx": "#D97706",
            "5xx": "#DC2626",
            "SSL/Err": "#991B1B",
        }
        counts = frame["Kode HTTP"].map(_classify_code).value_counts()
        df = pd.DataFrame([{"Kode": k, "Jumlah": int(counts.get(k, 0))} for k in cats if counts.get(k, 0) > 0])
        fig = px.bar(
            df, x="Kode", y="Jumlah", color="Kode",
            text="Jumlah", color_discrete_map=colors,
        )
        fig.update_traces(textposition="outside", cliponaxis=False, textfont_size=10)
        max_y = max(int(df["Jumlah"].max()), 1)
        fig.update_yaxes(range=[0, max_y * 1.32], title=None, nticks=4)
        fig.update_xaxes(title=None, tickangle=0)
        _compact_layout(fig, show_legend=False, top=12, bottom=4)
        st.plotly_chart(fig, width="stretch", key="c2_http_codes", config={"displayModeBar": False})


def _chart_3_workflow_donut(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("3. Alur Browser", "Simulasi Playwright")
        if frame.empty:
            st.caption("Belum ada data.")
            return
        wf_counts = frame["Alur pengguna"].value_counts()
        order = [("PASS", "PASS", "#16805D"), ("FAIL", "FAIL", "#DC2626"), ("SKIPPED", "SKIP", "#94A3B8")]
        rows = [{"Status": label, "Jumlah": int(wf_counts.get(raw, 0)), "Warna": col} for raw, label, col in order if wf_counts.get(raw, 0) > 0]
        if not rows:
            st.caption("Belum diuji.")
            return
        df = pd.DataFrame(rows)
        total_tested = int(wf_counts.get("PASS", 0) + wf_counts.get("FAIL", 0))
        pass_pct = f"{wf_counts.get('PASS', 0) / total_tested * 100:.0f}%" if total_tested else "—"
        fig = px.pie(
            df, names="Status", values="Jumlah", hole=0.58,
            color="Status",
            color_discrete_map={r["Status"]: r["Warna"] for r in rows},
        )
        fig.update_traces(textinfo="value", textfont_size=10)
        fig.add_annotation(
            text=f"<b>{pass_pct}</b>",
            showarrow=False, x=0.5, y=0.5, font=dict(size=12),
        )
        _compact_layout(fig, legend_side="right", top=4, bottom=4, left=2, right=4)
        st.plotly_chart(fig, width="stretch", key="c3_workflow_donut", config={"displayModeBar": False})


def _chart_4_response_trend_agg(frame: pd.DataFrame):
    with st.container(border=True):
        rule, rule_label = _choose_bucket_rule(frame)
        _card_header("4. Tren Respons (s)", f"Avg & P95 / {rule_label}")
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
            line=dict(color="#D97706", width=1.5, dash="dot"),
            marker=dict(size=4),
        ))
        fig.add_trace(go.Scatter(
            x=grouped["Waktu"], y=grouped["Avg"].round(3),
            mode="lines+markers", name="Avg",
            fill="tozeroy", fillcolor="rgba(37, 99, 235, 0.12)",
            line=dict(color="#2563EB", width=2),
            marker=dict(size=4),
        ))
        fig.update_yaxes(rangemode="tozero", title=None, nticks=4)
        fig.update_xaxes(title=None, nticks=5)
        _compact_layout(fig, top=18, bottom=4)
        st.plotly_chart(fig, width="stretch", key="c4_resp_trend", config={"displayModeBar": False})


def _chart_5_incident_volume_trend(frame: pd.DataFrame):
    with st.container(border=True):
        rule, rule_label = _choose_bucket_rule(frame)
        _card_header("5. Tren Pemeriksaan", f"Volume / {rule_label}")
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
        fig = px.bar(
            grouped, x="Waktu", y="Jumlah", color="Kondisi",
            color_discrete_map=STATE_COLORS,
            category_orders={"Kondisi": ["Normal", "Lambat", "Bermasalah"]},
        )
        fig.update_layout(barmode="stack")
        fig.update_yaxes(title=None, nticks=4)
        fig.update_xaxes(title=None, nticks=5)
        _compact_layout(fig, top=18, bottom=4)
        st.plotly_chart(fig, width="stretch", key="c5_incident_trend", config={"displayModeBar": False})


def _chart_6_latency_buckets(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("6. Sebaran Latensi", "Durasi HTTP")
        resp = pd.to_numeric(frame["Respons (dtk)"], errors="coerce").dropna() if not frame.empty else pd.Series(dtype=float)
        resp = resp[resp.ge(0) & resp.lt(float("inf"))]
        if resp.empty:
            st.caption("Belum ada data durasi.")
            return
        bins = [-0.001, 0.5, 1.0, 3.0, 5.0, float("inf")]
        labels = ["<0.5s", "0.5-1s", "1-3s", "3-5s", ">5s"]
        palette = ["#16805D", "#0D9488", "#2563EB", "#D97706", "#DC2626"]
        bucketed = pd.cut(resp, bins=bins, labels=labels).value_counts().reindex(labels, fill_value=0)
        df = pd.DataFrame({"Rentang": labels, "Jumlah": bucketed.values})
        fig = px.bar(
            df, x="Rentang", y="Jumlah", color="Rentang",
            text="Jumlah",
            color_discrete_map=dict(zip(labels, palette)),
        )
        fig.update_traces(textposition="outside", cliponaxis=False, textfont_size=10)
        fig.update_yaxes(range=[0, max(int(df["Jumlah"].max()), 1) * 1.32], title=None, nticks=4)
        fig.update_xaxes(title=None, tickangle=0)
        _compact_layout(fig, show_legend=False, top=12, bottom=4)
        st.plotly_chart(fig, width="stretch", key="c6_latency_dist", config={"displayModeBar": False})


def _chart_7_top_slowest_sites(model):
    with st.container(border=True):
        _card_header("7. Top 5 Terlambat", "Rata-rata HTTP (s)")
        rows = []
        for item in model["snapshots"]:
            avg = item["metrics"].get("avg_response")
            if avg is None:
                continue
            rows.append({
                "Label": short_name(item["label"], 15),
                "Website": item["label"],
                "URL": (item["site"].get("url") or "-").strip(),
                "Respons": float(avg),
                "Kondisi": item["state"] if item["state"] in STATE_COLORS else "Normal",
            })
        if not rows:
            st.caption("Belum ada data.")
            return
        df = pd.DataFrame(rows).sort_values("Respons", ascending=False).head(5).iloc[::-1]
        fig = px.bar(
            df, x="Respons", y="Label", orientation="h",
            color="Kondisi", color_discrete_map=STATE_COLORS,
            text=df["Respons"].map(lambda v: f"{v:.2f}s"),
            hover_data={"Website": True, "URL": True, "Label": False, "Respons": ":.2f"},
        )
        fig.update_traces(textposition="outside", cliponaxis=False, textfont_size=9.5)
        fig.update_xaxes(range=[0, max(float(df["Respons"].max()) * 1.32, 0.5)], title=None, nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, show_legend=False, top=6, bottom=4, right=28)
        st.plotly_chart(fig, width="stretch", key="c7_top_slow", config={"displayModeBar": False})


def _chart_8_http_vs_pageload(frame: pd.DataFrame):
    with st.container(border=True):
        _card_header("8. HTTP vs Browser Load", "Top 5 beban (s)")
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
        agg["Label"] = agg["Website"].map(lambda s: short_name(s, 15))

        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=agg["Label"], x=agg["HTTP"].fillna(0).round(2),
            name="HTTP", orientation="h", marker_color="#2563EB",
            customdata=list(zip(agg["Website"], agg["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>HTTP: %{x:.2f}s<extra></extra>",
        ))
        fig.add_trace(go.Bar(
            y=agg["Label"], x=agg["PageLoad"].fillna(0).round(2),
            name="Browser", orientation="h", marker_color="#7C3AED",
            customdata=list(zip(agg["Website"], agg["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Browser: %{x:.2f}s<extra></extra>",
        ))
        fig.update_layout(barmode="group")
        fig.update_xaxes(title=None, nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, top=18, bottom=4)
        st.plotly_chart(fig, width="stretch", key="c8_http_vs_load", config={"displayModeBar": False})


def _chart_9_top_errors_by_site(model):
    with st.container(border=True):
        _card_header("9. Top 5 Gangguan", "Gagal HTTP & Alur")
        rows = []
        for item in model["snapshots"]:
            m = item["metrics"]
            http_err = int(m.get("errors", 0))
            wf_err = int(m.get("workflow_fail", 0))
            if http_err + wf_err > 0:
                rows.append({
                    "Label": short_name(item["label"], 15),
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
                number={"font": {"size": 32, "color": "#16805D"}},
                title={"text": "0 Gangguan Tercatat", "font": {"size": 11}},
            ))
            _compact_layout(fig, show_legend=False, top=14, bottom=6)
            st.plotly_chart(fig, width="stretch", key="c9_zero_errors", config={"displayModeBar": False})
            return

        df = pd.DataFrame(rows).sort_values("Total", ascending=False).head(5).iloc[::-1]
        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=df["Label"], x=df["HTTP"], name="HTTP",
            orientation="h", marker_color="#DC2626",
            customdata=list(zip(df["Website"], df["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Gagal HTTP: %{x}<extra></extra>",
        ))
        fig.add_trace(go.Bar(
            y=df["Label"], x=df["Alur"], name="Alur",
            orientation="h", marker_color="#D97706",
            customdata=list(zip(df["Website"], df["URL"])),
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Gagal Alur: %{x}<extra></extra>",
        ))
        fig.update_layout(barmode="stack")
        fig.update_xaxes(title=None, nticks=4)
        fig.update_yaxes(title=None)
        _compact_layout(fig, top=18, bottom=4)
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

    # Baris kontrol ultra-ringkas tanpa label tinggi (hemat ruang vertikal)
    t_col, p_col, s_col, r_col = st.columns([1.25, 0.95, 2.1, 0.45], vertical_alignment="center", gap="small")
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
        f"**📊 Executive Dashboard** · <span style='font-size:0.76rem;opacity:0.72'>{timestamp(model['latest_time'])}</span>",
        unsafe_allow_html=True,
    )

    # Strip 6 KPI satu baris hemat tinggi (~34px)
    kpi_items = [
        ("Normal", f"{counts['Normal']}/{model['active_count']}"),
        ("Perlu Tindakan", str(attention)),
        ("Akses HTTP", percent(current_m["access_success_rate"])),
        ("Avg Respons", seconds(current_m["avg_response"])),
        ("Lambat", percent(current_m["slow_rate"])),
        ("Browser PASS", percent(current_m["workflow_success_rate"])),
    ]
    pills_html = "".join(
        f'<div class="kpi-pill"><span class="kpi-pill-label">{label}</span>'
        f'<span class="kpi-pill-val">{val}</span></div>'
        for label, val in kpi_items
    )
    st.markdown(f'<div class="kpi-strip">{pills_html}</div>', unsafe_allow_html=True)

    # Grid 3x3 (9 Chart langsung tampil penuh dalam 1 layar tanpa scroll)
    render_charts(model)

    # Detail & Tindak lanjut tetap tersedia di bawah lipatan layar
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
