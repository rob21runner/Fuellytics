# Publicité — administration Fuellytics V2

## Mettre une campagne en ligne

1. Ouvrir `/admin/advertising` avec un compte administrateur (pas un modérateur).
2. Saisir le nom du sponsor, son message et une URL HTTPS. Facultativement : choisir un
   PNG/JPEG/WebP (conversion en PNG redimensionné et stockage en base) ou un fichier
   image déjà déployé sous `/static/ads/`.
3. Vérifier l'aperçu. Cocher « Diffuser la campagne » et enregistrer. L'état affiché
   distingue le brouillon de l'état effectivement sauvegardé.
4. Un navigateur anonyme peut afficher le sponsor sur le splash et au bas d'une
   fiche de station. Un appareil ayant un achat Sans Pub confirmé n'en reçoit pas.
5. Pour suspendre, décocher et enregistrer ; la campagne reste éditable.

L'enregistrement dans le tableau de bord masque la configuration historique
`ADS_ENABLED`, `AD_TITLE`, `AD_TEXT`, `AD_URL`, `AD_IMAGE` (y compris lorsque la
campagne est désactivée). « Revenir aux variables du serveur » rétablit explicitement
les variables .env. Aucun redémarrage ni modification Git n'est nécessaire pour
une campagne gérée via le tableau de bord.

## Mesure et revenus

Impressions visibles (50 % minimum dans le viewport) et clics vers le sponsor
sont des événements first-party. Aucun événement sans consentement de mesure.
Les compteurs sont agrégés par emplacement sur 30 jours et encore accessibles
dans Usage & revenus pour une période choisie. Ils ne sont ni exhaustifs, ni un
compteur facturable, ni séparés par sponsor. Ne pas déduire un revenu de ces
compteurs : le tarif doit être convenu et facturé à part.

Une régie externe (AdSense etc.) n'est pas intégrée. Elle nécessiterait un
développement et une revue distincts (consentement, règles du prestataire,
blocage pour Sans Pub, contrôle des scripts et des emplacements). Le paramétrage
actuel n'installe aucun pixel, script d'affiliation tiers ni cookie publicitaire.

## Déploiement

Migration 0009 après 0008 : singleton `ad_campaign`. Sauvegarde avec le reste de
la base dédiée Fuellytics ; appliquer Alembic via le rôle propriétaire RobCore,
puis vérifier les droits SELECT/INSERT/UPDATE/DELETE du runtime. Aucun nouveau
secret. Le visuel uploadé (350 Ko max après conversion) est conservé en base,
donc sans écriture sur le checkout Git ni répertoire servi writable.

Si 0009 manque, la carte ne reçoit aucune campagne (même la configuration .env
n'est pas activée par défaut en cas d'erreur DB). L'administration indique que
la configuration n'est pas disponible. Le déploiement doit inclure la migration.

Pas de sponsor réel, de nouvelle régie, de recette ni de transaction créé par
cette évolution. Vérifier en préproduction la campagne de test et sa suspension.
