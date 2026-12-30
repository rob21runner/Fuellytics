# Pages de stations publiques

Chaque station a une page HTML éditoriale SSR à `/station-service/{id}/{enseigne-ville-codepostal}`.
L'identifiant de la base officielle demeure stable ; un ancien slug ou l'URL courte
`/station-service/{id}` redirige définitivement (301) vers le chemin canonique.
Le champ `seo_path` de `GET /stations/{id}` alimente les nouveaux liens de
partage. Le fragment du carburant ne crée pas une URL canonique distincte.
Les liens historiques `/station/{id}/{fuel}` restent fonctionnels et ouvrent
la carte avec leur position actuelle (307). Les pages supprimées retournent 404.

La page de station dispose d'un titre, description, H1, canonical, Open Graph
et Twitter Cards uniques côté texte, et de l'illustration PNG Fuellytics existante.
Elle n'affiche jamais un prix en rupture comme prix disponible. Les prix anciens
restent explicitement datés et signalés ; un horodatage futur est traité comme
indisponible. Le balisage JSON-LD GasStation contient uniquement l'identité
publique connue, l'adresse, les coordonnées utiles ; aucune offre produit,
note ou horaire inventés. Le détail n'affirme pas que la station est exploitée
par Fuellytics.

Une station n'est indexable et incluse dans sitemap.xml que si l'enseigne est
connue, l'adresse et la localité exploitables, les coordonnées valides et au
moins un prix déclaré réel (dans les 14 derniers jours, source vue dans les
7 derniers jours, sans date future). Une rupture ponctuelle ou un retard
d'import ne retire pas du sitemap une station dont le prix déclaré reste
récent. Ce seuil est distinct du badge de fraîcheur opérationnel (plus strict).
Une station incomplète ou sans données utiles récentes demeure partageable mais noindex.
Le paramètre PUBLIC_INDEXING_ENABLED reste la barrière globale. Le sitemap
combine les mêmes URL canoniques avec les pages publiques de ville ; au-delà
de 45 000 URL, il produit un index et des fichiers fractionnés.

Aucun changement de schéma/secret ni dépendance nouvelle. Le comptage
quotidien des navigateurs s'applique également à la fiche. Le compteur
agrégé historique des pages HTML n'a pas encore de catégorie station.
Après déploiement, vérifier une page indexable, une noindex, Google Search
Console/Bing Webmaster, les aperçus et les Core Web Vitals réels.
L'indexation et le classement ne sont pas garantis. Ne pas modifier le
domaine historique V1 pour valider cette V2.
