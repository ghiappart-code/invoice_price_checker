# Changements récents — Invoice Price Checker

Dernière mise à jour : 13 décembre 2026

Ce document récapitule les règles de calcul, de contrôle et d'affichage ajoutées ou modifiées dans l'application.

## Calcul du prix unitaire facture

`Fact_PU_unitaire` représente le prix facture ramené à l'unité de comparaison utilisée par l'application.

- Si la facture indique un conditionnement en kg, le prix net facture, supplément gazole compris, est divisé par le poids indiqué sur la facture.
- Si elle indique un conditionnement en litres, le prix est divisé par le volume facture et par le facteur litres-vers-kg. Ce facteur peut être lu dans le libellé d'unité Odoo lorsqu'il indique explicitement les deux masses/volumes, par exemple `Bidon de 10L (9kg pour l'huile)`.
- `Fact_QTE_brut` conserve la quantité lue sur la ligne de facture. `Fact_QTE_unit` indique le contenu de l'unité tarifée par le fournisseur (par exemple 5 kg par sac, 3 L par bidon ou 12 unités par carton).
- Si la facture ne donne pas de mesure de conditionnement exploitable, le ratio d'unité fournisseur Odoo peut fournir le nombre d'unités contenues dans le colis, à condition que l'unité facturée corresponde à ce conditionnement.

Pour les factures RELAIS VERT, le parseur lit aussi la colonne `U.V.`. Il conserve la quantité `Qté/Poids` dans `Fact_QTE_brut`, et utilise le total de ligne pour éviter de diviser une seconde fois un PU Net déjà exprimé au kilo. Les conditionnements explicites tels que `(5KG)` restent utilisables lorsque le prix est au colis. Les mentions de plage de poids comme `(12/25KG)` ne sont pas interprétées comme un conditionnement.

Le prix unitaire suit `Fact_PU_Net_GZ / Fact_QTE_unit / Fact_densité`. `Fact_QTE_unit` est la quantité de contenu dans l'unité au PU facture (par exemple 3 L par bidon ou 5 kg par sac). `Fact_densité` est le facteur physique litres vers kg, dérivé de l'information d'unité fournisseur Odoo uniquement lorsque l'unité de référence du produit est le kg. L'unité de mesure produit Odoo (`uom_id`) et l'unité d'achat produit (`uom_po_id`) sont exportées séparément des informations d'unité et de prix fournisseur.

La comparaison des prix fournisseur reste un contrôle distinct. Elle sert à détecter une incohérence entre `DB_Prix_Fournisseur` et son unité fournisseur; le coût de facture destiné à la mise à jour est comparé à `DB_Cout` après normalisation dans l'unité de référence du produit.

## Détection d'un changement de prix

- La comparaison principale est `Fact_PU_unitaire` avec `DB_Cout` (coût Odoo). `Ecart_Prix`, `Ecart_Prix_percent`, `PU_Modif` et le signalement d'écart anormal découlent de cette comparaison.
- `DB_Prix_Fournisseur` sert à un contrôle fournisseur distinct. Il ne détermine pas le changement de coût.
- Si `DB_Cout` est absent, la ligne ne peut pas faire l'objet d'une décision automatique et reçoit le motif `cout_odoo_manquant`.

## Incohérence de prix fournisseur et d'unité

Quand les prix facture et Odoo suggèrent des unités différentes, la ligne est aussi présentée dans l'onglet **Mismatch supplier price** et dans la feuille Excel `supplier_price_mismatch`.

Dans ce cas, l'application ne met pas à jour le champ Odoo `Fournisseurs/Prix`. Elle peut toutefois mettre à jour le coût (`Coût`) et le prix de vente si la ligne est par ailleurs éligible. L'alerte affichée explique que `DB_Prix_Fournisseur` et `DB_Unite` sont incohérents.

Le surlignage jaune des cellules utiles reste dans **All invoice lines** et sa feuille Excel `all_invoice_lines`. Il est désactivé dans **Mismatch supplier price** pour rester lisible avec le thème sombre de macOS.

## Colonnes et présentation

- `Ecart_Prix` et `Ecart_Prix_percent` sont placés immédiatement après `DB_Cout`.
- `Article_Ref_EAN` et `ID_Fournisseur` sont placés à la fin du tableau.
- `DB_Unite_Fournisseur` est affiché sous le nom `DB_Unite`.
- `DB_Fournisseur_Unit_Ratio` n'est plus une colonne visible. Le ratio Odoo reste néanmoins utilisé en interne quand la facture ne donne pas de conditionnement.
- Les valeurs numériques affichées dans les tableaux et les exports de consultation sont formatées à deux décimales. La précision complète est conservée pour les calculs et les mises à jour Odoo.
- Les pourcentages de variation sont affichés à deux décimales.

## Périmètre Fruits et légumes

La base chargée exclut les articles dont la catégorie mère est **Fruits et légumes**. Cette règle est conservée car ces articles sont traités dans un autre répertoire/application. Ainsi, un article présent dans Odoo mais classé dans cette catégorie, comme `AILNO120`, reste non rapproché dans Invoice Price Checker. Aucune exception fournisseur n'est actuellement appliquée.
