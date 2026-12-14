from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
import pickle
import os
import subprocess

import pandas as pd
import streamlit as st

from invoice_price_checker.database import load_product_database, normalize_product_database
from invoice_price_checker.odoo_articles import (
    config_from_env,
    config_from_mapping,
    database_status,
    default_database_path,
    fetch_articles_from_odoo,
)
from invoice_price_checker.odoo_update import dry_run_odoo_price_updates, prepare_odoo_update_rows, update_odoo_prices
from invoice_price_checker.matching import compare_invoice_to_database
from invoice_price_checker.models import MatchConfig
from invoice_price_checker.suppliers import detect_supplier_from_text, get_parser, list_suppliers, supplier_label
from invoice_price_checker.text import extract_pdf_text


APP_VERSION = "2026-12-10-2"
SUPPLIER_UNIT_HIGHLIGHT_COLUMNS = {
    "Fact_PU_Net_GZ",
    "Fact_PU_unitaire",
    "Fact_QTE_brut",
    "Fact_QTE_unit",
    "Fact_unite",
    "Fact_densité",
    "DB_Prix_Fournisseur",
    "DB_Unite",
}

st.set_page_config(page_title="Invoice Price Checker", layout="wide")


def _download_csv(df: pd.DataFrame) -> bytes:
    export = df.copy()
    for column in export.select_dtypes(include="number").columns:
        if not any(token in column.casefold() for token in ("id", "code", "ref", "ean")):
            export[column] = export[column].round(2)
    return export.to_csv(index=False).encode("utf-8")


def _download_excel(df: pd.DataFrame, sheet_name: str = "price_changes") -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name[:31])
        _format_workbook(writer)
    return buffer.getvalue()


def _download_data(df: pd.DataFrame) -> bytes:
    buffer = BytesIO()
    pickle.dump(df, buffer)
    return buffer.getvalue()


def _download_workbook(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        _calculation_notes().to_excel(writer, index=False, sheet_name="calculation_notes")
        for name, sheet in sheets.items():
            sheet.to_excel(writer, index=False, sheet_name=name[:31])
        _format_workbook(writer)
        _highlight_supplier_unit_rows(writer)
    return buffer.getvalue()


def _highlight_supplier_unit_rows(writer: pd.ExcelWriter) -> None:
    from openpyxl.styles import PatternFill

    fill = PatternFill(fill_type="solid", fgColor="FFF2CC")
    for ws in writer.book.worksheets:
        if ws.title != "all_invoice_lines":
            continue
        headers = {cell.value: cell.column for cell in ws[1]}
        flag_column = headers.get("prix_fournisseur_unite_a_verifier")
        if flag_column is None:
            continue
        highlight_columns = [
            headers[column]
            for column in SUPPLIER_UNIT_HIGHLIGHT_COLUMNS
            if column in headers
        ]
        for row_idx in range(2, ws.max_row + 1):
            if ws.cell(row_idx, flag_column).value:
                for column_idx in highlight_columns:
                    ws.cell(row_idx, column_idx).fill = fill


def _format_table(df: pd.DataFrame, highlight_supplier_units: bool = True):
    def row_styles(row: pd.Series) -> list[str]:
        value = row.get("prix_fournisseur_unite_a_verifier", False)
        flagged = bool(value) if pd.notna(value) else False
        return [
            "background-color: #fff2cc"
            if highlight_supplier_units and flagged and column in SUPPLIER_UNIT_HIGHLIGHT_COLUMNS
            else ""
            for column in row.index
        ]

    formats = {
        column: "{:.2f}"
        for column in df.select_dtypes(include="number").columns
        if not any(token in column.casefold() for token in ("id", "code", "ref", "ean"))
    }
    return df.style.format(formats, na_rep="").apply(row_styles, axis=1)


def _git_commit_short() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except Exception:
        return None
    commit = result.stdout.strip()
    return commit or None


def _calculation_notes() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"column": "Article_ID_Fournisseur", "calculation": "Supplier article reference used as the primary matching key."},
            {"column": "Fact_Designation", "calculation": "Product designation read from the invoice."},
            {"column": "Fact_PU_Net", "calculation": "Net supplier unit price read from the invoice before fuel surcharge."},
            {"column": "Fact_PU_Net_GZ", "calculation": "Fact_PU_Net * (1 + GAZOLE / 100). Equal to Fact_PU_Net when there is no GAZOLE surcharge."},
            {"column": "Fact_QTE_brut", "calculation": "Raw quantity from the invoice line (Qté/Poids when available)."},
            {"column": "Fact_QTE_unit", "calculation": "Content quantity in the unit priced on the invoice: for example 5 kg per bag, 3 L per agave can, or 12 pieces per carton. It is 1 when the invoice price is already per product reference unit."},
            {"column": "Fact_unite", "calculation": "Invoice unit code (for example COL or PCE) when parsed; otherwise the explicit package unit (kg, L) or U."},
            {"column": "Fact_densité", "calculation": "kg per L from Odoo supplier unit information when the product reference unit is kg and the invoice-priced unit contains litres; otherwise 1."},
            {"column": "Fact_PU_unitaire", "calculation": "Fact_PU_Net_GZ / Fact_QTE_unit / Fact_densité."},
            {"column": "DB_Cout", "calculation": "Current Odoo product cost (standard_price), exposed for comparison with the invoice cost and current Odoo sale price."},
            {"column": "DB_Prix_Fournisseur", "calculation": "Current supplier price from Odoo supplier information."},
            {"column": "DB_Unite", "calculation": "Supplier unit display name from Odoo; its explicit volume and mass figures can provide Fact_densité."},
            {"column": "Ecart_Prix", "calculation": "Fact_PU_unitaire - DB_Cout; this is the comparison used to decide price changes."},
            {"column": "Ecart_Prix_percent", "calculation": "Ecart_Prix / DB_Cout."},
            {"column": "Ecart_Prix_Fournisseur", "calculation": "Fact_PU_Net_GZ - DB_Prix_Fournisseur; shown as a separate supplier-price check."},
            {"column": "Ecart_Prix_Fournisseur_percent", "calculation": "Ecart_Prix_Fournisseur / DB_Prix_Fournisseur."},
            {"column": "prix_fournisseur_unite_a_verifier", "calculation": "TRUE when the raw supplier prices differ materially but the ratio-converted invoice cost closely matches DB_Prix_Fournisseur."},
            {"column": "raison_unite_prix_fournisseur", "calculation": "Explanation shown when the supplier-price unit may not match the invoice unit."},
            {"column": "prix_de_vente", "calculation": "Fact_PU_unitaire * (1 + margin_rate / 100) * (1 + TVA / 100), plus consigne when applicable."},
            {"column": "PU_Modif", "calculation": "TRUE when Ecart_Prix < borne_inf or Ecart_Prix > borne_sup, unless the modification is blocked."},
            {"column": "remise_temp", "calculation": "Generic temporary-discount flag. For RELAIS VERT: 1 when Q*, P, or E is non-zero; G is not included."},
            {"column": "Blocage_Modif", "calculation": "TRUE when a price decrease is blocked because remise_temp = 1."},
            {"column": "Ecart_Prix_Anormal", "calculation": "TRUE when abs(Ecart_Prix_percent) > abnormal_ratio and the price is changed, or when an invoice line must be reviewed manually, for example a duplicate supplier reference."},
            {"column": "Raison_du_Blocage", "calculation": "Reason explaining why a modification was blocked or requires manual review, when applicable. cout_odoo_manquant means the Odoo cost is missing. ligne_dupliquee_facture means the same supplier reference appears more than once on the invoice; only the first occurrence is used for automatic update. remise_non_appliquee means a price decrease was blocked because a temporary discount is present. ecart de prix > xx% means the cost change exceeds the abnormal ratio. reference differente a verifier means the invoice line matched by product designation, not supplier reference."},
            {"column": "Detail_Remise", "calculation": "Human-readable source of remise_temp, for example Q*=12 or E=4."},
            {"column": "TVA", "calculation": "Sales tax rate from the database, used to compute prix_de_vente."},
            {"column": "Taux_de_Marque", "calculation": "Margin category from the database, used to compute prix_de_vente."},
            {"column": "Taux_de_Marque_Markup", "calculation": "Markup value read from Odoo product.margin.classification and used before the legacy hardcoded fallback."},
            {"column": "Monnaie", "calculation": "Invoice or database currency."},
            {"column": "Match_Fact_DB", "calculation": "TRUE when the invoice line was matched to a database article."},
            {"column": "Match_Methode", "calculation": "Matching method used, for example supplier article code or description fallback."},
            {"column": "DB_Designation", "calculation": "Product designation from the database, kept at the end for traceability."},
            {"column": "Coût / Fournisseurs/Prix", "calculation": "For Odoo update review: Coût = Fact_PU_unitaire; Fournisseurs/Prix = Fact_PU_Net_GZ."},
        ]
    )


def _format_workbook(writer: pd.ExcelWriter) -> None:
    numeric_formats = {
        "DB_Cout": "0.00",
        "DB_Prix_Fournisseur": "0.00",
        "Fact_PU_Net": "0.00",
        "Fact_PU_Net_GZ": "0.00",
        "Fact_PU_unitaire": "0.00",
        "Fact_QTE_brut": "0.00",
        "Fact_QTE_unit": "0.00",
        "Fact_densité": "0.00",
        "Ecart_Prix": "0.00",
        "Ecart_Prix_Fournisseur": "0.00",
        "Ecart_Prix_percent": "0.00%",
        "Ecart_Prix_Fournisseur_percent": "0.00%",
        "TVA": "0.00",
        "Taux_de_Marque_Markup": "0.00",
        "prix_de_vente": "0.00",
        "Coût": "0.00",
        "Fournisseurs/Prix": "0.00",
        "Prix de vente": "0.00",
    }
    for ws in writer.book.worksheets:
        ws.freeze_panes = "A2"
        headers = [cell.value for cell in ws[1]]
        for idx, header in enumerate(headers, start=1):
            if header in numeric_formats:
                for column_cell in ws.iter_cols(min_col=idx, max_col=idx, min_row=2):
                    for cell in column_cell:
                        cell.number_format = numeric_formats[header]
            width = max(12, min(42, len(str(header or "")) + 2))
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width


st.title("Invoice Price Checker")
if status_message := st.session_state.pop("app_status_message", None):
    st.info(status_message)




def _invoice_stem(uploaded_file) -> str:
    name = getattr(uploaded_file, "name", "invoice") or "invoice"
    return Path(name).stem or "invoice"


def _uploaded_file_signature(uploaded_file) -> tuple[str, int] | None:
    if uploaded_file is None:
        return None
    return (
        getattr(uploaded_file, "name", "") or "",
        int(getattr(uploaded_file, "size", 0) or 0),
    )


def _database_ready_message(
    database_source: str,
    local_source: str,
    manual_source: str,
    odoo_source: str,
    status: dict,
    database_file,
) -> str:
    if database_source == local_source and status["exists"]:
        return f"La base articles locale est disponible : `{status['path'].name}`."
    if database_source == manual_source and database_file is not None:
        return f"La base articles manuelle est chargée : `{database_file.name}`."
    if database_source == odoo_source and "odoo_database_df" in st.session_state:
        count = st.session_state.get("odoo_database_download_count", len(st.session_state["odoo_database_df"]))
        database_name = st.session_state.get("odoo_database_name", _odoo_database_name())
        return f"La base articles Odoo `{database_name}` est chargée avec {count} articles."
    return "La base articles n'est pas encore prête."


def _invoice_ready_message(invoice_file) -> str:
    if invoice_file is None:
        return "Ajoutez une facture PDF."
    return f"La facture PDF `{invoice_file.name}` est prête à être analysée."


def _analysis_signature(
    invoice_file,
    database_file,
    supplier_id: str,
    database_source: str,
    data_path: Path,
    status: dict[str, object],
    odoo_database_signature: object,
    borne_inf: float,
    borne_sup: float,
    abnormal_ratio: float,
) -> tuple[object, ...]:
    database_signature: object
    if database_source == "Chargement manuel":
        database_signature = ("upload", _uploaded_file_signature(database_file))
    elif database_source == "Télécharger depuis Odoo":
        database_signature = ("odoo", odoo_database_signature)
    elif not status["exists"]:
        database_signature = ("missing-local", None)
    else:
        database_signature = (
            "default",
            str(data_path),
            status.get("modified_at"),
        )

    return (
        _uploaded_file_signature(invoice_file),
        database_signature,
        supplier_id,
        float(borne_inf),
        float(borne_sup),
        float(abnormal_ratio),
    )


def _format_timestamp(value: float | None) -> str:
    if value is None:
        return "n/a"
    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")


def _odoo_config_from_streamlit():
    if "odoo" in st.secrets:
        return config_from_mapping(st.secrets["odoo"])
    return config_from_env()


def _odoo_database_name() -> str:
    try:
        return _odoo_config_from_streamlit().database
    except Exception:
        return "n/a"


def _developer_tools_enabled() -> bool:
    if os.getenv("INVOICE_PRICE_CHECKER_DEV_TOOLS", "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    if "app" in st.secrets:
        return bool(st.secrets["app"].get("developer_tools", False))
    return False


def _validate_invoice_supplier(uploaded_file, selected_supplier_id: str) -> None:
    try:
        text = extract_pdf_text(uploaded_file)
    except Exception as exc:
        st.error(f"Impossible de lire le texte de la facture PDF: {exc}")
        st.stop()
    finally:
        uploaded_file.seek(0)

    detected_supplier_id = detect_supplier_from_text(text)
    if detected_supplier_id is None:
        st.error(
            "Fournisseur non reconnu. Cette facture ne correspond a aucun fournisseur "
            "actuellement pris en charge."
        )
        st.stop()

    if detected_supplier_id != selected_supplier_id:
        st.error(
            "Le fournisseur selectionne ne correspond pas a la facture. "
            f"Cette facture semble correspondre a {supplier_label(detected_supplier_id)}."
        )
        st.stop()


def _render_odoo_update_controls(odoo_update_rows: pd.DataFrame, invoice_stem: str) -> None:
    st.subheader("Automatic Odoo update")
    if odoo_update_rows.empty:
        st.info("Price changes were found, but no rows are eligible for automatic Odoo update.")
        return

    st.warning(
        f"{len(odoo_update_rows)} changed-price row(s) are eligible for Odoo update. "
        "Review the workbook or the Odoo update tab before applying changes."
    )
    update_report_displayed = False
    preflight_report_displayed = False
    if _developer_tools_enabled():
        if st.button("Verify Odoo update without writing", key=f"dry_run_odoo_prices_{invoice_stem}"):
            try:
                with st.spinner("Checking Odoo update rows without writing..."):
                    summary = dry_run_odoo_price_updates(odoo_update_rows, _odoo_config_from_streamlit())
                st.session_state["odoo_preflight_summary"] = summary
                st.success(
                    f"Dry run finished: {summary.success} ready, "
                    f"{summary.warnings} warning, {summary.errors} error."
                )
                st.dataframe(_format_table(summary.results), use_container_width=True, hide_index=True)
                st.download_button(
                    "Download Odoo dry run report CSV",
                    data=_download_csv(summary.results),
                    file_name="odoo_price_update_dry_run_report.csv",
                    mime="text/csv",
                    key=f"download_odoo_dry_run_report_{invoice_stem}",
                )
                preflight_report_displayed = True
            except Exception as exc:
                st.error(f"Could not verify Odoo update rows: {exc}")

    stored_preflight = st.session_state.get("odoo_preflight_summary")
    if _developer_tools_enabled() and stored_preflight is not None and not preflight_report_displayed:
        st.info(
            f"Last Odoo dry run report: {stored_preflight.success} ready, "
            f"{stored_preflight.warnings} warning, {stored_preflight.errors} error."
        )
        st.dataframe(_format_table(stored_preflight.results), use_container_width=True, hide_index=True)
        st.download_button(
            "Download last Odoo dry run report CSV",
            data=_download_csv(stored_preflight.results),
            file_name="odoo_price_update_dry_run_report.csv",
            mime="text/csv",
            key=f"download_last_odoo_dry_run_report_{invoice_stem}",
        )

    confirmation = st.checkbox(
        "I have reviewed the rows above and I want to update Odoo prices",
        key=f"confirm_odoo_update_{invoice_stem}",
    )
    if st.button("Update Odoo prices", disabled=not confirmation, key=f"update_odoo_prices_{invoice_stem}"):
        try:
            with st.spinner("Updating Odoo prices..."):
                summary = update_odoo_prices(odoo_update_rows, _odoo_config_from_streamlit())
            st.session_state["odoo_update_summary"] = summary
            st.success(
                f"Update finished: {summary.success} success, "
                f"{summary.warnings} warning, {summary.errors} error."
            )
            st.dataframe(_format_table(summary.results), use_container_width=True, hide_index=True)
            st.download_button(
                "Download Odoo update report CSV",
                data=_download_csv(summary.results),
                file_name="odoo_price_update_report.csv",
                mime="text/csv",
                key=f"download_odoo_update_report_{invoice_stem}",
            )
            update_report_displayed = True
        except Exception as exc:
            st.error(f"Could not update Odoo prices: {exc}")

    stored_summary = st.session_state.get("odoo_update_summary")
    if stored_summary is not None and not update_report_displayed:
        st.info(
            f"Last Odoo update report: {stored_summary.success} success, "
            f"{stored_summary.warnings} warning, {stored_summary.errors} error."
        )
        st.dataframe(_format_table(stored_summary.results), use_container_width=True, hide_index=True)
        st.download_button(
            "Download last Odoo update report CSV",
            data=_download_csv(stored_summary.results),
            file_name="odoo_price_update_report.csv",
            mime="text/csv",
            key=f"download_last_odoo_update_report_{invoice_stem}",
        )


with st.sidebar:
    st.link_button(
        "Guide d’utilisation et description des colonnes",
        "https://adherents.demainsupermarche.org/index.php/apps/collectives/p/knNb6i9RzRTbps3/Commission-Suivi-Eco-14/Rapprochement-Mise-a-jour-des-Factures-837071",
        type="primary",
        use_container_width=True,
    )
    st.header("Paramètres")
    st.caption(f"Version application : {APP_VERSION}")
    if commit := _git_commit_short():
        st.caption(f"Commit : {commit}")

    st.subheader("Base de données articles")
    data_path = default_database_path()
    status = database_status(data_path)
    if not status["exists"]:
        st.warning(
            "Base articles absente. Vous pouvez cliquer pour telecharger depuis Odoo "
            "ou charger un fichier contenant la base articles."
        )

    local_source = "Utiliser la base locale actuelle"
    manual_source = "Chargement manuel"
    odoo_source = "Télécharger depuis Odoo"
    database_sources = [manual_source, odoo_source]
    if status["exists"]:
        database_sources.insert(0, local_source)
    database_source = st.radio(
        "Action sur la base articles",
        database_sources,
        index=database_sources.index(odoo_source),
    )

    database_file = None
    if database_source == local_source:
        if status["exists"]:
            st.caption(f"Fichier utilisé : `{data_path.name}`")
            st.caption(f"Créée le : {_format_timestamp(status['created_at'])}")
            st.caption(f"Modifiée le : {_format_timestamp(status['modified_at'])}")
        else:
            st.caption("Aucune base locale disponible.")

    elif database_source == manual_source:
        database_file = st.file_uploader("Base de données articles", type=["csv", "xlsx", "xls", "data"])

    elif database_source == odoo_source:
        odoo_database_name = _odoo_database_name()
        st.caption(f"Base Odoo configurée : `{odoo_database_name}`")
        refresh_database = st.button("Charger la base articles depuis Odoo")
        if refresh_database:
            try:
                with st.spinner("Chargement de la base articles depuis Odoo..."):
                    refreshed = fetch_articles_from_odoo(_odoo_config_from_streamlit())
                st.session_state["odoo_database_df"] = refreshed
                st.session_state["odoo_database_download"] = _download_data(refreshed)
                st.session_state["odoo_database_download_count"] = len(refreshed)
                st.session_state["odoo_database_name"] = odoo_database_name
                st.session_state["odoo_database_signature"] = (
                    odoo_database_name,
                    len(refreshed),
                    datetime.now().isoformat(timespec="seconds"),
                )
                st.success(
                    f"Base Odoo `{odoo_database_name}` prête : {len(refreshed)} articles chargés. "
                    "Vous pouvez l'utiliser pour l'analyse."
                )
            except Exception as exc:
                st.error(f"Impossible de charger la base articles depuis Odoo : {exc}")

        if _developer_tools_enabled() and "odoo_database_download" in st.session_state:
            st.caption("Outils développeur")
            if st.button(
                f"Enregistrer la base dans `{data_path.parent.name}/{data_path.name}`",
                key="save_odoo_database_to_local_data_files",
                help="Écrit la base Odoo chargée dans data_files/var_articles.data pour l'utiliser ensuite comme base locale actuelle.",
            ):
                data_path.parent.mkdir(parents=True, exist_ok=True)
                with data_path.open("wb") as handle:
                    pickle.dump(st.session_state["odoo_database_df"], handle)
                st.info(f"Base enregistrée dans `{data_path.parent.name}/{data_path.name}`.")

            count = st.session_state.get("odoo_database_download_count", "n/a")
            st.download_button(
                f"Télécharger la base dans `Downloads` ({count} articles)",
                data=st.session_state["odoo_database_download"],
                file_name="var_articles.data",
                mime="application/octet-stream",
                key="download_odoo_database_data",
            )

    st.subheader("Facture fournisseur")
    supplier_id = st.selectbox(
        "Fournisseur de la facture",
        list_suppliers(include_generic=False),
        format_func=supplier_label,
    )
    invoice_file = st.file_uploader("Facture fournisseur PDF", type=["pdf"])

    st.header("Conditions")
    borne_inf = st.number_input(
        "Écart minimum à la baisse en €",
        value=-0.10,
        step=0.01,
        format="%.2f",
        help="Une baisse de prix est traitée comme un changement seulement en dessous de cette valeur.",
    )
    borne_sup = st.number_input(
        "Écart minimum à la hausse en €",
        value=0.05,
        step=0.01,
        format="%.2f",
        help="Une hausse de prix est traitée comme un changement seulement au-dessus de cette valeur.",
    )
    abnormal_ratio = st.number_input(
        "Ratio Écart/Prix actuel anormal",
        min_value=0.0,
        value=0.50,
        step=0.05,
        format="%.2f",
        help="Les lignes au-dessus de ce ratio absolu sont isolées pour revue manuelle.",
    )
    odoo_database_ready = "odoo_database_df" in st.session_state
    analysis_disabled = (
        not invoice_file
        or (database_source == local_source and not status["exists"])
        or (database_source == manual_source and database_file is None)
        or (database_source == odoo_source and not odoo_database_ready)
    )
    current_analysis_signature = _analysis_signature(
        invoice_file,
        database_file,
        supplier_id,
        database_source,
        data_path,
        status,
        st.session_state.get("odoo_database_signature"),
        borne_inf,
        borne_sup,
        abnormal_ratio,
    )
    if st.session_state.get("analysis_signature") != current_analysis_signature:
        st.session_state["analysis_started"] = False
        st.session_state["analysis_signature"] = current_analysis_signature
        st.session_state.pop("odoo_update_summary", None)
        st.session_state.pop("odoo_preflight_summary", None)
        st.session_state.pop("agidra_validation_ack_signature", None)

    launch_analysis = st.button(
        "Lancer l'analyse",
        type="primary",
        disabled=analysis_disabled,
    )
    if launch_analysis:
        st.session_state["analysis_started"] = True
        st.session_state.pop("odoo_update_summary", None)
        st.session_state.pop("odoo_preflight_summary", None)


if not invoice_file:
    st.info(_database_ready_message(database_source, local_source, manual_source, odoo_source, status, database_file))
    st.info(_invoice_ready_message(invoice_file))
    st.stop()

if not st.session_state.get("analysis_started", False):
    st.info(_database_ready_message(database_source, local_source, manual_source, odoo_source, status, database_file))
    st.info(_invoice_ready_message(invoice_file))
    if analysis_disabled:
        st.info("Complétez les éléments manquants pour lancer l'analyse.")
    else:
        st.info("Cliquez sur Lancer l'analyse pour démarrer le contrôle.")
    st.stop()

_validate_invoice_supplier(invoice_file, supplier_id)

try:
    if database_source == local_source and status["exists"]:
        with data_path.open("rb") as handle:
            products = load_product_database(handle)
    elif database_source == "Chargement manuel" and database_file:
        products = load_product_database(database_file)
    elif database_source == "Télécharger depuis Odoo" and "odoo_database_df" in st.session_state:
        products = normalize_product_database(st.session_state["odoo_database_df"])
    else:
        st.info("Choisissez une source de base articles avant de lancer l'analyse.")
        st.stop()
except Exception as exc:
    st.error(f"Impossible de lire la base articles : {exc}")
    st.stop()

parser = get_parser(supplier_id)

try:
    invoice = parser.parse(invoice_file)
except Exception as exc:
    st.error(f"Could not parse invoice with parser '{supplier_id}': {exc}")
    st.stop()

validation_warnings = invoice.metadata.get("validation_warnings", [])
validation_fields = {
    "line_count",
    "expected_line_count",
    "line_count_verified",
    "expected_line_total",
    "expected_line_total_label",
    "extracted_line_total",
    "line_total_difference",
    "line_total_verified",
    "line_validation_errors",
    "lines_validated",
    "validation_warnings",
}
if parser.supplier_code == "329":
    count_verified = invoice.metadata.get("line_count_verified")
    total_verified = invoice.metadata.get("line_total_verified")
    line_errors = invoice.metadata.get("line_validation_errors", [])

    def format_euro(value):
        whole, decimals = f"{value:,.2f}".split(".")
        return f"{whole.replace(',', ' ')},{decimals} €"

    validation_rows = [
        {"Contrôle": "Nombre d'articles comptés", "Valeur": str(invoice.metadata.get("line_count", 0))},
        {
            "Contrôle": "Nombre d'articles déclarés",
            "Valeur": str(invoice.metadata.get("expected_line_count"))
            if invoice.metadata.get("expected_line_count") is not None else "Non indiqué",
        },
        {
            "Contrôle": "Vérification du nombre d'articles",
            "Valeur": "OK" if count_verified is True else "NOK" if count_verified is False else "Non vérifiable",
        },
        {
            "Contrôle": "Total HT calculé",
            "Valeur": format_euro(invoice.metadata["extracted_line_total"])
            if invoice.metadata.get("extracted_line_total") is not None else "Non calculable",
        },
        {
            "Contrôle": "Total HT déclaré",
            "Valeur": format_euro(invoice.metadata["expected_line_total"])
            if invoice.metadata.get("expected_line_total") is not None else "Non indiqué",
        },
        {
            "Contrôle": "Vérification du total HT",
            "Valeur": "OK" if total_verified is True else "NOK" if total_verified is False else "Non vérifiable",
        },
        {
            "Contrôle": "Contrôle quantité × prix par article",
            "Valeur": "NOK" if line_errors else "OK",
        },
    ]
    validation_df = pd.DataFrame(validation_rows)
    highlighted_controls = set()
    if count_verified is False:
        highlighted_controls.update({
            "Nombre d'articles comptés",
            "Nombre d'articles déclarés",
            "Vérification du nombre d'articles",
        })
    if total_verified is False:
        highlighted_controls.update({
            "Total HT calculé",
            "Total HT déclaré",
            "Vérification du total HT",
        })
    if line_errors:
        highlighted_controls.add("Contrôle quantité × prix par article")

    def style_validation_row(row):
        style = "color: #b91c1c; font-weight: bold;" if row["Contrôle"] in highlighted_controls else ""
        return [style] * len(row)

    st.subheader("Contrôle de la facture Agidra")
    st.dataframe(
        validation_df.style.apply(style_validation_row, axis=1).format(precision=2, na_rep=""),
        use_container_width=True,
        hide_index=True,
    )

if validation_warnings and st.session_state.get("agidra_validation_ack_signature") != current_analysis_signature:
    if parser.supplier_code == "329" and invoice.metadata.get("line_validation_errors"):
        st.error(
            "Contrôle quantité × prix par article en échec pour les références : "
            + ", ".join(invoice.metadata["line_validation_errors"])
        )
    elif parser.supplier_code != "329":
        st.warning("Les contrôles de cohérence ont détecté un ou plusieurs écarts :")
        for warning in validation_warnings:
            st.markdown(f"- {warning}")
    st.warning("**L'analyse est suspendue.** Vérifiez la facture, puis confirmez pour poursuivre malgré ces écarts.")
    if st.button("Continuer l'analyse malgré les écarts", key="continue_agidra_validation"):
        st.session_state["agidra_validation_ack_signature"] = current_analysis_signature
    else:
        st.stop()

config = MatchConfig(
    supplier_code=parser.supplier_code,
    borne_inf=borne_inf,
    borne_sup=borne_sup,
    abnormal_ratio=abnormal_ratio,
    allow_description_fallback=True,
)
result = compare_invoice_to_database(products, invoice.lines, config)
invoice_stem = _invoice_stem(invoice_file)
changed = result[result["PU_Modif"]].copy()
odoo_update_rows = prepare_odoo_update_rows(changed)

summary_cols = st.columns(8)
summary_cols[0].metric("Invoice lines", len(invoice.lines))
summary_cols[1].metric("Matched", int(result["Match_Fact_DB"].sum()))
summary_cols[2].metric("Price changes", int(result["PU_Modif"].sum()))
summary_cols[3].metric("Odoo changes", len(odoo_update_rows))
summary_cols[4].metric("Unmatched", int((~result["Match_Fact_DB"]).sum()))
summary_cols[5].metric("Abnormal", int(result["Ecart_Prix_Anormal"].sum()))
summary_cols[6].metric("Blocked", int(result["Blocage_Modif"].sum()))
summary_cols[7].metric(
    "Mismatch",
    int(result["prix_fournisseur_unite_a_verifier"].fillna(False).sum()),
)

st.subheader("Invoice Metadata")
metadata_df = pd.DataFrame(
    [
        {"field": key, "value": "" if value is None else str(value)}
        for key, value in invoice.metadata.items()
        if parser.supplier_code != "329" or key not in validation_fields
    ]
)
st.dataframe(metadata_df, use_container_width=True, hide_index=True)

unmatched = result[~result["Match_Fact_DB"]].copy()
abnormal = result[result["Ecart_Prix_Anormal"]].copy()
blocked = result[result["Blocage_Modif"]].copy()
supplier_unit_review = result[result["prix_fournisseur_unite_a_verifier"].fillna(False)].copy()
if "Raison_du_Blocage" in blocked.columns:
    blocked = blocked[["Raison_du_Blocage", *[column for column in blocked.columns if column != "Raison_du_Blocage"]]]
workbook_sheets = {
    "price_changes": changed,
    "unmatched": unmatched,
    "abnormal_changes": abnormal,
    "supplier_price_mismatch": supplier_unit_review,
    "blocked_or_manual_review": blocked,
    "all_invoice_lines": result,
    "odoo_update_review": odoo_update_rows,
}

if st.button("Prepare complete review workbook"):
    with st.spinner("Preparing workbook..."):
        st.session_state[f"review_workbook_{invoice_stem}"] = _download_workbook(workbook_sheets)

if workbook_data := st.session_state.get(f"review_workbook_{invoice_stem}"):
    st.download_button(
        "Download complete review workbook",
        data=workbook_data,
        file_name=f"{invoice_stem}_price_review.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

tab_all, tab_changed, tab_unmatched, tab_abnormal, tab_supplier_unit_review, tab_blocked, tab_update = st.tabs(
    [
        "All invoice lines",
        "Changed prices",
        "Unmatched",
        "Abnormal",
        "Mismatch supplier price",
        "Blocked / manual review",
        "Odoo update",
    ]
)

with tab_all:
    st.dataframe(_format_table(result), use_container_width=True, hide_index=True)

with tab_changed:
    if changed.empty:
        st.success("No price changes found.")
    else:
        st.dataframe(_format_table(changed), use_container_width=True, hide_index=True)
        col_csv, col_xlsx = st.columns(2)
        col_csv.download_button(
            "Download changed prices CSV",
            data=_download_csv(changed),
            file_name="price_changes.csv",
            mime="text/csv",
        )
        col_xlsx.download_button(
            "Download changed prices Excel",
            data=_download_excel(changed, "price_changes"),
            file_name="price_changes.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


with tab_unmatched:
    if unmatched.empty:
        st.success("All invoice lines matched a database article.")
    else:
        st.warning("Review unmatched lines before uploading price changes.")
        st.dataframe(_format_table(unmatched), use_container_width=True, hide_index=True)
        st.download_button(
            "Download unmatched CSV",
            data=_download_csv(unmatched),
            file_name="unmatched_invoice_lines.csv",
            mime="text/csv",
        )

with tab_abnormal:
    if abnormal.empty:
        st.success("No abnormal price changes or manually flagged rows found.")
    else:
        st.warning(
            f"Ces articles notes ont change de plus de {abnormal_ratio:.0%} en prix "
            "ou bien ont d'autres problemes notes dans Raison_du_Blocage."
        )
        st.dataframe(_format_table(abnormal), use_container_width=True, hide_index=True)
        st.download_button(
            "Download abnormal changes CSV",
            data=_download_csv(abnormal),
            file_name="abnormal_price_changes.csv",
            mime="text/csv",
        )

with tab_supplier_unit_review:
    if supplier_unit_review.empty:
        st.success("No supplier price unit mismatches detected.")
    else:
        st.warning(
            "Ces lignes sont comparées au coût Odoo, mais leur prix fournisseur Odoo "
            "ne sera pas mis à jour automatiquement car DB_Prix_Fournisseur et DB_Unite sont incohérents."
        )
        st.dataframe(
            _format_table(supplier_unit_review, highlight_supplier_units=False),
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "Download supplier price mismatches CSV",
            data=_download_csv(supplier_unit_review),
            file_name="supplier_price_mismatch.csv",
            mime="text/csv",
        )

with tab_blocked:
    if blocked.empty:
        st.success("No blocked or manually flagged rows found.")
    else:
        st.warning("These rows are not applied automatically. Check Raison_du_Blocage before updating Odoo.")
        st.dataframe(_format_table(blocked), use_container_width=True, hide_index=True)
        st.download_button(
            "Download blocked/manual review CSV",
            data=_download_csv(blocked),
            file_name="blocked_or_manual_review.csv",
            mime="text/csv",
        )

with tab_update:
    st.subheader("Odoo update review")
    if odoo_update_rows.empty:
        st.info("No eligible changed-price rows to update in Odoo.")
    else:
        st.warning("Review these rows carefully before updating Odoo. Only eligible changed prices are listed here.")
        st.dataframe(_format_table(odoo_update_rows), use_container_width=True, hide_index=True)
        col_csv, col_xlsx = st.columns(2)
        col_csv.download_button(
            "Download Odoo update CSV",
            data=_download_csv(odoo_update_rows),
            file_name="odoo_price_update_review.csv",
            mime="text/csv",
        )
        col_xlsx.download_button(
            "Download Odoo update Excel",
            data=_download_excel(odoo_update_rows, "odoo_update_review"),
            file_name="odoo_price_update_review.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

if not changed.empty:
    st.divider()
    _render_odoo_update_controls(odoo_update_rows, invoice_stem)

st.caption(
    "Database upload is intentionally staged: review and download the changed-price file before applying updates."
)
