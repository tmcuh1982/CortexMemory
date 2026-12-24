# Procès-verbal de simulation · 0.1.0.dev0 · 24 décembre 2026

Sur Mac, la suite hors ligne a réussi 134 tests avec des données synthétiques. Le tableau associe les 18 exigences à des essais exécutables. Une réussite ne vaut que pour la partie indiquée. La mise en service reste conditionnée à la recette matérielle et réseau.

| Réf. | Tests | Contrôle effectué et limites |
|---|---|---|
| T01 | `test_t01_t12_t18` | Même nom, voix, version et site attribué. Aucun mouvement ni son réel |
| T02 | `test_t02_visibility_and_sources`, `test_private_isolation` | Création PL, lecture BE, attribution et isolement privé dans le même processus |
| T03 | `test_calendar_discretion` | Réponse fixe et zéro accès à l’agenda sur le canal robot. Compréhension des paraphrases à qualifier |
| T04 | `test_t04_t13` | Recette simulée et écriture confirmée visible uniquement en PL |
| T05 | `test_private_isolation`, `test_calendar_expiry_and_revocation` | Accord ponctuel lié au téléphone simulé, au robot et à l’action |
| T06 | `test_voice_interruption` | Interruption par fragment et changement de conversation. Arrêt physique à tester |
| T07 | `test_t07_t17`, `test_model_input_and_interruption`, `test_obsidian_scopes`, `test_proposal_and_forgery` | Faux ordre dans une note, historique et contexte filtrés. Aucun vrai modèle, résumé ou sous-agent |
| T08 | `test_sites_and_history`, `test_replay_and_forget` | Conflit de révision et trois reprises sans duplication |
| T09 | `test_partition`, `test_revoke_and_restore` | Coupure et révocation simulées. Pas de cache ni de file locale de dépôts |
| T10 | `test_private_delivery`, `test_delivery_to_belgium_and_retention` | Remise privée unique dans les deux sens et accusé. Pas de détection d’arrivée |
| T11 | `test_recovery`, `test_reject_stale_journal`, `test_matched_rollback`, `test_reject_alternate_authenticated_branch`, `test_crash_after_witness_update`, `test_full_mac_rollback`, `test_missing_or_replayed_disk`, `test_recovery_command`, `test_projection_forget_and_revoke`, `test_projection_restoration` | Reprise après suppression et refus du retour en arrière conjoint du registre, de la base et du Trousseau simulé. Reprise avec une copie externe simulée. Projections Markdown contrôlées après oubli et reprise. Résumés non intégrés |
| T12 | `test_t01_t12_t18`, `test_private_delivery` | Sessions simultanées sur un seul fil, langue et destinataire distincts |
| T13 | `test_t04_t13` | Indisponibilité du dialogue simulé, un seul appel local. Veille du Mac à tester |
| T14 | `test_t14_gateway_boundary` | Refus des routes étrangères et du robot révoqué. Filtrage réseau et accès latéraux non testés |
| T15 | `test_t15`, `test_consent`, `test_projection_lifecycle` | Mode privé, refus des écritures et invalidité de l’ancienne session après réouverture. Aucun micro réel |
| T16 | `test_t16` | Heure inexistante refusée, seconde occurrence automnale, mauvais site et doublon bloqués. Déclencheur simulé en mémoire |
| T17 | `test_t07_t17` | Téléphone absent puis disponible. Aucun fragment vocal privé |
| T18 | `test_t01_t12_t18`, `test_t14_gateway_boundary` | Publication et retour arrière réservés à l’hôte de confiance, souvenirs inchangés. Confirmation administrateur réelle à qualifier |

## Mesures

Le 95e percentile observé sur 100 créations PL et relectures BE est de 0,302 ms pour le noyau local. Les 30 recherches littérales ont retrouvé la source attendue et la requête inconnue n’a rien retourné. Ce résultat exclut le transport, le modèle et la voix. Le seuil des 30 questions en langage naturel reste à mesurer.

Exécuter `uv run python scripts/recette.py` depuis la racine pour refaire la suite et vérifier les références. Le script produit un bilan sans contenu des tests. La mesure varie avec la machine. Les fichiers JUnit temporaires sont supprimés à la fin.

## Cadre du pilote

`cortexmemory.pilot.Pilot` est une fixture de confiance en mémoire. Les versions, les rappels et les préférences simulées restent hors des routes du robot. Seul l’hôte choisit le dialogue local et publie le profil. Le téléphone validé retire un déclencheur identifié par UUID, sans texte. L’appelant fournit l’heure locale du site avec son fuseau et choisit explicitement l’occurrence automnale avec `fold`. Le pilote ne gère ni la conservation des rappels ni leur remise après redémarrage.

La commande locale `Service.set_private(device, True)` clôt la session et désactive la création et la correction de souvenirs, les nouveaux rappels simulés et les dépôts de messages sur cet appareil. Pour sortir de ce mode, l’hôte appelle la même méthode avec False puis rouvre une session. Après redémarrage, l’hôte doit rétablir les préférences avant de reconfigurer les droits. Les interruptions matérielles et les contrôles d’accès de l’OS restent à valider.
