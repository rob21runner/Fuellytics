# Déploiement Fuellytics V2 dans RobCore
Préproduction distincte, sauvegarde de l'ancien service et des données SQLite ; conserver la production actuelle jusqu'à validation. Jamais de .env, clé, base ni .private dans Git.

1. Importer la branche V2 dans RobCore comme application Python 3.12. Installer requirements.txt ; lancer Uvicorn main:app sur port local libre. Ne pas réutiliser le venv Windows.
2. Provisionner base PostgreSQL dédiée à Fuellytics (projects-db RobCore), propriétaire de migration séparé du rôle runtime. ENVIRONMENT=production, PUBLIC_BASE_URL=https://<domaine-test>, PUBLIC_INDEXING_ENABLED=false, PAYMENTS_MODE=test, LIVE_PAYMENTS_ENABLED=false, ADS_ENABLED=false, WEB_PUSH_ENABLED=false. Générer APP_SECRET aléatoire >=32 caractères et ADMIN_USERS / ADMIN_PASSWORDS. DATABASE_URL runtime dans la configuration privée commune web/worker. Ne jamais copier le DSN propriétaire dans le fichier runtime.
3. Avant de lancer le web : python -m alembic upgrade head avec DATABASE_URL propriétaire injectée hors historique du shell ; vérifier révision 0006. Base neuve : conserver SQLite historique en lecture seule. Exécuter fetch_data.py sur la base de test, vérifier /health, fraîcheur et données. Activer le timer 30 min et enrichissement hebdomadaire d'après deploy/*.service et deploy/*.timer en ADAPTANT user, chemins et environnement au projet RobCore (pas de deuxième importeur). Vérifier que les services et journaux répondent, sans secret.
4. Tester carte, stats, pages villes, recherche, favoris, signalements, PWA et erreur/absence de données sur HTTPS. Tester clavier, Safari iPhone/Mac, Android, Lighthouse ; tests SQLite ne prouvent pas PostgreSQL, refaire TEST_POSTGRES=1 dans un environnement isolé disposant des droits de création d'un schéma de test.
5. Sauvegarder puis basculer le domaine uniquement après validation ; PUBLIC_BASE_URL=https://fuellytics.robcorp.net, PUBLIC_INDEXING_ENABLED=true sur production uniquement. Vérifier robots, sitemap, canonical, redirections et pages 404. Garder ancien service et SQLite pour rollback ; ne pas rétrograder le schéma de production.
6. Plus tard : Stripe sandbox et webhook /billing/webhook ; SMTP et mail de récupération ; VAPID à conserver en fichier privé ; publicité, mentions légales et conformité avant activation réelle. N'injecter aucun secret dans les commandes historisées, logs ou variables navigateur.

## Services géographiques
Par défaut, fond Plan IGN WMTS Web Mercator (IGN, accès sans clé ; échantillon de tuile image/png HTTP 200 vérifié le 25/12/2026). Le produit Plan IGN est en Licence Ouverte 2.0 et les CGU de la Géoplateforme prévoient l'usage des API commercial ou non, sous réserve de licence spécifique et règles du service. Vérifier limites, performances et disponibilité avant montée en charge. La configuration publique MAP_TILE_URL et MAP_TILE_ATTRIBUTION permet de remplacer le fond sans modification du frontend (aucun secret dans cette URL). Recherche de communes via API Géo gouvernementale. Les anciennes tuiles OSM France non lucratives et Nominatim public ne sont plus sollicités par la carte. Le routage OSRM FOSSGIS demeure soumis à la politique de débit (max 1 requête/seconde, pas d'usage lourd, attribution) et doit être remplacé par un hébergement adapté ou un service contractuel avant trafic commercial important ; aucun abonnement n'est activé ici.
- https://www.data.gouv.fr/datasets/plan-ign
- https://cartes.gouv.fr/cgu/
- https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/diffusion/wmts/
- https://routing.openstreetmap.de/about.html
- https://www.openstreetmap.fr/usage/

## Checklist interface
Les sélecteurs natifs gardent leur fonctionnement clavier/lecteur d'écran ; le menu carburant de la carte est personnalisé avec fermeture au clavier et ouverture depuis le bouton. États loading/retry et prefers-reduced-motion explicites. Canonical et métadonnées sociales par page, données WebSite JSON-LD seulement sur accueil. L'indexation est bloquée par défaut et les routes privées restent noindex.

Le paramètre public OSRM_PUBLIC_URL permet de définir un URL de routage OSRM autorisé sans recompilation.
