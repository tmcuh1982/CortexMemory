# Trousseau et sauvegarde quotidienne sur Mac

Ce guide prépare un pilote local sur données fictives. L’import du paquet ne crée aucune entrée dans le Trousseau et ne charge aucun LaunchAgent.

## Clé du coffre

`cortexmemory.keychain.mac_vault` utilise directement [SecItemAdd](https://developer.apple.com/documentation/security/secitemadd(_:_:)) et [SecItemCopyMatching](https://developer.apple.com/documentation/security/secitemcopymatching(_:_:)). Le service de Trousseau est `local.cortexmemory.vault.v1`. Chaque installation reçoit un nom de compte technique distinct, de 1 à 64 caractères alphanumériques ASCII, tirets ou soulignements. Ne pas utiliser d’identité personnelle.

La création génère localement 32 octets aléatoires et refuse de remplacer une entrée existante. La synchronisation du secret est désactivée. La lecture demande le refus en cas d’interaction nécessaire. Une clé inaccessible, absente ou invalide bloque l’opération sans régénération automatique. La clé ne figure ni dans les arguments, ni dans le fichier de planification, ni dans les journaux applicatifs. Elle transite en mémoire dans le processus Python. Le Trousseau ne remplace ni l’isolation du compte de service ni une protection du disque. Les clés des robots restent éphémères, seules leurs empreintes sont conservées en mémoire par le serveur.

## FileVault et support physique

Vérifier `/usr/bin/fdesetup status` sur le Mac. Les projections Markdown restant en clair, réserver les essais aux données synthétiques. Pour activer le chiffrement, suivre la [procédure Apple](https://support.apple.com/fr-fr/guide/mac-help/mh11785/mac) dans Réglages Système → Confidentialité et sécurité → FileVault. Le titulaire s’authentifie directement auprès de macOS et choisit sa méthode de récupération. Garder la clé de secours hors du Mac et du dépôt. La clé de FileVault et celle de CortexMemory ont des usages distincts.

La commande de maintenance vérifie que le dossier de sauvegarde repose sur un volume externe monté, accessible en écriture et associé à des partitions physiques externes signalées par diskutil. Un volume logique du disque interne, une image disque, un chemin symbolique ou une identification incertaine sont refusés. La validation suppose que la base active reste sur le disque interne du Mac. Vérifier la disponibilité continue du support avant le lancement.

## Témoin distinct

Pour une installation externe, la clé est identifiée par `external.<UUID-volume>.<installation>` et son témoin par le même nom précédé de `checkpoint.`. L’UUID du volume entre dans le nom des entrées du Trousseau. Le fichier `<installation>.cmreplica` du support indépendant contient la dernière version chiffrée du registre. Le témoin local conserve son empreinte. Seule l’entrée du témoin est modifiée par [SecItemUpdate](https://developer.apple.com/documentation/security/secitemupdate(_:_:)). L’accès refusé au témoin ou sa disparition suspendent le coffre. Ne pas restaurer une ancienne copie du Trousseau avec une ancienne base. Le contenu du registre local doit aussi correspondre à la copie externe à chaque contrôle. Lire les [limites de reprise](reprise.md#témoin-de-fraîcheur) avant le premier essai.

## Préparer une nouvelle installation de test

Les exemples supposent un environnement installé avec `uv sync --locked` et un volume de sauvegarde déjà monté. Préparer deux dossiers privés appartenant à l’utilisateur, en mode 0700. Le volume de sauvegarde doit prendre en charge les permissions POSIX et les liens physiques. Choisir un support indépendant. Deux volumes logiques distincts ne garantissent pas deux disques physiques.

~~~sh
BASE="$HOME/Library/Application Support/CortexMemory-demo"
COPIES="/Volumes/SupportTest/CortexMemory-demo"
PY="$PWD/.venv/bin/python"
"$PY" -I -m cortexmemory.maintenance init demo "$BASE" "$COPIES"
"$PY" -I -m cortexmemory.maintenance run demo "$BASE" "$COPIES"
~~~

`init` crée uniquement un nouveau coffre, avec `active.db` et `recovery.db`. Ne pas l’utiliser pour une migration. En cas d’interruption après ajout de la clé, vérifier l’état du coffre avant toute reprise. Ne jamais effacer une clé sur la seule indication d’une erreur de démarrage. Pour le serveur de confiance, ouvrir `Store(base / "active.db", vault=mac_vault("demo", base / "recovery.db", external=copies))` avec le même compte et les mêmes chemins. `copies` est le chemin du dossier externe. Les anciens coffres de démonstration sans support externe restent séparés. Aucune migration implicite ne leur attribue un témoin externe.

## Planifier et contrôler

Après avoir testé la restauration sur une destination neuve et vérifié les autorisations du compte macOS, produire le fichier [LaunchAgent](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html) depuis la racine du projet. Les variables de l’exemple précédent doivent être définies. Choisir un nom de fichier libre.

~~~sh
AGENT="$HOME/Library/LaunchAgents/local.cortexmemory.backup.demo.plist"
( set -C; umask 077; "$PY" -I -m cortexmemory.maintenance plan demo "$BASE" "$COPIES" > "$AGENT" )
plutil -lint "$AGENT"
launchctl bootstrap "gui/$(id -u)" "$AGENT"
launchctl print "gui/$(id -u)/local.cortexmemory.backup.demo"
~~~

La tâche se lance au chargement et chaque jour à 03 h 15, heure locale du Mac. La session utilisateur, le Trousseau et le support doivent être accessibles. Le fichier référence le chemin absolu de Python. Régénérer le plan après déplacement. Le lancement est manuel dans ce guide afin de ne pas activer de tâche permanente pendant les tests.

`run` exige des volumes distincts et ouvre la base et le registre en lecture seule. La tâche vérifie le chiffrement, la provenance et l’intégrité SQLite de l’archive du jour avant la rotation. Un nouvel appel le même jour vérifie l’existant sans l’écraser. Les fichiers quotidiens de cette installation datés d’au moins 30 jours sont supprimés après vérification individuelle. Les autres noms et liens symboliques sont ignorés. La date de rétention est celle du nom de fichier. Réserver le dossier à la tâche. Une archive invalide exige une intervention. Le code de sortie non nul indique un échec. Il n’existe pas encore d’alerte automatique ni de garantie de rattrapage si le volume est absent.

Pour arrêter la tâche, utiliser `launchctl bootout "gui/$(id -u)" "$AGENT"` puis déplacer le fichier hors de LaunchAgents. Conserver la clé, le registre et les archives.

## Reprise après restauration intégrale du Mac

Arrêter le service et la tâche de sauvegarde. Conserver intact le support externe, hors de la restauration du Mac. Le Trousseau doit encore contenir la clé et le témoin correspondant à l’installation. Préparer sur le Mac un dossier privé vide et sélectionner l’archive chiffrée dans le dossier du disque indépendant. Exemple avec les variables précédentes et les chemins à adapter.

~~~sh
SORTIE="$HOME/Library/Application Support/CortexMemory-reprise"
ARCHIVE="$COPIES/nom-de-la-copie.cmbackup"
"$PY" -I -m cortexmemory.maintenance recover demo "$BASE" "$COPIES" --archive "$ARCHIVE" --output "$SORTIE"
~~~

Cette opération explicite authentifie le registre externe. Si le témoin local a reculé, elle exige un registre local correspondant à ce témoin, une séquence externe strictement supérieure et la préservation des marqueurs locaux. Elle avance alors le témoin du Trousseau avant de publier le registre neuf et la base filtrée. Elle ne modifie pas les anciens fichiers SQLite. Après avancement, l’ancienne base reste bloquée. En cas d’interruption, conserver les fichiers et reprendre dans un nouveau dossier vide. Vérifier la base de reprise avant de basculer le service et la tâche sur le nouveau chemin. Ne jamais faire fonctionner simultanément deux écrivains.

## Limites de reprise

Une copie quotidienne ne suffit pas pour survivre à la perte du Mac. La réplique externe est tenue à jour de façon synchrone. La récupération de la clé, la rotation des secrets et la protection contre un retour simultané du Mac et du support externe restent à organiser. La réplique partage le support des archives et ne doit pas être restaurée avec une ancienne archive. Sans clé, registre et témoin à jour, la restauration échoue. Suivre la [procédure hors ligne](reprise.md). Voir aussi la [migration des souvenirs](reprise.md#souvenirs-et-historique).

Les tests unitaires interceptent les appels au Trousseau. Le [procès-verbal de qualification Mac](qualification-mac.md) distingue les contrôles réellement effectués sur cet hôte et les essais encore nécessaires.
