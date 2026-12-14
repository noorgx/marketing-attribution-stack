"""Looker Studio Linking API: one URL that copies the template report onto a client's BigQuery marts."""

from __future__ import annotations

from urllib.parse import urlencode

BASE = "https://datastudio.google.com/reporting/create"
DATA_SOURCES = {
    "ds0": ("fct_channel_daily", "Channel daily"),
    "ds1": ("rpt_model_comparison", "Model comparison"),
    "ds2": ("fct_cac_monthly", "CAC monthly"),
    "ds3": ("rpt_markov_effects", "Markov effects"),
}


def create_url(template_report_id: str, project: str, dataset: str, report_name: str = "Marketing attribution") -> str:
    params: dict[str, str] = {"c.reportId": template_report_id, "r.reportName": report_name}
    for alias, (table, name) in DATA_SOURCES.items():
        params |= {
            f"ds.{alias}.datasourceName": name,
            f"ds.{alias}.connector": "bigQuery",
            f"ds.{alias}.type": "TABLE",
            f"ds.{alias}.projectId": project,
            f"ds.{alias}.datasetId": dataset,
            f"ds.{alias}.tableId": table,
        }
    return f"{BASE}?{urlencode(params)}"
