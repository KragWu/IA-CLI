# Mesures par machine

« Est-ce qu'`iacli` marchera bien **sur ma machine**, avec quel modèle, et combien de temps faudra-t-il attendre ? » Ce dossier répond à cette question avec des **mesures réelles**, une fiche par machine, toutes prises selon le même [protocole](protocole.md).

Les durées dépendent surtout de **l'endroit où le modèle tourne** : sur le processeur seul, une demande prend quelques minutes ; sur une carte graphique qui accepte le modèle, beaucoup moins. C'est pourquoi chaque fiche distingue la carte graphique **présente** de la carte **utilisée par Ollama**.

## Tableau comparatif

Une ligne par machine. Les durées sont des **médianes** d'une exécution de scénario (une demande complète, outils compris), sur trois répétitions.

| Machine | Mémoire | Carte graphique (utilisée ?) | Modèle conseillé | Réussite | Durée médiane | Fiche |
|---|---|---|---|---|---|---|
| Portable AMD Ryzen 7 PRO 4750U | 13,7 Go | AMD Radeon Pro intégrée, 2 Go (**non**, 100 % CPU) *provisoire* : `qwen3.5:4b` | 10/13 (une exécution) | 1 min 11 | [fiche](2026-12-portable-ryzen7-4750u-cpu/fiche.md) |

Une ligne *provisoire* vient d'une mesure incomplète : modèles de référence manquants, ou moins de trois répétitions (c'est le cas ici : treize scénarios joués une fois). La fiche donne aussi la mesure à trois répétitions sur les cinq scénarios du socle.

## Lire une fiche sans se tromper

- **Une fiche décrit une machine, pas un modèle.** `qwen2.5-coder:7b` plus rapide que `qwen3:8b` sur processeur seul ne dit rien de l'ordre entre eux sur une carte graphique.
- **La réussite passe avant la durée.** Un modèle rapide qui échoue une demande sur trois fait perdre plus de temps qu'il n'en gagne.
- **Les chiffres ont une date.** Une nouvelle version d'`iacli` ou d'Ollama peut les changer : chaque fiche donne ses versions, et le `rapport.json` à côté d'elle permet de vérifier chaque chiffre.
- **`mistral:latest` est un témoin.** Il n'émet pas d'appel d'outil natif. Depuis le 7 décembre 2026, `iacli` lit ses appels écrits en pseudo-code Python ([ADR 0023](../adr/0023-appels-en-pseudo-code-pour-mistral.md)) : 4 scénarios réussis sur 12 au lieu de 1. Il reste faible quelle que soit la machine : ses échecs ne disent rien de la machine.

## Ajouter une machine

1. Suivre le [protocole](protocole.md) : conditions, configuration figée, commande, notes à prendre.
2. Créer le dossier `docs/mesures/<AAAA-MM>-<type>-<processeur>-<cpu|gpu>/` avec le `rapport.json` **non modifié**.
3. Rédiger `fiche.md` à partir du [gabarit](gabarit-machine.md).
4. Ajouter la ligne de la machine dans le tableau ci-dessus.

Quand plusieurs machines seront mesurées, une section de synthèse viendra ici répondre aux questions transversales : à partir de quelle mémoire de carte graphique un modèle de 8 milliards de paramètres y tient-il entièrement, quel gain par rapport au processeur seul, le modèle conseillé change-t-il ? Ces réponses pourront fonder le modèle proposé par défaut par `iacli init`.
