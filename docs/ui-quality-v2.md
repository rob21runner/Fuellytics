# Recette qualité interface Fuellytics V2 — 30 décembre 2026

Périmètre : Carte, Statistiques, À propos, paramètres, formulaires et administration existante. Branche V2, sans déploiement. **Appliqué** couvre le comportement réellement présent et vérifié sur les parcours indiqués ; **Partiel** ne veut pas dire terminé ; **Non applicable** signifie qu'ajouter ce composant ici n'apporterait pas d'utilité établie. **À vérifier** distingue un objectif d'une mesure en production.

## 1. Composants d'interface

| Exigence | État | Évidence et limite |
|---|---|---|
| Dropdowns cohérents, clavier, recherche si longue liste | Appliqué aux filtres principaux | Carte (carburant/services), trajet, comparaison, signalements et Statistiques ; les trois sélecteurs Stats utilisent le composant commun. Recherche de zone sans accents ni tirets obligatoires, clavier, Échap, retour au focus, état vide, options dynamiques. Champs spécialisés (upload, saisie sécurisée) restent natifs. |
| Popovers et menus contextuels ancrés, repositionnement aux bords | Appliqué sur les sélecteurs | Le menu carburant suit son bouton, largeur utile, origine à gauche/droite, au-dessus si manque d'espace, visualViewport. Sélecteurs communs avec top-layer si disponible ; positionnement de tous les anciens menus non audité. |
| Tooltips temporisés, intelligents et accessibles | Partiel | Infobulles cartographiques Leaflet, titres et noms accessibles sur des boutons, mais pas de système de tooltip global avec temporisation/positionnement/focus. |
| Toggle/segmented control pour 2–4 choix | Appliqué sur décisions principales | Région/Département, préférences, confidentialité, périodes et files admin ; certains formulaires à choix variables restent des listes. |
| Date picker / time picker avec saisie clavier | Non applicable aux dates statistiques | L'utilisateur choisit un relevé réellement disponible, pas une date libre. Liste personnalisée au clavier ; pas de champ heure/date métier nécessitant un calendrier. |
| Command palette | Non applicable à ce parcours | Carte = recherche ville/CP ; actions directes dans la navigation. Pas de Ctrl/Cmd+K artificiel. |
| Bottom sheets sur mobile | Appliqué aux parcours courts, partiel globalement | Fiche station existante en tiroir déployable ; favoris/filtres/partage/installation/trajet en bas de l'écran avec safe area. Signalement de localisation conserve son éditeur de carte borné et contrôles visibles. |
| Fil d'Ariane/onglets avec indicateur animé | Partiel | Navigation unifiée Carte/Stats/À propos, état aria-current, transition couleur. Pas de déplacement d'indicateur partagé ; fil d'Ariane seulement si profondeur réelle (SEO station traité séparément). |
| Champs : œil, effacer, copier, unités | Partiel | Recherche type=search, effacement natif, copie de lien/référence, unités €/L, km, L. Le code de transfert est masqué, aucun bouton œil universel. |

## 2. Chargement et retours

| Exigence | État | Évidence et limite |
|---|---|---|
| Skeleton reprenant la structure de page sans déplacement | Partiel | Fiche station : maintenant skeleton identité, prix, carburants et emplacement action (pas de prix inventé). KPI et graphique Stats réservent leur place, admin et revue ont skeletons. Les longueurs de noms, carburants et contenu variable empêchent de promettre une reproduction exacte partout. |
| Skeletons locaux | Appliqué sur principaux composants | Fiche station sans masquer la carte ; Stats aria-busy local sur résumé/graphique ; chargements admin par section. |
| Toasts avec annulation | Partiel | Retours contextuels role=status pour favoris, enregistrement, copie, signalement et paiement ; pas de système de toast universel ni bouton Annuler après chaque action. |
| Progress bars pour uploads / traitements longs | Partiel | Soumission désactivée pendant traitement, retours de progression textuels, sync admin horodatées ; pas de pourcentage fictif pour API réseau dont la durée reste indéterminée ni progression upload granulaire. |
| Empty states explicatifs et action utile | Appliqué sur principaux parcours | Aucun historique/zone, liste de favoris vide, aucune station sur trajet, interface admin ; recherche de zone sans résultat explicite. |
| Error states + Réessayer | Appliqué sur principaux parcours | Carte et Stats ont reprise ; fiche station dispose désormais d'un bouton Réessayer local, sans fermer le tiroir. Reprise admin/favoris ; historique complet garde un message d'erreur, à améliorer. |
| Autosave et indicateur enregistré/en cours | Partiel | Préférences locales, favoris et confidentialité appliquent ou confirment l'enregistrement. Les formulaires à valider conservent Enregistrer/Envoyer explicitement (pas d'autosave de paiement). |
| Optimistic updates | Appliqué aux favoris/préférences locales | Étoile et aria-pressed changent avec la sauvegarde locale immédiate ; pas de faux succès pour action réseau, paiement ou modération. |

## 3. Animations et micro-interactions

| Exigence | État | Évidence et limite |
|---|---|---|
| Transform origin depuis le bouton | Appliqué aux menus carburant et sélecteurs | Origine haut/bas, gauche/droite selon écran ; menus de formulaires s'ouvrent de leur déclencheur. |
| Transitions entrée/sortie | Partiel | Entrée des menus/dialogues/feuilles mobiles, chevron et états couleur ; fermeture immédiate de certains dialogues pour préserver focus/accessibilité, pas de sortie animée partout. |
| Shared element transitions | Non implémenté | Marqueur vers panneau de station est une interaction cartographique, pas une carte qui devient une nouvelle page. À envisager uniquement si utile et sans perdre le point GPS. |
| Feedback au clic | Partiel | Couleur/relief/état actif des contrôles principaux, retour immédiat de l'étoile ; pas de scale sur chaque bouton. |
| Transitions des listes | Non implémenté | Listes et données changent de façon explicite sans animation de réorganisation ; à envisager pour listes modérées si utile. |
| Animation des chiffres | Non implémenté | Prix/statistiques affichés immédiatement (pas d'animation qui laisse lire une valeur intermédiaire erronée). |
| Scroll intelligent et position conservée | Partiel | Panneau station conserve scroll/sections pendant refresh, en-têtes/dock fixes, sommaire desktop collant et menus scrollables ; toutes les navigations retour non validées. |
| Respect de Reduce Motion | Appliqué aux composants testés | CSS global, carte sans vol animé lors du choix/zoom utilisateur si réduire animations, scroll comparaison sans smooth. Validation appareil réel en attente. |

## 4. Finition produit

| Exigence | État | Évidence et limite |
|---|---|---|
| Focus visible cohérent | Appliqué sur contrôles testés | Règles CSS focus-visible, menus ARIA avec retour au bouton, clavier. Un audit lecteur d'écran reste à faire. |
| Thème sombre complet | Partiel | Tokens communs, menus, formulaires, graphes, admin et messages ; le fond cartographique dépend de la source, pas un fond carte sombre garanti, et chaque état de chaque page n'est pas contrôlé. |
| Responsive pensé | Appliqué sur parcours testés | La rangée desktop carburant/recherche/GPS est à 46 px. Mobile header deux lignes, recherche + carburant à 46 px, GPS détaché à 44 px, docking et clavier. Gazole sans clipping jusque 320 px ; testé en Chromium (pas Safari physique). |
| Zones tactiles généreuses | Appliqué sur commandes principales, partiel global | Cibles du carburant, options dropdown, recherche, nav et dock : 44 px minimum. Liens secondaires et contenu éditorial n'ont pas tous cette dimension. |
| Icônes homogènes | Partiel | Icônes système du dock et du menu SVG ; les logos stations, Leaflet et certaines icônes Font Awesome restent hétérogènes. |
| Hover/active/selected/disabled/loading/error | Partiel | Contrôles de sélection et les parcours principaux ont ces états ; pas d'inventaire automatisé exhaustif de tous les composants. |
| Infobulles sur texte tronqué et copie | Partiel | Copie de lien/référence et libellés complets dans listes ; tous les textes tronqués n'ont pas de tooltip accessible. |
| Confirmation sensible contextuelle | Appliqué aux flux critiques existants | Achats, révocation d'appareil, validation manuelle, suppression sponsor/confirmation métier ; aucun popup systématique pour les changements de filtre. |

## 5. SEO

Le SEO station, canoniques/partage, JSON-LD, sitemap et liens internes sont traités dans [station-seo.md](station-seo.md). La recette complète utilise le [référentiel produit](product-quality-gates.md). Ce lot ne prétend pas garantir l'indexation. Google Search Console et Bing Webmaster : contrôle après le déploiement sur les propriétés existantes, pas de demande d'indexation pendant ces tests.

## 6. Performance / limites de recette

- Chromium headless, route réelle locale sur SQLite jetable, réponses de statistiques synthétiques, tuiles simulées (pas de trafics utilisateurs ni secrets), polices externes neutralisées. 16 configurations Carte (320, 380, 402, 430, 800, 1280, 1440, 1920 × clair/sombre) ; 6 configurations Stats (320, 402, 1440 × clair/sombre) ; clavier, démarrage, recherche et retry, débordements horizontaux absents. Tests de parcours signalement/trajet/compare/retour en viewport 1920/402/320 × clair/sombre.
- Mesures locales exploratoires Carte, via PerformanceObserver avant/puis pendant les interactions : LCP 188–340 ms ; somme brute des layout shifts sans input ≤ 0,003 (pas le calcul CLS par fenêtre officielle) ; maximum Event Timing observé 120 ms (pas l'INP réel du site). Ces chiffres **ne valent pas un test Lighthouse ou terrain** : navigation locale non bridée, réseau et tuiles synthétiques, pas de données de trafic réelles. Lighthouse non installé ici.
- Les objectifs LCP ≤ 2,5 s, INP ≤ 200 ms, CLS ≤ 0,1 restent **à vérifier en production** (Lighthouse mobile/desktop et données CrUX/Search Console si éligible). Le fond cartographique, Plotly et des polices externes peuvent peser lourd. Les services métiers sont chargés à la demande ; assets locaux, SVG et images dimensionnées là où pertinent, compression HTTP gzip. Pas de conversion intégrale WebP/AVIF ni audit global lazy loading/polices ; ne pas prétendre avoir tout optimisé.
- Safari iPhone/Mac, VoiceOver, données réelles et réseau 4G : non vérifiés dans cette recette. Prévoir un test physique avant de déclarer l'interface complètement validée.
