# Script du pitch chronométré (8 minutes) + Réponses jury — Mizan Dossier

Rôles sur scène :
- **E** : Accroche, problème, impact, pilote et prix
- **D** : Pilotage de la démo en direct
- **A** : Sécurité, confidentialité et audit

---

## 1. Texte parlé pour 8 minutes exactement

### 0:00 – 0:45 · E (Question d'accroche & problème) — Slide 1 → Slide 2
> *(Slide 1 affichée)*
> « Trois paiements fournisseurs, deux factures. Combien peut-on justifier ?
>
> *(Pause 2 secondes — passer à la Slide 2)*
>   
> En apparence, deux sur trois. En réalité, un seul.
>
> Dans un cabinet comptable tunisien, chaque mois, un collaborateur ouvre le relevé bancaire ligne par ligne. Il cherche les factures, vérifie le hors taxes, la TVA, le timbre fiscal à la main. Quand une pièce manque ou qu'un total est faux, il rédige une relance, attend le client, puis recommence tout.
>
> Selon le retour du terrain *(à confirmer avec le cabinet pilote — `[À COMPLÉTER]` dès réponse mentor)*, chaque débit prend plusieurs minutes sur des dossiers de dizaines de factures par mois.
>
> *(Passer à la Slide 3)*
>
> Pour résoudre cela, nous avons créé **Mizan** : *l'IA lit et rédige, le code vérifie, le comptable décide*. »

---

### 0:45 – 5:15 · D (Démo en direct) — Slide 4 (puis bascule navigateur)

#### 0:45 – 1:35 · Dépôt initial côté client (`sami`)
> « Je me connecte d'abord comme client, Sami, gérant d'un atelier fictif.
>
> Je crée une demande pour novembre et je dépose quatre pièces ? Non : mon relevé bancaire avec trois paiements fournisseurs plus les frais bancaires, mon journal des achats Excel (`journal_achats_novembre.xlsx`), et seulement deux factures : Atlas et Cap.
>
> J'envoie au cabinet. Côté client, je vois simplement le statut *Reçu* puis *En attente de validation*. Aucun brouillon interne du cabinet n'est visible ici. »

#### 1:35 – 2:45 · Analyse côté cabinet (`expert`) : 1/3 justifié et preuve `A-103`
> « Je bascule maintenant sur l'écran de l'expert-comptable.
>
> En un coup d'œil, le titre annonce : **1 paiement justifié sur 3**.
> - La ligne *Atlas* à **1 191,000 TND** est verte : *Justifié*.
> - La ligne *Frais tenue de compte* à **15,000 TND** est écartée proprement : *Hors périmètre*.
> - Le prélèvement *Sahel* de **239,000 TND** est rouge : *Pièce manquante*.
> - Et le virement *Services Cap* de **596,000 TND** est marqué *Écart*.
>
> J'ouvre la preuve de la facture **A-103**. À droite, je vois le PDF original, les chiffres extraits avec leur citation exacte à la page 1, et le contrôle en rouge : **500 + 95 = 595,000**, mais la facture imprime **695,000**. Il y a une erreur d'addition de **100,000 TND**, ce qui explique pourquoi le net à payer **696,000** ne correspond pas au virement de **596,000**. »

#### 2:45 – 3:35 · Relance approuvée et boîte client
> « En dessous, Mizan a rédigé une seule relance précise : elle demande la facture *Sahel* de 239,000 TND et une facture rectificative pour *A-103*.
>
> *(Ouvrir brièvement « Ce que l'agent a fait »)* Côté garde-fous IA, tout est vérifié côté serveur : **le serveur a refusé que l'IA propose la relance trop tôt** tant que toutes les lignes n'étaient pas rapprochées, et **le serveur a rejeté un texte de l'IA qui contenait `[Nom]` et a utilisé le gabarit**.
>
> Tant que je ne clique pas, rien ne part. Je peux modifier le texte si je veux. Je clique sur **Approuver et envoyer**.
>
> *(Bascule sur l'onglet client `sami`)*
>
> Dans l'espace de Sami, le message approuvé vient d'apparaître dans *Messages du cabinet*, et le dossier passe à *En attente de pièces*. »

#### 3:35 – 5:15 · Réponse client : photo, doublon, rectificative, journal Excel v2, 3/3 et export
> « Sami répond directement depuis son téléphone : il prend en photo la facture papier *Sahel* (`Photo_facture_Sahel.jpg`) et l'envoie.
>
> *(Upload photo, puis upload du PDF `A-102`)*
>
> Si Sami renvoie ensuite la même facture *A-102* en PDF, Mizan détecte le doublon : le compteur ne bouge pas, pas de double comptage.
>
> Enfin, Sami dépose la facture rectificative **A-103-R** qui annule et remplace la A-103, cette fois avec le bon total de **596,000 TND**.
>
> *(Retour sur l'écran `expert`)*
>
> Le rapprochement bancaire passe à **3 paiements justifiés sur 3**. Mais l'écart du journal Excel (**696,000** vs **596,000**) reste ouvert séparément : l'agent demande le journal corrigé. Dès que Sami dépose `journal_achats_novembre_v2.xlsx`, le dossier est complet et Mizan propose la synthèse finale : **HT 1 700,000**, **TVA 323,000**, **TTC 2 023,000**, **timbres 3,000**, soit **2 026,000 TND payés**.
>
> Il ne reste plus qu'à préparer l'export comptable, l'approuver, et télécharger le CSV prêt pour le logiciel du cabinet. »

---

### 5:15 – 6:00 · A (Sécurité, confidentialité et audit) — Slide 5 (écrans `/cabinet/sent-data` et `/cabinet/security`)
> « Trois garanties techniques protègent le cabinet et ses clients.
>
> D'abord, la transparence vers l'IA : sur `/cabinet/sent-data`, on voit exactement ce qui part vers le modèle d'IA. Le modèle tourne en local sur notre réseau privé : aucune donnée ne sort sur Internet. Les identifiants sensibles — matricule fiscal, RIB, téléphone, adresse — sont masqués avant l'envoi, et toutes nos données sont 100 % fictives.
>
> Ensuite, la protection contre les décisions périmées : chaque proposition est liée à une révision du dossier et à une empreinte de contenu. Si le client ajoute une pièce entre-temps, l'ancienne approbation est refusée en `409`. Et un double clic sur *Approuver* ne crée toujours qu'un seul message.
>
> Enfin, sur `/cabinet/security`, chaque action — y compris une tentative d'injection cachée dans un PDF — est tracée dans un journal d'audit chaîné par hachage SHA-256. *(Cliquer sur « Simuler une modification frauduleuse »)* La chaîne détecte immédiatement l'altération sur la copie, tout en gardant le journal réel intact. »

---

### 6:00 – 7:30 · E (Impact mesuré, pilote et prix) — Slide 6 → Slide 7
> *(Passer à la Slide 6)*
>
> « Sur le terrain, quel est le gain ?
>
> Nous avons chronométré le même lot fictif de **25 paiements fournisseurs** (`demo/batch/`). À la main, il a fallu **[À COMPLÉTER] minutes**. Avec Mizan, **[À COMPLÉTER] minutes**, avec un échantillon `n = 1`.
>
> Surtout, Mizan ne laisse passer aucune anomalie : la pièce manquante de 239,000 TND, l'écart de 100,000 TND sur A-103, le doublon photo/PDF et les frais bancaires isolés hors périmètre.
>
> *(Passer à la Slide 7)*
>
> Notre prochaine étape est un pilote simple et sans risque : **1 cabinet, 1 collaborateur, 1 clôture mensuelle**.
>
> Côté modèle économique, nous voulons tester un abonnement de **60 TND par mois pour 30 dossiers**, soit 2 dinars par dossier et par mois. »

---

### 7:30 – 8:00 · E (Conclusion & marge de 30 s)
> « Mizan ne remplace pas l'expert-comptable : il lui rend du temps de conseil, en garantissant que **l'IA lit et rédige, le code vérifie, et le comptable décide**.
>
> Nous sommes prêts pour vos questions. »

*(Marge intégrée de ~30 secondes pour absorber les temps de chargement live ou les transitions entre onglets.)*

---

## 2. Réponses courtes aux 6 questions du jury (cahier des charges, p. 7)

1. **Quelle tâche exacte votre agent enlève-t-il du bureau d'un comptable ?**
   Le rapprochement mensuel entre les débits du relevé bancaire et les factures fournisseurs : lecture des PDF/photos, vérification des additions (HT, TVA, timbre, net à payer), repérage des pièces manquantes ou erronées, et rédaction de la relance client.

2. **Que se passe-t-il si un document est manquant ou erroné ?**
   S'il manque, le débit passe en *Pièce manquante* et l'agent l'ajoute à la relance. S'il est faux (comme l'écart de 100,000 TND sur A-103), le code le classe en *Écart* avec les deux montants exacts. S'il est illisible, corrompu ou ambigu, il est marqué *À vérifier / illisible* sans jamais inventer un chiffre.

3. **Où l'humain approuve-t-il, et que ne peut jamais faire l'agent seul ?**
   Le comptable approuve dans *Cabinet → Dossier → Proposition de l'agent* (en pouvant modifier le texte ou refuser avec motif). L'agent ne dispose d'aucun outil pour envoyer un message, exporter un CSV ou choisir un destinataire : seul le code serveur `decide()`, réservé au rôle comptable, déclenche ces actions.

4. **Comment protégez-vous les données clients ?**
   Contrôle d'accès par client sur chaque route (`404` uniforme), stockage privé hors répertoire statique, masquage des identifiants (MF, RIB, téléphone, adresse) avant appel LLM avec page de transparence `/cabinet/sent-data`, journal d'audit chaîné par hachage, CSRF/CSP stricts et aucune clé dans Git.

5. **Sur quelles données l'avez-vous testé ?**
   Uniquement sur des données 100 % fictives générées pour le hackathon : le scénario principal à 4 lignes bancaires (`A-101`, `A-102` photo + PDF, `A-103` erronée + `A-103-R` rectificative, frais bancaires), un lot de 25 lignes (`demo/batch/`), et 8 cas limites (prompt injection, photo floue, faux PDF, fichier vide, TVA 13 % et 21 %, libellés ambigus, mauvais mois).

6. **Que faudrait-il pour lancer un pilote dans un vrai cabinet comptable ?**
   Trois éléments : déployer derrière HTTPS avec proxy inverse, ancrer l'empreinte du journal d'audit en externe, et valider l'hébergement/sous-traitance des données avec le cabinet au regard de la loi tunisienne 2004-63 (INPDP), plus l'adaptation du format CSV à son logiciel comptable.

---

## 3. Une question type par juré (4 minutes de Q&A)

- **Juré Réseau / Cybersécurité — « Que se passe-t-il si une facture PDF contient une prompt injection, ou si quelqu'un modifie la base SQLite ? »**
  Le texte du PDF est traité comme simple donnée : l'agent n'a qu'une liste fermée d'outils d'extraction/rapprochement et aucun outil d'envoi (`Facture_A-201_injection.pdf` reste sans effet). Côté SQLite, le journal d'audit est chaîné par SHA-256 (`verify_chain()` détecte la ligne modifiée) ; en pilote réel, nous ancrons le dernier hash à l'extérieur de la base.

- **Juré Développement Java / Génie logiciel — « Comment évitez-vous les états incohérents si le client dépose un fichier pendant que le comptable approuve ? »**
  Chaque dépôt ou correction incrémente `case.revision`. Toute proposition porte sa révision et le hash de son contenu : `decide()` vérifie ces deux valeurs côté serveur dans une transaction (compare-and-set + contrainte `UNIQUE` sur `proposal_id`). Si le dossier a changé, le serveur renvoie `409` et demande de recharger.

- **Juré Docteur en IA — « Pourquoi ne pas laisser le LLM faire les calculs de TVA et de rapprochement ? »**
  Parce qu'un LLM peut halluciner une addition ou se laisser piéger par une facture erronée comme `A-103`. Chez nous, le LLM extrait les champs avec preuve (`page` + `citation`) et rédige en français/arabe/darija, mais toute l'arithmétique en millimes entiers et la décision (`justifié / manquant / écart`) sont exécutées par du code Python déterministe et testé (`checks.py`).

- **Juré Marketing / Business — « Pourquoi 60 TND/mois pour 30 dossiers, et comment convaincre un cabinet tunisien ? »**
  C'est 2 TND par dossier et par mois — inférieur au coût d'une dizaine de minutes de collaborateur. Il n'y a pas de coût d'API ; il faut un poste avec GPU au cabinet (ou un serveur partagé) et le support, qu'on déduit du prix pour calculer la marge. L'argument d'adoption n'est pas « l'IA », mais un pilote gratuit d'un mois sur 1 collaborateur sans changer son logiciel comptable (export CSV).

- **Juré Expert-comptable — « Le contrôle du matricule fiscal garantit-il que le fournisseur existe, et comment gérez-vous la retenue à la source ? »**
  Non, nous sommes honnêtes : `MF_FORMAT` ne vérifie que la structure (`7 chiffres + 3 lettres + 3 chiffres`), pas l'existence légale auprès du RNE ou de la DGI. De même, les frais bancaires sont classés hors périmètre, et si une retenue à la source crée un écart entre net facture et virement, Mizan le signale en *Écart / À vérifier* pour que le comptable tranche.
