# Documentation utilisateur - Invoice Price Checker

Cette documentation explique comment utiliser l'application de rapprochement des factures fournisseurs : ouvrir l'application, charger la base articles et la facture, lancer l'analyse, lire les resultats, puis valider une eventuelle mise a jour Odoo.

Adresse de l'application :

[https://lmc-rapprochement-factures.streamlit.app/](https://lmc-rapprochement-factures.streamlit.app/)

## 1. Ouvrir l'application

Ouvrir le lien Streamlit dans un navigateur :

```text
https://lmc-rapprochement-factures.streamlit.app/
```

Il n'y a pas de commande locale a executer pour l'utilisateur final.

Au premier affichage, l'application peut etre vide : aucune base articles ni facture PDF n'est encore chargee.

![Application ouverte sans fichier](images/01-application-vide.png)

L'ecran indique alors :

- **La base articles n'est pas encore prete.**
- **Ajoutez une facture PDF.**

Le bouton **Lancer l'analyse** reste desactive tant que les elements obligatoires ne sont pas charges.

## 2. Choisir la source de la base articles

Dans la barre laterale gauche, la zone **Base de donnees articles** permet de choisir comment fournir la base.

### Option Chargement manuel

Choisir **Chargement manuel** si vous avez deja un fichier de base articles.

Le champ **Base de donnees articles** apparait. Cliquer sur **Browse files** ou deposer le fichier dans la zone.

Formats acceptes :

- `.csv`
- `.xlsx`
- `.xls`
- `.data`

### Option Telecharger depuis Odoo

Choisir **Telecharger depuis Odoo** pour recuperer la base directement depuis Odoo.

Cliquer ensuite sur **Charger la base articles depuis Odoo**.

Quand le chargement est termine, un message vert confirme que la base est prete, par exemple :

```text
Base Odoo meltingcoop prete : 4674 articles charges.
```

## 3. Charger la facture PDF

Dans la section **Facture fournisseur**, choisir d'abord le fournisseur.

Fournisseurs actuellement pris en charge :

- **AGIDRA (329)**
- **DDS (2784)**
- **ECODIS (227)**
- **EKIBIO (358)**
- **HALLE BIO OCCITANIE (3329)**
- **RELAIS VERT (254)**
- **SCOP EPICE (262)**

Charger ensuite la facture dans **Facture fournisseur PDF** avec **Browse files** ou par glisser-deposer.

L'application verifie que le fournisseur choisi correspond bien au contenu de la facture. Si le fournisseur ne correspond pas, l'analyse est arretee.

## 4. Verifier les conditions d'analyse

Dans la section **Conditions**, trois seuils sont configurables.

| Champ | Valeur par defaut | Role |
| --- | ---: | --- |
| **Ecart minimum a la baisse en EUR** | `-0.10` | Une baisse de prix est consideree comme un changement seulement si elle descend sous ce seuil. |
| **Ecart minimum a la hausse en EUR** | `0.05` | Une hausse de prix est consideree comme un changement seulement si elle depasse ce seuil. |
| **Ratio Ecart/Prix actuel anormal** | `0.30` | Un ecart superieur a 30 % est isole pour verification manuelle. |

Les valeurs peuvent etre modifiees avec les boutons `-` et `+`, ou directement au clavier.

## 5. Lancer l'analyse

Quand la base articles et la facture PDF sont chargees, le bouton **Lancer l'analyse** devient disponible.

![Champs charges avant analyse](images/02-champs-charges.png)

Sur l'image ci-dessus :

- la base articles Odoo est chargee ;
- la facture PDF est chargee ;
- le fournisseur est selectionne ;
- les conditions sont renseignees ;
- le bouton **Lancer l'analyse** est actif.

Cliquer sur **Lancer l'analyse** pour demarrer le controle.

## 6. Lire le resume des resultats

Apres l'analyse, l'application affiche un resume en haut de page.

![Analyse lancee](images/03-analyse-lancee.png)

| Indicateur | Signification |
| --- | --- |
| **Invoice lines** | Nombre de lignes lues dans la facture. |
| **Matched** | Nombre de lignes retrouvees dans la base articles. |
| **Price changes** | Nombre de lignes dont le prix change selon les seuils. |
| **Odoo changes** | Nombre de lignes eligibles pour une mise a jour automatique dans Odoo. |
| **Unmatched** | Nombre de lignes non retrouvees dans la base articles. |
| **Abnormal** | Nombre de lignes avec ecart anormal ou probleme a verifier. |
| **Blocked** | Nombre de lignes bloquees ou a revoir manuellement. |

La section **Invoice Metadata** affiche les informations lues dans la facture :

- code fournisseur ;
- parseur utilise ;
- numero de facture ;
- date de facture ;
- taxe gazole si presente ;
- nombre de lignes.

## 7. Preparer le classeur Excel complet

Le bouton **Prepare complete review workbook** prepare le classeur Excel de controle.

Apres la preparation, le bouton **Download complete review workbook** apparait.

Le fichier telecharge porte un nom de ce type :

```text
nom_facture_price_review.xlsx
```

Le classeur contient les onglets suivants.

| Onglet Excel | Contenu |
| --- | --- |
| `calculation_notes` | Definitions des colonnes et explication des calculs. |
| `price_changes` | Prix detectes comme modifies. |
| `unmatched` | Lignes non retrouvees dans la base articles. |
| `abnormal_changes` | Ecarts anormaux ou cas a verifier. |
| `blocked_or_manual_review` | Lignes bloquees ou exclues de la mise a jour automatique. |
| `all_checked` | Toutes les lignes controlees. |
| `odoo_update_review` | Lignes preparees pour la mise a jour Odoo. |

Lire ce classeur avant toute mise a jour Odoo.

## 8. Utiliser les onglets de l'application

Les onglets permettent de verifier les resultats sans ouvrir directement le fichier Excel.

| Onglet | Contenu | A verifier |
| --- | --- | --- |
| **All invoice lines** | Toutes les lignes analysees. | Vue complete du controle. |
| **Changed prices** | Lignes dont le prix change. | Les nouveaux prix detectes. |
| **Unmatched** | Lignes non retrouvees. | Les articles a traiter manuellement. |
| **Abnormal** | Ecarts anormaux. | Les changements trop importants. |
| **Blocked / manual review** | Lignes bloquees ou a revoir. | La colonne `Raison_du_Blocage`. |
| **Odoo update** | Lignes candidates pour Odoo. | Les seules lignes qui peuvent etre envoyees vers Odoo. |

### Onglet Changed prices

L'onglet **Changed prices** liste les articles pour lesquels l'application detecte un changement de prix.

![Onglet Changed prices](images/04-changements-prix.png)

Boutons disponibles dans cet onglet :

| Bouton | Effet |
| --- | --- |
| **Download changed prices CSV** | Telecharge les changements de prix au format CSV. |
| **Download changed prices Excel** | Telecharge les changements de prix au format Excel. |

Ces exports servent a controler rapidement les lignes modifiees.

### Onglet Unmatched

L'onglet **Unmatched** liste les lignes de facture qui n'ont pas ete retrouvees dans la base articles.

Si tout est retrouve, l'application affiche :

```text
All invoice lines matched a database article.
```

Les lignes non retrouvees ne sont pas envoyees automatiquement vers Odoo.

### Onglet Abnormal

L'onglet **Abnormal** liste les ecarts juges anormaux par rapport au seuil **Ratio Ecart/Prix actuel anormal**.

Ces lignes doivent etre relues manuellement.

### Onglet Blocked / manual review

L'onglet **Blocked / manual review** contient les lignes bloquees ou reservees a une verification manuelle.

Verifier en particulier la colonne :

```text
Raison_du_Blocage
```

Ces lignes ne sont pas appliquees automatiquement.

### Onglet Odoo update

L'onglet **Odoo update** contient les lignes preparees pour Odoo.

Ce sont les lignes candidates a la mise a jour automatique, apres validation explicite de l'utilisateur.

Boutons disponibles :

| Bouton | Effet |
| --- | --- |
| **Download Odoo update CSV** | Telecharge les lignes Odoo preparees au format CSV. |
| **Download Odoo update Excel** | Telecharge les lignes Odoo preparees au format Excel. |

## 9. Valider la mise a jour Odoo

La section **Automatic Odoo update** apparait lorsqu'il existe des changements de prix eligibles.

![Section Automatic Odoo update](images/05-mise-a-jour-odoo.png)

Cette section affiche un avertissement indiquant combien de lignes peuvent etre envoyees vers Odoo.

Avant de cliquer sur le bouton de mise a jour :

1. Telecharger le classeur complet avec **Prepare complete review workbook** puis **Download complete review workbook**.
2. Lire les onglets `unmatched`, `abnormal_changes` et `blocked_or_manual_review`.
3. Verifier l'onglet **Odoo update** dans l'application.
4. Cocher **I have reviewed the rows above and I want to update Odoo prices**.
5. Cliquer sur **Update Odoo prices**.

Le bouton **Update Odoo prices** reste desactive tant que la case de confirmation n'est pas cochee.

Apres la mise a jour, l'application affiche un rapport indiquant :

- les lignes mises a jour ;
- les avertissements ;
- les erreurs eventuelles.

Le bouton **Download Odoo update report CSV** permet de telecharger ce rapport.

## 10. Regles importantes

- L'analyse seule ne modifie jamais Odoo.
- La mise a jour Odoo demande une confirmation explicite par case a cocher.
- Les lignes **Unmatched** ne sont pas envoyees automatiquement vers Odoo.
- Les lignes **Abnormal** doivent etre relues manuellement.
- Les lignes **Blocked / manual review** ne sont pas appliquees automatiquement.
- Pour RELAIS VERT et HALLE BIO OCCITANIE, la ligne `GAZOLE` est traitee comme une surcharge en pourcentage.
- Les produits de categorie `Fruits & Legumes` sont exclus de la base avant rapprochement.
- Pour RELAIS VERT, une baisse est bloquee si `Q*`, `P` ou `E` est non nul. La colonne `G` ne bloque pas les baisses.

## 11. Sequence conseillee

1. Ouvrir [https://lmc-rapprochement-factures.streamlit.app/](https://lmc-rapprochement-factures.streamlit.app/).
2. Choisir **Chargement manuel** ou **Telecharger depuis Odoo**.
3. Charger ou telecharger la base articles.
4. Choisir le fournisseur.
5. Charger la facture PDF.
6. Verifier les conditions d'analyse.
7. Cliquer sur **Lancer l'analyse**.
8. Lire le resume des resultats.
9. Cliquer sur **Prepare complete review workbook**.
10. Telecharger le classeur complet.
11. Verifier les onglets de controle.
12. Si tout est correct, verifier l'onglet **Odoo update**.
13. Cocher la case de confirmation.
14. Cliquer sur **Update Odoo prices**.
15. Telecharger le rapport de mise a jour.
