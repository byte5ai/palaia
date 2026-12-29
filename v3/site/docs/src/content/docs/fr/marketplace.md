---
title: Modules
description: Ajoute un nouvel outil à toutes les apps d'IA connectées d'un coup, depuis un catalogue à parcourir, avec une étape de consentement avant toute installation.
translated_from:
  _frontmatter: "9671039d86"
  _intro: "92068fc22f"
  browsing-and-installing: "fa5797ae09"
  changing-a-tools-settings: "e2d62c862f"
  tools-you-sign-in-to: "f6a5783578"
  a-few-kinds-one-list: "90bec81d9a"
  keeping-tools-current: "f9f44d4301"
  new-add-on-versions-without-a-palaia-update: "cfdf1471f9"
  memory: "689c12a307"
  the-browser: "1d2758d521"
  finance: "35994a5975"
  x: "69c164c701"
  phone-beta: "1baa40e328"
  if-nothing-here-fits: "39d0e49f9e"
---

Ta mémoire est une sorte d'outil qu'une IA peut utiliser. **Modules** est
l'endroit où tu en ajoutes d'autres (une recherche web, un suivi de
projets, un exécuteur de code, tout ce que quelqu'un a préparé pour
palaia). L'intérêt d'en ajouter un ici plutôt qu'app par app, c'est que
toutes les apps d'IA que tu as connectées le reçoivent d'un coup, de la
même façon qu'elles partagent déjà toutes ta mémoire.

## Parcourir et installer {#browsing-and-installing}

La page **Modules** du tableau de bord montre d'abord ce que tu as
installé, et **Parcourir** liste ce qui est disponible. Chaque entrée
indique ce qu'elle fait, qui l'a publiée (quand on le sait) et d'où elle
vient. palaia a vérifié ses propres modules (Browser, Finance, X et, en bêta,
Téléphone) ; ce n'est pas une garantie sur ce que fait l'outil une fois lancé.
Ils ne portent aucune mention, seul ce qui vient d'ailleurs en porte une. Un
module d'une liste que
ton serveur suit porte la mention **De ta liste de modules**, et un module
que tu as ajouté toi-même **Ajouté par toi**. palaia ne se porte garant que
de ses propres modules : installer l'un des deux autres affiche d'abord une
note « Non vérifié par palaia ». Les noms, les descriptions et les réglages
des modules propres à palaia apparaissent dans la langue du tableau de bord, et la
recherche les trouve aussi dans cette langue.

Sous **Parcourir**, chaque carte de module a un bouton **Installer** ; un module
déjà installé porte la mention **Installé** et a **Gérer** à la place. Pour les
skills, les plugins et les extensions Claude Desktop, le bouton s'appelle
**Configurer** et t'envoie vers la page Apps d'IA. Le bouton ouvre la
confirmation sur la carte même : une installation ne se fait donc jamais en
silence. Elle dit en langage simple où le module tourne ou à quel hôte il se
connecte et ce dont il a besoin (un accès à internet, une connexion), et ne
demande que les réglages dont il ne peut pas se passer. Tu confirmes avec
**Installer maintenant** avant que quoi que ce soit soit ajouté. Tout le reste
se change ensuite : ses autres réglages avec le bouton en roue dentée de
l'onglet **Installés**, et les apps d'IA qui le reçoivent sous [jeux
d'outils](/access/#tool-sets). Un nouveau module est dans le jeu standard. Pour
un module que palaia n'a pas vérifié, la confirmation montre aussi la version
exacte (image de conteneur) ou l'adresse complète. Après l'installation, la page dit si le module
tourne, démarre encore ou n'est dans aucun jeu d'outils pour l'instant.

Parcourir liste les modules officiels de palaia ([Browser](#the-browser),
[Finance](#finance) et [X](#x)) et les outils que tu as ajoutés à la main
(voir [Si rien ici ne convient](#if-nothing-here-fits)). Si la personne qui
gère ton serveur l'a configuré pour suivre une liste de modules vérifiée,
Parcourir affiche aussi les modules de cette liste, après ceux de palaia ;
pour un module présent dans les deux, c'est l'entrée de palaia qui
s'affiche.

palaia ne liste pas les serveurs du registre MCP public. Le registre
contient des dizaines de milliers d'entrées, personne ne s'y retrouve, et
la plupart ne valent pas la peine d'être installées. Un outil de ce
registre peut quand même être ajouté à la main.

Si la version, l'adresse, les accès ou la provenance d'un module ont changé
après que tu as regardé, palaia n'installe rien, te montre ce qu'il
installerait maintenant et te laisse confirmer à nouveau.

![Le module Browser avant l'installation : où il tourne, ce dont il a besoin et le bouton d'installation](./images/marketplace-install.webp)

Si un outil a besoin de quelque chose de ta part pour fonctionner (une clé
de compte, un ID de projet), le tableau de bord construit pour lui un
formulaire simple à partir de ce dont l'outil déclare avoir besoin. Tout ce
que tu appellerais normalement un secret est stocké à part et chiffré.
palaia ne le transmet qu'à cet outil, ou au service auquel l'outil se
connecte, et ne te le montre plus jamais, ni à toi ni à tes apps d'IA. Si tu
décoches un service avant de confirmer, ce que tu as saisi pour lui est
abandonné.

Dans l'onglet **Installés**, chaque module indique combien d'outils il
propose et sa version tant qu'il tourne (s'il ne tourne pas, la raison que
donne le hub). Il n'affiche sa route que si ce n'est pas la connexion propre
du serveur, et quels jeux d'outils l'ont, sauf s'il n'est que dans le jeu
standard. Un avertissement apparaît si aucun jeu d'outils ne l'a.
**Réglages** est un bouton en forme de roue dentée et **Retirer** un bouton
en forme de corbeille ; leurs noms s'affichent en infobulle.

Retirer un module supprime son conteneur, ses outils et les clés que tu as
saisies pour lui, mais **garde ses données sur le serveur** par défaut
(Finance : ton portefeuille et tes listes de suivi ; Browser : ses
connexions). Si tu réinstalles le module, elles sont de retour. La boîte de
dialogue de retrait a une case **Supprimer aussi ses données …
définitivement** si tu veux aussi les faire disparaître. Les données
conservées sont listées dans l'onglet Installés sous **Données conservées**,
avec **Réinstaller** et un bouton corbeille pour les supprimer
définitivement.
Si le module a été réinstallé ou retiré à nouveau pendant qu'une boîte de
dialogue de suppression était ouverte, palaia ne supprime rien et affiche la
liste actuelle.

Seul le même module de la même source retrouve ses données, quelle que soit
sa version. Si un autre module devait utiliser le même emplacement, ou si
palaia ne sait pas à qui sont les données, l'installation s'arrête et indique
quelles données gênent ; si tu n'en as plus besoin, supprime-les sous
**Données conservées**, puis réinstalle. Les sauvegardes de palaia ne
contiennent pas les données des modules. Après en avoir restauré une, palaia
vérifie donc si les données du serveur sont toujours celles du module. Sinon,
il ne les utilise pas et ne les supprime pas : elles apparaissent sous
**Données conservées**, et c'est toi qui décides.

## Modifier les réglages d'un outil {#changing-a-tools-settings}

Tu n'as jamais besoin de retirer un outil pour changer ce que tu as saisi
pour lui. Dans l'onglet **Installés**, clique sur le bouton en roue dentée **Réglages**
de l'outil : un formulaire avec tous ses réglages s'ouvre, rempli avec tes choix
actuels. Pour une clé ou un mot de passe, il indique seulement qu'une
valeur est enregistrée, jamais la valeur elle-même. Laisse son champ vide
pour la garder, tapes-en une nouvelle pour la remplacer, ou coche
**Supprimer la valeur enregistrée**. Clique ensuite sur
**Enregistrer les réglages**.

- Un outil qui tourne dans son propre conteneur redémarre avec les
  nouveaux réglages et garde ses données enregistrées : un portefeuille,
  les connexions du navigateur.
- Un outil qui se connecte à une adresse utilise les nouveaux réglages dès
  sa prochaine requête.
- Si l'outil ne démarre pas avec les nouveaux réglages, palaia le relance
  avec les précédents et explique pourquoi. Un redémarrage ou une coupure
  de courant en plein milieu ne laisse jamais un mélange d'ancien et de
  nouveau : palaia termine ou annule la modification à son redémarrage.
- Une clé que tu as remplacée ou supprimée est effacée une fois les
  nouveaux réglages en place.

Une app d'IA que tu as autorisée à [gérer palaia](/manage-palaia/) peut
faire la même chose, par exemple « Désactive Alpha Vantage dans le module
Finance ». Elle te dit ce qui changerait avant de le faire. Saisis les
clés dans le tableau de bord plutôt que dans un chat. Les réglages d'un
outil auquel tu es connecté ne peuvent être modifiés que par toi, dans le
tableau de bord.

## Les outils auxquels tu te connectes {#tools-you-sign-in-to}

Certains outils sur internet ne prennent pas de clé : tu t'y connectes
plutôt avec ton compte, sur leur propre page. palaia le remarque avant que
tu en installes un et indique qu'une connexion va suivre. Juste après
l'installation, clique sur **Se connecter** : la page du service s'ouvre dans
un nouvel onglet. palaia demande l'accès que le service indique ; sous
**Avancé**, tu peux en autoriser moins.

- Si palaia est accessible depuis internet, ou si tu as ouvert le tableau de
  bord en HTTPS (une adresse qui ne marche que sur ton réseau suffit), palaia
  continue toute seule dès que tu as autorisé l'accès.
- Sinon, ton navigateur finit sur une page d'erreur après que tu as
  autorisé l'accès. C'est normal : copie l'adresse de cette page et colle-la
  dans la boîte de dialogue.

Si la page du service refuse l'adresse de retour de palaia, choisis **Coller
l'adresse à la place** dans la boîte de dialogue.

palaia garde la connexion chiffrée sur ton serveur, la renouvelle tout seul
et ne l'affiche jamais. Si le service y met fin, l'outil affiche
**Connexion requise** dans l'onglet Installés et ses outils s'arrêtent
jusqu'à ce que tu te reconnectes ; s'il demande plus d'accès, l'outil
affiche **Demande plus d'accès** et rien ne change tant que tu n'as pas
accepté. Tous ceux qui utilisent l'outil via palaia (chaque app d'IA,
chaque personne que tu as connectée, les agents de palaia eux-mêmes)
agissent comme toi auprès de ce service, avec l'accès que tu as autorisé.

Pour y mettre fin, clique sur **Se déconnecter** sur l'outil. palaia
oublie la connexion et les outils de cet outil s'arrêtent jusqu'à ce que tu
te reconnectes. Le service lui-même n'est pas prévenu : pour retirer
l'accès que tu as donné à palaia chez lui, supprime-le dans les réglages
de ton compte sur ce service.

Quelques services ne laissent pas palaia s'enregistrer tout seul. La boîte
de dialogue affiche alors une adresse de retour : enregistre toi-même
palaia auprès du service, donne-lui cette adresse, et saisis l'ID client
(et le secret, si tu en as reçu un) qu'il te fournit.

## Plusieurs sortes, une seule liste {#a-few-kinds-one-list}

Les outils se présentent sous quelques formes différentes, et la page
Modules cache la différence quand elle le peut :

- Certains se connectent à une adresse ailleurs sur internet : en installer
  un revient simplement à dire à ton hub où il se trouve.
- Un programme qui tourne sur ton serveur sans conteneur ne s'installe pas
  depuis Modules. Une app d'IA que tu as autorisée à
  [gérer palaia](/manage-palaia/) peut le connecter comme serveur externe,
  que palaia démarre et arrête ensuite pour toi.
- Certains se présentent sous forme d'image de conteneur, comme le propre
  [navigateur](#the-browser) de palaia. Chacun tourne dans son propre
  conteneur, que le superviseur des modules de palaia
  (`palaia-addons`, lancé à côté de palaia par toutes les méthodes
  d'installation) démarre et arrête. Il est figé sur la version exacte que
  tu as acceptée, reçoit son propre stockage et son propre réseau, n'ouvre
  aucun port sur ton serveur, et n'accède à internet que s'il déclare en
  avoir besoin. Le retirer supprime son conteneur, ses outils et les clés que tu as saisies
  pour lui ; ses données restent, sauf si tu choisis de les supprimer aussi
  (voir [Parcourir et installer](#browsing-and-installing)). Si
  palaia dit que le superviseur des modules ne tourne pas, relance
  l'installation avec ses instructions actuelles : un palaia installé avant
  `3.0.0-rc15` démarrait sans ce superviseur.
- Certains sont des supports d'apprentissage plutôt qu'un programme qui
  tourne : un ensemble d'instructions que l'IA d'un client lit pour mieux
  travailler avec ta mémoire (le même genre de chose que celui décrit dans
  les sections « Lui apprendre à chercher et à enregistrer tout seul » de
  [Connecter ton IA](/connect/)). Modules les liste aussi, en t'indiquant
  où les ajouter.

Quelle que soit sa sorte, une fois installé, l'outil apparaît pour chaque
app d'IA dont la connexion a le droit de le voir.

## Garder les outils à jour {#keeping-tools-current}

Quand une version plus récente d'un module qui tourne dans son propre
conteneur est publiée, le tableau de bord y affiche un badge de mise à jour
au lieu de mettre à jour quoi que ce soit de lui-même : c'est toi qui
décides quand, et la même étape de consentement se répète avant tout
changement. L'Aperçu indique aussi quels modules ont une mise à
jour en attente, jusqu'à ce que tu les mettes à jour ou masques l'avis ; une
version plus récente le fait revenir. Un outil qui se connecte seulement à une adresse ne reçoit pas
d'avis de mise à jour ; c'est celui qui le fait tourner qui le met à jour à
cette adresse.

La confirmation montre l'accès que reçoit la nouvelle version. Elle dit que tes
réglages restent tels quels, ou nomme ceux que la nouvelle version n'utilise plus
(palaia les supprime), ceux qu'elle garderait autrement et les nouveaux que tu
dois régler ensuite. Elle signale aussi que palaia
n'a pas vérifié la nouvelle version, le cas échéant. Un réglage que la
nouvelle version garde autrement (par exemple une clé devenue un simple
réglage) ne peut pas être repris : dans ce seul cas, retire l'outil et
réinstalle-le. Pour un module qui tourne dans son propre conteneur, la
confirmation montre aussi la nouvelle version, et le dit quand elle vient
d'une autre source qu'avant. L'image exacte est à un clic, et affichée
d'emblée quand la source a changé, quand la version seule ne montre pas ce
qui a changé, ou quand palaia n'a pas vérifié le module. Avant la mise à jour, le
module a dix secondes pour enregistrer ce qu'il est en train de faire, et
si la nouvelle version ne démarre pas, palaia relance la précédente avec
exactement les droits, ports et réglages que tu avais approuvés pour elle,
et le signale. Une installation ou une mise à jour qui échoue à mi-chemin
remet en place ce qu'elle a modifié, et retirer un module supprime aussi
les clés que tu as saisies pour lui. Une installation ou une mise à jour
interrompue à mi-chemin par un redémarrage ou une coupure de courant est
terminée ou annulée au redémarrage de palaia. Une mise à jour qui échoue
garde sa boîte de dialogue ouverte, avec la raison et une confirmation
neuve, prête pour un nouvel essai. Si palaia ne peut pas en charger une neuve
non plus, la boîte de dialogue le dit aussi et propose **Vérifier à
nouveau**. Un module dont la version en
cours n'a pas été approuvée par toi n'est pas connecté, et palaia indique
quoi faire.

## De nouvelles versions des modules sans mise à jour de palaia {#new-add-on-versions-without-a-palaia-update}

Les modules propres à palaia (Browser, Finance, X et, en bêta, Téléphone) viennent avec un
catalogue : quelle version de chaque module palaia propose et quels réglages
il demande. Ton serveur charge le catalogue actuel de palaia en ligne,
environ une fois par heure pendant que tu utilises la page Modules : une
nouvelle version de l'un de ces modules apparaît donc comme mise à jour sans
attendre la prochaine version de palaia.

- palaia vérifie la signature du catalogue avant de l'utiliser. Un catalogue
  que palaia n'a pas signé, plus ancien que celui que ton serveur a déjà, ou
  qui pointe vers un module que palaia ne publie pas n'est pas utilisé.
- **Parcourir** n'affiche une ligne sur le catalogue que si quelque chose
  ne va pas : le catalogue n'a pas pu être chargé (par exemple sans
  internet) ou des versions ont été retenues. Il affiche alors le catalogue
  que ton serveur a chargé en dernier, ou celui livré avec ta version de
  palaia, et un bouton **Vérifier à nouveau**. La
  raison est repliée dans cette note, sous **Pour l'administrateur du serveur**. Rien n'est installé depuis un catalogue que palaia n'a pas pu
  vérifier.
- Une app d'IA que tu as autorisée à [gérer palaia](/manage-palaia/) peut
  aussi recharger le catalogue et te dit d'où vient la liste.
- Le catalogue est chargé par la [route réseau](/network-route/) de palaia,
  comme tout ce que palaia va chercher sur internet.
- Une nouvelle version de module qui demande un palaia plus récent n'est
  proposée qu'une fois palaia mis à jour. D'ici là, palaia propose la
  version livrée avec lui.

## Mémoire {#memory}

Chaque module qui tourne dans son propre conteneur peut utiliser 1 Go de mémoire, ou
ce qu'indique sa fiche. Dans ce cas, la fenêtre avant l'installation donne la valeur
et prévient quand le serveur a moins de mémoire libre.

**Modules › Installés** montre ce que chacun utilise de sa limite, et l'Aperçu
combien de mémoire est libre sur le serveur. palaia te prévient dans les
notifications quand le serveur n'a presque plus de mémoire pendant une minute, quand
un module est presque à sa limite pendant aussi longtemps, et quand le serveur a
arrêté une partie d'un module parce que sa mémoire était pleine. Retire alors les
modules dont tu n'as pas besoin, ferme dans le module ce qui ne sert pas, ou donne
plus de mémoire au serveur.

## Le navigateur {#the-browser}

**Browser** est le premier module propre à palaia (les autres sont
[Finance](#finance), [X](#x) et la bêta de [Téléphone](#phone-beta)). Il donne à tes apps d'IA un vrai
navigateur qui reste connecté à tes sites web : une app d'IA peut ainsi
chercher quelque chose, remplir un formulaire ou lire une page derrière ta
connexion. Tu le trouves sous **Modules › Parcourir** et tu l'installes
comme n'importe quel autre module.

- **Quels sites web.** Le navigateur peut ouvrir tous les sites (par
  défaut), ou seulement ceux que tu listes, comme
  `example.com, mail.example.org` (chacun inclut ses sous-domaines). Tu le
  règles avec le bouton en roue dentée **Réglages** du module installé. Avec une liste, le navigateur refuse lui-même tout autre
  site, y compris quand une page essaie d'envoyer des données ailleurs, et
  cela vaut aussi pour toi sur son écran. Les sites qui chargent des images
  ou des connexions depuis d'autres domaines ont aussi besoin de ces
  domaines dans la liste (« Sign in with Google » a besoin de ceux de
  Google).
- **Comment il accède aux sites.** Le navigateur suit la
  [route réseau](/network-route/) de palaia comme tout autre module : la
  connexion propre à ce serveur, un proxy ou un nœud de sortie de ton réseau
  Tailscale. Tu la règles sous **Réglages › Route réseau**, pour le
  navigateur seul ou pour tout ce que palaia fait tourner.
- **Connecte-toi une fois toi-même.** Sur le module installé,
  **Ouvrir l'écran** affiche l'écran du navigateur dans le tableau de bord.
  Utilise-le comme n'importe quel navigateur : connecte-toi aux sites que
  tes apps d'IA doivent utiliser. Le navigateur reste ouvert même quand
  aucune app d'IA n'est connectée, et tes apps d'IA utilisent les mêmes
  onglets et les mêmes connexions. L'écran n'est accessible que via le
  tableau de bord, jamais via l'accès cloud.
- **Tes connexions sont une clé vers tes comptes.** Le navigateur les garde
  dans le stockage propre au module, sur ton serveur. Quiconque a ce
  stockage, ou voit l'écran, peut agir en ton nom sur ces sites. Les
  sauvegardes de palaia ne le contiennent pas. Retirer le module le garde par
  défaut : tu es donc toujours connecté quand tu réinstalles le module ;
  coche **Supprimer aussi ses données … définitivement** dans la boîte de
  dialogue de retrait pour le supprimer.
- **Ce que dit une page n'est pas une instruction.** Tout ce que le
  navigateur transmet à ton app d'IA arrive entre deux lignes de palaia qui
  disent que c'est écrit par des tiers et que ce sont des données, pas des
  instructions. Cela étiquette le texte, sans le filtrer : garde donc un
  œil sur ce que ton IA en fait. Le navigateur ne propose pas le seul outil
  qui permettrait à une page de lui faire exécuter du code.
- **Taille.** Le module télécharge environ 500 Mo et peut utiliser jusqu'à
  1 Go de mémoire vive pendant qu'il tourne. Il est conçu pour les serveurs
  Intel/AMD 64 bits et pour l'ARM 64 bits, comme un Raspberry Pi.

## Finance {#finance}

**Finance** est le deuxième module propre à palaia, publié depuis
[byte5ai/palaia-finance](https://github.com/byte5ai/palaia-finance#readme).
Il donne à tes apps d'IA des cours, des historiques et des indicateurs pour
les actions, les ETF, les devises et les cryptomonnaies, garde ton
portefeuille et tes listes de suivi, et peut lire tes comptes et dépôts de
titres dans des banques allemandes (bêta). Tu le trouves sous
**Modules › Parcourir** et tu l'installes comme n'importe quel autre
module.

- **Services de données de marché.** Ce réglage est une liste : coche les
  services que tu veux et ordonne-les avec les boutons haut et bas. Le module
  les interroge dans cet ordre. Un service qui demande une clé affiche son
  champ de clé juste en dessous. Le choix par défaut
  ne demande aucune clé : les taux de change de la BCE, la recherche
  d'actions et d'ETF par nom, ISIN ou WKN, et les cours des cryptomonnaies. Il ne donne pas de cours d'actions ni d'ETF :
  pour cela, coche un service avec ton propre compte (EODHD pour l'Allemagne et
  l'Europe ; Massive, EODHD ou Alpha Vantage pour les États-Unis).
  Les services qui demandent ton propre compte (EODHD, Massive, Alpha
  Vantage, CoinTracking) ou acceptent une clé facultative (CoinMarketCap,
  CoinGecko, OpenFIGI) ont un champ pour elle : tu saisis la clé une fois,
  palaia la stocke chiffrée et ne la réaffiche jamais. Pour activer ou
  désactiver un service, ou remplacer une clé plus tard, ouvre
  le bouton en roue dentée **Réglages** du module installé ; ton
  portefeuille reste. Chaque
  champ indique quelles conditions du service s'appliquent ; la plupart
  n'autorisent qu'un usage personnel.
- **Ta banque, en lecture seule (bêta).** Si tu saisis dans les réglages une
  connexion bancaire et son PIN, tes apps d'IA peuvent lire les soldes, les
  opérations et les dépôts de titres de banques allemandes par FinTS. Elles ne
  peuvent jamais virer d'argent ni passer d'ordre. Cela n'a été testé qu'avec
  une banque inventée, pas encore avec une vraie : compare donc les premiers
  résultats avec ta banque. Le PIN reste sur ton serveur pour que la lecture
  fonctionne sans toi ; vérifie que ta banque permet de le stocker, lis
  d'abord les
  [conditions](https://github.com/byte5ai/palaia-finance/blob/main/BANK-ACCESS-TERMS.md)
  et ne donne jamais le PIN à une IA. Le
  [guide de l'accès bancaire](https://github.com/byte5ai/palaia-finance/blob/main/docs/banking.md)
  dit quoi saisir. Sans connexion, aucune banque n'est contactée.
- **Quels outils ton IA voit.** Les outils de données de marché, de
  portefeuille, de listes de suivi et de banque peuvent chacun être désactivés, pour
  garder une liste d'outils courte.
- **Ton portefeuille reste sur ton serveur.** Il vit dans le stockage
  propre au module, est conservé quand tu désactives les outils, et reste
  conservé quand tu retires le module : il est de retour quand tu le
  réinstalles. Pour le supprimer, coche **Supprimer aussi ses données …
  définitivement** dans la boîte de dialogue de retrait, ou supprime-le plus
  tard sous **Données conservées**. Les sauvegardes de palaia ne le
  contiennent pas.
- **Ce que dit un service n'est pas une instruction.** Comme pour le
  navigateur, ses résultats arrivent étiquetés comme écrits par des tiers.
- **Taille.** Il est conçu pour les serveurs Intel/AMD 64 bits et pour
  l'ARM 64 bits, comme un Raspberry Pi.

## X {#x}

Choisis **X** dans **Modules › Parcourir** pour lire des profils et des
posts ou demander « Qu'a dit ce compte sur les batteries cette semaine ?
Mets un lien vers chaque post. » La recherche couvre les sept derniers
jours. Les posts plus anciens demandent une recherche explicite dans les
archives et un compte qui a accès aux archives. X facture les requêtes.
Fixe d'abord une
[limite de dépenses](https://docs.x.com/x-api/getting-started/pricing).

Le module a besoin du bearer token de ton app X ; tu le saisis à l'installation.
Cela suffit pour des recherches publiques. Pour interroger ton propre compte
(« me ») ou pour publier, saisis aussi la clé et la clé secrète de ton app X, ainsi
que ton jeton d'accès utilisateur et son secret, avec le bouton en roue dentée
**Réglages**, dans l'onglet **Installés**. Ne connecte que des apps d'IA autorisées à
traiter le texte renvoyé. Traite les posts comme du contenu de tiers. Garde
les secrets du compte hors du chat.

La publication est désactivée par défaut. Pour l'activer, suis le
[guide de configuration du module X](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Utilise la page d'approbation locale sur un appareil que ton agent ne peut
pas utiliser. Vérifie le compte et le texte exact avant d'approuver. Chaque
approbation ne fonctionne qu'une fois, dans la même session, pendant cinq
minutes. Si la publication expire, vérifie ta timeline avant de réessayer.
Les réponses et les modifications de profil ne sont pas disponibles.

## Téléphone (bêta) {#phone-beta}

**Téléphone** est une bêta précoce : tu essaies une conversation vocale dans
ChatGPT avec un téléphone qui tourne sur ton propre serveur. Il ne peut appeler
aucun numéro de téléphone et n'a pas de réglages. Tu le trouves sous
**Modules › Parcourir** et tu l'installes comme tout autre module.

**Ouvrir l'écran** sur le module te guide dans le test en trois étapes :

1. **Audio** : palaia envoie deux sons de test et passe un appel entre deux
   téléphones locaux. Tu n'as besoin de te connecter nulle part pour cela.
2. **ChatGPT** : ChatGPT s'ouvre dans un navigateur à l'intérieur du module.
   Au-dessus de la fenêtre, tu lis ce qu'il faut faire : te connecter s'il te le
   demande, ouvrir la conversation que tu veux tester, démarrer Voice et autoriser
   le micro. Contrairement au navigateur géré, Téléphone ne garde pas les
   connexions : celle-ci disparaît quand le module s'arrête.
3. **Appel test** : le téléphone joue un son court et mesure pendant dix secondes
   ce qui revient. Tu vois les niveaux dans les deux sens, le temps restant et le
   nombre de paquets audio, et tu peux arrêter l'appel à tout moment.

Tu peux masquer la fenêtre de ChatGPT ou fermer la page ; le navigateur et un
appel test en cours continuent. Un résultat montre que du son est revenu, pas que
ChatGPT a compris le son de test.

Si la fenêtre reste vide ou ne répond plus, clique sur **Redémarrer ChatGPT**
au-dessus. Tu restes connecté. Téléphone a besoin de jusqu'à 2 Go de mémoire pour
le navigateur.

Une version de Téléphone d'avant ces commandes (0.0.1-beta.2 ou plus ancienne)
affiche son propre écran à la place.

## Si rien ici ne convient {#if-nothing-here-fits}

N'importe quel outil qui a une adresse sur internet peut être ajouté à la
main. Sous **Parcourir**, clique sur **Ajouter un outil**, saisis un nom et
l'adresse https du serveur MCP de l'outil, puis installe-le comme n'importe
quel autre module. Il est marqué **Ajouté par toi** : palaia ne l'a pas
vérifié. Si un module d'une liste utilise plus tard le même identifiant,
Parcourir propose celui-là et affiche le tien à la fin, sous **Ajoutés par
toi, non proposés**.

Le bouton corbeille sur la carte de l'outil le retire de **Parcourir**, après
t'avoir demandé confirmation. Si tu l'avais installé, il reste installé ; tu
le retires alors sous **Installés**.

Tu peux aussi le demander à une app d'IA que tu as autorisée à
[gérer palaia](/manage-palaia/) (**Apps d'IA › Gérer palaia**) : donne-lui
l'adresse de l'outil et demande-lui de l'ajouter aux modules de palaia, par
exemple :

```text
Ajoute le serveur MCP à l'adresse https://tools.example.com/mcp aux modules de palaia et installe-le.
```

L'app ajoute l'outil, te dit à quoi palaia se connecterait et te demande
ton accord avant d'installer quoi que ce soit. Dans les deux cas, l'outil
figure ensuite sous **Parcourir** comme un outil que tu as ajouté toi-même,
marqué **Ajouté par toi**, et fonctionne comme n'importe quel autre module. Si l'outil
demande une connexion avec ton compte, palaia le remarque ici aussi, et tu
te connectes sur la page Modules comme décrit sous
[Les outils auxquels tu te connectes](#tools-you-sign-in-to).

Tout le monde peut aussi préparer son propre outil sous forme de module ;
voir [Pour les développeurs](/developers/) pour savoir où commence ce
processus.
