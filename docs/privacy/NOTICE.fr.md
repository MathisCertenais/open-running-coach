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

Les informations de douleur et de blessure sont des **données de santé** au sens de
l'article 9 du RGPD. Le service les traite avec le même soin que le reste.

## Pourquoi

Te montrer tes propres statistiques et ton rapport, et rien d'autre. Il n'y a ni
publicité, ni mesure d'audience, ni revente, ni partage avec un tiers.

## Base légale

Ton **consentement explicite** (articles 6-1-a et 9-2-a du RGPD), donné par écrit
avant la création de ton compte. Tu peux le retirer à tout moment : cela supprime
ton compte et tes données.

## Où c'est stocké

Sur un disque chiffré, dans un répertoire qui t'est propre. Le service tourne
actuellement dans une machine virtuelle sur l'ordinateur de l'administrateur. Ton
répertoire est désigné par une empreinte de ton email, jamais par ton adresse en
clair. Tu ne vois que ton répertoire ; les autres utilisateurs ne voient que le
leur.

## Qui peut y accéder

- Toi, depuis ton compte.
- L'administrateur du serveur, qui a un accès physique et administrateur à la
  machine. Ce n'est pas un accès « au cas où » : c'est une capacité technique, et
  tu dois le savoir avant de déposer tes données.

Aucun autre utilisateur n'a accès à tes données.

## Ce qui sort de la machine

- **Cloudflare** transporte le trafic chiffré et vérifie ton identité par un code
  envoyé par email.
- **OpenStreetMap** reçoit l'adresse IP de ton navigateur et la zone de carte
  affichée, quand une carte s'affiche.
- Rien d'autre. Le coach par intelligence artificielle et la synchronisation wger
  sont désactivés sur ce serveur.

## Combien de temps

- Ton compte et tes données : jusqu'à ce que tu les supprimes.
- Les sauvegardes chiffrées, lorsqu'elles existent : 30 jours, puis elles sont remplacées.
- Ta session de connexion : 24 heures.

## Tes droits

Accéder à tes données, les corriger, les exporter, les supprimer. L'application le
permet directement : le rapport est téléchargeable, et la suppression du compte est
immédiate. Tu peux aussi écrire via la page de contact ci-dessus.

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
