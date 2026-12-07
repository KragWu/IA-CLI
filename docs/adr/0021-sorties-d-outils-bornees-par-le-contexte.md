# 0021. Borner les sorties d'outils par la fenêtre de contexte

- **Statut** : accepté
- **Date** : 2026-12-07
- **Sources** : scénario S12 du benchmark, ADR [0013](0013-fenetre-de-contexte-num-ctx.md), `domain/context.py`, `infrastructure/workspace_tools.py`

## Contexte

Une sortie d'outil était limitée à 30 000 caractères, sans rapport avec `num_ctx`. En S12, `qwen3.5:4b` lit un journal avec `read_file` : avec `num_ctx` à 8 000, Ollama répond **400** (`the prompt is longer than the context length`). L'utilisateur voyait ce message en anglais, et la sortie restait dans l'historique : **les tours suivants échouaient aussi** jusqu'à `/clear`.

Le coût d'un caractère dépend beaucoup du contenu (9 000 caractères, trois modèles) :

| Contenu | Caractères par jeton |
|---|---|
| journal | 1,6 à 2,2 |
| JSON compact | 1,7 à 2,0 |
| prose française | 3,5 à 3,7 |
| code Python | 4,3 à 4,5 |

## Décision

1. Chaque sortie d'outil (`read_file`, `list_files`, `search_files`, `run_shell`) coûte au plus **la moitié de `num_ctx`** en jetons estimés (`output_tokens`, injecté dans `create_workspace_tools` par `cli.py`), et toujours au plus 30 000 caractères.
2. L'estimation est pure (`domain/context.py`) : un jeton par chiffre, un pour trois autres caractères. Large pour le code et la prose, juste à environ 12 % près pour un journal, d'où la marge de moitié.
3. `read_file` accepte `start_line` : une lecture coupée s'arrête sur une ligne entière et dit quelles lignes sont montrées, comment lire la suite et que `search_files` existe. Les autres outils disent aussi qu'ils sont coupés.
4. Si Ollama refuse malgré tout (plusieurs sorties cumulées, longue conversation), `ChatSession` l'explique en français (`/clear`, `num_ctx`) et **retire de l'historique le contenu des sorties d'outils du tour** : les appels restent, le modèle sait ce qu'il a fait.

## Alternatives écartées

- Baisser le plafond fixe : un chiffre qui protège un journal à `num_ctx` 8 000 amputerait le code des configurations plus larges.
- Un vrai tokenizer : une dépendance par famille de modèles, pour un plafond qui garde de toute façon une marge.
- Tronquer sans `start_line` : le modèle ne pourrait plus lire la fin d'un fichier de quelques centaines de lignes, ni donc la modifier.
- Augmenter `num_ctx` automatiquement : plus de mémoire et des appels plus lents, à l'insu de l'utilisateur.
- Résumer ou élaguer l'historique : utile, mais un autre sujet.

## Conséquences

- Positives : un seul long fichier ne fait plus échouer le tour ; la session n'est plus bloquée après un dépassement.
- Négatives / dette : à `num_ctx` 8 000, un journal est coupé vers 7 000 caractères et du code vers 12 000 ; lire un long fichier en plusieurs fois **cumule** le contexte et peut encore dépasser ; l'estimation reste approximative (une écriture non latine coûte plus cher que prévu) ; la détection du dépassement dépend du texte de l'erreur d'Ollama.
