# CortexMemory

Lire README.md et docs/cahier-des-charges.md. Projet autonome, local par défaut. Ne pas importer de conversations Hermes, d’identifiants ou de données réelles. Préserver la séparation des foyers et le refus par défaut. Les droits proviennent du service de confiance. Toujours filtrer avant de transmettre du contenu à un modèle. Aucun appel réseau dans les tests unitaires.

Pour chaque changement de comportement, ajouter un test positif et un refus pertinent, documenter les limites et mettre à jour CHANGELOG.md. Valider avec uv run ruff check ., uv run ruff format --check ., uv run mypy src, uv run pytest -q et git diff --check. Garder les bases locales et les secrets hors du dépôt.

## Publication directe sur GitHub

Travailler depuis la racine du dépôt local, sans copie temporaire. Sur ce poste, Git utilise la session GitHub CLI de `tmcuh1982` pour ce dépôt. Si l’authentification échoue, vérifier `gh auth status` sans afficher ni enregistrer de jeton. Ne pas changer le compte global.

1. Vérifier avec `git status -sb`, `git branch -vv` et `git remote -v` que `main` suit `origin/main` et que la destination est `https://github.com/tmcuh1982/CortexMemory.git`.
2. Avant les modifications, synchroniser la branche propre avec `git pull --ff-only`. En cas de divergence, examiner les commits et préserver les travaux locaux. Ne jamais forcer le push.
3. Exécuter les contrôles ci-dessus. Ajouter uniquement les fichiers concernés avec `git add -- <fichiers>`, puis vérifier `git diff --cached` et `git diff --cached --check`.
4. Lorsque la publication est demandée, créer le commit avec `git commit -m "Description du changement"` puis lancer `git push` directement.
5. Comparer `git rev-parse HEAD` avec la première colonne de `git ls-remote origin refs/heads/main`. Vérifier ensuite `git status -sb` et communiquer le lien du commit publié.
