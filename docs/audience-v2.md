# Audience V2 : comptage global et statistiques facultatives

Le 29 décembre, le serveur acceptait la préférence de mesure (HTTP 200) et rejetait un événement invalide autorisé (HTTP 422). Aucun événement client n'a été fabriqué pour vérifier la production. Le zéro de la V2 peut être réel : aucun consentement / événement collecté.

Trois familles de chiffres sont distinctes :

- **Pages publiques servies** : compteur côté serveur, regroupé par jour Europe/Paris et par catégorie `map`, `overview`, `about`, `city`. Il ne conserve ni adresse IP, ni appareil, ni cookie, ni identifiant, ni URL détaillée/recherche. Il inclut robots et rechargements ; ce n'est pas un nombre de visiteurs uniques. Les réponses d'erreur, redirections, robots.txt, ressources/API et pages privées ne sont pas comptées. Le compteur commence lorsque le code et la migration sont actifs. Pas de reconstitution de l'historique.
- **Audience détaillée** : opt-in non obligatoire, refus et autorisation de même importance, affichage dès la première visite de la carte. La mesure reste bloquée sans choix positif. L'utilisateur peut modifier son choix dans Paramètres. Aucun tracking publicitaire tiers.

Les compteurs sont atomiques et enregistrés après réponse dans une transaction séparée. Une erreur de DB ne bloque pas la page. Migration `0011` additive, rôle runtime : SELECT, INSERT, UPDATE sur `page_delivery_daily`. `PAGE_DELIVERY_COUNTS=false` désactive le comptage global ; il est actif par défaut en production ou pour une origine HTTPS avec PostgreSQL. La V1 et ses statistiques historiques restent indépendantes.

## Estimation de fréquentation quotidienne (0012)

- Le navigateur visible contacte une route interne, sans charge utile. Le serveur incrémente un total journalier et écrit un cookie HttpOnly de première partie dont la seule valeur est **la date du jour**, identique pour tout le monde. Expiration à minuit Europe/Paris, pas de suivi inter-journées, ni de stockage d'identifiant ou de données de terminal/IP/GPS côté mesure. Le total d'une période est la somme des navigateurs-jours, pas le total de personnes distinctes. Les navigateurs rejetant/effaçant les cookies et les requêtes simultanées peuvent surcompter ; les visiteurs sans JavaScript ne sont pas inclus.
- Le comptage simple est actif par défaut, sans clic. Les refus anciens sont conservés ; Paramètres / Confidentialité permet de refuser ou de réactiver le compteur séparément. DNT et GPC sont respectés. La préférence de refus est conservée six mois ; la mesure détaillée et publicitaire reste soumise au choix positif. Aucun recoupement avec les abonnements, données d'usage, logs techniques ou autres sites.
- Le compteur agrégé est réservé à la capacité/ergonomie du service, ne sert pas au ciblage publicitaire et n'envoie aucune donnée à des tiers ; aucun export individuel n'existe. [Critères CNIL](https://www.cnil.fr/fr/cookies-solutions-pour-les-outils-de-mesure-daudience) : l'exemption est conditionnelle, à documenter dans l'auto-évaluation de l'éditeur et à vérifier en production (en particulier séparation des logs). Pas de revendication de certification.
- Migration 0012 étend uniquement la contrainte de la table agrégée existante ; mêmes droits runtime. PAGE_DELIVERY_COUNTS=false désactive les deux compteurs agrégés. Pas de reconstitution de l'historique.

DAILY_BROWSER_COUNTS=false permet de désactiver uniquement le traceur date, sans arrêter les pages servies. Ne pas utiliser les navigateurs-jours pour la facturation publicitaire.

## Carte géographique d'usage des stations

La carte présente les clics stationClick déjà enregistrés avec consentement, regroupés par région de la station du catalogue public. Aucune nouvelle collecte, permission GPS, géolocalisation IP, ni migration. Un clic sans station ou région reconnaissable est compté comme non cartographié ; les clics ne sont ni des personnes uniques ni des coordonnées de visiteurs. Les données V1 ne sont pas importées. Les compteurs de pages et navigateurs-jours restent distincts et ne dépendent pas de ce graphique.
