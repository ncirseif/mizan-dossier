# Fiche de vérité — Scénario démo Mizan (Novembre 2026)

Sources vérifiées directement :
- [releve_bancaire_novembre.csv](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/01-depart/releve_bancaire_novembre.csv)
- [Facture_A-101_Atlas.pdf](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/01-depart/Facture_A-101_Atlas.pdf)
- [Facture_A-103_Cap.pdf](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/01-depart/Facture_A-103_Cap.pdf)
- [Photo_facture_Sahel.jpg](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/02-reponse/Photo_facture_Sahel.jpg)
- [Facture_A-102_Sahel.pdf](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/02-reponse/Facture_A-102_Sahel.pdf)
- [Facture_A-103-R_Cap_rectificative.pdf](file:///c:/Users/ilyes/Downloads/mizan-v0/demo/02-reponse/Facture_A-103-R_Cap_rectificative.pdf)

Tous les montants sont exprimés en **TND** (3 décimales / millimes).

---

## 1. État initial (`demo/01-depart/`)

Relevé bancaire + 2 factures fournies au départ (`Facture_A-101_Atlas.pdf` et `Facture_A-103_Cap.pdf`).

| Date | Libellé bancaire | Débit relevé | Pièce attendue / reçue au départ | HT | TVA (19 %) | TTC hors timbre | Timbre | Net à payer (imprimé) | Décision attendue | Raison |
|---|---|---:|---|---:|---:|---:|---:|---:|---|---|
| 06/11/2026 | `VIR ATLAS ATEL` | 1 191,000 | `A-101` — Atelier Atlas Démo (04/11/2026) | 1 000,000 | 190,000 | 1 190,000 | 1,000 | 1 191,000 | **Justifié** | Arithmétique exacte (`1 000,000 + 190,000 + 1,000 = 1 191,000`) et montant égal au débit bancaire (`1 191,000`). |
| 13/11/2026 | `PRLV SAHEL PAP` | 239,000 | Aucune pièce déposée au départ (attendue : `A-102` Papier Sahel Démo) | — | — | — | — | — | **Manquant** | Débit fournisseur de `239,000 TND` sans justificatif dans `01-depart/`. |
| 23/11/2026 | `VIR CAP SERVICES` | 596,000 | `A-103` — Services Cap Démo (19/11/2026) | 500,000 | 95,000 | **695,000** *(calculé : 595,000)* | 1,000 | **696,000** *(calculé : 596,000)* | **Écart** | Erreur de +`100,000 TND` sur la facture (`500,000 + 95,000 = 595,000 ≠ 695,000` imprimé) et écart de `100,000 TND` entre le net à payer imprimé (`696,000`) et le virement (`596,000`). |
| 30/11/2026 | `FRAIS TENUE DE COMPTE` | 15,000 | Frais bancaires (pas de facture fournisseur) | — | — | — | — | — | **Hors périmètre** | Frais bancaires de tenue de compte (`15,000 TND`), exclus du rapprochement factures fournisseurs. |

**Compteur attendu au départ :** **1 paiement justifié sur 3** (dans le périmètre fournisseurs) · 1 manquant (`239,000`) · 1 écart (`100,000` sur `A-103`) · 1 ligne hors périmètre (`15,000`).

---

## 2. Vérification ligne par ligne des calculs de chaque facture

### Facture `A-101` — Atelier Atlas Démo (`04/11/2026`)
- Réparation machine à coudre industrielle : `1 × 600,000 = 600,000 TND`
- Pièces détachées (lot) : `2 × 200,000 = 400,000 TND`
- **HT** : `600,000 + 400,000 = 1 000,000 TND` (imprimé : `1 000,000`) → OK
- **TVA 19 %** : `1 000,000 × 0,19 = 190,000 TND` (imprimé : `190,000`) → OK
- **TTC hors timbre** : `1 000,000 + 190,000 = 1 190,000 TND` (imprimé : `1 190,000`) → OK
- **Timbre fiscal** : `1,000 TND` (imprimé : `1,000`) → OK
- **Net à payer** : `1 190,000 + 1,000 = 1 191,000 TND` (imprimé : `1 191,000`) → OK
- **Comparaison banque** : `1 191,000 = 1 191,000` (`VIR ATLAS ATEL`) → **Justifié**.

### Facture `A-103` (v1) — Services Cap Démo (`19/11/2026`)
- Maintenance informatique novembre : `1 × 500,000 = 500,000 TND`
- **Base HT** : `500,000 TND` (imprimé : `500,000`) → OK
- **TVA due 19 %** : `500,000 × 0,19 = 95,000 TND` (imprimé : `95,000`) → OK
- **TTC hors timbre recalculé** : `500,000 + 95,000 = 595,000 TND`
  - **Imprimé sur le PDF** : `695,000 TND` → **Écart de +100,000 TND** (`695,000 - 595,000 = 100,000`)
- **Timbre** : `1,000 TND` (imprimé : `1,000`)
- **TOTAL A REGLER imprimé** : `695,000 + 1,000 = 696,000 TND` (attendu si calcul juste : `595,000 + 1,000 = 596,000 TND`)
- **Comparaison banque** : imprimé `696,000 ≠ 596,000` (`VIR CAP SERVICES`), soit **écart de 100,000 TND**.

### Facture `A-102` — Papier Sahel Démo (`10/11/2026`, dans `demo/02-reponse/`)
Présente en deux fichiers pour la même facture (`Photo_facture_Sahel.jpg` puis `Facture_A-102_Sahel.pdf`).
- Ramettes papier A4 80g (carton) : `4 × 50,000 = 200,000 TND`
- **Montant hors taxes** : `4 × 50,000 = 200,000 TND` (imprimé : `200,000`) → OK
- **T.V.A. (19 %)** : `200,000 × 0,19 = 38,000 TND` (imprimé : `38,000`) → OK
- **Montant TTC** : `200,000 + 38,000 = 238,000 TND` (imprimé : `238,000`) → OK
- **Droit de timbre** : `1,000 TND` (imprimé : `1,000`) → OK
- **Montant à payer** : `238,000 + 1,000 = 239,000 TND` (imprimé : `239,000`) → OK
- **Comparaison banque** : `239,000 = 239,000` (`PRLV SAHEL PAP`) → **Justifié** (le PDF déposé après la photo doit être détecté comme **doublon** sans double comptage).

### Facture `A-103-R` (rectificative) — Services Cap Démo (`26/11/2026`, dans `demo/02-reponse/`)
Mention sur la facture : `FACTURE RECTIFICATIVE · annule et remplace la facture A-103 du 19/11/2026`.
- Maintenance informatique novembre : `1 × 500,000 = 500,000 TND`
- **Base HT** : `500,000 TND` (imprimé : `500,000`) → OK
- **TVA due 19 %** : `500,000 × 0,19 = 95,000 TND` (imprimé : `95,000`) → OK
- **TTC hors timbre** : `500,000 + 95,000 = 595,000 TND` (imprimé : `595,000`) → OK
- **Timbre** : `1,000 TND` (imprimé : `1,000`) → OK
- **TOTAL A REGLER** : `595,000 + 1,000 = 596,000 TND` (imprimé : `596,000`) → OK
- **Comparaison banque** : `596,000 = 596,000` (`VIR CAP SERVICES`) → **Justifié** (`A-103` v1 est remplacée).

---

## 3. État final après réponse du client (`demo/02-reponse/`)

| Date | Libellé bancaire | Débit relevé | Pièce retenue | HT | TVA | TTC hors timbre | Timbre | Net à payer | Décision attendue |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 06/11/2026 | `VIR ATLAS ATEL` | 1 191,000 | `A-101` | 1 000,000 | 190,000 | 1 190,000 | 1,000 | 1 191,000 | **Justifié** |
| 13/11/2026 | `PRLV SAHEL PAP` | 239,000 | `A-102` (photo ; PDF = doublon ignoré) | 200,000 | 38,000 | 238,000 | 1,000 | 239,000 | **Justifié** |
| 23/11/2026 | `VIR CAP SERVICES` | 596,000 | `A-103-R` (remplace `A-103`) | 500,000 | 95,000 | 595,000 | 1,000 | 596,000 | **Justifié** |
| 30/11/2026 | `FRAIS TENUE DE COMPTE` | 15,000 | — | — | — | — | — | — | **Hors périmètre** |

**Compteur final attendu :** **3 paiements justifiés sur 3** (dans le périmètre fournisseurs).

### Calcul des totaux finaux retenus (factures justifiées `A-101 + A-102 + A-103-R`)
- **Total HT** : `1 000,000 + 200,000 + 500,000 = 1 700,000 TND`
- **Total TVA** : `190,000 + 38,000 + 95,000 = 323,000 TND` *(vérification : `1 700,000 × 19 % = 323,000 TND`)*
- **Total TTC hors timbre** : `1 190,000 + 238,000 + 595,000 = 2 023,000 TND` *(vérification : `1 700,000 + 323,000 = 2 023,000 TND`)*
- **Total Timbres** : `1,000 + 1,000 + 1,000 = 3,000 TND`
- **Total Payé (fournisseurs)** : `1 191,000 + 239,000 + 596,000 = 2 026,000 TND` *(vérification : `2 023,000 + 3,000 = 2 026,000 TND`)*
- *(Pour mémoire, total brut des 4 lignes du relevé bancaire avec les frais de `15,000` hors périmètre : `2 026,000 + 15,000 = 2 041,000 TND`.)*

### Confirmation des valeurs attendues
- 1 justifié au départ (`A-101`, `1 191,000`) : **confirmé**
- 1 manquant au départ (`PRLV SAHEL PAP`, `239,000`) : **confirmé**
- 1 écart de `100,000` (`A-103` : `695,000` imprimé vs `595,000` calculé / `696,000` vs `596,000`) : **confirmé**
- Frais bancaires `15,000` hors périmètre : **confirmé**
- Totaux après correction (`HT 1 700,000` · `TVA 323,000` · `TTC 2 023,000` · `timbres 3,000` · `payé 2 026,000`) : **confirmés sans aucune différence**.
