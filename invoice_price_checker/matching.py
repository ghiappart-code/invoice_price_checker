from __future__ import annotations

import re
import pandas as pd

from invoice_price_checker.models import MatchConfig
from invoice_price_checker.pricing import sale_price
from invoice_price_checker.text import normalize_key


INTERNAL_OUTPUT_COLUMNS = [
    "supplier_article_code",
    "article_code",
    "supplier_code",
    "invoice_description",
    "invoice_unit_price",
    "adjusted_unit_price",
    "invoice_package_quantity",
    "invoice_package_unit",
    "invoice_conversion_factor",
    "fact_unit_price",
    "standard_cost",
    "price_difference",
    "price_change_pct",
    "current_price",
    "supplier_unit_name",
    "supplier_price_difference",
    "supplier_price_change_pct",
    "supplier_unit_mismatch",
    "supplier_unit_mismatch_reason",
    "prix_de_vente",
    "price_changed",
    "remise_temp",
    "change_blocked",
    "abnormal_change",
    "block_reason",
    "remise_detail",
    "tax_rate",
    "margin_category",
    "margin_markup",
    "currency",
    "matched",
    "match_method",
    "database_description",
]


OUTPUT_COLUMN_RENAMES = {
    "article_code": "Article_Ref_EAN",
    "supplier_code": "ID_Fournisseur",
    "supplier_article_code": "Article_ID_Fournisseur",
    "database_description": "DB_Designation",
    "invoice_description": "Fact_Designation",
    "standard_cost": "DB_Cout",
    "current_price": "DB_Prix_Fournisseur",
    "supplier_unit_name": "DB_Unite",
    "supplier_price_difference": "Ecart_Prix_Fournisseur",
    "supplier_price_change_pct": "Ecart_Prix_Fournisseur_percent",
    "supplier_unit_mismatch": "prix_fournisseur_unite_a_verifier",
    "supplier_unit_mismatch_reason": "raison_unite_prix_fournisseur",
    "price_difference": "Ecart_Prix",
    "price_change_pct": "Ecart_Prix_percent",
    "fact_unit_price": "Fact_PU_unitaire",
    "invoice_package_quantity": "Fact_Conditionnement",
    "invoice_package_unit": "Fact_unite",
    "invoice_conversion_factor": "Fact_conversion",
    "price_changed": "PU_Modif",
    "change_blocked": "Blocage_Modif",
    "abnormal_change": "Ecart_Prix_Anormal",
    "block_reason": "Raison_du_Blocage",
    "invoice_unit_price": "Fact_PU_Net",
    "adjusted_unit_price": "Fact_PU_Net_GZ",
    "remise_detail": "Detail_Remise",
    "tax_rate": "TVA",
    "margin_category": "Taux_de_Marque",
    "margin_markup": "Taux_de_Marque_Markup",
    "currency": "Monnaie",
    "matched": "Match_Fact_DB",
    "match_method": "Match_Methode",
}

OUTPUT_COLUMNS = [OUTPUT_COLUMN_RENAMES.get(column, column) for column in INTERNAL_OUTPUT_COLUMNS]
OUTPUT_COLUMNS = [
    column for column in OUTPUT_COLUMNS if column not in {"Article_Ref_EAN", "ID_Fournisseur"}
] + ["Article_Ref_EAN", "ID_Fournisseur"]




def compare_invoice_to_database(
    products: pd.DataFrame,
    invoice_lines: pd.DataFrame,
    config: MatchConfig,
) -> pd.DataFrame:
    supplier_products = products[
        products["supplier_code"].astype(str).str.casefold() == str(config.supplier_code).casefold()
    ].copy()

    prepared_lines = _prepare_invoice_lines(invoice_lines)
    rows = [
        _match_line(line, supplier_products, config)
        for _, line in prepared_lines.iterrows()
    ]
    result = pd.DataFrame(rows)
    if result.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    result = _flag_description_matches_for_manual_review(result)
    result = _flag_duplicate_invoice_lines(result)
    result = result[INTERNAL_OUTPUT_COLUMNS].rename(columns=OUTPUT_COLUMN_RENAMES)
    result = result[OUTPUT_COLUMNS]
    return _round_output_numbers(result)


def _flag_description_matches_for_manual_review(result: pd.DataFrame) -> pd.DataFrame:
    flagged = result.copy()
    description_match_mask = flagged["match_method"] == "description"
    if not description_match_mask.any():
        return flagged

    flagged.loc[description_match_mask, "price_changed"] = False
    flagged.loc[description_match_mask, "abnormal_change"] = False
    flagged.loc[description_match_mask, "change_blocked"] = True
    flagged.loc[description_match_mask, "block_reason"] = "reference differente a verifier"
    return flagged


def _flag_duplicate_invoice_lines(result: pd.DataFrame) -> pd.DataFrame:
    flagged = result.copy()
    duplicate_mask = flagged.duplicated(subset=["supplier_article_code"], keep="first")
    if not duplicate_mask.any():
        return flagged

    flagged.loc[duplicate_mask, "price_changed"] = False
    flagged.loc[duplicate_mask, "abnormal_change"] = True
    flagged.loc[duplicate_mask, "change_blocked"] = True
    flagged.loc[duplicate_mask, "block_reason"] = "ligne_dupliquee_facture"
    return flagged


def _round_output_numbers(result: pd.DataFrame) -> pd.DataFrame:
    rounded = result.copy()
    if "Ecart_Prix" in rounded:
        rounded["Ecart_Prix"] = pd.to_numeric(rounded["Ecart_Prix"], errors="coerce").round(3)
    if "Ecart_Prix_Fournisseur" in rounded:
        rounded["Ecart_Prix_Fournisseur"] = (
            pd.to_numeric(rounded["Ecart_Prix_Fournisseur"], errors="coerce").round(3)
        )
    if "Ecart_Prix_percent" in rounded:
        rounded["Ecart_Prix_percent"] = (
            pd.to_numeric(rounded["Ecart_Prix_percent"], errors="coerce")
            .map(_format_percent)
        )
    if "Ecart_Prix_Fournisseur_percent" in rounded:
        rounded["Ecart_Prix_Fournisseur_percent"] = (
            pd.to_numeric(rounded["Ecart_Prix_Fournisseur_percent"], errors="coerce")
            .map(_format_percent)
        )
    return rounded


def _format_percent(value: float) -> str | None:
    if pd.isna(value):
        return None
    return f"{value:.2%}"


def _prepare_invoice_lines(invoice_lines: pd.DataFrame) -> pd.DataFrame:
    lines = invoice_lines.copy()
    required = {"supplier_article_code", "description", "unit_price"}
    missing = required - set(lines.columns)
    if missing:
        raise ValueError(f"Parsed invoice is missing column(s): {', '.join(sorted(missing))}")
    lines["supplier_article_key"] = lines["supplier_article_code"].fillna("").map(normalize_key)
    lines["description_key"] = lines["description"].fillna("").map(normalize_key)
    lines["unit_price"] = pd.to_numeric(lines["unit_price"], errors="coerce")
    if "adjusted_unit_price" not in lines:
        lines["adjusted_unit_price"] = lines["unit_price"]
    lines["adjusted_unit_price"] = pd.to_numeric(lines["adjusted_unit_price"], errors="coerce")
    if "invoice_package_kg" not in lines:
        lines["invoice_package_kg"] = None
    lines["invoice_package_kg"] = pd.to_numeric(lines["invoice_package_kg"], errors="coerce")
    if "invoice_package_quantity" not in lines:
        lines["invoice_package_quantity"] = lines["invoice_package_kg"]
    lines["invoice_package_quantity"] = pd.to_numeric(lines["invoice_package_quantity"], errors="coerce").fillna(1.0)
    if "invoice_package_unit" not in lines:
        lines["invoice_package_unit"] = lines["invoice_package_kg"].map(
            lambda value: "kg" if pd.notna(value) else None
        )
    lines["invoice_package_unit"] = lines["invoice_package_unit"].fillna("U")
    return lines


def _match_line(
    line: pd.Series,
    supplier_products: pd.DataFrame,
    config: MatchConfig,
) -> dict[str, object]:
    match = supplier_products[
        supplier_products["supplier_article_key"] == line["supplier_article_key"]
    ]
    match_method = "supplier_article_code"

    if match.empty:
        stripped_key = _strip_numeric_leading_zero_key(line.get("supplier_article_code"))
        if stripped_key and stripped_key != line["supplier_article_key"]:
            match = supplier_products[supplier_products["supplier_article_key"] == stripped_key]
            match_method = "supplier_article_code_without_leading_zeroes"

    if match.empty and str(config.supplier_code) == "262":
        match = _match_epice_truncated_reference(line, supplier_products)
        match_method = "epice_supplier_article_code_without_last_two_chars"

    if match.empty and config.allow_description_fallback:
        match = supplier_products[
            supplier_products["description_key"] == line["description_key"]
        ]
        match_method = "description"

    if match.empty:
        return _unmatched_row(line)

    product = match.iloc[0]
    current_price = _number_or_none(product.get("current_price"))
    current_cost = _number_or_none(product.get("standard_cost"))
    invoice_price = line["adjusted_unit_price"]
    supplier_unit_ratio = _line_or_product_unit_ratio(line, product)
    package_quantity = _positive_number_or_none(line.get("invoice_package_quantity"))
    package_unit = _normalize_invoice_unit(line.get("invoice_package_unit"))
    conversion_factor = 1.0
    if package_unit == "U":
        supplier_unit_ratio = _conditional_unit_ratio_override(
            line,
            supplier_unit_ratio,
            invoice_price,
            current_cost if current_cost is not None else 0.0,
            config,
        )
        fact_unit_price = invoice_price * supplier_unit_ratio
    else:
        if package_unit == "L":
            conversion_factor = _invoice_liter_to_kg_factor(product.get("supplier_unit_name")) or 1.0
        fact_unit_price = invoice_price / package_quantity / conversion_factor
    difference = fact_unit_price - current_cost if current_cost is not None else None
    pct = difference / current_cost if difference is not None and current_cost else None
    supplier_price_difference = (
        invoice_price - current_price if current_price is not None else None
    )
    supplier_price_pct = (
        supplier_price_difference / current_price
        if supplier_price_difference is not None and current_price
        else None
    )
    supplier_unit_mismatch = _supplier_price_unit_mismatch(
        invoice_price,
        fact_unit_price,
        current_price,
        supplier_unit_ratio,
    )
    supplier_unit_mismatch_reason = (
        "Prix fournisseur Odoo et prix facture semblent utiliser des unités différentes."
        if supplier_unit_mismatch
        else ""
    )
    q_discount = _numeric_or_zero(line.get("q_discount"))
    p_discount = _numeric_or_zero(line.get("p_discount"))
    e_discount = _numeric_or_zero(line.get("e_discount"))
    remise_temp = int(_numeric_or_zero(line.get("remise_temp")) or bool(q_discount or p_discount or e_discount))
    remise_detail = line.get("remise_detail") or _remise_detail(q_discount, p_discount, e_discount)
    change_blocked = bool(
        current_cost is None or (difference is not None and difference < 0 and remise_temp)
    )
    price_changed = bool(
        current_cost is not None
        and not change_blocked
        and (difference < config.borne_inf or difference > config.borne_sup)
    )
    abnormal_change = bool(
        current_cost is not None
        and pct is not None
        and abs(pct) > config.abnormal_ratio
        and (difference < config.borne_inf or difference > config.borne_sup)
    )
    price_for_sale = sale_price(
        fact_unit_price,
        product.get("tax_rate"),
        product.get("margin_category"),
        product.get("margin_markup"),
    )

    return {
        "article_code": product["article_code"],
        "supplier_code": product["supplier_code"],
        "supplier_article_code": product["supplier_article_code"],
        "invoice_description": line["description"],
        "database_description": product["description"],
        "current_price": current_price,
        "standard_cost": product.get("standard_cost"),
        "invoice_unit_price": line["unit_price"],
        "adjusted_unit_price": invoice_price,
        "fact_unit_price": fact_unit_price,
        "invoice_package_quantity": package_quantity,
        "invoice_package_unit": package_unit,
        "invoice_conversion_factor": conversion_factor,
        "supplier_unit_ratio": supplier_unit_ratio,
        "supplier_unit_name": product.get("supplier_unit_name"),
        "supplier_price_difference": supplier_price_difference,
        "supplier_price_change_pct": supplier_price_pct,
        "supplier_unit_mismatch": supplier_unit_mismatch,
        "supplier_unit_mismatch_reason": supplier_unit_mismatch_reason,
        "price_difference": difference,
        "price_change_pct": pct,
        "tax_rate": _numeric_or_zero(product.get("tax_rate")),
        "margin_category": product.get("margin_category"),
        "margin_markup": product.get("margin_markup"),
        "prix_de_vente": price_for_sale,
        "currency": line.get("currency") or product.get("currency"),
        "remise_temp": remise_temp,
        "remise_detail": remise_detail,
        "q_discount": q_discount,
        "g_discount": _numeric_or_zero(line.get("g_discount")),
        "p_discount": p_discount,
        "e_discount": e_discount,
        "fuel_surcharge_pct": _numeric_or_zero(line.get("fuel_surcharge_pct")),
        "matched": True,
        "match_method": match_method,
        "price_changed": price_changed,
        "abnormal_change": abnormal_change,
        "change_blocked": change_blocked,
        "block_reason": (
            "cout_odoo_manquant"
            if current_cost is None
            else _block_reason(change_blocked, abnormal_change, config)
        ),
    }


def _unmatched_row(line: pd.Series) -> dict[str, object]:
    return {
        "article_code": None,
        "supplier_code": None,
        "supplier_article_code": line["supplier_article_code"],
        "invoice_description": line["description"],
        "database_description": None,
        "current_price": None,
        "standard_cost": None,
        "invoice_unit_price": line["unit_price"],
        "adjusted_unit_price": line.get("adjusted_unit_price", line["unit_price"]),
        "fact_unit_price": (
            line.get("adjusted_unit_price", line["unit_price"])
            / (_positive_number_or_none(line.get("invoice_package_quantity")) or _positive_number_or_none(line.get("invoice_package_kg")) or 1.0)
        ),
        "invoice_package_kg": _positive_number_or_none(line.get("invoice_package_kg")),
        "invoice_package_quantity": _positive_number_or_none(line.get("invoice_package_quantity")) or _positive_number_or_none(line.get("invoice_package_kg")) or 1.0,
        "invoice_package_unit": _normalize_invoice_unit(line.get("invoice_package_unit")) or "U",
        "invoice_conversion_factor": 1.0,
        "supplier_unit_ratio": None,
        "supplier_unit_name": None,
        "supplier_price_difference": None,
        "supplier_price_change_pct": None,
        "supplier_unit_mismatch": False,
        "supplier_unit_mismatch_reason": "",
        "price_difference": None,
        "price_change_pct": None,
        "tax_rate": None,
        "margin_category": None,
        "margin_markup": None,
        "prix_de_vente": None,
        "currency": line.get("currency"),
        "remise_temp": int(_numeric_or_zero(line.get("remise_temp"))),
        "remise_detail": line.get("remise_detail") or _remise_detail(
            _numeric_or_zero(line.get("q_discount")),
            _numeric_or_zero(line.get("p_discount")),
            _numeric_or_zero(line.get("e_discount")),
        ),
        "q_discount": _numeric_or_zero(line.get("q_discount")),
        "g_discount": _numeric_or_zero(line.get("g_discount")),
        "p_discount": _numeric_or_zero(line.get("p_discount")),
        "e_discount": _numeric_or_zero(line.get("e_discount")),
        "fuel_surcharge_pct": _numeric_or_zero(line.get("fuel_surcharge_pct")),
        "matched": False,
        "match_method": None,
        "price_changed": False,
        "abnormal_change": False,
        "change_blocked": False,
        "block_reason": None,
    }


def _line_or_product_unit_ratio(line: pd.Series, product: pd.Series) -> float:
    override = line.get("supplier_unit_ratio_override")
    if override is not None and not pd.isna(override):
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    return _numeric_or_zero(product.get("supplier_unit_ratio")) or 1.0


def _conditional_unit_ratio_override(
    line: pd.Series,
    base_ratio: float,
    invoice_price: float,
    current_price: float,
    config: MatchConfig,
) -> float:
    override = line.get("supplier_unit_ratio_override_when_abnormal")
    if override is None or pd.isna(override):
        return base_ratio
    try:
        override_ratio = float(override)
    except (TypeError, ValueError):
        return base_ratio

    base_difference = invoice_price * base_ratio - current_price
    override_difference = invoice_price * override_ratio - current_price
    if _is_abnormal_price_change(base_difference, current_price, config) and not _is_abnormal_price_change(
        override_difference,
        current_price,
        config,
    ):
        return override_ratio
    return base_ratio


def _is_abnormal_price_change(
    difference: float,
    current_price: float,
    config: MatchConfig,
) -> bool:
    if not current_price:
        return False
    pct = difference / current_price
    return bool(
        abs(pct) > config.abnormal_ratio
        and (difference < config.borne_inf or difference > config.borne_sup)
    )


def _strip_numeric_leading_zero_key(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if not text.isdigit():
        return ""
    return text.lstrip("0") or "0"


def _match_epice_truncated_reference(line: pd.Series, supplier_products: pd.DataFrame) -> pd.DataFrame:
    invoice_key = line["supplier_article_key"]
    if not invoice_key:
        return supplier_products.iloc[0:0]

    truncated_keys = supplier_products["supplier_article_key"].astype(str).str[:-2]
    candidates = supplier_products[truncated_keys == invoice_key]
    if len(candidates) == 1:
        return candidates
    return supplier_products.iloc[0:0]


def _numeric_or_zero(value: object) -> float:
    try:
        if pd.isna(value):
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _number_or_none(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(number) else number


def _positive_number_or_none(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number) or number <= 0:
        return None
    return number


def _normalize_invoice_unit(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    normalized = str(value).strip().casefold()
    if normalized in {"kg", "kgs", "kilogramme", "kilogrammes"}:
        return "kg"
    if normalized in {"l", "litre", "litres"}:
        return "L"
    return str(value).strip()


def _invoice_liter_to_kg_factor(supplier_unit_name: object) -> float | None:
    if supplier_unit_name is None or pd.isna(supplier_unit_name):
        return None
    text = str(supplier_unit_name).casefold().replace(",", ".")
    volume_match = re.search(r"(\d+(?:\.\d+)?)\s*l(?:itre|itres)?\b", text)
    weight_match = re.search(r"(\d+(?:\.\d+)?)\s*kg(?:s)?\b", text)
    if not volume_match or not weight_match:
        return None
    volume = float(volume_match.group(1))
    weight = float(weight_match.group(1))
    if volume <= 0 or weight <= 0:
        return None
    return weight / volume


def _supplier_price_unit_mismatch(
    invoice_supplier_price: float,
    invoice_cost: float,
    current_supplier_price: float | None,
    supplier_unit_ratio: float,
) -> bool:
    if (
        current_supplier_price is None
        or current_supplier_price <= 0
        or supplier_unit_ratio <= 0
        or abs(supplier_unit_ratio - 1.0) < 0.01
    ):
        return False
    direct_difference = _relative_difference(invoice_supplier_price, current_supplier_price)
    converted_difference = _relative_difference(invoice_cost, current_supplier_price)
    return direct_difference > 0.30 and converted_difference <= 0.05


def _relative_difference(left: float, right: float) -> float:
    return abs(left - right) / max(abs(left), abs(right), 1e-9)


def _remise_detail(q_discount: float, p_discount: float, e_discount: float) -> str:
    parts = []
    if q_discount:
        parts.append(f"Q*={q_discount:g}")
    if p_discount:
        parts.append(f"P={p_discount:g}")
    if e_discount:
        parts.append(f"E={e_discount:g}")
    return ", ".join(parts)


def _block_reason(change_blocked: bool, abnormal_change: bool, config: MatchConfig) -> str | None:
    if change_blocked:
        return "remise_non_appliquee"
    if abnormal_change:
        return f"ecart de prix > {config.abnormal_ratio:.0%}"
    return None
