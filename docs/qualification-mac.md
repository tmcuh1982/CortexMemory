# Qualification Mac · 0.1.0.dev0 · 17 décembre 2026

**Décision de recette** — Le simulateur est utilisable avec des données fictives. La mise en service domestique reste bloquée. Aucun robot, compte personnel ou réseau intersite n’a été utilisé. Aucun service permanent n’a été activé.

| Contrôle | Constat |
|---|---|
| Environnement | Mac arm64, macOS 27.2.1, Python 3.14.7, SQLite 3.53.4 |
| Installation | Roue construite hors ligne, installée dans un environnement temporaire avec les dépendances de production de uv.lock et exécutée hors dépôt avec Python isolé |
| Sauvegarde locale | Archive chiffrée, rejet du registre antérieur à l’oubli et restauration filtrée vérifiés en répertoire temporaire |
| Trousseau en tâche de fond | Création refusée dans la session de commande avec [OSStatus -25308](https://developer.apple.com/documentation/security/errsecinteractionnotallowed). Aucun repli |
| Session graphique | Exécution ponctuelle par launchd avec le Trousseau réel. Création et relecture de la clé synthétique, création, modification et relecture du témoin, restauration et nettoyage réussis |
| Planification | Fichier validé par plutil. Agents ponctuels déchargés après essai. Déclenchement quotidien à 03 h 15, session verrouillée et réveil non qualifiés |
| Disque | FileVault désactivé selon fdesetup. Base active en clair. Environ 20 Gio disponibles lors du contrôle |
| Disponibilité | Veille réglée à dix minutes sur secteur. Disponibilité continue non démontrée |
| Support indépendant | Aucun support de sauvegarde indépendant monté. Refus du même volume testé. Copie quotidienne sur un second support et reprise après perte du Mac non qualifiées |
| T01 à T18 | [Matrice hors ligne](recette.md). Les essais physiques et réseau restent distincts |

## Reproduire sans données réelles

Depuis un environnement installé, lancer `.venv/bin/python -I scripts/qualification_mac.py`. Le test utilise une base temporaire, un témoin fichier, une archive sur le même support et le validateur de plist. Il ne planifie aucune tâche. La fonction de test appelle directement la sauvegarde locale. La commande d’exploitation `maintenance run` conserve le contrôle de volume distinct.

L’option explicite `--keychain` utilise le Trousseau de la session Mac. Elle crée un compte technique aléatoire de test et son témoin, puis demande leur suppression à la sortie. Effectuer cet essai depuis le même contexte utilisateur et le même interpréteur que le futur agent. Une interruption brutale peut laisser des entrées temporaires. Ne jamais supprimer des entrées d’exploitation pour contourner un refus.

L’essai ponctuel sur cet hôte a exécuté ce script depuis la roue installée, avec un agent temporaire dans la session graphique utilisateur, un nom unique, RunAtLoad et sans calendrier. Le contrôle final n’a trouvé aucun agent de qualification chargé. La commande de qualification ne déploie pas l’agent quotidien.

## Conditions avant lancement

1. Protéger le volume contenant la base active et vérifier la récupération du disque. Ne pas injecter de souvenirs réels avant validation.
2. Préparer le compte d’exploitation isolé, le support indépendant et une stratégie de récupération de la clé, du registre et de son témoin de fraîcheur. Valider leur indépendance face à la perte ou à la restauration intégrale du Mac.
3. Rejouer le [guide Mac](mac.md) avec le compte cible. Contrôler une exécution programmée, le verrouillage de session, la veille, une déconnexion du support et une restauration séparée avec suppression.
4. Si un contrôle échoue, garder le canal domestique fermé et décharger la tâche selon le guide. Ne jamais supprimer ni recréer le témoin pour débloquer un coffre.
