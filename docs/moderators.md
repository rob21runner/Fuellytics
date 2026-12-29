# Équipe de modération Fuellytics

Une fois la migration 0008 appliquée par le propriétaire de la base (migration Alembic
vers head si d'autres migrations sont présentes), le tableau de bord propose un espace
`/admin/moderators` réservé aux administrateurs de `ADMIN_USERS`.

1. Saisissez un identifiant unique (minuscules, chiffres, points, tirets, underscores).
2. Cliquez **Créer l’accès**. Copiez le mot de passe généré : il ne sera affiché qu'une fois.
3. Communiquez ces identifiants par un canal sécurisé. Le modérateur se connecte sur
   `/admin/reports`, avec les identifiants individuels demandés par le navigateur.
   Utilisez exclusivement l'origine HTTPS officielle en production.
4. Si nécessaire, renouvelez le mot de passe ou révoquez définitivement l'accès.
   Le même identifiant révoqué n'est pas réutilisable, pour préserver l'audit.
   Les identifiants administrateur restent gérés dans l'environnement RobCore.

Les modérateurs peuvent consulter, vérifier, classer les signalements et appliquer
une correction cartographique après confirmation. Chaque décision enregistre leur
identifiant. Ils n'ont aucun droit sur l'administration générale, les statistiques,
les comptes clients, la monétisation ou la gestion d'autres modérateurs.
Le serveur conserve uniquement une empreinte salée PBKDF2 du mot de passe, pas
de mot de passe en clair. Les réponses privées sont `no-store`. Les mutations
requièrent l'origine publique configurée et un corps JSON.

Pour changer de compte Basic dans le navigateur, utilisez un autre profil
ou une fenêtre privée; fermer celle-ci termine la session de ce profil.
