"""Executive monitoring view, refreshed independently from management forms."""

import json

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.insights import build_insights
from analytics.slo import evaluate_slo
from config.slo import DEFAULT_SLO, load_slo_settings, save_slo_settings
from config.settings import load_app_config, load_websites
from database.db import get_history


STATE_COLORS = {
    "Normal": "#16805D",
    "Lambat": "#B36B00",
    "Bermasalah": "#D23B45",
}
PERIODS = {
    "1 jam terakhir": 1,
    "24 jam terakhir": 24,
    "7 hari terakhir": 168,
    "30 hari terakhir": 720,
    "Semua data": None,
}


def percent(value):
    return f"{value:.1f}%" if value is not None else "—"


def seconds(value):
    return f"{value:.2f} dtk" if value is not None else "—"


def timestamp(value):
    return value.strftime("%d %b %Y, %H:%M:%S WIB") if value else "Belum tersedia"


def age_label(value):
    if value is None:
        return "Belum pernah diperiksa"
    if value < 60:
        return "Kurang dari 1 menit lalu"
    if value < 3600:
        return f"{int(value // 60)} menit lalu"
    if value < 86400:
        return f"{int(value // 3600)} jam lalu"
    return f"{int(value // 86400)} hari lalu"


def metric_delta(current, previous, key, unit="poin"):
    if current.get(key) is None or previous.get(key) is None:
        return None
    return f"{current[key] - previous[key]:+.2f} {unit}"


def finding(item):
    row = item["latest"]
    if not row:
        return "Belum ada hasil pemeriksaan nyata untuk website ini."
    if item["state"] == "Data terlambat":
        return f"Hasil terakhir {age_label(item['age_seconds']).lower()}; kondisi saat ini belum terkonfirmasi."
    if row.get("status") == "ERROR":
        code = row.get("http_status")
        if isinstance(code, int) and code >= 500:
            return f"Halaman yang dipantau gagal diakses karena server mengembalikan kesalahan (HTTP {code})."
        return f"Halaman yang dipantau tidak dapat diakses (HTTP {code})." if code else "Website tidak berhasil diakses pada pemeriksaan terakhir."
    if row.get("workflow_status") == "FAIL":
        return "Website dapat diakses, tetapi simulasi alur pengguna gagal."
    if row.get("status") == "SLOW":
        threshold = item["site"].get("threshold_seconds", 5)
        return f"Respons {seconds(row.get('response_time'))}, melewati ambang {threshold:g} detik."
    return "Akses website dan pemeriksaan alur pengguna tidak melaporkan kegagalan."


def render_priorities(model):
    priorities = [item for item in model["snapshots"] if item["state"] != "Normal"]
    if not priorities:
        return
    st.markdown("### Prioritas tindak lanjut")
    for item in priorities:
        with st.container(border=True):
            title, status = st.columns([3, 1])
            title.markdown(f"**{item['label']}**")
            status.markdown(f"**{'🔴' if item['state'] == 'Bermasalah' else '🟠'} {item['state']}**")
            st.write(finding(item))
            st.markdown(f"**Tindak lanjut:** {item['recommendation']}")
            if item["state"] in {"Bermasalah", "Lambat"} and item["streak_count"]:
                st.caption(
                    f"Terlihat pada {item['streak_count']} pemeriksaan berturut-turut "
                    f"sejak {timestamp(item['observed_since'])}."
                )
            st.caption(f"Pemeriksaan terakhir: {timestamp(item['latest']['_time'] if item['latest'] else None)}")


def render_slo_panel(websites, history):
    st.markdown("### Sasaran layanan (SLO)")
    try:
        policy = load_slo_settings()
    except (ValueError, TypeError, OSError) as exc:
        st.error(f"Pengaturan SLO tidak dapat dibaca: {exc}. Simpan ulang melalui pengaturan di bawah.")
        policy = DEFAULT_SLO.copy()
    with st.expander("⚙️ Pengaturan SLO"):
        st.caption("Pengaturan ini berlaku untuk seluruh website aktif dan semua pengguna dashboard.")
        with st.form("dashboard_slo_settings"):
            enabled = st.checkbox("Aktifkan evaluasi SLO", value=policy["enabled"], key="slo_enabled")
            target_col, window_col, minimum_col = st.columns(3)
            target = target_col.number_input(
                "Target keberhasilan akses (%)", min_value=1.0, max_value=100.0,
                value=float(policy["target_percent"]), step=0.1, format="%.3f", key="slo_target",
            )
            window = window_col.selectbox(
                "Periode evaluasi SLO", [1, 7, 30],
                index=[1, 7, 30].index(policy["window_days"]),
                format_func=lambda days: f"{days} hari terakhir", key="slo_window",
            )
            minimum = minimum_col.number_input(
                "Minimal pemeriksaan per website", min_value=1, max_value=10000,
                value=policy["minimum_checks"], step=1, key="slo_minimum",
                help="Jika jumlah pemeriksaan belum cukup, website belum dinilai tercapai atau gagal.",
            )
            st.caption("Nilai awal: target 99,9%, periode 30 hari, minimal 20 pemeriksaan. Sesuaikan dengan kesepakatan layanan Anda.")
            saved = st.form_submit_button("Simpan pengaturan SLO", key="save_slo_settings")
        if saved:
            try:
                policy = save_slo_settings({
                    "enabled": enabled, "target_percent": target,
                    "window_days": window, "minimum_checks": int(minimum),
                })
                st.success("Pengaturan SLO tersimpan dan langsung diterapkan.")
            except (ValueError, OSError) as exc:
                st.error(f"Pengaturan SLO gagal disimpan: {exc}")
    if not policy["enabled"]:
        st.info("Evaluasi SLO dinonaktifkan. Aktifkan melalui Pengaturan SLO.")
        return
    st.caption(
        f"Target akses berhasil ≥ {policy['target_percent']:g}% per website · "
        f"{policy['window_days']} hari bergulir · Minimal {policy['minimum_checks']} pemeriksaan. "
        "Mengikuti Fokus website; periode SLO terpisah dari Periode analisis."
    )
    if not websites:
        st.info("Aktifkan website untuk mulai mengevaluasi SLO.")
        return
    evaluation = evaluate_slo(websites, history, policy)
    columns = st.columns(3)
    columns[0].metric("Website mencapai SLO", evaluation["met"])
    columns[1].metric("Di bawah target SLO", evaluation["missed"])
    columns[2].metric("Data SLO belum cukup", evaluation["insufficient"])
    rows = [{
        "Website": result["website"],
        "Status SLO": result["status"],
        "Target (%)": result["target_percent"],
        "Akses berhasil (%)": result["actual_percent"],
        "Sisa toleransi kegagalan (%)": result["budget_remaining_percent"],
        "Pemeriksaan": result["total"],
        "Gagal diakses": result["bad"],
    } for result in evaluation["results"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "Target (%)": st.column_config.NumberColumn(format="%.3f"),
        "Akses berhasil (%)": st.column_config.NumberColumn(format="%.3f"),
        "Sisa toleransi kegagalan (%)": st.column_config.NumberColumn(
            format="%.1f", help="Sisa error budget: 100% berarti seluruh toleransi masih tersedia, 0% berarti toleransi habis atau terlampaui.",
        ),
    })
    st.caption(
        "SLO memakai jumlah pemeriksaan nyata: (ONLINE + SLOW) ÷ seluruh pemeriksaan HTTP. "
        "Sisa toleransi kegagalan dihitung dari kegagalan yang diizinkan oleh target, bukan persentase akses gagal. "
        "Angka ini bukan durasi uptime; data demo tidak dihitung."
    )
    if evaluation["first_time"] is not None and evaluation["first_time"] > evaluation["now"] - pd.Timedelta(days=policy["window_days"]):
        st.caption("Riwayat belum mencakup seluruh periode SLO. Penilaian bersifat sementara berdasarkan pemeriksaan yang tersedia.")


def render_period_metrics(model):
    current, previous = model["metrics"], model["previous_metrics"]
    cols = st.columns(4)
    cols[0].metric(
        "Akses berhasil", percent(current["access_success_rate"]),
        delta=metric_delta(current, previous, "access_success_rate"),
        help="Persentase pemeriksaan HTTP berstatus ONLINE atau SLOW dari seluruh pemeriksaan HTTP. Ini berbasis sampel, bukan persentase waktu layanan aktif.",
    )
    cols[1].metric(
        "Rata-rata waktu respons", seconds(current["avg_response"]),
        delta=metric_delta(current, previous, "avg_response", "dtk"),
        delta_color="inverse",
        help="Rata-rata durasi request HTTP yang memiliki waktu respons valid, termasuk respons error. Angka lebih kecil lebih baik.",
    )
    cols[2].metric(
        "Pemeriksaan lambat", percent(current["slow_rate"]),
        delta=metric_delta(current, previous, "slow_rate"),
        delta_color="inverse",
        help="Jumlah status SLOW dibagi seluruh pemeriksaan HTTP. Ambang lambat mengikuti konfigurasi masing-masing website.",
    )
    cols[3].metric(
        "Alur pengguna berhasil", percent(current["workflow_success_rate"]),
        delta=metric_delta(current, previous, "workflow_success_rate"),
        help="Jumlah workflow PASS dibagi jumlah workflow PASS dan FAIL. Menilai apakah halaman/alur yang diuji dapat digunakan.",
    )
    comparison_note = "Seluruh riwayat tersedia digunakan; tidak ada perbandingan periode."
    if model["hours"] is not None:
        comparison_note = (
            f"Selisih dibandingkan {previous['total_checks']} pemeriksaan pada periode sebelumnya yang sama panjang."
            if model["previous_count"] else "Belum ada data periode sebelumnya sebagai pembanding."
        )
    st.caption(
        f"{current['total_checks']} pemeriksaan HTTP · {current['errors']} gagal diakses · "
        f"{current['workflow_total']} pengujian alur pengguna. {comparison_note}"
    )


def render_site_table(model):
    st.markdown("### Perbandingan website")
    st.caption("Kondisi memakai hasil terbaru; angka keberhasilan dan performa mengikuti periode yang dipilih.")
    rows = []
    for item in model["snapshots"]:
        metrics = item["metrics"]
        rows.append({
            "Website": item["label"],
            "Kondisi terkini": item["state"],
            "Akses berhasil (%)": metrics["access_success_rate"],
            "Respons rata-rata (dtk)": metrics["avg_response"],
            "Gagal diakses": metrics["errors"],
            "Alur gagal": metrics["workflow_fail"],
            "Jumlah pemeriksaan": metrics["total_checks"],
            "Pemeriksaan terakhir": age_label(item["age_seconds"]),
        })
    st.dataframe(
        pd.DataFrame(rows), width="stretch", hide_index=True,
        column_config={
            "Website": st.column_config.TextColumn(width="medium"),
            "Akses berhasil (%)": st.column_config.NumberColumn(format="%.1f%%"),
            "Respons rata-rata (dtk)": st.column_config.NumberColumn(format="%.2f"),
        },
    )


def chart_frame(model):
    labels = {item["site"]["id"]: item["label"] for item in model["snapshots"]}
    rows = []
    for row in model["history"]:
        if row.get("status") not in {"ONLINE", "SLOW", "ERROR"}:
            continue
        state = "Bermasalah" if row["status"] == "ERROR" or row.get("workflow_status") == "FAIL" else "Lambat" if row["status"] == "SLOW" else "Normal"
        rows.append({
            "Waktu": row["_time"].replace(tzinfo=None),
            "Website": labels[row["website_id"]],
            "Kondisi": state,
            "Respons (dtk)": row.get("response_time"),
            "HTTP": str(row.get("http_status") or "Tidak ada respons"),
            "Alur pengguna": row.get("workflow_status") or "Tidak diuji",
        })
    return pd.DataFrame(rows)


def render_charts(model):
    frame = chart_frame(model)
    if frame.empty:
        return
    trend, timeline = st.columns([1, 1])
    with trend:
        st.markdown("### Tren waktu respons")
        st.caption("Setiap titik adalah satu pemeriksaan. Lebih rendah berarti lebih cepat.")
        response_frame = frame.copy()
        response_frame["Respons (dtk)"] = pd.to_numeric(response_frame["Respons (dtk)"], errors="coerce")
        response_frame = response_frame[response_frame["Respons (dtk)"].ge(0) & response_frame["Respons (dtk)"].lt(float("inf"))]
        if response_frame.empty:
            st.info("Belum ada waktu respons yang dapat ditampilkan.")
        else:
            fig = px.scatter(
                response_frame, x="Waktu", y="Respons (dtk)", color="Website",
                hover_data=["HTTP", "Alur pengguna"],
                color_discrete_sequence=["#3874CB", "#A85C21", "#8463C4", "#16805D"],
            )
            fig.update_traces(marker=dict(size=9, opacity=0.8))
            fig.update_yaxes(rangemode="tozero")
            style_chart(fig)
            st.plotly_chart(fig, width="stretch", key="dashboard_response_trend")
    with timeline:
        st.markdown("### Kapan masalah terdeteksi?")
        st.caption("Titik merah mencakup kegagalan akses maupun alur pengguna.")
        fig = px.scatter(
            frame, x="Waktu", y="Website", color="Kondisi", symbol="Kondisi",
            color_discrete_map=STATE_COLORS,
            symbol_map={"Normal": "circle", "Lambat": "diamond", "Bermasalah": "x"},
            category_orders={"Kondisi": ["Normal", "Lambat", "Bermasalah"]},
            hover_data=["HTTP", "Alur pengguna", "Respons (dtk)"],
        )
        fig.update_traces(marker=dict(size=11))
        # Keep long site names in hover text so the plot still has a readable time axis.
        fig.update_yaxes(
            tickmode="array",
            tickvals=list(frame["Website"].unique()),
            ticktext=[name if len(name) <= 22 else name[:20] + "…" for name in frame["Website"].unique()],
            title=None,
        )
        style_chart(fig)
        st.plotly_chart(fig, width="stretch", key="dashboard_status_timeline")


def style_chart(fig):
    fig.update_layout(
        height=340, margin=dict(l=10, r=10, t=15, b=15),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None),
        xaxis_title="Waktu pemeriksaan (WIB)",
    )


def render_details(model):
    with st.expander("Detail pemeriksaan dan arti metrik"):
        st.markdown(
            "**Sumber:** hasil pemeriksaan nyata di database monitoring. Data demo tidak dihitung. "
            "Website nonaktif atau yang sudah dihapus tidak termasuk ringkasan.\n\n"
            "**Akses berhasil** = (ONLINE + SLOW) ÷ seluruh pemeriksaan HTTP. "
            "**Alur pengguna berhasil** = PASS ÷ (PASS + FAIL). "
            "Keduanya berbasis jumlah pemeriksaan, bukan durasi uptime.\n\n"
            f"**Data terlambat** berarti hasil terakhir lebih dari {model['freshness_seconds'] / 60:g} menit lalu. "
            "Status lama tidak memastikan kondisi website saat ini. Pemeriksaan manual dapat menambah jumlah sampel. "
            "Gangguan yang terlihat berturut-turut tidak membuktikan website terus-menerus gagal di antara pemeriksaan."
        )
        if model["invalid_timestamps"]:
            st.warning(f"{model['invalid_timestamps']} catatan diabaikan karena waktu tidak valid atau berada di masa depan.")
        for item in model["snapshots"]:
            row = item["latest"]
            if not row:
                continue
            st.markdown(f"**{item['label']} · pemeriksaan terbaru**")
            st.write(f"HTTP: {row.get('http_status') or 'Tidak ada respons'} · Status: {row.get('status')} · Workflow: {row.get('workflow_status') or 'Tidak diuji'}")
            st.caption(timestamp(row["_time"]))
            st.text(row.get("message") or "Tidak ada keterangan HTTP.")
            if row.get("workflow_message"):
                st.text(row["workflow_message"])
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
    st.markdown("## Ringkasan layanan")
    st.caption(
        f"{len(active_sites)} website aktif · {len(websites) - len(active_sites)} nonaktif · "
        f"Pemeriksaan berkala setiap {interval / 60:g} menit · Tampilan diperbarui otomatis setiap 30 detik"
    )
    if not active_sites:
        st.info("Belum ada website aktif. Tambahkan atau aktifkan website melalui tab Kelola Website.")
        render_slo_panel([], [])
        return

    period_col, sites_col, refresh_col = st.columns([1.2, 2, 0.8], vertical_alignment="bottom")
    period = period_col.selectbox("Periode analisis", list(PERIODS), index=1, key="dashboard_metrics_period")
    site_map = {site["id"]: site for site in active_sites}
    selected_ids = sites_col.multiselect(
        "Fokus website", list(site_map), format_func=lambda value: site_map[value]["name"],
        placeholder="Semua website aktif", key="dashboard_sites",
        help="Kosongkan pilihan untuk menampilkan seluruh website aktif.",
    )
    # Any button interaction reruns this fragment and reads fresh database rows.
    refresh_col.button("↻ Perbarui", key="dashboard_refresh", width="stretch")
    selected_sites = [site for site in active_sites if not selected_ids or site["id"] in selected_ids]
    history = get_history()
    model = build_insights(selected_sites, history, hours=PERIODS[period], interval_seconds=interval)
    counts = model["counts"]
    attention = model["attention_count"]
    unknown = counts["Data terlambat"] + counts["Belum diperiksa"]

    if attention:
        message = f"{attention} dari {model['active_count']} website perlu tindakan."
        if counts["Bermasalah"]:
            st.error(message + f" {counts['Bermasalah']} bermasalah pada pemeriksaan terbaru.", icon="🚨")
        else:
            st.warning(message + " Waktu respons melewati ambang yang ditetapkan.", icon="⚠️")
    elif unknown:
        st.warning(f"Kondisi {unknown} dari {model['active_count']} website belum dapat dipastikan. Periksa pembaruan data monitoring.", icon="⚠️")
    else:
        st.success(f"Seluruh {model['active_count']} website terpantau normal pada pemeriksaan terbaru.", icon="✅")
    st.caption(f"Hasil terbaru: {timestamp(model['latest_time'])}. Kondisi terkini tidak dibatasi oleh periode analisis.")

    current = st.columns(4)
    current[0].metric("Layanan normal", f"{counts['Normal']} / {model['active_count']}")
    current[1].metric("Perlu tindakan", attention, help="Website dengan kegagalan HTTP, kegagalan alur pengguna, atau respons lambat pada hasil terbaru yang masih segar.")
    current[2].metric("Data terlambat", counts["Data terlambat"], help=f"Hasil terakhir lebih dari {model['freshness_seconds'] / 60:g} menit lalu. Periksa worker sebelum menyimpulkan kondisi layanan.")
    current[3].metric("Belum diperiksa", counts["Belum diperiksa"])
    render_priorities(model)
    render_slo_panel(selected_sites, history)

    st.divider()
    st.markdown("### Kinerja pada periode terpilih")
    if not model["history"]:
        st.info("Belum ada hasil pemeriksaan nyata pada periode ini. Pilih periode lain atau jalankan pengecekan melalui kontrol monitoring.")
    else:
        first, last = model["history"][0]["_time"], model["history"][-1]["_time"]
        st.caption(f"Data tersedia: {timestamp(first)} s.d. {timestamp(last)}.")
        render_period_metrics(model)
        if PERIODS[period] is not None and model["first_time"] > model["now"] - pd.Timedelta(hours=PERIODS[period]):
            st.caption("Riwayat belum mencakup seluruh periode terpilih; nilai di atas hanya mewakili pemeriksaan yang tersedia.")
        render_charts(model)
    render_site_table(model)
    render_details(model)
