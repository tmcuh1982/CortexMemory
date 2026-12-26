# Recette iPhone sur réseau privé

## Résultat du 26 décembre 2026

Le Mac a reçu une connexion HTTPS de l’iPhone sélectionné sur Tailscale. Le serveur a vérifié l’enregistrement WebAuthn, une assertion de lecture puis une assertion de validation. La correction fictive du foyer belge a été acceptée. Le service a révoqué le robot simulé, contrôlé l’absence de fichiers Markdown et arrêté le serveur. Aucune écoute sur 9443 observée ensuite. Aucun identifiant de téléphone, de compte ou de certificat n’est conservé dans ce rapport.

## Résultats complémentaires sur iPhone physique

Le premier passage étendu a enregistré deux validations, dans Poland puis Shared, avec vérification de la version 2. La limite globale de la session a interrompu le parcours avant la troisième lecture.

Au second passage, le serveur a vérifié la nouvelle inscription et les assertions WebAuthn de chaque lecture et décision.

| Étape | Observation |
|---|---|
| Poland, refus | SQLite conserve le texte original en version 1. La vue locale est purgée. |
| Shared, validation | SQLite enregistre le texte proposé en version 2. La vue est purgée. |
| Shared, consultation | La page a interrogé le serveur pendant que la proposition était affichée. Après révocation du robot simulé, aucune note Markdown ne restait. Les deux tentatives tardives côté service ont été refusées. La page de l’iPhone a confirmé le masquage et le vidage des textes. |

Le serveur s’est arrêté après réception de l’accusé. La page et le canal Tailscale sont réels. Les deux vues utilisent le robot simulé PL et des données fictives. Les tentatives tardives sont des contrôles internes du service, sans nouvelle signature sur l’iPhone. Le premier Reachy physique, les tests de latence et l’audit des règles réseau restent à qualifier. Les scénarios T01 à T18 restent logiciels.

## Parcours Poland et Shared

Sur le Mac, double-cliquer sur `scripts/iPhone.command` dans Finder ou lancer `uv run --locked --extra phone python scripts/qualify_phone.py --extended`. Avant de démarrer, vérifier les prérequis Tailscale ci-dessous et fermer les pages contenant un ancien QR. Ce mode utilise le robot polonais simulé et une seule clé de test pour trois lectures authentifiées. Le mode sans option conserve la démonstration belge. Un nouveau lancement nécessite une nouvelle inscription.

1. **Poland** — refuser la proposition « Kupić kawę i mleko. ». Le serveur vérifie la conservation du texte d’origine en version 1 et ferme la vue locale.
2. **Shared** — valider la proposition « Soirée jeux samedi. ». Le serveur vérifie la version 2 et ferme la première vue partagée. Les deux premières décisions restent libres. Suivre les consignes pour reproduire le scénario prévu.
3. **Shared** — laisser la proposition « Repas dimanche à midi. » au premier plan. Les boutons sont désactivés pour cette étape. Six secondes après le premier contrôle de consultation, le serveur révoque le robot polonais simulé. Il contrôle la purge des fichiers puis tente une validation et un refus tardifs, qui doivent tous deux échouer. La page interroge le serveur toutes les 1,2 seconde, vide les champs et masque les boutons. Elle envoie un accusé uniquement après avoir vérifié cet état du DOM.

Un accusé de la page ne prouve ni l’effacement d’une capture d’écran ni celui des caches système. Un passage en arrière-plan interrompt la lecture. Une panne réseau masque la proposition sans attester une révocation. Le scénario vérifie une révocation programmée côté serveur sur une vue active, sans accès administratif depuis le téléphone.

## Reproduire sur des données fictives

1. Sur le Mac et l’iPhone de test, vérifier Tailscale et le DNS privé. Le script exige un seul pair iOS en ligne. Vérifier son identité avant le lancement. Utiliser un Mac de confiance. Restreindre les règles du réseau privé à l’iPhone vers le port TCP 9443 du Mac. Le script ne modifie ni les règles réseau ni Serve. Ne pas utiliser Funnel ou une redirection de port.
2. Depuis le dépôt, lancer `uv run --locked --extra phone python scripts/qualify_phone.py`. Le script utilise la CLI Tailscale et son certificat HTTPS. Une émission peut inscrire le nom DNS de la machine dans les [journaux publics des certificats](https://tailscale.com/docs/how-to/set-up-https-certificates). Le certificat et sa clé de travail restent hors dépôt. La copie de la clé est retirée après chargement. Le cache éventuel de Tailscale est distinct.
3. Scanner le QR local dans les cinq minutes, sans le partager. Fermer la page du QR une fois scanné. Refuser toute alerte de certificat. Créer une clé de test, vérifier son identité puis choisir une décision. Chaque étape après le démarrage de l’appairage est limitée à 60 secondes, sans prolonger la session. Si la page est masquée pendant la lecture, reprendre avec une nouvelle session. Une nouvelle exécution crée une nouvelle clé.
4. Supprimer uniquement la clé de test associée au compte temporaire `demo-…` dans le gestionnaire de mots de passe après l’essai. La fermeture du serveur ne supprime pas cette entrée. Le serveur ne réutilise pas la clé au lancement suivant.
5. Contrôler la fin du processus et l’absence d’écoute avec `lsof -nP -iTCP:9443 -sTCP:LISTEN`. Pour les tests sans réseau, utiliser `uv run --extra phone pytest -q tests/test_qualify_phone.py`.

## Limites de confiance

Le serveur de test écoute seulement sur les adresses Tailscale du Mac. Il contrôle l’adresse du pair puis son identifiant stable via `tailscale whois` avant la négociation TLS 1.3. Ce filtrage applicatif ne prouve pas l’absence de règles trop larges dans le réseau. Aucun audit des accès latéraux ni test depuis un autre appareil physique n’a été réalisé.

L’accès initial repose sur le pair sélectionné et la possession du QR. La clé est inscrite pour cette session seulement, sans registre permanent des résidents ni attestation matérielle. Une clé synchronisée par le gestionnaire de mots de passe ne constitue pas une preuve d’exclusivité du téléphone. La vérification de l’utilisateur, du domaine, de l’origine et des défis est déléguée à WebAuthn. Les deux décisions ont des défis distincts liés à une seule proposition et à une seule session. Le service de confiance contrôle les droits, la version et le texte au moment de la décision.

La modification Markdown est produite dans un dossier de test temporaire par le script. Aucun coffre personnel, service robot, API du simulateur ou base existante n’est publié. Le test ne doit pas servir de passerelle permanente. Un arrêt brutal peut laisser des fichiers temporaires. Aucun accès à CortexMux ou Hermes n’est requis.
