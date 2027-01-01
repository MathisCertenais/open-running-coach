# Coach iOS — beta 1

Cette beta iPhone iOS 16+ utilise SwiftUI et `WKWebView`. Sur simulateur comme
sur appareil, en Debug comme en Release, elle affiche
<https://coach.mathiscertenais.com/> : le même service web hébergé, derrière le
proxy Cloudflare (tunnel + Cloudflare Access par code email). Il n'y a aucun
mode local dans l'app, et aucun site ni jeu de données n'est embarqué. La
version hébergée peut différer du code présent dans ce dépôt.

## Périmètre

Today, activités et détail (splits, laps, zones d'allure, GAP), records, coaching/plan et import de fichiers de course. Les autres entrées principales et les imports nutrition, musculation et wger sont masqués **dans la WebView uniquement**. More reste accessible pour les records, l'import et les réglages. La PWA Safari ne change pas.

Le filtre `CoachBeta/BetaScope.css` dépend du HTML du serveur et doit être revérifié à chaque modification de l'interface web. C'est une simplification visuelle, **pas une barrière d'accès** : le serveur continue d'autoriser ou de refuser les opérations. Les données affichées sont réelles : un import, une modification ou une suppression agit sur le même espace que le site. Les données de la WebView, notamment la session Cloudflare Access, sont persistantes et distinctes de celles de Safari. Ne partage pas un appareil connecté sans tenir compte de cette session.

L'app utilise HTTPS et le parcours Cloudflare Access par code email. Les liens HTTPS vers d'autres sites ouverts par l'utilisateur partent dans le navigateur ; seuls le domaine de l'app et les sous-domaines Cloudflare Access peuvent naviguer dans la WebView. Aucun en-tête d'identité n'est forgé, et aucune origine HTTP locale n'est acceptée.

## Tester

Ouvre `mobile/ios/CoachBeta.xcodeproj` dans Xcode, choisis un simulateur iPhone
ou un iPhone, puis lance `CoachBeta`. L'app charge le service hébergé et demande
la connexion Cloudflare Access (code envoyé par email) : utilise une adresse
autorisée. Elle dépend de la disponibilité du Mac mini et du tunnel ; sans
réseau ou si le serveur est indisponible, elle affiche l'écran « Connexion
indisponible » avec « Réessayer ». Les données affichées sont celles de ton
espace hébergé.

## Installer gratuitement sur son iPhone

1. Sur un Mac avec Xcode, ouvre `mobile/ios/CoachBeta.xcodeproj`.
2. Dans Xcode > Settings > Accounts, connecte ton **compte Apple personnel** gratuit, puis sélectionne la cible `CoachBeta` > Signing & Capabilities. Active la signature automatique, choisis ta Personal Team et vérifie que l'identifiant de l'app est unique et sous ton contrôle.
3. Connecte et déverrouille l'iPhone, accepte la relation de confiance et active le mode développeur si iOS le demande. Sélectionne l'iPhone comme destination et lance l'application depuis Xcode.
4. Connecte-toi avec l'adresse autorisée par Cloudflare Access. Vérifie les parcours ci-dessous avec des données de test adaptées.

Apple limite le compte gratuit à trois appareils enregistrés et des profils valables sept jours : il faut ensuite reconstruire et réinstaller l'app. Ces limites ne constituent pas une distribution TestFlight. Les autres testeurs peuvent ouvrir le site dans Safari puis utiliser **Partager > Sur l'écran d'accueil** ; ils obtiennent alors la PWA complète, pas la WebView beta filtrée. [Comparaison des comptes Apple](https://developer.apple.com/support/compare-memberships/).

## Contrôles sur un appareil réel

- [ ] Connexion Cloudflare par code, réouverture et expiration de session ; aucun code ou identifiant dans les journaux.
- [ ] Today, liste et détail d'activité, carte, splits/laps/zones/GAP et records.
- [ ] Coaching et plan disponibles sur la version réellement hébergée.
- [ ] Import d'un fichier de course synthétique depuis Fichiers et vérification du résultat. Un nom déjà présent peut être remplacé.
- [ ] Retours et gestes de navigation, liens externes, dialogues de confirmation, orientation et tailles d'écran.
- [ ] Perte de réseau / serveur indisponible puis bouton de nouvelle tentative.
- [ ] Aucun bouton hors périmètre visible dans la WebView ; PWA Safari inchangée.

La feuille de partage iOS, les capacités Santé, la synchronisation en arrière-plan et le mode hors ligne des données ne sont pas inclus. Le choix de fichiers de `WKWebView` et Cloudflare Access doivent être validés sur un vrai iPhone ; aucun résultat n'est présumé avant ces tests.

## Vérifications développeur

Depuis la racine du dépôt :

```sh
xcodebuild -project mobile/ios/CoachBeta.xcodeproj -scheme CoachBeta \
  -sdk iphonesimulator -configuration Debug -derivedDataPath /tmp/coach-ios-beta-build \
  CODE_SIGNING_ALLOWED=NO build
swiftc mobile/ios/CoachBeta/NavigationPolicy.swift \
  mobile/ios/Tests/NavigationPolicyTests.swift -o /tmp/coach-ios-navigation-tests
/tmp/coach-ios-navigation-tests
python3 mobile/ios/Tests/test_beta_scope.py -v
```

Le dernier test utilise Chrome installé sur macOS ou le binaire indiqué par `CHROME_BIN` ; il vérifie le CSS sur le HTML **du dépôt**, pas la version protégée en production. La compilation simulateur ne vérifie ni la signature d'un appareil ni le parcours authentifié.
