from __future__ import annotations

from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "images"
OUT = ROOT / "output" / "pdf" / "documentation_utilisateur_invoice_price_checker.pdf"


def styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "DocTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=24,
            leading=30,
            textColor=colors.HexColor("#2d3142"),
            spaceAfter=14,
        ),
        "h1": ParagraphStyle(
            "H1",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=colors.HexColor("#2d3142"),
            spaceBefore=12,
            spaceAfter=7,
        ),
        "h2": ParagraphStyle(
            "H2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#2d3142"),
            spaceBefore=8,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "Body",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.6,
            leading=13,
            textColor=colors.HexColor("#202633"),
            alignment=TA_LEFT,
            spaceAfter=5,
        ),
        "small": ParagraphStyle(
            "Small",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#4b5563"),
            spaceAfter=4,
        ),
        "link": ParagraphStyle(
            "Link",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor("#004a8f"),
            spaceAfter=10,
        ),
        "code": ParagraphStyle(
            "Code",
            parent=base["Code"],
            fontName="Courier",
            fontSize=8.8,
            leading=11,
            backColor=colors.HexColor("#f4f6f8"),
            borderColor=colors.HexColor("#d7dde5"),
            borderWidth=0.4,
            borderPadding=5,
            spaceAfter=6,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.4,
            leading=12,
            leftIndent=8,
            textColor=colors.HexColor("#202633"),
        ),
    }


S = styles()


def p(text: str, style: str = "body"):
    return Paragraph(text, S[style])


def bullets(items):
    return ListFlowable(
        [ListItem(p(item, "bullet"), leftIndent=10) for item in items],
        bulletType="bullet",
        start="circle",
        leftIndent=14,
        bulletFontSize=6,
    )


def table(rows, widths):
    t = Table(rows, colWidths=widths, hAlign="LEFT", repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#2d3142")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.1),
                ("LEADING", (0, 0), (-1, -1), 10.2),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9dee7")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def img(name: str, max_width: float = 16.2 * cm, max_height: float = 18.5 * cm):
    path = IMG / name
    with PILImage.open(path) as image:
        width, height = image.size
    ratio = min(max_width / width, max_height / height)
    return Image(str(path), width=width * ratio, height=height * ratio)


def code(text: str):
    return p(text.replace("\n", "<br/>"), "code")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#667085"))
    canvas.drawString(1.7 * cm, 1.1 * cm, "Invoice Price Checker - Documentation utilisateur")
    canvas.drawRightString(19.3 * cm, 1.1 * cm, f"Page {doc.page}")
    canvas.restoreState()


def build():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=A4,
        rightMargin=1.6 * cm,
        leftMargin=1.6 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.6 * cm,
        title="Documentation utilisateur - Invoice Price Checker",
    )
    story = []
    story.append(p("Documentation utilisateur - Invoice Price Checker", "title"))
    story.append(
        p(
            "Guide factuel pour ouvrir l'application, charger la base articles et la facture, lancer l'analyse, lire les resultats, puis valider une eventuelle mise a jour Odoo."
        )
    )
    story.append(p("Application : https://lmc-rapprochement-factures.streamlit.app/", "link"))

    story.append(p("1. Ouvrir l'application", "h1"))
    story.append(p("Ouvrir le lien Streamlit dans un navigateur. Il n'y a pas de commande locale a executer pour l'utilisateur final."))
    story.append(code("https://lmc-rapprochement-factures.streamlit.app/"))
    story.append(p("Au premier affichage, aucune base articles ni facture PDF n'est encore chargee. Le bouton Lancer l'analyse reste desactive.", "small"))
    story.append(img("01-application-vide.png"))
    story.append(PageBreak())

    story.append(p("2. Choisir la source de la base articles", "h1"))
    story.append(p("Dans la barre laterale gauche, la section Base de donnees articles permet de choisir comment fournir la base."))
    story.append(
        table(
            [
                [p("Option", "small"), p("Quand l'utiliser", "small"), p("Effet", "small")],
                [p("Chargement manuel", "small"), p("Vous avez deja un fichier de base articles.", "small"), p("Charger un fichier CSV, XLSX, XLS ou DATA avec Browse files ou par glisser-deposer.", "small")],
                [p("Telecharger depuis Odoo", "small"), p("Vous voulez recuperer la base directement depuis Odoo.", "small"), p("Cliquer sur Charger la base articles depuis Odoo. Un message vert confirme que la base est prete.", "small")],
            ],
            [4.0 * cm, 5.5 * cm, 6.4 * cm],
        )
    )
    story.append(p("3. Charger la facture PDF", "h1"))
    story.append(p("Choisir le fournisseur, puis charger la facture dans Facture fournisseur PDF. L'application verifie que le fournisseur choisi correspond au contenu de la facture."))
    story.append(
        bullets(
            [
                "AGIDRA (329)",
                "DDS (2784)",
                "ECODIS (227)",
                "EKIBIO (358)",
                "HALLE BIO OCCITANIE (3329)",
                "RELAIS VERT (254)",
                "SCOP EPICE (262)",
            ]
        )
    )
    story.append(p("4. Verifier les conditions d'analyse", "h1"))
    story.append(
        table(
            [
                [p("Champ", "small"), p("Defaut", "small"), p("Role", "small")],
                [p("Ecart minimum a la baisse en EUR", "small"), p("-0.10", "small"), p("Une baisse est consideree comme un changement seulement si elle descend sous ce seuil.", "small")],
                [p("Ecart minimum a la hausse en EUR", "small"), p("0.05", "small"), p("Une hausse est consideree comme un changement seulement si elle depasse ce seuil.", "small")],
                [p("Ratio Ecart/Prix actuel anormal", "small"), p("0.30", "small"), p("Un ecart superieur a 30 % est isole pour verification manuelle.", "small")],
            ],
            [6.1 * cm, 2.0 * cm, 7.8 * cm],
        )
    )
    story.append(PageBreak())

    story.append(p("5. Lancer l'analyse", "h1"))
    story.append(p("Quand la base articles et la facture PDF sont chargees, le bouton Lancer l'analyse devient disponible."))
    story.append(img("02-champs-charges.png"))
    story.append(p("Sur cet ecran, la base Odoo est chargee, la facture PDF est presente, le fournisseur est selectionne et le bouton Lancer l'analyse est actif.", "small"))
    story.append(PageBreak())

    story.append(p("6. Lire le resume des resultats", "h1"))
    story.append(p("Apres l'analyse, les indicateurs en haut de page resument le controle."))
    story.append(img("03-analyse-lancee.png"))
    story.append(
        table(
            [
                [p("Indicateur", "small"), p("Signification", "small")],
                [p("Invoice lines", "small"), p("Nombre de lignes lues dans la facture.", "small")],
                [p("Matched", "small"), p("Nombre de lignes retrouvees dans la base articles.", "small")],
                [p("Price changes", "small"), p("Nombre de lignes dont le prix change selon les seuils.", "small")],
                [p("Odoo changes", "small"), p("Nombre de lignes eligibles pour mise a jour automatique.", "small")],
                [p("Unmatched", "small"), p("Nombre de lignes non retrouvees dans la base articles.", "small")],
                [p("Abnormal", "small"), p("Nombre de lignes avec ecart anormal ou probleme a verifier.", "small")],
                [p("Blocked", "small"), p("Nombre de lignes bloquees ou a revoir manuellement.", "small")],
            ],
            [4.0 * cm, 11.8 * cm],
        )
    )
    story.append(PageBreak())

    story.append(p("7. Preparer le classeur Excel complet", "h1"))
    story.append(p("Le bouton Prepare complete review workbook prepare le classeur Excel de controle. Apres la preparation, Download complete review workbook permet de le telecharger."))
    story.append(code("nom_facture_price_review.xlsx"))
    story.append(
        table(
            [
                [p("Onglet Excel", "small"), p("Contenu", "small")],
                [p("calculation_notes", "small"), p("Definitions des colonnes et explication des calculs.", "small")],
                [p("price_changes", "small"), p("Prix detectes comme modifies.", "small")],
                [p("unmatched", "small"), p("Lignes non retrouvees dans la base articles.", "small")],
                [p("abnormal_changes", "small"), p("Ecarts anormaux ou cas a verifier.", "small")],
                [p("blocked_or_manual_review", "small"), p("Lignes bloquees ou exclues de la mise a jour automatique.", "small")],
                [p("all_checked", "small"), p("Toutes les lignes controlees.", "small")],
                [p("odoo_update_review", "small"), p("Lignes preparees pour la mise a jour Odoo.", "small")],
            ],
            [5.1 * cm, 10.7 * cm],
        )
    )
    story.append(p("Lire ce classeur avant toute mise a jour Odoo.", "small"))

    story.append(p("8. Utiliser les onglets", "h1"))
    story.append(
        table(
            [
                [p("Onglet", "small"), p("Contenu", "small"), p("A verifier", "small")],
                [p("All invoice lines", "small"), p("Toutes les lignes analysees.", "small"), p("Vue complete du controle.", "small")],
                [p("Changed prices", "small"), p("Lignes dont le prix change.", "small"), p("Les nouveaux prix detectes.", "small")],
                [p("Unmatched", "small"), p("Lignes non retrouvees.", "small"), p("Les articles a traiter manuellement.", "small")],
                [p("Abnormal", "small"), p("Ecarts anormaux.", "small"), p("Les changements trop importants.", "small")],
                [p("Blocked / manual review", "small"), p("Lignes bloquees ou a revoir.", "small"), p("La colonne Raison_du_Blocage.", "small")],
                [p("Odoo update", "small"), p("Lignes candidates pour Odoo.", "small"), p("Les seules lignes envoyables vers Odoo.", "small")],
            ],
            [4.5 * cm, 5.6 * cm, 5.7 * cm],
        )
    )
    story.append(PageBreak())

    story.append(p("9. Onglet Changed prices", "h1"))
    story.append(p("Cet onglet liste les articles pour lesquels l'application detecte un changement de prix."))
    story.append(img("04-changements-prix.png"))
    story.append(
        table(
            [
                [p("Bouton", "small"), p("Effet", "small")],
                [p("Download changed prices CSV", "small"), p("Telecharge les changements de prix au format CSV.", "small")],
                [p("Download changed prices Excel", "small"), p("Telecharge les changements de prix au format Excel.", "small")],
            ],
            [6.3 * cm, 9.5 * cm],
        )
    )
    story.append(PageBreak())

    story.append(p("10. Valider la mise a jour Odoo", "h1"))
    story.append(p("La section Automatic Odoo update apparait lorsqu'il existe des changements de prix eligibles."))
    story.append(img("05-mise-a-jour-odoo.png"))
    story.append(p("Avant de cliquer sur Update Odoo prices :", "h2"))
    story.append(
        bullets(
            [
                "Telecharger le classeur complet avec Prepare complete review workbook puis Download complete review workbook.",
                "Lire les onglets unmatched, abnormal_changes et blocked_or_manual_review.",
                "Verifier l'onglet Odoo update dans l'application.",
                "Cocher I have reviewed the rows above and I want to update Odoo prices.",
                "Cliquer sur Update Odoo prices.",
            ]
        )
    )
    story.append(p("Le bouton Update Odoo prices reste desactive tant que la case de confirmation n'est pas cochee.", "small"))
    story.append(PageBreak())

    story.append(p("11. Regles importantes", "h1"))
    story.append(
        bullets(
            [
                "L'analyse seule ne modifie jamais Odoo.",
                "La mise a jour Odoo demande une confirmation explicite par case a cocher.",
                "Les lignes Unmatched ne sont pas envoyees automatiquement vers Odoo.",
                "Les lignes Abnormal doivent etre relues manuellement.",
                "Les lignes Blocked / manual review ne sont pas appliquees automatiquement.",
                "Pour RELAIS VERT et HALLE BIO OCCITANIE, la ligne GAZOLE est traitee comme une surcharge en pourcentage.",
                "Les produits de categorie Fruits & Legumes sont exclus de la base avant rapprochement.",
                "Pour RELAIS VERT, une baisse est bloquee si Q*, P ou E est non nul. La colonne G ne bloque pas les baisses.",
            ]
        )
    )
    story.append(p("12. Sequence conseillee", "h1"))
    story.append(
        bullets(
            [
                "Ouvrir https://lmc-rapprochement-factures.streamlit.app/.",
                "Choisir Chargement manuel ou Telecharger depuis Odoo.",
                "Charger ou telecharger la base articles.",
                "Choisir le fournisseur.",
                "Charger la facture PDF.",
                "Verifier les conditions d'analyse.",
                "Cliquer sur Lancer l'analyse.",
                "Lire le resume des resultats.",
                "Preparer puis telecharger le classeur complet.",
                "Verifier les onglets de controle.",
                "Si tout est correct, verifier l'onglet Odoo update.",
                "Cocher la case de confirmation.",
                "Cliquer sur Update Odoo prices.",
                "Telecharger le rapport de mise a jour.",
            ]
        )
    )

    doc.build(story, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    build()
    print(OUT)
