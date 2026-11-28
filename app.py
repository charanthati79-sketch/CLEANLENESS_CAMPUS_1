"""Web interface (pure Python, Streamlit). Run: streamlit run app.py"""
from datetime import date

import streamlit as st

from cleanliness import analytics, charts, exports, insights
from cleanliness.models import CATEGORIES, STATUSES, ValidationError
from cleanliness.log import configure_logging
from cleanliness.storage import Repository


def table(rows):
    st.dataframe(rows, hide_index=True)


def dashboard(repo):
    st.header("Dashboard")
    if not repo.reports:
        st.info("No reports yet. Add one from 'New Report'.")
        return
    s = analytics.summary(repo.reports)
    first, second, third, fourth = st.columns(4)
    first.metric("Total reports", s["total"])
    second.metric("Average rating", f"{s['average']} / 5")
    third.metric("Unresolved", s["unresolved"])
    fourth.metric("Overdue", s["overdue"])
    st.write(f"Overall condition: **{s['condition']}** | "
             f"Resolution rate: **{s['resolution_rate']}%**")

    st.subheader("Priority hotspots (where to clean first)")
    st.caption("Score 0-100 blends recent dirt evidence, severity and how long problems "
               "have stayed unresolved. Trend is the weekly change in severity.")
    table(insights.rank_hotspots(repo.reports))

    st.subheader("Location summary (worst first)")
    table(analytics.location_summary(repo.reports))

    messages = analytics.warnings(repo.reports)
    with st.expander(f"Warnings ({len(messages)})", expanded=True):
        for message in messages:
            (st.error if message.startswith("CRITICAL") else st.warning)(message)
        if not messages:
            st.success("No warnings.")

    st.subheader("Charts")
    if not charts.available():
        st.info(charts.MISSING)
    for figure in charts.build_charts(repo.reports).values():
        st.pyplot(figure)


def new_report(repo):
    st.header("New Report")
    places = sorted({r.location for r in repo.reports})
    # Values stay in the form so a user can fix a mistake without retyping.
    with st.form("new_report"):
        chosen = st.selectbox("Known location", ["(type a new one)"] + places)
        typed = st.text_input("New location (used only if none is chosen above)", max_chars=60)
        category = st.selectbox("Category", CATEGORIES)
        rating = st.slider("Cleanliness rating (1 = very dirty, 5 = very clean)", 1, 5, 3)
        day = st.date_input("Date", value=date.today(),
                            min_value=date(2020, 1, 1), max_value=date.today())
        reporter = st.text_input("Your name", max_chars=40)
        description = st.text_area("What did you see?", max_chars=200)
        submitted = st.form_submit_button("Submit report")
    if submitted:
        try:
            report = repo.add({
                "location": typed if chosen == "(type a new one)" else chosen,
                "category": category, "rating": rating,
                "report_date": day.isoformat() if day else "",
                "reporter": reporter, "description": description, "status": "Open"})
            st.success(f"Saved report #{report.id} for {report.location}.")
        except (ValidationError, OSError) as exc:
            st.error(str(exc))


def browse(repo):
    st.header("Search & Update")
    one, two, three = st.columns(3)
    keyword = one.text_input("Keyword")
    category = two.selectbox("Category", ["All"] + CATEGORIES)
    status = three.selectbox("Status", ["All"] + STATUSES)
    found = analytics.search(repo.reports, keyword,
                             None if category == "All" else category,
                             None if status == "All" else status)
    st.caption(f"{len(found)} matching reports")
    if not found:
        return
    found = sorted(found, key=lambda r: (r.report_date, r.id), reverse=True)
    table([r.to_dict() for r in found])

    st.subheader("Update status")
    by_id = {r.id: r for r in found}
    with st.form("update_status"):
        report_id = st.selectbox(
            "Report", list(by_id),
            format_func=lambda i: f"#{i} {by_id[i].location} ({by_id[i].status})")
        new_status = st.selectbox("New status", STATUSES)
        submitted = st.form_submit_button("Update")
    if submitted:
        try:
            repo.update_status(report_id, new_status)
        except (ValidationError, OSError) as exc:
            st.error(str(exc))
        else:
            st.session_state["flash"] = f"Report #{report_id} is now {new_status}."
            st.rerun()


def import_export(repo):
    st.header("Import & Export")
    st.write("CSV columns: report_date, location, category, rating, reporter, "
             "description, status (optional)")
    upload = st.file_uploader("Bulk import CSV", type="csv")
    if upload and st.button("Import file"):
        try:
            added, errors = repo.import_csv(upload.getvalue().decode("utf-8-sig"))
            st.success(f"Imported {added} reports. {len(errors)} problems.")
            for error in errors:
                st.error(error)
        except UnicodeDecodeError:
            st.error("The file must be saved as UTF-8 CSV.")

    st.subheader("Download reports")
    st.download_button("Markdown summary", exports.to_markdown(repo.reports),
                       "summary.md", "text/markdown")
    st.download_button("Text audit log", exports.to_audit_log(repo.reports),
                       "audit_log.txt", "text/plain")
    st.download_button("CSV data", exports.to_csv(repo.reports), "reports.csv", "text/csv")
    for name, figure in charts.build_charts(repo.reports).items():
        st.download_button(f"Chart: {name}", charts.to_png(figure),
                           f"chart_{name}.png", "image/png")


PAGES = {"Dashboard": dashboard, "New Report": new_report,
         "Search & Update": browse, "Import & Export": import_export}


def main():
    configure_logging()
    st.set_page_config(page_title="Campus Cleanliness Reporter", layout="wide")
    st.title("Campus Cleanliness Reporter")
    try:
        repo = Repository()  # reloaded on every interaction, so data stays current
    except OSError as exc:
        st.error(f"Cannot access the data file: {exc}")
        return
    # Keep load warnings visible after the repaired file has been saved.
    if repo.warnings:
        st.session_state["load_warnings"] = repo.warnings
    for message in st.session_state.get("load_warnings", []):
        st.warning(message)
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    page = st.sidebar.radio("Menu", list(PAGES))
    PAGES[page](repo)


main()
