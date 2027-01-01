# Coach Android — beta 1

Cette beta Android (Android 8.0+, API 26) utilise une `WebView` pour afficher l'application servie par <https://coach.mathiscertenais.com/>, derrière le même proxy Cloudflare que le service web (tunnel + Cloudflare Access par code email). Il n'y a aucun mode local dans l'app, et aucun site ni jeu de données n'est embarqué : il faut une connexion internet et le serveur disponible. La version hébergée peut différer du code présent dans ce dépôt.

## Périmètre et comportement

Identique à iOS : Today, activités et analyses (splits, laps, zones d'allure, GAP), records, coaching/plan et import de fichiers de course. Les autres entrées et les imports nutrition, musculation et wger sont masqués **dans la WebView uniquement** par `app/src/main/assets/BetaScope.css`, copie du fichier iOS (un test vérifie qu'elles restent identiques). C'est une simplification visuelle, **pas une barrière d'accès** : les données sont réelles et le serveur reste l'autorité. La PWA n'est pas modifiée.

- **Navigation** (`NavigationPolicy.kt`) : seuls `coach.mathiscertenais.com` et les sous-domaines Cloudflare Access chargent dans la WebView, en HTTPS. Un lien HTTPS touché ailleurs s'ouvre dans le navigateur ; le reste est bloqué. Aucune origine HTTP locale n'est acceptée, Debug compris.
- **Session** : la connexion Cloudflare Access est conservée par la WebView, distincte de celle de Chrome. `allowBackup` est désactivé pour qu'elle ne soit jamais copiée hors de l'appareil.
- **Import** : le sélecteur de fichiers Android s'ouvre sans filtre d'extension ; la page et le serveur valident toujours l'extension. La feuille de partage Android, Health Connect, la synchronisation en arrière-plan et le mode hors ligne des données ne sont pas inclus. La sélection multiple lit toutes les URI renvoyées par le sélecteur (ClipData) ; le test sur téléphone physique (Xiaomi, Android 17) reste à confirmer.
- Dialogues JavaScript, bouton retour (y compris le geste prédictif d'Android 13+), écran d'erreur avec « Réessayer » et textes EN/FR sont gérés nativement.

## Compiler et tester

Prérequis : Android Studio ou le SDK Android (`ANDROID_HOME`) et un JDK 17+. Depuis `mobile/android/` :

```sh
./gradlew testDebugUnitTest assembleDebug assembleRelease
```

L'APK Debug est dans `app/build/outputs/apk/debug/`. La version Release n'est pas signée : la signature (et donc une diffusion à des testeurs) reste à décider. Pour un test sur appareil, active le débogage USB, puis `adb install -r app/build/outputs/apk/debug/app-debug.apk`, ou lance le projet depuis Android Studio.

Un build Debug comme Release charge <https://coach.mathiscertenais.com/> via Cloudflare Access (code envoyé par email) : utilise une adresse autorisée. Il faut une connexion internet et le serveur disponible ; le trafic en clair reste désactivé (`usesCleartextTraffic="false"`). Sur émulateur comme sur téléphone, les données affichées sont celles de ton espace hébergé, pas une copie locale.

## Contrôles à faire sur un appareil réel

- [ ] Connexion Cloudflare par code, réouverture et expiration de session.
- [ ] Today, activités, détail (carte, splits/laps/zones/GAP), records, coaching et plan.
- [ ] Import d'un fichier KMZ/GPX/TCX/FIT depuis le sélecteur de fichiers et vérification du résultat.
- [ ] Retour, liens externes, dialogues de confirmation, rotation et tailles d'écran.
- [ ] Perte de réseau puis « Réessayer ».
- [ ] Aucun bouton hors périmètre visible.

Vérifié sur émulateur Android 16 (API 36) avec le serveur local : affichage de Today, périmètre de More et d'Import, ouverture du sélecteur de fichiers, retour, écran d'erreur hors réseau et nouvelle tentative. Ni la connexion Cloudflare Access ni un import de groupe de fichiers de bout en bout n'ont été validés ; le bouton « Recharger les données » doit aussi être revérifié au doigt sur téléphone.
