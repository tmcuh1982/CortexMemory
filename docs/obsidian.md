# Obsidian · projections locales

SQLite reste la source de référence. L’hôte de confiance crée une vue Markdown temporaire pour une session et un seul périmètre. Aucun serveur Obsidian, module communautaire, compte en ligne ou accès réseau n’est nécessaire. Les robots ne reçoivent ni chemin de coffre ni accès au système de fichiers.

## Téléphone web local

Après installation dans `.venv`, double-cliquer dans Finder sur `scripts/Belgium.command`, `scripts/Poland.command` ou `scripts/Shared.command` (vue partagée depuis la Belgique). Le lanceur garde une fenêtre Terminal ouverte sans demander de saisie. Variante en ligne de commande avec `uv run python scripts/obsidian_demo.py --web --site PL --scope shared`. Chaque lancement crée un nouveau coffre synthétique et une base temporaire indépendante. Les trois lanceurs ne constituent pas une synchronisation entre bases.

1. Dans la page ouverte automatiquement sur le Mac, copier le chemin du coffre, puis ouvrir ce dossier dans Obsidian. Désactiver synchronisation, récupération de notes et extensions tierces pour la démonstration.
2. Depuis Index, modifier une note en mode source comme indiqué ci-dessous. Enregistrer et revenir à la page. Choisir **Vérifier les modifications**.
3. Vérifier le périmètre, le pays d’origine, la version et les deux textes. **Valider** enregistre la correction. **Refuser** remplace le brouillon par la version de référence. Une seule fiche est présentée à la fois. Répéter la vérification pour la suivante. En cas de réponse interrompue, vérifier la note avant de réessayer.
4. **Fermer la session** arrête le serveur et retire les notes gérées. Fermer seulement l’onglet ou le recharger perd l’accès sans arrêter immédiatement le processus. La session expire au plus tard après cinq minutes en fonctionnement normal.

Le serveur HTTP écoute sur un port aléatoire de `127.0.0.1` uniquement. Il est distinct de l’API robot. Aucun accès depuis un téléphone physique, un réseau local ou Internet. Ne pas publier ce port. L’URL initiale contient dans son fragment une clé à usage unique valable au plus 60 secondes. La page retire ce fragment et échange la clé contre un jeton conservé en mémoire. Ne pas communiquer l’URL. Les actions exigent une origine et un hôte exacts, une session appairée et un jeton. Le navigateur ne fournit ni UUID, ni texte de remplacement, ni droits. Le serveur relit le fichier et vérifie l’empreinte et la version. Les réponses interdisent la mise en cache et le Markdown est affiché comme texte.

Le navigateur efface les textes quand l’onglet devient masqué et interroge le serveur toutes les deux secondes pendant la revue. Une révocation est contrôlée côté serveur à chaque opération. Le délai d’effacement visuel dépend de l’ordonnancement du navigateur. Les extensions, captures, historiques système et logiciels du même compte restent hors contrôle. Utiliser uniquement des données fictives dans un navigateur local de confiance. Aucun mécanisme de production de preuve d’identité sur téléphone réel n’est fourni.

## Essayer avec des données fictives

Depuis la racine du projet, lancer une seule des commandes suivantes.

~~~sh
uv run python scripts/obsidian_demo.py --site PL --scope home
uv run python scripts/obsidian_demo.py --site BE --scope home
uv run python scripts/obsidian_demo.py --site BE --scope shared
~~~

1. Ouvrir comme coffre dans Obsidian le dossier temporaire affiché dans le terminal. Ouvrir uniquement le dossier CortexMemory de la session choisie. Garder la synchronisation, les extensions tierces et les sauvegardes de notes désactivées pour cet essai.
2. Dans `Index.md`, suivre un lien vers un souvenir. En mode source, changer seulement le texte sous `## Memory` en préservant les quatre espaces au début de chaque ligne. Enregistrer.
3. Revenir au terminal et appuyer sur Entrée pour examiner la proposition. Le téléphone simulé affiche le périmètre, le pays d’origine, la version et les textes avant et après. Saisir `OUI` pour enregistrer la modification ou `NON` pour restaurer la note depuis SQLite. Entrée reporte la décision sans changer la base. Le terminal joue le rôle du téléphone et doit rester privé. La base de démonstration est temporaire.
4. Fermer le coffre puis saisir `q`. Les fichiers gérés sont effacés à la fermeture ou à l’expiration de la session, au plus tard cinq minutes après son ouverture si le processus fonctionne normalement. Les répertoires et les fichiers créés par l’utilisateur ou par Obsidian restent en place.

## Structure commune aux trois vues

~~~text
CortexMemory/
├── Index.md
├── Companion/
│   ├── Personality.md
│   └── Preferences.md
├── Households/
│   ├── Belgium/
│   └── Poland/
├── Shared/
├── People/
├── Projects/
├── Decisions/
├── Reminders/
├── Messages/
├── Journal/
├── Archive/
└── Templates/
    └── Memory.md
~~~

Les deux dossiers de foyer existent systématiquement. Dans une vue locale, seul le dossier du site provisionné reçoit des souvenirs. Une vue commune contient les faits partagés des deux sites dans Shared. Les décisions du périmètre choisi vont dans Decisions. Les fichiers `Memory-<UUID>.md` gardent leur identifiant à travers les corrections. Le lien `[[Index]]` permet le retour à l’index.

Chaque coffre neuf reçoit un fichier local `.obsidian/app.json` qui ouvre les notes en lecture, masque le titre automatique et les propriétés dans la page. Les titres Markdown et les libellés de liens indiquent le type, le pays et la date UTC du souvenir ou de sa dernière correction. Deux faits de même type et du même site enregistrés dans la même seconde peuvent avoir le même libellé. Les liens restent distincts grâce aux UUID, visibles dans les noms de fichiers, les onglets et le mode source. Le titre fait partie de la zone protégée. Les propriétés restent consultables en mode source. Leur masquage est purement visuel. Les préférences du coffre ne contiennent aucun souvenir et restent sur disque après expiration.

Le profil public du simulateur peut être fourni à l’ouverture pour alimenter Personality.md. Preferences.md est un emplacement réservé. People, Projects, Reminders, Messages, Journal et Archive restent vides. Aucun profil individuel, souvenir privé, message, rappel, agenda, secret ou historique brut n’est exporté.

Les propriétés `id`, `type`, `scope`, `site`, `author`, `created_at`, `updated_at`, `edited_at`, `language`, `status` et `version` utilisent les noms anglais. Le site d’origine et celui de correction sont distincts. Le contenu garde sa langue. La valeur `und` indique que la langue du fait est inconnue. La préférence de l’utilisateur ne permet pas de déduire cette langue.

## Intégration dans l’hôte

Les droits `Policy.obsidian_homes` et `Policy.obsidian_shared` sont des ensembles de sites vides par défaut. Pour tester une vue PL locale, ajouter `obsidian_homes={"PL"}` à la politique du résident. Pour ouvrir la vue commune depuis BE, ajouter `obsidian_shared={"BE"}`. Chaque opération requiert aussi une session authentifiée, l’appartenance au foyer, le droit de lecture correspondant et le consentement à l’enregistrement. Le mode privé interdit l’export.

~~~python
from cortexmemory.obsidian import Projection

with Projection(service, session, parent / "CortexMemory", scope="home") as view:
    view.sync()
    review = phone.review_correction(view, memory_id)
    if review is not None:
        decision = confirm_with_author(review)
        if decision is True:
            phone.approve_correction(view, review, confirmed=True)
            view.sync()
        elif decision is False:
            phone.reject_correction(view, review)
~~~

Le téléphone simulé doit avoir appairé l’appareil de la session. Cette API locale remplace `Projection.approve`. Une seule demande est active par vue pendant au plus 60 secondes, sans dépasser la durée de la session. La vue ne garde qu’une empreinte et l’identifiant du souvenir. Une nouvelle consultation remplace la précédente. Le rejet et la validation consomment la demande et relisent la note. Si elle a changé, recommencer la consultation. Une révision concurrente retire la note et invalide la demande. Aucune fusion automatique. Les versions déjà affichées sur le téléphone ou dans le terminal ne peuvent pas être effacées à distance.

La révocation de l’appareil retire toutes les vues ouvertes par celui-ci, y compris Shared. La révocation de la personne ferme ses vues sur les deux appareils. Les modifications non validées disparaissent avec les fichiers gérés. Le simulateur fonctionne dans un seul processus avec des opérations sérialisées. Il ne fournit ni authentification matérielle du téléphone ni notification distante.

Cet extrait suppose que l’hôte fournit le service, la session, un UUID autorisé, une confirmation à partir du texte affiché et un répertoire parent privé appartenant à l’utilisateur (0700). Utiliser un chemin absolu résolu, hors du dépôt et des dossiers synchronisés. Choisir une racine neuve par ouverture. Les fichiers sont créés en mode 0600. Les vues actives du même service ne peuvent pas être imbriquées. Un même compte système peut lire plusieurs dossiers lui appartenant. Isoler les comptes des lecteurs sur un poste partagé.

La sélection SQL utilise le périmètre autorisé avant la lecture des textes. Les liens sont générés par l’hôte à partir des identifiants. Le texte et la source sont rendus sous forme de blocs littéraux. Le lecteur de propositions n’interprète ni YAML, ni instructions, ni liens. Un fichier inconnu ne crée aucun souvenir. Les modifications d’identité, de version, de source ou de portée sont refusées. Une proposition exige les droits de correction et la qualité d’auteur. À la confirmation, l’hôte relit le fichier, revalide les droits et contrôle la version SQLite. La nouvelle source est Obsidian. Les versions antérieures gardent leur provenance.

## Synchronisation et limites

- `sync()` ajoute les nouvelles notes, régénère les notes manquantes et l’index, et préserve le texte modifié d’une version inchangée. Il n’y a pas de surveillance permanente du disque. Une suppression de fichier n’efface rien dans SQLite.
- Une correction ou un oubli par le même Store retire la note et l’index des vues concernées. Relancer `sync()` pour reconstruire les liens. Une correction concurrente invalide la proposition locale. Après une restauration, ouvrir une nouvelle vue depuis la base filtrée.
- La révocation, le changement de session, une coupure simulée, le mode privé et la fermeture du Store entraînent une purge des fichiers gérés. Un minuteur déclenche également cette purge à l’expiration. Utiliser un seul Store et un seul service pour toutes les vues actives.
- Le Markdown est en clair. Un arrêt brutal, la veille, une erreur de disque ou une copie externe peuvent laisser des traces. Les fichiers déplacés, les caches d’Obsidian, ses onglets, ses copies de récupération et les sauvegardes du système échappent au contrôle du service. Après un incident, isoler les anciens dossiers avant toute nouvelle ouverture. La recette reste limitée à des données synthétiques.
