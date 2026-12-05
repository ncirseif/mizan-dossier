# Relecture arabe et darija — `app/ui/i18n.py`

Source relue : [i18n.py](file:///c:/Users/ilyes/Downloads/mizan-v0/app/ui/i18n.py).

---

## 1. Relecture de chaque texte arabe de `app/ui/i18n.py`

| Clé | Français (`fr`) | Arabe actuel (`ar`) | Verdict | Correction ou amélioration proposée |
|---|---|---|---|---|
| `app_tagline` | Justificatifs vérifiés, relances prêtes, le comptable décide. | `وثائق مدققة، تذكيرات جاهزة، والمحاسب يقرر.` | **Correct** | — |
| `login` | Connexion | `تسجيل الدخول` | **Correct** | — |
| `username` | Identifiant | `اسم المستخدم` | **Correct** | — |
| `password` | Mot de passe | `كلمة المرور` | **Correct** | — |
| `logout` | Déconnexion | `خروج` | **Correct** | Optionnel : `تسجيل الخروج` (symétrique avec `تسجيل الدخول`). |
| `login_error` | Identifiant ou mot de passe incorrect. | `اسم المستخدم أو كلمة المرور غير صحيحة.` | **À corriger** | Accord fautif (« اسم » est masculin). Remplacer par : `اسم المستخدم أو كلمة المرور غير صحيح.` ou plus naturel : `خطأ في اسم المستخدم أو كلمة المرور.` |
| `login_locked` | Trop de tentatives. Réessayez dans 5 minutes. | `محاولات كثيرة. أعد المحاولة بعد 5 دقائق.` | **Correct** | — |
| `my_files` | Mes dossiers | `ملفاتي` | **Correct** | — |
| `new_request` | Nouvelle demande | `طلب جديد` | **Correct** | — |
| `your_request` | Votre demande | `طلبك` | **Correct** | — |
| `request_ph` | Ex. : Voici mes paiements fournisseurs de novembre, quelles pièces manquent ? | `مثال: هذه مدفوعات الموردين لشهر نوفمبر، ما الوثائق الناقصة؟` | **Correct** | — |
| `period` | Période | `الفترة` | **Correct** | — |
| `files` | Pièces (relevé CSV, factures PDF ou photos) | `الوثائق (كشف بنكي CSV، فواتير PDF أو صور)` | **Correct** | — |
| `send` | Envoyer au cabinet | `إرسال إلى المكتب` | **Correct** | — |
| `add_files` | Ajouter des pièces au dossier | `إضافة وثائق إلى الملف` | **Correct** | — |
| `inbox` | Messages du cabinet | `رسائل المكتب` | **Correct** | — |
| `no_messages` | Aucun message pour l'instant. | `لا توجد رسائل حاليا.` | **À corriger** | Orthographe/tanwin : `لا توجد رسائل حاليًا.` |
| `documents` | Pièces reçues | `الوثائق المستلمة` | **Correct** | — |
| `status` | Statut | `الحالة` | **Correct** | — |
| `st_received` | Reçu | `تم الاستلام` | **Correct** | — |
| `st_waiting_documents` | En attente de pièces | `في انتظار الوثائق` | **Correct** | — |
| `st_waiting_validation` | En attente de validation | `في انتظار المصادقة` | **Correct** | — |
| `st_done` | Terminé | `منتهي` | **À corriger** | En arabe littéraire, sans « ال », *ism manqus* perd son ي → `منتهٍ`. Pour un dossier comptable, préférer `مكتمل` (plus clair et naturel). |
| `st_analyzing` | Analyse en cours | `جاري التحليل` | **À corriger** | Même règle grammaticale (`جارٍ التحليل`). Préférer la formule standard : `قيد التحليل`. |
| `st_manual_review` | Revue manuelle | `مراجعة يدوية` | **Correct** | — |
| `queue` | File des dossiers | `قائمة الملفات` | **Correct** | — |
| `client` | Client | `العميل` | **Correct** | Note métier Tunisie : `الحريف` est courant en cabinet tunisien, mais `العميل` reste compris de tous. |
| `open` | Ouvrir | `فتح` | **Correct** | — |
| `priority` | Priorité | `الأولوية` | **Correct** | — |
| `justified_of` | paiement(s) justifié(s) sur | `دفعات مبررة من أصل` | **À corriger** | Avec `1` (`1 دفعات مبررة من أصل 3`), le pluriel `دفعات` est grammaticalement faux. Remplacer par `دفعة/دفعات مبررة من أصل` ou formule invariable `مبرر من أصل`. |
| `bank` | Banque | `البنك` | **Correct** | — |
| `document` | Pièce | `الوثيقة` | **Correct** | — |
| `result` | Résultat | `النتيجة` | **Correct** | — |
| `lk_justified` | Justifié | `مبرر` | **Correct** | — |
| `lk_missing` | Pièce manquante | `وثيقة ناقصة` | **Correct** | — |
| `lk_conflict` | Écart | `فرق` | **À améliorer** | `فارق` ou `تضارب في المبلغ` est plus explicite en contexte comptable que `فرق`. |
| `lk_review` | À vérifier | `للتحقق` | **Correct** | — |
| `proposal` | Proposition de l'agent | `اقتراح الوكيل` | **Correct** | — |
| `recipient` | Destinataire | `المرسل إليه` | **Correct** | — |
| `approve` | Approuver et envoyer | `مصادقة وإرسال` | **Correct** | — |
| `reject` | Refuser | `رفض` | **Correct** | — |
| `reject_reason` | Motif du refus | `سبب الرفض` | **Correct** | — |
| `analyze` | Relancer l'analyse | `إعادة التحليل` | **Correct** | — |
| `trace` | Ce que l'agent a fait | `ما قام به الوكيل` | **Correct** | — |
| `checks` | Contrôles | `عمليات التحقق` | **Correct** | — |
| `totals` | Totaux retenus | `المجاميع المعتمدة` | **Correct** | — |
| `audit` | Journal d'audit | `سجل التدقيق` | **Correct** | — |
| `sent_data` | Données envoyées à l'IA | `البيانات المرسلة إلى الذكاء الاصطناعي` | **Correct** | — |
| `export` | Préparer l'export comptable | `تحضير التصدير المحاسبي` | **Correct** | — |
| `stale` | Périmée : le dossier a changé | `منتهية: تغير الملف` | **À améliorer** | Plus explicite : `ملغاة: تغيّر الملف` ou `منتهية الصلاحية: تغيّر الملف`. |

**Résumé rapide à transmettre à D (pour `app/ui/i18n.py`) :**
- Prioritaires : `st_done` (`مكتمل`), `st_analyzing` (`قيد التحليل`), `login_error` (`خطأ في اسم المستخدم أو كلمة المرور.`), `justified_of` (`دفعة/دفعات مبررة من أصل`), `no_messages` (`لا توجد رسائل حاليًا.`).
- Améliorations utiles : `lk_conflict` (`فارق`), `stale` (`ملغاة: تغيّر الملف`).

---

## 2. Trois demandes client réalistes en darija tunisienne (arabizi + arabe)

Ces trois phrases servent à tester la compréhension multilingue de l'agent (intention de rapprochement mensuel, relance/correction, et justificatifs avec frais bancaires) :

1. **Demande initiale de rapprochement mensuel :**
   - **Arabizi :** `3andi des virements fi novembre, chnouma les factures elli ne9sin ?`
   - **Arabe tunisien :** `عندي دي فيرمون في نوفمبر، شنوما الفاكتورات اللي ناقصين؟`

2. **Réponse avec photo floue ou facture rectificative :**
   - **Arabizi :** `Sa77it, ba3athtlek taswira mta3 facture Sahel w facture rectificative mta3 Cap, choufhomli brabbi ken kol chay mriguel.`
   - **Arabe tunisien :** `صحّيت، بعثتلك تصويرة متاع فاكتورة الساحل وفاكتورة تصحيحية متاع كاب، شوفهملي بربّي كان كل شي مريقل.`

3. **Question sur les frais bancaires et l'écart de montant :**
   - **Arabizi :** `Famma 15 dinars frais bancaires fil relevé w facture Cap feha ghalta fil total, lezemni na3mel bihom 7aja ?`
   - **Arabe tunisien :** `فمّا 15 دينار مصاريف بنكية في الكشف وفاكتورة كاب فيها غلطة في التوتال، لازمني نعمل بيهم حاجة؟`
