"""Public legal pages and direct online withdrawal entry point."""
from html import escape
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse
from public_pages import public_header, metadata
from monetization import public_url
import legal

router = APIRouter()

def page(path, title, lead, content):
    pending = "" if legal.ready() else '<p class="legal-notice" role="note">Informations commerciales en cours de finalisation. Aucun nouvel achat réel ne peut être effectué tant que cette configuration n’est pas validée.</p>'
    nav = legal.footer()
    result = HTMLResponse(f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>{escape(title)} | Fuellytics</title><meta name="description" content="{escape(lead, quote=True)}">{metadata(title + " | Fuellytics", lead, public_url(), path)}<link rel="stylesheet" href="/static/css/fuel-ui.css?v=1"><link rel="stylesheet" href="/static/css/public-pages.css?v=1"><link rel="stylesheet" href="/static/css/account.css?v=5"><link rel="stylesheet" href="/static/css/legal.css?v=1"></head><body class="account-page fuel-ui">{public_header(path)}<main class="account-shell legal-shell"><a class="back-map" href="/account">← Paramètres</a><header><p class="legal-eyebrow">INFORMATIONS JURIDIQUES · VERSION {legal.VERSION}</p><h1>{escape(title)}</h1><p>{escape(lead)}</p></header>{pending}<article class="account-card legal-content">{content}</article><footer>{nav}</footer></main></body></html>""")
    if not legal.ready():result.headers["X-Robots-Tag"]="noindex, follow"
    return result

@router.get("/mentions-legales", response_class=HTMLResponse)
def imprint():
    return page("/mentions-legales", "Mentions légales", "Informations relatives à l’éditeur et à l’hébergement de Fuellytics.",
        "<h2>Éditeur</h2>" + legal.info("LEGAL_PUBLISHER","LEGAL_REGISTRATION","LEGAL_ADDRESS","LEGAL_DIRECTOR","LEGAL_CONTACT_EMAIL","LEGAL_CONTACT_PHONE","LEGAL_VAT") +
        "<h2>Hébergement</h2>" + legal.info("LEGAL_HOST") +
        '<h2>Sources et droits</h2><p>Les prix sont issus du flux public des carburants du gouvernement français. Les données cartographiques et leurs attributions sont détaillées dans <a href="/about">À propos</a>. Les marques appartiennent à leurs titulaires. Les droits et licences propres à chaque source restent applicables.</p><h2>Contact</h2><p>Pour signaler une erreur, utilisez le formulaire sur une fiche station. Pour les questions relatives au service et à vos droits, utilisez les coordonnées de l’éditeur ci-dessus.</p>')

@router.get("/confidentialite", response_class=HTMLResponse)
def privacy():
    return page("/confidentialite", "Politique de confidentialité", "Données utilisées, finalités, contrôles et droits des utilisateurs.",
        "<h2>Responsable du traitement</h2>" + legal.contact() +
        """<h2>Données et finalités</h2>
        <dl><dt>Utilisation de la carte</dt><dd>Les préférences (carburant, véhicule, favoris) restent sur votre navigateur. Si vous activez la localisation, elle sert à positionner la carte ou calculer un trajet. Fuellytics n’enregistre pas votre GPS précis dans les statistiques. Les requêtes cartographiques et d’itinéraire peuvent transmettre des coordonnées ou zones à leurs fournisseurs.</dd>
        <dt>Mesure d’audience</dt><dd>Comptage agrégé quotidien, actif par défaut avec possibilité d’opposition ; le cookie journalier contient uniquement la date et expire à minuit. Les statistiques détaillées utilisent un identifiant aléatoire et des événements de navigation seulement avec votre accord. Le choix est conservé six mois.</dd>
        <dt>Vente et assistance</dt><dd>Stripe traite les coordonnées de paiement. Fuellytics reçoit l’adresse e-mail, des références de paiement et d’achat, leur état et une référence aléatoire de navigateur. Ces données servent à exécuter le contrat, restaurer ou rembourser l’achat et répondre aux demandes. Le secret du cookie d’accès est conservé sous forme de condensat côté serveur. Les tickets peuvent contenir les informations que vous choisissez de transmettre. Ne communiquez jamais un numéro de carte complet ni un mot de passe.</dd>
        <dt>Référence de profil facultative</dt><dd>À votre demande, une référence de support aléatoire et un cookie sécurisé permettent de reconnaître votre navigateur pour un éventuel avantage Sans Pub offert. Aucun e-mail ni rattachement aux statistiques. La référence publique ne permet pas de se connecter. Le cookie expire après un an ; le support peut retirer l’avantage.</dd><dt>Restauration et sécurité</dt><dd>Les liens personnels de récupération expirent après 15 minutes ; les codes du support après 24 heures. Les journaux, contrôles de fréquence et traces de sécurité servent au fonctionnement et à la prévention des abus. Le cookie d’accès Sans Pub est renouvelable et a une durée maximale d’un an par émission.</dd>
        <dt>Signalements et alertes de prix</dt><dd>Un signalement contient la station, le motif et les éléments fournis. Les notifications facultatives utilisent l’abonnement de votre navigateur et vos seuils. Vous pouvez les retirer depuis vos favoris.</dd></dl>
        <h2>Bases juridiques</h2><p>Exécution du contrat pour les achats et leur restauration ; obligations légales pour les documents comptables et les demandes de rétractation ; consentement pour les statistiques détaillées, les notifications facultatives et les traceurs publicitaires ; intérêt légitime pour la sécurité, l’amélioration agrégée du service et la modération. Les exceptions au consentement des traceurs nécessitent un examen séparé au regard des règles applicables.</p>
        <h2>Destinataires</h2><p>Équipe habilitée, Stripe (paiement), fournisseur SMTP (messages de service), hébergement et protection du site ; fournisseurs de cartes et d’itinéraires OpenFreeMap/OpenStreetMap, IGN, OSRM/FOSSGIS et API Géo selon les fonctionnalités utilisées. Lorsque les annonces Google AdSense sont activées, Google peut traiter les données nécessaires à leur affichage et à la mesure selon les choix de consentement. <a href="https://policies.google.com/technologies/partner-sites?hl=fr">Données sur les sites partenaires de Google</a>. Voir <a href="/about">les détails des sources et trajets</a>.</p>
        <h2>Conservation et transferts</h2>""" + legal.info("LEGAL_RETENTION","LEGAL_TRANSFERS") +
        """<h2>Vos droits</h2><p>Vous pouvez demander l’accès, la rectification, l’effacement, la limitation, la portabilité lorsque applicable, ou vous opposer aux traitements fondés sur l’intérêt légitime et retirer votre consentement à tout moment. Contactez le responsable ci-dessus ; une preuve proportionnée peut être nécessaire. Vous pouvez déposer une réclamation auprès de la <a href="https://www.cnil.fr/">CNIL</a>.</p>
        <h2>Gérer vos choix</h2><p><a href="/account">Ouvrir les paramètres de confidentialité</a> pour les statistiques. <a href="/about#privacy">Informations sur la publicité</a> et les contrôles du module de consentement lorsqu’AdSense est activé. Refuser les traceurs facultatifs ne limite pas les fonctions essentielles.</p>""")

@router.get("/privacy", include_in_schema=False)
def privacy_alias():
    return RedirectResponse("/confidentialite", status_code=301)

@router.get("/cgu", response_class=HTMLResponse)
def terms():
    return page("/cgu", "Conditions générales d’utilisation", "Règles d’utilisation de Fuellytics et informations sur les données.",
        """<h2>Le service</h2><p>Fuellytics permet de consulter les prix déclarés des carburants, les disponibilités et des estimations de coût de trajet. L’accès gratuit ne nécessite pas de compte. Les tarifs et horaires peuvent évoluer ou contenir des erreurs ; vérifiez le prix et la disponibilité auprès de la station. Les calculs de trajet restent des estimations, non une instruction de conduite.</p>
        <h2>Utilisation responsable</h2><p>Respectez la loi, les droits des tiers et la sécurité du service. N’envoyez pas de signalements trompeurs, de contenus illicites ni de données personnelles d’autrui. Les signalements sont soumis à vérification. N’utilisez pas les interfaces d’une manière qui perturbe les accès des autres utilisateurs.</p>
        <h2>Disponibilité, sources et responsabilité</h2><p>Des interruptions de maintenance ou de sources externes peuvent survenir. Les limites des données ne privent pas le consommateur de ses garanties légales ni de ses droits en cas de manquement imputable au professionnel. Les sources et licences sont indiquées dans <a href="/about">À propos</a>.</p>
        <h2>Offre payante et données personnelles</h2><p>L’offre Sans Pub est régie par les <a href="/cgv">CGV</a>. Les usages de données sont expliqués dans la <a href="/confidentialite">politique de confidentialité</a>.</p>
        <h2>Contact et droit applicable</h2><p>Le droit français s’applique sans priver le consommateur des dispositions impératives protectrices de son lieu de résidence.</p>""" + legal.contact())

@router.get("/cgv", response_class=HTMLResponse)
def sales():
    return page("/cgv", "Conditions générales de vente", "Conditions de l’achat unique Fuellytics Sans Pub.",
        "<h2>Vendeur</h2>" + legal.contact() + legal.info("LEGAL_REGISTRATION","LEGAL_VAT") +
        """<h2>Offre et prix</h2><p>Fuellytics Sans Pub : 2 € toutes taxes comprises, une seule fois, sans abonnement. L’achat désactive les publicités intégrées à Fuellytics sur un profil de navigateur ou une installation PWA à la fois. Il est lié à l’achat et non au matériel physique. Les liens externes ne sont pas couverts. Les anciens achats conservent leurs avantages d’origine.</p>
        <h2>Commande et activation</h2><p>Les caractéristiques, le prix et les présentes CGV sont accessibles avant la commande. Le paiement s’effectue chez Stripe. Après confirmation du paiement, l’accès est provisionné sans frais supplémentaires. Conservez votre preuve d’achat. En cas d’activation indisponible, contactez l’assistance sans repayer.</p>
        <h2>Compatibilité et transfert</h2><p>Un navigateur compatible avec HTTPS et les cookies indispensables est nécessaire. Le retrait du cookie ou le changement d’appareil peut nécessiter la restauration. Le lien envoyé à l’adresse de paiement permet de choisir l’achat ; le transfert invalide l’ancien accès. Si cette adresse n’est plus accessible, le support vérifie la preuve d’achat avant de transmettre un code. Les références seules ne suffisent pas.</p>
        <h2>Rétractation et remboursement</h2><p>Vous pouvez exercer votre droit de rétractation dans les 14 jours suivant la conclusion du contrat, sans justification, via <a href="/retractation">Se rétracter en ligne</a> ou une déclaration dénuée d’ambiguïté au vendeur. Fuellytics ne demande pas de renoncer à ce droit pour activer Sans Pub. Le remboursement intervient sans retard injustifié et au plus tard dans les 14 jours suivant la notification, selon le moyen de paiement initial, sauf accord exprès différent sans frais. Le droit Sans Pub prend fin après remboursement.</p>
        <h2>Garanties légales</h2><p>Les garanties légales applicables aux contenus et services numériques, notamment la conformité prévue aux articles L. 224-25-12 et suivants du Code de la consommation, ne sont pas exclues. Vous pouvez demander la mise en conformité et, lorsque les conditions légales sont remplies, la réduction du prix ou la résolution du contrat. Les garanties impératives et recours prévus par la loi restent applicables.</p>
        <h2>Réclamation et médiation</h2><p>En cas de litige, adressez d’abord une réclamation écrite au vendeur. Après une tentative infructueuse, vous pouvez saisir gratuitement le médiateur de la consommation compétent.</p>""" +
        legal.info("LEGAL_MEDIATOR","LEGAL_MEDIATOR_ADDRESS","LEGAL_MEDIATOR_URL") +
        '<h2>Protection des données et droit applicable</h2><p>Voir la <a href="/confidentialite">politique de confidentialité</a>. Le droit français s’applique sans priver le consommateur des dispositions impératives de son lieu de résidence.</p>')

@router.get("/retractation", response_class=HTMLResponse)
def withdrawal():
    return page("/retractation", "Se rétracter en ligne", "Déclarez votre décision de vous rétracter d’un achat Fuellytics Sans Pub.",
        """<p>Vous pouvez envoyer votre déclaration sans indiquer de motif. Une référence d’achat aide le support, mais n’est pas obligatoire. Aucun remboursement n’est déclenché sur la seule base de ce formulaire : l’achat sera vérifié avant traitement.</p>
        <form id="withdrawalForm"><label for="withdrawalName">Nom et prénom</label><input id="withdrawalName" required maxlength="120" autocomplete="name">
        <label for="withdrawalEmail">Adresse e-mail de contact</label><input id="withdrawalEmail" required maxlength="320" type="email" autocomplete="email">
        <label for="withdrawalReference">Référence d’achat (facultative)</label><input id="withdrawalReference" maxlength="36" autocomplete="off">
        <label for="withdrawalDate">Date d’achat (si connue)</label><input id="withdrawalDate" type="date">
        <p>Je notifie par ce formulaire ma décision de me rétracter du contrat Fuellytics Sans Pub indiqué.</p><button id="withdrawalSubmit" type="submit">Confirmer ma rétractation</button><p id="withdrawalStatus" role="status" aria-live="polite"></p></form>
        <noscript><p>Pour envoyer cette déclaration sans JavaScript, contactez le vendeur par e-mail ou courrier aux coordonnées ci-dessous.</p></noscript>""" + legal.contact() +
        '<p><a href="/cgv">Conditions de rétractation</a></p><script src="/static/js/withdrawal.js?v=1" defer></script>')
