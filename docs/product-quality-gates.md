# Référentiel qualité produit — Fuellytics V2

Ce document reprend le référentiel RobCorp du 30 décembre 2026. Vérifier tous les points pertinents à chaque livraison ; ne pas ajouter un widget seulement pour cocher une case. Une absence justifiée est « non applicable », pas « fait ». Une vérification Chromium ne prouve pas Safari/iPhone, et un test local ne prouve pas la performance réelle.

## 1. Composants
- Dropdowns cohérents avec la charte ; dimensions et alignements uniformes ; clavier (Tab, flèches, Entrée/Espace, Échap), recherche si liste longue.
- Popovers/menus ancrés à leur origine ; repositionnement aux limites du viewport, focus restauré après fermeture. Tooltips temporisés et accessibles au clavier, pas exclusivement au survol.
- Segmented controls/toggles pour 2–4 choix. Date/heure à l'apparence cohérente, saisie clavier si applicable. Palette Ctrl/Cmd+K seulement lorsqu'elle facilite effectivement la navigation.
- Bottom sheets / dialogues adaptés au mobile ; fil d'Ariane pour les pages profondes ; onglets et indicateur de sélection. Champs avec effacer, copier, unités ou visibilité du mot de passe lorsqu'ils sont utiles.

## 2. Chargement et feedback
- Skeleton local aligné sur la disposition finale sans décalage. Ne jamais bloquer la carte pour un chargement isolé.
- Toast ou statut contextualisé, annulation si action réversible, progression pour traitement long, état vide utile avec prochaine action, erreur explicite et relance.
- Sauvegarde avec preuve de succès/erreur ; mise à jour optimiste seulement si réversible (favoris, réglages locaux). Aucun faux succès pour paiement ou signalement.

## 3. Mouvement
- Transform-origin lié au bouton ; transitions entrée/sortie et feedback au clic ; transition partagée carte/détail et listes réorganisées si réellement utile. Compteurs animés sans animation forcée.
- En-tête et position de défilement cohérents ; chaque animation a un chemin prefers-reduced-motion et ne bloque jamais une action.

## 4. Finition
- Focus visible, contrastes et thème sombre complet, icônes de même famille ; hover/active/selected/disabled/loading/error, infobulles pour troncature/copie ; confirmation contextuelle des actions sensibles.
- Desktop, tablette et mobile conçus pour leur contexte ; cibles tactiles ≥44 px dans les parcours principaux ; test zoom, clavier, lecteur d'écran, Safari macOS/iPhone et navigateur Android réel.
- Ne pas déclarer la conformité aux Apple HIG/Accessibilité sur la seule base d'un test automatisé.

## 5. SEO
- Chaque page publique utile : titre et description spécifiques, H1 réel, H2/H3 logiques, URL descriptive et canonical, Open Graph/Twitter, image pertinente, alt pour contenu signifiant, liens internes et fil d'Ariane si profond.
- Sitemap automatique, robots cohérent avec le paramètre d'indexation, JSON-LD factuel (pas de fausses informations ni de promesses de rich results), 404 réelle, 301 pour variations/anciennes URL équivalentes. HTML SSR pour les pages à référencer.
- Pas de multiplication de pages minces ou de duplicats pour le référencement. Indexer uniquement le domaine de production validé ; comptes/admin/checkout/API privés et environnement V2 de test restent noindex.
- Si plusieurs langues existent : URL distinctes, hreflang, texte et canonical corrects. Pas d'hreflang artificiel pour un site uniquement FR.
- Favicon/identité, Search Console et Bing : soumettre sitemap canonique après validation, contrôler la couverture et les exemples. Aucun référencement garanti.

## 6. Performance
- Objectifs Core Web Vitals (75e percentile réel sur le public cible) : LCP ≤2,5 s, INP ≤200 ms, CLS ≤0,1. Distinction laboratoire/Lighthouse et données terrain ; noter les tailles d'écran, réseau, cache et date.
- Images WebP/AVIF lorsque pertinent, SVG pour logos/icônes, taille explicite et lazy-load hors écran ; ne pas lazy-loader l'image LCP. Polices et scripts sans surcharge, préconnexion seulement si utile, cache stable.
- Mesurer la carte, une fiche station, une page ville, Stats et un scénario de navigation. OpenStreetMap/tuiles, GPS et services externes doivent être distingués des performances propres au site. Ne pas inventer d'INP terrain à partir de Lighthouse.

## Recette
Consigner dans le rapport de livraison les parcours vérifiés, résultats et écarts, statut « validé en test », « à valider en production », « partiel » ou « non applicable ». Respecter la séparation V1/V2, les migrations et le stockage des secrets RobCore. Tester les fonctions de paiement, récupération et publicités à l'aide de fixtures/sandbox seulement avant toute activation réelle.
