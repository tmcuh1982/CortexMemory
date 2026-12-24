# Contrat local v0.1 · simulation

`cortexmemory.api.LocalAPI(service)` expose une application WSGI synchrone. Les tests injectent les requêtes en mémoire. Pour un essai local séparé, l’hôte de confiance peut appeler `local_server(service)` dans un bloc `with`, consulter `server.server_port` et traiter une requête à la fois avec `server.handle_request()`. La fonction réserve un port libre sur `127.0.0.1`. Exécuter SQLite, le serveur et les actions du téléphone sur le même fil. Le programme hôte doit orchestrer le téléphone entre les requêtes.

## Appairage

1. L’administrateur configure les politiques et provisionne chaque appareil avec `Service.provision`. Conserver chaque clé séparément en mémoire. Le processus de confiance construit `SimulatedPhone(service, "demo")` depuis `cortexmemory.service` pour simuler une personne déjà vérifiée.
2. Le robot envoie `POST /sessions` avec `{"site":"PL"}`, `X-Device` et `Authorization: Bearer <clé appareil>`. Une incohérence de site suspend l’appareil. La réponse contient `session` publique et `pairing` à montrer au téléphone. Ce code ne donne aucun droit de lecture.
3. Le téléphone appelle `phone.pair(device, code)` localement. Un seul accord est accepté. Le robot appelle `POST /sessions/exchange` avec `{}` et le jeton public dans `X-Session`. Les deux étapes doivent finir en 60 secondes. Remplacer le jeton par la nouvelle valeur de `session`. La limite totale reste cinq minutes depuis le début de la conversation.
4. Pour une note privée, utiliser `phone.create(device, fact, operation, confirmed=True)`. Pour relire depuis un autre site, refaire l’appairage sur le second appareil, puis appeler `code = phone.approve_read(device, memory_id)` et `phone.read(device, code, memory_id)`. Utiliser des UUID Python. Seul le téléphone reçoit le contenu. Aucun transfert de clé, de session ou d’historique entre robots.
5. À la moindre interruption, envoyer `DELETE /sessions` avec `{}` et vider les sorties locales. Une nouvelle conversation remplace aussi la précédente. Le serveur invalide les accords en attente lors d’une révocation. Un client doit abandonner tout résultat différé si la session ou la version a changé, si le service est indisponible ou si la lecture échoue.

## Routes du robot

Conserver les deux en-têtes d’appareil et ajouter `X-Session` après le démarrage. Seul `GET /health` est public et répond `{"status":"ok"}`. Envoyer les corps en JSON avec longueur explicite, maximum 65 536 octets. Les paramètres d’URL sont refusés.

| Requête | Corps et résultat |
|---|---|
| POST /memories/search | `{}` ou champs `query`, `scope`, `origin`, `limit` de 1 à 100. Liste filtrée sans total global |
| POST /memories | `fact` avec `text` et `source`, `operation` UUID, `scope` home ou shared, `confirmed` vrai. Réutiliser l’UUID pour une reprise. La portée privée par défaut échoue sur ce canal |
| GET /memories/{id} | Version courante autorisée pour le contrôle avant restitution |
| GET /memories/{id}/history | Révisions autorisées, plus récente en premier |
| PATCH /memories/{id} | `expected` entier positif, `confirmed` vrai et nouveau `fact` |
| DELETE /memories/{id} | `expected` et `confirmed` vrai. Oubli dans la base active |

Chaque réponse contient un identifiant opaque `X-Request-ID` et `Cache-Control: no-store`. Succès 200, entrée invalide 400, absence ou accès refusé 404, conflit 409, erreur SQLite 503. Le serveur de démonstration désactive le journal d’accès HTTP. Ne jamais transmettre les en-têtes, codes ou erreurs internes à un modèle.

## Agenda fictif, messages et voix

Ces routes utilisent POST avec les mêmes en-têtes de session. Les actions du téléphone restent dans le processus de confiance.

| Route | Corps et résultat |
|---|---|
| /calendar/query | `{}` renvoie une réponse discrète fixe à tout robot en session, même avec le propriétaire connecté. Aucun appel à l’agenda |
| /messages | `{"operation":"<UUID>","recipient":"resident","destination":"PL","text":"Bonjour","confirmed":true}` renvoie un identifiant de dépôt. Aucun état de présence ou de remise |
| /voice/queue | `{"id":"<UUID>"}` ajoute une référence de souvenir visible, au maximum huit par session |
| /voice/next | `{}` restitue sous `fragment` au plus 40 caractères ou null si la file est vide |

### Agenda personnel

Injecter `Service(db, calendar=FakeCalendar("owner", events))` avec un tuple de `Event(starts=instant, title="Exemple")` de `cortexmemory.simulation`. Les instants doivent porter un fuseau. Sans agenda configuré, la lecture est refusée. Seul le téléphone appairé du titulaire désigné appelle `code = phone.approve_calendar(device)` puis `phone.next_event(device, code)`. Le code est distinct de celui d’un souvenir, valable une fois sur cet appareil pendant au plus 60 secondes. La lecture retourne le prochain événement ou None. Aucune copie dans SQLite. Le compteur `calls` permet de vérifier les refus sans accès à la source.

### Messages

Activer explicitement `inbox=True` pour le destinataire et déclarer ses foyers. Accorder message_receive pour chaque site de réception, message_receipt pour ses accusés et guest_deposit pour accepter les invités. Un expéditeur identifié doit avoir message_send au départ. Le lieu de remise désigne le robot. Il ne prouve aucune présence. L’expéditeur authentifié doit consentir à l’enregistrement et appartenir au foyer de départ. Limite de 500 caractères. Pour une session publique, la confirmation vaut consentement au seul dépôt anonyme, limité à 160 caractères et un dépôt par appareil toutes les cinq minutes. Les refus peuvent révéler qu’une destination est indisponible. Réserver les identifiants de test au simulateur.

Le téléphone du destinataire appelle `phone.receive(device)` pour retirer le plus ancien message de ce site. Une remise produit un objet Delivery et supprime aussitôt le texte de la boîte. Seul ce destinataire sur ce site peut consulter l’accusé avec `phone.acknowledged(device, delivery.id)`. Le robot et l’expéditeur ne reçoivent aucune notification de lecture.

La boîte reste en mémoire vive par défaut. Avec [Vault](reprise.md), elle persiste sous forme chiffrée. Une reprise avec le même appareil, expéditeur et UUID retrouve le dépôt. Une empreinte à clé secrète détecte les changements de contenu même après remise. Le nettoyage se fait au prochain accès à la boîte, sept jours après remise ou trente jours après création au plus tard. La révocation de la personne supprime ses envois et réceptions. Sans Vault, la déduplication disparaît après purge ou redémarrage. Avec Vault, les marqueurs des messages retirés empêchent leur réémission. La remise est simulée en un appel local sans garantie de récupération en cas de panne pendant l’appel.

### Voix simulée

La file contient uniquement des références, versions et positions. Chaque fragment exige une nouvelle lecture autorisée. Une correction, un oubli ou une erreur de lecture invalide la suite de la file au prochain contrôle. La fin de session et la révocation invalident également les fragments en attente. Consommer un fragment à la fois, sans préchargement. Interrompre localement le son déjà transmis lors du changement de locuteur et terminer la session. Les fragments sont du texte brut, jamais des instructions. Les souvenirs privés, messages et événements ne sont pas des sources vocales.

## Limites et retour arrière

HTTP en clair, secrets temporaires, aucune clé d’accès réelle ni vérification matérielle. Le booléen de confirmation suppose une application de confiance. Il ne prouve aucune approbation forte. Aucun connecteur réel d’agenda, modèle, micro, synthétiseur vocal ou cache hors ligne. Les tests contrôlent la frontière des données et la relecture, sans démontrer l’arrêt physique d’une sortie. Ne pas exposer ce serveur de développement à distance ou via un proxy. N’utiliser que des données fictives.

Pour revenir au noyau en mémoire, fermer le serveur et abandonner le service et les téléphones simulés. Les sessions deviennent inutilisables dans la nouvelle instance. Les souvenirs confirmés persistent. Conserver le registre et la clé pour toute base utilisant Vault.
