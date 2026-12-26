# Une personne, plusieurs robots

Dans ce simulateur, l’identité stable est celle de la personne vérifiée par l’hôte. Un téléphone lui appartient. Le pays où il se trouve ne lui donne aucun droit. Seuls les appareils de résidence ont un site provisionné, PL ou BE. L’Allemagne est une étape du récit, sans géolocalisation, robot, foyer ni changement automatique de langue.

## Rejouer le voyage

Depuis la racine du dépôt installé, lancer `uv run --offline --locked python scripts/travel_demo.py`. Le script utilise une inscription de téléphone unique, une base temporaire et quatre réouvertures du service et du coffre. Il ne contacte aucun appareil et ne conserve pas le trajet.

| Étape | Ce qui suit la personne | Ce qui reste cloisonné |
| --- | --- | --- |
| Pologne | Préférence de langue et nom choisi, souvenir privé relatif au café | La note du garage PL reste locale. La voix du robot ne peut pas lire le souvenir privé. |
| Allemagne | Le téléphone vérifié lit son profil et le souvenir privé sans session robot active | Le canal personnel refuse les notes de foyer et les faits partagés. La session PL et son ancienne autorisation sont invalides. |
| Belgique | Même profil et même souvenir privé sur le téléphone. La langue du compagnon suit la personne. | Nouvelle session publique puis appairage BE. Le robot voit le fait explicitement partagé, sans accès à la note PL ni au souvenir privé. |
| Retour en Pologne | Même profil et même fait partagé | La note PL est accessible, celle du garage BE est refusée. |

Le scénario redémarre le service à chaque étape et après révocation. Il rétablit les droits depuis une configuration fictive de confiance et recrée le canal du même téléphone. Les autorisations en attente sont perdues. Aucun suivi de position ne déclenche la fermeture. Le fuseau du robot reste celui de son installation. Un déplacement du téléphone ne déplace ni le site d’origine d’un souvenir ni les rappels locaux.

## Contrat de confiance

- `Policy.person` désigne la personne. `Policy.language` fournit la langue initiale. Un `PersonalProfile` confirmé la remplace pour cette personne dans toutes ses sessions. Seule la langue rejoint la réponse de `Pilot.identity`. Le nom préféré ne figure ni dans les projections du compagnon ni dans les réponses des robots.
- `pilot.Profile` décrit le compagnon commun. Le profil personnel ne change ni sa voix, ni sa personnalité, ni les permissions. Les préférences sensibles en texte libre restent des souvenirs privés distincts.
- Après vérification indépendante de la personne, l’hôte de confiance appelle `Service.authorize_personal` pour ce téléphone précis. Sans cible, le code autorise une lecture du profil. Un UUID cible un seul souvenir privé de cette personne, filtré en SQL. Un profil cible le remplacement exact après confirmation et contrôle de version. L’écriture exige le consentement à l’enregistrement.
- Une autorisation dure au plus 60 secondes et ne sert qu’une fois. Une demande plus récente sur le même téléphone la remplace. Une modification de politique invalide les autorisations et sessions mais conserve les préférences choisies. `revoke_phone` retire uniquement le téléphone simulé et les sessions encore rattachées à son canal. `revoke_person` invalide la personne et retire son profil et toutes ses inscriptions. L’oubli des souvenirs est une opération distincte.
- Ces appels sont réservés au simulateur de confiance. Ils ne sont pas publiés sur l’API robot. Ne jamais accepter une identité déclarée par un navigateur comme preuve de vérification.

## Inscription et redémarrage

L’hôte de confiance vérifie la personne indépendamment, puis appelle `credential = service.enroll_phone(person, confirmed=True)`. L’inscription exige un coffre, une politique active et le consentement à l’enregistrement. Remettre le résultat uniquement au téléphone simulé. Son secret aléatoire reste côté téléphone pendant la recette. Ne pas le copier dans les journaux, les fichiers de configuration ou les archives.

Après chaque démarrage, rouvrir le coffre avec sa clé et son registre courant, puis reconfigurer les droits depuis une source de confiance. Après vérification de la personne, `phone = service.resume_phone(person, credential)` vérifie la possession du secret correspondant à cette inscription. Pour les opérations personnelles, demander ensuite une autorisation à usage unique. Pour utiliser un robot, le reprovisionner et effectuer un nouvel appairage de session. Le serveur ne récupère ni droits, ni sessions, ni codes depuis le profil. Le nom du téléphone, le pays et l’adresse réseau ne sont jamais utilisés pour reconnaître la personne.

Avec Vault, les opérations personnelles exigent une inscription. Avant la première inscription, les anciens essais d’appairage des robots par téléphone fictif restent disponibles. La première inscription ferme ces anciennes sessions pour la personne. Une fois inscrite, elle ne peut plus réutiliser ce mode de simulation, même après retrait du dernier appareil. Les autres personnes conservent leurs propres réglages.

Pour un téléphone perdu, l’administration de confiance peut retrouver les identifiants opaques avec `service.registration_ids(person)` et appeler `service.revoke_registration(person, registration_id)`. Les canaux associés au même identifiant sont tous invalidés. Les autres appareils restent utilisables. Le registre peut encore mentionner un identifiant absent d’une archive restaurée pour permettre sa révocation. Sa présence dans cette liste ne suffit pas pour se connecter.

## Recette et limites

Le test complémentaire du 26 décembre 2026 a utilisé cinq processus Python successifs avec une base fictive commune. L’inscription en Pologne, la consultation du profil en Allemagne sans robot, la séparation des foyers en Belgique et au retour en Pologne, puis le refus du téléphone révoqué ont réussi. Les tests de restauration sont rejouables avec `uv run --offline pytest -q tests/test_personal_storage.py tests/test_travel.py`.

La clé du coffre et le secret du téléphone sont temporaires dans la démonstration. La base est supprimée en fin de parcours. Un déploiement durable exige une gestion des secrets indépendante. Ce test n’inscrit aucune clé WebAuthn réelle, ne modifie pas le trousseau de l’iPhone et ne publie aucune route HTTP. Les simulations supposent un hôte de confiance, un seul écrivain et une seule instance active. Aucun cache privé hors ligne n’est créé.

Voir les [limites de la restauration](reprise.md#profils-et-téléphones).
