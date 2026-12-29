# Mise en service de Fuellytics V2

## Administration
- `/admin`: état opérationnel, audience mesurée volontairement, usages, configuration et achats.
- `/admin/advertising`: campagne contextuelle first party. Créez une vraie campagne (titre, texte, lien HTTPS, visuel facultatif), prévisualisez puis activez. Les impressions/clics issus des visiteurs consentants ne sont pas un revenu comptable. Pas de régie externe ni de revenus inventés.
- `/admin/moderators`: créez un accès limité à la file des signalements. Le modérateur ne reçoit pas les privilèges de configuration, de publicité, d’audience ou de paiement.
- `/account`: paramètres véhicule, carte, confidentialité, achat, restauration et appareils. La référence de support est un identifiant public de l’achat (pas un secret ni un moyen d’authentification).

## Préparation serveur
Appliquez les migrations Alembic jusqu'à la dernière révision avec le rôle propriétaire RobCore, **avant** de déployer le code. Vérifiez les droits DML du rôle runtime sur les nouvelles tables. Ne modifiez pas la base V1 ni les données financières pour un rollback de code.

## Activer le paiement unique (2 €)
1. Dans Stripe, mode test, obtenez une clé secrète `sk_test_…`. Ne partagez jamais cette clé.
2. Dans Stripe Workbench → Webhooks, créez un endpoint HTTPS `https://fuellytics-v2.robcorp.net/billing/webhook`. Sélectionnez `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`. Récupérez le secret `whsec_…`. Le produit et le prix fixe de 2 € sont déjà créés via Checkout côté serveur, pas besoin de créer un produit dans le catalogue.
3. Dans RobCore → Fuellytics V2 → Variables, renseignez `PUBLIC_BASE_URL=https://fuellytics-v2.robcorp.net`, `APP_SECRET` (aléatoire, 32 caractères minimum, stable), `PAYMENTS_MODE=test`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `LIVE_PAYMENTS_ENABLED=false`. Aucun relais SMTP n’est nécessaire pour un nouvel achat ; l’assistance émet manuellement un code de transfert. Toutes les valeurs restent hors Git.
4. Redémarrez uniquement V2. Dans Configuration & monétisation, vérifiez les indicateurs. Ils signifient que la configuration est présente, pas qu'un paiement a réussi.
5. Testez intégralement Checkout Stripe en mode test (session de 45 minutes, preuve navigateur de 60 minutes), notamment le retour tardif, cookies supprimés, Safari iPhone et PWA installée. Si paiement débité mais activation impossible, ne jamais repayer ; vérifier le paiement et ouvrir un ticket même sans UUID. Confirmez le canal de réponse privé et la disponibilité des reçus (Stripe ne les envoie pas automatiquement en test). Puis ouvrez un ticket depuis un nouveau navigateur. Dans l’administration, vérifiez une preuve de paiement de test, émettez le code et saisissez-le dans Paramètres. Vérifiez que le premier navigateur perd Sans Pub et que le second le reçoit ; un achat couvre exactement un navigateur/appareil installé. Chaque UUID est une référence de support, jamais un secret. Vérifiez également le remboursement et l’isolation test/live.
6. Seulement après validation de la vente, de la fiscalité et des mentions applicables: confirmez le nom de domaine définitif de vente et les URL de retour ; endpoint et clés live correspondants, `PAYMENTS_MODE=live`, `LIVE_PAYMENTS_ENABLED=true`. Le passage en production ne reprend pas les droits de test.

## Audience historique
Trois mesures distinctes : pages HTML servies sans traceur (incluant robots/rechargements), estimation des navigateurs-jours sans identifiant (cookie date uniquement, refus respecté), statistiques détaillées uniquement après consentement. Un total sur plusieurs jours n'est pas un nombre de personnes uniques. Avant d'activer la mesure par cookie en production, documenter l'auto-évaluation CNIL et l'absence de recoupement avec les journaux techniques, les achats, ou la publicité. DAILY_BROWSER_COUNTS=false désactive seulement cette mesure ; PAGE_DELIVERY_COUNTS=false désactive les deux compteurs agrégés. La carte ne conserve pas de coordonnées GPS dans ses statistiques. Ne recopiez pas les événements bruts V1.

Pour afficher un résumé distinct et sans identifiants, générez un JSON **sur le serveur** depuis la SQLite V1 en lecture seule :
```bash
python3 scripts/export_legacy_audience.py /srv/apps/fuellytics/fuel.db /chemin/prive/legacy-audience-summary.json
```
Le chemin de sortie doit être nouveau, accessible en lecture au compte runtime V2, sans donner à ce compte accès à la DB V1. Le chemin par défaut est `.private/legacy-audience-summary.json` (hors Git et non servi sur le web). Pour un autre emplacement, configurez `LEGACY_ANALYTICS_SUMMARY_FILE` dans RobCore. L'IHM n'additionne pas les visiteurs des deux versions.
