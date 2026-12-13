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
    "invoice_quantity",
    "invoice_unit_quantity",
    "invoice_unit_code",
    "invoice_density_factor",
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
    "invoice_quantity": "Fact_QTE_brut",
    "invoice_unit_quantity": "Fact_QTE_unit",
    "invoice_unit_code": "Fact_unite",
    "invoice_density_factor": "Fact_densité",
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
    if "invoice_quantity" not in lines:
        lines["invoice_quantity"] = lines.get("quantity")
    lines["invoice_quantity"] = pd.to_numeric(lines["invoice_quantity"], errors="coerce")
    if "invoice_package_quantity" not in lines:
        lines["invoice_package_quantity"] = lines["invoice_package_kg"]
    lines["invoice_package_quantity"] = pd.to_numeric(lines["invoice_package_quantity"], errors="coerce")
    if "invoice_package_unit" not in lines:
        lines["invoice_package_unit"] = None
    if "conditionnement" not in lines:
        lines["conditionnement"] = ""
    for idx, line in lines.iterrows():
        package_quantity = _positive_number_or_none(line.get("invoice_package_quantity"))
        package_unit = _normalize_invoice_unit(line.get("invoice_package_unit"))
        parsed_quantity, parsed_unit = _package_measure_from_text(
            " ".join(
                str(value)
                for value in (line.get("description"), line.get("conditionnement"))
                if value is not None and not pd.isna(value)
            )
        )
        if package_quantity is None or package_unit is None or (
            package_unit == "kg" and parsed_unit == "L"
        ):
            if parsed_quantity is not None:
                package_quantity = parsed_quantity
            if parsed_unit is not None:
                package_unit = parsed_unit
            if package_quantity is not None:
                lines.at[idx, "invoice_package_quantity"] = package_quantity
            if package_unit is not None:
                lines.at[idx, "invoice_package_unit"] = package_unit
    if "invoice_adjustment_quantity" not in lines:
        lines["invoice_adjustment_quantity"] = lines["invoice_package_quantity"]
    lines["invoice_adjustment_quantity"] = pd.to_numeric(
        lines["invoice_adjustment_quantity"], errors="coerce"
    ).fillna(1.0)
    if "invoice_unit_code" not in lines:
        lines["invoice_unit_code"] = lines.get("unit")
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
    invoice_unit_code = line.get("invoice_unit_code")
    if invoice_unit_code is None or pd.isna(invoice_unit_code):
        invoice_unit_code = line.get("invoice_package_unit") or "U"
    invoice_unit_quantity, density_factor, conversion_review = _fact_unit_conversion(
        line,
        product,
        supplier_unit_ratio,
    )
    fact_unit_price = invoice_price / invoice_unit_quantity / density_factor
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
        current_cost is None
        or conversion_review
        or (difference is not None and difference < 0 and remise_temp)
    )
    price_changed = bool(
        current_cost is not None
        and not change_blocked
        and (difference < config.borne_inf or difference > config.borne_sup)
    )
    abnormal_change = bool(
        conversion_review
        or (
            current_cost is not None
            and pct is not None
            and abs(pct) > config.abnormal_ratio
            and (difference < config.borne_inf or difference > config.borne_sup)
        )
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
        "invoice_quantity": line.get("invoice_quantity"),
        "invoice_unit_quantity": invoice_unit_quantity,
        "invoice_unit_code": invoice_unit_code,
        "fact_unit_price": fact_unit_price,
        "invoice_density_factor": density_factor,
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
            "conversion_unite_a_verifier"
            if conversion_review
            else "cout_odoo_manquant"
            if current_cost is None
            else _block_reason(change_blocked, abnormal_change, config)
        ),
    }


def _fact_unit_conversion(
    line: pd.Series,
    product: pd.Series,
    supplier_unit_ratio: float,
) -> tuple[float, float, bool]:
    """Return package quantity, L-to-kg density, and whether review is needed."""
    product_unit = product.get("product_uom_name")
    supplier_unit = product.get("supplier_unit_name")
    purchase_unit = product.get("product_purchase_uom_name")
    target_family = _unit_family(product_unit, other_as_unit=True)
    invoice_family = _unit_family(line.get("invoice_unit_code"))
    package_quantity = _positive_number_or_none(line.get("invoice_package_quantity"))
    package_unit = _unit_family(line.get("invoice_package_unit"))
    supplier_unit_text = " ".join(
        str(value)
        for value in (supplier_unit, purchase_unit)
        if value is not None and not pd.isna(value)
    )
    supplier_density = _invoice_liter_to_kg_factor(supplier_unit_text)
    supplier_volume, supplier_mass = _volume_mass_from_text(supplier_unit_text)
    ratio = _positive_number_or_none(product.get("supplier_unit_ratio")) or supplier_unit_ratio or 1.0
    quantity = 1.0
    density = 1.0
    review = False

    # Older local exports do not contain the product's stock unit. Preserve
    # their existing behavior until the database is refreshed from Odoo.
    if target_family == "unknown":
        raw_package_unit = _normalize_invoice_unit(line.get("invoice_package_unit"))
        if raw_package_unit in {None, "U"}:
            quantity = 1.0 / ratio if ratio > 0 else 1.0
        else:
            quantity = (
                _positive_number_or_none(line.get("invoice_adjustment_quantity"))
                or package_quantity
                or _positive_number_or_none(line.get("invoice_package_kg"))
                or 1.0
            )
        if raw_package_unit == "L":
            density = supplier_density or 1.0
        return quantity, density, False

    if target_family == invoice_family:
        return 1.0, 1.0, False

    if target_family == "kg":
        if _unit_family(supplier_unit) == "kg":
            return 1.0, 1.0, False

        if invoice_family == "L":
            density = supplier_density or 1.0
            review = supplier_density is None
            return 1.0, density, review

        if package_unit == "kg" and package_quantity is not None:
            quantity = package_quantity
            if (
                invoice_family not in {"unit", "package"}
                and _line_total_confirms_quantity_price(line, package_quantity)
            ):
                quantity = 1.0
            return quantity, 1.0, False

        if package_unit == "L" and package_quantity is not None:
            density = supplier_density or 1.0
            review = supplier_density is None
            if (
                invoice_family == "unknown"
                and _line_total_confirms_quantity_price(line, package_quantity)
            ):
                return 1.0, density, review
            return package_quantity, density, review

        if supplier_density is not None and supplier_volume and supplier_mass:
            # A package sold as PCE/COL contains the full volume stated in its
            # supplier unit; density converts that volume to the product's kg.
            if (
                invoice_family == "unknown"
                and _line_total_confirms_quantity_price(line, supplier_volume)
            ):
                return 1.0, supplier_density, False
            return supplier_volume, supplier_density, False

        supplier_mass_only = _mass_from_text(supplier_unit_text)
        if supplier_mass_only is not None:
            if (
                invoice_family == "unknown"
                and _line_total_confirms_quantity_price(line, supplier_mass_only)
            ):
                return 1.0, 1.0, False
            return supplier_mass_only, 1.0, False

        if ratio < 0.999:
            return 1.0 / ratio, 1.0, False

        # A kg-valued product priced by a piece/colis needs a known content
        # quantity; otherwise it must not be updated from an unnormalized PU.
        review = invoice_family in {"unit", "package", "unknown"}
        return 1.0, 1.0, review

    if target_family == "L":
        if package_unit == "L" and package_quantity is not None:
            return package_quantity, 1.0, False
        if supplier_volume is not None and ratio < 0.999 and invoice_family in {"unit", "package"}:
            return supplier_volume, 1.0, False
        return 1.0, 1.0, False

    # Count-based Odoo units (piece, bottle, bunch, etc.). A PCE is already
    # one product unit; a COL uses the reliable Odoo unit ratio when present.
    if invoice_family == "package" and ratio < 0.999:
        return 1.0 / ratio, 1.0, False
    if invoice_family == "unknown" and ratio < 0.999:
        return 1.0 / ratio, 1.0, False
    return 1.0, 1.0, False


def _line_total_confirms_quantity_price(line: pd.Series, expected_quantity: float) -> bool:
    quantity = _positive_number_or_none(line.get("invoice_quantity"))
    unit_price = _positive_number_or_none(line.get("unit_price"))
    amount = _number_or_none(line.get("line_amount"))
    if quantity is None or unit_price is None or amount is None:
        return False
    package_count = quantity / expected_quantity if expected_quantity else 0
    quantity_matches = (
        package_count >= 1
        and abs(package_count - round(package_count)) <= max(0.01, package_count * 0.005)
    )
    total_matches = abs(quantity * unit_price - amount) < 0.03
    return quantity_matches and total_matches


def _unmatched_row(line: pd.Series) -> dict[str, object]:
    invoice_unit_code = line.get("invoice_unit_code")
    if invoice_unit_code is None or pd.isna(invoice_unit_code):
        invoice_unit_code = line.get("invoice_package_unit")
        if invoice_unit_code is None or pd.isna(invoice_unit_code):
            invoice_unit_code = "U"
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
        "invoice_quantity": line.get("invoice_quantity"),
        "invoice_unit_quantity": _positive_number_or_none(
            line.get("invoice_adjustment_quantity")
        ) or _positive_number_or_none(line.get("invoice_package_quantity")) or 1.0,
        "invoice_unit_code": invoice_unit_code,
        "fact_unit_price": (
            line.get("adjusted_unit_price", line["unit_price"])
            / (_positive_number_or_none(line.get("invoice_adjustment_quantity")) or _positive_number_or_none(line.get("invoice_package_quantity")) or _positive_number_or_none(line.get("invoice_package_kg")) or 1.0)
        ),
        "invoice_density_factor": 1.0,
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


def _unit_family(value: object, other_as_unit: bool = False) -> str:
    if value is None or pd.isna(value):
        return "unknown"
    normalized = normalize_key(value)
    if normalized in {"kg", "kgs", "kilogramme", "kilogrammes"}:
        return "kg"
    if normalized in {"l", "litre", "litres", "liter", "liters"}:
        return "L"
    if normalized in {"pce", "piece", "pieces", "unite", "unites", "unit", "units"}:
        return "unit"
    if normalized in {"col", "colis", "carton", "cartons", "ctn", "case", "cases", "pack", "paquet"}:
        return "package"
    # In particular, do not interpret KGV as KG: its meaning is not verified.
    if other_as_unit and normalized:
        return "unit"
    return "unknown"


def _package_measure_from_text(text: object) -> tuple[float | None, str | None]:
    if text is None or pd.isna(text):
        return None, None
    matches = re.findall(
        r"(?<![\d/])(\d+(?:[.,]\d+)?)\s*(kgs?|kilogrammes?|litres?|liters?|l)\b",
        str(text),
        re.IGNORECASE,
    )
    # Prefer package volume when the label also gives its kg equivalent
    # (for example 3L / 4.146kg); the latter is represented by density.
    volume_matches = [
        match for match in matches if not match[1].casefold().startswith(("kg", "kilo"))
    ]
    for quantity_text, unit_text in volume_matches or matches:
        quantity = _number_or_none(str(quantity_text).replace(",", "."))
        if quantity is None or quantity <= 0:
            continue
        unit = "kg" if unit_text.casefold().startswith(("kg", "kilo")) else "L"
        return quantity, unit
    return None, None


def _volume_mass_from_text(text: object) -> tuple[float | None, float | None]:
    if text is None or pd.isna(text):
        return None, None
    normalized = str(text).casefold().replace(",", ".")
    volume_match = re.search(r"(\d+(?:\.\d+)?)\s*l(?:itre|itres|iter|iters)?\b", normalized)
    mass_match = re.search(r"(\d+(?:\.\d+)?)\s*kg(?:s)?\b", normalized)
    volume = float(volume_match.group(1)) if volume_match else None
    mass = float(mass_match.group(1)) if mass_match else None
    return volume, mass


def _mass_from_text(text: object) -> float | None:
    if text is None or pd.isna(text):
        return None
    normalized = str(text).casefold().replace(",", ".")
    match = re.search(r"(?<![\d/])(\d+(?:\.\d+)?)\s*kg(?:s)?\b", normalized)
    return float(match.group(1)) if match else None


def _invoice_liter_to_kg_factor(supplier_unit_name: object) -> float | None:
    if supplier_unit_name is None or pd.isna(supplier_unit_name):
        return None
    text = str(supplier_unit_name).casefold().replace(",", ".")
    volume_match = re.search(r"(\d+(?:\.\d+)?)\s*l(?:itre|itres|iter|iters)?\b", text)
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
