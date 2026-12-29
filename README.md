# CortexMemory

Bibliothèque Python locale pour deux Reachy Mini Wireless partageant une mémoire centrale. Version 0.1.0.dev0, prototype sur données fictives. Python 3.12 ou ultérieur. Serveur HTTP local facultatif. Aucune dépendance à Hermes ou CortexMux.

## Démarrage

Avec Python 3.12 ou ultérieur et [uv](https://docs.astral.sh/uv/), lancer les commandes suivantes depuis un terminal.

```sh
git clone https://github.com/tmcuh1982/CortexMemory.git
cd CortexMemory
uv sync --locked
uv run python scripts/recette.py
```

La commande de recette exécute les tests et affiche le bilan des scénarios T01 à T18. Le [procès-verbal](docs/recette.md) précise ce que la simulation vérifie et les essais à réaliser sur le matériel.

### Créer un souvenir commun en Pologne et le relire en Belgique

Exécuter cet exemple dans `uv run python`. La base temporaire est supprimée à la sortie du bloc. Les tests de `tests/test_service.py` simulent deux appareils et un téléphone. Le fichier SQLite reste sur le serveur central.

~~~python
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from cortexmemory import Fact, Store
from cortexmemory.service import Device, Policy, Service

with TemporaryDirectory() as folder, Store(Path(folder) / "demo.db") as db:
    service = Service(db)
    service.configure(
        Policy(
            person="demo",
            homes={"PL", "BE"},
            common=True,
            common_write=True,
            recording=True,
        )
    )
    sessions = {}
    for site in ("PL", "BE"):
        robot = Device(name="reachy-" + site, site=site, room="salon")
        key = service.provision(robot)
        public = service.start(robot.name, key, site)
        # Simulation du téléphone après vérification indépendante de la personne.
        sessions[site] = service.elevate(public, "demo")
    note = Fact(text="Prévoir du café", source="exemple fictif")
    saved = service.create(
        sessions["PL"], note, uuid4(), scope="shared", confirmed=True
    )
    assert service.search(sessions["BE"], "café") == [saved]
~~~

## Chiffrement des souvenirs

Utiliser `Store(path, vault=vault)` pour conserver les souvenirs après arrêt. Le contenu, les versions, les propriétaires et les index de visibilité sont chiffrés ensemble. Le processus de confiance applique les permissions en mémoire avant restitution. Sans coffre, réserver les fichiers aux essais temporaires. [Migration et restauration des bases existantes](docs/reprise.md#souvenirs-et-historique).

## Profil personnel et mobilité

Rejouer le [voyage avec un seul iPhone simulé](docs/mobilite.md) avec `uv run --offline --locked python scripts/travel_demo.py`. La personne conserve ses préférences en Pologne, en Allemagne et en Belgique. Chaque robot garde sa propre session et les droits de son foyer. Avec `Vault`, le profil et l’inscription du téléphone simulé sont chiffrés et survivent au redémarrage. La démonstration vérifie quatre redémarrages et la révocation. Sans coffre, le profil est volatil et l’inscription persistante est refusée.

## Obsidian

Sur le Mac après installation, ouvrir dans Finder `scripts/Belgium.command`, `scripts/Poland.command` ou `scripts/Shared.command`. Le téléphone simulé s’ouvre dans le navigateur local. La page indique le dossier temporaire à ouvrir dans Obsidian. Les corrections se valident ou se refusent dans la page. Voir le [mode web](docs/obsidian.md#téléphone-web-local).

Lancer `uv run python scripts/obsidian_demo.py --site PL --scope home`, puis ouvrir le dossier affiché comme coffre et consulter `Index.md`. Le [guide Obsidian](docs/obsidian.md) décrit la structure anglaise, les vues séparées BE, PL et Shared, les propositions de correction et les limites de confidentialité. L’export Markdown est désactivé par défaut. Les notes privées restent réservées au téléphone.

## Premier Wireless en Pologne

Rejouer le [scénario PL hors ligne](docs/qualification-wireless-pl.md) avec `uv run --offline --locked python scripts/qualify_wireless_pl.py`. Le rapport distingue les contrôles du noyau des essais matériels en attente. Aucun robot ni SDK requis.

## Qualification iPhone

Avec la clé déjà inscrite, lancer le [parcours des trois coffres](docs/qualification-iphone.md#corrections-avec-la-clé-permanente) via `uv run --locked --extra phone python -I -u scripts/qualify_phone.py --passkey corrections`. Une authentification ouvre les lectures de la session sur iPhone. Chaque validation et chaque refus exigent une nouvelle signature. Six décisions sur des notes fictives permettent de vérifier séparément Belgium, Poland et Shared. [Configurer la durée et reprendre après rechargement de Safari](docs/qualification-iphone.md#régler-les-délais-et-reprendre-dans-safari).

Le [parcours durable](docs/qualification-iphone.md#inscription-durable) utilise `--passkey enroll`, puis `--passkey travel` ou `--passkey revoke`. Sur le Mac, le Trousseau protège le coffre dédié au profil fictif Traveller. Chaque étape nécessite une nouvelle signature. Les deux robots et le déplacement sont simulés.

Le [test iPhone sur Tailscale](docs/qualification-iphone.md) utilise une clé d’accès WebAuthn éphémère côté serveur et une correction Markdown fictive. Les dépendances de l’option `phone` sont réservées à ce test. Le simulateur local reste sur la boucle locale. Le mode `--extended` du script iPhone enchaîne le refus dans Poland, la validation dans Shared et la révocation en cours de consultation.

## API locale et téléphone simulé

Le [contrat HTTP et le scénario d’appairage](docs/api-locale.md) décrivent les deux canaux. Lancer `uv run pytest -q tests/test_api.py` pour reproduire les échanges PL et BE sans réseau. Aucun serveur ne démarre à l’import.

## Frontière de confiance du simulateur

Utiliser une seule instance de `Service` sur un seul fil d’exécution. Réserver `Store`, `Access`, le provisionnement, les politiques et les révocations au serveur. Ne jamais exposer ces objets au robot ou au modèle. Une modification de politique invalide toutes les sessions de la personne. Le redémarrage perd clés, politiques et sessions. Reprovisionner depuis une configuration de confiance.

- Chaque appareil reçoit une clé aléatoire. Le serveur garde son empreinte en mémoire. Un site incohérent signalé au démarrage authentifié suspend l’appareil jusqu’au reprovisionnement. La pièce et le fuseau relèvent du registre local. Les révisions gardent le site et l’instant UTC, sans champ de fuseau distinct.
- Chaque `start` remplace la conversation précédente du robot. Dans l’exemple en mémoire, `elevate` simule directement une authentification indépendante. Pour HTTP, suivre le [protocole local](docs/api-locale.md). Le jeton change et expire au plus tard cinq minutes après le début, même en activité. Appeler `end` dès une interruption, un doute ou un changement de locuteur.
- Le robot ne reçoit aucun souvenir privé. Pour un UUID privé déjà connu, seul l’adaptateur de téléphone utilise `approve_read` puis `phone_read`. Le code vaut pour une lecture de la version courante pendant 60 secondes au maximum. Le téléphone simulé peut créer un souvenir privé après confirmation. Ne jamais journaliser les clés, jetons ou codes.
- Les contrôles portent sur les appels synchrones. Avant une restitution différée, relire la ressource avec la session en cours et abandonner toute ancienne sortie. La file simulée vérifie chaque fragment. La détection physique du changement de locuteur reste à intégrer.

## Simulation des deux résidences

Le [guide de simulation](docs/api-locale.md#agenda-fictif-messages-et-voix) détaille l’agenda personnel fictif, les dépôts de messages avec remise privée et la restitution vocale par fragments. L’agenda et les boîtes de réception sont désactivés par défaut. Le [guide de reprise](docs/reprise.md) décrit la persistance chiffrée facultative des messages et accusés, la restauration avec suppressions et les coupures simulées. Les files vocales restent volatiles. Aucun appareil ni compte externe n’est requis.

## Règles du noyau

- L’application de confiance construit Access après vérification de la personne, du site et de l’appareil. Ne jamais accepter ce contexte depuis un modèle ou un client. Renouveler les droits à chaque appel et contrôler la restitution. Une session expirée ou anonyme ne lit rien.
- private par défaut exige le canal privé du titulaire. home exige une appartenance au foyer du robot et reste sur ce site. shared exige une appartenance locale et le droit commun. L’historique suit la même visibilité. Seul l’auteur corrige ou oublie. Pour écrire, ajouter explicitement le site à `writable_homes` pour home ou accorder `common_write` pour shared. Par compatibilité, readable_homes reprend homes et common_read reprend common à la construction si ces champs sont omis. Pour un dépôt seul, fournir readable_homes vide ou common_read désactivé. L’appartenance au site et, en commun, common restent obligatoires. La création renvoie la note soumise. Une répétition sans droit de lecture est refusée sans doublon. Historique, correction et oubli exigent toujours la lecture. Sans consentement `recording`, création et correction sont bloquées, l’oubli reste possible.
- Créer avec un UUID par intention et le réutiliser en cas de nouvelle tentative. Un conflit de version exige une relecture. La correction conserve la provenance des versions antérieures. L’oubli efface les révisions de la base active et garde un marqueur avec identifiants, site et portée pour empêcher une reprise du même envoi.
- La recherche littérale ignore la casse, applique les droits en SQL, puis filtre les textes autorisés en mémoire. Réserver cette version aux petits volumes.

## Exploitation et recette

Le [guide Mac](docs/mac.md) détaille le stockage de la clé du coffre dans le Trousseau et la tâche quotidienne de sauvegarde sur volume distinct. Aucune activation automatique à l’installation. Lancer `uv run python scripts/recette.py` pour rejouer la [matrice T01 à T18](docs/recette.md) hors ligne.

Le [bilan de qualification Mac](docs/qualification-mac.md) maintient la restriction aux données synthétiques. La maintenance Mac exige un disque physique externe pour les archives et une réplique chiffrée du registre, vérifiée en complément du témoin du Trousseau. Débrancher le support bloque le coffre externe. Consulter la [procédure de reprise](docs/reprise.md) avant toute restauration. Les anciens coffres sans témoin restent fermés.

## Limites avant déploiement

En dehors du test iPhone isolé, le noyau ne fournit pas d’appairage physique, d’authentification par téléphone, de canal sécurisé distant, de restitution vocale ni de synchronisation hors ligne. Les souvenirs et leur historique sont chiffrés dans la base active. Sans Vault, la clé de simulation disparaît à la fin du processus. L’oubli ne couvre pas les copies externes. Le code appelant peut construire les droits, donc réserver ce prototype à un processus de confiance et à des données synthétiques.

Le [cahier des charges](docs/cahier-des-charges.md) décrit la cible. Les tests couvrent les parties simulables de T01 à T18 indiquées dans le procès-verbal. La recette complète reste à effectuer. Priorités suivantes — isolation du service domestique, appairage et authentification forte, qualification sur disque indépendant et essais matériels.

### Droits de modification des souvenirs domestiques

Les corrections et suppressions exigent en plus les droits explicites
`correctable_homes` et `deletable_homes` ou, en commun, `common_correct` et
`common_delete`. Ils sont désactivés par défaut. `Service.check_share` vérifie
une version locale du titulaire vers la mémoire commune avec confirmation,
`shareable_homes`, lecture locale, enregistrement et dépôt commun. Ce contrôle
ne crée ni copie ni autorisation réutilisable. Toute future publication devra
répéter ces vérifications dans la transaction de partage.

### Autorisations par site pour les messages et rappels

Les six ensembles de sites sont vides par défaut. En plus de l’appartenance,
message_send autorise l’envoi identifié, message_receive la réception,
message_receipt les accusés du destinataire et guest_deposit l’acceptation
de dépôts anonymes limités. Le consentement inbox reste distinct. Le téléphone
lié programme ses propres rappels avec reminder_schedule et les retire avec
reminder_claim au site prévu. Une révocation invalide ses anciens rappels,
même après réinscription. Ils restent volatils. Aucune annonce vocale.

## Liaison à la passerelle CortexIdentity

Le serveur de confiance peut raccourcir la session avec une échéance consciente
du fuseau via `Service.start(..., expires_at=...)`. La limite de cinq minutes
reste applicable et l’élévation conserve l’échéance. `Service.session_binding(request)`
vérifie la session et retourne uniquement appareil, site, personne et expiration.
Cet instantané ne donne aucun droit. Le revérifier avant chaque usage et ne
jamais exposer cette méthode sur les routes du robot.

## Licence

CortexMemory est distribué sous [licence MIT](LICENSE).

## Proposer un changement

[Demander une évolution ou signaler un bug](https://github.com/tmcuh1982/CortexMemory/issues/new/choose) ne nécessite aucun fork. Pour proposer du code, consultez le [guide de contribution](CONTRIBUTING.md) et la [feuille de route](ROADMAP.md). Le projet reste sous [licence MIT](LICENSE).
