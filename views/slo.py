"""Dedicated Service Level Objective (SLO) evaluation view and settings page."""

import pandas as pd
import streamlit as st

from analytics.slo import evaluate_slo
from config.settings import load_app_config, load_websites
from config.slo import DEFAULT_SLO, load_slo_settings, save_slo_settings
from database.db import get_history
from notifications.telegram_bot import send_test_message


def _load_policy_safe():
    try:
        return load_slo_settings(), None
    except (ValueError, TypeError, OSError) as exc:
        return DEFAULT_SLO.copy(), str(exc)


@st.fragment(run_every="30s")
def render_slo_page():
    websites = load_websites()
    active_sites = [site for site in websites if site.get("enabled", True)]
    policy, policy_error = _load_policy_safe()

    st.markdown("## Sasaran Layanan (SLO)")
    st.caption(
        "Evaluasi ketercapaian target keberhasilan akses HTTP setiap website aktif "
        "berdasarkan pemeriksaan nyata. Tampilan diperbarui otomatis setiap 30 detik."
    )

    if policy_error:
        st.error(
            f"Pengaturan SLO tidak dapat dibaca ({policy_error}). "
            "Menggunakan nilai bawaan sementara; simpan ulang melalui menu Pengaturan."
        )

    if not policy["enabled"]:
        st.info("Evaluasi SLO sedang dinonaktifkan. Aktifkan melalui menu **⚙️ Pengaturan**.")
        if st.button("⚙️ Buka Pengaturan SLO", key="btn_goto_settings_from_disabled"):
            st.session_state["active_menu"] = "⚙️ Pengaturan"
            st.rerun()
        return

    st.caption(
        f"Kebijakan aktif: Target akses berhasil ≥ **{policy['target_percent']:g}%** per website · "
        f"Periode **{policy['window_days']} hari terakhir** · "
        f"Minimal **{policy['minimum_checks']} pemeriksaan**."
    )

    if not active_sites:
        st.info("Belum ada website aktif. Tambahkan atau aktifkan website melalui menu **🖥️ Kelola Website**.")
        return

    site_col, status_col, refresh_col = st.columns([2, 1.3, 0.7], vertical_alignment="bottom")
    site_map = {site["id"]: site for site in active_sites}
    selected_ids = site_col.multiselect(
        "Fokus website",
        list(site_map),
        format_func=lambda value: site_map[value]["name"],
        placeholder="Semua website aktif",
        key="slo_page_sites",
        help="Kosongkan pilihan untuk menampilkan seluruh website aktif.",
    )
    status_filter = status_col.selectbox(
        "Filter status SLO",
        ["Semua Status", "Tercapai", "Di bawah target", "Data belum cukup"],
        key="slo_page_status_filter",
    )
    refresh_col.button("↻ Perbarui", key="slo_page_refresh", use_container_width=True)

    selected_sites = [
        site for site in active_sites
        if not selected_ids or site["id"] in selected_ids
    ]
    history = get_history()
    evaluation = evaluate_slo(selected_sites, history, policy)

    metric_cols = st.columns(4)
    metric_cols[0].metric("Target akses", f"{policy['target_percent']:g}%")
    metric_cols[1].metric("Website mencapai SLO", evaluation["met"])
    metric_cols[2].metric("Di bawah target SLO", evaluation["missed"])
    metric_cols[3].metric("Data SLO belum cukup", evaluation["insufficient"])

    filtered_results = [
        result for result in evaluation["results"]
        if status_filter == "Semua Status" or result["status"] == status_filter
    ]

    st.divider()
    st.markdown("### Rincian Evaluasi per Website")

    if not filtered_results:
        st.info("Tidak ada website yang sesuai dengan filter status SLO yang dipilih.")
    else:
        rows = [
            {
                "Website": result["website"],
                "Status SLO": result["status"],
                "Target (%)": result["target_percent"],
                "Akses berhasil (%)": result["actual_percent"],
                "Sisa toleransi kegagalan (%)": result["budget_remaining_percent"],
                "Pemeriksaan": result["total"],
                "Berhasil": result["good"],
                "Gagal diakses": result["bad"],
            }
            for result in filtered_results
        ]
        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            use_container_width=True,
            column_config={
                "Target (%)": st.column_config.NumberColumn(format="%.3f"),
                "Akses berhasil (%)": st.column_config.NumberColumn(format="%.3f"),
                "Sisa toleransi kegagalan (%)": st.column_config.NumberColumn(
                    format="%.1f",
                    help=(
                        "Sisa error budget: 100% berarti seluruh toleransi masih tersedia, "
                        "0% berarti toleransi habis atau terlampaui."
                    ),
                ),
            },
        )

    st.caption(
        "SLO memakai jumlah pemeriksaan nyata: (ONLINE + SLOW) ÷ seluruh pemeriksaan HTTP. "
        "Sisa toleransi kegagalan dihitung dari kegagalan yang diizinkan oleh target, bukan persentase akses gagal. "
        "Angka ini bukan durasi uptime; data demo tidak dihitung."
    )
    if (
        evaluation["first_time"] is not None
        and evaluation["first_time"] > evaluation["now"] - pd.Timedelta(days=policy["window_days"])
    ):
        st.caption(
            "Riwayat belum mencakup seluruh periode SLO. "
            "Penilaian bersifat sementara berdasarkan pemeriksaan yang tersedia."
        )


def render_settings_page():
    st.markdown("## Pengaturan")
    st.caption(
        "Kelola kebijakan Sasaran Layanan (SLO), uji notifikasi Telegram, "
        "dan lihat konfigurasi parameter monitoring aktif."
    )

    policy, policy_error = _load_policy_safe()
    if policy_error:
        st.error(
            f"Pengaturan SLO tidak dapat dibaca: {policy_error}. "
            "Simpan ulang formulir di bawah untuk memperbarui file pengaturan."
        )

    st.markdown("### 🎯 Pengaturan Sasaran Layanan (SLO)")
    st.caption("Pengaturan ini berlaku untuk seluruh website aktif dan semua pengguna dashboard.")

    with st.form("settings_slo_form"):
        enabled = st.checkbox(
            "Aktifkan evaluasi SLO",
            value=policy["enabled"],
            key="settings_slo_enabled",
        )
        target_col, window_col, minimum_col = st.columns(3)
        target = target_col.number_input(
            "Target keberhasilan akses (%)",
            min_value=1.0,
            max_value=100.0,
            value=float(policy["target_percent"]),
            step=0.1,
            format="%.3f",
            key="settings_slo_target",
        )
        window = window_col.selectbox(
            "Periode evaluasi SLO",
            [1, 7, 30],
            index=[1, 7, 30].index(policy["window_days"]) if policy["window_days"] in (1, 7, 30) else 2,
            format_func=lambda days: f"{days} hari terakhir",
            key="settings_slo_window",
        )
        minimum = minimum_col.number_input(
            "Minimal pemeriksaan per website",
            min_value=1,
            max_value=10000,
            value=int(policy["minimum_checks"]),
            step=1,
            key="settings_slo_minimum",
            help="Jika jumlah pemeriksaan belum cukup, website belum dinilai tercapai atau gagal.",
        )
        st.caption(
            "Nilai bawaan: target 99,9%, periode 30 hari, minimal 20 pemeriksaan. "
            "Sesuaikan dengan kesepakatan tingkat layanan organisasi Anda."
        )
        btn_col1, btn_col2 = st.columns([2, 1])
        saved = btn_col1.form_submit_button(
            "💾 Simpan Pengaturan SLO",
            type="primary",
            use_container_width=True,
        )
        reset_default = btn_col2.form_submit_button(
            "↺ Reset ke Default",
            use_container_width=True,
        )

    if saved:
        try:
            save_slo_settings(
                {
                    "enabled": enabled,
                    "target_percent": target,
                    "window_days": window,
                    "minimum_checks": int(minimum),
                }
            )
            st.success("Pengaturan SLO berhasil disimpan dan langsung diterapkan.")
        except (ValueError, OSError) as exc:
            st.error(f"Pengaturan SLO gagal disimpan: {exc}")

    if reset_default:
        try:
            save_slo_settings(DEFAULT_SLO.copy())
            st.success("Pengaturan SLO dikembalikan ke nilai default.")
            st.rerun()
        except (ValueError, OSError) as exc:
            st.error(f"Gagal mereset pengaturan SLO: {exc}")

    st.divider()
    st.markdown("### 📨 Notifikasi Telegram")
    st.caption(
        "Uji pengiriman pesan ke bot dan chat Telegram yang dikonfigurasi pada environment aplikasi."
    )

    cfg = load_app_config()
    telegram_active = bool(cfg.get("telegram_enabled", False))
    st.write(
        f"**Status fitur notifikasi:** {'Aktif' if telegram_active else 'Nonaktif'}"
    )

    if st.button("Tes Notifikasi Telegram", key="settings_btn_test_telegram"):
        try:
            success, message = send_test_message()
            if success:
                st.success(message)
            else:
                st.error(message)
        except Exception as exc:
            st.error(f"Gagal mengirim tes Telegram: {exc}")

    st.divider()
    st.markdown("### ⏱️ Parameter Sistem Monitoring")
    st.caption("Konfigurasi dasar worker dan batas pemeriksaan dari `config.json`.")

    param_cols = st.columns(3)
    param_cols[0].metric("Interval Worker", f"{cfg.get('monitoring_interval', 300)} dtk")
    param_cols[1].metric("Batas Timeout", f"{cfg.get('default_timeout', 15)} dtk")
    param_cols[2].metric("Ambang Lambat Default", f"{cfg.get('slow_threshold', 5)} dtk")
