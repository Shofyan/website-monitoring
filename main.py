import json
import threading
import uuid
from io import BytesIO
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import load_app_config, load_websites, save_websites
from views.dashboard import render_dashboard
from views.slo import render_settings_page, render_slo_page
from analytics.insights import parse_check_time

from database.db import (
    get_history_website_names,
    query_history,
    init_db,
)
from monitoring.monitor import run_all_checks, run_single_check
from monitoring.performance import execute_http_load, valid_performance_url


# =========================================================
# KONFIGURASI HALAMAN
# =========================================================

st.set_page_config(
    page_title="Website Monitoring",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
cfg = load_app_config()


# =========================================================
# STYLE
# =========================================================

st.markdown(
    """
    <style>
    /* Executive Command Center Theme */
    .stApp {
        background: linear-gradient(180deg, #F8FAFC 0%, #F1F5F9 100%);
    }

    @media (prefers-color-scheme: dark) {
        .stApp {
            background: linear-gradient(180deg, #0B1120 0%, #0F172A 100%);
        }
    }

    header[data-testid="stHeader"] {
        height: 1.9rem;
        min-height: 1.9rem;
        background: transparent;
    }

    .block-container {
        padding-top: 0.45rem;
        padding-bottom: 0.8rem;
        padding-left: 1.25rem;
        padding-right: 1.25rem;
        max-width: 1780px;
    }

    [data-testid="stSidebar"] {
        border-right: 1px solid rgba(148, 163, 184, 0.22);
    }

    [data-testid="stSidebarHeader"] {
        height: 2.2rem;
        min-height: 2.2rem;
        padding-bottom: 0;
    }

    [data-testid="stSidebarUserContent"] {
        padding-top: 0.2rem;
        padding-bottom: 0.6rem;
    }

    [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        gap: 0.9rem;
    }

    [data-testid="stSidebar"] hr {
        margin: 0.3rem 0;
    }

    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        font-size: 1.1rem;
        line-height: 1.5;
        padding: 0.2rem 0 0.35rem 0;
        margin: 0;
    }

    [data-testid="stSidebar"] [data-testid="stRadio"] {
        margin-top: 0.9rem;
    }

    [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] {
        gap: 0.55rem;
    }

    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        line-height: 1.5;
    }

    /* Bento Grid Cards */
    section.main [data-testid="stVerticalBlock"] {
        gap: 0.38rem;
    }

    section.main [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 14px !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important;
        background: rgba(255, 255, 255, 0.92);
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04), 0 1px 2px rgba(15, 23, 42, 0.02);
        transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
    }

    section.main [data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: rgba(99, 102, 241, 0.38) !important;
        box-shadow: 0 6px 18px rgba(15, 23, 42, 0.07);
    }

    section.main [data-testid="stVerticalBlockBorderWrapper"] > div {
        padding: 0.42rem 0.65rem;
    }

    /* Executive Top Title & Live Badge */
    .exec-topbar {
        display: flex;
        align-items: center;
        gap: 0.55rem;
        flex-wrap: wrap;
    }

    .exec-title {
        font-size: 1.08rem;
        font-weight: 800;
        letter-spacing: -0.025em;
        color: #0F172A;
    }

    .live-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.32rem;
        padding: 0.14rem 0.52rem;
        border-radius: 999px;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.03em;
        background: rgba(16, 185, 129, 0.12);
        color: #059669;
        border: 1px solid rgba(16, 185, 129, 0.28);
    }

    .live-dot {
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: #10B981;
        box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.24);
    }

    .exec-time {
        font-size: 0.73rem;
        color: #64748B;
        font-weight: 500;
    }

    /* Color-Accented Executive KPI Strip */
    .kpi-strip {
        display: grid;
        grid-template-columns: repeat(6, minmax(0, 1fr));
        gap: 0.45rem;
        margin: 0.08rem 0 0.14rem 0;
    }

    .kpi-pill {
        position: relative;
        overflow: hidden;
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 11px;
        padding: 0.34rem 0.65rem 0.34rem 0.75rem;
        background: #FFFFFF;
        box-shadow: 0 1px 6px rgba(15, 23, 42, 0.035);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.35rem;
    }

    .kpi-pill::before {
        content: "";
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        width: 4px;
        border-radius: 4px 0 0 4px;
        background: var(--kpi-accent, #4F46E5);
    }

    .kpi-pill-label {
        font-size: 0.73rem;
        font-weight: 600;
        color: #475569;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    .kpi-pill-val {
        font-size: 0.98rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: var(--kpi-color, #0F172A);
        white-space: nowrap;
    }

    /* Bento Chart Header */
    .chart-card-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.4rem;
        margin: 0 0 0.08rem 0;
        line-height: 1.2;
    }

    .chart-card-left {
        display: inline-flex;
        align-items: center;
        gap: 0.38rem;
        min-width: 0;
    }

    .chart-badge {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 0.65rem;
        font-weight: 800;
        padding: 0.1rem 0.36rem;
        border-radius: 6px;
        background: var(--badge-bg, rgba(79, 70, 229, 0.10));
        color: var(--badge-fg, #4F46E5);
    }

    .chart-card-title {
        font-size: 0.81rem;
        font-weight: 750;
        color: #0F172A;
        margin: 0;
        white-space: nowrap;
    }

    .chart-card-sub {
        font-size: 0.68rem;
        font-weight: 500;
        color: #64748B;
        padding: 0.08rem 0.4rem;
        border-radius: 999px;
        background: rgba(148, 163, 184, 0.12);
        margin: 0;
        white-space: nowrap;
    }

    div[data-testid="stTabs"] button {
        font-weight: 600;
    }

    div[data-testid="stDataFrame"] {
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 10px;
        overflow: hidden;
    }

    .small-note {
        opacity: 0.68;
        font-size: 0.86rem;
    }

    div.stButton > button,
    div.stFormSubmitButton > button {
        border-radius: 9px;
        font-weight: 600;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# FUNGSI BANTU
# =========================================================

def valid_url(url: str) -> bool:
    """Memastikan URL menggunakan HTTP/HTTPS dan memiliki hostname."""
    try:
        parsed = urlparse(url.strip())
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.netloc)
            and "." in parsed.netloc
        )
    except Exception:
        return False


def as_float(value, default=None):
    try:
        if value is None or pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def display_seconds(value):
    number = as_float(value)
    return f"{number:.2f} s" if number is not None else "-"


def format_check_time(value):
    """Mengubah timestamp ISO menjadi format tanggal yang mudah dibaca."""
    if value is None or pd.isna(value):
        return "-"
    timestamp = parse_check_time(value)
    if timestamp is None:
        return str(value)
    return timestamp.strftime("%d %b %Y, %H:%M:%S")


def prepare_history_dataframe(rows):
    """Menyiapkan riwayat: terbaru di atas dan timestamp sudah diformat."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    if "checked_at" in df.columns:
        df["_sort_time"] = pd.to_datetime(df["checked_at"], errors="coerce", utc=True)
        df = df.sort_values("_sort_time", ascending=False, na_position="last")
        df["checked_at"] = df["checked_at"].apply(format_check_time)
        df = df.drop(columns=["_sort_time"])
    return df.reset_index(drop=True)


def create_excel_file(dataframe):
    """Membuat file Excel di memori tanpa menyimpan database ke disk."""
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Riwayat Monitoring")
        worksheet = writer.sheets["Riwayat Monitoring"]
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for column_cells in worksheet.columns:
            max_length = max(len(str(cell.value or "")) for cell in column_cells)
            worksheet.column_dimensions[column_cells[0].column_letter].width = min(max(max_length + 2, 12), 42)
    output.seek(0)
    return output.getvalue()


# =========================================================
# BACKGROUND MONITORING RUNNER
# =========================================================

MENU_ITEMS = [
    "📊 Dashboard",
    "🎯 Sasaran Layanan (SLO)",
    "🖥️ Kelola Website",
    "🧾 Riwayat Pengujian",
    "🧪 Uji Performa",
    "⚙️ Pengaturan",
]


def _get_monitoring_job() -> dict:
    if "monitoring_job" not in st.session_state:
        st.session_state["monitoring_job"] = {
            "lock": threading.Lock(),
            "running": False,
            "stop_requested": False,
            "stopped": False,
            "finished": False,
            "error": None,
            "results": [],
            "completed": 0,
            "total": 0,
            "current_website": "",
            "mode": "all",
            "stop_event": None,
        }
    return st.session_state["monitoring_job"]


def _start_monitoring_job(mode: str, website_id: str | None = None, total_count: int = 1, website_name: str = "") -> None:
    job = _get_monitoring_job()
    lock = job["lock"]
    with lock:
        if job["running"]:
            return
        stop_event = threading.Event()
        job["running"] = True
        job["stop_requested"] = False
        job["stopped"] = False
        job["finished"] = False
        job["error"] = None
        job["results"] = []
        job["completed"] = 0
        job["total"] = max(int(total_count), 1)
        job["current_website"] = website_name
        job["mode"] = mode
        job["stop_event"] = stop_event

    st.session_state.pop("monitoring_status_msg", None)

    def _worker():
        try:
            if mode == "all":
                def _on_progress(completed, total, site):
                    with lock:
                        job["completed"] = completed
                        job["total"] = max(total, 1)
                        job["current_website"] = site.get("name", "")

                results = run_all_checks(
                    stop_event=stop_event,
                    progress_callback=_on_progress,
                )
                with lock:
                    job["results"] = results
                    job["completed"] = len(results)
            else:
                result = run_single_check(website_id)
                with lock:
                    job["results"] = [result]
                    job["completed"] = 1
        except Exception as exc:
            with lock:
                job["error"] = str(exc)
        finally:
            with lock:
                job["stopped"] = stop_event.is_set()
                job["running"] = False
                job["finished"] = True

    threading.Thread(target=_worker, daemon=True).start()


# =========================================================
# SIDEBAR — MENU & KONTROL MONITORING
# =========================================================

monitoring_job = _get_monitoring_job()
with monitoring_job["lock"]:
    is_monitoring_running = bool(monitoring_job["running"])

with st.sidebar:
    st.markdown("### 🌐 Website Monitoring")

    if st.session_state.get("active_menu") not in MENU_ITEMS:
        st.session_state["active_menu"] = MENU_ITEMS[0]
    selected_menu = st.radio(
        "Menu",
        MENU_ITEMS,
        key="active_menu",
        label_visibility="collapsed",
    )

    st.divider()

    @st.fragment(run_every=1 if is_monitoring_running else None)
    def render_monitoring_controls():
        job = _get_monitoring_job()
        lock = job["lock"]
        with lock:
            running = job["running"]
            stop_requested = job["stop_requested"]
            finished = job["finished"]
            stopped = job["stopped"]
            error = job["error"]
            results = list(job["results"])
            completed = job["completed"]
            total = job["total"]
            current_website = job["current_website"]
            mode = job["mode"]
            stop_event = job["stop_event"]

        if finished and not running:
            with lock:
                job["finished"] = False

            if error:
                st.session_state["monitoring_status_msg"] = (
                    "error",
                    f"Monitoring gagal: {error}",
                )
            elif stopped:
                st.session_state["monitoring_status_msg"] = (
                    "warning",
                    f"Monitoring dihentikan. {len(results)} dari {total} website telah diperiksa.",
                )
            elif mode == "single" and results:
                single_result = results[0]
                st.session_state["last_single_result"] = single_result
                st.session_state["monitoring_status_msg"] = (
                    "success",
                    f"Pengecekan {single_result.get('website_name', 'website')} selesai.",
                )
            else:
                st.session_state["monitoring_status_msg"] = (
                    "success",
                    f"Pengecekan selesai. {len(results)} website diproses.",
                )
            st.rerun()

        interval = cfg.get("monitoring_interval", 300)
        st.markdown(f"**⚙️ Kontrol Monitoring** · <span style='font-size:0.75rem;opacity:0.65'>setiap {interval} dtk</span>", unsafe_allow_html=True)

        active_websites = [
            site for site in load_websites()
            if site.get("enabled", True)
        ]

        if st.button(
            "▶ Jalankan Semua Pengecekan",
            use_container_width=True,
            key="btn_run_all_monitoring",
            disabled=running or not active_websites,
        ):
            _start_monitoring_job(
                mode="all",
                total_count=len(active_websites),
                website_name=active_websites[0].get("name", "") if active_websites else "",
            )
            st.rerun()

        if running:
            progress_value = min(completed / max(total, 1), 1.0)
            st.progress(progress_value)
            if stop_requested:
                st.caption("Menghentikan monitoring setelah website saat ini selesai...")
            elif current_website:
                st.caption(f"Memeriksa ({completed}/{total}): {current_website}")
            else:
                st.caption("Memulai pemeriksaan website...")

            if st.button(
                "⏹ Stop Monitoring",
                type="primary",
                use_container_width=True,
                key="btn_stop_monitoring",
                disabled=stop_requested,
            ):
                if stop_event is not None:
                    stop_event.set()
                with lock:
                    job["stop_requested"] = True
                st.rerun(scope="fragment")

        status_msg = st.session_state.get("monitoring_status_msg")
        if status_msg and not running:
            level, text_msg = status_msg
            if level == "success":
                st.success(text_msg)
            elif level == "warning":
                st.warning(text_msg)
            else:
                st.error(text_msg)

        st.markdown("**🔎 Cek Website Tertentu**")

        if active_websites:
            website_options = {
                site["id"]: site["name"] for site in active_websites
            }

            selected_website_id = st.selectbox(
                "Pilih website",
                options=list(website_options.keys()),
                format_func=lambda site_id: website_options[site_id],
                key="single_website_selector",
                disabled=running,
                label_visibility="collapsed",
            )

            if st.button(
                "Periksa Website Terpilih",
                use_container_width=True,
                key="btn_run_single_monitoring",
                disabled=running,
            ):
                _start_monitoring_job(
                    mode="single",
                    website_id=selected_website_id,
                    total_count=1,
                    website_name=website_options[selected_website_id],
                )
                st.rerun()
        else:
            st.info("Belum ada website aktif.")

    render_monitoring_controls()

    st.caption("Worker tetap berjalan otomatis saat dashboard ditutup.")


# =========================================================
# DATA TERBARU
# =========================================================

registered_websites = load_websites()


# =========================================================
# HALAMAN UTAMA (DIKENDALIKAN MENU KIRI)
# =========================================================

# =========================================================
# MENU 1 — DASHBOARD
# =========================================================

if selected_menu == "📊 Dashboard":
    render_dashboard()


# =========================================================
# MENU 2 — SASARAN LAYANAN (SLO)
# =========================================================

elif selected_menu == "🎯 Sasaran Layanan (SLO)":
    render_slo_page()


# =========================================================
# TAB 2 — KELOLA WEBSITE
# =========================================================

elif selected_menu == "🖥️ Kelola Website":
    st.markdown("## Pengelolaan Website")
    st.caption(
        "Tambahkan website baru, ubah pengaturan, atau hapus website "
        "dari daftar pemantauan."
    )

    add_tab, edit_tab, delete_tab = st.tabs(
        ["➕ Tambah", "✏️ Edit", "🗑️ Hapus"]
    )

    with add_tab:
        st.markdown("### Tambahkan Website Baru")
        with st.form("add_website_form", clear_on_submit=True):
            new_name = st.text_input(
                "Nama Website",
                placeholder="Contoh: Website DPRD Kota Bogor",
            )
            new_url = st.text_input(
                "Alamat Website (URL)",
                placeholder="https://contoh.go.id",
            )
            new_threshold = st.number_input(
                "Batas respons lambat (detik)",
                min_value=0.1,
                max_value=300.0,
                value=5.0,
                step=0.5,
            )
            new_enabled = st.checkbox("Aktifkan monitoring", value=True)
            add_submit = st.form_submit_button(
                "Simpan Website",
                use_container_width=True,
            )

            if add_submit:
                if not new_name.strip():
                    st.error("Nama website harus diisi.")
                elif not valid_url(new_url):
                    st.error(
                        "URL tidak valid. Gunakan alamat yang diawali "
                        "http:// atau https://."
                    )
                else:
                    website_data = load_websites()
                    new_website = {
                        "id": "website_" + uuid.uuid4().hex[:12],
                        "name": new_name.strip(),
                        "url": new_url.strip(),
                        "enabled": new_enabled,
                        "threshold_seconds": float(new_threshold),
                        "workflow_enabled": True,
                        "workflow": [
                            {
                                "action": "open",
                                "url": new_url.strip(),
                                "wait_until": "load"
                            }
                        ],
                    }
                    website_data.append(new_website)
                    save_websites(website_data)
                    st.success(f"Website '{new_name}' berhasil ditambahkan.")
                    st.rerun()

    with edit_tab:
        st.markdown("### Ubah Pengaturan Website")
        current_websites = load_websites()

        if not current_websites:
            st.info("Belum ada website yang dapat diedit.")
        else:
            website_map = {
                site["id"]: site for site in current_websites
            }
            selected_edit_id = st.selectbox(
                "Pilih website",
                options=list(website_map.keys()),
                format_func=lambda site_id: website_map[site_id]["name"],
                key="edit_website_selector",
            )
            selected_site = website_map[selected_edit_id]

            with st.form("edit_website_form"):
                edit_name = st.text_input(
                    "Nama Website",
                    value=selected_site.get("name", ""),
                )
                edit_url = st.text_input(
                    "Alamat Website (URL)",
                    value=selected_site.get("url", ""),
                )
                edit_threshold = st.number_input(
                    "Batas respons lambat (detik)",
                    min_value=0.1,
                    max_value=300.0,
                    value=float(selected_site.get("threshold_seconds", 5)),
                    step=0.5,
                )
                edit_enabled = st.checkbox(
                    "Aktifkan monitoring",
                    value=selected_site.get("enabled", True),
                )
                edit_submit = st.form_submit_button(
                    "Simpan Perubahan",
                    use_container_width=True,
                )

                if edit_submit:
                    if not edit_name.strip():
                        st.error("Nama website harus diisi.")
                    elif not valid_url(edit_url):
                        st.error("URL website tidak valid.")
                    else:
                        updated_websites = load_websites()
                        clean_edit_url = edit_url.strip()
                        for site in updated_websites:
                            if site["id"] == selected_edit_id:
                                old_url = site.get("url", "")
                                site["name"] = edit_name.strip()
                                site["url"] = clean_edit_url
                                site["threshold_seconds"] = float(edit_threshold)
                                site["enabled"] = edit_enabled
                                workflow = site.get("workflow")
                                if (
                                    isinstance(workflow, list)
                                    and workflow
                                    and workflow[0].get("action") == "open"
                                    and workflow[0].get("url") in (old_url, "")
                                ):
                                    workflow[0]["url"] = clean_edit_url
                                break

                        save_websites(updated_websites)
                        st.success("Pengaturan website berhasil diperbarui.")
                        st.rerun()

    with delete_tab:
        st.markdown("### Hapus Website")
        current_websites = load_websites()

        if not current_websites:
            st.info("Belum ada website yang dapat dihapus.")
        else:
            website_map = {
                site["id"]: site for site in current_websites
            }
            selected_delete_id = st.selectbox(
                "Pilih website yang akan dihapus",
                options=list(website_map.keys()),
                format_func=lambda site_id: website_map[site_id]["name"],
                key="delete_website_selector",
            )
            selected_delete_site = website_map[selected_delete_id]
            st.warning(
                f"Website yang dipilih: **{selected_delete_site['name']}**"
            )

            with st.form("delete_website_form"):
                confirm_delete = st.checkbox(
                    "Saya yakin ingin menghapus website ini."
                )
                delete_submit = st.form_submit_button(
                    "Hapus Website",
                    use_container_width=True,
                )

                if delete_submit:
                    if not confirm_delete:
                        st.error("Centang konfirmasi sebelum menghapus.")
                    else:
                        updated_websites = [
                            site for site in load_websites()
                            if site["id"] != selected_delete_id
                        ]
                        save_websites(updated_websites)
                        st.success(
                            "Website berhasil dihapus dari daftar monitoring."
                        )
                        st.info(
                            "Riwayat monitoring sebelumnya tetap tersimpan "
                            "di database."
                        )
                        st.rerun()

    st.divider()
    st.markdown("### Daftar Website Terdaftar")

    registered_websites = load_websites()
    if registered_websites:
        website_table = []
        for site in registered_websites:
            website_table.append(
                {
                    "Nama Website": site.get("name", "-"),
                    "URL": site.get("url", "-"),
                    "Status": (
                        "Aktif" if site.get("enabled", True) else "Nonaktif"
                    ),
                    "Batas Respons (detik)": site.get(
                        "threshold_seconds", 5
                    ),
                }
            )

        st.dataframe(
            pd.DataFrame(website_table),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Batas Respons (detik)": st.column_config.NumberColumn(
                    format="%.1f"
                )
            },
        )
    else:
        st.info("Belum ada website terdaftar.")


# =========================================================
# TAB 3 — RIWAYAT PENGUJIAN
# =========================================================

elif selected_menu == "🧾 Riwayat Pengujian":
    st.markdown("## Riwayat Pengujian")
    st.caption(
        "Catatan hasil pemeriksaan sebelumnya untuk membantu "
        "menganalisis perubahan performa website."
    )

    today = datetime.now(ZoneInfo("Asia/Jakarta")).date()
    start_col, end_col, limit_col = st.columns([1, 1, 1])
    start_date = start_col.date_input(
        "Tanggal mulai", value=today - timedelta(days=6), key="history_start_date",
    )
    end_date = end_col.date_input(
        "Tanggal akhir", value=today, key="history_end_date",
        help="Termasuk seluruh hasil pemeriksaan pada tanggal akhir, berdasarkan WIB.",
    )
    history_limit = limit_col.selectbox(
        "Batas jumlah data", [25, 50, 100, 250, 500], index=2, key="history_limit",
    )
    filter_col1, filter_col2 = st.columns([2, 1])
    selected_history_website = filter_col1.selectbox(
        "Filter website", ["Semua Website", *get_history_website_names()], key="history_website_filter",
    )
    search_text = filter_col2.text_input(
        "Cari status / keterangan", placeholder="Contoh: ONLINE", key="history_search",
    )
    filtered_df = pd.DataFrame()
    matched_count = 0
    if start_date > end_date:
        st.error("Tanggal mulai harus sebelum atau sama dengan tanggal akhir.")
    else:
        history_rows, matched_count = query_history(
            start_date, end_date, limit=history_limit,
            website_name=None if selected_history_website == "Semua Website" else selected_history_website,
            search=search_text,
        )
        filtered_df = prepare_history_dataframe(history_rows)
        st.caption(
            f"Menampilkan {len(filtered_df)} dari {matched_count} catatan yang sesuai filter "
            f"· {start_date:%d/%m/%Y} – {end_date:%d/%m/%Y} (WIB) "
            f"· Maksimal {history_limit} data terbaru."
        )
    if not filtered_df.empty:
        history_columns = [
            "website_name", "checked_at", "http_status", "response_time",
            "status", "page_load_time", "workflow_duration", "workflow_status",
            "workflow_message",
        ]
        history_labels = {
            "website_name": "Nama Website",
            "checked_at": "Waktu Pengecekan",
            "http_status": "HTTP",
            "response_time": "Response (s)",
            "status": "Status HTTP",
            "page_load_time": "Page Load (s)",
            "workflow_duration": "Workflow (s)",
            "workflow_status": "Status Workflow",
            "workflow_message": "Keterangan Workflow",
        }
        available_columns = [column for column in history_columns if column in filtered_df.columns]
        display_df = filtered_df[available_columns].rename(columns=history_labels)

        st.dataframe(
            display_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Response (s)": st.column_config.NumberColumn(format="%.2f"),
                "Page Load (s)": st.column_config.NumberColumn(format="%.2f"),
                "Workflow (s)": st.column_config.NumberColumn(format="%.2f"),
            },
        )

        st.markdown("### Unduh Data Riwayat")
        st.caption("Unduhan mengikuti rentang tanggal, filter website, pencarian, dan batas jumlah data yang tampil di tabel.")
        export_df = filtered_df.copy()
        export_df = export_df.rename(columns=history_labels)
        export_csv = export_df.to_csv(index=False).encode("utf-8-sig")
        download_col1, download_col2, download_col3 = st.columns([1, 1, 2])
        download_col1.download_button(
            "⬇️ Unduh CSV",
            data=export_csv,
            file_name="riwayat_monitoring.csv",
            mime="text/csv",
            use_container_width=True,
            key="download_history_csv",
        )
        try:
            excel_bytes = create_excel_file(export_df)
            download_col2.download_button(
                "⬇️ Unduh Excel",
                data=excel_bytes,
                file_name="riwayat_monitoring.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                key="download_history_excel",
            )
        except ImportError:
            download_col2.warning("Ekspor Excel membutuhkan openpyxl. Jalankan: pip install openpyxl")

        with st.expander("Lihat informasi teknis tambahan", expanded=False):
            extra_columns = ["final_url", "page_title", "workflow_message"]
            available_extra = [column for column in extra_columns if column in filtered_df.columns]
            if available_extra:
                extra_df = filtered_df[available_extra].rename(
                    columns={
                        "final_url": "URL Akhir",
                        "page_title": "Judul Halaman",
                        "workflow_message": "Keterangan Workflow",
                    }
                )
                st.dataframe(extra_df, use_container_width=True, hide_index=True)
            else:
                st.caption("Belum ada informasi teknis tambahan.")
    elif start_date <= end_date:
        st.info("Tidak ada riwayat yang sesuai dengan rentang tanggal dan filter yang dipilih.")

    st.divider()
    st.caption(
        "HTTP Check mengukur respons endpoint website. "
        "Workflow browser mengukur keberhasilan langkah interaksi "
        "yang dikonfigurasi."
    )



# =========================================================
# TAB 4 — LOAD TESTING & STRESS TESTING
# =========================================================

elif selected_menu == "🧪 Uji Performa":
    st.markdown("## Pengujian Performa Aplikasi")
    st.caption(
        "Uji waktu respons dan keberhasilan akses website yang terdaftar di monitoring, "
        "termasuk website asli di internet."
    )

    performance_sites = {
        site["id"]: site for site in load_websites() if site.get("enabled", True)
    }
    selected_test_site = None
    test_url = ""
    if performance_sites:
        test_site_id = st.selectbox(
            "Website yang diuji",
            options=list(performance_sites),
            format_func=lambda site_id: performance_sites[site_id]["name"],
            key="performance_test_site",
        )
        selected_test_site = performance_sites[test_site_id]
        test_url = selected_test_site["url"].strip()
        st.markdown(f"**URL target:** `{test_url}`")
    else:
        st.info("Tambahkan atau aktifkan website melalui tab Kelola Website sebelum menjalankan pengujian.")

    load_col1, load_col2 = st.columns(2)
    with load_col1:
        st.markdown("### Load Testing")
        load_users = st.number_input(
            "Pengguna virtual bersamaan",
            min_value=1,
            max_value=20,
            value=1,
            step=1,
            key="load_users",
        )
        load_requests = st.number_input(
            "Request per pengguna",
            min_value=1,
            max_value=10,
            value=1,
            step=1,
            key="load_requests",
        )
        st.caption("Mengukur respons saat beban normal yang ditentukan diberikan secara bersamaan.")
        run_load = st.button("Jalankan Load Testing", use_container_width=True, key="run_load_test", disabled=not performance_sites)

    with load_col2:
        st.markdown("### Stress Testing")
        st.caption("Menaikkan jumlah pengguna virtual secara bertahap untuk melihat perubahan respons dan kegagalan.")
        stress_start = st.selectbox("Mulai dari pengguna", [1, 2, 3], index=0, key="stress_start")
        stress_max = st.selectbox("Batas pengguna", [4, 6, 8, 10, 12, 16], index=2, key="stress_max")
        stress_requests = st.number_input(
            "Request per pengguna pada setiap tahap",
            min_value=1,
            max_value=5,
            value=2,
            step=1,
            key="stress_requests",
        )
        run_stress = st.button("Jalankan Stress Testing", use_container_width=True, key="run_stress_test", disabled=not performance_sites)

    if run_load or run_stress:
        if not valid_performance_url(test_url):
            st.error("URL website harus berupa alamat HTTP/HTTPS yang valid. Perbaiki URL melalui Kelola Website.")
        elif run_stress and stress_max < stress_start:
            st.error("Batas pengguna harus lebih besar atau sama dengan jumlah pengguna awal.")
        else:
            all_summaries = []
            all_details = []
            if run_load:
                stages = [int(load_users)]
                mode = "Load Testing"
                per_user = int(load_requests)
            else:
                stages = []
                current = int(stress_start)
                while current < int(stress_max):
                    stages.append(current)
                    current *= 2
                stages.append(int(stress_max))
                stages = sorted(set(stages))
                mode = "Stress Testing"
                per_user = int(stress_requests)

            progress = st.progress(0, text="Menyiapkan pengujian...")
            for index, users in enumerate(stages, start=1):
                progress.progress((index - 1) / len(stages), text=f"Menguji {users} pengguna bersamaan...")
                summary_row, detail_rows = execute_http_load(
                    test_url.strip(), users, per_user
                )
                summary_row["Website"] = selected_test_site["name"]
                summary_row["Jenis Pengujian"] = mode
                all_summaries.append(summary_row)
                for detail in detail_rows:
                    detail["Website"] = selected_test_site["name"]
                    detail["Jenis Pengujian"] = mode
                    detail["Pengguna Bersamaan"] = users
                all_details.extend(detail_rows)
            progress.progress(1.0, text="Pengujian selesai.")
            st.session_state["performance_summary"] = all_summaries
            st.session_state["performance_details"] = all_details
            st.session_state["performance_mode"] = mode

    saved_summary = st.session_state.get("performance_summary", [])
    saved_details = st.session_state.get("performance_details", [])
    if saved_summary:
        st.divider()
        st.markdown(f"### Hasil {st.session_state.get('performance_mode', 'Pengujian')}")
        st.caption(f"Hasil tersimpan untuk {saved_summary[0].get('Website', 'target sebelumnya')} · {saved_summary[0].get('URL Target', 'URL belum tercatat')}")
        results_df = pd.DataFrame(saved_summary)
        st.dataframe(
            results_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Rata-rata Response (s)": st.column_config.NumberColumn(format="%.3f"),
                "P95 Response (s)": st.column_config.NumberColumn(format="%.3f"),
                "Durasi Total (s)": st.column_config.NumberColumn(format="%.3f"),
                "Throughput (req/s)": st.column_config.NumberColumn(format="%.2f"),
                "Error Rate (%)": st.column_config.NumberColumn(format="%.2f"),
            },
        )

        if len(results_df) > 1:
            chart_df = results_df[["Pengguna Bersamaan", "Rata-rata Response (s)", "P95 Response (s)"]].melt(
                id_vars="Pengguna Bersamaan", var_name="Metrik", value_name="Detik"
            )
            fig = px.line(
                chart_df,
                x="Pengguna Bersamaan",
                y="Detik",
                color="Metrik",
                markers=True,
                title="Perubahan Response Time berdasarkan Beban",
            )
            fig.update_layout(height=350, margin=dict(l=10, r=10, t=50, b=10))
            st.plotly_chart(fig, use_container_width=True)

        with st.expander("Lihat detail setiap request"):
            details_df = pd.DataFrame(saved_details)
            st.dataframe(details_df, use_container_width=True, hide_index=True)

        st.markdown("### Unduh Hasil Pengujian")
        result_col1, result_col2 = st.columns(2)
        result_col1.download_button(
            "⬇️ Unduh Ringkasan CSV",
            data=results_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="hasil_pengujian_performa.csv",
            mime="text/csv",
            use_container_width=True,
        )
        try:
            result_col2.download_button(
                "⬇️ Unduh Ringkasan Excel",
                data=create_excel_file(results_df),
                file_name="hasil_pengujian_performa.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        except ImportError:
            result_col2.warning("Ekspor Excel membutuhkan openpyxl. Jalankan: pip install openpyxl")

    st.divider()
    st.caption(
        "Pengujian mengirim HTTP GET ke URL website yang dipilih. Waktu respons "
        "mencakup koneksi dari mesin penguji ke website target; pengujian ini tidak "
        "menjalankan alur browser. CPU dan RAM server target memerlukan integrasi "
        "monitoring server dan tidak diukur dari dashboard ini."
    )


# =========================================================
# MENU 6 — PENGATURAN
# =========================================================

elif selected_menu == "⚙️ Pengaturan":
    render_settings_page()
