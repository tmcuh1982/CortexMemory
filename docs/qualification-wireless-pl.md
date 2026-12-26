# Premier Reachy Mini Wireless en Pologne · Lot 2

**État du 26 décembre 2026 — développement hors ligne.** Le robot n’est pas encore disponible. Aucune identité matérielle provisionnée, aucune commande envoyée au robot. La mise en service PL reste fermée.

## Rejouer la partie CortexMemory

Depuis la racine du dépôt installé, lancer `uv run --offline --locked python scripts/qualify_wireless_pl.py`. Le script utilise uniquement le noyau, un appareil et un téléphone fictifs, des clés éphémères et une base SQLite temporaire. Il n’ouvre aucun port, ne contacte aucun réseau et n’utilise ni SDK robot ni autre dépôt.

Un code de sortie 0 signifie que les contrôles logiciels ont réussi. Un refus attendu qui ne se produit pas, une réponse incorrecte ou une erreur font échouer le scénario. Le rapport JSON ne contient ni texte de souvenir ni identifiant de session. Le champ `physical_qualified` reste toujours faux. Les mesures matérielles absentes sont `null`.

| Contrôle | Résultat observé |
| --- | --- |
| ID02–05 | Site PL déclaré, fuseau Europe/Warsaw, session publique sans recherche, appairage fictif, suspension en cas de site BE inattendu |
| T05, T17 | Lecture privée sur le seul téléphone simulé, refus du rejeu et de la mise en file vocale |
| T06, T15 | Passage en mode privé après le premier fragment, arrêt de la file logicielle, ancienne autorisation refusée, écriture bloquée |
| T09, T14 | Coupure logique, voix et écriture bloquées, retrait de l’appareil hors ligne, anciens accès refusés après reconnexion |
| T15 | Réouverture de la base avec un nouveau service, anciennes clés et sessions invalides, nouveau provisionnement et appairage nécessaires, file vide |

Mesure d’une exécution sur le Mac : 0,020 ms au 95e percentile de 100 recherches locales identiques, avec un fait de foyer et un fait privé filtré. La mesure porte uniquement sur `Service.search`. Elle exclut le traitement audio, le modèle, le réseau et le matériel. Elle ne permet pas de conclure sur la visibilité intersite. La réouverture SQLite ne simule ni un arrêt électrique ni une restauration du consentement par le système d’exploitation.

## À constater sur place avant acceptation

Le relevé devra être daté et versionné, sans secret, sans contenu personnel et sans enregistrement audio ou vidéo. Conserver un état « non vérifié » pour toute observation absente. La commande hors ligne ne peut pas valider ces étapes.

1. **Identification passive.** Confirmer physiquement la machine et le site PL, documenter les versions du système, du micrologiciel et du client. Vérifier la clé révocable et le canal authentifié indépendamment du nom réseau. Ne déduire le site ni de l’IP ni du nom local. Garder le daemon du robot sur place.
2. **Confidentialité.** Avant tout essai actif, disposer sur place d’un opérateur et d’un arrêt indépendant. Vérifier caméra désactivée par défaut, indicateur d’écoute, arrêt local du micro, de la caméra, des mouvements et de la lecture audio, vidage des tampons et démarrage sûr après coupure. Un état rapporté par logiciel seul ne prouve pas l’arrêt physique.
3. **Réseau et identité.** Sur maquette autorisée, vérifier les règles effectives vers la seule destination HTTPS prévue et le retrait des accès après révocation. Appairer le téléphone réel à la session du Wireless. Refaire le contrôle de lecture privée, de changement de locuteur et de révocation pendant une réponse. L’essai iPhone antérieur utilisait un robot fictif.
4. **Mode dégradé.** Vérifier les limitations annoncées lorsque le Mac dort ou que la liaison est interrompue, sans fournisseur distant, restitution privée, écriture non autorisée ou faux accusé de synchronisation. Après reconnexion, traiter les révocations avant toute nouvelle action.
5. **Latence et décision.** Relever séparément transcription, traitement et synthèse sur exemples synthétiques. Documenter effectif, médiane, p95 et erreurs par version. Toute fuite ou confusion entre foyers bloque la mise en service. Les 100 opérations de visibilité intersite relèvent du lot suivant.

Les essais actifs, l’installation sur le Wireless et les changements de configuration réseau ne font pas partie de cette répétition.
