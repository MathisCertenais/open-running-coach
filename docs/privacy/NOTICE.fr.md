# Information sur le traitement de tes données

Ce service héberge tes données de course sur une machine personnelle. Il est
réservé à trois personnes, sur invitation. Voici ce qui est enregistré, où, qui
peut le voir, et comment tout supprimer.

## Qui est responsable

Mathis Certenais, qui administre le serveur.
Contact : la page de contact — https://mathiscertenais.com/fr/contact/.

## Ce qui est enregistré

- Tes fichiers d'activité (KMZ, GPX, TCX, ZIP) : trace GPS, horodatage, distance,
  dénivelé, et fréquence cardiaque ou cadence lorsqu'elles existent.
- Ce que tu saisis dans l'application : notes, ressenti d'effort, douleurs et
  blessures, poids, chaussures, objectifs, séances, compléments.
- Ton adresse email, pour te connecter.
- Les partages avec un coach que tu accordes : l'adresse email du coach que tu
  désignes, la version du texte de consentement acceptée, la date du partage, et
  le journal des consultations (date de la dernière lecture et nombre de lectures
  par jour).

Les informations de douleur et de blessure sont des **données de santé** au sens de
l'article 9 du RGPD. Le service les traite avec le même soin que le reste.

## Pourquoi

Te montrer tes propres statistiques et ton rapport et, seulement si tu le décides,
partager certains indicateurs avec un coach que tu désignes. Il n'y a ni publicité,
ni mesure d'audience, ni revente, ni partage avec un tiers.

## Base légale

Ton **consentement explicite** (articles 6-1-a et 9-2-a du RGPD), donné par écrit
avant la création de ton compte. Le partage avec un coach repose sur un
consentement supplémentaire, donné dans l'application au moment où tu ajoutes ce
coach.

Tu peux le retirer à tout moment. Retirer le partage avec un coach le coupe
immédiatement, sans supprimer ton compte ; retirer le reste supprime ton compte et
tes données.

## Où c'est stocké

Sur un disque chiffré (LUKS), dans un répertoire qui t'est propre. Le service
tourne sur un Mac mini personnel de l'administrateur, hébergé chez lui. Ton
répertoire est désigné par une empreinte de ton email, jamais par ton adresse en
clair. Tu ne vois que ton répertoire ; les autres utilisateurs ne voient que le
leur.

## Qui peut y accéder

- Toi, depuis ton compte.
- Les coachs à qui tu as accordé un partage actif, pour les seuls indicateurs
  décrits dans « Si tu partages avec un coach ». Chaque consultation est
  enregistrée.
- L'administrateur du serveur, qui a un accès physique et administrateur à la
  machine. Ce n'est pas un accès « au cas où » : c'est une capacité technique, et
  tu dois le savoir avant de déposer tes données.

Aucun autre utilisateur n'a accès à tes données.

## Si tu partages avec un coach

Tu peux donner à une personne nommée, qui se connecte ici avec sa propre adresse,
un accès en lecture seule à une partie de tes données : charge, forme, variation
de charge, part d'endurance facile, les alertes qui en découlent (forte hausse
de charge, douleur récurrente), date de ta dernière sortie, nombre de sorties
et distance sur les sept derniers jours ; le détail de tes dix dernières sorties
(date, distance, durée, allure moyenne, effort perçu) ; et, si tu l'as accepté
par une case séparée, un indicateur de douleur sans détail (oui/non et nombre de
signalements sur les 14 derniers jours). Ton tracé GPS, tes notes, ton poids, ta
nutrition, le détail de tes check-ins (sommeil, stress, jambes), le détail de tes
douleurs et tes verdicts de blessure restent privés.

Les données ne quittent pas le serveur : le coach les consulte ici, avec son
propre compte, et rien n'est copié dans son espace. Chaque consultation est
enregistrée et tu vois à quelle date elle a eu lieu, ainsi que le nombre de
lectures. Tu peux révoquer l'accès à tout moment ; il prend fin immédiatement.
Ta révocation retire ton consentement au partage sans supprimer ton compte. Le
responsable du traitement de tes données reste l'administrateur du serveur.

## Ce qui sort de la machine

- **Cloudflare** transporte le trafic chiffré et vérifie ton identité par un code
  envoyé par email.
- **OpenStreetMap** reçoit l'adresse IP de ton navigateur et la zone de carte
  affichée, quand une carte s'affiche.
- Le coach que tu as désigné lit tes indicateurs partagés ici même, avec son
  compte ; rien n'est copié ailleurs.
- Le coach par intelligence artificielle, quand ton compte y a accès, s'appuie
  sur un modèle externe fourni par RAGaRenn, service expérimental de
  l'Université de Rennes hébergé sur Eskemm Data : les indicateurs dérivés
  nécessaires à ta question, le texte de tes notes récentes et ta question lui
  sont transmis ; jamais ton tracé GPS. L'application n'enregistre pas ces
  échanges. La synchronisation wger reste désactivée sur ce serveur.
- Rien d'autre.

## Combien de temps

- Ton compte et tes données : jusqu'à ce que tu les supprimes.
- Les partages accordés, le consentement et le journal des consultations : avec
  ton compte, jusqu'à sa suppression. Un partage révoqué est conservé, avec sa
  date de révocation, jusqu'à la suppression de ton compte.
- Les sauvegardes chiffrées, lorsqu'elles existent : 30 jours, puis elles sont remplacées.
- Ta session de connexion : 24 heures.

## Tes droits

Accéder à tes données, les corriger, les exporter, les supprimer, et retirer un
partage. L'application le permet directement : le rapport est téléchargeable, la
liste de tes partages et leur journal de lecture sont visibles dans ton profil, un
partage se révoque en un geste, et la suppression du compte est immédiate. Tu peux
aussi écrire via la page de contact ci-dessus.

## Supprimer

La suppression efface ton répertoire immédiatement. Lorsque des sauvegardes
existent, il peut y subsister 30 jours au maximum, sans être accessible depuis le
service.

**Attention : supprimer tes données ne révoque pas ton accès.** L'authentification
est gérée par le tunnel, pas par l'application. Pour fermer l'accès, l'administrateur
retire ton adresse de la politique d'accès ; demande-le en même temps si tu veux
les deux. Sans cela, ta prochaine connexion recrée un espace vide.

Tu peux aussi télécharger l'intégralité de tes données (base et fichiers) en une
archive ZIP avant de supprimer.

## Ce que tu acceptes

En créant un compte, tu confirmes avoir lu cette page et consentir au traitement
décrit ci-dessus, y compris pour les données de santé que tu choisis de saisir.
