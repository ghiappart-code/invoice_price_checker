from __future__ import annotations

import re
from datetime import datetime
from typing import BinaryIO

import pandas as pd

from invoice_price_checker.models import ParsedInvoice
from invoice_price_checker.suppliers.base import SupplierInvoiceParser
from invoice_price_checker.text import parse_decimal


class RelaisVertParser(SupplierInvoiceParser):
    supplier_code = "254"
    display_name = "RELAIS VERT"
    PRODUCT_AREA_Y_MIN = 280

    def parse(self, file: BinaryIO) -> ParsedInvoice:
        import fitz

        file.seek(0)
        data = file.read()
        records: list[dict[str, object]] = []
        metadata: dict[str, object] = {
            "supplier_code": self.supplier_code,
            "parser": self.__class__.__name__,
        }

        with fitz.open(stream=data, filetype="pdf") as doc:
            full_text = "\n".join(page.get_text() for page in doc)
            metadata["invoice_number"] = self._find_invoice_number(full_text)
            metadata["invoice_date"] = self._find_invoice_date(full_text)
            fuel_pct = self._find_fuel_surcharge_pct(full_text)
            metadata["taxe_gazole"] = f"{fuel_pct:g}%"

            for page_index, page in enumerate(doc, start=1):
                records.extend(self._parse_page(page, page_index, fuel_pct))

        lines = pd.DataFrame(records)
        metadata["line_count"] = len(lines)
        return ParsedInvoice(
            supplier_code=self.supplier_code,
            invoice_number=metadata["invoice_number"],
            invoice_date=None,
            lines=lines,
            metadata=metadata,
        )

    def _parse_page(self, page: object, page_index: int, fuel_pct: float) -> list[dict[str, object]]:
        page_words = [
            (x0, y0, x1, y1, text)
            for x0, y0, x1, y1, text, *_ in page.get_text("words")
            if y0 <= 780
        ]
        product_area_y_min = self._product_area_start_y(page_words)
        words = [
            word
            for word in page_words
            if product_area_y_min <= word[1]
        ]
        words.sort(key=lambda item: (item[1], item[0]))

        starts: list[tuple[float, str]] = []
        for word in words:
            x0, y0, *_ = word
            if not 38 <= x0 <= 80:
                continue
            reference = self._reference_from_words([word])
            if reference is not None and self._has_product_columns(word, words):
                starts.append((y0, reference))

        starts.sort(key=lambda item: item[0])
        product_rows: list[dict[str, object]] = []
        for index, (start_y, reference) in enumerate(starts):
            next_y = starts[index + 1][0] if index + 1 < len(starts) else 790
            items = [
                word
                for word in words
                if start_y - 2 <= word[1] < next_y - 2
            ]
            row = self._row_from_items(reference, items, page_index, fuel_pct)
            if row:
                product_rows.append(row)
        return product_rows

    def _has_product_columns(self, reference_word: tuple, words: list[tuple]) -> bool:
        """Reject reference-like values without matching product row data."""
        row_y = reference_word[1]
        same_row = [word for word in words if abs(word[1] - row_y) <= 3]
        has_designation = any(85 <= word[0] <= 255 for word in same_row)
        has_other_column = any(255 < word[0] <= 542 for word in same_row)
        return has_designation and has_other_column

    def _product_area_start_y(self, words: list[tuple]) -> float:
        """Find this page's product area from its table header when available."""
        header_words: list[tuple] = []
        for word in words:
            x0, y0, _x1, y1, text = word
            label = text.strip().lower().rstrip(".:/")
            if 38 <= x0 <= 80 and label.startswith("réf"):
                header_words.append(("reference", y0, y1))
            elif 38 <= x0 <= 80 and label == "ean":
                header_words.append(("ean", y0, y1))
            elif 85 <= x0 <= 255 and label.startswith("désignation"):
                header_words.append(("designation", y0, y1))

        # The labels may be split or vertically offset slightly in the PDF.
        # Require all three columns to avoid mistaking page text for a header.
        for reference in header_words:
            nearby = [
                header
                for header in header_words
                if abs(header[1] - reference[1]) <= 12
            ]
            if {header[0] for header in nearby} >= {"reference", "ean", "designation"}:
                return max(header[2] for header in nearby) + 1

        # Keep the supplier-specific fallback for pages without a detectable
        # table header, including the separate Halle Bio parser's override.
        return self.PRODUCT_AREA_Y_MIN

    def _row_from_items(
        self,
        reference: str,
        items: list[tuple],
        page_index: int,
        fuel_pct: float,
    ) -> dict[str, object]:
        description = " ".join(item[4] for item in items if 85 <= item[0] <= 255)
        if "GAZOLE" in description.upper():
            return {}
        package_quantity, package_unit = self._package_measure(description)
        unit_code = self._text_in_band(items, 255, 280)
        unit_price = self._number_in_band(items, 480, 512)
        gross_price = self._number_in_band(items, 390, 420)
        q_discount = self._number_in_band(items, 420, 435) or 0.0
        g_discount = self._number_in_band(items, 435, 450) or 0.0
        p_discount = self._number_in_band(items, 450, 463) or 0.0
        e_discount = self._number_in_band(items, 463, 477) or 0.0
        quantity = self._number_in_band(items, 360, 382)
        amount = self._number_in_band(items, 515, 542)
        adjustment_quantity = package_quantity or 1.0
        if (
            package_unit == "kg"
            and (unit_code or "").strip().upper() not in {"PCE", "COL", "COLIS", "CARTON"}
            and quantity is not None
            and package_quantity is not None
            and unit_price is not None
            and amount is not None
            and abs(quantity - package_quantity) <= max(0.03, package_quantity * 0.005)
            and abs(quantity * unit_price - amount) < 0.03
        ):
            # The invoice quantity/weight and line total show that PU Net is
            # already priced per kg; keep the package weight as raw quantity,
            # but do not divide the unit price by it again.
            adjustment_quantity = 1.0

        adjusted_price = unit_price * (1 + fuel_pct / 100) if unit_price is not None else None
        remise_temp = int(bool(q_discount or p_discount or e_discount))
        remise_parts = []
        if q_discount:
            remise_parts.append(f"Q*={q_discount:g}")
        if p_discount:
            remise_parts.append(f"P={p_discount:g}")
        if e_discount:
            remise_parts.append(f"E={e_discount:g}")
        remise_detail = ", ".join(remise_parts)

        return {
            "supplier_article_code": reference,
            "description": description,
            "quantity": quantity,
            "invoice_quantity": quantity,
            "invoice_adjustment_quantity": adjustment_quantity,
            "invoice_unit_code": unit_code,
            "unit_price": unit_price,
            "adjusted_unit_price": adjusted_price,
            "invoice_package_quantity": package_quantity,
            "invoice_package_unit": package_unit,
            "invoice_package_kg": package_quantity if package_unit == "kg" else None,
            "currency": "EUR",
            "q_discount": q_discount,
            "g_discount": g_discount,
            "p_discount": p_discount,
            "e_discount": e_discount,
            "fuel_surcharge_pct": fuel_pct,
            "remise_temp": remise_temp,
            "remise_detail": remise_detail,
            "supplier_unit_ratio_override_when_abnormal": self._unit_ratio_override_when_abnormal(quantity, unit_price, amount),
            "gross_unit_price": gross_price,
            "line_amount": amount,
            "page": page_index,
        }

    def _package_measure(self, description: str) -> tuple[float | None, str | None]:
        match = re.search(
            r"(?<![\d/])(\d+(?:[.,]\d+)?)\s*(?:kgs?|kilogrammes?)\b",
            description,
            re.IGNORECASE,
        )
        if not match:
            return None, None
        quantity = parse_decimal(match.group(1))
        return (quantity, "kg") if quantity is not None and quantity > 0 else (None, None)

    def _text_in_band(self, items: list[tuple], x_min: float, x_max: float) -> str | None:
        values = [
            item[4].strip()
            for item in items
            if x_min <= item[0] <= x_max and item[4].strip()
        ]
        return values[0] if values else None

    def _reference_from_words(self, words: list[tuple]) -> str | None:
        candidates = [word[4] for word in words]
        for candidate in candidates:
            cleaned = candidate.strip()
            if cleaned.startswith("BL"):
                continue
            if cleaned.isdigit() and len(cleaned) == 13:
                continue
            if re.fullmatch(r"[A-Z0-9]{3,6}", cleaned):
                return cleaned
        return None

    def _number_in_band(self, items: list[tuple], x_min: float, x_max: float) -> float | None:
        values = [
            parse_decimal(item[4])
            for item in items
            if x_min <= item[0] <= x_max and parse_decimal(item[4]) is not None
        ]
        return values[0] if values else None

    def _unit_ratio_override_when_abnormal(
        self,
        quantity: float | None,
        unit_price: float | None,
        amount: float | None,
    ) -> float | None:
        if quantity is None or unit_price is None or amount is None:
            return None
        if abs(quantity * unit_price - amount) < 0.03:
            return 1.0
        return None

    def _find_invoice_number(self, text: str) -> str | None:
        match = re.search(r"\bFC\d+\b", text)
        return match.group(0) if match else None

    def _find_invoice_date(self, text: str) -> str | None:
        match = re.search(r"\b\d{2}/\d{2}/\d{4}\b", text)
        if not match:
            return None
        try:
            return datetime.strptime(match.group(0), "%d/%m/%Y").date().isoformat()
        except ValueError:
            return match.group(0)

    def _find_fuel_surcharge_pct(self, text: str) -> float:
        match = re.search(r"GAZOLE\s*:\s*([0-9]+(?:[,.][0-9]+)?)\s*%", text, re.IGNORECASE)
        if not match:
            return 0.0
        return parse_decimal(match.group(1)) or 0.0
