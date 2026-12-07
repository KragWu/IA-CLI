# 0023. Lire les appels en pseudo-code Python, pour `mistral` seulement

- **Statut** : accepté
- **Date** : 2026-12-07
- **Sources** : [note d'analyse](../analyses/2026-12-05-modeles-candidats-et-moteurs.md) (étude des échecs sans appel d'outil), `domain/model_profiles.py`, `services/tool_call_parser.py` (`parse_python_tool_calls`), `services/agent_graph.py`, `services/chat.py`, ADR [0004](0004-appels-d-outils-json-dans-le-texte.md) et [0022](0022-ne-pas-annoncer-la-confirmation-au-modele.md), rapport `etudes/rapport-mistral-pseudo-code.json`

## Contexte

`mistral:latest` (Mistral 7B) n'exécute aucun outil avec `iacli` : 1 scénario réussi sur 13 à la première passe complète, le seul qui n'exige pas d'outil (S7). L'étude du 7 décembre a montré qu'avec nos six outils, il écrit son appel en **pseudo-code Python**, quelle que soit l'invite. Réponses relevées le même jour, en mode `-p` :

````text
Pour créer un fichier notes.txt contenant le texte "bonjour", utilisez la fonction `write_file` :
```
write_file("notes.txt", "bonjour")
```
Cette commande demande une confirmation de l'utilisateur…
````

````text
```python
old_string = "def add(a, b):\n    return a - b"
new_string = "def add(a, b):\n    return a + b"
path = "calcul.py"

edit_file(path, old_string, new_string)
```
````

L'appel est **au milieu de prose**, dans un bloc de code. Or l'ADR 0004 a écarté la lecture d'un appel au milieu de prose, pour éviter les faux positifs sur les explications d'usage des autres modèles. L'ADR 0022 a aussi montré qu'une retouche commune à tous les modèles en dégrade d'autres : toute adaptation pour `mistral` doit donc les laisser intacts.

## Décision

1. **Profil de modèle, dans le domaine.** `domain/model_profiles.writes_python_tool_calls(nom)` dit si un modèle écrit ses appels en pseudo-code. Il se fonde sur le nom de base, sans étiquette ni casse : `mistral`, `mistral:latest` et `mistral:7b` oui ; `ministral-3`, `mistral-nemo` et tous les autres non. Un modèle n'entre dans la liste qu'après mesure.
2. **Activation par la session.** `ChatSession` connaît déjà le nom du modèle et passe `python_tool_calls=writes_python_tool_calls(nom)` à `build_control_graph`. Ni `cli.py` ni les ports ne changent. Désactivée par défaut, la lecture ne peut pas toucher les autres modèles : c'est vérifié par des tests au niveau du parseur, du graphe et de la session.
3. **Lecture par `ast`, jamais d'exécution.** `parse_python_tool_calls` essaie le message entier, puis chaque bloc de code sans langage, `python`, `py` ou `python3`. Un bloc n'est retenu que s'il n'est fait **que** :
   - d'appels `outil(...)` d'outils connus, résultat éventuellement affecté (`v = search_files("x")`, la variable devenant alors inutilisable) ;
   - d'affectations simples d'un littéral à un nom.

   Les arguments sont des littéraux (`ast.literal_eval`) ou des variables affectées plus haut à des littéraux. Les positionnels suivent l'ordre des paramètres de l'outil (`tool.args`). Sont refusés : `*args`, `**kwargs`, un argument donné deux fois, trop de positionnels, un appel imbriqué, une expression, `import`, un attribut (`os.read_file`). Les blocs refusés sont ignorés, et les appels des autres blocs sont gardés dans l'ordre.
4. **Dernier recours.** Les formes JSON de l'ADR 0004 gardent la priorité. La prose qui entoure l'appel n'est pas conservée : le message devient un vrai appel d'outil, comme pour un bloc ```` ```json ````.

## Alternatives écartées

- **Activer la lecture pour tous les modèles** : contraire à l'ADR 0004 (faux positifs sur les explications), et le risque n'est pas mesurable sans repasser tout le benchmark sur tous les modèles.
- **N'accepter que le message entier**, sans prose : ne reconnaît aucune des réponses réelles de `mistral`.
- **Changer l'invite ou réduire le nombre d'outils pour `mistral`** : il appelle nativement avec un ou deux outils, mais pas avec nos six. Les retouches d'invite essayées n'y changeaient rien (ADR 0022).
- **Exécuter le bloc dans un bac à sable** : inutile, puisque les seules valeurs acceptées sont des littéraux, et dangereux.
- **Choisir le profil dans `cli.py`** : la session reçoit déjà le nom du modèle ; la règle est pure et appartient au domaine.

## Conséquences

- Positives : les outils de `mistral` s'exécutent. Le profil de modèle est en place pour d'autres adaptations ciblées, comme une variante d'invite pour `ministral-3`.
- Négatives / dette : une heuristique de plus à maintenir. `mistral` reste un modèle faible : il invente des résultats, répète une édition et écrit parfois du JavaScript (ignoré). La liste des modèles du profil est figée dans le code : un dérivé de `mistral` sous un autre nom n'en profite pas.

## Mesure

Voir la note d'analyse, section « Étude : `mistral` et le pseudo-code Python ».
