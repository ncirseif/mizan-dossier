# Mesure d'impact — Lot de 25 lignes (`demo/batch/`)

Protocole honnête (`n = 1`, données 100 % fictives) sur le lot [releve_bancaire_novembre_25_lignes.csv](file:///c:/Users/ilyes/Downloads/mizan-v1-pitch/demo/batch/releve_bancaire_novembre_25_lignes.csv) et les 24 factures PDF de [demo/batch/](file:///c:/Users/ilyes/Downloads/mizan-v1-pitch/demo/batch/).

---

## 1. Résultats du chronométrage (`n = 1`)

| Mode | Périmètre mesuré | Temps mesuré | Anomalies trouvées | Notes |
|---|---|---:|---|---|
| **À la main** (sans Mizan) | Ouvrir le relevé CSV, retrouver chaque facture PDF, vérifier `Qté × PU = HT`, `HT × taux TVA`, `HT + TVA + timbre = Net`, comparer au débit bancaire, noter les écarts | **[À CHRONOMÉTRER] min** | 1 manquante (`239,000`) + 1 écart (`+100,000` sur `A-103`) | Chronomètre manuel à lancer par E sur le lot `demo/batch/` avant l'envoi de 23:00. |
| **Avec Mizan** (Ollama local) | Déposer les mêmes 25 lignes + 24 PDFs, attendre l'analyse et contrôler l'écran cabinet | **[À MESURER APRÈS FUSION DE C] min** | 1 manquante (`239,000`) + 1 écart (`+100,000` sur `A-103`) | À chronométrer dès que l'agent de C est fusionné. |

### Phrase prête pour le pitch (Slide 6 & `script.md`)
> « Nous avons chronométré le même lot fictif de **25 paiements fournisseurs** (`demo/batch/`). À la main, il a fallu **[X] minutes**. Avec Mizan, **[Y] minutes**, avec un échantillon `n = 1`. »

---

## 2. Synthèse attendue sur les 25 lignes (`demo/batch/`)

- **Total lignes bancaires :** 25 débits fournisseurs (novembre 2026)
- **Justifiés :** **23 / 25** (`A-101` + `B-500` à `B-521`, avec TVA mixte 19 %, 13 % et 7 % et 3 variantes de libellés)
- **Pièce manquante :** **1 / 25** — `13/11/2026 · PRLV SAHEL PAP · 239,000 TND` (aucune facture correspondante dans `demo/batch/`)
- **Écart arithmétique :** **1 / 25** — `23/11/2026 · VIR CAP SERVICES · 596,000 TND` (`Facture_A-103_Cap.pdf` : `500,000 + 95,000 = 595,000` calculé vs `695,000` imprimé, net `696,000 ≠ 596,000`, soit **+100,000 TND**)

---

## 3. Détail de vérité des 25 lignes (pour vérification lors du chronométrage manuel)

| # | Date relevé | Libellé bancaire | Débit relevé | Pièce correspondante | HT | TVA | TTC hors timbre | Timbre | Net imprimé | Décision attendue |
|---:|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 1 | 05/11/2026 | `PRLV BUREAU PLUS` | 890,170 | `Facture_B-500.pdf` (05/11) | 831,000 | 7 % · 58,170 | 889,170 | 1,000 | 890,170 | **Justifié** |
| 2 | 05/11/2026 | `VIR NABEUL CERAMIQ` | 699,340 | `Facture_B-509.pdf` (02/11) | 618,000 | 13 % · 80,340 | 698,340 | 1,000 | 699,340 | **Justifié** |
| 3 | 06/11/2026 | `VIR ATLAS ATEL` | 1 191,000 | `Facture_A-101_Atlas.pdf` (04/11) | 1 000,000 | 19 % · 190,000 | 1 190,000 | 1,000 | 1 191,000 | **Justifié** |
| 4 | 07/11/2026 | `PRLV GABÈS CHIMIE` | 1 368,460 | `Facture_B-510.pdf` (04/11) | 1 278,000 | 7 % · 89,460 | 1 367,460 | 1,000 | 1 368,460 | **Justifié** |
| 5 | 08/11/2026 | `VIR BUREAU PLUS` | 1 195,120 | `Facture_B-511.pdf` (05/11) | 1 116,000 | 7 % · 78,120 | 1 194,120 | 1,000 | 1 195,120 | **Justifié** |
| 6 | 09/11/2026 | `VIR CARTHAGE EMBAL` | 398,460 | `Facture_B-503.pdf` (09/11) | 334,000 | 19 % · 63,460 | 397,460 | 1,000 | 398,460 | **Justifié** |
| 7 | 12/11/2026 | `VIR CLIM SERVICE` | 1 809,300 | `Facture_B-501.pdf` (09/11) | 1 690,000 | 7 % · 118,300 | 1 808,300 | 1,000 | 1 809,300 | **Justifié** |
| 8 | 13/11/2026 | `PRLV SAHEL PAP` | 239,000 | *Absente* | — | — | — | — | — | **Manquant** (`239,000`) |
| 9 | 13/11/2026 | `PRLV SFAX METAL` | 683,125 | `Facture_B-506.pdf` (13/11) | 637,500 | 7 % · 44,625 | 682,125 | 1,000 | 683,125 | **Justifié** |
| 10 | 13/11/2026 | `PRLV TOZEUR ENERGIE` | 394,760 | `Facture_B-508.pdf` (11/11) | 368,000 | 7 % · 25,760 | 393,760 | 1,000 | 394,760 | **Justifié** |
| 11 | 14/11/2026 | `PRLV DJERBA CAFE` | 298,500 | `Facture_B-504.pdf` (11/11) | 250,000 | 19 % · 47,500 | 297,500 | 1,000 | 298,500 | **Justifié** |
| 12 | 17/11/2026 | `PRLV CLIM SERVICE` | 859,800 | `Facture_B-512.pdf` (14/11) | 760,000 | 13 % · 98,800 | 858,800 | 1,000 | 859,800 | **Justifié** |
| 13 | 19/11/2026 | `VIR NET SAHEL` | 174,875 | `Facture_B-513.pdf` (18/11) | 162,500 | 7 % · 11,375 | 173,875 | 1,000 | 174,875 | **Justifié** |
| 14 | 20/11/2026 | `PRLV KAIROUAN TAPIS` | 186,320 | `Facture_B-516.pdf` (17/11) | 164,000 | 13 % · 21,320 | 185,320 | 1,000 | 186,320 | **Justifié** |
| 15 | 23/11/2026 | `VIR CAP SERVICES` | 596,000 | `Facture_A-103_Cap.pdf` (19/11) | 500,000 | 19 % · 95,000 | **695,000** *(calc. 595,000)* | 1,000 | **696,000** *(calc. 596,000)* | **Écart** (`+100,000`) |
| 16 | 25/11/2026 | `VIR DJERBA CAFE` | 1 354,175 | `Facture_B-515.pdf` (24/11) | 1 197,500 | 13 % · 155,675 | 1 353,175 | 1,000 | 1 354,175 | **Justifié** |
| 17 | 25/11/2026 | `VIR GABÈS CHIMIE` | 1 362,575 | `Facture_B-521.pdf` (22/11) | 1 272,500 | 7 % · 89,075 | 1 361,575 | 1,000 | 1 362,575 | **Justifié** |
| 18 | 25/11/2026 | `VIR KAIROUAN TAPIS` | 433,225 | `Facture_B-505.pdf` (23/11) | 382,500 | 13 % · 49,725 | 432,225 | 1,000 | 433,225 | **Justifié** |
| 19 | 26/11/2026 | `PRLV BIZERTE LOGIST` | 965,605 | `Facture_B-518.pdf` (23/11) | 901,500 | 7 % · 63,105 | 964,605 | 1,000 | 965,605 | **Justifié** |
| 20 | 26/11/2026 | `PRLV CARTHAGE EMBAL` | 97,300 | `Facture_B-514.pdf` (26/11) | 90,000 | 7 % · 6,300 | 96,300 | 1,000 | 97,300 | **Justifié** |
| 21 | 27/11/2026 | `VIR BIZERTE LOGIST` | 211,255 | `Facture_B-507.pdf` (25/11) | 196,500 | 7 % · 13,755 | 210,255 | 1,000 | 211,255 | **Justifié** |
| 22 | 27/11/2026 | `VIR SFAX METAL` | 795,475 | `Facture_B-517.pdf` (24/11) | 742,500 | 7 % · 51,975 | 794,475 | 1,000 | 795,475 | **Justifié** |
| 23 | 29/11/2026 | `PRLV NABEUL CERAMIQ` | 88,465 | `Facture_B-520.pdf` (28/11) | 73,500 | 19 % · 13,965 | 87,465 | 1,000 | 88,465 | **Justifié** |
| 24 | 29/11/2026 | `VIR TOZEUR ENERGIE` | 1 150,540 | `Facture_B-519.pdf` (27/11) | 966,000 | 19 % · 183,540 | 1 149,540 | 1,000 | 1 150,540 | **Justifié** |
| 25 | 30/11/2026 | `PRLV NET SAHEL` | 1 696,000 | `Facture_B-502.pdf` (27/11) | 1 500,000 | 13 % · 195,000 | 1 695,000 | 1,000 | 1 696,000 | **Justifié** |
