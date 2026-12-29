# Audience V2 : comptage global et statistiques facultatives

Le 29 décembre, le serveur acceptait la préférence de mesure (HTTP 200) et rejetait un événement invalide autorisé (HTTP 422). Aucun événement client n'a été fabriqué pour vérifier la production. Le zéro de la V2 peut être réel : aucun consentement / événement collecté.

Deux familles de chiffres sont dorénavant distinctes :

- **Pages publiques servies** : compteur côté serveur, regroupé par jour Europe/Paris et par catégorie `map`, `overview`, `about`, `city`. Il ne conserve ni adresse IP, ni appareil, ni cookie, ni identifiant, ni URL détaillée/recherche. Il inclut robots et rechargements ; ce n'est pas un nombre de visiteurs uniques. Les réponses d'erreur, redirections, robots.txt, ressources/API et pages privées ne sont pas comptées. Le compteur commence lorsque le code et la migration sont actifs. Pas de reconstitution de l'historique.
- **Audience détaillée** : opt-in non obligatoire, refus et autorisation de même importance, affichage dès la première visite de la carte. La mesure reste bloquée sans choix positif. L'utilisateur peut modifier son choix dans Paramètres. Aucun tracking publicitaire tiers.

Les compteurs sont atomiques et enregistrés après réponse dans une transaction séparée. Une erreur de DB ne bloque pas la page. Migration `0011` additive, rôle runtime : SELECT, INSERT, UPDATE sur `page_delivery_daily`. `PAGE_DELIVERY_COUNTS=false` désactive le comptage global ; il est actif par défaut en production ou pour une origine HTTPS avec PostgreSQL. La V1 et ses statistiques historiques restent indépendantes.
