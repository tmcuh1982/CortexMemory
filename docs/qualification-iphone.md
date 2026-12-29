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

## Inscription durable

Ce mode séparé conserve une seule inscription active pour le profil fictif Traveller. Les paragraphes sur la clé éphémère concernent uniquement les anciens parcours de corrections. Depuis Terminal sur le Mac, dans le dépôt, utiliser le même interpréteur et les prérequis Tailscale ci-dessus. Lancer une commande à la fois et scanner le nouveau QR à chaque lancement.

1. `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey enroll` crée la clé dans Safari. La première signature confirme sa possession avant l’écriture. Une clé active bloque une deuxième inscription. Terminer le voyage.
2. `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey travel` reprend la clé après arrêt du processus. Chaque étape ferme la base précédente, recrée le service, recharge la politique locale et vérifie une nouvelle signature. En Pologne le profil fictif est initialisé si nécessaire. En Allemagne le canal personnel refuse le souvenir du foyer. En Belgique puis de retour en Pologne, la session de chaque robot refuse le souvenir de l’autre foyer et lit le souvenir commun.
3. `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey revoke` rejoue le voyage. Confirmer la révocation puis signer le dernier défi. Le vérificateur garde temporairement la clé publique en mémoire pour distinguer une signature valide refusée d’une signature incorrecte. Le registre est relu après fermeture et réouverture. Si le test s’arrête après révocation, la clé reste révoquée. Une nouvelle inscription requiert le mode enroll. Le gestionnaire de mots de passe peut conserver l’ancienne entrée.

Le répertoire privé `~/Library/Application Support/CortexMemory/PhoneTrial` contient la base et le registre. La clé de chiffrement et le témoin local utilisent le Trousseau du Mac, compte technique `PhoneTrialV1` et témoin associé. Le coffre chiffre le profil, l’identifiant WebAuthn, la clé publique, le pseudonyme technique, l’origine, l’empreinte du pair et le compteur. Le registre conserve le dernier compteur lors d’une restauration. Les compteurs constamment nuls sont acceptés avec des défis aléatoires à usage unique, conformément au [modèle de compteur WebAuthn](https://www.w3.org/TR/webauthn-3/#sctn-sign-counter). Aucun secret de signature du téléphone ne transite par le serveur.

Le test suppose un opérateur de confiance, une instance unique, un seul pair iOS sélectionné et un QR confidentiel. Le pair est vérifié à chaque connexion. Un changement de pair ou de domaine bloque la reprise. Ne pas supprimer le registre pour réinitialiser une inscription. En cas de perte du téléphone, utiliser la révocation administrative locale par identifiant décrite dans [Mobilité](mobilite.md). Le coffre de qualification ne couvre pas une restauration intégrale simultanée du Mac et du Trousseau. Les souvenirs fictifs sont chiffrés dans le nouveau format SQLite. Aucun suivi de position ni accès à un robot physique. La clé peut être synchronisée par le gestionnaire du téléphone. La réussite ne certifie pas l’exclusivité matérielle de la clé.

### Résultat sur iPhone physique du 26 décembre 2026

Trois processus HTTPS successifs ont terminé le parcours Pologne, Allemagne, Belgique, retour en Pologne. Le premier a inscrit une clé. Le deuxième a repris la même inscription sans création, révoqué son accès puis vérifié une nouvelle signature valide dont l’accès a été refusé après redémarrage du service. Le troisième a inscrit une nouvelle clé et terminé le parcours. Une quatrième ouverture indépendante du coffre a confirmé un seul profil en version 1, une seule inscription WebAuthn active et un retrait enregistré. Aucune écoute observée sur TCP 9443 après l’essai. Le Trousseau a nécessité la session graphique via Terminal. Le Mac et l’iPhone n’ont pas été redémarrés. Les pays et les robots ont été simulés.

## Corrections avec la clé permanente

Après inscription, lancer dans Terminal `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey corrections`. Scanner le QR avec l’iPhone inscrit. Le parcours exige le même pair Tailscale et la même origine HTTPS. Aucune inscription de secours. La clé reste active à la fin.

Dans Belgium, Poland puis Shared, valider la première proposition et refuser la deuxième. Safari demande une signature à la première lecture et à chaque décision. Les lectures suivantes utilisent la session de la page. Chaque choix possède son propre défi lié à la proposition en cours. Les contrôles portent sur le texte, la version, les droits et la validité de l’inscription. La page interroge le serveur pendant la consultation et masque la proposition si le contrôle échoue. Le défi initial et les décisions sont limités à 60 secondes. Par défaut, après une décision, la lecture suivante doit commencer sous 90 secondes. La fenêtre globale de qualification est de 295 secondes à compter du lancement du serveur.

La première assertion vérifiée crée un [cookie de session](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie) opaque `__Host-CortexMemory`, avec `Secure`, `HttpOnly`, `SameSite=Strict`, chemin racine et sans domaine explicite. Après authentification, la page conserve un jeton distinct dans le stockage de session de l’onglet. Chaque requête de session exige les deux valeurs, le pair inscrit et l’origine exacte. Les cookies peuvent être envoyés à d’autres ports HTTPS du même hôte. Réserver ce nom DNS à des services de confiance. Les contrôles périodiques ne prolongent aucun délai.

« Se déconnecter » ferme la session et purge les projections. La dernière décision ferme aussi la session. En cas d’interruption le cookie peut rester dans Safari, mais le serveur cesse de l’accepter à l’expiration, à la révocation ou à l’arrêt. La vérification utilisateur [WebAuthn](https://www.w3.org/TR/webauthn-3/#user-verification) est obligatoire pour les décisions. iOS choisit le mécanisme local, par exemple Face ID ou le code de l’appareil.

Le service de qualification utilise le coffre du Mac pour vérifier l’inscription et actualiser le compteur. Une base temporaire séparée contient uniquement les souvenirs fictifs. Les robots et les modifications des fichiers Markdown sont simulés. Les trois projections Obsidian sont de véritables dossiers temporaires. Le script ne pilote pas l’application Obsidian et ne touche à aucun coffre personnel. Il contrôle la version 2 et le nouveau texte après validation, la version 1 et le texte initial après refus, la séparation des fichiers et des index puis la purge. Toute décision différente de la consigne est respectée et peut rendre la couverture incomplète.

### Régler les délais et reprendre dans Safari

Dans Terminal, le serveur de confiance accepte par exemple cette commande.

```sh
uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey corrections --session-seconds 270 --idle-seconds 75
```

- `--session-seconds` fixe la durée à partir de la première lecture authentifiée, entre 10 et 295 secondes. Le serveur ferme toujours au plus tard 295 secondes après son lancement, délai de scan compris.
- `--idle-seconds` fixe le délai entre deux actions, entre 10 secondes et la durée de session. Par défaut, il vaut 90 secondes ou la durée totale si elle est plus courte. Le délai de décision reste plafonné à 59 secondes côté serveur.
- Dans le même onglet Safari, recharger une proposition ouverte puis recharger entre deux lectures. Le serveur vérifie l’inscription, les autorisations et, pour une proposition ouverte, sa version et son texte. Il renouvelle le jeton de page et les défis de décision sans prolonger les délais. Il ne rejoue aucune décision.

Seul le jeton opaque est placé dans [sessionStorage](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage). Aucun texte de note ni défi n’y est stocké. Le jeton est accessible aux scripts de la même origine. Un onglet dupliqué peut en recevoir une copie, que la rotation du jeton invalide lors de la reprise. Ne pas partager cette origine avec des scripts tiers. Si ce stockage est bloqué ou perdu, la reprise échoue. La fermeture du serveur, l’expiration et la déconnexion nécessitent un nouveau parcours. La reprise avant la première authentification et la récupération après redémarrage du service ne sont pas prises en charge.

### Résultat du 26 décembre 2026 avant les cookies de session

Le serveur a vérifié six lectures et six décisions signées depuis l’iPhone physique. Les contrôles SQLite et Markdown ont réussi pour chacune des décisions.

| Coffre | Validation en version 2 | Refus avec maintien de la version 1 |
|---|---|---|
| Belgium | Prévoir du café et du lait. | Arroser mardi. |
| Poland | Kupić chleb i masło. | Spacer rano. |
| Shared | Soirée jeux samedi. | Repas dimanche. |

Les lectures croisées des notes domestiques ont été refusées dans les deux sens. Les notes communes étaient accessibles aux deux sessions autorisées et projetées uniquement dans Shared. Le dernier contrôle a confirmé la purge des fichiers Markdown et la présence de la même inscription active. Après arrêt, aucune écoute observée sur TCP 9443. Aucun redémarrage du Mac.

### Résultat du 26 décembre 2026 avec cookie de session

Sur l’iPhone physique, une première assertion WebAuthn a ouvert la session. Le serveur a accepté les cinq lectures suivantes avec le cookie et le jeton de page, sans nouvelle assertion de lecture. Il a vérifié six signatures de décision, une validation et un refus par coffre. Les contrôles SQLite, Markdown, séparation et purge ont réussi. L’inscription permanente est conservée. Aucune écoute observée sur TCP 9443 après fermeture. Le serveur constate la vérification utilisateur sans connaître la méthode locale choisie par iOS.

Les essais de déconnexion anticipée, expiration, retrait d’inscription en cours de session, refus intersite et rejet des cookies invalides sont des tests hors ligne avec données fictives.

### Reprise Safari et délais configurables, 26 décembre 2026

Les essais hors ligne avec signatures synthétiques ont vérifié la reprise pendant la consultation et entre deux lectures dans les trois coffres, la conservation des échéances et le refus d’une ancienne signature, d’un jeton remplacé, d’une note modifiée ou d’une inscription révoquée. Le lancement sur Mac avec les valeurs 270 et 75 secondes a expiré sans requête HTTPS. Aucune écoute observée sur TCP 9443 après fermeture. La reprise sur iPhone physique reste à qualifier.

### Rechargement automatique de qualification

Ajouter `--test-reload` à la commande de correction pour que Safari recharge la page après la première lecture authentifiée et après la première décision signée. Le mode exige le stockage de session de l’onglet. Les réponses de reprise ne déclenchent aucun nouveau rechargement. Le mode ordinaire reste manuel. Les deux décisions par coffre nécessitent toujours une intervention sur le téléphone.

**Résultat sur iPhone physique.** Le premier parcours a réussi les six décisions sans rechargement observé. Au second passage avec `--test-reload`, Safari a repris la première proposition Belgium et l’étape précédant la deuxième lecture. Une seule authentification de lecture, deux reprises et six décisions signées ont été observées. Les contrôles SQLite et Markdown, la séparation Belgium, Poland et Shared et la purge ont réussi. Durées configurées de 270 et 75 secondes. L’expiration à ces seuils reste testée uniquement hors ligne. Aucune écoute observée sur TCP 9443 après fermeture.

### Expiration et réauthentification

Lancer `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey corrections --test-expiry`. Ce mode utilise des délais fixes et le même plafond privé de 295 secondes. Il ne se combine pas avec les options de durée ou de rechargement.

1. Après la première signature, laisser Safari ouvert. La première session est limitée à 90 secondes, avec 10 secondes d’inactivité. La page affiche un compte à rebours sans envoyer de requête de maintien.
2. Après le refus de reprise, choisir « Se réauthentifier ». Valider la proposition fictive Belgium avant 25 secondes. La durée totale et le délai d’inactivité sont tous deux fixés à 25 secondes. La décision décale l’échéance d’inactivité au-delà de la limite totale, qui reste inchangée. Attendre la seconde expiration.
3. Se réauthentifier et terminer les six décisions dans Belgium, Poland et Shared. Cette dernière session reste limitée par le temps restant du serveur.

À chaque expiration, le serveur révoque les sessions des robots simulés et vérifie la purge des projections. Safari tente une reprise avec les anciennes valeurs. Une réponse 403 est attendue. Une nouvelle signature est nécessaire avant toute lecture. La nouvelle session utilise un autre cookie, un autre jeton et une nouvelle base de démonstration temporaire. L’inscription permanente reste active. Les transitions automatiques sont réservées à ce test. Le parcours ordinaire s’arrête à expiration.

**Résultat sur iPhone physique.** Les deux expirations ont été observées dans Safari, après 10 secondes d’inactivité puis à la limite totale de 25 secondes malgré une validation Belgium intermédiaire. Les deux reprises ont été refusées après purge et suivies chacune d’une nouvelle authentification WebAuthn réussie. Après la deuxième réauthentification, les six décisions signées ont réussi avec contrôle des versions SQLite et Markdown, de la séparation des foyers et de la purge finale. Aucune écoute observée sur TCP 9443 après fermeture. Les durées sont les seuils du serveur, sans mesure de la latence de Safari.

### Migration du coffre de qualification

La commande hors ligne `uv run --locked --extra phone python -I scripts/qualify_phone.py --migrate-memories` convertit une seule fois `trial.sqlite` vers `trial-v2.sqlite` dans le dossier privé PhoneTrial. Le serveur utilise uniquement le nouveau chemin. Sur le Mac de test, une réouverture dans un processus distinct a retrouvé neuf révisions, un profil et une inscription WebAuthn. Aucun accès réseau ni nouvelle signature sur téléphone pour cet essai. Le fichier initial est resté intact et contient les anciens souvenirs fictifs en clair.
