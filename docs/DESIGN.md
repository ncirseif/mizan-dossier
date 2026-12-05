# Design — Mizan (owner of implementation: D)

**Principle:** an accountant with no technical background understands each screen in 5 seconds, from the back of
the room. Words of the firm, never of the engineer ("pièce manquante", not "null document").

## Tokens (app/ui/static/mizan.css)
| Token | Value | Use |
|---|---|---|
| ink | `#14213d` bleu nuit | text, top bar |
| brand | `#0f5c6e` teal | primary buttons, proof border |
| ok / ok-bg | `#1e7f4f` / `#e6f4ec` | ✓ Justifié, Terminé |
| warn / warn-bg | `#9a5b00` / `#fff3dc` | ? À vérifier, en attente de validation |
| bad / bad-bg | `#b3261e` / `#fdeceb` | ≠ Écart, ∅ Pièce manquante, périmée |
| info / info-bg | `#2b5797` / `#e8effa` | reçu, en attente de pièces |
Font: system stack (Segoe UI / Noto Sans Arabic). Amounts: tabular digits, right-aligned, 3 decimals, `1 191,000`.
**Colour is always paired with a word and a symbol.** No external font/CDN (works offline, strict CSP).

## Screens
| Screen | Must show | Main action |
|---|---|---|
| Login | tagline, "données fictives" | Connexion |
| Client portal (mobile first) | request box, period, file input with camera, my files with 4-state badge, inbox | Envoyer au cabinet |
| Client case | 4-state progress, approved messages, files received (duplicates explained), add files | Ajouter des pièces |
| Cabinet queue | priority #, client, period, status, ✓/total, reason | Ouvrir |
| **Cabinet review** | giant "1 paiement justifié sur 3"; counters missing/conflict/review; table Banque/Pièce/Résultat; right panel: document + fields with quotes + calculation in red; proposal editable with recipient/revision/hash; agent trace in plain sentences; totals | Approuver / Refuser |
| Audit | chain status green/red, events | Retour |
| Données envoyées à l'IA | provider, model, key set (never shown), payloads | — |

## The 6 states to design
empty · analyzing (auto-refresh 3 s) · AI unavailable → "revue manuelle" · unreadable photo → "copie plus lisible
demandée" · stale decision → "le dossier a changé, rechargez" · success.

## Projector & accessibility
A+ button (projector mode, 19px base). Contrast AA. Visible focus. Keyboard usable. Arabic = `dir="rtl"`.
