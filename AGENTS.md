# CortexMemory

Lire README.md et docs/cahier-des-charges.md. Projet autonome, local par défaut. Ne pas importer de conversations Hermes, d’identifiants ou de données réelles. Préserver la séparation des foyers et le refus par défaut. Les droits proviennent du service de confiance. Toujours filtrer avant de transmettre du contenu à un modèle. Aucun appel réseau dans les tests unitaires.

Pour chaque changement de comportement, ajouter un test positif et un refus pertinent, documenter les limites et mettre à jour CHANGELOG.md. Valider avec uv run ruff check ., uv run ruff format --check ., uv run mypy src, uv run pytest -q et git diff --check. Garder les bases locales et les secrets hors du dépôt.
