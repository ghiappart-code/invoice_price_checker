from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs" / "images"
OUT = ROOT / "output" / "docx" / "documentation_utilisateur_invoice_price_checker.docx"

BLACK = RGBColor(0x00, 0x00, 0x00)
TEXT = RGBColor(0x20, 0x26, 0x33)
BLUE = RGBColor(0x00, 0x4A, 0x8F)
RED = RGBColor(0xC0, 0x21, 0x21)
GREEN = RGBColor(0x0F, 0x7A, 0x37)
ORANGE = RGBColor(0xA3, 0x62, 0x00)
GRAY_FILL = "EEF2F7"
BLUE_FILL = "DCEBFA"
PALE_FILL = "F8FAFC"
BORDER = "D9D9D9"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_borders(cell, color: str = BORDER) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "6")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_cell_margins(cell, top=90, start=110, bottom=90, end=110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in {"top": top, "start": start, "bottom": bottom, "end": end}.items():
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def style_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.7)
    section.bottom_margin = Cm(1.6)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = TEXT
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.12

    title = styles["Title"]
    title.font.name = "Arial"
    title.font.size = Pt(24)
    title.font.bold = True
    title.font.color.rgb = BLACK
    title.paragraph_format.space_after = Pt(12)
    title_pr = title._element.get_or_add_pPr()
    title_borders = title_pr.find(qn("w:pBdr"))
    if title_borders is not None:
        title_pr.remove(title_borders)

    for name, size, before, after in [
        ("Heading 1", 16, 14, 7),
        ("Heading 2", 12, 8, 5),
    ]:
        style = styles[name]
        style.font.name = "Arial"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = BLACK
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)


def add_p(doc: Document, text: str = "", bold: bool = False, color: RGBColor | None = None):
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    return paragraph


def add_code(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.4)
    paragraph.paragraph_format.right_indent = Cm(0.4)
    run = paragraph.add_run(text)
    run.font.name = "Courier New"
    run.font.size = Pt(9.5)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "F4F6F8")
    paragraph._p.get_or_add_pPr().append(shading)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.add_run(item)


def add_numbered(doc: Document, items: list[str]) -> None:
    for index, item in enumerate(items, start=1):
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.55)
        paragraph.paragraph_format.first_line_indent = Cm(-0.55)
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.add_run(f"{index}. ").bold = False
        paragraph.add_run(item)


def add_image(doc: Document, image_name: str, width_cm: float = 15.8) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    run.add_picture(str(IMAGES / image_name), width=Cm(width_cm))


def add_table(doc: Document, headers: list[str], rows: list[list[str]], color_first_col: bool = False) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = True
    header_cells = table.rows[0].cells
    for cell, header in zip(header_cells, headers):
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_shading(cell, BLUE_FILL)
        set_cell_borders(cell)
        set_cell_margins(cell)
        run = cell.paragraphs[0].add_run(header)
        run.bold = True
        run.font.color.rgb = BLACK
        run.font.size = Pt(9.5)

    option_colors = [BLUE, GREEN, ORANGE, RED]
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        for col_index, (cell, value) in enumerate(zip(cells, values)):
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_shading(cell, PALE_FILL if row_index % 2 else "FFFFFF")
            set_cell_borders(cell)
            set_cell_margins(cell)
            paragraph = cell.paragraphs[0]
            run = paragraph.add_run(value)
            run.font.size = Pt(9.2)
            run.font.color.rgb = option_colors[row_index % len(option_colors)] if color_first_col and col_index == 0 else TEXT
            run.bold = color_first_col and col_index == 0
    doc.add_paragraph()


def build() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    style_document(doc)

    doc.add_paragraph("Documentation utilisateur Invoice Price Checker", style="Title")
    add_p(
        doc,
        "Guide factuel pour ouvrir l'application, charger la base articles et la facture, lancer l'analyse, lire les résultats, puis valider une éventuelle mise à jour Odoo.",
    )
    add_p(doc, "Application : https://lmc-rapprochement-factures.streamlit.app/", bold=True, color=BLUE)

    doc.add_heading("1. Ouvrir l'application", level=1)
    add_p(doc, "Ouvrir le lien Streamlit dans un navigateur. Il n'y a pas de commande locale à exécuter pour l'utilisateur final.")
    add_code(doc, "https://lmc-rapprochement-factures.streamlit.app/")
    add_p(doc, "Au premier affichage, aucune base articles ni facture PDF n'est encore chargée. Le bouton Lancer l'analyse reste désactivé.")
    add_image(doc, "01-application-vide.png", 9.8)

    doc.add_page_break()
    doc.add_heading("2. Choisir la source de la base articles", level=1)
    add_p(doc, "Dans la barre latérale gauche, la section Base de données articles permet de choisir comment fournir la base.")
    add_table(
        doc,
        ["Option", "Quand l'utiliser", "Effet"],
        [
            ["Chargement manuel", "Vous avez déjà un fichier de base articles.", "Charger un fichier CSV, XLSX, XLS ou DATA avec Browse files ou par glisser-déposer."],
            ["Télécharger depuis Odoo", "Vous voulez récupérer la base directement depuis Odoo.", "Cliquer sur Charger la base articles depuis Odoo. Un message vert confirme que la base est prête."],
        ],
        color_first_col=True,
    )

    doc.add_heading("3. Charger la facture PDF", level=1)
    add_p(doc, "Choisir le fournisseur, puis charger la facture dans Facture fournisseur PDF. L'application vérifie que le fournisseur choisi correspond au contenu de la facture.")
    add_bullets(
        doc,
        [
            "AGIDRA (329)",
            "DDS (2784)",
            "ECODIS (227)",
            "EKIBIO (358)",
            "HALLE BIO OCCITANIE (3329)",
            "RELAIS VERT (254)",
            "SCOP EPICE (262)",
        ],
    )

    doc.add_heading("4. Vérifier les conditions d'analyse", level=1)
    add_table(
        doc,
        ["Champ", "Défaut", "Rôle"],
        [
            ["Écart minimum à la baisse en EUR", "-0.10", "Une baisse de prix est considérée comme un changement seulement si elle descend sous ce seuil."],
            ["Écart minimum à la hausse en EUR", "0.05", "Une hausse de prix est considérée comme un changement seulement si elle dépasse ce seuil."],
            ["Ratio Écart/Prix actuel anormal", "0.30", "Un écart supérieur à 30 % est isolé pour vérification manuelle."],
        ],
        color_first_col=True,
    )

    doc.add_page_break()
    doc.add_heading("5. Lancer l'analyse", level=1)
    add_p(doc, "Quand la base articles et la facture PDF sont chargées, le bouton Lancer l'analyse devient disponible.")
    add_image(doc, "02-champs-charges.png", 14.0)
    add_p(doc, "Sur cet écran, la base Odoo est chargée, la facture PDF est présente, le fournisseur est sélectionné et le bouton Lancer l'analyse est actif.")

    doc.add_page_break()
    doc.add_heading("6. Lire le résumé des résultats", level=1)
    add_p(doc, "Après l'analyse, les indicateurs en haut de page résument le contrôle.")
    add_image(doc, "03-analyse-lancee.png", 15.5)
    add_table(
        doc,
        ["Indicateur", "Signification"],
        [
            ["Invoice lines", "Nombre de lignes lues dans la facture."],
            ["Matched", "Nombre de lignes retrouvées dans la base articles."],
            ["Price changes", "Nombre de lignes dont le prix change selon les seuils."],
            ["Odoo changes", "Nombre de lignes éligibles pour mise à jour automatique."],
            ["Unmatched", "Nombre de lignes non retrouvées dans la base articles."],
            ["Abnormal", "Nombre de lignes avec écart anormal ou problème à vérifier."],
            ["Blocked", "Nombre de lignes bloquées ou à revoir manuellement."],
        ],
        color_first_col=True,
    )

    doc.add_page_break()
    doc.add_heading("7. Préparer le classeur Excel complet", level=1)
    add_p(doc, "Le bouton Prepare complete review workbook prépare le classeur Excel de contrôle. Après la préparation, Download complete review workbook permet de le télécharger.")
    add_code(doc, "nom_facture_price_review.xlsx")
    add_table(
        doc,
        ["Onglet Excel", "Contenu"],
        [
            ["calculation_notes", "Définitions des colonnes et explication des calculs."],
            ["price_changes", "Prix détectés comme modifiés."],
            ["unmatched", "Lignes non retrouvées dans la base articles."],
            ["abnormal_changes", "Écarts anormaux ou cas à vérifier."],
            ["blocked_or_manual_review", "Lignes bloquées ou exclues de la mise à jour automatique."],
            ["all_checked", "Toutes les lignes contrôlées."],
            ["odoo_update_review", "Lignes préparées pour la mise à jour Odoo."],
        ],
        color_first_col=True,
    )
    add_p(doc, "Lire ce classeur avant toute mise à jour Odoo.")

    doc.add_heading("8. Utiliser les onglets", level=1)
    add_table(
        doc,
        ["Onglet", "Contenu", "À vérifier"],
        [
            ["All invoice lines", "Toutes les lignes analysées.", "Vue complète du contrôle."],
            ["Changed prices", "Lignes dont le prix change.", "Les nouveaux prix détectés."],
            ["Unmatched", "Lignes non retrouvées.", "Les articles à traiter manuellement."],
            ["Abnormal", "Écarts anormaux.", "Les changements trop importants."],
            ["Blocked / manual review", "Lignes bloquées ou à revoir.", "La colonne Raison_du_Blocage."],
            ["Odoo update", "Lignes candidates pour Odoo.", "Les seules lignes envoyables vers Odoo."],
        ],
        color_first_col=True,
    )

    doc.add_page_break()
    doc.add_heading("9. Onglet Changed prices", level=1)
    add_p(doc, "Cet onglet liste les articles pour lesquels l'application détecte un changement de prix.")
    add_image(doc, "04-changements-prix.png", 15.5)
    add_table(
        doc,
        ["Bouton", "Effet"],
        [
            ["Download changed prices CSV", "Télécharge les changements de prix au format CSV."],
            ["Download changed prices Excel", "Télécharge les changements de prix au format Excel."],
        ],
        color_first_col=True,
    )

    doc.add_page_break()
    doc.add_heading("10. Valider la mise à jour Odoo", level=1)
    add_p(doc, "La section Automatic Odoo update apparaît lorsqu'il existe des changements de prix éligibles.")
    add_image(doc, "05-mise-a-jour-odoo.png", 14.2)
    doc.add_heading("Avant de cliquer sur Update Odoo prices", level=2)
    add_numbered(
        doc,
        [
            "Télécharger le classeur complet avec Prepare complete review workbook puis Download complete review workbook.",
            "Lire les onglets unmatched, abnormal_changes et blocked_or_manual_review.",
            "Vérifier l'onglet Odoo update dans l'application.",
            "Cocher I have reviewed the rows above and I want to update Odoo prices.",
            "Cliquer sur Update Odoo prices.",
        ],
    )
    add_p(doc, "Le bouton Update Odoo prices reste désactivé tant que la case de confirmation n'est pas cochée.")

    doc.add_page_break()
    doc.add_heading("11. Règles importantes", level=1)
    add_bullets(
        doc,
        [
            "L'analyse seule ne modifie jamais Odoo.",
            "La mise à jour Odoo demande une confirmation explicite par case à cocher.",
            "Les lignes Unmatched ne sont pas envoyées automatiquement vers Odoo.",
            "Les lignes Abnormal doivent être relues manuellement.",
            "Les lignes Blocked / manual review ne sont pas appliquées automatiquement.",
            "Pour RELAIS VERT et HALLE BIO OCCITANIE, la ligne GAZOLE est traitée comme une surcharge en pourcentage.",
            "Les produits de catégorie Fruits & Légumes sont exclus de la base avant rapprochement.",
            "Pour RELAIS VERT, une baisse est bloquée si Q*, P ou E est non nul. La colonne G ne bloque pas les baisses.",
        ],
    )

    doc.add_heading("12. Séquence conseillée", level=1)
    add_numbered(
        doc,
        [
            "Ouvrir https://lmc-rapprochement-factures.streamlit.app/.",
            "Choisir Chargement manuel ou Télécharger depuis Odoo.",
            "Charger ou télécharger la base articles.",
            "Choisir le fournisseur.",
            "Charger la facture PDF.",
            "Vérifier les conditions d'analyse.",
            "Cliquer sur Lancer l'analyse.",
            "Lire le résumé des résultats.",
            "Préparer puis télécharger le classeur complet.",
            "Vérifier les onglets de contrôle.",
            "Si tout est correct, vérifier l'onglet Odoo update.",
            "Cocher la case de confirmation.",
            "Cliquer sur Update Odoo prices.",
            "Télécharger le rapport de mise à jour.",
        ],
    )

    doc.core_properties.title = "Documentation utilisateur Invoice Price Checker"
    doc.core_properties.subject = "Guide utilisateur pour le rapprochement des factures fournisseurs"
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
