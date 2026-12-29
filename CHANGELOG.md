# Historique

## 0.1.0.dev0

- Chiffrement AES-256-GCM des souvenirs, historiques et index dans la base active. Migration hors ligne vers un fichier distinct, reprise des archives antérieures avec filtrage des oublis et contrôle de la révision par le registre Vault. Sans Vault, les fichiers de simulation ne sont réutilisables que dans le même processus au même chemin.

- Qualification iPhone des expirations par inactivité et durée totale. Refus de la reprise, purge et nouvelle signature WebAuthn après chaque expiration. Mode temporaire réservé aux corrections fictives.

- Option de qualification Safari `--test-reload` pour rejouer automatiquement deux rechargements sans déclencher de décision.

- Délais de session et d’inactivité configurables pour les corrections iPhone. Reprise dans le même onglet avec rotation du jeton et des défis de décision, contrôle des droits et conservation des échéances.

- Session iPhone pour les lectures Obsidian avec cookie opaque et jeton de page distinct. Nouvelle signature WebAuthn pour chaque décision. Déconnexion, expiration et contrôle de l’inscription à chaque requête de session.

- Corrections Obsidian avec la clé WebAuthn permanente. Six propositions fictives, signatures distinctes pour lire, valider ou refuser, comparaison SQLite et Markdown, vérification de la séparation et purge des projections. Le parcours ne révoque pas la clé.

- Inscription WebAuthn durable sur Mac pour un profil fictif. Reprise avec le même pair privé, séparation PL et BE, étape sans robot en Allemagne et révocation suivie d’une tentative signée. Tests hors ligne avec signatures synthétiques et restauration du compteur.

- Téléphone simulé web local pour les corrections Obsidian. Lanceurs Finder Belgium, Poland et Shared, accès initial à usage unique, comparaison des textes, validation ou refus, retrait à la révocation. Tests directs WSGI sans réseau. Limité aux démonstrations sur le Mac.

- Corrections Obsidian — remplacement de `Projection.approve` par la revue avant/après, la confirmation et le rejet sur téléphone simulé appairé. Demande à usage unique limitée à 60 secondes. Recette de révocation avec Belgium, Poland et Shared ouverts simultanément.

- Obsidian — titre unique, liens lisibles et propriétés masquées en lecture dans les nouveaux coffres. Les identifiants stables restent dans les chemins et les métadonnées. Une modification du titre est refusée lors de la relecture.

Premier noyau SQLite et Pydantic. Portées privée, locale et commune, historique, contrôle de version, création idempotente et oubli. Tests synthétiques PL et BE.

## En développement

- Persistance chiffrée facultative des profils et inscriptions simulées avec Vault. Reprise avec vérification de possession, nouvelle session par robot, révocation par identifiant et filtrage des anciennes archives. Les politiques et les codes restent volatils. Recette PL → Allemagne → BE → PL avec redémarrages.

- Profil personnel versionné par personne et langue commune aux robots. Accès personnel ponctuel sur téléphone simulé sans session robot, révocation ciblée du téléphone et simulation PL → Allemagne → BE → PL. Le mode sans coffre conserve les préférences en mémoire.

- Répétition hors ligne du premier Wireless PL. Contrôles de session publique, mode privé, interruption, révocation pendant une coupure et reprise sur base temporaire. Mesure des recherches locales uniquement. Qualification matérielle en attente.

- Parcours iPhone étendu sur Poland et Shared avec vérification des versions, révocation en cours de consultation, contrôle des deux décisions tardives et accusé de masquage de la page. Refus Poland, validation Shared et révocation Shared confirmés sur iPhone physique. Lanceur Finder `iPhone.command`.

- 26 décembre 2026 — qualification iPhone isolée sur Tailscale et TLS 1.3. Inscription WebAuthn, lecture et validation physique d’une correction belge fictive, révocation finale et purge vérifiées. Refus testé avec authentificateur virtuel. Option `phone` indépendante du noyau.

- Documentation du démarrage depuis GitHub et mise à jour du procès-verbal de simulation du 24 décembre 2026.

- Liaison de session pour CortexIdentity 0.9.0. Ajout de `session_binding` et
  de la limite facultative `expires_at` sans changement des appels existants.

- CP-010. Lecture locale et commune configurables indépendamment du dépôt. Les configurations existantes conservent leurs autorisations.

- CP-009. Le filtre facultatif `scope` restreint la recherche SQLite avant lecture du texte et limitation des résultats. Sans filtre, les portées accessibles restent réunies. Le filtre ne confère aucun droit.

- Service de simulation local avec clés par appareil, suspension sur incohérence de site, sessions publiques puis élevées, expiration et révocation. Lecture privée ponctuelle sur téléphone simulé.
- Changement incompatible pour les écritures. Les anciens droits de lecture seuls ne permettent plus de créer, corriger ou oublier en foyer ou en commun. Déclarer explicitement `writable_homes` et/ou `common_write` après validation des droits.
- Lecture de la révision courante sans charger l’historique. Refus des identifiants de lecture non UUID.
- API HTTP locale WSGI facultative sur boucle locale avec clé par appareil, session, réponses sans cache et identifiant de corrélation. Recherche, lecture courante, historique, création, correction et oubli.
- Téléphone simulé séparé du canal robot. Appairage temporaire, création privée et lecture unique. Tests hors ligne des refus intersites, de la révocation pendant une lecture et des changements de conversation.
- Agenda personnel factice en lecture seule sur le téléphone du titulaire avec accord ponctuel. Réponse discrète constante du robot sans consultation de la source.
- Messages intersites en mémoire vive, boîte sur accord explicite, dépôt invité limité, déduplication, remise unique et accusé privé. Nettoyage à l’accès après sept jours suivant la remise ou trente jours depuis le dépôt.
- File vocale simulée par session, relecture des droits et de la version à chaque fragment. Tests hors ligne de révocation, interruption, expiration, correction et oubli.
- Ajout de cryptography et de Vault pour la persistance chiffrée facultative de la messagerie, les instantanés SQLite chiffrés et la restauration avec registre distinct des suppressions et remises. Nouvelle table vault_state. Les souvenirs de la base active restent en clair.
- Coupures PL et BE simulées indépendamment. Invalidation des sessions du site coupé, refus des écritures hors ligne, nouvel appairage après retour et maintien des révocations.
- Intégration facultative au Trousseau macOS pour la clé du coffre. Création explicite sans remplacement et lecture sans repli. Tests CoreFoundation avec accès au Trousseau interceptés.
- Commandes init, plan et run pour un LaunchAgent quotidien. Source en lecture seule, volume distinct, validation des archives et rotation à 30 jours. Aucun agent chargé à l’installation.
- Recette hors ligne T01 à T18, matrice des limites et bilan reproductible. Ajout du profil versionné, des préférences de langue, du dialogue local simulé, des déclencheurs horaires privés et du mode sans enregistrement par appareil.
- Phase 3. Les droits domestiques de correction et de suppression sont désormais explicites. Migrer les autorisations existantes. Ajout du contrôle de partage local vers commun sans publication.
- Protection du registre contre le retour conjoint de la base et du registre à un ancien état. Empreinte indépendante dans le Trousseau macOS ou témoin fichier de simulation. Refus des anciens coffres sans témoin, des états divergents et des reprises interrompues après avancement du témoin.
- Qualification Mac avec données synthétiques, roue isolée, LaunchAgent ponctuel et Trousseau temporaire. Rapport des contrôles et restrictions dans docs/qualification-mac.md. T11 inclut le rejeu de deux états authentiques de même séquence.
- Droits de messagerie et rappels par opération et site, à accorder explicitement. Les consentements seuls ne suffisent plus. Révocation des rappels en attente.
- La maintenance Mac exige un support physique externe identifié par macOS. Les nouvelles installations utilisent des entrées du Trousseau liées au volume et une réplique chiffrée du registre actualisée avant chaque validation. Aucun repli sur le disque interne.
- Nouvelle commande recover pour une reprise hors ligne dans un dossier vide. T11 simule le retour conjoint de la base, du registre et du Trousseau, la perte du support, une réplique périmée et la reconstruction des suppressions. La perte simultanée des deux références reste hors garantie.
- Obsidian. Vues Markdown temporaires distinctes par foyer ou commune, structure anglaise, métadonnées et liens stables. Les droits obsidian_homes et obsidian_shared sont désactivés par défaut. Aucun export de contenu privé.
- Propositions de correction contrôlées par l’auteur, la version et les permissions. Invalidation sur correction, oubli, expiration et révocation. Démonstration synthétique et tests hors ligne T07, T11 et T15. Les caches externes restent hors contrôle.
