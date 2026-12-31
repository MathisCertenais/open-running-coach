# Coach iOS — beta 1

Cette beta iPhone iOS 16+ utilise SwiftUI et `WKWebView`. Sur un iPhone réel et en configuration Release, elle affiche <https://coach.mathiscertenais.com/> et dépend de la disponibilité du Mac mini. En configuration Debug sur le simulateur uniquement, elle affiche le serveur local du Mac à `http://localhost:8000/`. Aucun site ni jeu de données n'est embarqué dans l'app. La version hébergée peut différer du code présent dans ce dépôt.

## Périmètre

Today, activités et détail (splits, laps, zones d'allure, GAP), records, coaching/plan et import de fichiers de course. Les autres entrées principales et les imports nutrition, musculation et wger sont masqués **dans la WebView uniquement**. More reste accessible pour les records, l'import et les réglages. La PWA Safari ne change pas.

Le filtre `CoachBeta/BetaScope.css` dépend du HTML du serveur et doit être revérifié à chaque modification de l'interface web. C'est une simplification visuelle, **pas une barrière d'accès** : le serveur continue d'autoriser ou de refuser les opérations. Les données affichées sont réelles : un import, une modification ou une suppression agit sur le même espace que le site. Les données de la WebView, notamment la session Cloudflare Access, sont persistantes et distinctes de celles de Safari. Ne partage pas un appareil connecté sans tenir compte de cette session.

Sur iPhone réel, l'app utilise HTTPS et le parcours Cloudflare Access par code email. Les liens HTTPS vers d'autres sites ouverts par l'utilisateur partent dans le navigateur ; seuls le domaine de l'app et les sous-domaines Cloudflare Access peuvent naviguer dans la WebView. En Debug sur simulateur, seule l'origine locale `http://localhost:8000` est autorisée en HTTP. Aucun en-tête d'identité n'est forgé.

## Tester le site local sur le Mac et le simulateur

Depuis la racine du dépôt :

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
COACH_MODE=local .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Ouvre <http://127.0.0.1:8000/> sur le Mac, ou lance `CoachBeta` en Debug sur un simulateur iPhone dans Xcode. Laisse le serveur en marche pendant le test ; `Ctrl+C` l'arrête. Le mode local n'utilise pas Cloudflare Access et **n'a pas d'authentification** : ne le publie pas sur le réseau. `localhost` sur un iPhone physique désigne l'iPhone, pas le Mac ; ce mode n'est pas activé sur l'appareil réel.

Le serveur utilise `coach.db` et `data/` sur ce Mac, indépendamment des données du Mac mini. Il ne récupère pas les comptes, activités ou profils hébergés. Pour essayer des données entièrement synthétiques, le générateur du dépôt est disponible avec `.venv/bin/python examples/make_demo_data.py` : il écrit dans `data/` et peut écraser des fichiers de démo du même nom ; ne l'exécute que si cela te convient.

### iPhone sur le même Wi-Fi (Debug uniquement)

Un build Debug lit l'adresse du serveur de développement dans `COACH_LOCAL_DEV_URL` (HTTP, adresse privée ou `.local`, port obligatoire). Vide, il utilise le serveur hébergé ; Release ignore ce réglage.

```sh
ip=$(ipconfig getifaddr en0)
COACH_MODE=local .venv/bin/python -m uvicorn app.main:app --host "$ip" --port 8000
xcodebuild -project mobile/ios/CoachBeta.xcodeproj -scheme CoachBeta -destination 'id=<UDID>' \
  -configuration Debug -allowProvisioningUpdates "COACH_LOCAL_DEV_URL=http:/$()/$ip:8000" build
```

Le serveur écoute sur l'adresse Wi-Fi du Mac seulement, sans authentification : toute personne du même réseau peut y accéder. N'utilise que des données de test, sur un réseau de confiance, et arrête-le (`Ctrl+C`) après le test. iOS demande l'autorisation « réseau local » au premier lancement.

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
