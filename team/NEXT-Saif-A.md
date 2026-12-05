# Mission suivante — Saif (A · intégration et sécurité)

## État (20:40)
v1.3 = Saif + 7nech + Bilel + Soussia + Ilyes fusionnés, 114 tests verts. Scénario réel validé avec le vrai
`qwen3:8b` de Bilel (172.23.0.64) : 1/3 → relance → 3/3 → synthèse, 2 026,000 TND, ~60 s par analyse.
Ajouté pour la suite : table partagée `JournalLine`, contrat §6, compteurs journal, fichiers Excel de démo.

## Planning
| Heure | Action |
|---|---|
| 22:00 | Fusion : Bilel (vitesse), Soussia (trace en direct, ✓✓), 7nech (ce qui est prêt). `check_llm.py` + scénario réel. |
| 23:00 | Fusion pitch d'Ilyes. |
| 00:30 | Fusion journal (7nech → Bilel → Soussia, dans cet ordre). **Le parcours complet du cahier doit passer.** |
| 02:00 | Si le parcours ne passe pas : tout le monde répare, plus de bonus. |
| 03:00 | Fusion 3 : essais isolés (injection, ambigu, photo illisible, période ambiguë, autre client, panne IA). |
| 05:30 | Dernière fonctionnalité. Recette complète avec Ilyes. |
| 06:00 | Gel. README final, GitHub, répétition. |
| 09:30 | Soumission (lien testé depuis un autre compte, slides PDF, vidéo). |

## À chaque zip reçu
`scripts\merge.ps1 -Zip <zip> -Member <B|C|D|E>` → lire `REQUESTS-*.md` → `python scripts\check_llm.py` →
scénario dans le navigateur → `scripts\pack.ps1 -Member ALL` → renvoyer `mizan-vX.zip`.

## Rappels
- `.env` pointe sur Bilel (`MIZAN_LLM_BASE_URL=http://172.23.0.64:11434/v1`). Si `check_llm` échoue : nouvelle IP
  de Bilel, ou ton hotspot.
- Plan B : Ollama + `qwen3:8b` sur ton laptop (RTX 3060 6 Go).
- Ta partie sur scène (45 s) : `/cabinet/sent-data` (données envoyées, identifiants masqués, modèle local) et
  `/cabinet/security` (simulation de falsification) + une décision périmée refusée (409).
