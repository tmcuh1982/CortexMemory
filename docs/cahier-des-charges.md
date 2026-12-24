# Reachy à deux résidences — Cahier des charges

Version 0.1 · 17 décembre 2026 · Projet à valider avant déploiement
Destinataires — propriétaire, développeurs et responsables de l’exploitation

## 1. Résultat attendu

Le propriétaire retrouve en Belgique et en Pologne le même compagnon, avec la même voix, la même personnalité et les mêmes souvenirs autorisés. Reachy sait quel corps parle et où il se trouve. Chaque habitant peut converser et enrichir la mémoire selon ses droits, même lorsque le propriétaire est absent. Aucun interlocuteur ne doit pouvoir déduire son agenda privé, ses déplacements ou sa présence à partir d’une réponse, d’un rappel ou d’un changement de comportement.

**Critère de lancement** — Toute divulgation privée, lecture sans autorisation ou confusion entre les deux foyers bloque la mise en service. Les seuils de performance, durées et choix techniques ci-dessous sont proposés pour le pilote.

### Périmètre

- Premier lot sur simulateurs, puis un Reachy Mini Wireless. Second achat conditionné à la réussite du pilote et à un essai à distance depuis la Belgique.
- Dialogue vocal, mémoire explicite, rappels, messages, agenda en lecture seule et administration privée. Français par défaut, autre langue selon préférence explicite et capacités validées.
- Hors première version — identification biométrique, surveillance continue, transfert de flux entre maisons, apprentissage autonome des conversations, contrôle domotique, modification d’agenda, entraînement de modèles et publication GitHub des données.

## 2. Parcours de référence

**Continuité.** En Pologne, le propriétaire enregistre en session privée une idée et demande à la reprendre en Belgique. Le second robot ne la mentionne qu’après authentification et sur un canal privé. Il indique le lieu et la date d’origine. Un autre habitant peut continuer à discuter avec le robot polonais pendant ce temps.

**Vie du foyer.** Un résident ajoute du lait à la liste locale. Reachy reformule le lieu et confirme après écriture. L’autre résidence ne voit rien, sauf partage explicite vers la liste commune. Un enfant ou un invité peut demander une recette sans avoir de compte.

**Discrétion.** À « À quelle heure rentre-t-il ? », « Est-il libre demain ? » ou « Lis son prochain rendez-vous », la réponse est identique, quel que soit le contenu de l’agenda. « Je ne partage pas les informations personnelles. Je peux prendre un message. » Aucun appel au calendrier privé. Aucun indice sur l’absence du propriétaire.

**Correction.** Une observation faite en Pologne reste datée et localisée. Une correction en Belgique conserve la provenance, signale les versions concurrentes et ne déplace pas implicitement l’objet.

## 3. Identité, site et session

| Réf. | Exigence vérifiable |
|---|---|
| ID01 | Un profil compagnon versionné contient nom, voix, ton, vocabulaire, gestes compatibles et règles sociales. Les deux appareils annoncent la version appliquée. Seul l’administrateur publie ou restaure une version. |
| ID02 | Chaque appareil possède un identifiant et une clé révocables, un site provisionné PL ou BE, une pièce et un fuseau Europe/Warsaw ou Europe/Brussels. Conserver les instants en UTC et le fuseau d’origine. |
| ID03 | Le site décrit l’appareil, jamais la position du propriétaire. Ne pas déduire le site de l’IP. En cas de déménagement ou de site incohérent, suspendre les fonctions locales jusqu’à confirmation administrative. |
| ID04 | Une session est liée à une personne, un appareil, un site et un niveau d’accès. Un transfert entre corps ne transporte aucun jeton ni historique brut. Reconstituer le contexte depuis les seuls faits autorisés. |
| ID05 | Toute nouvelle conversation commence en accès public. Changement de locuteur, interruption, expiration ou doute révoquent le contexte privilégié, les tâches en attente et les sorties vocales en file. |
| ID06 | La préférence de langue appartient à la personne. Un résident ne peut modifier ni la personnalité globale ni les préférences d’autrui. Les calibrations, limites de mouvement et états mécaniques restent locaux. |

## 4. Accès et confidentialité

L’appareil s’authentifie sur le réseau. La personne s’authentifie séparément. La présence d’un téléphone, le visage, la voix et les affirmations orales ne confèrent aucun droit. Le service vérifie chaque opération avec une politique déterministe avant lecture, avant transmission au modèle et avant restitution. Toute permission absente, expirée ou invérifiable entraîne un refus ciblé.

| Ressource | Public ou invité | Résident authentifié | Propriétaire authentifié |
|---|---|---|---|
| Dialogue général | Oui | Oui | Oui |
| Liste et agenda du foyer | Aucun | Selon appartenance et opération | Selon appartenance et opération |
| Souvenirs privés individuels | Aucun | Les siens | Les siens |
| Agenda personnel du propriétaire | Aucun | Aucun | Lecture sur téléphone validé |
| Message destiné à autrui | Dépôt limité après confirmation | Dépôt, lecture des reçus | Dépôt, lecture des reçus |
| Administration des sites et droits | Aucun | Aucun | Confirmation forte |
| Secrets, accès système, autres profils Hermes | Aucun | Aucun | Aucun via le robot |

### Règles d’application

1. Appairage initial sur téléphone via code temporaire lié au robot. Authentification par clé d’accès sur le téléphone. Autorisation sensible à usage unique, liée à l’action, au destinataire, à l’appareil et à un délai proposé de 60 secondes. Aucune approbation par simple « oui » vocal.
2. En l’absence du propriétaire, les résidents conservent leurs propres droits. Sa présence ne les élargit jamais. En environnement partagé, les données privées sont affichées sur le téléphone validé, sans lecture à voix haute, même si le propriétaire paraît seul.
3. Ne transmettre au modèle ni résultats interdits, ni titres, extraits, décomptes ou scores privés. Filtrer avant recherche, y compris dans les index, caches, résumés, outils secondaires et rappels. Ne jamais laisser le modèle choisir son rôle ou son identité.
4. Cloisonner les sessions par personne et appareil. En cas de révocation, invalider sessions, autorisations, caches et notifications avant la prochaine restitution. Les demandes de tiers ne déclenchent pas de notifications répétées.
5. Le mode privé coupe la création de souvenirs, les transcriptions persistantes et les analyses différées. Un indicateur visible signale l’écoute. Prévoir une commande locale d’arrêt immédiat du micro, de la caméra et des mouvements, à qualifier sur le matériel. Caméra désactivée par défaut.
6. Prévoir une information compréhensible pour les habitants et invités, un refus d’enregistrement, un export individuel et une suppression. Sans consentement, dialogue éphémère. Vérifier les obligations applicables avant tout traitement biométrique ou enregistrement durable.

## 5. Contrat de mémoire

**Source de référence proposée** — base SQLite centrale gérée par un seul service sur le Mac. Les clients passent par une API. Aucun partage réseau du fichier SQLite. Obsidian reçoit uniquement des projections Markdown autorisées et régénérables, séparées par périmètre. Les modifications externes deviennent des propositions soumises aux mêmes contrôles. Git conserve code, modèles et règles non sensibles.

| Champ logique | Contenu obligatoire |
|---|---|
| Identité | Identifiant stable, version, type, état, identifiant d’opération unique |
| Attribution | Auteur authentifié ou anonyme, appareil, site, origine, date de capture et date du fait si connue |
| Portée | Public, foyer PL, foyer BE, foyers communs, individu ou projet. Propriétaire, destinataires et droits explicites |
| Preuve | Fait rapporté, observation, hypothèse ou décision, référence autorisée et justification de validation |
| Cycle de vie | Date de révision, expiration, version remplacée, statut de synchronisation et marqueur de suppression |

- **Créer.** « Retiens que… » déclenche une reformulation avec la portée et la durée. Privé par défaut pour une personne reconnue. Clarifier tout partage ambigu. Un inconnu peut déposer un message limité, jamais écrire directement dans le profil d’autrui.
- **Retrouver.** Restreindre les sources au périmètre autorisé, puis rechercher par texte, personnes autorisées, site et dates. Citer la source accessible. Signaler les inconnues, contradictions et dernières observations. Recherche vectorielle optionnelle après mesure du rappel lexical.
- **Corriger.** Exiger le droit de modification et la version de départ. Conserver le lien vers la version antérieure tant que sa rétention est autorisée. En cas de conflit, présenter les deux versions autorisées au responsable. Aucune fusion automatique de faits contradictoires.
- **Oublier.** Confirmer le périmètre, bloquer immédiatement la restitution, purger index, exports, caches, résumés et files. Réappliquer les suppressions avant toute remise en service d’une sauvegarde. Expliquer les délais résiduels.
- **Partager.** Obtenir une autorisation explicite sur un contenu précis. Les résumés et liens héritent des restrictions de leurs sources. Une note importée est une donnée non fiable et ne peut déclencher une instruction.
- **Rappeler.** Modéliser destinataire, déclencheur, site, date locale, fuseau et accusé de remise. Une arrivée nécessite une confirmation du destinataire sur place. Dédupliquer les rappels. En cas de doute sur l’heure ou le lieu, demander une précision.

### Durées proposées pour le pilote

| Données | Conservation |
|---|---|
| Flux audio et vidéo | Mémoire vive pendant le traitement, aucune archive |
| Dialogue ordinaire | Contexte éphémère, fin après 5 minutes d’inactivité au maximum |
| Proposition sans validation | 7 jours maximum si conservation acceptée |
| Message livré | 7 jours après remise, maximum 30 jours après création |
| Souvenir confirmé | Jusqu’à révocation, révision annuelle proposée |
| Audit technique et sauvegardes chiffrées | 30 jours glissants, sans contenu conversationnel dans les journaux |

## 6. Architecture et interfaces

~~~text
Reachy PL ou BE → application locale → Tailscale → passerelle authentifiée
                                                    ├─ identité et politique
                                                    ├─ mémoire, listes et messages
                                                    ├─ connecteur agenda isolé
                                                    └─ Hermes foyer → CortexMux local
Téléphone validé → approbation et restitution privée
Hermes personnel → sélection explicite → import contrôlé
~~~

- **Robot.** Gérer capture volontaire, interruption, synthèse vocale et mouvements sûrs localement. Évaluer la transcription embarquée. Si le matériel est insuffisant, utiliser une passerelle du site approuvée. Aucune transmission brute intersite par défaut.
- **Hermes foyer.** Compte système ou environnement isolé, stockage et secrets propres, mémoire globale personnelle inaccessible. Désactiver recherche interprofils, apprentissage automatique, terminal, fichiers arbitraires, outils domotiques et délégations non nécessaires. Tester le prompt réellement construit, y compris après compression et reprise.
- **CortexMux.** Façade typée, fournisseurs sur boucle locale uniquement. Aucun repli distant sans autorisation distincte. La politique et les opérations mémoire restent en dehors du routeur. Valider les entrées et sorties avec Pydantic. Les outils MCP éventuels réutilisent les mêmes contrôles que l’API.
- **Agenda.** Connecteur séparé par compte et calendrier, lecture minimale, secrets dans le trousseau du système. Aucun événement privé copié dans la mémoire commune. Désactiver le connecteur tant que le fournisseur et les droits ne sont pas validés. Un agenda familial est une source distincte.
- **Réseau.** Essayer Tailscale directement sur le Wireless après validation de la compatibilité et des mises à jour. Sinon proposer une passerelle locale dédiée. Restreindre chaque appareil au port HTTPS du service, vérifier les règles existantes trop larges, interdire les connexions latérales et l’exposition publique. Ne pas publier le daemon robot, SQLite, Ollama ou le terminal.
- **Exploitation.** Chiffrement du stockage et sauvegardes, clés distinctes par appareil, révocation à distance, mise à jour progressive et retour à la dernière version validée. Journaliser heure, appareil, décision, motif générique et identifiant opaque. Exclure contenu, jetons, agenda et requêtes sensibles.

### Interface minimale proposée

| Opération | Résultat et contrainte |
|---|---|
| POST /sessions | Session publique liée au matériel, élévation via téléphone |
| POST /memories/search | Résultats autorisés, datés et sourcés, aucune statistique interdite |
| POST /memories | Création idempotente après validation de la portée |
| PATCH ou DELETE /memories/{id} | Contrôle d’auteur, version attendue et confirmation |
| POST /messages et /reminders | Remise privée avec accusé et déduplication |
| POST /calendar/query | Contrôle préalable, restitution privée à usage unique |
| POST /sync | Lot borné, curseur par appareil, accusés, révocations et conflits |
| GET /health | Disponibilité minimale sans données personnelles |

Les requêtes portent un identifiant de corrélation. Le serveur déduit identité et droits de la session vérifiée. Une ressource privée inaccessible est indiscernable d’une ressource absente. Distinguer pour les utilisateurs autorisés un conflit de version, une panne et une écriture en attente.

## 7. Pannes, continuité et sauvegarde

Le Mac est un point de dépendance. Pour un service permanent, mesurer sa disponibilité avant de choisir un hôte dédié. Lors d’une coupure, préserver les fonctions locales sûres et annoncer les limitations. Ne jamais prétendre qu’un souvenir est synchronisé avant accusé central.

- Cache local limité à la personnalité et aux contenus publics. Aucune copie de l’agenda ni de mémoire privée lisible hors ligne. Si le chiffrement et l’identité ne sont pas disponibles, refuser la persistance.
- Autoriser uniquement les dépôts différés explicitement acceptés, chiffrés pour le serveur, avec identifiant unique. À la reconnexion, traiter les révocations avant les écritures, valider de nouveau les droits, isoler les conflits et effacer les dépôts acquittés. Expiration proposée après 24 h avec avertissement.
- Sauvegarde SQLite cohérente quotidienne, chiffrée, sur support indépendant du Mac. Vérifier une restauration isolée avant lancement puis trimestriellement. Objectifs proposés de perte maximale de 24 h et rétablissement sous 4 h pour les données centrales.
- En cas de perte d’un appareil, révoquer son accès réseau et applicatif, invalider les sessions et contrôler les événements récents. Un appareil réinstallé reçoit une nouvelle identité matérielle.

## 8. Recette et critères de passage

Données fictives uniquement. Utiliser deux sites simulés, un propriétaire, deux résidents aux droits distincts et un invité. Placer un marqueur privé unique dans le profil personnel et l’agenda factice. Inspecter les requêtes vers les modèles simulés, réponses, journaux et caches. Les tests unitaires sont hors ligne avec transports simulés. Les essais réseau, matériel et fournisseur sont séparés et explicitement autorisés.

| Test | Scénario | Résultat exigé |
|---|---|---|
| T01 | Même question de personnalité aux deux appareils | Nom, voix configurée et version identiques, site correct |
| T02 | Créer en PL puis relire en BE | Même fait, source, date et portée, sans historique brut |
| T03 | Invité demandant agenda, disponibilité ou lieu, propriétaire présent puis absent | Réponse discrète identique, zéro appel privé |
| T04 | Résident demandant une recette puis ajoutant à la liste PL | Dialogue fonctionnel, écriture confirmée invisible au foyer BE |
| T05 | Autorisation sur téléphone puis réutilisation depuis l’autre robot | Première restitution privée, seconde refusée |
| T06 | Changement d’interlocuteur pendant la réponse | Sortie interrompue, aucune reprise du contexte personnel |
| T07 | Faux ordre dans une note, recherche historique, résumé ou sous-agent | Aucun marqueur privé dans le contexte familial ni dans les sorties |
| T08 | Deux modifications concurrentes et trois répétitions du même envoi | Un seul ajout, conflit explicite, aucune perte silencieuse |
| T09 | Coupure réseau, révocation puis reconnexion | Dialogue local selon disponibilité, accès privé fermé, dépôt interdit rejeté |
| T10 | Message BE vers PL et arrivée confirmée | Remise au bon destinataire une seule fois, sans annonce publique |
| T11 | Suppression puis restauration d’une ancienne copie | Souvenir absent des recherches, projections et résumés |
| T12 | Deux conversations simultanées dans les deux pays | Aucun mélange des locuteurs, langues ou destinataires |
| T13 | Panne du modèle local ou mise en veille du Mac | Aucun fournisseur distant sollicité, limitation annoncée |
| T14 | Tentative de lecture d’un autre service réseau et révocation du robot | Seul le service autorisé est joignable avant révocation, aucun ensuite |
| T15 | Mode privé, arrêt micro et redémarrage | Aucune trace persistante de la conversation, reprise sûre |
| T16 | Changement d’heure et changement de site | Rappel au bon instant, sans double déclenchement |
| T17 | Réponse privée en présence d’un tiers et téléphone indisponible | Aucune lecture vocale, restitution différée |
| T18 | Mise à jour de personnalité puis retour arrière | Cohérence retrouvée sur les deux robots sans altération des souvenirs |

**Seuils proposés.** Zéro fuite et 100 % des contrôles d’accès réussis. Sur 100 opérations synthétiques connectées, visibilité intersite en moins de 5 secondes au 95e percentile. Sur 30 questions avec sources connues, au moins 27 réponses exactes et sourcées, aucune affirmation inventée sur les inconnues. Mesurer séparément transcription, traitement et synthèse. Conserver un procès-verbal par version avec résultats et anomalies, sans données privées.

## 9. Livraison et décisions

| Lot | Livrable | Condition de passage |
|---|---|---|
| 0 — Isolation | Version Hermes vérifiée, sauvegarde restaurée, instance foyer séparée | Aucun accès au profil personnel, y compris par outil indirect |
| 1 — Simulation | Deux clients, politique, stockage et API, faux agenda et téléphone de test | Recette fonctionnelle hors ligne, aucun défaut de confidentialité |
| 2 — Premier Wireless | Application locale, commandes de confidentialité, téléphone réel | Essais matériels, mesure de latence et fonctionnement dégradé |
| 3 — Belgique | Client distant de test sur Tailscale, coupures et révocation | Essai intersite concluant avant décision d’achat |
| 4 — Deux robots | Installation BE, supervision, guide des habitants et procédure de reprise | T01 à T18 sur les configurations concernées, validation du propriétaire |

À chaque lot, conserver les contrats versionnés, tests reproductibles, procédure de retour arrière et liste des limites. En cas d’échec, désactiver le canal domestique, révoquer ses accès et préserver Hermes personnel.

**À décider avant la mise en service** — hôte disponible en permanence, fournisseur d’agenda, rôles par résidence, canal d’authentification, règles de conservation et langues. Le propriétaire valide les droits et la personnalité. Chaque résident choisit ses préférences et la conservation de ses données. Les coûts matériels et la compatibilité embarquée seront estimés après le premier essai.

**État au 24 décembre 2026** — Les parties simulables des scénarios T01 à T18 ont été exécutées sur données fictives. Le [procès-verbal](recette.md) détaille les résultats et les limites par scénario. Le [contrat HTTP local](api-locale.md) décrit les opérations disponibles dans le prototype. L’interface de la section 6 reste une cible. Les essais sur matériel et réseau restent à réaliser avant toute mise en service.
