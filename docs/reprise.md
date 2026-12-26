# Persistance et reprise du simulateur

## Essai local reproductible

Exécuter `uv run pytest -q tests/test_recovery.py`. Les fichiers et clés sont synthétiques. Le test ouvre de nouveau la base, vérifie une remise unique, restaure une archive antérieure à un oubli et simule une coupure. Aucun réseau ni compte externe.

~~~python
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from cortexmemory import Store
from cortexmemory.service import Service
from cortexmemory.vault import Vault

with TemporaryDirectory() as root:
    folder = Path(root)
    key = token_bytes(32)
    vault = Vault(key, folder / "registre.db")
    archive = folder / "copie.cmbackup"
    with Store(folder / "active.db", vault=vault) as db:
        service = Service(db)
        service.disconnect("PL")
        service.reconnect("PL")
        db.backup(archive)

    target = folder / "reprise.db"
    vault.restore(archive, target)
    with Store(target, vault=vault) as db:
        service = Service(db)
~~~

La clé temporaire de cet exemple disparaît à la fin de l’essai. Pour reprendre après un arrêt, l’hôte doit conserver les mêmes 32 octets aléatoires dans un gestionnaire de secrets indépendant. Ne pas les passer en ligne de commande. Garder la base, le registre et les archives hors du dépôt. Sans Vault, la messagerie reste volatile et la sauvegarde est refusée. Une base associée à un registre refuse l’ouverture sans celui-ci ou avec une mauvaise clé.

## Contenu des fichiers

- La base active contient une boîte chiffrée et authentifiée par AES-256-GCM, incluant le texte, les destinataires, les accusés et les données de déduplication. Les souvenirs et leur historique SQLite restent en clair. Le disque doit être protégé séparément.
- Le registre SQLite séparé contient un état chiffré avec la séquence, les marqueurs d’oubli et les identifiants des messages retirés. Une transaction SQLite commune aux deux fichiers en mode journal DELETE met à jour la boîte et les marqueurs. Utiliser un seul processus et un seul écrivain, sur stockage local. Les marqueurs persistent sans limite automatique pour bloquer la reprise des anciens envois.
- L’archive contient un instantané SQLite chiffré et authentifié. Chaque chiffrement utilise un nonce aléatoire de 96 bits et un contexte distinct. Les sessions, accords, politiques, clés des robots, agenda et files vocales sont exclus. Les opérations portent sur la boîte ou l’archive entière en mémoire. Réserver ce prototype à de petits volumes.

## Témoin de fraîcheur

Chaque écriture du registre avance un témoin de 32 octets correspondant à l’empreinte SHA-256 du registre chiffré authentifié. La comparaison porte sur la version exacte, y compris si deux états authentiques ont le même numéro de séquence. Le témoin reste hors de l’archive. Sur Mac, utiliser `mac_vault(..., external=copies)` pour le conserver dans une entrée distincte du Trousseau et exiger une copie externe du registre. Le constructeur direct `Vault` utilise par défaut un fichier voisin portant le suffixe `.cmwitness`. Cette variante sert aux essais. Une personne capable de remplacer ce fichier et la base peut contourner la vérification. Pour simuler un support distinct, fournir `witness=FileWitness(chemin)` depuis `cortexmemory.witness`.

L’ouverture, les lectures et écritures de souvenirs, la messagerie, les sauvegardes et la restauration vérifient le témoin. Une empreinte absente ou divergente entraîne un refus, même si les deux fichiers SQLite ont été ramenés ensemble à une version cohérente. Le service suppose un écrivain unique, le contrôle du processus et un témoin indépendant fiable. En mode local seul, revenir simultanément à une ancienne version du Trousseau et des deux fichiers peut contourner le contrôle. En mode externe, ce retour est refusé si la réplique externe est à jour. Aucune variante ne protège contre la modification arbitraire des souvenirs en clair ou un retour simultané de toutes les références.

La [reprise après restauration intégrale du Mac](mac.md#reprise-après-restauration-intégrale-du-mac) utilise une réplique chiffrée mise à jour avant le témoin et la validation SQLite. Un disque absent ou une copie divergente bloque les accès protégés. La rotation des archives n’efface pas la réplique. Le mode externe impose donc un disque connecté en permanence.

Le témoin avance avant la validation SQLite. Si le système s’arrête entre les deux écritures, l’ancien état est refusé. Suspendre alors le service, préserver tous les fichiers et rechercher un registre authentique correspondant au témoin. Aucune réparation automatique ne peut garantir la récupération si cet état est perdu. Les coffres antérieurs sans témoin ne sont pas enrôlés automatiquement. Pour les anciennes simulations, repartir sur un coffre neuf avec des données fictives ou faire valider séparément une migration depuis une référence de confiance.

## Procédure de restauration hors ligne

1. Arrêter le service, fermer les bases et conserver les fichiers d’origine. Choisir une archive et obtenir le **registre courant et son témoin indépendant** de la même installation depuis une source de confiance. Ne jamais remplacer le registre courant par celui de l’archive.
2. Appeler `vault.restore(archive, nouvelle_base)` avec un chemin neuf. Le service vérifie l’authenticité, la cohérence de la séquence et l’intégrité SQLite. Il réapplique les oublis, retire les messages remis, révoqués ou expirés et publie le résultat après validation de la transaction. Un fichier existant reste intact.
3. En cas d’échec, laisser le service arrêté. Vérifier la clé, le témoin et la provenance du registre. Une ancienne base ne doit pas servir de raccourci pour contourner les suppressions.
4. Ouvrir uniquement la base de reprise avec le registre courant. Recharger les politiques et révocations à jour, provisionner les robots autorisés et refaire les appairages. Vérifier les résultats avant la remise en service. Les ajouts ou corrections postérieurs à l’archive peuvent manquer.

Conserver et répliquer le registre indépendamment des archives. Le témoin seul détecte un registre périmé. La copie externe permet de rétablir les marqueurs manquants. Le [guide Mac](mac.md) décrit la tâche quotidienne et sa rotation à 30 jours. La récupération et la rotation des clés, la réplication du registre et la protection contre son retour en arrière restent à organiser. Les anciennes archives chiffrées conservent leurs données jusqu’à leur destruction.

## Coupure d’une résidence

L’hôte de test appelle `service.disconnect("PL")` ou `service.disconnect("BE")`. Le site perd immédiatement ses sessions, ses accords et sa file vocale. Les requêtes protégées échouent. L’autre résidence peut continuer à déposer des messages sur le serveur central. Aucun dépôt différé ni cache privé côté robot. La reconnexion avec `service.reconnect(site)` exige une nouvelle session et un nouvel appairage. Une révocation décidée pendant la coupure reste effective. Il s’agit d’une simulation applicative, sans transport réseau ni mesure de latence.

## Profils et téléphones

Le coffre chiffre le répertoire personnel dans un bloc AES-256-GCM distinct de la messagerie. Les données associées lient le bloc à sa fonction, à la lignée du coffre et à sa révision. Le répertoire contient les profils et les empreintes des secrets aléatoires d’inscription. Le secret du téléphone reste hors du serveur. Aucun identifiant de session, code, droit de foyer ou clé de robot n’y est stocké.

Le registre de reprise chiffré et sa réplique éventuelle suivent également les personnes passées au mode inscrit, les identifiants des inscriptions et des révisions de profil, ainsi que les marqueurs de retrait. Ils ne contiennent ni le nom préféré ni le secret du téléphone. Les marqueurs persistent afin d’empêcher une ancienne archive de réactiver une inscription ou un profil remplacé. Une transaction met à jour la base et le registre avec le témoin existant. Toute divergence impose un arrêt et une vérification de la reprise.

Après restauration, seules les entrées présentes dans l’archive et encore valides selon le registre courant sont disponibles. Si une ancienne préférence a été remplacée depuis la sauvegarde, elle est écartée. La langue par défaut de la politique est utilisée faute de version valide. Une inscription plus récente que l’archive peut nécessiter un nouvel enrôlement. Révoquer les anciennes références devenues inutiles. Ne jamais exploiter simultanément la copie et la base initiale. Éviter les anciennes versions du logiciel qui ne connaissent pas ce registre.

Cette extension ne chiffre pas tous les souvenirs de la base active. Les protections système et les limites du témoin indépendant restent nécessaires. La recette concerne uniquement des données fictives.
