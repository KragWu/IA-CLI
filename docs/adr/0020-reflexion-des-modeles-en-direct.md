# 0020. Afficher en direct la réflexion des modèles « thinking »

- **Statut** : accepté
- **Date** : 2026-12-07
- **Sources** : [note d'analyse](../analyses/2026-12-05-modeles-candidats-et-moteurs.md) (réponse vide de `qwen3.5:4b`), ADR [0010](0010-annulation-cooperative-d-un-tour.md), [0018](0018-mode-non-interactif.md), `services/agent_graph.py`

## Contexte

Certains modèles (`qwen3.5:4b`, `qwen3:8b`) réfléchissent avant de répondre : Ollama renvoie cette réflexion dans un champ `thinking`, séparé de la réponse. `iacli` ne la demandait pas, et elle était perdue. Deux conséquences sur un processeur sans carte graphique :

- un appel dure des minutes avec, pour tout signe de vie, un indicateur animé ;
- un modèle qui conclut **uniquement** dans sa réflexion laisse « Le modèle a renvoyé une réponse vide » sans rien expliquer.

Demander la réflexion à un modèle qui n'en a pas donne une erreur 400 (`does not support thinking`).

## Décision

1. **Vérifier la capacité** : `ModelInfo.supports_thinking` lit les capacités annoncées par `POST /api/show` (déjà consulté pour `tools`). `cli.py` ne crée `ChatOllama(reasoning=True)` que dans ce cas. Capacité inconnue (`None`) : rien n'est demandé.
2. **Streaming pour ces seuls modèles** : quand le modèle porte `reasoning=True`, le nœud `agent` du graphe appelle `stream` et reconstitue le message ; chaque morceau de réflexion est transmis au port `ChatPresenter` (`show_thinking`, `end_thinking`). Les autres modèles gardent l'appel `invoke`, inchangé. Le bloc est fermé dès que commence la réponse ou un appel d'outil, et aussi si le flux échoue.
3. **Affichée, pas conservée** : `reasoning_content` est retiré du message avant qu'il entre dans l'historique. `langchain-ollama` le renverrait sinon au modèle, ce qui remplirait `num_ctx` ; l'historique reste celui d'avant cette décision.
4. **Jamais confondue avec la réponse** : préfixe `réflexion>` en console ; en `--tui`, les dernières lignes en direct au-dessus de la saisie puis le bloc entier, en grisé, dans le journal ; en mode non interactif, sur la **sortie d'erreur**, et dans un champ `thinking` distinct du rapport JSON (4 000 derniers caractères). Le texte passe par la neutralisation des caractères de contrôle.
5. **Réponse vide expliquée** : un modèle qui s'arrête après sa réflexion lève `EmptyAnswerError`, qui renvoie à la réflexion affichée au-dessus. Le tour reste en échec : une réflexion est un brouillon, pas une réponse.

## Alternatives écartées

- **Afficher la réflexion après l'appel** (sans streaming) : bien plus simple, mais ne répond pas à l'attente de plusieurs minutes, qui est le besoin.
- **Masquée par défaut, option pour l'afficher** : écartée par l'utilisateur au profit du direct.
- **Relancer le modèle, ou couper la réflexion** pour éviter la réponse vide : mesuré dans la note d'analyse. Couper la réflexion change la qualité des réponses (S13 perdu) ; ces pistes restent ouvertes.
- **Faire de la réflexion la réponse** quand celle-ci est vide : présenterait un raisonnement non conclu comme un résultat, y compris à un script en mode `-p`.

## Conséquences

- Positives : on voit le modèle travailler ; la réponse vide devient compréhensible ; aucun changement pour les modèles sans réflexion.
- Négatives / dette : la sortie est bien plus bavarde pour ces modèles, sans réglage pour la masquer ; deux chemins d'appel du modèle (`invoke` et `stream`) à maintenir ; la réponse elle-même n'est pas diffusée au fil de l'eau ; l'annulation `cancel()` reste vérifiée entre deux étapes (ADR 0010), le streaming ne coupe pas l'appel en cours, hors Ctrl+C.
