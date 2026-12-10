import streamlit as st

from ... import charts
from .. import widgets as w
from .overview import ASSETS, LIABS


def render():
    st.title("Projections")
    proj = w.projection()
    real = w.real_toggle("proj_real")
    yrs = proj.real() if real else proj.years
    unit = "today's dollars" if real else "nominal dollars"
    st.caption(f"All amounts in {unit}. Inflation assumption and projection length are on Household & settings.")

    w.chart(charts.stacked_area(yrs, "fy_label", ASSETS + LIABS, "Net worth", line_col="Net worth", negative=LIABS))
    w.chart(charts.lines(yrs, "fy_label", ["Net worth", "Net worth excl. super", "Net worth excl. home"],
                         "Net worth with and without super and the home"))
    w.chart(charts.stacked_bar_time(yrs, "fy_label",
                                    ["Living expenses", "Property costs", "Loan interest", "Loan principal", "Tax",
                                     "Super contributions (personal)", "Surplus"],
                                    "Income and how it is used"))
    w.chart(charts.lines(yrs, "fy_label", ["Income", "Living expenses", "Tax", "Surplus"], "Income, spending, tax and surplus"))

    fy = w.year_picker(proj, "proj_year", "Year for the flow diagram")
    w.chart(charts.projection_sankey(proj.flows, fy))

    st.subheader("Year-by-year table")
    show = yrs.drop(columns=["t", "fy"]).set_index("fy_label")
    st.dataframe(show.style.format("{:,.0f}"), width="stretch")
    st.download_button("Download as CSV", show.to_csv().encode(), file_name="projection.csv", mime="text/csv")
    with st.expander("Every money flow (for checking the model)"):
        st.dataframe(proj.flows, width="stretch", hide_index=True)
    if proj.notes:
        with st.expander(f"Events and warnings ({len(proj.notes)})"):
            for n in proj.notes:
                st.write("•", n)
